from nexo.rag.citations import validate


def test_valid_citations_are_kept_and_normalized():
    raw = {
        "afirmaciones": [{"texto": "Lo aprueba el CISO.", "citas": ["F1", "[f2]", " F1 "]}],
        "no_encontrado": [],
    }
    result = validate(raw, {"F1", "F2"})
    assert [(s.text, s.citations) for s in result.statements] == [
        ("Lo aprueba el CISO.", ["F1", "F2"])
    ]
    assert result.dropped_citations == 0


def test_unknown_aliases_are_dropped_and_statement_marked_unsupported():
    raw = {
        "afirmaciones": [
            {"texto": "Inventado.", "citas": ["F99"]},
            {"texto": "Mixto.", "citas": ["F1", "F7"]},
            {"texto": "Sin citas.", "citas": []},
        ],
        "no_encontrado": ["El correo del responsable."],
    }
    result = validate(raw, {"F1"})
    assert [s.text for s in result.statements] == ["Mixto."]
    assert result.statements[0].citations == ["F1"]
    assert result.unsupported == ["Inventado.", "Sin citas."]
    assert result.dropped_citations == 2
    assert result.not_found == ["El correo del responsable."]


def test_malformed_output_does_not_crash():
    for raw in [{}, {"afirmaciones": "x"}, {"afirmaciones": [None, 3, {"texto": 5}]}]:
        result = validate(raw, {"F1"})
        assert result.statements == []


def test_absence_statements_are_moved_to_not_found():
    raw = {
        "afirmaciones": [
            {"texto": "No se encuentra información sobre el correo del CSIRT.", "citas": ["F1"]},
            {"texto": "Los documentos no indican el presupuesto.", "citas": ["F1"]},
            {"texto": "El CSIRT se avisa en la extensión 4455.", "citas": ["F1"]},
            {"texto": "No hay que aprobarlo por correo.", "citas": ["F1"]},  # a real fact
        ],
        "no_encontrado": [],
    }
    result = validate(raw, {"F1"})
    assert [s.text for s in result.statements] == [
        "El CSIRT se avisa en la extensión 4455.",
        "No hay que aprobarlo por correo.",
    ]
    assert result.not_found == [
        "No se encuentra información sobre el correo del CSIRT.",
        "Los documentos no indican el presupuesto.",
    ]
