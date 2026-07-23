from apps.core.text import fingerprint, normalize_key


def test_normalize_key_removes_accents_and_punctuation():
    assert normalize_key("  Gestión / Talento-Humano  ") == "gestion talento humano"


def test_fingerprint_is_stable_for_equivalent_labels():
    assert fingerprint("María Prueba") == fingerprint(" maria prueba ")
