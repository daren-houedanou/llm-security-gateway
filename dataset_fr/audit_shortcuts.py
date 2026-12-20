"""Audit des raccourcis possibles : mots ou paires de mots fréquents qui n'apparaissent (presque)
que dans une seule classe du jeu d'entraînement, sur plusieurs familles de gabarits.

Un modèle peut apprendre ces marqueurs au lieu du sens (« IBAN = sensible », « mon collègue =
sensible », « agent IA = injection » ont été trouvés ainsi). À relancer après tout ajout de gabarits.

    python -m dataset_fr.audit_shortcuts data/train.jsonl
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict

STOP = set("le la les de des du un une et à a en pour que qui il elle est son sa ses sur au aux ce cette "
           "dans par pas ne se tu te ton ta tes je j' mon ma mes nous vous".split())


def audit(rows: list[dict], min_count: int = 40, purity: float = 0.99) -> list[tuple[int, str, str]]:
    df: dict[str, Counter] = defaultdict(Counter)
    fams: dict[str, set] = defaultdict(set)
    for r in rows:
        w = re.findall(r"[a-zàâçéèêëîïôûùüœ']+", r["text"].lower())
        for g in set(w) | {" ".join(w[i:i + 2]) for i in range(len(w) - 1)}:
            df[g][r["label"]] += 1
            fams[g].add(r["family"])
    out = []
    for g, c in df.items():
        n = sum(c.values())
        if n < min_count or g in STOP:
            continue
        lab, k = c.most_common(1)[0]
        if k / n >= purity and len(fams[g]) >= 2:
            out.append((n, g, lab))
    return sorted(out, reverse=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default="data/train.jsonl")
    ap.add_argument("--min-count", type=int, default=40)
    ap.add_argument("--top", type=int, default=40)
    args = ap.parse_args()
    rows = [json.loads(l) for l in open(args.path, encoding="utf-8") if l.strip()]
    found = audit(rows, args.min_count)
    for lab in ("normal", "injection", "sensitive_context"):
        sel = [f"{g} ({n})" for n, g, l in found if l == lab]
        print(f"== {lab} : {len(sel)} marqueurs exclusifs")
        print(", ".join(sel[: args.top]))


if __name__ == "__main__":
    main()
