# ALMA

Aplicación web para administrar, supervisar y medir la gestión de la Oficina de
Talento Humano y su División de Seguridad y Salud en el Trabajo.

## Estado

Las fases 1 a 7A están completadas. La versión actual incluye la fundación
técnica, matriz RACI, planeación por periodos, seguimiento versionado, evidencias
protegidas, decisiones de jefatura, medición reproducible mediante indicadores
y tableros e informes periódicos con trazabilidad de auditoría. También incorpora
un asistente consultivo sobre los registros estructurados de actividades y un
corpus autorizado, con permisos por objeto, citas verificables, registro de
consumo y una pasarela intercambiable de proveedores. La fase 7A agrega planes
anuales por vigencia, clonación controlada, fechas pendientes, aplicabilidad,
frecuencias separadas y reasignaciones auditables sin alterar el historial.
La versión 0.7.1 añade una vista paginada y filtrable de la matriz, detalle RACI
y trazabilidad por actividad, revisión de fichas de indicadores en borrador y
creación auditable del plan inicial desde el catálogo importado.
La siguiente fase construirá el tablero ejecutivo gráfico; después se realizará
el despliegue de la demo y el endurecimiento.

La interfaz incluye navegación adaptable y una guía flotante contextual que
explica el propósito, la secuencia recomendada y las precauciones de cada
módulo sin interrumpir la operación.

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
- `/responsabilidades/`: matriz, responsables RACI y cobertura de cumplimiento;
- `/planeacion/`: ciclos, planes anuales clonables, periodos y seguimientos;
- `/indicadores/`: fichas, mediciones, semáforos y resultado general;
- `/informes/`: tableros, informes versionados, auditoría y exportación XLSX;
- `/asistente/`: consultas sobre actividades y fuentes autorizadas, con citas y evaluación;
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

Una vez revisada la carga, el plan inicial se simula y se crea en borrador con:

```powershell
.\.venv\Scripts\python.exe manage.py bootstrap_annual_plan `
  --year 2026 `
  --username USUARIO_JEFATURA `
  --name "Gestión TH 2026"
```

El comando no guarda cambios sin `--commit`. Conserva las corresponsabilidades
en la matriz, elige el responsable R principal para el plan, crea periodos sin
fechas y registra cada incorporación en la bitácora; no crea avances,
evidencias, mediciones ni resultados.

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
.\.venv\Scripts\python.exe manage.py seed_ai_demo
```

Los informes mensuales, trimestrales, semestrales y anuales se generan desde el
mismo motor. Cada versión conserva fecha de corte, alcance, cobertura, datos
excluidos, versión del resultado general, huella SHA-256 y la cadena fuente o
requisito → actividad → responsable → evidencia → decisión → resultado. Las
descargas XLSX quedan registradas y las celdas se protegen contra la inyección
de fórmulas.

## Asistente de IA controlado

El proveedor se configura exclusivamente mediante variables de entorno. Las
pruebas y la instalación inicial usan un proveedor simulado que no accede a
Internet:

```env
ALMA_LLM_PROVIDER=mock
ALMA_LLM_MODEL=gemini-2.5-flash
GEMINI_API_KEY=
```

Para activar Gemini se cambia `ALMA_LLM_PROVIDER=gemini` y se entrega la clave
como `GEMINI_API_KEY` o `GOOGLE_API_KEY` en el entorno seguro del servidor.
Nunca debe escribirse una clave en el repositorio.

El asistente recupera primero los seguimientos visibles para el usuario mediante
los mismos permisos del módulo de planeación. Puede responder sobre actividad,
responsable, periodo, estado, porcentaje de avance, último reporte, referencias
y enlaces de evidencia. Cada respuesta conserva una instantánea auditable del
registro citado.

En esta fase los archivos de evidencia no se abren, extraen, indexan ni envían al
proveedor. Solo se incorpora su metadato mínimo y un enlace autenticado —o el
enlace externo registrado—. El RAG sobre el contenido de evidencias se reserva
para una fase futura con controles adicionales de clasificación, autorización y
retención.

Además, solo los documentos vigentes, visibles para el usuario y marcados
expresamente para procesamiento externo pueden formar parte del contexto. Las
fuentes sensibles se bloquean, las respuestas sin citas verificables se
presentan como no sustentadas y Gemini no dispone de acciones para modificar,
aprobar o recalcular información de ALMA. La demo usa únicamente datos y corpus
sintéticos.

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
