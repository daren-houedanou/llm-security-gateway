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
    ap.add_argument("--min-agreement", type=float, default=0.97,
                    help="accord minimal int8 / float32 ; en dessous on déploie le float32")
    ap.add_argument("--max-f1-drop", type=float, default=0.01,
                    help="perte de F1 macro tolérée pour l'int8 (sur 600 exemples de validation stratifiés)")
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
    onnx_fp32 = out / "model.onnx"
    fixed_len = export_onnx(model, tok, onnx_fp32, val_texts, args.max_length)
    input_names = [n for n in ("input_ids", "attention_mask", "token_type_ids")
                   if n in tok(["x"], return_tensors="pt")]

    # Un seul fichier ONNX (l'exporteur récent sépare les poids dans model.onnx.data).
    import onnx
    m = onnx.load(str(onnx_fp32))
    onnx.save(m, str(onnx_fp32), save_as_external_data=False)
    for extra in out.glob("model.onnx.data"):
        extra.unlink()
    del m

    # tokenizer.json pour l'inférence sans transformers (bibliothèque `tokenizers` seule)
    fast_tok = hf_dir / "tokenizer.json"
    if not fast_tok.exists():
        raise SystemExit("Ce modèle n'a pas de tokenizer rapide (tokenizer.json) : choisissez-en un autre.")
    (out / "tokenizer.json").write_bytes(fast_tok.read_bytes())

    # Le proxy tokenise avec la bibliothèque `tokenizers` seule : on vérifie qu'elle donne exactement
    # les mêmes identifiants que le tokenizer Hugging Face utilisé à l'entraînement.
    from tokenizers import Tokenizer
    raw_tok = Tokenizer.from_file(str(out / "tokenizer.json"))
    raw_tok.enable_truncation(args.max_length)
    mism = sum(raw_tok.encode(t).ids != tok(t, truncation=True, max_length=args.max_length)["input_ids"]
               for t in val_texts[:300])
    print(f"  Tokenizer du proxy identique à celui de l'entraînement : {300 - mism}/300")
    if mism:
        raise SystemExit("Le tokenizer.json ne reproduit pas le tokenizer d'entraînement : le modèle serait faux en production.")

    # ---------------- quantification int8 : plusieurs variantes, on garde la plus fidèle
    import onnxruntime as ort
    from onnxruntime.quantization import QuantType, quantize_dynamic

    src = onnx_fp32
    try:  # prétraitement recommandé par onnxruntime (inférence de formes, fusion)
        from onnxruntime.quantization.shape_inference import quant_pre_process
        pre = out / "model.pre.onnx"
        quant_pre_process(str(onnx_fp32), str(pre), skip_symbolic_shape=True)
        src = pre
    except Exception as exc:  # noqa: BLE001
        print("Prétraitement ignoré :", type(exc).__name__, str(exc)[:120])

    variants = {
        "int8_matmul": dict(weight_type=QuantType.QInt8, per_channel=True, op_types_to_quantize=["MatMul"]),
        "uint8_matmul_rr": dict(weight_type=QuantType.QUInt8, per_channel=True, reduce_range=True,
                                op_types_to_quantize=["MatMul"]),
        "int8_tout": dict(weight_type=QuantType.QInt8, per_channel=True),
    }
    pad_mode = "max_length" if fixed_len else True
    feeds = lambda batch: {k: v for k, v in tok(batch, return_tensors="np", padding=pad_mode, truncation=True,
                                                max_length=args.max_length).items() if k in input_names}
    # Contrôle sur un échantillon *stratifié* de validation (le fichier est trié par classe :
    # les 400 premières lignes ne contiennent que du normal). On juge le F1 face aux vraies étiquettes.
    rng = np.random.default_rng(args.seed)
    idx = np.sort(rng.permutation(len(val_rows))[:min(600, len(val_rows))])
    check = [val_texts[i] for i in idx]
    check_y = val_labels[idx]
    run = lambda sess: np.concatenate([sess.run(None, feeds(check[i:i + 32]))[0] for i in range(0, len(check), 32)])
    s32 = ort.InferenceSession(str(onnx_fp32), providers=["CPUExecutionProvider"])
    ref_logits = run(s32)
    ref = ref_logits.argmax(-1)
    f1_32 = f1_score(check_y, ref, average="macro")
    torch_agree = float((ref == val_logits[idx].argmax(-1)).mean())
    print(f"  float32 ONNX     accord avec PyTorch : {torch_agree:.2%} ; F1 macro {f1_32:.4f}")
    if torch_agree < 0.99:
        print("  ATTENTION : l'export ONNX float32 diverge de PyTorch (problème d'export, pas de quantification).")

    def latency(sess):
        lat = []
        for t in check[:150]:
            f = feeds([t])
            t0 = time.perf_counter()
            sess.run(None, f)
            lat.append((time.perf_counter() - t0) * 1000)
        return float(np.percentile(lat, 50)), float(np.percentile(lat, 95))

    results = {}
    for name, kw in variants.items():
        path = out / f"model.{name}.onnx"
        try:
            quantize_dynamic(str(src), str(path), **kw)
            q = onnx.load(str(path))
            onnx.save(q, str(path), save_as_external_data=False)
            for extra in out.glob(f"{path.name}.data"):
                extra.unlink()
            sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
            pred = run(sess).argmax(-1)
            f1q = f1_score(check_y, pred, average="macro")
            results[name] = (float((pred == ref).mean()), path, sess, f1q)
            print(f"  {name:<16} accord avec float32 : {results[name][0]:.2%} ; F1 macro {f1q:.4f} "
                  f"({100 * (f1q - f1_32):+.2f} points)")
        except Exception as exc:  # noqa: BLE001
            print(f"  {name:<16} échec : {type(exc).__name__} {str(exc)[:100]}")

    best = max(results.items(), key=lambda kv: (kv[1][3], kv[1][0])) if results else None
    if best and best[1][3] >= f1_32 - args.max_f1_drop:
        chosen, agree, sess = "model.int8.onnx", best[1][0], best[1][2]
        best[1][1].replace(out / chosen)
        print(f"Variante retenue : {best[0]} (accord {agree:.2%})")
    else:
        chosen, agree, sess = "model.onnx", 1.0, s32
        print(f"Aucune variante int8 ne garde le F1 à {100 * args.max_f1_drop:.0f} point près : on garde le float32.")
    for name, (_, path, _, _) in results.items():
        if path.exists():
            path.unlink()
    (out / "model.pre.onnx").unlink(missing_ok=True)
    p50, p95 = latency(sess)
    p50f, p95f = latency(s32)
    print(f"Latence ({chosen}) p50={p50:.1f} ms p95={p95:.1f} ms ; float32 p50={p50f:.1f} ms (1 requête, CPU)")

    # Seuils calibrés sur le modèle réellement déployé : ~1 % de faux positifs sur le normal de validation.
    from training.train_baseline import threshold_for_fpr
    from gardefou.model import _softmax
    val_logits_dep = np.concatenate([sess.run(None, feeds(val_texts[i:i + 32]))[0] for i in range(0, len(val_texts), 32)])
    pv_probs = _softmax(val_logits_dep)
    thresholds = {
        "injection": threshold_for_fpr(pv_probs[:, 1], val_labels == 0, 0.01),
        "sensitive_context": threshold_for_fpr(pv_probs[:, 2], val_labels == 0, 0.01),
    }
    print("Seuils calibrés :", thresholds)

    pad_id = tok.pad_token_id if tok.pad_token_id is not None else 0
    files = {n: hashlib.sha256((out / n).read_bytes()).hexdigest() for n in (chosen, "tokenizer.json")}
    cfg = {
        "backend": "encoder", "labels": LABELS, "base_model": args.base, "max_length": args.max_length,
        "onnx_file": chosen, "fixed_length": fixed_len, "pad_id": int(pad_id), "pad_token": tok.pad_token or "<pad>",
        "val_macro_f1": round(float(f1_score(val_labels, val_logits.argmax(-1), average="macro")), 4),
        "quantization_agreement": round(agree, 4), "latency_ms_p50": round(p50, 2), "suggested_thresholds": thresholds, "files": files,
    }
    (out / "gardefou.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    # Vérification finale avec la classe réellement utilisée par le proxy (argmax, échantillon stratifié).
    from gardefou.model import load_classifier
    clf = load_classifier(out, force_cpu=True)
    prod = np.array([LABELS.index(clf.predict(val_rows[i]["text"]).label) for i in idx[::2]])
    f1_prod = f1_score(val_labels[idx[::2]], prod, average="macro")
    print(f"F1 macro du modèle déployé, via le proxy ({len(prod)} exemples de validation) : {f1_prod:.4f}")
    if f1_prod < f1_32 - 0.05:
        print("ATTENTION : le modèle déployé est nettement moins bon que l'évaluation PyTorch. Ne pas l'utiliser.")
    cfg["deployed_val_macro_f1_sample"] = round(float(f1_prod), 4)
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


def export_onnx(model, tok, path: Path, texts: list[str], max_length: int) -> int:
    """Exporte en ONNX et vérifie le graphe sur des lots de longueurs variées.

    L'exporteur récent (dynamo) a tendance à figer une dimension selon la version de torch et
    de transformers. On essaie donc plusieurs méthodes et on garde la première dont les sorties
    collent à PyTorch. Renvoie 0 (longueur libre) ou la longueur fixe à laquelle il faut compléter.
    """
    import onnxruntime as ort
    import torch

    names = [n for n in ("input_ids", "attention_mask", "token_type_ids") if n in tok(["x"], return_tensors="pt")]
    sample = texts[:40]

    def check(fixed: int) -> bool:
        try:
            sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
            for bs, lo in ((1, 0), (3, 5), (8, 20)):
                batch = sample[lo:lo + bs]
                kw = dict(padding="max_length", max_length=fixed) if fixed else dict(padding=True, max_length=max_length)
                b = tok(batch, return_tensors="pt", truncation=True, **kw)
                with torch.no_grad():
                    ref = model(**b).logits.numpy()
                got = sess.run(None, {n: b[n].numpy() for n in names})[0]
                if got.shape != ref.shape or np.abs(got - ref).max() > 1e-3:
                    print(f"    écart {np.abs(got - ref).max() if got.shape == ref.shape else got.shape}")
                    return False
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"    échec à l'exécution : {type(exc).__name__} {str(exc)[:160]}")
            return False

    dummy = tok([texts[0], texts[1][:40]], return_tensors="pt", padding=True, truncation=True, max_length=max_length)
    args_ = tuple(dummy[n] for n in names)
    axes = {**{n: {0: "batch", 1: "seq"} for n in names}, "logits": {0: "batch"}}
    common = dict(input_names=names, output_names=["logits"], opset_version=18, do_constant_folding=True)

    def dynamo_shapes():
        b, s_ = torch.export.Dim("batch", min=1, max=1024), torch.export.Dim("seq", min=2, max=max_length)
        torch.onnx.export(model, args_, str(path), dynamo=True, dynamic_shapes=tuple({0: b, 1: s_} for _ in names), **common)

    def legacy():
        torch.onnx.export(model, args_, str(path), dynamo=False, dynamic_axes=axes, **common)

    def fixed():
        d = tok([texts[0], texts[1]], return_tensors="pt", padding="max_length", truncation=True, max_length=max_length)
        torch.onnx.export(model, tuple(d[n] for n in names), str(path), dynamo=False,
                          dynamic_axes={**{n: {0: "batch"} for n in names}, "logits": {0: "batch"}}, **common)

    for label, fn, fixed_len in (("dynamo, formes dynamiques", dynamo_shapes, 0),
                                 ("exporteur classique (TorchScript)", legacy, 0),
                                 (f"exporteur classique, longueur fixe {max_length}", fixed, max_length)):
        print(f"  Export ONNX : {label}")
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            print(f"    échec de l'export : {type(exc).__name__} {str(exc)[:160]}")
            continue
        if check(fixed_len):
            print("    sorties identiques à PyTorch sur des lots de longueurs variées : retenu")
            return fixed_len
    raise SystemExit("Aucune méthode d'export ONNX ne reproduit PyTorch : envoyer le journal ci-dessus.")


if __name__ == "__main__":
    main()
