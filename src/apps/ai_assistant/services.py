from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, QuerySet
from django.urls import reverse
from django.utils import timezone

from apps.core.text import normalize_key
from apps.identity.permissions import can_manage_planning
from apps.planning.models import ActivityExecution
from apps.planning.services import execution_queryset_for

from .models import (
    AssistantCitation,
    AssistantFeedback,
    AssistantQuery,
    AssistantRetrieval,
    CorpusChunk,
    CorpusDocument,
)
from .providers import ProviderError, get_provider

STOPWORDS = {
    "para",
    "como",
    "cual",
    "cuales",
    "donde",
    "esta",
    "este",
    "esto",
    "entre",
    "sobre",
    "desde",
    "hasta",
    "debe",
    "deben",
    "tiene",
    "tienen",
    "una",
    "unos",
    "unas",
    "del",
    "las",
    "los",
    "con",
    "por",
    "que",
}

DOCUMENT_INTENT_TERMS = {
    "caracterizacion",
    "documento",
    "externo",
    "fuente",
    "funcion",
    "mipg",
    "norma",
    "normativa",
    "politica",
    "procedimiento",
    "requerimiento",
}


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: CorpusChunk
    score: float
    label: str

    def as_provider_source(self):
        return {
            "label": self.label,
            "kind": "document",
            "title": self.chunk.document.title,
            "version": self.chunk.document.version,
            "location": self.chunk.location_label,
            "content": self.chunk.content,
        }

    def as_snapshot(self):
        return {
            "kind": "document",
            "source_code": self.chunk.document.source_code,
            "title": self.chunk.document.title,
            "version": self.chunk.document.version,
            "location": self.chunk.location_label,
            "content_sha256": self.chunk.content_sha256,
        }


@dataclass(frozen=True)
class RetrievedActivity:
    execution: ActivityExecution
    score: float
    label: str
    snapshot: dict

    def as_provider_source(self):
        evidence_lines = []
        for evidence in self.snapshot["evidence"]:
            evidence_lines.append(
                " | ".join(
                    (
                        evidence["title"],
                        f"versión {evidence['version']}",
                        evidence["kind_label"],
                        evidence["url"],
                    )
                )
            )
        reference_lines = [
            " | ".join(
                filter(
                    None,
                    (
                        reference["kind_label"],
                        reference["code"],
                        reference["name"],
                    ),
                )
            )
            for reference in self.snapshot["references"]
        ]
        content = "\n".join(
            (
                f"Código: {self.snapshot['activity_code']}",
                f"Actividad: {self.snapshot['activity']}",
                f"Macroproceso: {self.snapshot['macroprocess']}",
                f"Responsable: {self.snapshot['responsible']}",
                f"Estado: {self.snapshot['status_label']}",
                f"Avance: {self.snapshot['progress_percentage']} %",
                f"Periodo: {self.snapshot['period']} ({self.snapshot['cycle_year']})",
                f"Fecha límite: {self.snapshot['due_date']}",
                f"Último avance: {self.snapshot['latest_summary'] or 'Sin reporte'}",
                f"Riesgos: {self.snapshot['risks'] or 'Sin riesgos registrados'}",
                f"Próximos pasos: {self.snapshot['next_steps'] or 'Sin registro'}",
                (
                    "Evidencias registradas: "
                    + ("; ".join(evidence_lines) if evidence_lines else "Ninguna")
                ),
                ("Referencias: " + ("; ".join(reference_lines) if reference_lines else "Ninguna")),
                f"Enlace del seguimiento: {self.snapshot['execution_url']}",
            )
        )
        return {
            "label": self.label,
            "kind": "activity",
            "title": (f"{self.snapshot['activity_code']} · {self.snapshot['responsible']}"),
            "version": (f"{self.snapshot['cycle_year']} · {self.snapshot['period']}"),
            "location": "Registro estructurado de ALMA",
            "content": content,
        }

    def as_snapshot(self):
        return self.snapshot


def documents_for_user(user, *, include_unavailable: bool = False) -> QuerySet:
    if not user.is_authenticated:
        return CorpusDocument.objects.none()
    queryset = CorpusDocument.objects.all()
    if not include_unavailable:
        today = timezone.localdate()
        queryset = queryset.filter(status=CorpusDocument.Status.AUTHORIZED).filter(
            Q(valid_from__isnull=True) | Q(valid_from__lte=today),
            Q(valid_until__isnull=True) | Q(valid_until__gte=today),
        )
    if can_manage_planning(user):
        return queryset.distinct()
    now = timezone.now()
    public_levels = (
        CorpusDocument.Classification.PUBLIC,
        CorpusDocument.Classification.INTERNAL,
    )
    return (
        queryset.filter(
            Q(classification__in=public_levels)
            | Q(
                access_grants__user=user,
                access_grants__valid_until__isnull=True,
            )
            | Q(access_grants__user=user, access_grants__valid_until__gte=now)
        )
        .distinct()
        .order_by("source_code", "-created_at")
    )


def queries_for_user(user) -> QuerySet:
    queryset = AssistantQuery.objects.select_related("asked_by").prefetch_related(
        "citations__chunk__document",
        "citations__execution__activity",
        "citations__execution__responsible_actor",
        "citations__execution__period__cycle",
    )
    if can_manage_planning(user):
        return queryset
    return queryset.filter(asked_by=user)


def _question_tokens(question: str) -> set[str]:
    return {
        token
        for token in normalize_key(question).split()
        if len(token) >= 3 and token not in STOPWORDS
    }


def _chunk_score(question_normalized: str, tokens: set[str], chunk: CorpusChunk) -> float:
    searchable = normalize_key(
        " ".join(
            (
                chunk.document.source_code,
                chunk.document.title,
                chunk.section,
                chunk.content,
            )
        )
    )
    searchable_tokens = searchable.split()
    if not tokens:
        return 0
    overlap = sum(searchable_tokens.count(token) for token in tokens)
    coverage = len(tokens.intersection(searchable_tokens)) / len(tokens)
    exact_bonus = 2 if question_normalized and question_normalized in searchable else 0
    code_bonus = 1 if normalize_key(chunk.document.source_code) in question_normalized else 0
    length_penalty = math.log(max(len(searchable_tokens), 10), 10)
    return (overlap + coverage * 3 + exact_bonus + code_bonus) / length_penalty


def retrieve_chunks(question: str, user, *, limit: int | None = None) -> list[RetrievedChunk]:
    limit = limit or settings.ALMA_AI_MAX_CONTEXT_CHUNKS
    question_normalized = normalize_key(question)
    tokens = _question_tokens(question)
    chunks = (
        CorpusChunk.objects.filter(
            document__in=documents_for_user(user),
            document__external_processing_allowed=True,
        )
        .select_related("document")
        .order_by("document__source_code", "sequence")
    )
    scored = [(chunk, _chunk_score(question_normalized, tokens, chunk)) for chunk in chunks]
    selected = [
        (chunk, score)
        for chunk, score in sorted(scored, key=lambda item: item[1], reverse=True)
        if score > 0
    ][:limit]
    return [
        RetrievedChunk(chunk=chunk, score=score, label=f"F{position}")
        for position, (chunk, score) in enumerate(selected, start=1)
    ]


def _activity_snapshot(execution: ActivityExecution) -> dict:
    latest_report = next(iter(execution.progress_reports.all()), None)
    evidence = []
    for item in execution.evidence_items.all():
        if not item.is_active:
            continue
        version = next(iter(item.versions.all()), None)
        if version is None:
            continue
        is_external = bool(version.external_url)
        evidence.append(
            {
                "item_id": str(item.pk),
                "version_id": str(version.pk),
                "title": item.title,
                "description": item.description,
                "version": version.version,
                "kind": "external_url" if is_external else "protected_file",
                "kind_label": "Enlace externo" if is_external else "Archivo protegido",
                "url": (
                    version.external_url
                    if is_external
                    else reverse("evidence:download", args=(version.pk,))
                ),
                "original_filename": version.original_filename,
                "sha256": version.sha256,
            }
        )
    references = [
        {
            "kind": link.reference.kind,
            "kind_label": link.reference.get_kind_display(),
            "code": link.reference.code,
            "name": link.reference.name,
        }
        for link in execution.activity.references.all()
    ]
    return {
        "kind": "activity",
        "execution_id": str(execution.pk),
        "execution_url": reverse("planning:execution_detail", args=(execution.pk,)),
        "activity_code": execution.activity.code,
        "activity": execution.activity.description,
        "macroprocess": execution.activity.macroprocess.name,
        "responsible_id": str(execution.responsible_actor_id),
        "responsible": execution.responsible_actor.name,
        "responsible_relationship": execution.responsible_actor.get_relationship_display(),
        "status": execution.status,
        "status_label": execution.get_status_display(),
        "progress_percentage": str(execution.progress_percentage),
        "period": execution.period.name,
        "period_type": execution.period.get_period_type_display(),
        "cycle_year": execution.period.cycle.year,
        "due_date": execution.period.due_date.isoformat(),
        "latest_report_version": latest_report.version if latest_report else None,
        "latest_summary": latest_report.summary if latest_report else "",
        "risks": latest_report.risks if latest_report else "",
        "next_steps": latest_report.next_steps if latest_report else "",
        "evidence": evidence,
        "source_evidence_link": execution.activity.source_evidence_link,
        "references": references,
    }


def _activity_score(
    question_normalized: str,
    tokens: set[str],
    snapshot: dict,
) -> float:
    searchable = normalize_key(
        " ".join(
            (
                snapshot["activity_code"],
                snapshot["activity"],
                snapshot["macroprocess"],
                snapshot["responsible"],
                snapshot["responsible_relationship"],
                snapshot["status"],
                snapshot["status_label"],
                snapshot["period"],
                snapshot["period_type"],
                str(snapshot["cycle_year"]),
                snapshot["latest_summary"],
                snapshot["risks"],
                snapshot["next_steps"],
                " ".join(item["title"] for item in snapshot["evidence"]),
                " ".join(f"{item['code']} {item['name']}" for item in snapshot["references"]),
            )
        )
    )
    searchable_tokens = searchable.split()
    if not tokens:
        return 0
    overlap = sum(searchable_tokens.count(token) for token in tokens)
    coverage = len(tokens.intersection(searchable_tokens)) / len(tokens)
    exact_code = normalize_key(snapshot["activity_code"])
    exact_responsible = normalize_key(snapshot["responsible"])
    code_bonus = 5 if exact_code and exact_code in question_normalized else 0
    responsible_bonus = 4 if exact_responsible and exact_responsible in question_normalized else 0
    return overlap + coverage * 4 + code_bonus + responsible_bonus


def retrieve_activities(
    question: str,
    user,
    *,
    limit: int | None = None,
) -> list[RetrievedActivity]:
    limit = limit or getattr(settings, "ALMA_AI_MAX_ACTIVITY_CONTEXT", 10)
    question_normalized = normalize_key(question)
    tokens = _question_tokens(question)
    executions = (
        execution_queryset_for(user)
        .select_related(
            "activity__macroprocess",
            "responsible_actor",
            "period__cycle",
        )
        .prefetch_related(
            "activity__references__reference",
            "progress_reports",
            "evidence_items__versions",
        )
        .order_by("activity__code", "period__due_date")
    )
    scored = []
    for execution in executions:
        snapshot = _activity_snapshot(execution)
        score = _activity_score(question_normalized, tokens, snapshot)
        if score > 0:
            scored.append((execution, score, snapshot))
    selected = sorted(scored, key=lambda item: item[1], reverse=True)[:limit]
    return [
        RetrievedActivity(
            execution=execution,
            score=score,
            label=f"A{position}",
            snapshot=snapshot,
        )
        for position, (execution, score, snapshot) in enumerate(selected, start=1)
    ]


def _context_fingerprint(retrieved: list[RetrievedChunk | RetrievedActivity]) -> str:
    serialized = "|".join(
        json.dumps(item.as_snapshot(), ensure_ascii=False, sort_keys=True) for item in retrieved
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest() if serialized else ""


def _record_retrievals(
    query: AssistantQuery,
    retrieved: list[RetrievedChunk | RetrievedActivity],
):
    AssistantRetrieval.objects.bulk_create(
        [
            AssistantRetrieval(
                query=query,
                chunk=item.chunk if isinstance(item, RetrievedChunk) else None,
                execution=item.execution if isinstance(item, RetrievedActivity) else None,
                rank=rank,
                candidate_label=item.label,
                score=item.score,
                snapshot=item.as_snapshot(),
            )
            for rank, item in enumerate(retrieved, start=1)
        ]
    )


def _enforce_rate_limit(user):
    window_start = timezone.now() - timedelta(minutes=15)
    recent = AssistantQuery.objects.filter(
        asked_by=user,
        created_at__gte=window_start,
    ).count()
    if recent >= settings.ALMA_AI_MAX_QUESTIONS_PER_15_MINUTES:
        raise ValidationError(
            "Se alcanzó el límite temporal de consultas. Intente de nuevo más tarde."
        )


def _requires_document_context(question: str) -> bool:
    return bool(DOCUMENT_INTENT_TERMS.intersection(normalize_key(question).split()))


@transaction.atomic
def ask_assistant(question: str, user) -> AssistantQuery:
    if not user.is_authenticated:
        raise PermissionDenied
    cleaned = " ".join(question.split())
    if len(cleaned) < 10:
        raise ValidationError("La pregunta debe contener al menos 10 caracteres.")
    if len(cleaned) > 1000:
        raise ValidationError("La pregunta no puede superar 1.000 caracteres.")
    _enforce_rate_limit(user)
    activity_results = retrieve_activities(cleaned, user)
    document_results = (
        retrieve_chunks(cleaned, user)
        if not activity_results or _requires_document_context(cleaned)
        else []
    )
    retrieved: list[RetrievedChunk | RetrievedActivity] = [
        *activity_results,
        *document_results,
    ]
    fingerprint = _context_fingerprint(retrieved)
    if not retrieved:
        return AssistantQuery.objects.create(
            asked_by=user,
            question=cleaned,
            answer=(
                "No encontré información suficiente entre las actividades visibles ni en el "
                "corpus autorizado para responder. Reformula la pregunta o verifica que el "
                "registro exista y esté dentro de tu alcance."
            ),
            status=AssistantQuery.Status.NO_SUPPORT,
            provider="none",
            grounded=False,
            uncertainty_notice="No se envió información a un proveedor externo.",
            corpus_fingerprint=fingerprint,
        )

    provider = get_provider()
    sources = [item.as_provider_source() for item in retrieved]
    try:
        generated = provider.generate(question=cleaned, sources=sources)
    except ProviderError as exc:
        query = AssistantQuery.objects.create(
            asked_by=user,
            question=cleaned,
            answer=(
                "El asistente no está disponible temporalmente. La consulta quedó registrada "
                "sin alterar información de ALMA."
            ),
            status=AssistantQuery.Status.FAILED,
            provider=provider.name,
            model_name=getattr(provider, "model", ""),
            grounded=False,
            uncertainty_notice="No se generó una respuesta de contenido.",
            error_code=exc.code,
            corpus_fingerprint=fingerprint,
        )
        _record_retrievals(query, retrieved)
        return query

    retrieved_by_label = {item.label: item for item in retrieved}
    used_labels = []
    for label in generated.citation_labels:
        if label in retrieved_by_label and label not in used_labels:
            used_labels.append(label)
    answer_labels = set(re.findall(r"\[([AF]\d+)\]", generated.answer))
    grounded = bool(used_labels and answer_labels and answer_labels.issubset(set(used_labels)))
    if grounded:
        answer = generated.answer
        status = AssistantQuery.Status.ANSWERED
        uncertainty = generated.uncertainty
    else:
        answer = (
            "La respuesta del modelo no incluyó citas verificables, por lo que ALMA no la "
            "presenta como una respuesta sustentada."
        )
        status = AssistantQuery.Status.NO_SUPPORT
        uncertainty = "La consulta fue procesada, pero ninguna cita válida pudo verificarse."

    query = AssistantQuery.objects.create(
        asked_by=user,
        question=cleaned,
        answer=answer,
        status=status,
        provider=provider.name,
        model_name=generated.model_name,
        grounded=grounded,
        uncertainty_notice=uncertainty,
        prompt_tokens=generated.prompt_tokens,
        output_tokens=generated.output_tokens,
        latency_ms=generated.latency_ms,
        corpus_fingerprint=fingerprint,
    )
    _record_retrievals(query, retrieved)
    AssistantCitation.objects.bulk_create(
        [
            AssistantCitation(
                query=query,
                chunk=(
                    retrieved_by_label[label].chunk
                    if isinstance(retrieved_by_label[label], RetrievedChunk)
                    else None
                ),
                execution=(
                    retrieved_by_label[label].execution
                    if isinstance(retrieved_by_label[label], RetrievedActivity)
                    else None
                ),
                position=position,
                reference_label=label,
                snapshot=retrieved_by_label[label].as_snapshot(),
            )
            for position, label in enumerate(used_labels if grounded else [], start=1)
        ]
    )
    return query


@transaction.atomic
def submit_feedback(query: AssistantQuery, user, *, rating: str, comment: str = ""):
    if query.asked_by_id != user.id:
        raise PermissionDenied
    if hasattr(query, "feedback"):
        raise ValidationError("Esta respuesta ya fue evaluada.")
    feedback = AssistantFeedback(
        query=query,
        rating=rating,
        comment=" ".join(comment.split()),
        submitted_by=user,
    )
    feedback.full_clean()
    feedback.save()
    return feedback


@transaction.atomic
def ingest_authorized_document(
    *,
    actor,
    source_code: str,
    title: str,
    source_type: str,
    version: str,
    classification: str,
    external_processing_allowed: bool,
    chunks: list[dict],
) -> CorpusDocument:
    if not can_manage_planning(actor):
        raise PermissionDenied
    if not chunks:
        raise ValidationError("El documento debe contener al menos un fragmento.")
    now = timezone.now()
    document = CorpusDocument(
        source_code=source_code.strip(),
        title=title.strip(),
        source_type=source_type,
        version=version.strip(),
        classification=classification,
        status=CorpusDocument.Status.AUTHORIZED,
        external_processing_allowed=external_processing_allowed,
        created_by=actor,
        authorized_by=actor,
        authorized_at=now,
    )
    document.content_sha256 = hashlib.sha256(
        "\n".join(str(chunk["content"]).strip() for chunk in chunks).encode("utf-8")
    ).hexdigest()
    document.full_clean()
    document.save()
    for position, chunk_data in enumerate(chunks, start=1):
        chunk = CorpusChunk(
            document=document,
            sequence=position,
            page_start=chunk_data.get("page_start"),
            page_end=chunk_data.get("page_end"),
            section=str(chunk_data.get("section", "")).strip(),
            content=str(chunk_data["content"]),
        )
        chunk.full_clean(exclude=("content_sha256", "estimated_tokens"))
        chunk.save()
    return document
