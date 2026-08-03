# Contexto público de ALMA

**Versión:** 0.7.1
**Estado:** fases de fundación, responsabilidades, seguimiento, indicadores,
informes, asistente controlado y planeación anual reutilizable completadas.

## Propósito

ALMA es una aplicación web para organizar responsabilidades, realizar
seguimiento, conservar evidencias y calcular indicadores de gestión de Talento
Humano. El proyecto busca mantener trazabilidad histórica y facilitar la
preparación de informes periódicos.

## Arquitectura

- Python 3.12.
- Django 5.2 LTS.
- PostgreSQL para ambientes compartidos o productivos.
- Monolito modular con separación por dominios.
- Interfaz web progresiva y administración protegida.
- Navegación adaptable con ayuda contextual flotante por módulo.
- Importaciones en modo simulación por defecto.

## Módulos disponibles

- `core`: servicios transversales y monitoreo.
- `identity`: usuarios y autenticación.
- `organization`: actores, perfiles y vigencias.
- `governance`: fuentes y referencias de cumplimiento.
- `responsibilities`: actividades, asignaciones RACI, importación validada y
  vista paginada con filtros y detalle de cobertura.
- `planning`: ciclos, planes anuales por vigencia, frecuencias de ejecución y
  seguimiento, periodos, ejecuciones, reasignaciones y avances versionados.
- `evidence`: archivos o enlaces con versiones, metadatos y huella SHA-256.
- `approvals`: envío, aprobación, devolución, rechazo, cierre e historial.
- `indicators`: fichas versionadas, mediciones, aprobación, semáforos,
  cobertura y resultados por dimensión/general.
- `reports`: tableros por rol, informes periódicos inmutables, vistas de
  auditoría, exportación XLSX y registro de descargas.
- `ai_assistant`: consulta de actividades, responsables, estados, avances y
  enlaces visibles; corpus autorizado, citas verificables, pasarela
  Gemini/simulada y evaluación.

## Próximas fases

1. Fase 7A.2: catálogo canónico que relacione una actividad con múltiples
   contratos, funciones, políticas, procedimientos y requisitos externos sin
   duplicar ejecución ni evidencia.
2. Fase 7A.3: evaluación individual de evidencias, rúbricas, correcciones,
   versiones, decisión de la entrega y evaluador independiente para la jefatura.
3. Fase 7A.4: colaboración, dependencias, carga de trabajo, alertas,
   vencimientos, suplencias y continuidad operativa.
4. Fase 7B: tablero ejecutivo, cobertura externa, brechas, comparación anual y
   paquetes de auditoría reutilizables.
5. Fase 7C: demo desplegada y endurecimiento de seguridad, archivos, copias,
   restauración, privacidad, rendimiento y monitoreo.
6. Fase 7D: piloto, aceptación por rol, depuración de datos, capacitación y
   auditoría simulada.
7. Fase 8: RAG sobre contenido de evidencias, sujeto a autorización,
   clasificación, antivirus, retención y controles de privacidad.
8. Fase 9: integraciones institucionales con identidad, SIGEP, gestión
   documental, comunicaciones y almacenamiento, una vez estabilizado el núcleo.

## Protección de información

Este repositorio público no debe contener:

- datos personales reales;
- matrices o documentos institucionales fuente;
- evidencias o expedientes;
- bases de datos locales;
- secretos, credenciales, llaves o certificados;
- contexto interno con nombres, rutas o decisiones reservadas.

La aplicación conserva el texto de origen durante una importación para permitir
auditoría, pero los datos institucionales solo deben procesarse en ambientes
privados y autorizados.

## Estado de calidad

El proyecto cuenta con migraciones reproducibles, 58 pruebas automatizadas,
80 % de cobertura, análisis estático y comprobaciones de configuración para
desarrollo y producción. Las evidencias no se exponen mediante una ruta pública
de medios, las decisiones funcionales se validan en el servidor y las fórmulas
vigentes no pueden modificarse sin crear una nueva versión. Los informes se
sellan con SHA-256, preservan sus exclusiones y restringen consulta y
exportación según el alcance de cada usuario. El asistente reutiliza esos
permisos para consultar registros estructurados, filtra el corpus antes de
llamar al proveedor, bloquea fuentes sensibles, exige citas y registra modelo,
consumo, latencia y evaluación sin otorgar capacidades de escritura. En la fase
actual solo expone enlaces protegidos a evidencias: no lee ni indexa el
contenido de los archivos. La planeación anual permite clonar una vigencia como
borrador sin copiar avances, evidencias ni resultados; exige completar fechas,
responsables y periodicidades antes de activarla y conserva una bitácora
inmutable de ajustes, aplicabilidad y reasignaciones. La experiencia guiada
incorpora instrucciones contextuales, navegación activa, menú móvil accesible y
preferencias locales sin almacenar información institucional.

La versión 0.7.1 permite revisar fichas de indicadores en borrador sin
confundirlas con resultados y construir, mediante una simulación reversible, el
plan anual inicial desde un catálogo ya validado. El plan nace en borrador, con
fechas pendientes y bitácora por actividad; no crea ejecuciones ni mediciones.
El catálogo identifica descripciones coincidentes para revisión humana y muestra
si cada registro apunta a obligaciones contractuales, funciones de planta,
procedimientos, políticas o marcos externos, sin consolidar automáticamente
responsabilidades que podrían requerir evidencia individual.

La experiencia diferencia expresamente la jefatura evaluadora del personal
evaluado. La jefatura supervisa, asigna y decide sobre las entregas; el personal
consulta sus responsabilidades, reporta avances, adjunta evidencias y atiende
observaciones. Los permisos del servidor mantienen esta separación aunque se
intente acceder directamente a una ruta.

Antes de activar una vigencia, el personal puede revisar las actividades que
quedaron asignadas en el plan y abrir una vista informativa del futuro formulario
de entrega. Allí se presentan los campos de porcentaje, resumen, riesgos,
próximos pasos, archivo físico digitalizado o enlace y observaciones, sin crear
resultados ficticios. Los controles se habilitan únicamente cuando la jefatura
complete fechas, active el ciclo y programe los seguimientos.
