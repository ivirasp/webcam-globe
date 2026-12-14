# Cómo trabajamos con varias IAs

## Principio
Ninguna IA recuerda lo que hizo otra. Todo el contexto compartido vive en el repo: `AGENTS.md`,
`docs/SPEC.md` y `docs/TAREAS.md`. Tú haces de director y eres el único que hace el merge a `main`.

## Ciclo de una tarea
1. **Elegir tarea** en `docs/TAREAS.md` y crear la rama `<ia>/<ID>-<slug>`.
2. **Implementar** con la IA asignada:
   - Claude Code: `claude` en la raíz del repo → «Haz la tarea T06 de docs/TAREAS.md».
   - Gemini CLI: `gemini` en la raíz → «Haz la tarea T07 de docs/TAREAS.md».
   - IA gratuita (web): pega `docs/prompts/tarea-cerrada.md` y los archivos que indica.
3. **Probar:** `cd backend && pytest -q`. El CI de GitHub lo repite en cada PR.
4. **Revisión cruzada** por la IA de la columna «Revisa»:
   `gh pr diff <n> | gemini -p "$(cat docs/prompts/revision.md)"`
5. **Corregir** con la IA autora y pegar en el PR qué se aceptó de la revisión.
6. **Merge** (tú) y estado `hecha` en el tablero.

## Qué IA para qué
| Necesidad | IA |
|---|---|
| Código nuevo con varios archivos, depuración difícil | Claude |
| Leer el repo entero, revisar, documentar, investigar APIs | Gemini |
| Generar iconos o imágenes | Gemini |
| Tests unitarios, regex, funciones sueltas, segunda opinión | Gratuita |

## Reglas de seguridad
- A las IAs gratuitas **nunca** les pases `.env`, claves ni datos personales.
- No dejes que dos IAs trabajen a la vez en la misma rama.
