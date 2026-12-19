"""Couche 2 : classifieur à 3 classes (normal / injection / donnée sensible contextuelle).

Deux moteurs, choisis par le ``gardefou.json`` du dossier modèle :

* ``encoder`` : encodeur fine-tuné (CamemBERT v2, mDeBERTa-v3...) exporté en
  ONNX et quantifié int8. C'est la cible du projet (voir training/train_encoder.py).
* ``linear`` : n-grammes de caractères hachés + régression logistique. Modèle de
  référence entraînable en une minute sur CPU, sans téléchargement. Il permet de
  faire tourner toute la chaîne et sert de point de comparaison.

Aucun des deux formats n'utilise pickle : on ne charge que des poids numériques
(npz / ONNX) et du JSON.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .detectors.normalize import clean, decode_blobs, derived_texts

LABELS = ["normal", "injection", "sensitive_context"]


@dataclass
class Prediction:
    probs: dict[str, float]
    latency_ms: float

    @property
    def label(self) -> str:
        return max(self.probs, key=self.probs.get)


def _softmax(x: np.ndarray) -> np.ndarray:
    x = x - x.max(axis=-1, keepdims=True)
    e = np.exp(x)
    return e / e.sum(axis=-1, keepdims=True)


def chunk_text(text: str, size: int, overlap: int, max_chunks: int) -> list[str]:
    """Découpe un long texte en fenêtres qui se chevauchent.

    Une injection cachée au milieu d'un long document ne doit pas être diluée.
    Au-delà de ``max_chunks`` fenêtres, on garde le début, la fin et des
    fenêtres réparties uniformément (borne la latence).
    """
    if len(text) <= size:
        return [text]
    step = max(1, size - overlap)
    starts = list(range(0, len(text) - overlap, step))
    if len(starts) > max_chunks:
        idx = np.linspace(0, len(starts) - 1, max_chunks).round().astype(int)
        starts = [starts[i] for i in sorted(set(idx))]
    return [text[s:s + size] for s in starts]


class BaseClassifier:
    labels: list[str] = LABELS
    suggested_thresholds: dict[str, float] = {"injection": 0.85, "sensitive_context": 0.85}
    chunk_chars = 1200
    chunk_overlap = 200
    max_chunks = 8

    def _predict_batch(self, texts: list[str]) -> np.ndarray:  # (n, 3) probabilités
        raise NotImplementedError

    def predict(self, text: str) -> Prediction:
        t0 = time.perf_counter()
        base = clean(text)
        pieces = chunk_text(base, self.chunk_chars, self.chunk_overlap, self.max_chunks)
        # Les charges utiles encodées en base64 sont décodées et classées aussi.
        pieces += decode_blobs(base)[:4]
        # Vues anti-contournement (leet, lettres espacées), seulement si le texte en a l'allure.
        pieces += [t for _, t in derived_texts(base)][:2]
        probs = self._predict_batch(pieces)
        # Agrégation : maximum sur les classes à risque, normal = complément.
        agg = probs.max(axis=0)
        risk = agg[1:]
        normal = max(0.0, 1.0 - risk.max()) if len(pieces) > 1 else float(probs[0, 0])
        out = {self.labels[0]: float(normal)}
        out.update({self.labels[i + 1]: float(r) for i, r in enumerate(risk)})
        return Prediction(out, (time.perf_counter() - t0) * 1000)


class LinearHashClassifier(BaseClassifier):
    def __init__(self, model_dir: Path, cfg: dict):
        from sklearn.feature_extraction.text import HashingVectorizer

        w = np.load(model_dir / "weights.npz")
        self.coef = w["coef"].astype(np.float32)        # (3, n_features)
        self.intercept = w["intercept"].astype(np.float32)
        self.idf = w["idf"].astype(np.float32)
        self.labels = cfg.get("labels", LABELS)
        self.vec = HashingVectorizer(
            analyzer=cfg.get("analyzer", "char_wb"),
            ngram_range=tuple(cfg.get("ngram_range", (2, 5))),
            n_features=int(cfg["n_features"]),
            alternate_sign=False, norm=None, lowercase=True,
        )
        self.word_vec = None
        if cfg.get("word_n_features"):
            self.word_vec = HashingVectorizer(
                analyzer="word", ngram_range=tuple(cfg.get("word_ngram_range", (1, 2))),
                n_features=int(cfg["word_n_features"]), alternate_sign=False, norm=None,
                lowercase=True, token_pattern=r"(?u)\b\w+\b",
            )

    def features(self, texts: list[str]):
        import scipy.sparse as sp
        from sklearn.preprocessing import normalize

        x = self.vec.transform(texts)
        if self.word_vec is not None:
            x = sp.hstack([x, self.word_vec.transform(texts)]).tocsr()
        x = x.multiply(self.idf).tocsr()
        x.data = np.log1p(x.data)  # sublinear tf
        return normalize(x)

    def _predict_batch(self, texts: list[str]) -> np.ndarray:
        x = self.features(texts)
        logits = x @ self.coef.T + self.intercept
        return _softmax(np.asarray(logits))


class OnnxEncoderClassifier(BaseClassifier):
    def __init__(self, model_dir: Path, cfg: dict):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.labels = cfg.get("labels", LABELS)
        self.max_length = int(cfg.get("max_length", 256))
        self.chunk_chars = int(cfg.get("chunk_chars", self.max_length * 4))
        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tok.enable_truncation(self.max_length)
        fixed = int(cfg.get("fixed_length", 0) or 0)  # graphe ONNX exporté à longueur fixe
        self.tok.enable_padding(pad_id=int(cfg.get("pad_id", 0)), pad_token=cfg.get("pad_token", "<pad>"),
                                length=fixed or None)
        so = ort.SessionOptions()
        so.intra_op_num_threads = int(cfg.get("threads", 0)) or 0
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        onnx_file = cfg.get("onnx_file", "model.int8.onnx")
        # GARDEFOU_ORT_PROVIDERS=CUDAExecutionProvider,CPUExecutionProvider pour évaluer vite sur GPU
        # (la production et les mesures de latence restent sur CPU).
        providers = cfg.get("providers") or os.environ.get("GARDEFOU_ORT_PROVIDERS", "CPUExecutionProvider").split(",")
        providers = [p for p in providers if p in ort.get_available_providers()] or ["CPUExecutionProvider"]
        self.sess = ort.InferenceSession(str(model_dir / onnx_file), so, providers=providers)
        self.providers = self.sess.get_providers()
        self.input_names = {i.name for i in self.sess.get_inputs()}

    def _predict_batch(self, texts: list[str]) -> np.ndarray:
        enc = self.tok.encode_batch(texts)
        feeds = {
            "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
        }
        if "token_type_ids" in self.input_names:
            feeds["token_type_ids"] = np.array([e.type_ids for e in enc], dtype=np.int64)
        logits = self.sess.run(None, {k: v for k, v in feeds.items() if k in self.input_names})[0]
        return _softmax(logits)


class CascadeClassifier(BaseClassifier):
    """Filtrage en pyramide : modèle rapide d'abord, encodeur seulement sur la zone grise.

    Chaque modèle garde ses propres seuils calibrés. Pour les combiner, chaque probabilité est
    ramenée sur une échelle commune où 0,5 correspond au seuil du modèle (monotone : un score
    dépasse 0,5 si et seulement si le modèle d'origine dépasse son seuil). Le score final d'une
    classe est le maximum des deux modèles (union des détections).

    L'encodeur n'est appelé que si le modèle rapide n'a rien détecté mais qu'un de ses scores
    dépasse ``gray_low`` fois son seuil : sur nos jeux de validation, cela évite l'encodeur pour
    environ 70 % des textes, sans perte de F1 mesurable.
    """

    suggested_thresholds = {"injection": 0.5, "sensitive_context": 0.5}

    def __init__(self, primary: BaseClassifier, secondary: BaseClassifier, gray_low: float = 0.5):
        self.primary, self.secondary, self.gray_low = primary, secondary, float(gray_low)
        self.labels = primary.labels
        self.providers = getattr(secondary, "providers", [])
        self.calls = 0       # nombre d'appels à l'encodeur (pour le tableau de bord / le banc)
        self.total = 0

    @staticmethod
    def _rescale(p: float, thr: float) -> float:
        thr = min(max(thr, 1e-6), 1 - 1e-6)
        return 0.5 * p / thr if p < thr else 0.5 + 0.5 * (p - thr) / (1 - thr)

    def _scores(self, clf: BaseClassifier, pred: "Prediction") -> dict[str, float]:
        thr = clf.suggested_thresholds
        return {c: self._rescale(pred.probs[c], thr[c]) for c in self.labels[1:]}

    def predict(self, text: str) -> Prediction:
        t0 = time.perf_counter()
        self.total += 1
        s1 = self._scores(self.primary, self.primary.predict(text))
        top = max(s1.values())
        scores = s1
        # 0,5 = seuil ; gray_low * 0,5 = début de la zone grise du modèle rapide.
        if top < 0.5 and top >= 0.5 * self.gray_low:
            self.calls += 1
            s2 = self._scores(self.secondary, self.secondary.predict(text))
            scores = {c: max(s1[c], s2[c]) for c in s1}
        out = {self.labels[0]: max(0.0, 1.0 - max(scores.values()))}
        out.update(scores)
        return Prediction(out, (time.perf_counter() - t0) * 1000)


class IntegrityError(RuntimeError):
    pass


def verify_files(model_dir: Path, cfg: dict) -> None:
    """Vérifie l'empreinte SHA-256 des fichiers du modèle (chaîne d'approvisionnement).

    Un modèle modifié après l'audit (poids empoisonnés, fichier remplacé) est refusé.
    """
    import hashlib

    for name, expected in (cfg.get("files") or {}).items():
        got = hashlib.sha256((model_dir / name).read_bytes()).hexdigest()
        if got != expected:
            raise IntegrityError(f"Empreinte invalide pour {name} : {got[:16]}… au lieu de {expected[:16]}…")


def load_classifier(model_dir: str | Path | None, force_cpu: bool = False) -> BaseClassifier | None:
    if not model_dir:
        return None
    p = Path(model_dir)
    cfg_file = p / "gardefou.json"
    if not cfg_file.exists():
        return None
    cfg = json.loads(cfg_file.read_text())
    verify_files(p, cfg)
    if force_cpu:
        cfg["providers"] = ["CPUExecutionProvider"]
    backend = cfg.get("backend", "linear")
    if backend == "linear":
        clf: BaseClassifier = LinearHashClassifier(p, cfg)
    elif backend == "encoder":
        clf = OnnxEncoderClassifier(p, cfg)
    elif backend == "cascade":
        # {"backend": "cascade", "primary": "../baseline", "secondary": "../encoder", "gray_low": 0.5}
        prim = load_classifier(p / cfg["primary"], force_cpu)
        sec = load_classifier(p / cfg["secondary"], force_cpu)
        if prim is None:
            raise ValueError(f"Cascade : modèle principal introuvable ({cfg['primary']})")
        if sec is None:  # mode dégradé : sans encodeur, on garde le modèle rapide seul
            return prim
        return CascadeClassifier(prim, sec, cfg.get("gray_low", 0.5))
    else:
        raise ValueError(f"Moteur de modèle inconnu : {backend}")
    if cfg.get("suggested_thresholds"):
        clf.suggested_thresholds = dict(cfg["suggested_thresholds"])
    return clf
