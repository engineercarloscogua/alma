from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.planning.services import create_management_cycle_from_catalog


class Command(BaseCommand):
    help = (
        "Crea un ciclo anual en borrador desde las responsabilidades importadas. "
        "Por defecto simula y revierte; use --commit para conservarlo."
    )

    def add_arguments(self, parser):
        parser.add_argument("--year", type=int, required=True, help="Vigencia del catálogo.")
        parser.add_argument(
            "--username",
            required=True,
            help="Usuario de jefatura que autoriza y queda en la bitácora.",
        )
        parser.add_argument("--name", default="", help="Nombre visible del ciclo.")
        parser.add_argument(
            "--commit",
            action="store_true",
            help="Confirma la creación. Sin esta opción se revierte todo.",
        )

    def handle(self, *args, **options):
        user_model = get_user_model()
        try:
            user = user_model.objects.get(username=options["username"], is_active=True)
        except user_model.DoesNotExist as exc:
            raise CommandError("No existe un usuario activo con ese nombre.") from exc

        try:
            with transaction.atomic():
                cycle, summary = create_management_cycle_from_catalog(
                    year=options["year"],
                    name=options["name"],
                    user=user,
                )
                if not options["commit"]:
                    transaction.set_rollback(True)
        except (ValidationError, PermissionDenied) as exc:
            messages = getattr(exc, "messages", [str(exc)])
            raise CommandError("; ".join(messages)) from exc

        mode = "CREACIÓN CONFIRMADA" if options["commit"] else "SIMULACIÓN"
        self.stdout.write(self.style.SUCCESS(f"ALMA · PLAN ANUAL · {mode}"))
        self.stdout.write(f"Ciclo: {cycle.name}")
        self.stdout.write(f"Actividades: {summary['activities']}")
        self.stdout.write(f"Periodos en borrador: {summary['periods']}")
        self.stdout.write(
            "Actividades con corresponsabilidad R conservada en la matriz: "
            f"{summary['co_responsible_activities']}"
        )
        if not options["commit"]:
            self.stdout.write(
                self.style.WARNING(
                    "No se guardaron cambios. Repita con --commit para crear el plan."
                )
            )
