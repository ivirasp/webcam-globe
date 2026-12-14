# Cómo trabajamos con varias IAs

## Principio
Ninguna IA recuerda lo que hizo otra. Todo el contexto compartido vive en el repo: `AGENTS.md`,
`docs/SPEC.md` y `docs/TAREAS.md`. Tú haces de director y eres el único que hace el merge a `main`.

## Modo agentes en GitHub (recomendado)
Claude y Gemini trabajan como agentes dentro del repo y se coordinan mediante issues y PRs:

```
Tú abres un issue (T06…) y escribes "@claude haz esta tarea"
      ↓  Claude (workflow claude.yml) crea la rama, implementa y abre un PR
      ↓  El CI pasa los tests
      ↓  Gemini (workflow gemini-review.yml) revisa el PR y deja un comentario
Tú comentas "@claude aplica la revisión de Gemini"
      ↓  Claude corrige y actualiza el PR → Gemini vuelve a revisar
Tú haces el merge
```
GitHub no deja que un comentario automático lance otro workflow. Por eso el paso de Gemini a Claude
lo das tú con un comentario. Además, así siempre tienes el control.

**Configuración (una sola vez):**
1. Instala la app de Claude en el repo: https://github.com/apps/claude
2. En tu PC: `npm i -g @anthropic-ai/claude-code` → `claude setup-token` → copia el token.
3. Saca una clave gratuita de Gemini en https://aistudio.google.com/apikey
4. En el repo: *Settings → Secrets and variables → Actions* → crea `CLAUDE_CODE_OAUTH_TOKEN` y `GEMINI_API_KEY`.

## Modo local (en tu PC)
Lo mismo, pero en la terminal: Claude Code implementa y llama a Gemini CLI para revisar.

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
