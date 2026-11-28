"""Server-side SVG diagrams (criterion 6.8)."""

import re

from conftest import create_workspace
from nexo.storage.workspace_models import Assertion, Entity, ProcedureStep


def seed(app, ws):
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:

        def ent(t, n):
            e = Entity(type=t, name=n, normalized_name=n.lower())
            s.add(e)
            s.flush()
            return e

        proc = ent("procedimiento", "alta de accesos")
        policy = ent("politica", "política de <script>alert(1)</script>")
        office = ent("equipo", "Oficina de Accesos")
        ana = ent("persona", "Ana Ruiz")
        for subj, pred, obj, status in (
            (office, "aprueba", proc, "verified"),
            (office, "responsable_de", policy, "verified"),
            (ana, "participa_en", proc, "pending"),
        ):
            s.add(
                Assertion(
                    subject_id=subj.id,
                    predicate=pred,
                    object_entity_id=obj.id,
                    object_key=f"e:{obj.id}",
                    origin="manual",
                    review_status=status,
                )
            )
        for n, (text, origin, status) in enumerate(
            (
                ("Abrir ticket", "extracted", "verified"),
                ("Avisar al equipo", "own", "verified"),
                ("Conceder acceso", "extracted", "pending"),
            ),
            start=1,
        ):
            s.add(
                ProcedureStep(
                    procedure_id=proc.id, ordinal=n, text=text, origin=origin, review_status=status
                )
            )
        s.commit()
        return proc.id, office.id


def svg_of(html):
    match = re.search(r"<svg[^>]*class=\"diagram\".*?</svg>", html, re.S)
    assert match, "no diagram found"
    return match.group(0)


def test_responsibility_diagram(app, client):
    ws = create_workspace(client)
    _proc_id, office_id = seed(app, ws)
    html = client.get(f"/w/{ws}/diagramas/responsabilidades").get_data(as_text=True)
    svg = svg_of(html)
    assert "Oficina de Accesos" in svg and "alta de accesos" in svg
    assert "edge--A" in svg and "edge--R" in svg
    assert "Ana Ruiz" not in svg  # pending excluded by default
    assert f'href="/w/{ws}/conocimiento/entidad/{office_id}"' in svg
    assert "&lt;script&gt;" in svg and "<script>" not in svg
    assert "style=" not in svg and "http" not in svg.replace("http://www.w3.org", "")
    with_pending = svg_of(
        client.get(f"/w/{ws}/diagramas/responsabilidades?pendientes=1").get_data(as_text=True)
    )
    assert "Ana Ruiz" in with_pending and "edge--pending" in with_pending


def test_procedure_diagram_in_order(app, client):
    ws = create_workspace(client)
    proc_id, _ = seed(app, ws)
    svg = svg_of(client.get(f"/w/{ws}/diagramas/guia/{proc_id}").get_data(as_text=True))
    positions = [svg.index(t) for t in ("Abrir ticket", "Avisar al equipo", "Conceder acceso")]
    assert positions == sorted(positions)
    assert "step-node--own" in svg and "step-node--pending" in svg
    assert "style=" not in svg


def test_empty_and_isolated(app, client):
    ws = create_workspace(client)
    html = client.get(f"/w/{ws}/diagramas/responsabilidades").get_data(as_text=True)
    assert "No hay responsabilidades" in html
    proc_id, _ = seed(app, ws)
    other = create_workspace(client, "Otro")
    assert client.get(f"/w/{other}/diagramas/guia/{proc_id}").status_code == 404
