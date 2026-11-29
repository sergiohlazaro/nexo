"""Phase 7 formats: XLSX, PPTX, CSV, JSON and EML (criterion 7.1)."""

import json
from pathlib import Path

import pytest

from conftest import build_eml, build_pptx, build_xlsx
from nexo.ingestion.extractors import ExtractionError, extract
from nexo.ingestion.validation import UploadRejectedError, detect_kind


def write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


# --- XLSX -------------------------------------------------------------------------------


def test_xlsx_sheets_become_sections_with_rows(tmp_path):
    data = build_xlsx(
        {
            "Responsables": [["Sistema", "Responsable"], ["Correo", "Equipo de Sistemas"]],
            "Plazos": [["Trámite", "Días"], ["Alta", 3]],
        }
    )
    path = write(tmp_path, "r.xlsx", data)
    assert detect_kind("r.xlsx", path)[0] == "xlsx"
    units = extract("xlsx", path).units
    assert [u.section_path for u in units] == ["Hoja: Responsables", "Hoja: Plazos"]
    assert "Correo | Equipo de Sistemas" in units[0].text
    assert "Alta | 3" in units[1].text


def test_xlsm_and_macro_workbooks_are_rejected(tmp_path):
    macro = build_xlsx(
        {"A": [["x"]]},
        main_ct="application/vnd.ms-excel.sheet.macroEnabled.main+xml",
    )
    with pytest.raises(UploadRejectedError, match="macros"):
        detect_kind("m.xlsx", write(tmp_path, "m.xlsx", macro))
    with pytest.raises(UploadRejectedError, match="Formato no admitido"):
        detect_kind("m.xlsm", write(tmp_path, "m.xlsm", macro))
    vba = build_xlsx({"A": [["x"]]}, extra={"xl/vbaProject.bin": b"\x00" * 10})
    with pytest.raises(UploadRejectedError, match="macros"):
        detect_kind("v.xlsx", write(tmp_path, "v.xlsx", vba))


def test_docx_renamed_as_xlsx_is_rejected(tmp_path, docx_bytes):
    with pytest.raises(UploadRejectedError, match="no es una hoja de cálculo"):
        detect_kind("x.xlsx", write(tmp_path, "x.xlsx", docx_bytes))


def test_xlsx_with_dtd_is_not_parsed(tmp_path):
    data = build_xlsx({"A": [["x"]]})
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.infolist():
            content = src.read(item)
            if item.filename == "xl/sharedStrings.xml":
                content = b'<!DOCTYPE x [<!ENTITY e "boom">]>' + content
            dst.writestr(item, content)
    path = write(tmp_path, "d.xlsx", buf.getvalue())
    with pytest.raises(ExtractionError, match="DTD"):
        extract("xlsx", path)


# --- PPTX -------------------------------------------------------------------------------


def test_pptx_slides_become_sections(tmp_path):
    data = build_pptx(
        [["Plan de continuidad", "Revisión anual"], ["Contactos", "Llamar al CAU ext. 4410"]]
    )
    path = write(tmp_path, "p.pptx", data)
    assert detect_kind("p.pptx", path)[0] == "pptx"
    units = extract("pptx", path).units
    assert [u.section_path for u in units] == [
        "Diapositiva 1: Plan de continuidad",
        "Diapositiva 2: Contactos",
    ]
    assert "ext. 4410" in units[1].text


def test_pptm_content_is_rejected(tmp_path):
    data = build_pptx(
        [["x"]], main_ct="application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml"
    )
    with pytest.raises(UploadRejectedError, match="macros"):
        detect_kind("p.pptx", write(tmp_path, "p.pptx", data))


# --- CSV / JSON -------------------------------------------------------------------------


def test_csv_rows_keep_their_headers(tmp_path):
    text = "nombre;equipo;extensión\nAna Ficticia;Redes;4410\nLuis Inventado;Sistemas;4420\n"
    path = write(tmp_path, "c.csv", text.encode())
    assert detect_kind("c.csv", path)[0] == "csv"
    units = extract("csv", path).units
    joined = "\n".join(u.text for u in units)
    assert "nombre: Luis Inventado · equipo: Sistemas · extensión: 4420" in joined


def test_csv_with_binary_content_is_rejected(tmp_path, pdf_bytes):
    with pytest.raises(UploadRejectedError, match="binario"):
        detect_kind("c.csv", write(tmp_path, "c.csv", pdf_bytes))


def test_json_is_flattened_with_paths(tmp_path):
    data = {"servicio": "VPN", "responsables": [{"equipo": "Redes", "horario": "24x7"}]}
    path = write(tmp_path, "j.json", json.dumps(data, ensure_ascii=False).encode())
    assert detect_kind("j.json", path)[0] == "json"
    text = "\n".join(u.text for u in extract("json", path).units)
    assert "servicio: VPN" in text
    assert "responsables[0].equipo: Redes" in text


def test_invalid_json_is_rejected(tmp_path):
    with pytest.raises(UploadRejectedError, match="JSON"):
        detect_kind("j.json", write(tmp_path, "j.json", b"{no es json"))


def test_deeply_nested_json_is_rejected(tmp_path):
    deep = "[" * 200 + "]" * 200
    with pytest.raises(UploadRejectedError, match="JSON"):
        detect_kind("j.json", write(tmp_path, "j.json", deep.encode()))


# --- EML --------------------------------------------------------------------------------


def test_eml_headers_and_body(tmp_path):
    path = write(tmp_path, "m.eml", build_eml())
    assert detect_kind("m.eml", path)[0] == "eml"
    units = extract("eml", path).units
    assert units[0].section_path == "Cabecera"
    assert "Asunto: Cambio de turno de guardias" in units[0].text
    assert "De: Ana Ficticia" in units[0].text
    assert "TURNO-7" in units[1].text


def test_eml_html_is_converted_to_text_without_scripts(tmp_path):
    html = "<p>Hola <b>equipo</b></p><script>alert('x')</script><style>p{}</style><p>Fin</p>"
    path = write(tmp_path, "m.eml", build_eml(html=html))
    body = extract("eml", path).units[1].text
    assert "Hola equipo" in body and "Fin" in body
    assert "alert" not in body and "p{}" not in body


def test_eml_attachments_are_listed_not_extracted(tmp_path):
    path = write(tmp_path, "m.eml", build_eml(attachment=b"MZ\x90\x00binario"))
    result = extract("eml", path)
    assert any("malo.exe" in w for w in result.warnings)
    assert "binario" not in "\n".join(u.text for u in result.units)


def test_text_without_headers_is_not_an_email(tmp_path):
    with pytest.raises(UploadRejectedError, match="correo"):
        detect_kind("m.eml", write(tmp_path, "m.eml", b"solo texto"))
