"""Child process run inside the bubblewrap sandbox. Prints one JSON object on stdout.

python -m nexo.ingestion.sandbox_child extract <kind>      (document at /entrada/documento)
python -m nexo.ingestion.sandbox_child probe check <port> <data_dir> <writable_candidate>
python -m nexo.ingestion.sandbox_child probe sleep <seconds>
python -m nexo.ingestion.sandbox_child probe alloc <megabytes>
"""

from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path

from nexo.ingestion.extractors import ExtractionError, extract
from nexo.ingestion.ocr import OcrOptions
from nexo.ingestion.sandbox import INPUT


def _extract(kind: str, ocr: OcrOptions | None) -> dict:
    try:
        result = extract(kind, Path(INPUT), ocr)
    except ExtractionError as exc:
        return {"error": str(exc)}
    return {
        "units": [
            {"page": u.page, "section_path": u.section_path, "text": u.text} for u in result.units
        ],
        "page_count": result.page_count,
        "warnings": result.warnings,
    }


def _check(port: str, data_dir: str, writable: str) -> dict:
    report = {}
    try:
        socket.create_connection(("127.0.0.1", int(port)), timeout=2).close()
        report["network"] = "accesible"
    except OSError:
        report["network"] = "bloqueada"
    try:
        with open(writable, "a"):
            pass
        report["write"] = "permitida"
    except OSError:
        report["write"] = "bloqueada"
    report["data_dir"] = "visible" if Path(data_dir).exists() else "invisible"
    return report


def main(argv: list[str]) -> int:
    if argv[:1] == ["extract"] and len(argv) == 2:
        payload = _extract(argv[1], None)
    elif argv[:1] == ["extract"] and len(argv) == 5 and argv[4].isdigit():
        payload = _extract(argv[1], OcrOptions(argv[2], argv[3], int(argv[4])))
    elif argv[:2] == ["probe", "check"] and len(argv) == 5:
        payload = _check(argv[2], argv[3], argv[4])
    elif argv[:2] == ["probe", "sleep"]:
        time.sleep(float(argv[2]))
        payload = {}
    elif argv[:2] == ["probe", "alloc"]:
        _block = bytearray(int(argv[2]) * 1024 * 1024)
        payload = {}
    else:
        payload = {"error": "Orden no válida."}
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
