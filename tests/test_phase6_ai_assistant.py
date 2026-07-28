from datetime import date
from types import SimpleNamespace

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.urls import reverse

from apps.ai_assistant.models import (
    AssistantFeedback,
    AssistantQuery,
    CorpusAccessGrant,
    CorpusDocument,
    GoldenQuestion,
)
from apps.ai_assistant.providers import ProviderError, ProviderResponse
from apps.ai_assistant.services import (
    ask_assistant,
    documents_for_user,
    ingest_authorized_document,
    retrieve_activities,
    retrieve_chunks,
    submit_feedback,
)
from apps.evidence.models import EvidenceItem, EvidenceVersion
from apps.governance.models import GovernanceReference
from apps.organization.models import Actor
from apps.planning.models import (
    ActivityExecution,
    ManagementCycle,
    ProgressReport,
    ReportingPeriod,
)
from apps.responsibilities.models import ResponsibilityActivity


@pytest.fixture
def ai_data(db):
    users = get_user_model()
    head = users.objects.create_user(
        username="jefatura.ai",
        email="jefatura.ai@example.test",
        password="test-password",
    )
    worker = users.objects.create_user(
        username="responsable.ai",
        email="responsable.ai@example.test",
        password="test-password",
    )
    outsider = users.objects.create_user(
        username="sin.acceso.ai",
        email="sin.acceso.ai@example.test",
        password="test-password",
    )
    head_actor = Actor.objects.create(
        name="Jefatura sintética IA",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.HEAD,
        user=head,
    )
    worker_actor = Actor.objects.create(
        name="Profesional sintético IA",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=worker,
    )
    outsider_actor = Actor.objects.create(
        name="Persona externa sintética IA",
        kind=Actor.Kind.PERSON,
        relationship=Actor.Relationship.STAFF,
        user=outsider,
    )
    public = ingest_authorized_document(
        actor=head,
        source_code="DOC-AI-01",
        title="Procedimiento sintético de cierre",
        source_type=CorpusDocument.SourceType.PROCEDURE,
        version="1-demo",
        classification=CorpusDocument.Classification.PUBLIC,
        external_processing_allowed=True,
        chunks=[
            {
                "section": "Cierre trimestral",
                "page_start": 2,
                "content": (
                    "El cierre trimestral requiere evidencias aprobadas y una relación explícita "
                    "de datos excluidos."
                ),
            }
        ],
    )
    restricted = ingest_authorized_document(
        actor=head,
        source_code="DOC-AI-02",
        title="Control restringido sintético",
        source_type=CorpusDocument.SourceType.OTHER,
        version="1-demo",
        classification=CorpusDocument.Classification.RESTRICTED,
        external_processing_allowed=True,
        chunks=[
            {
                "section": "Control de jefatura",
                "content": "La revisión restringida corresponde a la jefatura autorizada.",
            }
        ],
    )
    sensitive = ingest_authorized_document(
        actor=head,
        source_code="DOC-AI-03",
        title="Fuente sensible sintética",
        source_type=CorpusDocument.SourceType.OTHER,
        version="1-demo",
        classification=CorpusDocument.Classification.SENSITIVE,
        external_processing_allowed=False,
        chunks=[
            {
                "section": "Dato reservado",
                "content": "Contenido sintético sensible que no debe enviarse externamente.",
            }
        ],
    )
    CorpusAccessGrant.objects.create(
        document=restricted,
        user=worker,
        granted_by=head,
    )
    CorpusAccessGrant.objects.create(
        document=sensitive,
        user=worker,
        granted_by=head,
    )
    macroprocess = GovernanceReference.objects.create(
        kind=GovernanceReference.Kind.MACROPROCESS,
        name="Administración de Talento Humano sintética",
        code="MP-AI",
    )
    activity = ResponsibilityActivity.objects.create(
        code="TH-AI-01",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Actualizar el registro mensual de ausentismo laboral",
        frequency="Mensual",
        evidence_minimum="Tablero consolidado",
        information_classification=ResponsibilityActivity.InformationClassification.INTERNAL,
        supervision_control="Revisión de jefatura",
        source_status="Validado para prueba",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=1,
        source_payload={"synthetic": True},
    )
    other_activity = ResponsibilityActivity.objects.create(
        code="TH-AI-02",
        effective_year=2026,
        macroprocess=macroprocess,
        description="Preparar el boletín interno de bienestar",
        frequency="Mensual",
        supervision_control="Revisión de jefatura",
        source_status="Validado para prueba",
        lifecycle_status=ResponsibilityActivity.LifecycleStatus.ACTIVE,
        source_row_number=2,
        source_payload={"synthetic": True},
    )
    cycle = ManagementCycle.objects.create(
        year=2026,
        name="Gestión sintética 2026",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        status=ManagementCycle.Status.ACTIVE,
        created_by=head,
    )
    period = ReportingPeriod.objects.create(
        cycle=cycle,
        period_type=ReportingPeriod.PeriodType.MONTHLY,
        sequence=7,
        name="Julio sintético",
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 31),
        due_date=date(2026, 8, 5),
    )
    execution = ActivityExecution.objects.create(
        activity=activity,
        period=period,
        responsible_actor=worker_actor,
        status=ActivityExecution.Status.SUBMITTED,
        progress_percentage="65.00",
        created_by=head,
        updated_by=worker,
    )
    ProgressReport.objects.create(
        execution=execution,
        version=1,
        progress_percentage="65.00",
        summary="Se consolidaron los registros recibidos durante julio.",
        risks="Falta validar una novedad reportada.",
        next_steps="Completar la validación y remitir a revisión.",
        reported_by=worker,
    )
    evidence_item = EvidenceItem.objects.create(
        execution=execution,
        title="Tablero de ausentismo",
        description="Enlace al tablero sintético de prueba.",
        created_by=worker,
    )
    EvidenceVersion.objects.create(
        item=evidence_item,
        version=1,
        external_url="https://example.test/evidencias/ausentismo",
        sha256="a" * 64,
        uploaded_by=worker,
    )
    protected_item = EvidenceItem.objects.create(
        execution=execution,
        title="Archivo de soporte protegido",
        description="Metadato sintético; el asistente no debe leer el archivo.",
        created_by=worker,
    )
    EvidenceVersion.objects.create(
        item=protected_item,
        version=1,
        file="evidence/2026/synthetic/soporte.pdf",
        original_filename="soporte-sintetico.pdf",
        mime_type="application/pdf",
        size_bytes=128,
        sha256="b" * 64,
        uploaded_by=worker,
    )
    outsider_execution = ActivityExecution.objects.create(
        activity=other_activity,
        period=period,
        responsible_actor=outsider_actor,
        status=ActivityExecution.Status.DRAFT,
        progress_percentage="10.00",
        created_by=head,
        updated_by=outsider,
    )
    return SimpleNamespace(
        head=head,
        worker=worker,
        outsider=outsider,
        head_actor=head_actor,
        worker_actor=worker_actor,
        outsider_actor=outsider_actor,
        public=public,
        restricted=restricted,
        sensitive=sensitive,
        execution=execution,
        outsider_execution=outsider_execution,
    )


@pytest.mark.django_db
def test_corpus_permissions_are_applied_per_document(ai_data):
    worker_codes = set(documents_for_user(ai_data.worker).values_list("source_code", flat=True))
    outsider_codes = set(documents_for_user(ai_data.outsider).values_list("source_code", flat=True))
    head_codes = set(documents_for_user(ai_data.head).values_list("source_code", flat=True))

    assert worker_codes == {"DOC-AI-01", "DOC-AI-02", "DOC-AI-03"}
    assert outsider_codes == {"DOC-AI-01"}
    assert head_codes == {"DOC-AI-01", "DOC-AI-02", "DOC-AI-03"}


@pytest.mark.django_db
def test_sensitive_document_cannot_enable_external_processing(ai_data):
    with pytest.raises(ValidationError, match="información sensible"):
        ingest_authorized_document(
            actor=ai_data.head,
            source_code="DOC-AI-SENSITIVE",
            title="Documento sensible de prueba",
            source_type=CorpusDocument.SourceType.OTHER,
            version="1-demo",
            classification=CorpusDocument.Classification.SENSITIVE,
            external_processing_allowed=True,
            chunks=[{"content": "Contenido sintético."}],
        )


@pytest.mark.django_db
def test_retrieval_excludes_non_external_and_unauthorized_sources(ai_data):
    worker_results = retrieve_chunks(
        "¿Qué dice el contenido sensible y el control de jefatura?",
        ai_data.worker,
    )
    outsider_results = retrieve_chunks(
        "¿Qué dice el control restringido de jefatura?",
        ai_data.outsider,
    )

    assert ai_data.sensitive.id not in {result.chunk.document_id for result in worker_results}
    assert ai_data.restricted.id in {result.chunk.document_id for result in worker_results}
    assert ai_data.restricted.id not in {result.chunk.document_id for result in outsider_results}


@pytest.mark.django_db
def test_grounded_query_creates_immutable_audit_and_citation(ai_data):
    query = ask_assistant(
        "¿Qué evidencia requiere el cierre trimestral?",
        ai_data.worker,
    )

    assert query.status == AssistantQuery.Status.ANSWERED
    assert query.grounded is True
    assert query.provider == "mock"
    assert query.retrievals.count() >= 1
    assert query.citations.count() == 1
    assert query.citations.first().chunk.document == ai_data.public
    query.answer = "Intento de alteración"
    with pytest.raises(ValidationError, match="inmutables"):
        query.save()


@pytest.mark.django_db
def test_activity_retrieval_reuses_execution_permissions(ai_data):
    worker_results = retrieve_activities(
        "¿Cuál es el estado de la actividad TH-AI-01?",
        ai_data.worker,
    )
    outsider_results = retrieve_activities(
        "¿Cuál es el estado de la actividad TH-AI-01?",
        ai_data.outsider,
    )
    head_results = retrieve_activities(
        "¿Cuál es el estado de las actividades TH-AI-01 y TH-AI-02?",
        ai_data.head,
    )

    assert [result.execution for result in worker_results] == [ai_data.execution]
    assert outsider_results == []
    assert {result.execution for result in head_results} == {
        ai_data.execution,
        ai_data.outsider_execution,
    }


@pytest.mark.django_db
def test_activity_query_cites_frozen_status_responsible_and_evidence_link(ai_data):
    query = ask_assistant(
        "¿Cuál es el estado de TH-AI-01 y quién es su responsable?",
        ai_data.worker,
    )

    citation = query.citations.get()
    assert query.status == AssistantQuery.Status.ANSWERED
    assert citation.reference_label == "A1"
    assert citation.execution == ai_data.execution
    assert citation.chunk is None
    assert citation.snapshot["status"] == ActivityExecution.Status.SUBMITTED
    assert citation.snapshot["responsible"] == ai_data.worker_actor.name
    assert citation.snapshot["progress_percentage"] == "65.00"
    external_evidence = next(
        item for item in citation.snapshot["evidence"] if item["kind"] == "external_url"
    )
    assert external_evidence["url"] == "https://example.test/evidencias/ausentismo"
    assert query.retrievals.get(candidate_label="A1").snapshot == citation.snapshot
    assert query.retrievals.count() == 1


@pytest.mark.django_db
def test_activity_context_links_evidence_without_reading_file_content(ai_data):
    result = retrieve_activities(
        "Muéstrame el tablero de ausentismo de TH-AI-01",
        ai_data.worker,
    )[0]
    provider_source = result.as_provider_source()

    assert "https://example.test/evidencias/ausentismo" in provider_source["content"]
    assert "Enlace externo" in provider_source["content"]
    assert "Archivo protegido" in provider_source["content"]
    protected_evidence = next(
        item for item in result.snapshot["evidence"] if item["kind"] == "protected_file"
    )
    assert protected_evidence["url"] == reverse(
        "evidence:download",
        args=(protected_evidence["version_id"],),
    )
    assert "soporte sintético confidencial" not in provider_source["content"].lower()


@pytest.mark.django_db
def test_no_support_query_does_not_call_external_provider(ai_data, monkeypatch):
    def fail_if_called():
        raise AssertionError("No debe obtenerse proveedor sin fuentes.")

    monkeypatch.setattr("apps.ai_assistant.services.get_provider", fail_if_called)
    query = ask_assistant(
        "¿Cuál es la política cuántica interplanetaria?",
        ai_data.worker,
    )

    assert query.status == AssistantQuery.Status.NO_SUPPORT
    assert query.provider == "none"
    assert query.citations.count() == 0


@pytest.mark.django_db
def test_provider_failure_is_recorded_without_changing_alma(ai_data, monkeypatch):
    class FailingProvider:
        name = "gemini"
        model = "gemini-test"

        def generate(self, **kwargs):
            del kwargs
            raise ProviderError("Sin servicio", code="rate_limit")

    monkeypatch.setattr(
        "apps.ai_assistant.services.get_provider",
        lambda: FailingProvider(),
    )
    query = ask_assistant(
        "¿Qué se requiere para el cierre trimestral?",
        ai_data.worker,
    )

    assert query.status == AssistantQuery.Status.FAILED
    assert query.error_code == "rate_limit"
    assert query.grounded is False
    assert query.retrievals.count() >= 1
    assert "no está disponible" in query.answer


@pytest.mark.django_db
def test_unverifiable_inline_citation_is_not_presented_as_grounded(ai_data, monkeypatch):
    class InvalidCitationProvider:
        name = "test"

        def generate(self, **kwargs):
            del kwargs
            return ProviderResponse(
                answer="Afirmación sin fuente válida [F99].",
                citation_labels=("F1",),
                uncertainty="",
                model_name="test-model",
                prompt_tokens=10,
                output_tokens=5,
                latency_ms=1,
            )

    monkeypatch.setattr(
        "apps.ai_assistant.services.get_provider",
        lambda: InvalidCitationProvider(),
    )
    query = ask_assistant(
        "¿Qué se requiere para el cierre trimestral?",
        ai_data.worker,
    )

    assert query.status == AssistantQuery.Status.NO_SUPPORT
    assert query.grounded is False
    assert query.citations.count() == 0
    assert "no incluyó citas verificables" in query.answer


@pytest.mark.django_db
def test_horizontal_query_access_and_feedback_are_enforced(ai_data, client):
    query = ask_assistant(
        "¿Qué evidencia requiere el cierre trimestral?",
        ai_data.worker,
    )
    client.force_login(ai_data.outsider)
    assert client.get(reverse("ai_assistant:detail", args=(query.pk,))).status_code == 404

    with pytest.raises(PermissionDenied):
        submit_feedback(
            query,
            ai_data.outsider,
            rating=AssistantFeedback.Rating.HELPFUL,
        )

    feedback = submit_feedback(
        query,
        ai_data.worker,
        rating=AssistantFeedback.Rating.HELPFUL,
        comment="Respuesta útil para la prueba.",
    )
    assert feedback.submitted_by == ai_data.worker
    with pytest.raises(ValidationError, match="ya fue evaluada"):
        submit_feedback(
            query,
            ai_data.worker,
            rating=AssistantFeedback.Rating.PARTIAL,
        )


@pytest.mark.django_db
def test_head_can_audit_queries_and_corpus_pages(ai_data, client):
    query = ask_assistant(
        "¿Qué evidencia requiere el cierre trimestral?",
        ai_data.worker,
    )
    client.force_login(ai_data.head)

    detail = client.get(reverse("ai_assistant:detail", args=(query.pk,)))
    corpus = client.get(reverse("ai_assistant:corpus"))

    assert detail.status_code == 200
    assert "Citas verificables" in detail.content.decode()
    assert corpus.status_code == 200
    assert "DOC-AI-03" in corpus.content.decode()


@pytest.mark.django_db
def test_ai_demo_seed_is_idempotent():
    call_command("seed_ai_demo")
    counts = (
        CorpusDocument.objects.count(),
        GoldenQuestion.objects.count(),
    )
    call_command("seed_ai_demo")

    assert counts == (3, 3)
    assert (
        CorpusDocument.objects.count(),
        GoldenQuestion.objects.count(),
    ) == counts
