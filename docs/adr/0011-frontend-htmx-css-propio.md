# ADR 0011 — Frontend: Jinja2, HTMX, Alpine.js (build CSP) y CSS propio con variables

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

La interfaz es prioritaria y debe parecer un producto, con modo claro/oscuro, sin CDN y con una
CSP estricta (sin `unsafe-inline` ni `unsafe-eval`). Un único desarrollador (asistido por
Claude Code) y unas 15–20 piezas de interfaz (navegación lateral, tarjetas, tablas, insignias de
estado, formularios, modales, avisos, panel de citas).

## Decisión

- **Jinja2** con macros de componentes (`templates/components/`).
- **HTMX** para subida, estados de trabajos, búsqueda incremental y paneles. Configuración
  compatible con CSP: `htmx.config.allowEval = false`, `includeIndicatorStyles = false` y sin
  atributos `hx-on`.
- **Alpine.js en su build CSP** (`@alpinejs/csp`): la build estándar evalúa expresiones con
  `new Function` y exigiría `unsafe-eval`. La build CSP obliga a declarar los componentes con
  `Alpine.data()` en ficheros JS, lo que además ordena el código.
- **CSS propio con *custom properties*** en lugar de Tailwind:
  - `tokens.css`: colores, espaciado, radios, sombras, tipografía; tema oscuro con
    `[data-theme="dark"]` y `prefers-color-scheme`.
  - `base.css` y `components.css` con CSS moderno nativo (anidamiento, `:has()`,
    `container queries`), soportado por los navegadores actuales.
  - Sin paso de compilación ni binario adicional.
- Ficheros de terceros en `static/vendor/` con versión y SHA-256 anotados en un
  `VENDOR.md`. Iconos SVG en un *sprite* local (p. ej. Lucide, licencia ISC).
- Tipografía del sistema (`system-ui`) para no empaquetar fuentes.

## Alternativas

- **Tailwind CLI standalone**: rápido para prototipar, pero añade un binario descargado (otro
  elemento de cadena de suministro y de versión), un paso de compilación que hay que recordar
  en cada cambio de plantilla, y clases largas en Jinja. A esta escala, los *tokens* propios
  dan la misma coherencia con menos piezas. Si más adelante el CSS crece sin control, se puede
  migrar.
- **React/Vue/Svelte**: contrario a la simplicidad y a "sin frameworks frontend complejos".

## Consecuencias

- La coherencia visual depende de usar siempre los *tokens*; se revisa en cada fase de UI.
- Ningún `style=""` ni `<script>` en línea: hay que mantenerlo en las revisiones.
