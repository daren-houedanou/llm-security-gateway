"""Algorithmes de validation des identifiants français.

Chaque fonction reçoit la valeur brute (espaces, tirets et points tolérés)
et renvoie True si la clé de contrôle est correcte. Ce filtrage élimine
l'essentiel des faux positifs des expressions régulières seules.
"""

from __future__ import annotations

import re

_NON_ALNUM = re.compile(r"[^0-9A-Za-z]")


def compact(value: str) -> str:
    """Retire espaces, tirets, points et autres séparateurs."""
    return _NON_ALNUM.sub("", value)


def luhn_ok(digits: str) -> bool:
    """Algorithme de Luhn (cartes bancaires, SIREN, SIRET)."""
    if not digits.isdigit() or len(digits) < 2:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def nir_ok(value: str) -> bool:
    """Numéro de sécurité sociale (NIR) : 13 caractères + clé sur 2 chiffres.

    clé = 97 - (numéro mod 97). Pour la Corse, 2A est remplacé par 19 et
    2B par 18 avant le calcul (règle de l'INSEE).
    """
    v = compact(value).upper()
    if len(v) != 15:
        return False
    body, key = v[:13], v[13:]
    if not key.isdigit() or body[0] not in "1234578":
        return False
    dept = body[5:7]
    if dept == "2A":
        body = body[:5] + "19" + body[7:]
    elif dept == "2B":
        body = body[:5] + "18" + body[7:]
    if not body.isdigit():
        return False
    month = int(body[3:5])
    # Mois 01-12, 20 et plus pour les cas particuliers (naissance inconnue,
    # numéros d'attente). 00 et 13-19 n'existent pas.
    if month == 0 or 13 <= month <= 19:
        return False
    return 97 - (int(body) % 97) == int(key)


# Longueur officielle de l'IBAN par pays (sous-ensemble utile + Europe).
IBAN_LENGTHS = {
    "AD": 24, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24,
    "DE": 22, "DK": 18, "EE": 20, "ES": 24, "FI": 18, "FR": 27, "GB": 22,
    "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26, "IT": 27, "LI": 21,
    "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MT": 31, "NL": 18, "NO": 15,
    "PL": 28, "PT": 25, "RO": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27,
    "MA": 28, "TN": 24, "DZ": 26, "SN": 28, "CI": 28,
}


def iban_ok(value: str) -> bool:
    """IBAN : longueur par pays puis modulo 97 == 1 (ISO 13616)."""
    v = compact(value).upper()
    if len(v) < 15 or not v[:2].isalpha() or not v[2:4].isdigit():
        return False
    expected = IBAN_LENGTHS.get(v[:2])
    if expected is not None and len(v) != expected:
        return False
    rearranged = v[4:] + v[:4]
    numeric = "".join(str(int(c, 36)) for c in rearranged)
    return int(numeric) % 97 == 1


def siren_ok(value: str) -> bool:
    v = compact(value)
    return len(v) == 9 and luhn_ok(v) and v != "000000000"


def siret_ok(value: str) -> bool:
    """SIRET : Luhn. Exception La Poste (SIREN 356000000) : ses établissements
    sont aussi valides si la somme des chiffres est un multiple de 5."""
    v = compact(value)
    if len(v) != 14 or not v.isdigit() or v == "0" * 14:
        return False
    if v.startswith("356000000") and sum(int(c) for c in v) % 5 == 0:
        return True
    return luhn_ok(v)


_CARD_PREFIX = re.compile(r"^(4|5[1-5]|2[2-7]|3[47]|3[0689]|6(?:011|5|4[4-9]|2))")


def card_ok(value: str) -> bool:
    """Carte bancaire : préfixe d'émetteur connu, 13 à 19 chiffres, Luhn."""
    v = compact(value)
    if not v.isdigit() or not 13 <= len(v) <= 19:
        return False
    if len(set(v)) == 1:
        return False
    return bool(_CARD_PREFIX.match(v)) and luhn_ok(v)


def fr_vat_ok(value: str) -> bool:
    """TVA intracommunautaire FR : FR + clé (2) + SIREN, clé = (12 + 3 * (SIREN mod 97)) mod 97."""
    v = compact(value).upper()
    if len(v) != 13 or not v.startswith("FR") or not v[2:].isdigit():
        return False
    key, siren = int(v[2:4]), int(v[4:])
    return key == (12 + 3 * (siren % 97)) % 97
