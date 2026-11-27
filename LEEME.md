# Kit de arranque de NEXO para Claude Code

Contenido:

| Fichero | Para qué sirve |
|---|---|
| `CLAUDE.md` | Contexto permanente que Claude Code carga en cada sesión |
| `docs/REQUISITOS.md` | Requisitos completos (tu prompt original, ordenado y actualizado) |
| `docs/prompts/FASE_0.md` | Prompt para la primera sesión: entorno y arquitectura |
| `docs/prompts/FASE_1.md` | Prompt para la segunda sesión: base de la aplicación y primera vertical documental |
| `.claude/settings.json` | Permisos, sandbox y hooks del proyecto |
| `.claude/hooks/` | Guarda de comandos y formateo automático con Ruff |
| `.gitignore`, `.env.example` | Base del repositorio |

## 1. Preparar Windows

1. **Red de WSL2.** En `%UserProfile%\.wslconfig`:

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

   Después, en PowerShell: `wsl --shutdown`. Así `localhost:1234` desde WSL2 llega a LM Studio.
2. **LM Studio.** Arranca el servidor local (pestaña de desarrollador) en el puerto 1234 y deja
   **desactivada** la opción de servir en la red local. Ten cargado un modelo de chat y uno de
   embeddings. La Fase 0 te dirá si el de embeddings sirve para español.
3. **Cifrado.** Comprueba que BitLocker está activo en el disco donde vive WSL2.

## 2. Preparar WSL2

```bash
# Dependencias del sandbox de Claude Code
sudo apt-get install -y bubblewrap socat

# Solo Ubuntu 24.04+: si esto devuelve 1, sigue la nota de AppArmor de la
# documentación de sandbox de Claude Code
sysctl kernel.apparmor_restrict_unprivileged_userns

# Directorio de datos reales (fuera del repositorio, Claude Code no puede leerlo)
mkdir -p ~/.local/share/nexo && chmod 700 ~/.local/share/nexo

# Proyecto, en el sistema de archivos de Linux
mkdir -p ~/proyectos/nexo && cd ~/proyectos/nexo
unzip ~/Descargas/nexo-kit.zip -d .   # ajusta la ruta del zip
git init
```

## 3. Primera sesión

```bash
cd ~/proyectos/nexo
code .
claude
```

1. Acepta el diálogo de confianza del directorio (si no, las reglas `allow` no se aplican).
2. Comprueba la configuración:
   - `/status` debe listar *Project settings*.
   - `/sandbox` debe mostrar el sandbox activo, sin la pestaña de dependencias pendientes.
   - `claude doctor` no debe marcar errores en `.claude/settings.json`. Si avisa de que
     `blockReadsOutsideWorkingDirectories` no existe, actualiza Claude Code.
3. Pasa a **modo plan** (`Shift+Tab`) y pega el contenido de `docs/prompts/FASE_0.md`.
4. Revisa los entregables y las decisiones que te proponga. Corrige lo que no te convenza.
5. En una sesión nueva, pega `docs/prompts/FASE_1.md` con las decisiones aprobadas.

## Cómo protege el kit los datos reales

- Los datos reales van en `~/.local/share/nexo`; el desarrollo usa `./var/dev` con datos
  sintéticos.
- `permissions.deny` bloquea lectura y edición de ese directorio con las herramientas de
  ficheros de Claude Code y con los comandos de shell que reconoce (`cat`, `head`…).
- El sandbox bloquea a nivel de sistema operativo la lectura de ese directorio para cualquier
  comando, incluidos scripts de Python.
- `blockReadsOutsideWorkingDirectories` impide leer fuera del proyecto.
- El hook `guard_bash.py` bloquea comandos que mencionen el directorio real, un
  `NEXO_DATA_DIR` fuera de `./var`, `0.0.0.0` o un LLM remoto.

## Notas

- **LM Studio y el sandbox.** Dentro del sandbox, `localhost` está aislado, así que las
  llamadas a LM Studio fallan. Claude Code te pedirá aprobación para repetirlas fuera del
  sandbox; apruébalas solo cuando sean llamadas a `localhost:1234` o pruebas marcadas como
  `llm`.
- **`git push` está bloqueado** y `git commit` pide confirmación. Haz tú los commits cuando
  revises cada fase.
- **Docker** no se usa en el MVP; queda reservado para aislar el parsing de documentos más
  adelante.
- Los subagentes y skills de revisión (`security-reviewer`, `ai-rag-reviewer`…) se crean a
  partir de la Fase 1, cuando ya haya código que revisar.
