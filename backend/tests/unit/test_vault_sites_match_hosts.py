"""Les règles pures du port du coffre (ADR 0329) : un hôte et les sites d'une entrée, la clé pour le code, le niveau de
Mika, le filtre d'une ligne d'historique.

- **un site** se range sans schéma, chemin, port ni majuscules ; un joker (``*.edf.fr``) vaut pour un nom d'au moins
  deux parties ; un site illisible est refusé ;
- **un hôte correspond** à ``edf.fr`` s'il est ``edf.fr``, à ``*.edf.fr`` s'il en est un sous-domaine — la casse, le
  point final, le port, l'écriture d'un nom international n'y changent rien ; ``edf.fr.evil.com``, ``evil-edf.fr``,
  une adresse qui porte des identifiants ou un ``%`` ne correspondent pas ;
- **le niveau** d'une entrée est le sien, sinon celui de sa catégorie, sinon invisible.
"""

from __future__ import annotations

import pytest

from mika.ports.vault import (
    ALONE,
    ASK,
    BY_CHANGES,
    BY_HER,
    BY_PEOPLE,
    CREATED,
    INVISIBLE,
    KNOWS,
    REVEALED,
    SENT,
    VaultError,
    effective_level,
    history_group,
    host_matches,
    host_of,
    person_key,
    site_of,
    sites_of,
    slug_of,
    valid_key,
)

EDF = ("edf.fr", "*.edf.fr")


@pytest.mark.parametrize("host", ["edf.fr", "EDF.FR", "edf.fr.", "edf.fr:443", "https://edf.fr/login?x=1",
                                  "espace-client.edf.fr", "a.b.edf.fr", "https://Espace-Client.EDF.fr:8443/x"])
def test_a_host_of_the_entry_matches(host):
    assert host_matches(host, EDF)


@pytest.mark.parametrize("host", ["edf.fr.evil.com", "evil-edf.fr", "xedf.fr", "edf.com", "fr", "", "edf.fr@evil.com",
                                  "https://edf.fr@evil.com/", "https://user:pw@edf.fr/", "edf.fr%2eevil.com",
                                  "edf.fr:abc", "ed f.fr", "edf\\.fr", "*.edf.fr"])
def test_a_host_elsewhere_or_dressed_to_deceive_does_not_match(host):
    assert not host_matches(host, EDF)


def test_a_wildcard_covers_the_subdomains_not_the_name_itself():
    assert host_matches("www.strava.com", ["*.strava.com"])
    assert not host_matches("strava.com", ["*.strava.com"])
    assert host_matches("strava.com", ["strava.com"]) and not host_matches("www.strava.com", ["strava.com"])


def test_international_names_compare_in_one_writing():
    ascii_name = "édf.fr".encode("idna").decode()
    assert ascii_name.startswith("xn--")
    assert host_matches("édf.fr", [ascii_name]) and host_matches(ascii_name, ["ÉDF.fr"])
    assert host_matches("www.édf.fr", ["*.édf.fr"])
    assert not host_matches("edf.fr", ["édf.fr"])


def test_ip_addresses_match_exactly_never_by_a_wildcard():
    assert host_matches("192.168.1.10:8080", ["192.168.1.10"])
    assert host_matches("[::1]:443", ["::1"]) and host_matches("https://[0:0::1]/", ["::1"])
    assert not host_matches("192.168.1.11", ["192.168.1.10"])
    with pytest.raises(VaultError):
        site_of("*.192.168.1.10")


def test_a_site_is_kept_bare_and_a_bad_one_is_refused():
    assert site_of("https://Espace-Client.EDF.fr:8443/login?x=1") == "espace-client.edf.fr"
    assert site_of("*.EDF.fr") == "*.edf.fr"
    assert site_of("factures.lan") == "factures.lan"
    for bad in ("", "*.fr", "*", "user@edf.fr", "edf..fr", "-edf.fr", "a" * 70 + ".fr"):
        with pytest.raises(VaultError):
            site_of(bad)
    assert sites_of(["edf.fr", "EDF.fr", " ", "*.edf.fr"]) == ("edf.fr", "*.edf.fr")
    with pytest.raises(VaultError):
        sites_of(f"s{i}.fr" for i in range(21))


def test_an_unreadable_site_matches_nothing():
    assert not host_matches("edf.fr", ["edf..fr"])
    assert host_of("bad host") == "" and not host_matches("bad host", ["bad host"])


def test_the_key_for_the_code_comes_from_the_name():
    assert slug_of("Crédit Agricole") == "credit-agricole"
    assert slug_of("Lumen · Microsoft 365") == "lumen-microsoft-365"
    assert slug_of("!!!") == ""
    assert valid_key("edf") and valid_key("lumen-m365") and valid_key("a_b")
    assert not valid_key("EDF") and not valid_key("-edf") and not valid_key("é") and not valid_key("a" * 61)


def test_her_level_is_the_entry_s_then_the_category_s_then_invisible():
    assert effective_level(ALONE, KNOWS) == ALONE
    assert effective_level(None, ASK) == ASK
    assert effective_level(None, None) == INVISIBLE
    assert effective_level("n'importe", "quoi") == INVISIBLE


def test_a_history_line_falls_in_one_filter():
    assert history_group("elle", SENT) == BY_HER
    assert history_group("mcp:Factures", SENT) == BY_HER
    assert history_group("user_1", REVEALED) == BY_PEOPLE
    assert history_group("elle", CREATED) == BY_CHANGES


def test_a_person_is_kept_by_her_bare_key():
    assert person_key("personne:user_1") == "user_1" and person_key("user_1") == "user_1"


@pytest.mark.parametrize("site", ["*.github.io", "*.co.uk", "*.herokuapp.com", "*.GitHub.IO.", "*.gouv.fr"])
def test_a_wildcard_never_covers_a_public_suffix(site):
    """M2 (relecture du lot G) : sous un suffixe public, chacun a son nom — ``*.github.io`` aurait laissé une app
    envoyer la valeur à ``attaquant.github.io``. Le site se refuse à l'écriture ; déjà rangé, il ne vaut pour rien."""
    with pytest.raises(VaultError, match="trop large"):
        site_of(site)
    assert not host_matches("attaquant.github.io", [site])
    assert site_of("*.lea.github.io") == "*.lea.github.io" and site_of("lea.github.io") == "lea.github.io"
    assert host_matches("pages.lea.github.io", ["*.lea.github.io"])
