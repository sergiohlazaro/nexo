# ADR 0001 — Monolito modular con Flask, SQLAlchemy 2 y Waitress

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

Aplicación web local de un solo usuario, con interfaz renderizada en servidor, varias bases
SQLite y un proceso de trabajos en segundo plano. Se busca poco mantenimiento y una estructura
que aguante años de evolución.

## Decisión

- **Flask** con *app factory* (`create_app`) y un **blueprint por módulo funcional**.
- **SQLAlchemy 2.x Core/ORM directamente, sin Flask-SQLAlchemy.** Flask-SQLAlchemy asume un
  conjunto fijo de *binds*; NEXO abre un número variable de bases (una por espacio) en tiempo
  de ejecución, y además el worker no es una aplicación Flask de peticiones. Se gestiona una
  `Session` por petición mediante `WorkspaceStore` y `teardown_appcontext`.
- Capas: rutas → servicios → repositorios. `domain/` sin dependencias de Flask ni SQL.
- **Waitress** como servidor WSGI en `127.0.0.1` (multihilo, puro Python, sin dependencias
  nativas). `config.py` rechaza cualquier host que no sea loopback.
- Validación de la cabecera `Host` contra `127.0.0.1:<puerto>` y `localhost:<puerto>` para
  mitigar *DNS rebinding* (relevante con `networkingMode=mirrored`, ver `SECURITY.md`).
- Entry point único `nexo` (Click, integrado con el CLI de Flask) con subcomandos `serve`,
  `web`, `worker`, `db`, `user`.

## Alternativas

- **FastAPI**: mejor para APIs asíncronas y tipado, pero la interfaz es HTML con Jinja2/HTMX y
  el cuello de botella es el LLM local, no la concurrencia. Añadiría asincronía sin beneficio.
- **Django**: admin y ORM maduros, pero su modelo de "una base configurada" choca con una base
  por espacio, y es más pesado de lo necesario.
- **Gunicorn**: no aporta nada en uso individual y su modelo *prefork* complica las conexiones
  SQLite y la caché de engines.

## Consecuencias

- Hay que escribir unas decenas de líneas de gestión de sesión que Flask-SQLAlchemy daría
  hechas.
- La caché de engines por espacio debe cerrarse al archivar o eliminar un espacio.
- Waitress no hace TLS; no se necesita en loopback.
