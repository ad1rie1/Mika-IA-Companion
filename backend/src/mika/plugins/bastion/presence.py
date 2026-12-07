"""Le fil d'une machine et la présence de la personne (ADR 0343) : le seul endroit qui le calcule.

Un fil de travail du mode pro (ADR 0164) peut être **lié à une machine** pour une personne (``bastion.strand_bound``,
l'action ``lier_fil``). Un message écrit dans le panneau d'un terminal **porte ce terminal** (le numéro de sa session,
``PerceptionReceived.terminal``) : quand elle y répond en privé, sa prise sur la machine ne vient pas de son niveau
mais de **la présence** de la personne — cette session-là seule, tenue par la même personne au registre
(``bastion_sessions``), sur la machine liée au fil, pas coupée. Rien n'est cru du client : tout se vérifie ici, au
moment de lire ou d'agir.

- **Ce qui ne se casse pas** : une machine Invisible pour elle aux yeux de la personne n'a pas de fil (ni lié, ni
  rendu au terminal) ; un compte « réservé aux personnes » se lit, ne se tape pas ; « Couper Mika » lui retire
  l'écran et le shell de ce terminal, pas la conversation. Un message qui ne vient pas d'un terminal (le Chat, le
  téléphone) n'a ni l'écran ni le shell : ses niveaux, son canal, la route serveur (ADR 0333).
- **Ce qu'elle tape se relit juste avant d'écrire** (``typing_recheck``, que le dactylo appelle dans le même pas que
  l'écriture) : la session, le compte, la machine visible, « Tout accepter » encore là, et les règles sensibles du
  moment ; une ligne qui rappelle l'historique du shell compte comme sensible (``typed_sensitive``).
- **Qui le lit** : ses outils (``terminal_tools`` : leur offre, ``in_machine_strand``, et chaque appel, ``presence``),
  son prompt (``prompt``), la portée d'une réponse (``terminal_scope`` : ses outils en main), le terminal (``ready``
  rend le fil de la machine : ``strand_for``), et, au moment de partir, ce qu'elle tape (``typing_refused``, que lit
  ``cards.still_allowed``, puis ``typing_recheck``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from mika.contracts import runtime as rt
from mika.contracts.bastion import HISTORY_RULE, recalls_history, sensitive, start_of
from mika.kernel.episode import EpisodeScope
from mika.plugins.bastion import BUNDLE, OWNER, BastionState, machine_key, params_of, strand_key
from mika.plugins.bastion.rights import here, level_now, person_in_front
from mika.ports.bastion import (
    CUT,
    FAILED,
    GONE,
    GRANT_CARD,
    INVISIBLE,
    NEEDS_CARD,
    NO_ACCOUNT,
    NOT_ALLOWED,
    Account,
    Held,
    Machine,
)
from mika.vocab.episodes import PRO, Kind, pro_strand
from mika.vocab.rights import closeness_of, rights_of


def terminal_of(frame: Any) -> int:
    """Le terminal d'où part le message auquel elle répond (le numéro de sa session) ; 0 : d'ailleurs."""
    ep = getattr(frame, "episode", None) if frame is not None else None
    raw = ep.attrs.get("terminal") if ep is not None else None
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else 0


def bound_machine(s: BastionState, handle: str, strand: str) -> int:
    """La machine à laquelle ce fil est lié (0 : aucune)."""
    got = s.strands.get(strand_key(handle, strand))
    return got.machine if got is not None else 0


def visible_to(store: Any, frame: Any, machine: Machine, person: str) -> bool:
    """La machine sert-elle encore à cette personne (la sienne, ou partagée), et n'est-elle pas Invisible pour Mika à
    ses yeux (son tableau, ses lignes fines) ?"""
    level = level_now(store, rights_of(frame.env), machine, person, frame, alone=False,
                      close=closeness_of(frame.env, frame))
    return level != INVISIBLE


def strand_for(frame: Any, store: Any, handle: str, person: str, machine: Machine) -> str:
    """Le fil de cette machine pour cette adresse (le dernier lié, s'il la garde toujours) ; vide s'il n'y en a pas,
    ou si la machine est Invisible pour elle aux yeux de la personne."""
    s: BastionState = frame.state(OWNER)
    strand = s.bound.get(machine_key(handle, machine.id)) or ""
    if not strand or bound_machine(s, handle, strand) != machine.id:
        return ""
    return strand if visible_to(store, frame, machine, person) else ""


def in_machine_strand(audience: Any, kind: str, frame: Any = None) -> bool:
    """Seulement en réponse à un message écrit dans le panneau d'un terminal, dans un fil de travail du mode pro lié à
    une machine, en privé, devant une personne reconnue (``ToolSpec.here`` de ``terminal_read`` et ``terminal_type`` ;
    chacun relit la présence à l'appel : la machine, sa visibilité et la session ne se lisent qu'avec la base)."""
    if kind != Kind.REPLY or frame is None or not person_in_front(audience, kind) or not terminal_of(frame):
        return False
    here_ = pro_strand(frame)
    return here_ is not None and bool(bound_machine(frame.state(OWNER), *here_))


def terminal_scope(frame: Any, req: Any, audience: Any = None) -> EpisodeScope:
    """Ce qu'une réponse à un message du panneau d'un terminal tient en plus de sa politique (``pipeline.ScopeOf``),
    dans le fil de sa machine : ses outils du bastion en main, sans passer par le catalogue."""
    none = EpisodeScope()
    if getattr(req, "kind", None) != Kind.REPLY or getattr(req, "mode", "") != PRO or getattr(req, "room", None):
        return none
    handle, strand = getattr(req, "target", None), getattr(req, "strand", None)
    if not handle or not strand or not getattr(req, "terminal", 0) or not person_in_front(audience, Kind.REPLY):
        return none
    return EpisodeScope(in_hand=frozenset({BUNDLE})) if bound_machine(frame.state(OWNER), handle, strand) else none


@dataclass(frozen=True, slots=True)
class Presence:
    """Sa prise sur la machine du fil où elle répond : l'adresse et le fil, la personne en face (sa clé), la machine,
    le terminal d'où part le message (``terminal`` ; 0 : d'ailleurs, sans prise), sa session si la personne l'y tient
    ouverte et pas coupée (``held``), ou coupée (``cut``), et le compte de la session tenue."""

    handle: str
    strand: str
    person: str
    machine: Machine
    terminal: int = 0
    held: Held | None = None
    cut: Held | None = None
    account: Account | None = None

    @property
    def types(self) -> bool:
        """Elle peut taper dans son shell : une session tenue, un compte qui n'est pas réservé aux personnes."""
        return self.held is not None and self.account is not None and not self.account.people_only


def presence(frame: Any, ports: Mapping[str, Any]) -> Presence | None:
    """Sa présence dans le fil où elle répond ; ``None`` : pas un fil pro lié à une machine, la machine partie, ou
    Invisible pour elle ici (le fil n'a plus de machine). Le terminal du message ne compte que s'il est une session de
    la même personne, sur cette machine, au registre."""
    here_ = pro_strand(frame)
    store = ports.get("bastion")
    audience = getattr(frame, "audience", None)
    person = person_in_front(audience, Kind.REPLY)
    if here_ is None or store is None or not person:
        return None
    mid = bound_machine(frame.state(OWNER), *here_)
    machine = store.machine(mid) if mid else None
    if machine is None or here(store, rights_of(frame.env), machine, audience, Kind.REPLY,
                               close=closeness_of(frame.env, frame)) is None:
        return None
    session = terminal_of(frame)
    registry = ports.get("bastion_sessions")
    got = registry.get(session) if registry is not None and session else None
    if got is None or got.who != person or got.machine != machine.id:
        return Presence(here_[0], here_[1], person, machine, session)
    if got.cut:
        return Presence(here_[0], here_[1], person, machine, session, cut=got)
    return Presence(here_[0], here_[1], person, machine, session, held=got, account=store.account(got.account))


def typed_sensitive(store: Any, frame: Any, machine: Machine, command: str) -> tuple[str, ...]:
    """Les règles sensibles qu'une ligne tapée dans un shell touche sur cette machine (la liste de départ du serveur,
    ses ajouts, ses retraits), et l'historique du shell qu'elle rappellerait (``HISTORY_RULE`` : ce qui s'exécuterait
    ne se lit pas dans son texte)."""
    rules = store.sensitive_rules(machine.id)
    hits = sensitive(command, added=[r.pattern for r in rules if not r.removed],
                     removed=[r.pattern for r in rules if r.removed], start=start_of(params_of(frame).start))
    return (*hits, HISTORY_RULE) if recalls_history(command) else hits


def typing_refused(store: Any, frame: Any, holding: Any, machine: Machine, args: Mapping[str, Any],
                   how: str) -> str:
    """Ce qu'elle tape, relu au moment de partir (``cards.still_allowed``) : la session toujours tenue par la personne
    sur cette machine et pas coupée, le même compte, qui n'est pas réservé aux personnes, la machine pas Invisible pour
    elle à ses yeux ; une commande sensible, sur une carte acceptée ; sans carte, « Tout accepter » encore en place.
    Vide : elle part ; sinon le code du refus."""
    person = str(args.get("person") or "")
    held = holding.get(rt.arg_int(args, "via_session")) if holding is not None else None
    if held is None or held.cut or held.who != person or held.machine != machine.id:
        return CUT
    account = store.account(rt.arg_int(args, "account"))
    if account is None or account.id != held.account or account.machine != machine.id or account.people_only:
        return NO_ACCOUNT
    if not visible_to(store, frame, machine, person):
        return NOT_ALLOWED
    if how not in ("", GRANT_CARD):
        return NOT_ALLOWED
    if not how and (args.get("sensitive") or not held.trust):
        return NEEDS_CARD
    return ""


def typing_recheck(store: Any, frame_of: Callable[[], Any] | None, holding: Any, machine: Machine,
                   args: Mapping[str, Any], how: str) -> Callable[[], str]:
    """Ce que le dactylo relit juste avant d'écrire dans le shell, dans le même pas que l'écriture (ADR 0343) : ce
    que relit ``typing_refused``, sur ce qu'elle vit à cet instant, et, sans carte, les règles sensibles du moment (une
    règle ajoutée pendant qu'elle attendait l'invite lui rend sa carte). Vide : elle tape ; sinon le code du refus."""
    command = str(args.get("command") or "")

    def again() -> str:
        frame = frame_of() if frame_of is not None else None
        if frame is None:
            return FAILED
        now = store.machine(machine.id)
        if now is None:
            return GONE
        refused = typing_refused(store, frame, holding, now, args, how)
        if refused:
            return refused
        if not how and typed_sensitive(store, frame, now, command):
            return NEEDS_CARD
        return ""

    return again


__all__ = ["Presence", "bound_machine", "in_machine_strand", "presence", "strand_for", "terminal_of",
           "terminal_scope", "typed_sensitive", "typing_recheck", "typing_refused", "visible_to"]
