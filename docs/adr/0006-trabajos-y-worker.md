# ADR 0006 — Cola de trabajos en SQLite, worker separado y arranque con un comando

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0)
- Fecha: 27-11-2026

## Contexto

La ingesta y los embeddings pueden tardar minutos y deben sobrevivir a reinicios. No se quiere
Redis ni Celery. El uso es individual: lo deseable es **un comando** que levante todo.

## Decisión

**Ubicación de la cola:** tabla `job` en la **base de cada espacio**.

- El documento y su trabajo se insertan en **la misma transacción**: no hay documentos sin
  trabajo ni trabajos sin documento.
- Eliminar un espacio elimina sus trabajos; la base global no contiene nada del cliente.
- El worker obtiene de la base global la lista de espacios activos y sondea cada uno (con pocos
  espacios, coste despreciable). Se descartó una cola global porque rompe la atomicidad con el
  documento y obliga a reconciliar dos bases.

**Reclamación de trabajos** (SQLite ≥ 3.35, verificado 3.46):

```sql
UPDATE job SET status='running', attempts=attempts+1, lease_until=:lease
WHERE id = (SELECT id FROM job
            WHERE status='pending' AND run_after <= :now
            ORDER BY id LIMIT 1)
RETURNING *;
```

dentro de `BEGIN IMMEDIATE`. El worker renueva el *lease* mientras trabaja. Al arrancar, los
trabajos `running` con *lease* vencido vuelven a `pending`. Reintentos con espera exponencial
hasta `max_attempts`; después, `failed` con error saneado. Los manejadores son idempotentes.

**Concurrencia SQLite:** `journal_mode=WAL`, `busy_timeout=5000`, transacciones de escritura
cortas. Un solo worker con un hilo en el MVP (el LLM local no admite paralelismo útil).

**Arranque:**

- `nexo serve` (recomendado): el proceso principal lanza el worker como **subproceso**
  (`python -m nexo worker`), después arranca Waitress en primer plano. Si el worker termina
  inesperadamente, se relanza con espera creciente; `Ctrl+C`/`SIGTERM` para ambos limpiamente.
- `nexo web` y `nexo worker` por separado para depurar.
- La interfaz muestra si el worker está vivo (fichero de latido en `NEXO_DATA_DIR` que el worker
  actualiza cada pocos segundos).

## Alternativas

- **Hilo en el proceso web**: prohibido por los requisitos (se pierde al reiniciar y compite con
  las peticiones).
- **Honcho/Procfile**: una dependencia más para algo que son ~60 líneas.
- **systemd de usuario**: útil más adelante (WSL2 tiene systemd activo), pero complica el
  desarrollo. Se documentará como opción en la Fase 7.
- **Huey / RQ / Dramatiq**: Huey tiene *backend* SQLite, pero añade su propio modelo y no
  comparte transacción con el documento.

## Consecuencias

- Sondeo cada 1–2 s: latencia de arranque de trabajo de hasta 2 s. Aceptable.
- Hay que probar la recuperación tras matar el worker a mitad de trabajo.
