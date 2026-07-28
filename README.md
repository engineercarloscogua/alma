# ALMA

Aplicación web para administrar, supervisar y medir la gestión de la Oficina de
Talento Humano y su División de Seguridad y Salud en el Trabajo.

## Estado

Las fases 1 a 5 están completadas. La versión actual incluye la fundación
técnica, matriz RACI, planeación por periodos, seguimiento versionado, evidencias
protegidas, decisiones de jefatura, medición reproducible mediante indicadores
y tableros e informes periódicos con trazabilidad de auditoría. La siguiente
fase incorporará el asistente de consulta con fuentes y permisos.

El alcance público y el avance por fases se mantienen en
[`docs/CONTEXTO_PUBLICO.md`](docs/CONTEXTO_PUBLICO.md). El contexto
institucional detallado se conserva únicamente fuera del control de versiones.

## Requisitos

- Python 3.12
- PostgreSQL 18 para entornos compartidos o productivos
- SQLite únicamente para desarrollo local y pruebas rápidas

## Puesta en marcha local

En PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

La aplicación quedará disponible en `http://127.0.0.1:8000/` y la comprobación
de salud en `http://127.0.0.1:8000/health/`.

Después de crear un superusuario, la interfaz funcional está disponible en:

- `/cuenta/login/`: acceso;
- `/panel/`: seguimientos propios o vista consolidada de jefatura;
- `/planeacion/`: ciclos, periodos y programación desde la matriz RACI;
- `/indicadores/`: fichas, mediciones, semáforos y resultado general;
- `/informes/`: tableros, informes versionados, auditoría y exportación XLSX;
- `/admin/`: parametrización técnica.

Los archivos cargados no se publican como contenido estático. Su descarga exige
autenticación y acceso al seguimiento correspondiente.

## Importación de la matriz maestra

La fase 2 incorpora un importador seguro. Sin `--commit` siempre ejecuta una
simulación y revierte todos los cambios:

```powershell
.\.venv\Scripts\python.exe manage.py import_responsibility_matrix `
  "..\outputs\matriz_responsabilidad_contractual_2026\Matriz_Responsabilidades_TH_Contratistas_R_Final_2026.xlsx" `
  --year 2026
```

Después de revisar el reporte, la confirmación explícita es:

```powershell
.\.venv\Scripts\python.exe manage.py import_responsibility_matrix `
  "..\outputs\matriz_responsabilidad_contractual_2026\Matriz_Responsabilidades_TH_Contratistas_R_Final_2026.xlsx" `
  --year 2026 `
  --commit
```

La importación es idempotente para actividades, fuentes, responsables y
asignaciones. Cada ejecución confirmada conserva su propio registro de
auditoría e incidencias.

## Importación de indicadores

El catálogo de indicadores también se valida en simulación por defecto:

```powershell
.\.venv\Scripts\python.exe manage.py import_indicator_catalog `
  "..\outputs\matriz_responsabilidad_contractual_2026\Matriz_Responsabilidades_TH_Contratistas_R_Final_2026.xlsx" `
  --year 2026
```

`--commit` crea definiciones en borrador; nunca las activa automáticamente. La
activación exige responsable vinculado y revisión de las metas provisionales.
Una fórmula vigente es inmutable: cualquier cambio crea una nueva versión.

Para una base preparada exclusivamente con identidades y ciclos sintéticos:

```powershell
.\.venv\Scripts\python.exe manage.py seed_indicator_demo
.\.venv\Scripts\python.exe manage.py seed_report_demo
```

Los informes mensuales, trimestrales, semestrales y anuales se generan desde el
mismo motor. Cada versión conserva fecha de corte, alcance, cobertura, datos
excluidos, versión del resultado general, huella SHA-256 y la cadena fuente o
requisito → actividad → responsable → evidencia → decisión → resultado. Las
descargas XLSX quedan registradas y las celdas se protegen contra la inyección
de fórmulas.

## Comprobaciones

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

## Contenedores

Para levantar la aplicación y PostgreSQL:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

## Estructura inicial

```text
alma/
├── docs/                 Contexto, propuesta y decisiones
├── src/
│   ├── alma/             Configuración principal de Django
│   ├── apps/             Módulos funcionales
│   ├── static/           Estilos y recursos
│   └── templates/        Interfaces del servidor
├── tests/                Pruebas automatizadas
├── compose.yaml
├── Dockerfile
├── manage.py
└── pyproject.toml
```
