"""La langue des interfaces (ADR 0380) : lue dans l'environnement, dite à chaque client par ``whoami``."""

from __future__ import annotations

import logging

import pytest
from starlette.testclient import TestClient

from mika.adapters.llm.config import LiveGateway
from mika.adapters.vectors import HashEmbedder
from mika.adapters.web.app import WebConfig
from mika.app.server import build, web_config
from mika.kernel import language


@pytest.mark.parametrize(("asked", "spoken"), [("", "fr"), ("fr", "fr"), ("en", "en"), (" EN ", "en"), ("en-GB", "en"),
                                               ("en_US", "en"), ("fr_FR", "fr")])
def test_a_machine_chooses_the_language_of_the_interfaces(monkeypatch, asked, spoken):
    monkeypatch.setenv(language.LANGUAGE_ENV, asked)
    assert language.configured() == spoken
    assert web_config().language == spoken


def test_without_a_choice_the_interfaces_stay_in_french(monkeypatch):
    monkeypatch.delenv(language.LANGUAGE_ENV, raising=False)
    assert web_config().language == "fr"


def test_an_unknown_language_is_said_and_french_stays(monkeypatch, caplog):
    monkeypatch.setenv(language.LANGUAGE_ENV, "klingon")
    with caplog.at_level(logging.WARNING, logger="mika.language"):
        assert language.configured() == "fr"
    assert "klingon" in caplog.text and language.LANGUAGE_ENV in caplog.text


def test_a_client_reads_the_language_before_and_after_signing_in(tmp_path):
    """L'écran de connexion est déjà dans la langue de l'installation."""
    app, _live = build(tmp_path / "data", web=WebConfig(language="en"), gateway=LiveGateway(), embedder=HashEmbedder())
    with TestClient(app, base_url="http://localhost:8001", headers={"Origin": "http://localhost:4173"}) as client:
        stranger = client.get("/auth/whoami").json()
        assert not stranger["authenticated"] and stranger["language"] == "en"
        headers = {"X-CSRFToken": client.cookies.get("csrftoken")}
        made = client.post("/auth/bootstrap", json={"username": "lea", "password": "un-long-mot-de-passe"}, headers=headers)
        assert made.json()["language"] == "en"
        assert client.get("/auth/whoami").json()["language"] == "en"
