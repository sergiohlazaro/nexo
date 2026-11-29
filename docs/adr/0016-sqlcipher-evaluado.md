# ADR 0016 — SQLCipher: evaluado, no se activa todavía

- Estado: **sustituido** por el ADR 0017 (29-11-2026): el cifrado se implementó con
  la gestión de claves descrita allí.
- Fecha: 29-11-2026

## Contexto

`docs/REQUISITOS.md` §7.4 cubre el cifrado en reposo con BitLocker en el anfitrión y deja
SQLCipher por espacio para una fase posterior. En la Fase 7 se evaluó con un *spike*
(`spikes/sqlcipher_spike.py`), en un entorno aparte con `sqlcipher3` (SQLCipher 4.20,
SQLite 3.54 empaquetado) y `sqlite-vec` 0.1.9, sobre 5 000 fragmentos sintéticos.

## Resultados del *spike*

| Comprobación | Resultado |
|---|---|
| Cifrado en reposo | Sin cabecera SQLite ni texto legible en el fichero |
| Clave errónea | Rechazada («file is not a database») |
| FTS5 con `unicode61 remove_diacritics 2` | Funciona |
| `sqlite-vec` (carga de extensión y KNN `vec0`) | Funciona |
| API de copia en línea (cifrada → cifrada) | Funciona |
| SQLAlchemy (`create_engine(..., module=sqlcipher3)`) | Funciona |
| Coste (datos en caché) | Carga ×1,01; FTS ×0,96; KNN ×0,65 (sin diferencia apreciable) |
| `sqlite3` estándar | No abre la base: las herramientas y el código que lo usan hay que adaptarlos |

Técnicamente es viable.

## Decisión

No se cifran todavía las bases de NEXO con SQLCipher. Se mantiene BitLocker como control de
cifrado en reposo (riesgo residual 3 de `SECURITY.md`). El cifrado se implementará cuando
se aborde la **gestión de la clave**, que es la parte difícil:

- La clave no puede vivir junto a los datos (anularía el cifrado) y NEXO arranca como
  servicio sin usuario delante (`nexo serve`, systemd, copia diaria). Hace falta un paso de
  desbloqueo (contraseña maestra → Argon2id → clave) y compartirla de forma segura con el
  worker y con la copia programada.
- Una contraseña olvidada hace los datos irrecuperables: requiere un procedimiento de
  recuperación (clave de recuperación impresa) antes de cifrar datos reales.
- Hay que adaptar todo lo que usa `sqlite3` directamente (lectura de la revisión, copias,
  exportación, validación de importaciones) y migrar las bases existentes con
  `sqlcipher_export`.
- `sqlcipher3` trae su propia SQLite: añade una dependencia nativa que se actualiza aparte.

## Alternativas

- **Activar SQLCipher ya con la clave en `.env`**: no protege frente a quien copie el
  disco de WSL (la clave estaría al lado). Rechazada.
- **Cifrar solo las copias y exportaciones** (p. ej. `age` o AES-GCM con contraseña):
  protege lo que sale del equipo, que es el riesgo mayor. Candidata para una fase próxima.
- **Solo BitLocker**: protege el disco apagado; no protege frente a otro proceso del
  usuario con el equipo encendido (igual que SQLCipher desbloqueado).

## Consecuencias

- Las copias de seguridad y los archivos `.nexo` contienen la documentación **sin cifrar**:
  la interfaz y la CLI lo advierten y se generan con permisos `0600`.
- Confirmar que BitLocker está activo en la unidad de Windows que contiene el disco de WSL2
  sigue siendo una acción del usuario.
