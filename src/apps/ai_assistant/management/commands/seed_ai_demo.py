from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.identity.models import UserRole

from ...models import CorpusDocument, GoldenQuestion
from ...services import ingest_authorized_document

DEMO_DOCUMENTS = (
    {
        "source_code": "POL-DEMO-01",
        "title": "Política sintética de seguimiento de Talento Humano",
        "source_type": CorpusDocument.SourceType.POLICY,
        "version": "1.0-demo",
        "classification": CorpusDocument.Classification.PUBLIC,
        "external_processing_allowed": True,
        "chunks": [
            {
                "section": "Principios de seguimiento",
                "page_start": 1,
                "content": (
                    "Toda actividad programada debe conservar responsable, periodo, avance, "
                    "evidencia y decisión de revisión. La ausencia de información se presenta "
                    "como falta de cobertura y nunca como resultado cero."
                ),
            },
            {
                "section": "Responsabilidad de la jefatura",
                "page_start": 2,
                "content": (
                    "La jefatura revisa los avances enviados, documenta la decisión y consolida "
                    "los informes. La aprobación no sustituye la responsabilidad operativa de "
                    "quien ejecuta la actividad."
                ),
            },
        ],
    },
    {
        "source_code": "PR-DEMO-01",
        "title": "Procedimiento sintético de cierre trimestral",
        "source_type": CorpusDocument.SourceType.PROCEDURE,
        "version": "2.0-demo",
        "classification": CorpusDocument.Classification.INTERNAL,
        "external_processing_allowed": True,
        "chunks": [
            {
                "section": "Preparación del cierre",
                "page_start": 3,
                "content": (
                    "Antes del cierre trimestral se verifican actividades vencidas, avances "
                    "pendientes de revisión, evidencias faltantes e indicadores sin dato. Cada "
                    "exclusión debe conservar una razón explícita."
                ),
            },
            {
                "section": "Evidencia mínima",
                "page_start": 4,
                "content": (
                    "La evidencia mínima del cierre es el informe del periodo acompañado por la "
                    "relación de actividades aprobadas, datos excluidos y huellas de integridad "
                    "de los soportes vigentes."
                ),
            },
        ],
    },
    {
        "source_code": "EXT-DEMO-01",
        "title": "Requerimiento externo sintético de trazabilidad",
        "source_type": CorpusDocument.SourceType.EXTERNAL_REQUIREMENT,
        "version": "2026-demo",
        "classification": CorpusDocument.Classification.PUBLIC,
        "external_processing_allowed": True,
        "chunks": [
            {
                "section": "Criterio de auditoría",
                "page_start": 6,
                "content": (
                    "La entidad evaluada debe demostrar la relación entre el requerimiento, la "
                    "actividad ejecutada, la persona responsable, la evidencia revisada y el "
                    "resultado reportado para el periodo."
                ),
            }
        ],
    },
)

GOLDEN_QUESTIONS = (
    (
        "¿Qué debe verificarse antes del cierre trimestral?",
        "Debe mencionar vencimientos, revisión, evidencias, indicadores sin dato y exclusiones.",
        ["PR-DEMO-01"],
    ),
    (
        "¿Cuál es la evidencia mínima del cierre?",
        "Debe identificar informe, actividades aprobadas, exclusiones y huellas.",
        ["PR-DEMO-01"],
    ),
    (
        "¿Cómo se demuestra la trazabilidad ante una auditoría?",
        "Debe relacionar requisito, actividad, responsable, evidencia y resultado.",
        ["EXT-DEMO-01"],
    ),
)


class Command(BaseCommand):
    help = "Crea un corpus y preguntas de auditoría completamente sintéticos."

    def handle(self, *args, **options):
        user_model = get_user_model()
        actor = (
            user_model.objects.filter(is_superuser=True).first()
            or user_model.objects.filter(
                alma_roles__role__in=(
                    UserRole.Role.PLATFORM_ADMIN,
                    UserRole.Role.TH_HEAD,
                )
            ).first()
        )
        if actor is None:
            actor = user_model.objects.create(
                username="admin.ai.demo",
                email="admin.ai.demo@example.test",
                is_staff=True,
                is_superuser=True,
            )
            actor.set_unusable_password()
            actor.save(update_fields=("password",))

        created_documents = 0
        for data in DEMO_DOCUMENTS:
            if CorpusDocument.objects.filter(
                source_code=data["source_code"],
                version=data["version"],
            ).exists():
                continue
            ingest_authorized_document(actor=actor, **data)
            created_documents += 1

        created_questions = 0
        for question, expected, sources in GOLDEN_QUESTIONS:
            _, created = GoldenQuestion.objects.get_or_create(
                question=question,
                defaults={
                    "expected_answer_notes": expected,
                    "required_source_codes": sources,
                },
            )
            created_questions += int(created)

        self.stdout.write(
            self.style.SUCCESS(
                "Demo de IA lista: "
                f"{created_documents} documentos y {created_questions} preguntas creadas."
            )
        )
