"""Model overview in Configuración (criterion 7.7)."""

from dataclasses import replace

from conftest import create_workspace, run_worker, upload


def test_settings_shows_the_index_model_and_flags_a_mismatch(app, client, ai):
    ws = create_workspace(client, "Cliente Índice")
    upload(client, ws, "a.md", b"# A\n\nTexto de prueba.\n")
    run_worker(app)
    ai.settings = replace(ai.settings, llm_embedding_model="fake-emb")
    html = client.get("/configuracion").get_data(as_text=True)
    assert "Cliente Índice" in html and "fake-emb" in html and "Coincide" in html
    ai.settings = replace(ai.settings, llm_embedding_model="otro-modelo")
    html = client.get("/configuracion").get_data(as_text=True)
    assert "Distinto del configurado" in html
