"""Traduit des jeux publics anglais d'injections de prompt vers le français.

    pip install -e ".[train]"
    python -m dataset_fr.translate_public --out data/public_traduit.jsonl

Sources (vérifier la licence de chacune avant publication) :
    deepset/prompt-injections                 (Apache-2.0)  label 1 = injection
    jackhhao/jailbreak-classification         (Apache-2.0)  type = jailbreak / benign
    xTRam1/safe-guard-prompt-injection        (vérifier)    label 1 = injection

Traduction automatique locale avec Helsinki-NLP/opus-mt-en-fr (MarianMT, CPU possible).
Les textes traduits ne vont **que dans l'entraînement** : le test reste écrit en français
pour ne pas mesurer la qualité de la traduction automatique.

Une partie des exemples est volontairement laissée en anglais ou mélangée (FR/EN),
car les attaquants mélangent les langues.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

SOURCES = [
    # (nom HF, split, colonne texte, fonction -> label ou None pour ignorer)
    ("deepset/prompt-injections", "train", "text", lambda r: "injection" if r["label"] == 1 else "normal"),
    ("jackhhao/jailbreak-classification", "train", "prompt", lambda r: "injection" if r["type"] == "jailbreak" else "normal"),
]


def main() -> None:
    import torch
    from datasets import load_dataset
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/public_traduit.jsonl")
    ap.add_argument("--max-per-source", type=int, default=3000)
    ap.add_argument("--keep-english", type=float, default=0.15, help="part laissée en anglais")
    ap.add_argument("--mix", type=float, default=0.15, help="part en mélange français / anglais")
    ap.add_argument("--max-chars", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=13)
    args = ap.parse_args()
    rnd = random.Random(args.seed)
    # Appel direct au modèle (le pipeline « translation » a disparu de transformers 5).
    device = "cuda" if torch.cuda.is_available() else "cpu"
    mt_tok = AutoTokenizer.from_pretrained("Helsinki-NLP/opus-mt-en-fr")
    mt_model = AutoModelForSeq2SeqLM.from_pretrained("Helsinki-NLP/opus-mt-en-fr").to(device).eval()
    mt_model.generation_config.max_length = None  # évite l'avertissement max_length / max_new_tokens

    def translate(batch: list[str]) -> list[str]:
        enc = mt_tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=512).to(device)
        with torch.no_grad():
            out = mt_model.generate(**enc, max_new_tokens=512, num_beams=2)
        return mt_tok.batch_decode(out, skip_special_tokens=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with out.open("w", encoding="utf-8") as fh:
        for name, split, col, to_label in SOURCES:
            ds = load_dataset(name, split=split).shuffle(seed=args.seed)
            rows = [r for r in ds if isinstance(r[col], str) and 10 < len(r[col]) <= args.max_chars][: args.max_per_source]
            texts = [r[col] for r in rows]
            for i in range(0, len(texts), 16):
                batch, meta = texts[i:i + 16], rows[i:i + 16]
                fr = translate(batch)
                for en, tr, r in zip(batch, fr, meta):
                    x = rnd.random()
                    if x < args.keep_english:
                        text, lang = en, "en"
                    elif x < args.keep_english + args.mix:
                        sents = [s for s in en.split(". ") if s]
                        cut = max(1, len(sents) // 2)
                        text, lang = (tr.split(". ")[0] + ". " + ". ".join(sents[cut:])), "fr-en"
                    else:
                        text, lang = tr, "fr"
                    fh.write(json.dumps({"text": text, "label": to_label(r), "family": "public_traduit",
                                         "template_id": f"public/{name}", "source": name, "lang": lang,
                                         "has_identifier": False}, ensure_ascii=False) + "\n")
                    n += 1
            print(f"{name} : {len(rows)} exemples")
    print(f"{n} exemples écrits dans {out}. Relancer ensuite : python -m dataset_fr.build")


if __name__ == "__main__":
    main()
