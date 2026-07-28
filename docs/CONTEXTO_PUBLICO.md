# Contexto público de ALMA

**Versión:** 0.4.0
**Estado:** fases de fundación, responsabilidades, seguimiento e indicadores completadas.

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
- Importaciones en modo simulación por defecto.

## Módulos disponibles

- `core`: servicios transversales y monitoreo.
- `identity`: usuarios y autenticación.
- `organization`: actores, perfiles y vigencias.
- `governance`: fuentes y referencias de cumplimiento.
- `responsibilities`: actividades, asignaciones RACI e importación validada.
- `planning`: ciclos, periodos, ejecuciones y avances versionados.
- `evidence`: archivos o enlaces con versiones, metadatos y huella SHA-256.
- `approvals`: envío, aprobación, devolución, rechazo, cierre e historial.
- `indicators`: fichas versionadas, mediciones, aprobación, semáforos,
  cobertura y resultados por dimensión/general.

## Próximas fases

1. Tableros ampliados e informes periódicos exportables.
2. Asistente de consulta con permisos y referencias a fuentes autorizadas.
3. Demo desplegada con datos completamente sintéticos y endurecimiento.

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

El proyecto cuenta con migraciones reproducibles, 25 pruebas automatizadas,
82 % de cobertura, análisis estático y comprobaciones de configuración para
desarrollo y producción. Las evidencias no se exponen mediante una ruta pública
de medios, las decisiones funcionales se validan en el servidor y las fórmulas
vigentes no pueden modificarse sin crear una nueva versión.
