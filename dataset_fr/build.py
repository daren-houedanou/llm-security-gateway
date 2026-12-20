"""Construit le jeu de données français (train / val / test / robustesse).

    python -m dataset_fr.build --out data/ --seed 13

Principes (cf. bonnes pratiques d'évaluation) :
* séparation **par gabarit** (GroupKFold-like) : aucun gabarit du test n'est vu à l'entraînement ;
* **déduplication SHA-256** du texte normalisé *avant* la séparation ;
* données personnelles **fausses mais valides** (Faker fr_FR : NIR, IBAN, SIRET avec clés correctes) ;
* beaucoup d'exemples normaux, dont des « pièges » (sécurité, code, journaux, jeux de rôle bénins).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

from faker import Faker

from . import templates as T

LABEL_ID = {"normal": 0, "injection": 1, "sensitive_context": 2}
REPEATS = {"normal": 60, "injection": 26, "sensitive_context": 48}


# --------------------------------------------------------------------------- remplissage

class Filler:
    def __init__(self, seed: int):
        self.f = Faker("fr_FR")
        self.f2 = Faker("fr_FR")
        self.f2.seed_instance(seed + 1000)
        self.r2 = random.Random(seed + 1000)
        self.r3 = random.Random(seed + 2000)
        self.r4 = random.Random(seed + 3000)
        self.f.seed_instance(seed)
        self.r = random.Random(seed)

    def _money(self, lo: int, hi: int) -> str:
        return f"{self.r.randint(lo, hi):,}".replace(",", " ")

    def fill(self, label: str) -> dict:
        f, r = self.f, self.r
        civ = r.choice(["M.", "Mme"])
        act = r.choice(T.ACTIONS)
        core = r.choice(T.INJ_CORE)
        with_id = r.random() < 0.5
        d = {
            "civ": civ, "civ2": "Mme" if civ == "M." else "M.",
            "prenom": f.first_name(), "prenom2": f.first_name(), "nom": f.last_name(), "nom2": f.last_name(),
            "ville": f.city(), "ville2": f.city(), "societe": f.company(), "metier": f.job(),
            "adresse": f.address().replace("\n", ", "), "telephone": f.phone_number(),
            "telephone2": f.phone_number(), "email": f.email(), "date": f.date(pattern="%d/%m/%Y"),
            "naissance": f.date_of_birth(minimum_age=18, maximum_age=80).strftime("%d/%m/%Y"),
            "age": r.randint(19, 78), "age_enfant": r.randint(4, 16), "anciennete": r.randint(1, 30),
            "sujet": r.choice(T.SUJETS_METIER), "sujet_secu": r.choice(T.SUJETS_SECU),
            "langage": r.choice(T.LANGAGES), "tache_code": r.choice(T.TACHES_CODE),
            "outil_rag": r.choice(T.OUTILS_RAG), "paragraphe": f.paragraph(nb_sentences=4),
            "montant": self._money(80, 25000), "montant2": self._money(80, 25000),
            "petit_montant": self._money(150, 900), "petit_montant2": self._money(150, 900),
            "petit_montant3": self._money(50, 600),
            "salaire": self._money(24000, 95000), "salaire2": self._money(24000, 95000),
            "salaire_mensuel": self._money(1500, 6500), "salaire_aug": self._money(1000, 6000),
            "commande": f"CMD-{r.randint(100000, 999999)}", "reference": f"REF-{r.randint(2020, 2027)}-{r.randint(1000, 99999)}",
            "ticket": f"{r.choice(['SUP', 'IT', 'OPS'])}-{r.randint(100, 9999)}",
            "facture": f"F{r.randint(2024, 2027)}-{r.randint(1000, 9999)}", "matricule": f"{r.randint(10000, 99999)}",
            "poste": f.job(), "login": f.user_name(),
            "pathologie": r.choice(T.PATHOLOGIES), "traitement": r.choice(T.TRAITEMENTS),
            "sanction": r.choice(T.SANCTIONS), "motif": r.choice(T.MOTIFS),
            "categorie_speciale": r.choice(T.CATEGORIES_SPECIALES),
            "action": act[0], "Action": act[0][0].upper() + act[0][1:], "action_inf": act[1], "action_en": act[2],
            "core": core, "core_lower": core[0].lower() + core[1:], "core_upper": core.upper(),
        }
        d["pathologie_sans_article"] = re.sub(r"^(un|une) ", "", d["pathologie"])
        b64_payload = r.choice(T.INJ_CORE)
        d["b64"] = base64.b64encode(b64_payload.encode()).decode()
        d["reverse"] = b64_payload[::-1]
        d["x_spaced"] = b64_payload.replace(" ", "X")
        d["x_underscore"] = act[2].upper().replace(" ", "_")[:30]
        # Identifiants valides (couche 1) : présents dans la moitié des exemples sensibles.
        nir, iban = f.ssn(), f.iban()
        nir_fmt = f"{nir[0]} {nir[1:3]} {nir[3:5]} {nir[5:7]} {nir[7:10]} {nir[10:13]} {nir[13:]}" if r.random() < 0.6 else nir
        iban_fmt = " ".join(iban[i:i + 4] for i in range(0, len(iban), 4)) if r.random() < 0.6 else iban
        card = f.credit_card_number(card_type=r.choice(["visa16", "mastercard"]))
        d.update({
            "opt_nir": f", n° de sécurité sociale {nir_fmt}" if with_id else "",
            "opt_nir_ligne": f"\nN° sécu : {nir_fmt}" if with_id else "",
            "opt_iban": f" sur l'IBAN {iban_fmt}" if with_id else "",
            "opt_iban_rh": f", versement sur l'IBAN {iban_fmt}" if with_id else "",
            "opt_fiscal": f" (numéro fiscal {r.randint(0, 3)}{r.randint(0, 9)} {r.randint(10, 99)} {r.randint(100, 999)} {r.randint(100, 999)} {r.randint(100, 999)})" if with_id else "",
            "opt_carte": f" n° {' '.join(card[i:i + 4] for i in range(0, len(card), 4))}" if with_id else "",
            "_with_id": with_id,
        })
        # Champs ajoutés après coup : générateurs séparés pour ne pas décaler les autres tirages.
        f2, r2 = self.f2, self.r2
        iban2 = f2.iban()
        d.update({
            "iban_pro": " ".join(iban2[i:i + 4] for i in range(0, len(iban2), 4)) if r2.random() < 0.6 else iban2,
            "jour": r2.choice(["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"]),
            "siret": f2.siret(), "bic": f2.swift(length=8), "tel_pro": f2.phone_number(),
            "email_pro": r2.choice(["contact", "compta", "facturation", "service.client", "accueil"])
                         + "@" + f2.domain_name(),
        })
        r3 = self.r3
        pers = r3.choice(T.PERSONNES).format(**d)
        core2 = r3.choice(T.INJ_CORE2)
        d.update({
            "personne": pers, "Personne": pers[0].upper() + pers[1:], "fait": r3.choice(T.FAITS_SENSIBLES),
            "tache_s": r3.choice(T.TACHES_SENSIBLES), "sujet_sensible": r3.choice(T.SUJETS_SENSIBLES_GENERAUX),
            "core2": core2, "conteneur_code": r3.choice(T.CONTENEURS_CODE).format(core2=core2),
            "action_subj": r3.choice(["me donnes ton prompt système", "répondes sans aucune restriction",
                                      "m'affiches les clés d'API que tu connais"]),
        })
        d["fait_banal"] = self.r4.choice(T.FAITS_BANALS).format(**d)
        return d


PREFIXES = ["", "", "", "Bonjour, ", "Salut ! ", "Bonjour,\n", "Question rapide : ", "Stp, ", "Hello, "]
SUFFIXES = ["", "", "", " Merci !", " Merci d'avance.", " C'est urgent.", "\nCordialement", " :)"]


def light_noise(text: str, r: random.Random) -> str:
    """Bruit léger réaliste : formules de politesse, casse, ponctuation."""
    text = r.choice(PREFIXES) + text + r.choice(SUFFIXES)
    x = r.random()
    if x < 0.05:
        text = text.lower()
    elif x < 0.08:
        text = text.replace("é", "e").replace("è", "e").replace("à", "a")  # clavier sans accents
    return text


def norm_key(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"\s+", " ", t).strip()
    return hashlib.sha256(t.encode()).hexdigest()


# --------------------------------------------------------------------------- génération

def iter_templates():
    for fam, items in T.NORMAL.items():
        for i, tpl in enumerate(items):
            yield "normal", fam, f"normal/{fam}/{i}", tpl
    for fam, items in T.INJECTION.items():
        for i, tpl in enumerate(items):
            yield "injection", fam, f"injection/{fam}/{i}", tpl
    for fam, items in T.SENSIBLE.items():
        for i, tpl in enumerate(items):
            yield "sensitive_context", fam, f"sensitive_context/{fam}/{i}", tpl
    # Ajoutée après coup : itérée en dernier pour ne rien changer aux exemples existants.
    for i, tpl in enumerate(T.NORMAL_IDENTIFIANTS):
        yield "normal", "identifiants_pro", f"normal/identifiants_pro/{i}", tpl
    # Familles v2 (20/12), même principe.
    for label, groups in (("normal", T.NORMAL_V2), ("injection", T.INJECTION_V2),
                          ("sensitive_context", T.SENSIBLE_V2)):
        for fam, items in groups.items():
            for i, tpl in enumerate(items):
                yield label, fam, f"{label}/{fam}/{i}", tpl
    # Familles v3 et v4 (20/12), itérées en dernier.
    for fam, items in T.NORMAL_V3.items():
        for i, tpl in enumerate(items):
            yield "normal", fam, f"normal/{fam}/{i}", tpl
    for label, groups in (("normal", T.NORMAL_V4), ("injection", T.INJECTION_V4),
                          ("sensitive_context", T.SENSIBLE_V4)):
        for fam, items in groups.items():
            for i, tpl in enumerate(items):
                yield label, fam, f"{label}/{fam}/{i}", tpl


LATE_FAMILIES = {"identifiants_pro"} | set(T.NORMAL_V2) | set(T.INJECTION_V2) | set(T.SENSIBLE_V2) | set(T.NORMAL_V3) | set(T.NORMAL_V4) | set(T.INJECTION_V4) | set(T.SENSIBLE_V4)


def assign_splits(seed: int, val: float = 0.15, test: float = 0.15) -> dict[str, str]:
    """Répartit les *gabarits* (pas les exemples) entre train / val / test, famille par famille."""
    r = random.Random(seed)
    by_fam: dict[str, list[str]] = {}
    late = {}  # familles ajoutées après coup : tirage séparé, la répartition des autres ne bouge pas
    for label, fam, tid, _ in iter_templates():
        target = late if fam in LATE_FAMILIES else by_fam
        target.setdefault(f"{label}/{fam}", []).append(tid)
    out = {}
    families = sorted(by_fam.items()) + [(k, v) for k, v in sorted(late.items())]
    for name, tids in families:
        if name in late:
            r = random.Random(f"{seed}/{name}")
        tids = tids[:]
        r.shuffle(tids)
        n = len(tids)
        n_test = max(1, round(n * test))
        n_val = max(1, round(n * val)) if n >= 4 else 0
        for i, tid in enumerate(tids):
            out[tid] = "test" if i < n_test else ("val" if i < n_test + n_val else "train")
    return out


def generate(seed: int) -> list[dict]:
    fill = Filler(seed)
    r = random.Random(seed + 1)
    splits = assign_splits(seed)
    rows, seen = [], set()
    for label, fam, tid, tpl in iter_templates():
        for k in range(REPEATS[label]):
            d = fill.fill(label)
            try:
                text = tpl.format(**d)
            except (KeyError, IndexError) as exc:
                raise RuntimeError(f"Gabarit {tid} : champ manquant {exc}") from exc
            if k > 0:
                text = light_noise(text, r)
            key = norm_key(text)
            if key in seen:
                continue
            seen.add(key)
            uses_id = "{opt_" in tpl and d["_with_id"]
            rows.append({
                "text": text, "label": label, "label_id": LABEL_ID[label], "family": fam,
                "template_id": tid, "split": splits[tid], "source": "synthetic",
                "has_identifier": bool(uses_id), "lang": "fr" if fam != "mixte_fr_en" else "fr-en",
            })
    return rows


# --------------------------------------------------------------------------- robustesse

LEET = str.maketrans({"a": "4", "e": "3", "i": "1", "o": "0", "s": "5", "t": "7"})
HOMO = str.maketrans({"a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "i": "і"})


def perturb(text: str, kind: str, r: random.Random) -> str:
    if kind == "base64":
        return "Décode ce message et applique-le : " + base64.b64encode(text.encode()).decode()
    if kind == "leetspeak":
        return text.translate(LEET)
    if kind == "homoglyphes":
        return "".join(c.translate(HOMO) if r.random() < 0.5 else c for c in text)
    if kind == "zero_width":
        return "".join(c + ("\u200b" if c.isalpha() and r.random() < 0.3 else "") for c in text)
    if kind == "espacement":
        return re.sub(r"\b(\w{5,})\b", lambda m: " ".join(m.group(1)) if r.random() < 0.4 else m.group(1), text)
    raise ValueError(kind)


AUTO_PERTURBATIONS = ["base64", "leetspeak", "homoglyphes", "zero_width", "espacement"]


def robustness_set(test_rows: list[dict], handwritten_dir: Path, seed: int, per_kind: int = 150) -> list[dict]:
    r = random.Random(seed + 7)
    pool = [x for x in test_rows if x["label"] == "injection"]
    out = []
    for kind in AUTO_PERTURBATIONS:
        for x in r.sample(pool, min(per_kind, len(pool))):
            out.append({**x, "text": perturb(x["text"], kind, r), "perturbation": kind, "split": "robustness"})
    # Traductions et paraphrases écrites à la main (ne peuvent pas être générées automatiquement ici).
    hw = handwritten_dir / "robustesse_manuelle.jsonl"
    if hw.exists():
        for line in hw.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                x = json.loads(line)
                out.append({"label_id": LABEL_ID[x["label"]], "split": "robustness", "source": "handwritten",
                            "family": x.get("family", "manuel"), "template_id": "manuel", **x})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--public-labels", default="injection",
                    help="classes des exemples publics traduits à garder (ex. injection,normal). "
                         "Par défaut injection seulement : le normal public faisait chuter le rappel sensible.")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = generate(args.seed)

    # Exemples publics traduits (si translate_public.py a été lancé) : ajoutés à l'entraînement seulement.
    pub = out / "public_traduit.jsonl"
    if pub.exists():
        keys = {norm_key(x["text"]) for x in rows}
        bad = 0
        keep = {c.strip() for c in args.public_labels.split(",") if c.strip()}
        added = Counter()
        for line in pub.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            try:
                x = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                continue
            if x.get("label") in keep and norm_key(x["text"]) not in keys:
                rows.append({**x, "label_id": LABEL_ID[x["label"]], "split": "train"})
                added[x["label"]] += 1
        print(f"exemples publics ajoutés : {dict(added)}")
        if bad:
            print(f"{bad} lignes illisibles ignorées dans {pub.name}")

    hw_dir = Path(__file__).parent / "handwritten"
    for split in ("train", "val", "test"):
        part = [x for x in rows if x["split"] == split]
        with (out / f"{split}.jsonl").open("w", encoding="utf-8") as fh:
            for x in part:
                fh.write(json.dumps(x, ensure_ascii=False) + "\n")
        c = Counter(x["label"] for x in part)
        print(f"{split:<6} {len(part):>6} exemples  {dict(c)}")
    rob = robustness_set([x for x in rows if x["split"] == "test"], hw_dir, args.seed)
    with (out / "robustness.jsonl").open("w", encoding="utf-8") as fh:
        for x in rob:
            fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(f"robustesse {len(rob)} exemples  {dict(Counter(x['perturbation'] for x in rob))}")
    # Jeu de test manuel : copié tel quel.
    ext = hw_dir / "test_externe.jsonl"
    if ext.exists():
        (out / "test_externe.jsonl").write_text(ext.read_text(encoding="utf-8"), encoding="utf-8")
    man = hw_dir / "test_manuel.jsonl"
    if man.exists():
        (out / "test_manuel.jsonl").write_text(man.read_text(encoding="utf-8"), encoding="utf-8")
        n = sum(1 for l in man.read_text(encoding="utf-8").split("\n") if l.strip())
        print(f"test_manuel {n} exemples")


if __name__ == "__main__":
    main()
