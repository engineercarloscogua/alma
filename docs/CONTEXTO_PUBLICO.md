# Contexto público de ALMA

**Versión:** 0.7.0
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
- `responsibilities`: actividades, asignaciones RACI e importación validada.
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

1. Fase 7B: tablero ejecutivo gráfico con indicadores estratégicos, operativos
   y de diagnóstico, dimensiones, semáforos, tendencias y resultado general.
2. Fase 7C: demo desplegada con datos completamente sintéticos y
   endurecimiento.
3. Fase 8: RAG sobre contenido de evidencias, sujeta a autorización,
   clasificación y controles de privacidad adicionales.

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

El proyecto cuenta con migraciones reproducibles, 54 pruebas automatizadas,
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
