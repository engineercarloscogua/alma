from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.responsibilities.importers import (
    MatrixValidationError,
    ResponsibilityMatrixImporter,
)


class Command(BaseCommand):
    help = (
        "Valida e importa la matriz maestra. Por defecto ejecuta una simulación; "
        "use --commit para guardar cambios."
    )

    def add_arguments(self, parser):
        parser.add_argument("source", type=Path, help="Ruta del archivo XLSX maestro.")
        parser.add_argument("--year", type=int, default=2026, help="Vigencia de la matriz.")
        parser.add_argument(
            "--commit",
            action="store_true",
            help="Confirma la importación. Sin esta opción no se conserva ningún cambio.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Presenta el reporte completo como JSON.",
        )

    def handle(self, *args, **options):
        importer = ResponsibilityMatrixImporter(
            options["source"],
            effective_year=options["year"],
            dry_run=not options["commit"],
        )
        try:
            report = importer.execute()
        except MatrixValidationError as exc:
            raise CommandError(str(exc)) from exc

        if options["json"]:
            self.stdout.write(report.as_json())
            return

        mode = "IMPORTACIÓN CONFIRMADA" if report.committed else "SIMULACIÓN"
        self.stdout.write(self.style.SUCCESS(f"ALMA · {mode}"))
        self.stdout.write(f"Archivo: {report.source_path}")
        self.stdout.write(f"SHA-256: {report.source_sha256}")
        self.stdout.write(f"Vigencia: {report.effective_year}")
        self.stdout.write("Conteos:")
        for key, value in sorted(report.counters.items()):
            self.stdout.write(f"  - {key}: {value}")
        self.stdout.write(f"Incidencias: {len(report.issues)}")
        for issue in report.issues[:20]:
            location = f"{issue.sheet_name}"
            if issue.row_number:
                location += f":{issue.row_number}"
            self.stdout.write(
                self.style.WARNING(
                    f"  - [{issue.issue_code}] {location} {issue.record_code}: {issue.message}"
                )
            )
        if len(report.issues) > 20:
            self.stdout.write(f"  ... {len(report.issues) - 20} incidencias adicionales.")
        if not report.committed:
            self.stdout.write(
                self.style.WARNING(
                    "No se guardaron cambios. Revise el reporte y repita con "
                    "--commit para importar."
                )
            )
