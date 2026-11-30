# ADR 0017 — Cifrado en reposo: SQLCipher, originales, copias y exportaciones

- Estado: **aceptado** (29-11-2026). Sustituye la decisión «no se activa todavía» del ADR 0016.
- Fecha: 29-11-2026

## Contexto

El ADR 0016 comprobó que SQLCipher funciona con FTS5 y `sqlite-vec` y dejó pendiente la
gestión de la clave. Las copias y las exportaciones iban sin cifrar (riesgo residual 8).

Decisiones del usuario (29-11-2026): instalar `cryptography` y `sqlcipher3`; desbloquear con
**la contraseña de acceso** (no con una frase aparte); guardar la clave desbloqueada **en
memoria temporal** para que el worker y la copia diaria funcionen.

## Decisión

**Jerarquía de claves**

- Una **clave de datos** aleatoria de 256 bits por instalación. Nunca se guarda en claro en
  disco: `keyring.json` (0600) la guarda envuelta (AES-256-GCM) con una clave derivada con
  **Argon2id** (3 pasadas, 256 MiB, 2 hilos; ≈ 0,8 s) de la contraseña de cada usuario con
  acceso y de una **clave de recuperación** de 128 bits que se muestra una sola vez.
- De la clave de datos se derivan con HKDF-SHA256 claves independientes: una por base de
  espacio, una por carpeta de originales de cada espacio y una para las copias.

**Qué se cifra**

- Bases de cada espacio: SQLCipher 4 (`sqlcipher3`, SQLite 3.54 empaquetado) con clave en
  bruto (`PRAGMA key = "x'…'"`).
- Originales: flujo AES-256-GCM por bloques de 1 MiB (formato `NEXOENC1`, detecta
  modificación, reordenación y truncado), ligado al hash del original. Se descifran a un
  fichero temporal 0600 solo mientras se analizan o se descargan.
- La base global **no** se cifra: hace falta para iniciar sesión antes de desbloquear. Solo
  contiene usuarios, nombres de espacios y la auditoría, sin contenido documental.
  *Cambiado por el ADR 0018 (29-11-2026): la base global también se cifra.*

**Desbloqueo**

- Al iniciar sesión, la contraseña desenvuelve la clave de datos y se escribe en un fichero
  0600 en un sistema de archivos en memoria (`$XDG_RUNTIME_DIR/nexo` o `/dev/shm/nexo-<uid>`,
  propio y sin enlaces). Cerrar sesión, `nexo lock` o reiniciar lo borra: NEXO queda
  **bloqueado**, la web pide la contraseña y el worker no procesa nada.
- `nexo unlock` desbloquea desde la terminal (p. ej. para la copia diaria tras reiniciar).

**Copias y exportaciones**

- Copias (`.nexobak`): siempre cifradas con la clave de copias; incluyen `keyring.json`, así
  que en otro equipo se abren con la contraseña de un usuario o la clave de recuperación.
  Exigen el cifrado activado y NEXO desbloqueado.
- Exportaciones (`.nexo`): cifradas con una **frase elegida al exportar** (Argon2id + AES-GCM),
  independiente de la instalación, para poder importarlas en otro equipo. Mínimo 10
  caracteres. Al importar se vuelven a cifrar con las claves del equipo de destino.

**Activación**: `nexo encryption enable` (con NEXO detenido) cifra bases y originales
existentes y ofrece borrar las copias en claro que quedaban (copias previas a migraciones y
copias de la Fase 7). `add-user`, `recover` y `status` completan la gestión.

## Alternativas

- Frase maestra aparte (recomendada en la consulta): más fuerte con contraseñas de acceso
  cortas, pero una contraseña más que recordar. El usuario eligió la contraseña de acceso.
- Clave solo en el proceso web: obligaría a pasarla al worker por IPC e impediría la copia
  programada.
- Cifrar también la base global: requeriría desbloquear antes de iniciar sesión.

## Consecuencias

- **El cifrado es tan fuerte como la contraseña de acceso.** Con una contraseña de 4
  caracteres, quien copie `keyring.json` puede probar todas las combinaciones (≈ 0,8 s por
  intento por núcleo). `nexo encryption enable` lo advierte; se recomienda una frase larga.
- Sin la contraseña ni la clave de recuperación, los datos son irrecuperables.
- Mientras NEXO está desbloqueado, otro proceso del mismo usuario puede leer la clave del
  fichero en memoria (igual que con ssh-agent). Bloquear al terminar reduce esa ventana.
- Las copias cifradas no se comprimen (≈ 3 veces mayores que antes).
- Coste medido: sin diferencia apreciable en búsquedas; activar el cifrado sobre 20
  documentos, 0,11 s (`docs/RENDIMIENTO.md`).
