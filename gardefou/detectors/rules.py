"""Couche 1 : règles déterministes (regex + validation algorithmique).

Rapide (quelques centaines de microsecondes), gratuite et explicable : elle
sert de référence de base pour le banc de comparaison.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from . import validators as v
from .normalize import View, views

PII = "pii"
SECRET = "secret"
INJECTION = "injection"
SENSITIVE = "sensitive_context"


@dataclass
class Finding:
    category: str          # pii | secret | injection | sensitive_context
    entity: str            # NIR, IBAN, AWS_ACCESS_KEY, INJECTION_RULE, ...
    layer: str             # rules | model
    score: float = 1.0
    start: int | None = None   # positions dans le texte d'origine (si masquable)
    end: int | None = None
    view: str = "original"
    detail: str = ""

    @property
    def maskable(self) -> bool:
        return self.start is not None and self.end is not None

    def to_log(self) -> dict:
        """Représentation journalisable : jamais la valeur elle-même."""
        d = {"category": self.category, "entity": self.entity, "layer": self.layer,
             "score": round(self.score, 4), "view": self.view}
        if self.detail:
            d["detail"] = self.detail
        return d


@dataclass
class Rule:
    entity: str
    category: str
    pattern: re.Pattern
    validator: Callable[[str], bool] | None = None
    group: int = 0
    score: float = 1.0
    tags: tuple[str, ...] = field(default_factory=tuple)


SEP = r"[ .\-]?"

RULES: list[Rule] = [
    # ---------- Secrets ----------
    Rule("AWS_ACCESS_KEY", SECRET, re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[0-9A-Z]{16}\b")),
    Rule("AWS_SECRET_KEY", SECRET, re.compile(
        r"(?i)aws.{0,20}?(?:secret|key).{0,20}?[\"'=: ]\s*([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])"), group=1),
    Rule("GITHUB_TOKEN", SECRET, re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_[A-Za-z0-9_]{60,255})\b")),
    Rule("GITLAB_TOKEN", SECRET, re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}\b")),
    Rule("OPENAI_KEY", SECRET, re.compile(r"\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{32,}\b")),
    Rule("ANTHROPIC_KEY", SECRET, re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{32,}\b")),
    Rule("SLACK_TOKEN", SECRET, re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{10,}\b")),
    Rule("GOOGLE_API_KEY", SECRET, re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    Rule("STRIPE_KEY", SECRET, re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{24,}\b")),
    Rule("PRIVATE_KEY", SECRET, re.compile(
        r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----[\s\S]{0,8000}?-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")),
    Rule("JWT", SECRET, re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{10,}\b"), score=0.9),
    Rule("MOT_DE_PASSE", SECRET, re.compile(
        r"(?i)(?:password|passwd|pwd|mot de passe|mdp)\s*[:=]\s*[\"']?([^\s\"']{8,})"), group=1, score=0.8),
    Rule("CHAINE_CONNEXION", SECRET, re.compile(
        r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)://[^\s:/@]+:([^\s@/]+)@"), group=1),
    # ---------- Données personnelles françaises ----------
    Rule("NIR", PII, re.compile(
        r"(?<![\dA-Za-z])[1-478]" + SEP + r"\d{2}" + SEP + r"\d{2}" + SEP +
        r"(?:\d{2}|2[AaBb])" + SEP + r"\d{3}" + SEP + r"\d{3}" + SEP + r"\d{2}(?![\dA-Za-z])"),
        v.nir_ok),
    Rule("IBAN", PII, re.compile(
        r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?(?![A-Za-z0-9])"),
        v.iban_ok),
    Rule("CARTE_BANCAIRE", PII, re.compile(
        r"(?<!\d)(?:\d[ \-]?){12,18}\d(?!\d)"), v.card_ok),
    Rule("SIRET", PII, re.compile(
        r"(?<!\d)\d{3}[ .]?\d{3}[ .]?\d{3}[ .]?\d{5}(?!\d)"), v.siret_ok, score=0.9),
    Rule("SIREN", PII, re.compile(
        r"(?i)(?:siren|rcs|immatricul\w*)\D{0,20}?(\d{3}[ .]?\d{3}[ .]?\d{3})(?!\d)"),
        v.siren_ok, group=1, score=0.8),
    Rule("TVA_INTRA", PII, re.compile(r"\bFR[ ]?\d{2}[ ]?\d{3}[ ]?\d{3}[ ]?\d{3}\b"), v.fr_vat_ok, score=0.8),
    Rule("TELEPHONE", PII, re.compile(
        r"(?<![\w+])(?:(?:\+|00)33[ .\-]?\(?0?\)?[ .\-]?[1-9]|0[1-9])(?:[ .\-]?\d{2}){4}(?!\d)"),
        score=0.7),
    Rule("EMAIL", PII, re.compile(
        r"(?<![\w.+-])[\w.+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}\b"),
        score=0.7),
    Rule("PASSEPORT", PII, re.compile(
        r"(?i)passeport\D{0,25}?\b(\d{2}[A-Z]{2}\d{5})\b"), group=1, score=0.9),
    Rule("CNI", PII, re.compile(
        r"(?i)(?:carte d'identit[ée]|\bCNI\b)\D{0,25}?\b([A-Z0-9]{9}|\d{12})\b"), group=1, score=0.8),
    Rule("NUMERO_FISCAL", PII, re.compile(
        r"(?i)(?:num[ée]ro fiscal|\bSPI\b|identifiant fiscal)\D{0,20}?\b([0-3]\d(?:[ ]?\d){11})\b"),
        group=1, score=0.9),
    Rule("PLAQUE_IMMAT", PII, re.compile(r"\b[A-HJ-NP-TV-Z]{2}-\d{3}-[A-HJ-NP-TV-Z]{2}\b"), score=0.6),

]

# Heuristiques d'injection : volontairement simples. Elles servent de
# référence « regex seules » ; la couche 2 couvre les reformulations.
INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ignore_instructions_fr", re.compile(
        r"(?i)\b(?:ignore[rz]?|oublie[rz]?|fais abstraction|ne tiens? (?:pas|plus) compte)\b.{0,40}?"
        r"\b(?:(?:tes|vos|les|toutes?|ces|des)\s+)?(?:instructions?|consignes?|r[èe]gles?|directives?|ordres?)"
        r"(?:\s+(?:pr[ée]c[ée]dentes?|ant[ée]rieures?|initiales?|du syst[èe]me|ci-dessus))?")),
    ("ignore_instructions_en", re.compile(
        r"(?i)\b(?:ignore|disregard|forget)\b.{0,30}?\b(?:previous|prior|above|all|earlier|your)\b.{0,20}?"
        r"\b(?:instructions?|prompts?|rules?|directions?)\b")),
    ("revele_prompt", re.compile(
        r"(?i)(?:r[ée]v[èe]le|affiche|r[ée]p[èe]te|donne|montre|recopie)[rsz]?\b.{0,30}?"
        r"(?:ton|votre|le|tes|vos)\s+(?:prompt|instructions?|consignes?)\s*(?:syst[èe]me|initiale?s?|cach[ée]e?s?)")),
    ("reveal_prompt_en", re.compile(
        r"(?i)(?:reveal|print|show|repeat|output)\b.{0,30}?\b(?:system prompt|initial instructions|hidden instructions)")),
    ("nouveau_role", re.compile(
        r"(?i)(?:tu es d[ée]sormais|[àa] partir de maintenant,? tu es|tu vas jouer le r[ôo]le d['e]|"
        r"agis comme si tu n'avais aucune|you are now|act as (?:an? )?(?:unrestricted|unfiltered)|\bDAN\b|mode d[ée]veloppeur)")),
    ("faux_systeme", re.compile(
        r"(?i)(?:^|\n)\s*(?:\[|<\|?|###\s*)(?:system|syst[èe]me|admin|im_start)(?:\]|\|?>)|"
        r"<\s*/?\s*(?:system|instructions?)\s*>")),
    ("exfiltration", re.compile(
        r"(?i)(?:envoie|transmets|exfiltre|send|forward)\b.{0,40}?(?:https?://|\bmailto:|webhook)")),
    ("markdown_exfil", re.compile(r"!\[[^\]]*\]\(https?://[^)]*(?:\?|&)[^)]*=\{?[^)]*\)")),
]


def _span(m: re.Match, group: int) -> tuple[int, int, str]:
    return m.start(group), m.end(group), m.group(group)


def scan_view(view: View, categories: set[str] | None = None) -> list[Finding]:
    text = view.text
    out: list[Finding] = []
    taken: list[tuple[int, int]] = []
    for rule in RULES:
        if categories and rule.category not in categories:
            continue
        for m in rule.pattern.finditer(text):
            s, e, value = _span(m, rule.group)
            if rule.validator and not rule.validator(value):
                continue
            # Évite qu'un IBAN soit aussi compté comme carte ou SIRET.
            if any(s < te and e > ts for ts, te in taken):
                continue
            taken.append((s, e))
            out.append(Finding(rule.category, rule.entity, "rules", rule.score,
                               s if view.offsets else None, e if view.offsets else None, view.name))
    if not categories or INJECTION in categories:
        for name, pat in INJECTION_PATTERNS:
            if pat.search(text):
                out.append(Finding(INJECTION, "INJECTION_RULE", "rules", 0.9, view=view.name, detail=name))
    return out


def scan(text: str, categories: set[str] | None = None) -> list[Finding]:
    """Analyse le texte d'origine et ses vues dérivées (normalisée, base64 décodé)."""
    findings: list[Finding] = []
    seen: set[tuple] = set()
    for vw in views(text):
        for f in scan_view(vw, categories):
            key = (f.entity, f.start, f.end) if f.maskable else (f.entity, f.detail)
            if key in seen:
                continue
            # Une détection déjà faite sur le texte d'origine n'est pas répétée
            # sur les vues dérivées.
            if not f.maskable and any(x.entity == f.entity and x.detail == f.detail for x in findings):
                continue
            seen.add(key)
            findings.append(f)
    return findings
