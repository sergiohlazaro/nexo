# ADR 0003 — Búsqueda léxica con SQLite FTS5

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Hay que encontrar nombres, siglas, códigos de política e identificadores exactos en español,
con o sin tildes. FTS5 está compilado en el SQLite de Python (3.46.1, verificado en
`docs/ENTORNO.md`), así como los tokenizadores `unicode61 remove_diacritics 2` y `trigram`.

## Decisión

- Tabla `chunk_fts` FTS5 de **contenido externo** (`content='chunk', content_rowid='id'`) con
  columnas `text` y `section_path`, tokenizador `unicode61 remove_diacritics 2`,
  sincronizada por *triggers* `AFTER INSERT/UPDATE/DELETE` sobre `chunk`.
- Ordenación por `bm25()` con más peso al título del apartado.
- La consulta del usuario se **escapa** (cada término entre comillas dobles) para que no pueda
  inyectar sintaxis FTS5 (`NEAR`, `OR`, `*`, columnas). Se ofrecerá la sintaxis avanzada solo
  como opción explícita.
- Índice `trigram` **opcional por espacio** (`chunk_trigram`, `remove_diacritics 1`) para
  búsquedas de subcadena en siglas y nombres de aplicación. Desactivado por defecto: duplica
  aproximadamente el tamaño del índice.
- Fragmentos resaltados con `snippet()`.

## Alternativas

- **Whoosh / Tantivy**: más funciones (stemming en español), pero otro índice que sincronizar
  fuera de la transacción de SQLite.
- **Stemming en español**: FTS5 no lo incluye. La búsqueda semántica cubre la variación
  morfológica; si hace falta, se puede añadir más adelante una columna normalizada con
  Snowball sin cambiar la arquitectura.

## Consecuencias

- Sin stemming, "aprobación" no encuentra "aprobar" por vía léxica. Se acepta: la vía semántica
  lo compensa y la léxica se reserva para exactitud.
- `trigram` requiere consultas de al menos 3 caracteres.
