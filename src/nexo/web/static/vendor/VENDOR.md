# Ficheros de terceros

Servidos localmente (sin CDN). Descargados el 27-11-2026 desde el registro npm vía
jsDelivr. Para actualizar: descargar la versión exacta, comprobar el SHA-256 y anotarlo aquí.

| Fichero | Paquete | Versión | Licencia | SHA-256 |
|---|---|---|---|---|
| `htmx.min.js` | `htmx.org` (`dist/htmx.min.js`) | 2.0.11 | 0BSD | `d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717` |
| `alpine-csp.min.js` | `@alpinejs/csp` (`dist/cdn.min.js`) | 3.17.5 | MIT | `48c170c92032e527cbae71b8ce75cf1f96ca06fa869a6120ef0fe438d8e92c36` |

Notas:

- Se usa la build **CSP** de Alpine.js porque la estándar evalúa expresiones con
  `new Function` y exigiría `unsafe-eval` (ADR 0011). Los componentes se registran con
  `Alpine.data()` en `static/js/app.js`.
- htmx se configura con `allowEval: false`, `allowScriptTags: false`,
  `includeIndicatorStyles: false` y `selfRequestsOnly: true` (meta `htmx-config` en
  `base.html`).
