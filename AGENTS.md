# Instrucciones de continuidad para ALMA

Antes de modificar este repositorio:

1. Leer completo `docs/CONTEXTO_PUBLICO.md`.
2. Si existe localmente, leer también `docs/CONTEXTO_DESARROLLO.md`; contiene
   información institucional privada y nunca debe incluirse en Git.
3. Si existe localmente, consultar
   `docs/Propuesta_Arquitectura_ALMA_Gestion_Talento_Humano.docx` cuando la tarea
   afecte arquitectura, alcance o despliegue. Este archivo tampoco se publica.
4. Revisar `git status` y conservar cualquier cambio ajeno a la tarea.

Reglas permanentes:

- Usar Python 3.12 y Django 5.2 LTS en su parche de seguridad más reciente.
- Mantener un monolito modular; ningún módulo debe acceder directamente a
  detalles internos de otro sin una interfaz clara.
- PostgreSQL es la base de datos de entornos compartidos y productivos. SQLite
  solo se permite para desarrollo local y pruebas.
- No cargar datos personales reales ni evidencias institucionales en la demo.
- No registrar información médica o sensible del personal en documentación,
  fixtures, pruebas o mensajes de registro.
- Toda acción que cambie responsabilidades, avances, evidencias, aprobaciones,
  fórmulas, metas o resultados debe ser auditable.
- La IA no puede aprobar avances, modificar resultados ni reemplazar decisiones
  de la jefatura.
- Agregar pruebas para cada regla de negocio y ejecutar `manage.py check`,
  `pytest` y `ruff` antes de cerrar una fase.
- Actualizar el contexto privado al terminar cada sesión con cambios materiales
  y reflejar únicamente decisiones no sensibles en `docs/CONTEXTO_PUBLICO.md`.

Convenciones:

- Código, nombres técnicos y migraciones en inglés.
- Textos de interfaz y documentación funcional en español.
- Modelos con UUID cuando representen entidades de negocio expuestas.
- Fechas y horas almacenadas con zona horaria; zona institucional:
  `America/Bogota`.
- Cambios de alcance se registran primero en el backlog del documento de
  contexto y luego se asignan a una fase.

Inteligencia estructural local:

- Cuando `codebase-memory-mcp` esté disponible, consultar primero el proyecto
  indexado y usar el grafo para localizar símbolos, rutas, dependencias e
  impacto antes de abrir archivos de forma masiva.
- El índice se limita a la raíz de ALMA. Nunca modificar `.cbmignore` para
  incorporar secretos, bases locales, evidencias, datos personales o
  documentación institucional privada sin autorización expresa.
- Si el grafo no existe o quedó desactualizado tras cambios materiales,
  ejecutar una indexación controlada antes del análisis estructural.
