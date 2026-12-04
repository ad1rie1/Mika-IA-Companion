"""Sa rubrique de réglages (ADR 0206, 0331–0334, 0310 ; la maquette : ``output/maquette-bastion-console/
parametres.html``) : dans Serveurs, derrière sa roue (Outils › Serveurs › Paramètres) — ce qui vaut pour toutes les
machines de ce serveur : ce qui est gardé (les sessions et leurs commandes, les écrans : l'entretien l'honore ; la
place qu'ils prennent, ``BastionPort.footprint``), la liste
de départ des commandes sensibles (et les machines qui s'en écartent), le réseau local par la route serveur (et les
machines à une adresse locale : « Fermer » ce qu'un opérateur a ouvert, ``bastion.fermer_reseau_local``) ; les bornes
de Mika, paramètres du plugin, sur la même page ; le masque, lu (ses formes connues valent toujours, ADR 0332).

Les réglages sont ceux du domaine (``app/domains/bastion/settings.py``, ``options.py::BastionOptions``) : rien ne
s'enregistre autrement qu'ailleurs. Enregistrés, ce que le plugin en reçoit (la liste de départ, le réseau local)
se rejournalise (``Live.reconfigure``). Le gabarit, ``templates/handmade/serveurs/parametres.html``, les range en sous-onglets, comme
la maquette ; ce qu'il lit en plus des champs (les machines qui s'écartent de la liste, celles à une adresse locale)
vient de ``head`` : des données, que lui seul dessine. Les machines de chacun, leurs comptes, leurs partages et leur
liste se règlent dans son espace.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from mika.app.domains.bastion.console.reads import is_local
from mika.app.domains.bastion.hands import operator
from mika.app.domains.bastion.options import KEEP_SCREENS, KEEP_SESSIONS, BastionOptions
from mika.app.domains.bastion.settings import BastionSettings
from mika.app.handmade.rights import one_page
from mika.contracts.bastion import LOCAL_CLOSED, LOCAL_EVERYONE, LOCAL_MODES
from mika.inspector.catalog import SettingsPage, SettingsSection
from mika.inspector.pages.subjects import subject_url
from mika.inspector.ui import PREFIX
from mika.kernel.inspect import Ref, size_fr
from mika.plugins.bastion.inspect import KIND, machine_key, short_name, store_of
from mika.ports.bastion import person_key

log = logging.getLogger("mika.settings")

#: ce que le masque reconnaît toujours, en plus des valeurs injectées et des secrets des comptes (ADR 0332) : lu ici,
#: fixé par le code (``contracts/bastion.py``)
MASKED = (("Un bloc de clé privée", "PEM, OpenSSH, PGP"),
          ("Un jeton GitHub, GitLab ou Forgejo", "ghp_…, github_pat_…, glpat-…"),
          ("Une clé AWS", "AKIA…, ASIA…"),
          ("Un jeton JWT", "trois parties en base64, séparées par des points"),
          ("Un jeton Slack", "xoxb-…, xoxp-…"),
          ("Une clé d'API courante", "sk-…, rk_live_…, AIza…, npm_…, pypi-…, hf_…"),
          ("Un en-tête d'autorisation", "ce qui suit « Bearer »"),
          ("Le mot de passe d'une adresse", "schéma://identifiant:…@"))


def sections(live: Any) -> tuple[SettingsSection, ...]:
    """Sa rubrique de réglages, pour ce serveur (``live`` : ses réglages)."""
    own = live.settings.of(BastionSettings)

    async def save(cfg: BastionOptions) -> list[str]:
        try:
            await own.save_options(cfg)
        except ValueError as exc:
            return [str(exc)[:300]]
        # ce que le plugin en reçoit (la liste de départ, le réseau local) est un paramètre journalisé
        problems = await live.reconfigure()
        if problems:  # enregistré ; ses paramètres attendent la prochaine reconfiguration
            log.warning("serveurs enregistrés, paramètres non rejournalisés : %s", "; ".join(problems))
        return []

    def facts() -> list[tuple[str, Any]]:
        options = own.options()
        return [("Sessions gardées", dict(KEEP_SESSIONS).get(options.sessions, options.sessions)),
                ("Écrans gardés", dict(KEEP_SCREENS).get(options.screens, options.screens)),
                ("Réseau local", dict(LOCAL_MODES).get(options.local, options.local)),
                ("Les machines", Ref("local", f"{PREFIX}/serveurs", "Outils › Serveurs"))]

    def head(query: Mapping[str, str]) -> dict[str, Any]:
        """Ce que la page lit en plus de ses champs, que son gabarit dessine : les machines qui s'écartent de la liste
        de départ, celles à une adresse locale (et pourquoi elles sont permises)."""
        kernel = live.kernel
        store = store_of(kernel.ports) if kernel is not None else None
        if store is None:
            return {"ecarts": [], "local": [], "plugged": False, "masked": MASKED, "pager": one_page(0), "place": ""}
        frame = kernel.mind.frame()
        mode = own.options().local
        ecarts, local = [], []
        for m in store.machines():
            rules = store.sensitive_rules(m.id)
            added = sum(1 for x in rules if not x.removed)
            removed = sum(1 for x in rules if x.removed)
            said = " · ".join(x for x in (f"{added} ajout{'s' if added > 1 else ''}" if added else "",
                                          f"{removed} retrait{'s' if removed > 1 else ''}" if removed else "") if x)
            if said:
                ecarts.append({"key": m.key, "href": subject_url(KIND, machine_key(m), "acces"), "said": said})
            if not is_local(m.host):
                continue
            owner = short_name(frame, m.owner)
            if m.local_open:
                why = f"ouverte par {short_name(frame, m.local_by)} pour {owner}"
            elif mode == LOCAL_CLOSED:
                why = "fermée à tous (le réglage)"
            elif operator(frame, m.owner):
                why = "permise : la machine est à un opérateur"
            elif mode == LOCAL_EVERYONE:
                why = "ouverte à tous les comptes (le réglage)"
            else:
                why = "à un opérateur seulement (le réglage)"
            local.append({"key": m.key, "host": m.host, "href": subject_url(KIND, machine_key(m)),
                          "owner": owner, "owner_href": subject_url("person", person_key(m.owner), "serveurs"),
                          "why": why, "id": m.id, "open": m.local_open})
        return {"ecarts": ecarts, "local": local, "plugged": True, "masked": MASKED, "pager": one_page(len(local)),
                "place": place_of(store, own.options().screens)}

    return (
        # le bastion (ADR 0334, lot C2) : dans Serveurs, en haut à droite (ADR 0206) — ses réglages d'exploitation, et
        # les paramètres du plugin sur la même page
        SettingsSection("serveurs", "Serveurs", "plugins", BastionOptions, own.options, save, order=15,
                        facts=facts, head=head,
                        description="Ce qui vaut pour toutes les machines de ce serveur : combien de temps on garde les "
                                    "sessions et les écrans, la liste de départ des commandes sensibles, le réseau "
                                    "local, les bornes de ce qu'elle y fait et le masque.",
                        pages=(SettingsPage("serveurs", "Paramètres", description=(
                            "Ce qui vaut pour toutes les machines de ce serveur : combien de temps on garde les "
                            "sessions et les écrans, la liste de départ des commandes sensibles, le réseau local, les "
                            "bornes de ce qu'elle y fait et le masque. Les machines de chacun, leurs comptes et leurs "
                            "partages se règlent dans son espace."), home="serveurs/parametres", params="bastion",
                            template="handmade/serveurs/parametres.html",
                            styles=("handmade/serveurs.css", "handmade/courrier_reglages.css")),)),
    )


def place_of(store: Any, screens: str) -> str:
    """La place que prend le bastion, en mots (« 1,4 Go d'écrans (90 jours) · 38 Mo de sessions et de commandes ») :
    les écrans comptés sur le disque, les sessions et les commandes à peu près (leur texte dans la base)."""
    used = store.footprint()
    kept = dict(KEEP_SCREENS).get(screens, screens)
    return (f"{size_fr(used.screens_bytes)} d'écrans ({kept}) · {size_fr(used.rows_bytes)} de sessions et de "
            f"commandes")


__all__ = ["MASKED", "place_of", "sections"]
