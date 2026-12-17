"""Le coffre, vu des apps de la Forge (ADR 0329, lot C) : un pont qui décide pour l'hôte (``adapters/forge``) — un
adaptateur ne lit ni un plugin ni ce qu'elle vit, ni n'écrit au journal.

- **Dans quel coffre** : celui du propriétaire de l'app, la personne qui a confié son projet (``links.owner_of``). Une
  app sans projet, ou d'un projet à elle, n'a pas de coffre : Mika n'en a pas encore à elle (la conception, n° 1), et
  une app à tous ne prend rien dans le coffre de l'un.
- **Introuvable** : une clé qui n'est pas dans ce coffre, ou une entrée que son niveau rend invisible quand elle
  travaille seule (``plugins.vault.rights.at_work`` : la ligne « elle seule » de son tableau, sinon le niveau rangé)
  — les deux se disent pareil, l'entrée n'existe pas pour l'app.
- **Pour qui l'app tourne** (``person`` : l'écran d'une personne, son outil en tête-à-tête) : une entrée ne lui sert que
  si elle l'a — son propriétaire, ou un partage (``rights.reach``) ; sinon introuvable, même si l'app est acceptée. À
  qui l'a, son niveau devant elle (``rights.level_here``, comme un écran du web), pas la ligne « elle seule ».
- **Une app n'a jamais accès d'office** : sans lien (``LINK_APP``), la requête ne part pas ; la première fois, une
  demande ``vault.link`` va au propriétaire (``contracts.vault.link_request``, écrite au nom du runtime), et l'app
  réessaiera. Refusée ou restée sans réponse, rien n'est redemandé avant ``LINK_RETRY_US``.
- **Le niveau** : « Le connaît » donne l'identifiant (``api.login``), jamais la valeur ; « S'en sert seule », la
  valeur ; « Sur ton accord », un usage accepté par le propriétaire (``vault.use``) pour cette app, cette entrée, cet
  hôte et cette requête (``what``), **une fois**, dans l'heure qui suit l'accord (``USE_WINDOW_US``) : l'app le
  reprend à son passage suivant. Un accord se compte consommé dès qu'une valeur est partie par cette app vers cet
  hôte après lui (l'historique de l'entrée le dit, un redémarrage n'y change rien).
- **L'hôte** est un site de l'entrée (``host_matches``) ; une entrée sans site n'envoie sa valeur nulle part.
- **Le masquage** (``hidden``) : à chaque appel d'une app, les valeurs des entrées où elle figure sont ouvertes pour
  être retirées de tout ce qui lui revient — sans rien envoyer, sans ligne d'historique (``unseal_to_mask``).
- **L'historique** : une valeur ouverte s'y inscrit (envoyée vers l'hôte, ``unseal*``) ; un refus aussi (envoyée,
  refusé : l'app, l'hôte par son seul nom, pourquoi) — le même refus une fois par heure au plus, une app qui tourne
  toutes les cinq minutes ne noie pas l'historique. Le lien compte ses envois (``count_use``).

L'hôte l'appelle sur la boucle du serveur (``ForgeHost._on_vault``) : tout ici est une coroutine qui lit sa vie,
la base du coffre et, s'il le faut, écrit une demande au journal.
"""

from __future__ import annotations

import base64
from collections.abc import Mapping
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts import vault as vault_c
from mika.faculties.projects import links
from mika.kernel.clock import DAY, HOUR
from mika.kernel.events import Origin
from mika.kernel.frame import Audience
from mika.kernel.language import either
from mika.kernel.translate import localized
from mika.plugins.vault import Request, VaultState
from mika.plugins.vault.rights import at_work, level_here, reach
from mika.ports.vault import (
    APP_PREFIX,
    ASK,
    BY_HER,
    CREDENTIALS,
    INVISIBLE,
    KNOWS,
    LINK_APP,
    LOGIN_PART,
    OK,
    PASSWORD,
    REFUSED,
    SENT,
    TOTP_CODE,
    Act,
    Entry,
    Released,
    VaultError,
    VaultPort,
    host_matches,
    host_of,
    person_key,
)
from mika.vocab.access import SELF
from mika.vocab.episodes import Kind
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import closeness_of, rights_of

#: une demande d'accord d'une app (la première fois, ou un usage) attend son propriétaire tant : elle tourne seule,
#: personne n'est devant l'écran
REQUEST_US = DAY
#: un usage accepté se reprend une fois, dans l'heure qui suit l'accord
USE_WINDOW_US = HOUR
#: après un refus (ou sans réponse), l'app ne redemande pas avant : une app la première fois, un usage
LINK_RETRY_US = DAY
USE_RETRY_US = HOUR
#: le même refus ne s'inscrit à l'historique qu'une fois par tant
NOTED_US = HOUR
#: ce qu'on relit au plus de son historique pour savoir si un accord est déjà repris (l'heure qui suit l'accord)
SPENT_LINES = 500

NOT_FOUND = "coffre : « {key} » introuvable (la clé pour le code d'une entrée, telle que sa fiche la donne)"
NO_VAULT = "coffre : une app sans projet confié par une personne n'a pas de coffre où chercher « {key} »"


def owner_of_app(frame: Any, app: str) -> str:
    """À qui est le coffre où cherche une app : la personne qui a confié son projet (sa clé) ; vide sans projet, ou
    pour un projet à elle."""
    state = frame.state("forge").apps.get(app)
    project = frame.state("projects").projects.get(state.project) if state is not None and state.project else None
    return person_key(links.owner_of(project)) if project is not None else ""


def title_of(frame: Any, app: str) -> str:
    state = frame.state("forge").apps.get(app)
    return str(state.title) if state is not None and state.title else app


def _facing(frame: Any, person: str) -> Audience:
    """La personne pour qui l'app tourne, en tête-à-tête, reconnue, sur le web : l'audience devant laquelle son niveau
    se lit (ses lignes fines par personne valent ; le canal est celui d'un écran)."""
    return Audience(persons=(person,), channel="web", public=False, trust=ChannelTrust.AUTHENTICATED.value,
                    person=person, owner=bool(frame.get(identity_c.IS_OWNER(person))))


class AppVaultGate:
    """``ports.vault.AppVault`` : ce que le coffre répond à l'hôte de la Forge (le module le dit)."""

    def __init__(self, kernel: Any, store: VaultPort) -> None:
        self._kernel = kernel
        self._store = store
        #: les usages acceptés déjà repris (leur proposition) ; l'historique le dit aussi, pour un redémarrage
        self._spent: set[int] = set()
        #: (entrée, app, hôte, pourquoi) → quand le refus s'est inscrit
        self._noted: dict[tuple[int, str, str, str], int] = {}

    # ── ce que l'hôte demande ──
    async def known(self, app: str, key: str, *, person: str = "") -> str:
        frame = self._kernel.mind.frame()
        got = self._find(frame, app, key, host="", person=person)
        return got if isinstance(got, str) else ""

    async def login(self, app: str, key: str, *, person: str = "") -> Released:
        frame = self._kernel.mind.frame()
        got = self._find(frame, app, key, host="", person=person)
        if isinstance(got, str):
            return Released(refused=got)
        entry, _level = got
        waiting = await self._linked(frame, app, entry)
        if waiting is not None:
            return waiting
        return Released(values={(key, LOGIN_PART): entry.login}, sites={key: entry.sites})

    async def release(self, app: str, wanted: Mapping[str, tuple[str, ...]], host: str, what: str, *,
                      person: str = "") -> Released:
        frame = self._kernel.mind.frame()
        host = host_of(host)
        ready: list[tuple[str, Entry, tuple[str, ...], int]] = []
        for key, parts in wanted.items():
            got = self._find(frame, app, key, host=host, person=person)
            if isinstance(got, str):
                return Released(refused=got)
            entry, level = got
            if level == KNOWS:
                return self._refuse(entry, app, host, f"coffre : elle connaît « {key} » sans s'en servir — son "
                                                      "propriétaire règle ce qu'elle en fait")
            if not entry.sites:
                return self._refuse(entry, app, host, f"coffre : « {key} » n'a aucun site : sa valeur ne part "
                                                      "nulle part")
            if not host or not host_matches(host, entry.sites):
                return self._refuse(entry, app, host, f"coffre : « {host or '?'} » n'est pas un site de « {key} » "
                                                      f"({', '.join(entry.sites)})")
            waiting = await self._linked(frame, app, entry)
            if waiting is not None:
                return waiting
            proposal = 0
            if level == ASK:
                asked = await self._used(frame, app, entry, host, what)
                if isinstance(asked, Released):
                    return asked
                proposal = asked
            ready.append((key, entry, tuple(parts), proposal))
        # tout peut partir : chaque valeur s'ouvre (et s'inscrit, envoyée vers l'hôte)
        values: dict[tuple[str, str], str] = {}
        hidden: list[str] = []
        for key, entry, parts, proposal in ready:
            act = Act(SELF, APP_PREFIX + app)
            for part in parts:
                if part == TOTP_CODE:
                    values[(key, part)] = self._store.unseal_code(entry.id, act, action=SENT, host=host).code
                elif part == CREDENTIALS:
                    secret = self._store.unseal(entry.id, act, action=SENT, host=host)
                    values[(key, part)] = base64.b64encode(f"{entry.login}:{secret}".encode()).decode()
                    hidden.append(secret)
                elif part == PASSWORD:
                    values[(key, part)] = self._store.unseal(entry.id, act, action=SENT, host=host)
            if proposal:
                self._spent.add(proposal)
            self._store.count_use(entry.id, LINK_APP, app)
        return Released(values=values, hidden=tuple(hidden), sites={k: e.sites for k, e, _p, _n in ready})

    async def refused(self, app: str, key: str, host: str, why: str, *, person: str = "") -> None:
        frame = self._kernel.mind.frame()
        got = self._find(frame, app, key, host=host, person=person)
        if not isinstance(got, str):
            self._refuse(got[0], app, host_of(host), why)

    async def forget(self, app: str) -> None:
        self._store.drop_links(LINK_APP, app)

    async def hidden(self, app: str) -> tuple[str, ...]:
        """Les valeurs des entrées où l'app figure, à masquer : ouvertes sans rien envoyer, sans ligne d'historique
        (ce n'est pas un usage) — l'app n'en voit jamais une, même relue après un redémarrage."""
        return tuple(v for entry in self._store.linked_entries(LINK_APP, app)
                     for v in self._store.unseal_to_mask(entry))

    # ── à qui, quoi, à quel niveau ──
    def _find(self, frame: Any, app: str, key: str, *, host: str, person: str = "") -> tuple[Entry, str] | str:
        """L'entrée de cette clé dans le coffre du propriétaire de l'app, et le niveau de Mika — quand elle travaille
        seule, ou devant la personne pour qui l'app tourne (``person``, qui doit l'avoir) ; sinon pourquoi non
        (introuvable : une clé absente, une entrée invisible, ou qu'une personne n'a pas — dites pareil)."""
        owner = owner_of_app(frame, app)
        if not owner:
            return NO_VAULT.format(key=key)
        entry = self._store.by_key(owner, key)
        if entry is None:
            return NOT_FOUND.format(key=key)
        category = self._store.category(entry.category) if entry.category else None
        close = closeness_of(frame.env, frame)
        who = person_key(person)
        if who and not reach(self._store, entry, who):  # l'app ouverte à quelqu'un qui n'a pas l'entrée : rien
            if host:
                self._refuse(entry, app, host, NOT_FOUND.format(key=key), detail=localized("pour une personne qui ne l'a pas"))
            return NOT_FOUND.format(key=key)
        if who:  # à qui l'a : son niveau devant elle, comme un écran du web
            got = level_here(rights_of(frame.env), entry, category, _facing(frame, person), Kind.REPLY, close=close)
            level = got.level if got is not None else INVISIBLE
        else:
            level = at_work(rights_of(frame.env), entry, category, close=close)
        if level == INVISIBLE:
            if host:  # une requête arrêtée : son propriétaire le voit ; l'app, elle, ne l'apprend pas
                self._refuse(entry, app, host, NOT_FOUND.format(key=key), detail=localized("invisible pour elle"))
            return NOT_FOUND.format(key=key)
        return entry, level

    def _refuse(self, entry: Entry, app: str, host: str, why: str, *, detail: str = "") -> Released:
        """Un refus : l'historique de l'entrée le dit (une fois par heure au plus pour le même), l'app le lit."""
        now = self._kernel.mind.frame().now
        mark = (entry.id, app, host, why)
        if now - self._noted.get(mark, -NOTED_US) >= NOTED_US:
            self._noted[mark] = now
            if len(self._noted) > 2000:
                self._noted = {k: v for k, v in self._noted.items() if now - v < NOTED_US}
            try:
                self._store.note(entry.id, Act(SELF, APP_PREFIX + app), SENT, host=host, outcome=REFUSED,
                                 detail=detail or localized(why).removeprefix(either("coffre : ", "vault: ")))
            except VaultError:
                pass  # l'entrée est partie entre-temps : il n'y a plus d'historique où l'écrire
        return Released(refused=why)

    # ── les accords ──
    @staticmethod
    def _requests(frame: Any, capability: str, entry: int, app: str) -> list[Request]:
        state: VaultState = frame.state(vault_c.OWNER)
        found = [r for r in state.requests.values() if r.capability == capability and r.entry == entry
                 and r.app == app]
        return sorted(found, key=lambda r: r.proposal, reverse=True)

    async def _linked(self, frame: Any, app: str, entry: Entry) -> Released | None:
        """``None`` : l'app est acceptée sur l'entrée. Sinon ce qu'elle attend : la demande en cours, un refus
        récent, ou une demande neuve chez le propriétaire."""
        if self._store.linked(entry.id, LINK_APP, app) is not None:
            return None
        now = frame.now
        last = next(iter(self._requests(frame, vault_c.LINK, entry.id, app)), None)
        if last is not None and last.status in (rt.WAITING, rt.APPROVED):
            return Released(waiting=True, refused=f"coffre : son propriétaire n'a pas encore accepté l'app sur "
                                                  f"« {entry.key} » — réessaie plus tard")
        if last is not None and last.status in (rt.REFUSED, rt.EXPIRED) and now - last.done_at < LINK_RETRY_US:
            said = "a refusé" if last.status == rt.REFUSED else "n'a pas répondu à"
            return Released(refused=f"coffre : son propriétaire {said} la demande de l'app sur « {entry.key} » : "
                                    "elle ne redemande pas avant demain")
        draft = vault_c.link_request(entry=entry.id, owner=entry.owner, name=entry.name, app=app,
                                     title=title_of(frame, app), decider=vault_c.decider_of(frame, entry.owner),
                                     expires=now + REQUEST_US)
        await self._ask(draft, app)
        return Released(waiting=True, refused=f"coffre : la première fois, son propriétaire accepte l'app sur "
                                              f"« {entry.key} » — demande envoyée, réessaie plus tard")

    async def _used(self, frame: Any, app: str, entry: Entry, host: str, what: str) -> int | Released:
        """« Sur ton accord » : la proposition d'un usage accepté à reprendre (cette app, cet hôte, cette requête),
        sinon ce qu'elle attend — la demande en cours, un refus récent, ou une demande neuve."""
        now = frame.now
        mine = [r for r in self._requests(frame, vault_c.USE, entry.id, app)
                if host_of(r.host) == host and str(rt.proposal_args(r.args_json).get("what") or "") == what]
        for r in mine:
            if r.status == rt.ANSWERED and now - r.done_at <= USE_WINDOW_US and not self._spent_already(r, entry,
                                                                                                         app, host):
                return r.proposal
        last = next(iter(mine), None)
        if last is not None and last.status in (rt.WAITING, rt.APPROVED):
            return Released(waiting=True, refused=f"coffre : « {entry.key} » sert sur l'accord de son propriétaire — "
                                                  "demande en cours, réessaie plus tard")
        if last is not None and last.status in (rt.REFUSED, rt.EXPIRED) and now - last.done_at < USE_RETRY_US:
            said = "a refusé" if last.status == rt.REFUSED else "n'a pas répondu à"
            return Released(refused=f"coffre : son propriétaire {said} cet usage de « {entry.key} » : rien n'est "
                                    "parti")
        draft = vault_c.use_request(entry=entry.id, owner=entry.owner, name=entry.name, app=app,
                                    title=title_of(frame, app), host=host, what=what,
                                    decider=vault_c.decider_of(frame, entry.owner), expires=now + REQUEST_US)
        await self._ask(draft, app)
        return Released(waiting=True, refused=f"coffre : « {entry.key} » sert sur l'accord de son propriétaire — "
                                              "demande envoyée ; accepté, l'app la reprend dans l'heure")

    def _spent_already(self, r: Request, entry: Entry, app: str, host: str) -> bool:
        """Un usage accepté déjà repris : ici depuis le démarrage, ou dit par l'historique (une valeur partie par
        cette app vers cet hôte après l'accord). L'historique se lit à elle seule (``who=SELF`` : un service qui se
        reconnecte souvent n'y pousse rien), du plus récent jusqu'à l'accord."""
        if r.proposal in self._spent:
            return True
        for line in self._store.history(entry.id, group=BY_HER, who=SELF, limit=SPENT_LINES):
            if line.at < r.done_at:
                return False
            if line.action == SENT and line.outcome == OK and line.via == APP_PREFIX + app and line.host == host:
                return True
        return False

    async def _ask(self, draft: Any, app: str) -> None:
        """Une demande d'accord, écrite au journal au nom du runtime : une faculté ne propose que ses capacités, la
        Forge passe par sa part d'``app``."""
        await self._kernel.mind.append([draft], emitter=rt.OWNER, correlation=f"forge:{app}", origin=Origin.EXTERNAL)


__all__ = ["LINK_RETRY_US", "NOTED_US", "REQUEST_US", "USE_RETRY_US", "USE_WINDOW_US", "AppVaultGate", "owner_of_app",
           "title_of"]
