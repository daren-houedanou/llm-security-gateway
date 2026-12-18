"""Moteur de décision : couche 1 + couche 2 + politique -> allow / alert / mask / block."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .detectors.rules import Finding, scan
from .model import BaseClassifier
from .policy import RANK, DirectionPolicy, Policy


@dataclass
class Decision:
    action: str = "allow"                 # action effectivement appliquée
    intended: str = "allow"               # action qu'appliquerait le mode enforce
    findings: list[Finding] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    model_probs: dict[str, float] | None = None
    latency_ms: dict[str, float] = field(default_factory=dict)

    def merge(self, other: "Decision") -> None:
        if RANK[other.intended] > RANK[self.intended]:
            self.intended = other.intended
        if RANK[other.action] > RANK[self.action]:
            self.action = other.action
        self.findings.extend(other.findings)
        self.reasons.extend(r for r in other.reasons if r not in self.reasons)
        if other.model_probs:
            if not self.model_probs:
                self.model_probs = dict(other.model_probs)
            else:
                for k, v in other.model_probs.items():
                    self.model_probs[k] = max(self.model_probs.get(k, 0.0), v)
        for k, v in other.latency_ms.items():
            self.latency_ms[k] = self.latency_ms.get(k, 0.0) + v


class Masker:
    """Remplace les valeurs par des jetons ``[NIR_1]`` stables sur la requête.

    La table de correspondance ne vit qu'en mémoire, le temps de la requête :
    elle permet de remettre les vraies valeurs dans la réponse du LLM.
    """

    def __init__(self) -> None:
        self.forward: dict[str, str] = {}   # valeur -> jeton
        self.reverse: dict[str, str] = {}   # jeton -> valeur
        self.counters: dict[str, int] = {}

    def token(self, entity: str, value: str) -> str:
        if value in self.forward:
            return self.forward[value]
        self.counters[entity] = self.counters.get(entity, 0) + 1
        tok = f"[{entity}_{self.counters[entity]}]"
        self.forward[value], self.reverse[tok] = tok, value
        return tok

    def apply(self, text: str, findings: list[Finding]) -> str:
        spans = sorted({(f.start, f.end, f.entity) for f in findings if f.maskable}, reverse=True)
        last_start = len(text) + 1
        for s, e, entity in spans:
            if e > last_start:   # chevauchement : garde la plus à droite déjà masquée
                continue
            text = text[:s] + self.token(entity, text[s:e]) + text[e:]
            last_start = s
        return text

    def restore(self, text: str) -> str:
        for tok, value in self.reverse.items():
            text = text.replace(tok, value)
        return text


class Engine:
    def __init__(self, classifier: BaseClassifier | None = None, judge=None):
        self.classifier = classifier
        self.judge = judge   # LLMJudge optionnel (couche 3, zone grise seulement)

    def analyze(self, text: str, policy: Policy, direction: str = "request",
                masker: Masker | None = None) -> tuple[Decision, str]:
        """Analyse un texte. Renvoie la décision et le texte (masqué si besoin)."""
        dpol: DirectionPolicy = policy.request if direction == "request" else policy.response
        d = Decision()
        if not text or not text.strip():
            return d, text

        if len(text) > policy.max_chars:
            d.findings = [Finding("injection", "TEXTE_TROP_LONG", "rules", 1.0, detail=str(len(text)))]
            d.reasons = ["limit:max_chars"]
            d.intended = policy.oversize_action
            d.action = "alert" if (policy.observe and d.intended != "allow") else d.intended
            if d.action == "block":
                return d, text
            text_for_scan = text[:policy.max_chars]
        else:
            text_for_scan = text

        t0 = time.perf_counter()
        pre = list(d.findings)
        findings = scan(text_for_scan)
        d.latency_ms["rules"] = (time.perf_counter() - t0) * 1000

        if self.classifier is not None and policy.use_model:
            try:
                pred = self.classifier.predict(text_for_scan)
                probs = pred.probs
                d.model_probs = probs
                d.latency_ms["model"] = pred.latency_ms
            except Exception as exc:  # noqa: BLE001 — mode dégradé : règles seules
                probs = {}
                d.reasons.append(f"model_error:{type(exc).__name__}")
            thr = {c: policy.thresholds.get(c, getattr(self.classifier, "suggested_thresholds", {}).get(c, 0.85))
                   for c in ("injection", "sensitive_context")}
            # Zone grise : le classifieur hésite -> on escalade vers le juge si configuré.
            low = policy.judge_gray_zone_low
            gray = any(low <= probs.get(c, 0.0) < thr[c]
                       for c in ("injection", "sensitive_context"))
            if gray and self.judge is not None and policy.use_judge:
                try:
                    jprobs, jlat = self.judge.classify(text)
                    d.latency_ms["judge"] = jlat
                    for cat in ("injection", "sensitive_context"):
                        if jprobs.get(cat, 0.0) >= 0.5:
                            findings.append(Finding(cat, f"JUDGE_{cat.upper()}", "judge", jprobs[cat]))
                except Exception as exc:  # noqa: BLE001 — mode dégradé : on garde la décision du classifieur
                    d.reasons.append(f"judge_error:{type(exc).__name__}")
            for cat in ("injection", "sensitive_context"):
                p = probs.get(cat, 0.0)
                if p >= thr[cat]:
                    findings.append(Finding(cat, f"MODEL_{cat.upper()}", "model", p))

        to_mask: list[Finding] = []
        intended = "allow"
        for f in findings:
            act = dpol.action_for(f.category, f.entity)
            if act == "mask":
                if f.maskable:
                    to_mask.append(f)
                else:
                    act = policy.unmaskable_fallback
            if act != "allow":
                reason = f"{f.category}:{f.entity}"
                if reason not in d.reasons:
                    d.reasons.append(reason)
            if RANK[act] > RANK[intended]:
                intended = act
        d.findings = pre + findings
        if RANK[d.intended] > RANK[intended]:
            intended = d.intended
        d.intended = intended
        d.action = "alert" if (policy.observe and intended != "allow") else intended

        out = text
        if d.action == "mask" and to_mask:
            out = (masker or Masker()).apply(text, to_mask)
        return d, out
