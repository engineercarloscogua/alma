"""Funciones puras para normalizar claves importadas."""

import hashlib
import re
import unicodedata


def normalize_key(value: object) -> str:
    """Normaliza texto para comparación, sin alterar el valor presentado."""

    text = "" if value is None else str(value)
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    casefolded = without_accents.casefold()
    alphanumeric = re.sub(r"[^a-z0-9]+", " ", casefolded)
    return " ".join(alphanumeric.split())


def fingerprint(value: object) -> str:
    return hashlib.sha256(normalize_key(value).encode("utf-8")).hexdigest()
