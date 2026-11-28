# ADR 0013 — Docker fuera del MVP

- Estado: **aceptado** (aprobado el 27-11-2026, Fase 0). El aislamiento del análisis se
  resolvió con bubblewrap en la Fase 6: ver ADR 0015.
- Fecha: 27-11-2026

## Contexto

Docker Desktop está instalado (CLI 29.9.3), pero el motor no respondía durante la inspección.
NEXO se ejecuta como dos procesos Python en WSL2.

## Decisión

- El MVP no usa Docker para ejecutar NEXO.
- Uso futuro previsto (Fase 6–7): **worker de parsing aislado** (`--network none`, sistema de
  archivos de solo lectura salvo un directorio temporal, usuario sin privilegios, límites de
  CPU/memoria), que recibe el original y devuelve texto + estructura en JSON. También OCR
  empaquetado.
- Para ello, la extracción ya se diseña como función pura `bytes → ExtractedDocument`, de
  modo que pueda moverse a un contenedor sin cambiar el resto.

## Alternativas

- Contenerizar todo desde el principio: complica el acceso a LM Studio, a la GPU y el
  desarrollo diario sin beneficio inmediato.

## Consecuencias

- En el MVP, un PDF malicioso que explote PyMuPDF se ejecuta con los permisos del usuario de
  WSL2. Se acepta con mitigaciones (límites, solo en worker, actualizaciones) y se registra en
  `SECURITY.md` como riesgo residual.
