from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.indicators.models import (
    Indicator,
    IndicatorMeasurement,
    IndicatorMeasurementEvent,
    IndicatorVersion,
    ManagementDimension,
)
from apps.indicators.services import (
    calculate_general_result,
    save_measurement,
    transition_measurement,
)
from apps.organization.models import Actor
from apps.planning.models import ManagementCycle, ReportingPeriod


class Command(BaseCommand):
    help = "Crea un catálogo y resultados sintéticos para demostrar la fase 4."

    DIMENSIONS = (
        "Planeación y cumplimiento",
        "Operación y servicio",
        "Información y documentación",
        "Desarrollo y experiencia",
        "Seguridad y Salud en el Trabajo",
    )
    INDICATORS = (
        (
            "KPI-DEMO-01",
            "Cumplimiento del plan anual de Talento Humano",
            Indicator.Level.STRATEGIC,
            0,
            "95",
            "100",
        ),
        (
            "KPI-DEMO-02",
            "Trámites atendidos oportunamente",
            Indicator.Level.STRATEGIC,
            1,
            "84",
            "100",
        ),
        (
            "KPI-DEMO-03",
            "Registros de información completos",
            Indicator.Level.STRATEGIC,
            2,
            "70",
            "100",
        ),
        (
            "KPI-DEMO-04",
            "Ejecución de planes de desarrollo",
            Indicator.Level.STRATEGIC,
            3,
            "90",
            "100",
        ),
        (
            "KPI-DEMO-05",
            "Cumplimiento del plan anual de SST",
            Indicator.Level.STRATEGIC,
            4,
            None,
            None,
        ),
        (
            "KPI-DEMO-06",
            "Certificaciones expedidas dentro del plazo",
            Indicator.Level.OPERATIONAL,
            1,
            "18",
            "20",
        ),
        (
            "D-DEMO-01",
            "Distribución sintética de participación",
            Indicator.Level.DIAGNOSTIC,
            3,
            "42",
            "100",
        ),
    )

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--head-user", default="jefatura.demo")
        parser.add_argument("--staff-user", default="profesional.demo")

    @transaction.atomic
    def handle(self, *args, **options):
        users = get_user_model()
        try:
            head = users.objects.get(username=options["head_user"])
            worker = users.objects.get(username=options["staff_user"])
            actor = Actor.objects.get(user=worker, is_active=True)
            cycle = ManagementCycle.objects.get(year=options["year"])
            period = ReportingPeriod.objects.filter(
                cycle=cycle,
                status=ReportingPeriod.Status.OPEN,
            ).first()
        except (users.DoesNotExist, Actor.DoesNotExist, ManagementCycle.DoesNotExist) as exc:
            raise CommandError(
                "Cree primero los usuarios, el actor responsable y el ciclo sintéticos."
            ) from exc
        if period is None:
            raise CommandError("El ciclo sintético no tiene un periodo abierto.")

        dimensions = []
        for position, name in enumerate(self.DIMENSIONS, start=1):
            dimension = ManagementDimension.objects.filter(
                code=f"demo-dimension-{position}"
            ).first()
            if dimension is None:
                dimension = ManagementDimension.objects.filter(name=name).first()
            if dimension is None:
                dimension = ManagementDimension.objects.create(
                    code=f"demo-dimension-{position}",
                    name=name,
                    weight=Decimal("0.2"),
                    position=position,
                )
            else:
                dimension.weight = Decimal("0.2")
                dimension.position = position
                dimension.is_active = True
                dimension.save()
            dimensions.append(dimension)

        for code, name, level, dimension_index, numerator, denominator in self.INDICATORS:
            indicator, _ = Indicator.objects.update_or_create(
                code=code,
                defaults={
                    "name": name,
                    "dimension": dimensions[dimension_index],
                    "level": level,
                    "macroprocess_name": "Demostración sintética",
                    "technical_type": (
                        "Caracterización" if level == Indicator.Level.DIAGNOSTIC else "Eficacia"
                    ),
                    "executive_block": "Tablero demo",
                    "responsible_actor": actor,
                    "responsible_source_text": "Profesional Demo",
                    "support_source_text": "Fuente completamente sintética",
                    "is_active": True,
                },
            )
            version, _ = IndicatorVersion.objects.update_or_create(
                indicator=indicator,
                effective_year=options["year"],
                version=1,
                defaults={
                    "status": IndicatorVersion.Status.ACTIVE,
                    "numerator_label": "Casos cumplidos",
                    "denominator_label": "Casos programados",
                    "formula_description": (
                        "Numerador dividido por denominador; mostrar como porcentaje."
                    ),
                    "unit": "%",
                    "factor": Decimal("1"),
                    "direction": (
                        IndicatorVersion.Direction.INFORMATIVE
                        if level == Indicator.Level.DIAGNOSTIC
                        else IndicatorVersion.Direction.HIGHER
                    ),
                    "target": (None if level == Indicator.Level.DIAGNOSTIC else Decimal("0.90")),
                    "warning_limit": (
                        None if level == Indicator.Level.DIAGNOSTIC else Decimal("0.80")
                    ),
                    "frequency": "Trimestral",
                    "weight": Decimal("1"),
                    "affects_general": level == Indicator.Level.STRATEGIC,
                    "evidence_source": "Informe sintético de demostración",
                    "validity_rule": (
                        "Numerador y denominador comparten población y fecha de corte."
                    ),
                    "non_redundancy_rule": ("Mide un resultado único de demostración."),
                    "target_status": "Meta sintética aprobada para demo",
                    "created_by": head,
                },
            )
            if numerator is None or version.measurements.filter(period=period).exists():
                continue
            measurement = save_measurement(
                version,
                period,
                worker,
                data_state=IndicatorMeasurement.DataState.DATA,
                numerator=Decimal(numerator),
                denominator=Decimal(denominator),
                observations=("Medición completamente sintética para validar la interfaz."),
            )
            transition_measurement(
                measurement,
                worker,
                IndicatorMeasurementEvent.Action.SUBMITTED,
            )
            transition_measurement(
                measurement,
                head,
                IndicatorMeasurementEvent.Action.APPROVED,
            )

        if not cycle.general_result_snapshots.exists():
            calculate_general_result(cycle, head)
        self.stdout.write(
            self.style.SUCCESS(
                "Demo sintética lista: "
                f"{Indicator.objects.filter(code__contains='DEMO').count()} indicadores."
            )
        )
