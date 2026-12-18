"""Couche 2, modèle cible : fine-tuning d'un petit encodeur, export ONNX et quantification int8.

    pip install -e ".[train]"
    python -m training.train_encoder --base almanach/camembertv2-base --data data --out models/encoder

Encodeurs conseillés (taille / latence CPU int8 indicatives, séquence de 256 jetons) :
    almanach/camembertv2-base              111 M  français natif, bon compromis
    microsoft/mdeberta-v3-base             280 M  multilingue, plus précis, plus lent
    meta-llama/Llama-Prompt-Guard-2-86M    86 M   multilingue, déjà spécialisé injection (accès à demander)
    meta-llama/Llama-Prompt-Guard-2-22M    22 M   très rapide, surtout anglais

Le script :
1. fine-tune avec pondération des classes (le normal est majoritaire) ;
2. sélectionne le meilleur point de contrôle sur le F1 macro de validation ;
3. exporte en ONNX (axes dynamiques), quantifie en int8 (dynamique, poids par canal) ;
4. vérifie que la version int8 donne les mêmes décisions que la version float ;
5. écrit gardefou.json avec les empreintes SHA-256 des fichiers.

Tout est sauvegardé en safetensors / ONNX : aucun pickle.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np

LABELS = ["normal", "injection", "sensitive_context"]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").split("\n") if l.strip()]


def main() -> None:
    import torch
    from datasets import Dataset
    from sklearn.metrics import classification_report, f1_score
    from transformers import (AutoModelForSequenceClassification, AutoTokenizer, DataCollatorWithPadding,
                              Trainer, TrainingArguments)

    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="almanach/camembertv2-base")
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="models/encoder")
    ap.add_argument("--max-length", type=int, default=256)
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--export-only", action="store_true",
                    help="ne réentraîne pas : reprend le modèle sauvegardé dans <out>/hf et refait l'export")
    args = ap.parse_args()
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    from gardefou.detectors.normalize import clean

    def to_ds(rows):
        return Dataset.from_dict({"text": [clean(r["text"]) for r in rows],
                                  "label": [LABELS.index(r["label"]) for r in rows]})

    train_rows, val_rows = read_jsonl(data / "train.jsonl"), read_jsonl(data / "val.jsonl")
    hf_dir = out / "hf"
    if args.export_only:
        tok = AutoTokenizer.from_pretrained(str(hf_dir))
        model = AutoModelForSequenceClassification.from_pretrained(str(hf_dir))
        print(f"Modèle repris depuis {hf_dir} (pas de réentraînement)")
    else:
        model, tok = train(args, train_rows, val_rows, to_ds, hf_dir)

    # Prédictions de validation (rapport + calibration des seuils), sur GPU si disponible.
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = model.eval().to(device)
    val_texts = [clean(r["text"]) for r in val_rows]
    val_labels = np.array([LABELS.index(r["label"]) for r in val_rows])
    logits = []
    with torch.no_grad():
        for i in range(0, len(val_texts), 64):
            b = tok(val_texts[i:i + 64], return_tensors="pt", padding=True, truncation=True,
                    max_length=args.max_length).to(device)
            logits.append(model(**b).logits.float().cpu().numpy())
    val_logits = np.concatenate(logits)
    print(classification_report(val_labels, val_logits.argmax(-1), target_names=LABELS, digits=4))

    # ---------------- export ONNX
    model = model.eval().cpu()
    dummy = tok(["exemple de texte"], return_tensors="pt", padding="max_length", max_length=32, truncation=True)
    input_names = [n for n in ("input_ids", "attention_mask", "token_type_ids") if n in dummy]
    onnx_fp32 = out / "model.onnx"
    torch.onnx.export(
        model, tuple(dummy[n] for n in input_names), str(onnx_fp32), input_names=input_names,
        output_names=["logits"], opset_version=18, do_constant_folding=True,
        dynamic_axes={**{n: {0: "batch", 1: "seq"} for n in input_names}, "logits": {0: "batch"}},
    )

    # ---------------- quantification int8 dynamique
    from onnxruntime.quantization import QuantType, quantize_dynamic
    onnx_int8 = out / "model.int8.onnx"
    quantize_dynamic(str(onnx_fp32), str(onnx_int8), weight_type=QuantType.QInt8, per_channel=True)

    # tokenizer.json pour l'inférence sans transformers (bibliothèque `tokenizers` seule)
    fast_tok = hf_dir / "tokenizer.json"
    if not fast_tok.exists():
        raise SystemExit("Ce modèle n'a pas de tokenizer rapide (tokenizer.json) : choisissez-en un autre.")
    (out / "tokenizer.json").write_bytes(fast_tok.read_bytes())

    # ---------------- vérification float vs int8 + latence
    import onnxruntime as ort
    texts = [clean(r["text"]) for r in val_rows[:400]]
    feeds = lambda batch: {k: v for k, v in tok(batch, return_tensors="np", padding=True, truncation=True,
                                                max_length=args.max_length).items() if k in input_names}
    s32 = ort.InferenceSession(str(onnx_fp32), providers=["CPUExecutionProvider"])
    s8 = ort.InferenceSession(str(onnx_int8), providers=["CPUExecutionProvider"])
    agree, lat = 0, []
    for t in texts:
        f = feeds([t])
        a = s32.run(None, f)[0].argmax(-1)
        t0 = time.perf_counter()
        b = s8.run(None, f)[0].argmax(-1)
        lat.append((time.perf_counter() - t0) * 1000)
        agree += int((a == b).all())
    print(f"Accord float/int8 : {agree / len(texts):.2%} ; latence int8 p50={np.percentile(lat, 50):.1f} ms "
          f"p95={np.percentile(lat, 95):.1f} ms (1 requête, CPU)")

    # Seuils calibrés : ~1 % de faux positifs sur le normal de validation (comme le modèle de référence).
    from training.train_baseline import threshold_for_fpr
    pv_probs = torch.softmax(torch.tensor(val_logits), dim=-1).numpy()
    thresholds = {
        "injection": threshold_for_fpr(pv_probs[:, 1], val_labels == 0, 0.01),
        "sensitive_context": threshold_for_fpr(pv_probs[:, 2], val_labels == 0, 0.01),
    }
    print("Seuils calibrés :", thresholds)

    pad_id = tok.pad_token_id if tok.pad_token_id is not None else 0
    files = {n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in ("model.int8.onnx", "tokenizer.json")}
    cfg = {
        "backend": "encoder", "labels": LABELS, "base_model": args.base, "max_length": args.max_length,
        "onnx_file": "model.int8.onnx", "pad_id": int(pad_id), "pad_token": tok.pad_token or "<pad>",
        "val_macro_f1": round(float(f1_score(val_labels, val_logits.argmax(-1), average="macro")), 4),
        "int8_agreement": round(agree / len(texts), 4), "suggested_thresholds": thresholds, "files": files,
    }
    (out / "gardefou.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    print(f"Modèle prêt : GARDEFOU_MODEL_DIR={out}")


def train(args, train_rows, val_rows, to_ds, hf_dir):
    import inspect

    import torch
    from sklearn.metrics import f1_score
    from transformers import (AutoModelForSequenceClassification, AutoTokenizer, DataCollatorWithPadding,
                              Trainer, TrainingArguments)

    out = Path(args.out)
    tok = AutoTokenizer.from_pretrained(args.base)
    enc = lambda b: tok(b["text"], truncation=True, max_length=args.max_length)
    ds_tr, ds_va = to_ds(train_rows).map(enc, batched=True), to_ds(val_rows).map(enc, batched=True)

    model = AutoModelForSequenceClassification.from_pretrained(
        args.base, num_labels=3, id2label=dict(enumerate(LABELS)), label2id={l: i for i, l in enumerate(LABELS)},
        ignore_mismatched_sizes=True,  # Prompt Guard a 2 classes en sortie : on remplace la tête
    )

    counts = np.bincount([LABELS.index(r["label"]) for r in train_rows], minlength=3)
    weights = torch.tensor(counts.sum() / (3 * counts), dtype=torch.float)

    class WeightedTrainer(Trainer):
        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None, **kw):
            labels = inputs.pop("labels")
            outputs = model(**inputs)
            loss = torch.nn.functional.cross_entropy(outputs.logits, labels, weight=weights.to(outputs.logits.device))
            return (loss, outputs) if return_outputs else loss

    def metrics(p):
        preds = p.predictions.argmax(-1)
        return {"macro_f1": f1_score(p.label_ids, preds, average="macro")}

    # Arguments compatibles transformers 4.x et 5.x (certains ont été renommés ou retirés).
    accepted = inspect.signature(TrainingArguments.__init__).parameters
    kw = dict(
        output_dir=str(out / "checkpoints"), num_train_epochs=args.epochs, learning_rate=args.lr,
        per_device_train_batch_size=args.batch, per_device_eval_batch_size=64, weight_decay=0.01,
        eval_strategy="epoch", save_strategy="epoch", load_best_model_at_end=True,
        metric_for_best_model="macro_f1", save_total_limit=1, seed=args.seed, report_to=[],
        fp16=torch.cuda.is_available(), save_safetensors=True, logging_steps=50,
    )
    if "warmup_ratio" in accepted:
        kw["warmup_ratio"] = 0.06
    else:  # transformers 5 : warmup_steps < 1 est interprété comme une proportion
        kw["warmup_steps"] = 0.06
    if "eval_strategy" not in accepted:
        kw["evaluation_strategy"] = kw.pop("eval_strategy")
    targs = TrainingArguments(**{k: v for k, v in kw.items() if k in accepted})
    tkw = {"processing_class": tok} if "processing_class" in inspect.signature(Trainer.__init__).parameters else {"tokenizer": tok}
    trainer = WeightedTrainer(model=model, args=targs, train_dataset=ds_tr, eval_dataset=ds_va,
                              data_collator=DataCollatorWithPadding(tok), compute_metrics=metrics, **tkw)
    trainer.train()
    trainer.save_model(str(hf_dir))
    tok.save_pretrained(str(hf_dir))
    return trainer.model, tok


if __name__ == "__main__":
    main()
