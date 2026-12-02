"""``mika coffre`` (ADR 0329) : lister les coffres et leurs entrées sans jamais une valeur ni un identifiant, importer
un export dans le coffre d'une personne, purger l'historique et les cartes échues — ces deux-là serveur arrêté."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mika.app import cli

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "vault"


def run(capsys, data: Path, *args: str) -> tuple[int, dict]:
    code = cli.main(["--data", str(data), "coffre", *args])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}


@pytest.mark.sqlite_only  # un dossier de données à lui : ses bases sont des fichiers
def test_it_imports_lists_without_a_value_and_purges(tmp_path, capsys):
    data = tmp_path / "data"
    code, done = run(capsys, data, "importer", str(FIXTURES / "chrome.csv"), "--personne", "user_1")
    assert code == 0 and done["importees"] == 2 and done["source"] == "chrome"
    code, again = run(capsys, data, "importer", str(FIXTURES / "chrome.csv"), "--personne", "user_1",
                      "--doublons", "ignorer")
    assert code == 0 and again["importees"] == 0 and again["doublons"] == 2
    code, vaults = run(capsys, data, "lister")
    assert code == 0 and vaults["coffres"] == [{"personne": "user_1", "entrees": 2, "categories": 0, "partages": 0,
                                                "cartes": 0}]
    code, listed = run(capsys, data, "lister", "--personne", "user_1")
    text = json.dumps(listed)
    assert code == 0 and {e["nom"] for e in listed["entrees"]} == {"github.com", "www.amazon.fr"}
    assert {e["mika"] for e in listed["entrees"]} == {"invisible"}
    assert "qwartz" not in text and "Gh7$yT2k" not in text and "Moreau.Lille59" not in text  # ni identifiant ni valeur
    code, purged = run(capsys, data, "purger", "--jours", "30")
    assert code == 0 and purged == {"ok": True, "historique": 0, "cartes": 0}
    code, bad = run(capsys, data, "importer", str(FIXTURES / "chrome.csv"), "--personne", "user_1", "--niveau", "x")
    assert code == 1 and "niveau" in bad["error"]
