from datetime import date

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.governance.models import GovernanceReference
from apps.organization.models import Actor
from apps.planning.models import ManagementCycle, ReportingPeriod
from apps.reports.models import PeriodicReportSnapshot
from apps.reports.services import REPORT_FORMAT_VERSION, generate_periodic_report
from apps.responsibilities.models import ActivityReference


class Command(BaseCommand):
    help = "Crea periodos e informes sintéticos reproducibles para demostrar la fase 5."

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, default=2026)
        parser.add_argument("--head-user", default="jefatura.demo")
        parser.add_argument("--staff-user", default="profesional.demo")

    @staticmethod
    def _period_defaults(year):
        return (
            (
                ReportingPeriod.PeriodType.MONTHLY,
                1,
                "Enero - Demo",
                date(year, 1, 1),
                date(year, 1, 31),
                date(year, 2, 10),
            ),
            (
                ReportingPeriod.PeriodType.QUARTERLY,
                1,
                "Primer trimestre - Demo",
                date(year, 1, 1),
                date(year, 3, 31),
                date(year, 4, 10),
            ),
            (
                ReportingPeriod.PeriodType.SEMIANNUAL,
                1,
                "Primer semestre - Demo",
                date(year, 1, 1),
                date(year, 6, 30),
                date(year, 7, 10),
            ),
            (
                ReportingPeriod.PeriodType.ANNUAL,
                1,
                "Informe anual - Demo",
                date(year, 1, 1),
                date(year, 12, 31),
                date(year, 12, 31),
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
        users = get_user_model()
        try:
            head = users.objects.get(username=options["head_user"])
            worker = users.objects.get(username=options["staff_user"])
            worker_actor = Actor.objects.get(user=worker, is_active=True)
            cycle = ManagementCycle.objects.get(year=options["year"])
        except (users.DoesNotExist, Actor.DoesNotExist, ManagementCycle.DoesNotExist) as exc:
            raise CommandError(
                "Prepare primero los usuarios, el actor y el ciclo sintéticos."
            ) from exc

        periods = []
        for period_type, sequence, name, start, end, due in self._period_defaults(cycle.year):
            period, _ = ReportingPeriod.objects.get_or_create(
                cycle=cycle,
                period_type=period_type,
                sequence=sequence,
                defaults={
                    "name": name,
                    "start_date": start,
                    "end_date": end,
                    "due_date": due,
                    "status": ReportingPeriod.Status.OPEN,
                },
            )
            periods.append(period)

        quarterly = next(
            period
            for period in periods
            if period.period_type == ReportingPeriod.PeriodType.QUARTERLY
        )
        demo_execution = quarterly.executions.filter(responsible_actor=worker_actor).first()
        if demo_execution is not None:
            external = GovernanceReference.objects.filter(
                kind=GovernanceReference.Kind.EXTERNAL_REQUIREMENT,
                code="EXT-DEMO-01",
            ).first()
            if external is None:
                external = GovernanceReference.objects.create(
                    kind=GovernanceReference.Kind.EXTERNAL_REQUIREMENT,
                    code="EXT-DEMO-01",
                    name="Requerimiento externo sintético de demostración",
                )
            indicator_reference = GovernanceReference.objects.filter(
                kind=GovernanceReference.Kind.INDICATOR,
                code="KPI-DEMO-01",
            ).first()
            if indicator_reference is None:
                indicator_reference = GovernanceReference.objects.create(
                    kind=GovernanceReference.Kind.INDICATOR,
                    code="KPI-DEMO-01",
                    name="Cumplimiento sintético del plan anual de Talento Humano",
                )
            for reference in (external, indicator_reference):
                ActivityReference.objects.get_or_create(
                    activity=demo_execution.activity,
                    reference=reference,
                    defaults={"source_label": reference.name},
                )

        cutoff = min(timezone.localdate(), cycle.end_date)
        if cutoff < cycle.start_date:
            cutoff = cycle.start_date
        created = 0
        for period in periods:
            if cutoff < period.start_date:
                continue
            latest = PeriodicReportSnapshot.objects.filter(
                period=period,
                scope=PeriodicReportSnapshot.Scope.ORGANIZATION,
                subject_actor__isnull=True,
                cutoff_date=cutoff,
                created_by=head,
            ).first()
            trace_missing = (
                period == quarterly and latest is not None and not latest.payload.get("audit_trail")
            )
            format_outdated = latest is not None and latest.format_version < REPORT_FORMAT_VERSION
            if latest is None or trace_missing or format_outdated:
                generate_periodic_report(period, cutoff, head)
                created += 1

        personal_latest = PeriodicReportSnapshot.objects.filter(
            period=quarterly,
            scope=PeriodicReportSnapshot.Scope.PERSONAL,
            subject_actor=worker_actor,
            cutoff_date=cutoff,
            created_by=worker,
        ).first()
        personal_trace_missing = personal_latest is not None and not personal_latest.payload.get(
            "audit_trail"
        )
        personal_format_outdated = (
            personal_latest is not None and personal_latest.format_version < REPORT_FORMAT_VERSION
        )
        if personal_latest is None or personal_trace_missing or personal_format_outdated:
            generate_periodic_report(
                quarterly,
                cutoff,
                worker,
                scope=PeriodicReportSnapshot.Scope.PERSONAL,
                subject_actor=worker_actor,
            )
            created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo de informes lista: {created} nuevos, "
                f"{PeriodicReportSnapshot.objects.filter(cycle=cycle).count()} totales."
            )
        )
