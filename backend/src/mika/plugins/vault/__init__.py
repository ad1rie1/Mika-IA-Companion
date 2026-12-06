"""Le plugin ``vault`` (ADR 0329) : ce que Mika fait du coffre de mots de passe de chacun — sans jamais en voir une
valeur.

- **Le monde, pas sa vie** : les entrées vivent dans leur base (le port ``vault``, ``ports/vault.py``), scellées, hors
  du journal. Rien de ce qui est scellé n'entre ici : ni dans un événement, ni dans un fait, ni dans ce qu'un outil
  rend, ni dans ses paramètres (ADR 0311). Ouvrir une valeur (``unseal*``) n'est permis qu'à un adaptateur au moment
  d'envoyer et à l'API par personne : ce plugin n'y touche jamais (``tests/architecture/test_vault_unseal_stays_out``).
- **Ses droits** (``rights``) : une entrée ne sert qu'à son propriétaire, ou à qui l'a en partage ; puis le niveau de
  Mika (celui de l'entrée, sinon de sa catégorie : la ligne par défaut), sous les lignes fines du tableau réglé de la
  sorte ``coffres``, serré par le canal et par le plafond — rien dans un salon, rien devant une inconnue.
- **Ses outils** (``tools``, la famille ``vault``) : chercher ce qu'elle a le droit de connaître (``vault_search``),
  faire passer une entrée (``vault_pass``), le code 2FA du moment (``vault_code``), ranger une entrée dont le serveur
  tire la valeur (``vault_store``), en renouveler une (``vault_rotate``). Offerts à qui est reconnu en tête-à-tête,
  jamais sous les plafonds.
- **Ses cartes et ses accords** (``cards``) : faire passer à qui a déjà l'entrée se fait tout de suite
  (``vault.passed``, une note ``vault`` sur sa parole) ; à qui ne l'a pas, une carte d'accord chez le propriétaire
  (``vault.pass``) : refuser, partager durablement (``actions``), ou une carte à usage limité (24 h). Une app qui
  demande une entrée (``vault.link``) ou un usage sur accord (``vault.use``) passe par une carte de même, demandée par
  la Forge (``contracts.vault.link_request``, ``use_request``). Ce qu'elle a demandé et ce que c'est devenu est dans
  sa tranche (``requests``), et dit par un fait (``vault.request``) ; les entrées qu'elle a passées (``passes``),
  lues par les notes de ses paroles (``notes``).
- **Ce qu'elle a à faire passer** (``initiative``) : une entrée que son propriétaire a accepté de confier à quelqu'un
  qui ne l'avait pas (une carte de 24 h, ou un partage durable) — elle écrit elle-même à cette personne, une
  initiative due (``contracts.vault.CARD_REASON``) que l'arbitre juge comme les autres, et sa parole emporte la carte
  (la note ``vault``). Dite (``Pass.told``), ou la carte échue, plus rien à faire.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.contracts import runtime as rt
from mika.contracts import vault as vault_c
from mika.kernel.builtin import SUBJECT_FORGOTTEN
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.faculty import Faculty
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.state import FrozenDict
from mika.vocab.access import PERSON
from mika.vocab.phrasebook import phrase

OWNER = vault_c.OWNER
BUNDLE = vault_c.BUNDLE
#: ce qu'on garde des demandes, des entrées passées (les plus anciennes s'effacent)
REQUESTS_KEPT, PASSES_KEPT = 200, 500


class VaultParams(BaseModel):
    """Ce que ses réglages lui donnent (la durée d'une carte) et ce que dure une demande d'accord."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    card_us: Annotated[int, Knob(
        label="Une carte à usage limité vaut", group="Faire passer", lo=HOUR, hi=7 * DAY, readonly=True,
        help="Réglé dans les réglages du coffre : ce qu'une entrée passée à quelqu'un qui ne l'avait pas reste "
             "ouverte.")] = 24 * HOUR
    ask_us: Annotated[int, Knob(
        label="Une demande d'accord pour faire passer vaut", group="Accords", lo=10 * MINUTE, hi=7 * DAY,
        help="La carte d'accord chez le propriétaire, quand elle veut faire passer une entrée à quelqu'un qui ne l'a "
             "pas : passé ce délai, refusée au nom du délai.")] = 2 * HOUR


@dataclass(frozen=True, slots=True)
class Request:
    """Une demande du coffre (une de ses capacités proposées) et ce qu'elle est devenue : quoi (``capability``),
    l'entrée (0 : une entrée à ranger), à qui elle est (``owner``), pour qui (``person`` : la clé de qui la reçoit),
    qui l'a demandée (``target`` : l'adresse de la personne en face, vide pour une app), qui décide (``decider`` : une
    adresse, vide : sans accord), jusqu'à quand, où elle en est (``runtime.WAITING``…)."""

    proposal: int
    capability: str
    entry: int
    owner: str
    at: int
    person: str = ""
    target: str = ""
    decider: str = ""
    approval: bool = True
    expires: int = 0
    status: str = rt.WAITING
    by: str = ""
    code: bool = False
    app: str = ""
    host: str = ""
    args_json: str = "{}"
    context: str = ""
    done_at: int = 0
    #: raté : ce que la capacité a dit (un refus du coffre, en mots — jamais une valeur)
    why: str = ""


@dataclass(frozen=True, slots=True)
class Pass:
    """Une entrée passée (``vault.passed``), sous la référence qu'une parole emporte (``key`` : la proposition, sinon
    l'événement lui-même) : l'entrée, son propriétaire, à qui, à quelle adresse, la carte (0 : l'entrée, que son
    propriétaire ou qui l'a en partage ouvre), le code 2FA ou l'entrée, jusqu'à quand, et son nom (un contenu)."""

    key: int
    entry: int
    owner: str
    person: str
    at: int
    expires: int
    name_ref: str
    handle: str = ""
    card: int = 0
    code: bool = False
    granted: bool = False
    #: passée sur l'accord de son propriétaire à quelqu'un qui ne l'avait pas (``vault.pass``) : elle le lui doit
    #: (``initiative``) ; ``told`` : sa parole l'a emportée
    owed: bool = False
    told: bool = False


@dataclass(frozen=True, slots=True)
class VaultState:
    """Son monde est dans sa base ; le journal garde ce qu'elle a demandé (``requests``, par proposition) et ce
    qu'elle a passé (``passes``, par référence)."""

    requests: FrozenDict[int, Request] = field(default_factory=FrozenDict)
    passes: FrozenDict[int, Pass] = field(default_factory=FrozenDict)


def params(p: VaultParams | None) -> VaultParams:
    return p if p is not None else VaultParams()


def params_of(frame: Frame) -> VaultParams:
    return params(frame.env.params_of(OWNER, frame.root))


VAULT = Faculty(OWNER, state=VaultState, init=lambda p: VaultState(), params=VaultParams, state_version=2)
VAULT.bundle(BUNDLE, phrase("vault.bundle"))
VAULT.declare(*vault_c.ALL)


def _kept(items: FrozenDict[int, Any], kept: int) -> FrozenDict[int, Any]:
    while len(items) > kept:
        items = items.delete(min(items))
    return items


# ── ses demandes ──


@VAULT.reducer(rt.EFFECT_PROPOSED)
def _proposed(s: VaultState, e: Any, cx: Any) -> VaultState:
    d = e.data
    if d.capability not in vault_c.CAPABILITIES:
        return s
    args = rt.proposal_args(d.args_json)
    req = Request(proposal=e.seq, capability=d.capability, entry=rt.arg_int(args, "entry"),
                  owner=str(args.get("owner") or ""), at=e.at, person=str(args.get("person") or ""),
                  target=str(args.get("target") or ""), decider=str(args.get(rt.DECIDER) or ""),
                  approval=d.approval, expires=rt.arg_int(args, rt.EXPIRES),
                  status=rt.WAITING if d.approval else rt.APPROVED, code=bool(args.get("code")),
                  app=str(args.get("app") or ""), host=str(args.get("host") or ""), args_json=d.args_json,
                  context=d.context)
    return replace(s, requests=_kept(s.requests.set(e.seq, req), REQUESTS_KEPT))


@VAULT.reducer(rt.EFFECT_RESOLVED)
def _resolved(s: VaultState, e: Any, cx: Any) -> VaultState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None or req.status != rt.WAITING:
        return s
    status = rt.APPROVED if d.approved else (rt.EXPIRED if d.by == rt.EXPIRER else rt.REFUSED)
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=status, by=d.by, done_at=0 if d.approved else e.at)))


@VAULT.reducer(rt.EFFECT_EXECUTED)
def _executed(s: VaultState, e: Any, cx: Any) -> VaultState:
    d = e.data
    req = s.requests.get(d.proposal)
    if req is None or req.status in rt.FINAL:
        return s
    return replace(s, requests=s.requests.set(d.proposal, replace(
        req, status=rt.ANSWERED if d.ok else rt.FAILED, done_at=e.at, why="" if d.ok else (d.result or "")[:300])))


@VAULT.reducer(vault_c.PASSED)
def _passed(s: VaultState, e: Any, cx: Any) -> VaultState:
    d = e.data
    key = d.proposal or e.seq
    asked = s.requests.get(d.proposal) if d.proposal else None
    passed = Pass(key=key, entry=d.entry, owner=d.owner, person=d.person, at=e.at, expires=d.expires,
                  name_ref=d.name.ref or "", handle=d.handle, card=d.card, code=d.code, granted=d.granted,
                  owed=asked is not None and asked.capability == vault_c.PASS)
    return replace(s, passes=_kept(s.passes.set(key, passed), PASSES_KEPT))


@VAULT.reducer(rt.UTTERANCE)
def _uttered(s: VaultState, e: Any, cx: Any) -> VaultState:
    """Sa parole a emporté une entrée qu'elle devait faire passer (sa note ``vault``) : c'est dit."""
    d = e.data
    if not d.visible or not d.attachments:
        return s
    passes = s.passes
    for ref in d.attachments:
        got = vault_c.note_of(ref)
        p = passes.get(got[1]) if got is not None and got[0] == vault_c.NOTE_PASS else None
        if p is not None and p.owed and not p.told:
            passes = passes.set(p.key, replace(p, told=True))
    return s if passes is s.passes else replace(s, passes=passes)


@VAULT.reducer(SUBJECT_FORGOTTEN)
def _forgotten(s: VaultState, e: Any, cx: Any) -> VaultState:
    """Oublier une personne efface ce qu'elle a demandé pour elle, ce qu'elle lui a passé, et ce qu'on lui a passé
    (leurs noms, déjà, par leurs sujets)."""
    who = e.data.subject
    them = {who, who.removeprefix(PERSON)}
    requests = s.requests.without(lambda n: bool(them & {s.requests[n].owner, s.requests[n].person,
                                                         s.requests[n].target, s.requests[n].decider}))
    passes = s.passes.without(lambda n: bool(them & {s.passes[n].owner, s.passes[n].person, s.passes[n].handle}))
    if requests is s.requests and passes is s.passes:
        return s
    return replace(s, requests=requests, passes=passes)


@VAULT.fact(vault_c.REQUEST)
def _request(s: VaultState, cx: Any, proposal: int) -> str:
    req = s.requests.get(proposal)
    return req.status if req is not None else ""


@VAULT.fact(vault_c.UNTOLD)
def _untold(s: VaultState, cx: Any, key: int) -> bool:
    p = s.passes.get(key)
    return p is not None and p.owed and not p.told


from mika.plugins.vault import actions as actions  # noqa: E402 — s'enregistrent sur VAULT
from mika.plugins.vault import cards as cards  # noqa: E402 — s'enregistrent sur VAULT
from mika.plugins.vault import initiative as initiative  # noqa: E402 — s'enregistre sur VAULT
from mika.plugins.vault import inspect as inspect  # noqa: E402 — la console (lot D) : ses vues, ses gestes
from mika.plugins.vault import rights as rights  # noqa: E402
from mika.plugins.vault import tools as tools  # noqa: E402 — s'enregistrent sur VAULT

__all__ = ["BUNDLE", "OWNER", "PASSES_KEPT", "REQUESTS_KEPT", "VAULT", "Pass", "Request", "VaultParams", "VaultState",
           "params", "params_of"]
