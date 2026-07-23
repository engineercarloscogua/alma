#!/usr/bin/env python
"""Utilidad de línea de comandos para administrar ALMA."""

import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "alma.config.settings.local")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "No fue posible importar Django. Active el entorno virtual e instale las dependencias."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
