# ADR 0014 — Autenticación local y endurecimiento web

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Aunque NEXO escucha en `127.0.0.1`, con `networkingMode=mirrored` ese puerto es accesible desde
cualquier proceso y cualquier página web abierta en Windows. Las páginas web maliciosas pueden
intentar CSRF o *DNS rebinding* contra servicios locales.

## Decisión

- Usuario local creado por CLI (`nexo user create`), contraseña con **Argon2id**
  (`argon2-cffi`). Sin registro web.
- Sesión firmada de Flask con `SESSION_COOKIE_HTTPONLY`, `SAMESITE=Strict`, caducidad por
  inactividad y regeneración al iniciar sesión. `Secure` no aplica en HTTP loopback.
- **CSRF** en todos los formularios y peticiones HTMX (`Flask-WTF` `CSRFProtect`; el token
  viaja en cabecera `X-CSRFToken` en HTMX).
- **Validación de `Host`** (solo `127.0.0.1:<puerto>` y `localhost:<puerto>`) contra
  *DNS rebinding*.
- Cabeceras: CSP `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'
  data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`.
- Limitación de intentos de login (contador en la base global) y auditoría de éxitos y fallos.
- Descargas de documentos: el ID se resuelve en la base del espacio autorizado; la ruta del
  disco se construye desde el hash; `Content-Disposition: attachment` salvo PDF en visor,
  siempre con `nosniff`.

## Alternativas

- **Flask-Login**: aporta poco para un usuario único; se puede añadir si crece.
- **Sin autenticación (confiar en loopback)**: inaceptable con modo mirrored y navegador
  compartido.

## Consecuencias

- Las pruebas de seguridad de la Fase 1 cubren: rutas sin sesión, CSRF, `Host` inválido y
  cabeceras.
