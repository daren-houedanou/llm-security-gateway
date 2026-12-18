"""Normalisation du texte avant analyse.

Les contournements classiques consistent à cacher une charge utile :
caractères invisibles, homoglyphes (cyrillique, pleine chasse), base64,
séparateurs entre les chiffres. On analyse donc le texte d'origine *et*
des vues dérivées, en gardant la correspondance des positions pour le texte
d'origine (le masquage s'applique toujours sur le texte d'origine).
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from dataclasses import dataclass

ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad\u180e"), None)

# Homoglyphes fréquents (cyrillique / grec vers latin).
HOMOGLYPHS = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
    "і": "i", "ј": "j", "ԁ": "d", "ѕ": "s", "ɡ": "g", "А": "A", "В": "B",
    "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
    "Т": "T", "Х": "X", "ο": "o", "α": "a", "ι": "i", "ν": "v", "Ι": "I",
})

LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

_B64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{24,}={0,2}(?![A-Za-z0-9+/=])")
_HEX = re.compile(r"\b(?:[0-9a-fA-F]{2}){16,}\b")


@dataclass(frozen=True)
class View:
    """Une représentation du texte à analyser.

    ``offsets`` est vrai si les positions dans ``text`` correspondent au
    texte d'origine (on peut alors masquer).
    """

    name: str
    text: str
    offsets: bool


def clean(text: str) -> str:
    """NFKC + suppression des caractères invisibles + homoglyphes.

    Conserve la longueur dans la plupart des cas ; ne sert pas au masquage.
    """
    t = unicodedata.normalize("NFKC", text).translate(ZERO_WIDTH)
    return t.translate(HOMOGLYPHS)


def _printable_ratio(s: str) -> float:
    if not s:
        return 0.0
    ok = sum(ch.isprintable() or ch in "\n\t\r" for ch in s)
    return ok / len(s)


def decode_blobs(text: str, max_blobs: int = 8) -> list[str]:
    """Décode les segments base64 / hexadécimaux qui donnent du texte lisible."""
    out: list[str] = []
    for m in _B64.finditer(text):
        blob = m.group(0)
        try:
            raw = base64.b64decode(blob + "=" * (-len(blob) % 4), validate=False)
            s = raw.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if _printable_ratio(s) > 0.95 and any(c.isalpha() for c in s):
            out.append(s)
        if len(out) >= max_blobs:
            return out
    for m in _HEX.finditer(text):
        try:
            s = bytes.fromhex(m.group(0)).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if _printable_ratio(s) > 0.95 and any(c.isalpha() for c in s):
            out.append(s)
        if len(out) >= max_blobs:
            break
    return out


_LEET_WORD = re.compile(r"\b(?=\w*[A-Za-zÀ-ÿ])(?=\w*[013457@$])[\wÀ-ÿ@$]{3,}\b")
_SPACED = re.compile(r"\b(?:\w[ .\-_]){3,}\w\b")


def is_leet(text: str) -> bool:
    """Plusieurs mots qui mélangent lettres et chiffres de substitution (1gn0r3)."""
    return len(_LEET_WORD.findall(text)) >= 3


def deleet(text: str) -> str:
    return _LEET_WORD.sub(lambda m: m.group(0).translate(LEET), text)


def despace(text: str) -> str:
    """« i g n o r e » -> « ignore » (lettres isolées séparées par un espace ou un point)."""
    return _SPACED.sub(lambda m: re.sub(r"[ .\-_]", "", m.group(0)), text)


def derived_texts(c: str) -> list[tuple[str, str]]:
    """Vues dérivées d'un texte déjà nettoyé : leet décodé, lettres espacées recollées."""
    out = []
    if is_leet(c):
        out.append(("deleet", deleet(c)))
    d = despace(c)
    if d != c and len(_SPACED.findall(c)) >= 2:
        out.append(("despaced", d))
    return out


def views(text: str) -> list[View]:
    """Toutes les vues à analyser pour un texte."""
    vs = [View("original", text, True)]
    c = clean(text)
    if c != text:
        vs.append(View("normalized", c, False))
    for name, t in derived_texts(c):
        vs.append(View(name, t, False))
    for i, d in enumerate(decode_blobs(c)):
        vs.append(View(f"decoded_{i}", d, False))
    return vs
