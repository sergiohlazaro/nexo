# ADR 0002 — Una base SQLite por espacio de trabajo más una base global

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Cada espacio representa un cliente cuyos datos deben estar estrictamente separados. Se exige
que una consulta en un espacio no pueda recuperar datos de otro, y que eliminar un espacio
elimine sus datos. La búsqueda transversal es una funcionalidad explícita y auditada.

## Opciones evaluadas

| Criterio | Base por espacio | Base única con `workspace_id` |
|---|---|---|
| Aislamiento | **Estructural**: un fallo de filtro no puede cruzar espacios; el handle solo ve su fichero | Depende de que **todas** las consultas (SQL, FTS5, KNN de `sqlite-vec`) filtren bien. `vec0` necesita *partition keys* para filtrar antes del KNN |
| Borrado de un espacio | Borrar el directorio (más limpieza del WAL) | `DELETE` en cascada + `VACUUM`; restos en páginas libres |
| Copias / exportación por cliente | Copiar un fichero | Exportación selectiva |
| Cifrado futuro (SQLCipher) | Clave por cliente | Una clave para todo |
| Migraciones | N bases que migrar (ver abajo) | Una |
| Búsqueda transversal | Abrir N bases y fusionar con RRF | Una consulta sin filtro |
| Rendimiento | Índices más pequeños; con pocos espacios, despreciable | Similar |

## Decisión

Se mantiene **una base por espacio** (`workspaces/<uuid>/workspace.db`) y una **base global**
(`nexo.db`: usuarios, espacios, pertenencias, áreas, auditoría).

**Migraciones con Alembic:** dos entornos independientes en `migrations/global/` y
`migrations/workspace/`, cada uno con su `env.py` y su tabla `alembic_version`.

- `nexo db upgrade` migra la base global y después **itera** sobre todos los espacios no
  eliminados. Antes de migrar un espacio copia su base con la API de *backup* de SQLite
  (`workspace.db.pre-<rev>`); si la migración falla, ese espacio queda marcado y los demás
  continúan.
- Al crear un espacio, se crea la base y se aplica `upgrade head`.
- `WorkspaceStore` comprueba la revisión al abrir; si no coincide con `head`, **no abre** el
  espacio y la interfaz indica que hay que migrar (sin migraciones implícitas al arrancar).
- Las tablas virtuales (FTS5, `vec0`) y los *triggers* se crean con `op.execute()` y se
  excluyen del *autogenerate* (`include_object`).
- SQLite necesita `render_as_batch=True` para `ALTER TABLE` complejos.

**Búsqueda transversal:** servicio específico que recibe una lista explícita de espacios
autorizados, consulta cada base por separado y fusiona con RRF etiquetando el origen;
registra un evento de auditoría. Se implementa después del MVP.

## Consecuencias

- Las pruebas de aislamiento son sencillas: dos espacios, dos ficheros.
- No se pueden hacer *joins* entre espacios (deseable).
- Las migraciones deben ser robustas y probadas sobre varias bases en CI local.
- Con decenas de espacios abiertos, la caché de engines debe ser LRU (p. ej. 16).
