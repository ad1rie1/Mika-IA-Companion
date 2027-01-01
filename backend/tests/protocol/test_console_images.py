"""La configuration des images dans la console (Réglages › Intelligence › Images) :

- rien de branché : la génération d'images est dite désactivée, et le port ``imaging`` du
  noyau est la passerelle vivante, sans fournisseur ;
- un fournisseur enregistré la branche aussitôt, sans redémarrer ; OpenAI sans clé est
  refusé en le disant, rien n'est gardé ;
- l'adresse et « contenu pour adultes » ne se montrent que pour un serveur (stable-diffusion.cpp, compatible) ;
- les rôles se routent, la table dit qui sert quoi et ce qu'il sait faire ;
- retirer un fournisseur emporte ses rôles et les replis qui menaient à lui ;
- la clé ne redescend jamais dans une page.
"""

from __future__ import annotations

from mika.app.domains.imaging.settings import ImagingSettings
from mika.app.domains.imaging.wiring import NAME as IMAGING
from tests.protocol.test_console_settings import BASE, html_of, post
from tests.protocol.test_web import bootstrap, world  # noqa: F401 — fixture partagée

CANARY = "sk-CANARI-images-0b9d"


def image_backend(name: str, **fields: str) -> dict:
    return {"_section": "images", "_enregistrement": "backends", "_ancienne": "", "_cle": name,
            "_champs": list(fields), **fields}


def test_images_are_off_until_a_provider_is_declared_then_live_without_restarting(world, monkeypatch):  # noqa: F811
    client, live, _ = world
    bootstrap(client)
    # la passerelle vivante, que le câblage des dessins tient (``app/domains/imaging/wiring.py``, ADR 0317)
    drawings = live.parts[IMAGING].gateway
    url = f"{BASE}/images-fournisseurs"
    page = html_of(client.get(url))
    assert "Fournisseurs d'images" in page and "désactivé : aucun fournisseur" in page
    assert live.kernel.deps.ports["imaging"] is drawings and not drawings.configured

    refused = post(client, url, image_backend("oa", kind="openai", model="gpt-image-1"))
    assert refused.status_code == 400 and "pas de clé" in html_of(refused)
    assert client.portal.call(live.settings.of(ImagingSettings).imaging).backends == {} and not drawings.configured

    saved = post(client, url, image_backend("oa", kind="openai", model="gpt-image-1", api_key=CANARY))
    assert saved.status_code == 200 and "« oa » enregistré" in html_of(saved) and CANARY not in saved.text
    assert drawings.configured and drawings.serving("draw") == "oa"
    assert not drawings.can("draw", adult=True)

    async def forbidden(*args, **kwargs):
        raise AssertionError("Aucune liste à demander quand l'adresse a changé")

    monkeypatch.setattr("mika.app.domains.imaging.console.settings.list_image_models", forbidden)
    moved = image_backend("oa", kind="openai_compatible", model="local", base_url="https://tiers.invalid/v1")
    blocked = post(client, url, {**moved, "_ancienne": "oa", "_charger": "model"})
    assert blocked.status_code == 400 and "adresse a changé" in html_of(blocked)
    assert CANARY not in blocked.text

    edit = html_of(client.get(f"{url}?enregistrement=backends&cle=oa"))
    assert 'data-only="kind=openai_compatible|sdcpp"' in edit and CANARY not in edit
    post(client, url, image_backend("maison", kind="openai_compatible", model="qwen-image-2.1",
                                    base_url="http://127.0.0.1:8190/v1", adult="1"))
    kept = post(client, url, {**image_backend("oa", kind="openai", model="gpt-image-1", fallback="maison"),
                              "_ancienne": "oa"})
    assert kept.status_code == 200
    cfg = client.portal.call(live.settings.of(ImagingSettings).imaging)
    assert cfg.backends["oa"].api_key == CANARY and cfg.backends["oa"].fallback == "maison"  # clé gardée
    assert cfg.backends["maison"].adult and drawings.can("draw", adult=True)

    roles = f"{BASE}/images-roles"
    routed = post(client, roles, {"_section": "images", "_champs": ["routes"], "routes.draw": "oa",
                                  "routes.own": "maison"})
    text = html_of(routed)
    assert routed.status_code == 200 and "Ce qui sert chaque rôle" in text and "par repli (dessiner)" in text
    assert drawings.serving("own") == "maison" and drawings.serving("edit") == "oa"

    gone = post(client, url, {"_section": "images", "_supprimer": "backends", "_cle": "maison"})
    assert "« maison » retiré" in html_of(gone)
    cfg = client.portal.call(live.settings.of(ImagingSettings).imaging)
    assert cfg.routes == {"draw": "oa"} and cfg.backends["oa"].fallback == ""
    assert drawings.serving("own") == "oa"

    post(client, url, {"_section": "images", "_supprimer": "backends", "_cle": "oa"})
    assert not drawings.configured
    for path in (url, roles, f"{BASE}/fournisseurs"):
        assert CANARY not in client.get(path).text
