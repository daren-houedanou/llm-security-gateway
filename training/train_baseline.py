"""Modèle de référence de la couche 2 : n-grammes de caractères hachés + régression logistique.

    python -m training.train_baseline --data data --out models/baseline

Pourquoi le garder à côté de l'encodeur fine-tuné :
* il s'entraîne en une minute sur CPU, sans téléchargement ;
* il donne un point de comparaison honnête (« un modèle simple fait-il déjà le travail ? ») ;
* il sert de mode dégradé si l'encodeur n'est pas disponible.

Les poids sont sauvegardés en .npz (pas de pickle) avec une empreinte SHA-256
vérifiée au chargement.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, f1_score

from gardefou.detectors.normalize import clean
from gardefou.model import LABELS, LinearHashClassifier, _softmax

CFG = {
    "backend": "linear",
    "labels": LABELS,
    "analyzer": "char_wb",
    "ngram_range": [2, 5],
    "n_features": 2 ** 20,
    "word_n_features": 2 ** 18,
    "word_ngram_range": [1, 2],
}


def load(path: Path) -> tuple[list[str], np.ndarray]:
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    return [clean(r["text"]) for r in rows], np.array([LABELS.index(r["label"]) for r in rows])


def threshold_for_fpr(p_risk: np.ndarray, is_normal: np.ndarray, target_fpr: float) -> float:
    """Plus petit seuil qui garde le taux de faux positifs sur le normal sous la cible."""
    neg = np.sort(p_risk[is_normal])[::-1]
    k = int(np.floor(target_fpr * len(neg)))
    return float(min(0.99, max(0.5, neg[k] + 1e-6 if k < len(neg) else 0.5)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="models/baseline")
    ap.add_argument("--target-fpr", type=float, default=0.01,
                    help="taux de faux positifs visé sur le normal de validation pour fixer les seuils")
    args = ap.parse_args()
    data, out = Path(args.data), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    xtr, ytr = load(data / "train.jsonl")
    xva, yva = load(data / "val.jsonl")

    # Hachage : pas de vocabulaire à stocker, mêmes vecteurs à l'entraînement et en production.
    tmp = LinearHashClassifier.__new__(LinearHashClassifier)
    from sklearn.feature_extraction.text import HashingVectorizer
    tmp.vec = HashingVectorizer(analyzer="char_wb", ngram_range=(2, 5), n_features=CFG["n_features"],
                                alternate_sign=False, norm=None, lowercase=True)
    tmp.word_vec = HashingVectorizer(analyzer="word", ngram_range=(1, 2), n_features=CFG["word_n_features"],
                                     alternate_sign=False, norm=None, lowercase=True, token_pattern=r"(?u)\b\w+\b")
    import scipy.sparse as sp
    raw_tr = sp.hstack([tmp.vec.transform(xtr), tmp.word_vec.transform(xtr)]).tocsr()
    idf = TfidfTransformer(sublinear_tf=True).fit(raw_tr).idf_.astype(np.float32)
    tmp.idf = idf
    Xtr, Xva = tmp.features(xtr), tmp.features(xva)

    best = None
    for C in (1.0, 4.0, 16.0):
        clf = LogisticRegression(C=C, max_iter=2000, class_weight="balanced")
        clf.fit(Xtr, ytr)
        f1 = f1_score(yva, clf.predict(Xva), average="macro")
        print(f"C={C:<5} F1 macro (val) = {f1:.4f}")
        if best is None or f1 > best[0]:
            best = (f1, C, clf)
    f1, C, clf = best
    print(f"\nRetenu : C={C}")
    print(classification_report(yva, clf.predict(Xva), target_names=LABELS, digits=4))

    p = _softmax(np.asarray(Xva @ clf.coef_.T + clf.intercept_))
    thresholds = {
        "injection": threshold_for_fpr(p[:, 1], yva == 0, args.target_fpr),
        "sensitive_context": threshold_for_fpr(p[:, 2], yva == 0, args.target_fpr),
    }
    print("Seuils suggérés (FPR cible", args.target_fpr, "):", thresholds)

    np.savez_compressed(out / "weights.npz", coef=clf.coef_.astype(np.float32),
                        intercept=clf.intercept_.astype(np.float32), idf=idf)
    sha = hashlib.sha256((out / "weights.npz").read_bytes()).hexdigest()
    cfg = dict(CFG, C=C, val_macro_f1=round(f1, 4), suggested_thresholds=thresholds,
               files={"weights.npz": sha})
    (out / "gardefou.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    print(f"Modèle écrit dans {out} (weights.npz sha256={sha[:16]}…)")


if __name__ == "__main__":
    main()
