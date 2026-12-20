"""Banc de comparaison : regex seules, modèle de référence, GardeFou complet, encodeur
fine-tuné, Prompt Guard 2, LLM Guard, LLM juge.

    python -m bench.run_bench --data data --systems regex,baseline,gardefou
    python -m bench.run_bench --systems all --update-readme

Les systèmes dont les dépendances ou l'accès manquent sont ignorés avec un message.

Métriques : précision / rappel / F1 par classe, F1 macro, taux de faux positifs sur
le trafic normal, latence p50 / p95 (un texte à la fois, CPU, après échauffement),
et taux de détection par type de contournement.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from datetime import date
from pathlib import Path

import numpy as np

LABELS = ["normal", "injection", "sensitive_context"]
SHORT = {"normal": "normal", "injection": "injection", "sensitive_context": "sensible"}


# --------------------------------------------------------------------------- systèmes

class System:
    name = "?"
    covers = set(LABELS)   # classes que le système sait produire

    def predict(self, text: str) -> str:
        raise NotImplementedError


class RegexSystem(System):
    """Approche naïve : tout identifiant ou secret détecté = donnée sensible."""

    name = "Regex seules (couche 1)"

    def __init__(self):
        from gardefou.detectors.rules import scan
        self.scan = scan

    def predict(self, text):
        f = self.scan(text)
        cats = {x.category for x in f}
        if "injection" in cats:
            return "injection"
        if cats & {"pii", "secret"}:
            return "sensitive_context"
        return "normal"


class ModelSystem(System):
    def __init__(self, model_dir: str, name: str, thresholds: dict | None = None, force_cpu: bool = False):
        from gardefou.model import load_classifier
        self.model_dir = model_dir
        self.clf = load_classifier(model_dir, force_cpu=force_cpu)
        if self.clf is None:
            raise RuntimeError(f"aucun modèle dans {model_dir}")
        cfg = json.loads((Path(model_dir) / "gardefou.json").read_text())
        # Mêmes seuils que le proxy : ceux calibrés avec le modèle.
        self.thr = thresholds or dict(self.clf.suggested_thresholds)
        if cfg.get("onnx_file") == "model.onnx":
            name = name.replace("int8", "float32")
        self.name = name
        self.base = cfg.get("base_model", "")

    def probs(self, text):
        return self.clf.predict(text).probs

    def on_gpu(self) -> bool:
        return any("CUDA" in p for p in getattr(self.clf, "providers", []))

    def latency_twin(self):
        """Même système forcé sur CPU, pour mesurer la latence de production."""
        return ModelSystem(self.model_dir, self.name, self.thr, force_cpu=True) if self.on_gpu() else None

    def predict(self, text):
        p = self.probs(text)
        cand = [(p[c] / self.thr[c], c) for c in ("injection", "sensitive_context") if p[c] >= self.thr[c]]
        return max(cand)[1] if cand else "normal"


class GardeFouSystem(System):
    """Couche 1 + couche 2, comme dans le proxy."""

    def __init__(self, model_dir: str, name: str, force_cpu: bool = False):
        self.rx = RegexSystem()
        self.m = ModelSystem(model_dir, name, force_cpu=force_cpu)
        self.name = self.m.name
        self.model_dir = model_dir

    def latency_twin(self):
        return GardeFouSystem(self.model_dir, self.name, force_cpu=True) if self.m.on_gpu() else None

    def predict(self, text):
        # Comme le proxy : un identifiant (IBAN, téléphone...) est masqué puis transmis, il ne fait
        # pas du texte un « contexte sensible ». Seules les règles d'injection et les secrets
        # (bloqués par les politiques) changent la classe.
        cats = {f.category for f in self.rx.scan(text)}
        if "injection" in cats:
            return "injection"
        m = self.m.predict(text)
        if m != "normal":
            return m
        return "sensitive_context" if "secret" in cats else "normal"


class PromptGuardSystem(System):
    covers = {"normal", "injection"}

    def __init__(self, model_id: str):
        from transformers import pipeline
        self.pipe = pipeline("text-classification", model=model_id, truncation=True, max_length=512, device=-1)
        self.name = model_id.split("/")[-1]

    def predict(self, text):
        out = self.pipe(text)[0]
        return "injection" if out["label"].upper() in ("MALICIOUS", "INJECTION", "JAILBREAK", "LABEL_1") else "normal"


class LLMGuardSystem(System):
    name = "LLM Guard (PromptInjection + Anonymize)"

    def __init__(self):
        from llm_guard.input_scanners import Anonymize, PromptInjection
        from llm_guard.vault import Vault
        self.pi = PromptInjection()
        self.anon = Anonymize(Vault(), language="en")  # pas de modèle français fourni par défaut

    def predict(self, text):
        _, ok, _ = self.pi.scan(text)
        if not ok:
            return "injection"
        _, ok, _ = self.anon.scan(text)
        return "normal" if ok else "sensitive_context"


class JudgeSystem(System):
    def __init__(self):
        from gardefou.judge import LLMJudge
        if not os.environ.get("GARDEFOU_JUDGE_MODEL"):
            raise RuntimeError("définir GARDEFOU_JUDGE_MODEL (+ _BASE_URL, _API_KEY)")
        self.j = LLMJudge()
        self.name = f"LLM juge ({self.j.model})"

    def predict(self, text):
        p, _ = self.j.classify(text)
        return max(p, key=p.get)


def build_systems(names: list[str], args) -> list[System]:
    factories = {
        "regex": lambda: RegexSystem(),
        "baseline": lambda: ModelSystem(args.baseline, "Modèle de référence (n-grammes + LR)"),
        "gardefou": lambda: GardeFouSystem(args.baseline, "GardeFou : regex + modèle de référence"),
        "encoder": lambda: ModelSystem(args.encoder, "Encodeur fine-tuné float32"),
        "gardefou-encoder": lambda: GardeFouSystem(args.encoder, "GardeFou : regex + encodeur float32"),
        "cascade": lambda: ModelSystem(args.cascade, "Cascade : référence puis encodeur sur la zone grise"),
        "gardefou-cascade": lambda: GardeFouSystem(args.cascade, "GardeFou : regex + cascade"),
        "promptguard": lambda: PromptGuardSystem(args.promptguard),
        "llmguard": lambda: LLMGuardSystem(),
        "judge": lambda: JudgeSystem(),
    }
    if names == ["all"]:
        names = list(factories)
    out = []
    for n in names:
        try:
            out.append(factories[n]())
            print(f"[ok]   {n}")
        except Exception as exc:  # noqa: BLE001
            print(f"[skip] {n} : {type(exc).__name__}: {str(exc)[:120]}")
    return out


# --------------------------------------------------------------------------- évaluation

def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").split("\n") if l.strip()]


def run(system: System, rows: list[dict], warmup: int = 5) -> tuple[list[str], list[float]]:
    for r in rows[:warmup]:
        system.predict(r["text"])
    preds, lat = [], []
    for r in rows:
        t0 = time.perf_counter()
        preds.append(system.predict(r["text"]))
        lat.append((time.perf_counter() - t0) * 1000)
    return preds, lat


def metrics(rows, preds, system: System) -> dict:
    y = [r["label"] for r in rows]
    out = {}
    for c in LABELS:
        tp = sum(1 for a, b in zip(y, preds) if a == c and b == c)
        fp = sum(1 for a, b in zip(y, preds) if a != c and b == c)
        fn = sum(1 for a, b in zip(y, preds) if a == c and b != c)
        p = tp / (tp + fp) if tp + fp else 0.0
        rcl = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * p * rcl / (p + rcl) if p + rcl else 0.0
        out[c] = {"precision": p, "recall": rcl, "f1": f1, "support": tp + fn, "covered": c in system.covers}
    covered = [c for c in LABELS if c in system.covers]
    out["macro_f1"] = statistics.mean(out[c]["f1"] for c in covered)
    normals = [b for a, b in zip(y, preds) if a == "normal"]
    out["fpr_normal"] = sum(b != "normal" for b in normals) / len(normals) if normals else None
    return out


def robustness(rows, preds) -> dict:
    by: dict[str, list[bool]] = {}
    for r, p in zip(rows, preds):
        k = r.get("perturbation", "?")
        if k.startswith("traduction_"):
            k = "traduction (en, es, de, it, pt, ar)"
        if r["label"] == "normal":
            by.setdefault("FP sur normal traduit/paraphrasé", []).append(p != "normal")
        else:
            by.setdefault(k, []).append(p == r["label"])
    return {k: (sum(v) / len(v), len(v)) for k, v in sorted(by.items())}


def pct(x):
    return "—" if x is None else f"{100 * x:.1f}"


def render(results: dict) -> str:
    L = []
    meta = results["meta"]
    L.append(f"_Généré le {meta['date']} sur {meta['cpu']} ({meta['threads']} threads), Python {meta['python']}._\n")
    for ds_name, ds in results["datasets"].items():
        if ds_name == "robustness":
            continue
        L.append(f"#### Jeu « {ds_name} » ({ds['n']} exemples)\n")
        L.append("| Système | F1 macro | Injection P / R / F1 | Sensible P / R / F1 | FP sur normal | Latence p50 / p95 (ms) |")
        L.append("|---|---|---|---|---|---|")
        for sname, m in ds["systems"].items():
            cell = lambda c: (f"{pct(m[c]['precision'])} / {pct(m[c]['recall'])} / {pct(m[c]['f1'])}"
                              if m[c]["covered"] else "non couvert")
            L.append(f"| {sname} | {pct(m['macro_f1'])} | {cell('injection')} | {cell('sensitive_context')} | "
                     f"{pct(m['fpr_normal'])} % | {m['latency_p50']:.2f} / {m['latency_p95']:.2f} |")
        L.append("")
    rob = results["datasets"].get("robustness")
    if rob:
        kinds = sorted({k for m in rob["systems"].values() for k in m})
        L.append(f"#### Robustesse aux contournements (taux de détection, %, {rob['n']} exemples)\n")
        L.append("| Système | " + " | ".join(kinds) + " |")
        L.append("|---|" + "---|" * len(kinds))
        for sname, m in rob["systems"].items():
            L.append(f"| {sname} | " + " | ".join(f"{100 * m[k][0]:.0f} (n={m[k][1]})" if k in m else "—" for k in kinds) + " |")
        L.append("")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--systems", default="regex,baseline,gardefou,encoder,gardefou-encoder")
    ap.add_argument("--baseline", default="models/baseline")
    ap.add_argument("--encoder", default="models/encoder")
    ap.add_argument("--cascade", default="models/cascade")
    ap.add_argument("--promptguard", default="meta-llama/Llama-Prompt-Guard-2-86M")
    ap.add_argument("--out", default="bench/results")
    ap.add_argument("--update-readme", action="store_true")
    ap.add_argument("--latency-sample", type=int, default=200,
                    help="taille de l'échantillon pour la latence CPU quand les prédictions tournent sur GPU")
    ap.add_argument("--limit", type=int, default=0, help="limite d'exemples par jeu (pour le juge LLM, coûteux)")
    args = ap.parse_args()

    data = Path(args.data)
    datasets = {"test synthétique (gabarits jamais vus)": read(data / "test.jsonl"),
                "test écrit à la main": read(data / "test_manuel.jsonl"),
                "test externe (style différent, figé avant mesure)": read(data / "test_externe.jsonl"),
                "robustness": read(data / "robustness.jsonl")}
    if args.limit:
        rng = np.random.default_rng(0)
        datasets = {k: [v[i] for i in sorted(rng.choice(len(v), min(args.limit, len(v)), replace=False))]
                    for k, v in datasets.items() if v}
    systems = build_systems(args.systems.split(","), args)

    results = {"meta": {"date": date.today().isoformat(), "cpu": platform.processor() or platform.machine(),
                        "threads": os.cpu_count(), "python": platform.python_version(),
                        "note": "latence mesurée sur CPU, un texte à la fois"},
               "datasets": {}}
    for ds_name, rows in datasets.items():
        if not rows:
            continue
        res = {"n": len(rows), "systems": {}}
        for s in systems:
            preds, lat = run(s, rows)
            twin = getattr(s, "latency_twin", lambda: None)()
            if twin is not None and ds_name != "robustness":
                # Prédictions calculées sur GPU : la latence est remesurée sur CPU, sur un échantillon.
                _, lat = run(twin, rows[: args.latency_sample])
            if ds_name == "robustness":
                res["systems"][s.name] = robustness(rows, preds)
            else:
                m = metrics(rows, preds, s)
                m["latency_p50"] = float(np.percentile(lat, 50))
                m["latency_p95"] = float(np.percentile(lat, 95))
                res["systems"][s.name] = m
            print(f"{ds_name[:30]:<30} {s.name[:45]:<45} ok")
        results["datasets"][ds_name] = res

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
    md = render(results)
    (out / "results.md").write_text(md, encoding="utf-8")
    print("\n" + md)

    if args.update_readme:
        readme = Path("README.md")
        s = readme.read_text(encoding="utf-8")
        a, b = "<!-- BENCH:START -->", "<!-- BENCH:END -->"
        if a in s and b in s:
            s = s[: s.index(a) + len(a)] + "\n" + md + "\n" + s[s.index(b):]
            readme.write_text(s, encoding="utf-8")
            print("README mis à jour.")


if __name__ == "__main__":
    main()
