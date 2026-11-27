# ADR 0008 — Extracción de documentos y licencias

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

PDF es el formato principal. Se necesita texto **por página**, idealmente con información de
tamaño de fuente para detectar títulos, y el índice de marcadores. Uso personal, local, sin
distribución ni servicio a terceros. Los PDF son entradas no confiables.

## Opciones para PDF

| Biblioteca | Licencia | Texto por página | Estructura (fuentes, bloques, TOC) | Tablas | Velocidad | Notas |
|---|---|---|---|---|---|---|
| **PyMuPDF** (MuPDF) | **AGPL-3.0** o comercial | Excelente | Bloques, tamaños de fuente, `get_toc()` | `find_tables()` | Muy rápida | Binario C; historial de CVE de MuPDF |
| **pypdfium2** (PDFium) | Apache-2.0 / BSD-3 | Muy buena | Marcadores sí; fuentes limitado | No | Muy rápida | Motor de Chrome, muy probado frente a ficheros hostiles |
| **pdfplumber** (pdfminer.six) | MIT | Buena | Caracteres con fuente y posición | Buena | Lenta | Puro Python |
| **pypdf** | BSD-3 | Aceptable | Marcadores; sin fuentes fiables | No | Media | Puro Python, peor con maquetación compleja |

**AGPL-3.0 en tu caso:** las obligaciones de la AGPL (ofrecer el código fuente) se activan al
**distribuir** el programa o al ofrecerlo **a otros usuarios a través de la red**. Un uso
personal en `127.0.0.1` no las activa. Si algún día NEXO se distribuye, se comparte con un
equipo o se ofrece como servicio, habría que publicar el código de NEXO bajo AGPL, comprar
licencia comercial o cambiar de biblioteca. Por eso el extractor va detrás de una interfaz.

## Decisión (recomendada)

- **PyMuPDF** como extractor de PDF, detrás de la interfaz `Extractor`, con la licencia
  anotada en `README.md` y en `pyproject.toml`.
- Mantener `pypdfium2` como sustituto documentado (licencia permisiva) si cambian las
  condiciones de uso.
- Otros formatos del MVP: TXT/Markdown con la biblioteca estándar y `markdown-it-py` (MIT) para
  apartados; **DOCX**: ver la actualización al final de este ADR.
- OCR (Tesseract/OCRmyPDF) fuera del MVP.
- Endurecimiento: límites de páginas y de tiempo por documento, procesamiento solo en el
  worker, sin ejecutar JavaScript ni adjuntos del PDF. Aislamiento en contenedor sin red en una
  fase posterior (ADR 0013).

## Alternativas

- Elegir **pypdfium2** desde el principio: evita la cuestión de licencia a cambio de peor
  detección de títulos. Opción razonable si prefieres no tener ninguna dependencia AGPL.

## Consecuencias

- Dependencia AGPL en un proyecto personal; documentada.
- Hay que vigilar las actualizaciones de seguridad de PyMuPDF.

## Actualización (27-11-2026, Fase 2) — DOCX sin python-docx

Se descarta `python-docx` (arrastra `lxml`, una biblioteca nativa) en favor de leer el
contenedor con `zipfile` de la biblioteca estándar y el XML con **`defusedxml`** (pura
Python, licencia PSF), aprobado por el usuario. Motivos: una dependencia menor, y el control
del ZIP lo hace NEXO directamente antes de leer nada (`nexo/ingestion/docx.py`):

- máximo 1 000 entradas, 200 MB descomprimidos y relación de compresión ≤ 100 en entradas
  de más de 10 MB (bomba ZIP);
- rechazo de entradas cifradas y de documentos con macros (`macroEnabled` o
  `vbaProject.bin`);
- XML con `forbid_dtd`, `forbid_entities` y `forbid_external` (XXE, *billion laughs*);
- solo se leen `word/document.xml` y `word/styles.xml`; nunca medios ni objetos incrustados.

Títulos detectados por nombre de estilo (`heading N`, `Title`, también con identificadores
localizados como `Ttulo1`) o por `outlineLvl`; tablas como filas `celda | celda`. DOCX no
tiene páginas fiables, así que los fragmentos no llevan número de página.
