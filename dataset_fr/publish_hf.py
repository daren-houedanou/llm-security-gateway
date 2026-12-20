"""Publie le jeu de données sur le Hub Hugging Face.

    huggingface-cli login
    python -m dataset_fr.publish_hf --repo <votre-compte>/gardefou-fr --data data

Publie train / validation / test / test_manuel / robustness avec la fiche du jeu
(dataset_fr/DATASET_CARD.md). Le dépôt est créé privé : passez-le en public
depuis le Hub une fois la fiche relue.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    from datasets import Dataset, DatasetDict
    from huggingface_hub import HfApi

    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--data", default="data")
    args = ap.parse_args()
    d = Path(args.data)
    files = {"train": "train.jsonl", "validation": "val.jsonl", "test": "test.jsonl",
             "test_manuel": "test_manuel.jsonl", "test_externe": "test_externe.jsonl", "robustness": "robustness.jsonl"}
    # Colonnes communes à toutes les parties (le visualiseur du Hub l'exige).
    import json
    labels = ["normal", "injection", "sensitive_context"]
    cols = ["text", "label", "label_id", "family", "source", "lang", "perturbation"]

    def load(path: Path) -> Dataset:
        rows = []
        for line in path.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            x = json.loads(line)
            x.setdefault("label_id", labels.index(x["label"]))
            x.setdefault("lang", "fr")
            x.setdefault("perturbation", "")
            x["family"] = str(x.get("family") or "")
            x["source"] = str(x.get("source") or "")
            rows.append({c: x[c] for c in cols})
        return Dataset.from_list(rows)

    dd = DatasetDict({k: load(d / v) for k, v in files.items() if (d / v).exists()})
    print(dd)
    if set(dd["train"]["source"]) - {"synthetic", "handwritten"}:
        print("Attention : la partie train contient des exemples publics traduits ; vérifiez leurs licences "
              "avant de publier (relancer `python -m dataset_fr.build` sans data/public_traduit.jsonl pour les exclure).")
    dd.push_to_hub(args.repo, private=True)
    HfApi().upload_file(path_or_fileobj=str(Path(__file__).parent / "DATASET_CARD.md"),
                        path_in_repo="README.md", repo_id=args.repo, repo_type="dataset")
    print(f"Publié (privé) : https://huggingface.co/datasets/{args.repo}")


if __name__ == "__main__":
    main()
