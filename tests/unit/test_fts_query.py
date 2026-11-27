import pytest

from nexo.search.lexical import build_match_query


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("aprobación excepción", '"aprobación" "excepción"'),
        ('dice "hola"', '"dice" "hola"'),
        ("NEAR(a b)", '"NEAR" "a" "b"'),
        ("text:secreto", '"text" "secreto"'),
        ("acc*", '"acc"'),
        ("PRC-ACC-07", '"PRC-ACC-07"'),
    ],
)
def test_user_input_is_quoted_and_cannot_inject_fts_syntax(raw, expected):
    assert build_match_query(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "* - ()", '""'])
def test_empty_queries_return_none(raw):
    assert build_match_query(raw) is None
