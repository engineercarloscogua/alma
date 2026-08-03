from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable

from apps.governance.models import GovernanceReference, SourceRequirement

from .models import ResponsibilityActivity

TARGET_DEFINITIONS = {
    "CONTRACT": ("Contrato", "contract"),
    "STAFF_FUNCTION": ("Función de planta", "staff"),
    "PROCEDURE": ("Procedimiento", "procedure"),
    "SELF_ASSESSMENT": ("Autoevaluación GETH", "assessment"),
    "FURAG": ("FURAG", "furag"),
    "MIPG": ("MIPG", "mipg"),
    "POLICY": ("Política", "policy"),
    "TH_FUNCTION": ("Función TH", "function"),
    "SST": ("SST", "sst"),
    "CHARACTERIZATION": ("Caracterización", "characterization"),
    "EXTERNAL": ("Requisito externo", "external"),
    "INDICATOR": ("Indicador", "indicator"),
}


def normalize_activity_text(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value or "")
    without_accents = "".join(
        character for character in normalized if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", without_accents.casefold()).strip()


def duplicate_activity_metadata(activities: Iterable) -> tuple[dict, int, int]:
    groups = defaultdict(list)
    for activity in activities:
        key = normalize_activity_text(activity.description)
        if key:
            groups[key].append(activity.pk)
    duplicate_groups = [members for members in groups.values() if len(members) > 1]
    member_counts = {
        activity_id: len(members) for members in duplicate_groups for activity_id in members
    }
    return (
        member_counts,
        len(duplicate_groups),
        sum(len(members) for members in duplicate_groups),
    )


def coverage_targets(activity: ResponsibilityActivity) -> list[dict[str, str]]:
    references = getattr(activity, "coverage_references", None)
    if references is None:
        references = list(activity.references.select_related("reference"))

    kinds = {link.reference.kind for link in references}
    combined_text = " ".join(
        [
            activity.macroprocess.name,
            activity.description,
            *[link.reference.name for link in references],
            *[link.reference.code for link in references],
        ]
    )
    normalized_text = normalize_activity_text(combined_text)
    targets = set()

    if (
        activity.origin_requirement_id
        and activity.origin_requirement.kind == SourceRequirement.Kind.CONTRACT_OBLIGATION
    ):
        targets.add("CONTRACT")
    if (
        activity.origin_requirement_id
        and activity.origin_requirement.kind == SourceRequirement.Kind.STAFF_FUNCTION
    ):
        targets.add("STAFF_FUNCTION")
    if GovernanceReference.Kind.POLICY in kinds:
        targets.add("POLICY")
    if GovernanceReference.Kind.TH_FUNCTION in kinds:
        targets.add("TH_FUNCTION")
    if GovernanceReference.Kind.SST_FUNCTION in kinds or re.search(
        r"\b(sst|sg sst)\b", normalized_text
    ):
        targets.add("SST")
    if GovernanceReference.Kind.INDICATOR in kinds:
        targets.add("INDICATOR")
    if "procedimiento" in normalized_text:
        targets.add("PROCEDURE")
    if "furag" in normalized_text:
        targets.add("FURAG")
    if "mipg" in normalized_text:
        targets.add("MIPG")
    if "matriz geth" in normalized_text or "autoevaluacion" in normalized_text:
        targets.add("SELF_ASSESSMENT")
    if "caracterizacion" in normalized_text or "cp gth 01 01" in normalized_text:
        targets.add("CHARACTERIZATION")
    if GovernanceReference.Kind.EXTERNAL_REQUIREMENT in kinds and not targets.intersection(
        {"SELF_ASSESSMENT", "FURAG", "MIPG", "CHARACTERIZATION"}
    ):
        targets.add("EXTERNAL")
    if "estudio previo contractual" in normalized_text:
        targets.add("CONTRACT")
    if "manual de funciones de planta" in normalized_text:
        targets.add("STAFF_FUNCTION")

    return [
        {"code": code, "label": TARGET_DEFINITIONS[code][0], "css": TARGET_DEFINITIONS[code][1]}
        for code in TARGET_DEFINITIONS
        if code in targets
    ]
