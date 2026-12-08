"""``mika console apercu`` : une Mika neuve, deux conversations, puis chaque page
exportée en clair et en sombre — aucune n'a échoué, aucune ne dépend du
serveur (feuille de style copiée, script retiré)."""

from __future__ import annotations

from mika.app.preview import export
from tests.fixtures.console_html import ConsoleHTML


def test_the_console_exports_page_by_page(tmp_path):
    pages = export(tmp_path)
    assert len(pages) >= 60
    assert (tmp_path / "index.html").exists() and (tmp_path / "static" / "console.css").exists()
    for theme, attr in (("clair", "light"), ("sombre", "dark")):
        files = sorted((tmp_path / theme).glob("*.html"))
        assert len(files) == len(pages)
        for f in files:
            text = f.read_text(encoding="utf-8")
            assert f'data-theme="{attr}"' in text, f.name
            assert "Cette vue a échoué" not in text and "Bloc inconnu" not in text, f.name
            ConsoleHTML(text).check()
            assert "console.js" not in text and "live.js" not in text and "../static/console.css" in text, f.name
    # la fiche de l'identité de Maman, qui mène à sa fiche de l'annuaire (ADR 0359), n'est exportée qu'une fois :
    # sous la fiche de l'annuaire, ses onglets compris
    assert not any("/fiche/person/phone" in p for p in pages)
    assert not list((tmp_path / "clair").glob("fiche_person_phone*"))
    assert any("/fiche/contact/" in p and "onglet=savoir" in p for p in pages)
