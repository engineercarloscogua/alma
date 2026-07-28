from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.indicators.importers import (
    IndicatorCatalogImporter,
    IndicatorCatalogValidationError,
)


class Command(BaseCommand):
    help = (
        "Valida el catálogo de indicadores. Por defecto simula; "
        "use --commit para guardar definiciones en borrador."
    )

    def add_arguments(self, parser):
        parser.add_argument("source", type=Path, help="Ruta del catálogo XLSX.")
        parser.add_argument("--year", type=int, default=2026, help="Vigencia.")
        parser.add_argument(
            "--commit",
            action="store_true",
            help="Guarda la importación; nunca activa definiciones automáticamente.",
        )
        parser.add_argument("--json", action="store_true", help="Salida JSON.")

    def handle(self, *args, **options):
        importer = IndicatorCatalogImporter(
            options["source"],
            effective_year=options["year"],
            dry_run=not options["commit"],
        )
        try:
            report = importer.execute()
        except IndicatorCatalogValidationError as exc:
            raise CommandError(str(exc)) from exc
        if options["json"]:
            self.stdout.write(report.as_json())
            return
        mode = "IMPORTACIÓN CONFIRMADA" if report.committed else "SIMULACIÓN"
        self.stdout.write(self.style.SUCCESS(f"ALMA · {mode}"))
        self.stdout.write(f"Archivo: {report.source_path}")
        self.stdout.write(f"SHA-256: {report.source_sha256}")
        self.stdout.write(f"Vigencia: {report.effective_year}")
        for key, value in sorted(report.counters.items()):
            self.stdout.write(f"  - {key}: {value}")
        self.stdout.write(f"Incidencias: {len(report.issues)}")
        for issue in report.issues[:20]:
            self.stdout.write(
                self.style.WARNING(
                    f"  - [{issue.code}] fila {issue.row} {issue.indicator_code}: {issue.message}"
                )
            )
        if not report.committed:
            self.stdout.write(
                self.style.WARNING(
                    "No se guardaron cambios. --commit crea versiones en borrador; "
                    "la activación siempre requiere aprobación posterior."
                )
            )
