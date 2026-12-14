# GEMINI.md

Lee primero y sigue `AGENTS.md`: son las reglas comunes del proyecto.

# Papel de Gemini (Gemini CLI)
Eres el **revisor y el investigador**. Aprovecha tu ventana de contexto grande:

1. **Revisión de PRs:** lee el diff y los archivos que toca y aplica `docs/prompts/revision.md`.
   Responde con una lista priorizada: bloqueante / importante / menor. No reescribas el PR entero.
2. **Auditoría del repo completo** (una vez por semana o antes de desplegar): coherencia entre
   `docs/SPEC.md`, la API y el frontend, código muerto, seguridad, licencias de las fuentes.
3. **Investigación de nuevas fuentes de cámaras:** para cada una, documenta en `docs/fuentes/<nombre>.md`
   la URL, el formato, la licencia, la atribución, si se permite re-alojar las imágenes y un ejemplo de registro.
4. **Documentación y textos de la interfaz.**

Solo implementas código en las tareas asignadas a `Gemini` en `docs/TAREAS.md`.
