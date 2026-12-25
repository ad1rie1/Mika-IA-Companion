"""Ses cartes et ses accords (ADR 0329) : les capacités du coffre, ce qu'elles montrent à qui décide, ce qu'elles
écrivent dans la base, et ce qui en revient au journal.

- **Faire passer** (``vault.pass``) une entrée à quelqu'un qui ne l'a pas : une carte d'accord chez son propriétaire.
  Accepté, la personne reçoit une carte à usage limité (``give_card``, ``card_us`` : 24 h), servie par l'API à sa
  session ; partagé durablement (``actions``), elle l'a dans son coffre et la carte lui va comme à qui l'a déjà ;
  refusé, rien ne part. Ce qui est passé revient au journal (``vault.passed`` : la carte, le nom de l'entrée en
  contenu), et sa parole l'emporte (la note ``vault``).
- **Ranger** (``vault.store``) une entrée dont le serveur tire la valeur, dans le coffre de qui le lui demande : elle
  ne la voit pas ; une fois rangée, elle la lui passe (``vault.stored``, puis ``vault.passed``). Elle s'en sert au
  moins sur accord, où que ce soit rangé (``stored_level``, ADR 0399).
- **Renouveler** (``vault.rotate``) une entrée de qui le lui demande : le serveur en tire la valeur neuve, l'ancienne
  va à ses versions (il peut la reprendre) ; elle ne voit ni l'une ni l'autre, et lui passe l'entrée
  (``vault.passed``).
- **Accepter une app** (``vault.link``) sur une entrée, et **un usage sur accord** (``vault.use``) d'une entrée réglée
  « Sur ton accord » : la Forge les demande (``contracts.vault.link_request``, ``use_request``) ; accepté, l'app figure
  sur l'entrée, ou cet usage-là part. Ce qu'elles écrivent dans la base est ici ; la Forge lit l'issue par le fait
  ``vault.request``.
- **L'historique** de l'entrée garde chaque demande (accord demandé, en attente ; refusé, ou au nom du délai) et
  chaque entrée passée — jamais une valeur.
- **L'échéance** (``vault.expire``) : une demande sans accord à temps est refusée au nom du délai.

Aucune capacité n'ouvre une valeur (``unseal*``) : passer une entrée, c'est donner la carte que l'API ouvrira à la
session de qui la reçoit.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts import vault as vault_c
from mika.contracts.vault import LINK, PASS, PINNED, ROTATE, STORE, USE
from mika.kernel.events import Content
from mika.kernel.guards import Superseded
from mika.kernel.operate import Preview
from mika.kernel.translate import localized
from mika.plugins.vault import OWNER, VAULT, VaultState, params_of
from mika.plugins.vault.rights import has_account, reach
from mika.ports.preprocess import inert
from mika.ports.vault import (
    APP_PREFIX,
    ASK,
    ASKED,
    LEVEL_RANK,
    LEVEL_WORDS,
    LINK_APP,
    LOGIN,
    OK,
    REFUSED,
    VIA_CHAT,
    WAITING,
    Act,
    EntryChange,
    EntryDraft,
    Recipe,
    VaultError,
    effective_level,
    host_matches,
    person_key,
)
from mika.ports.vault import PASSED as PASSED_ACTION
from mika.vocab.access import SELF
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

log = logging.getLogger("mika.vault")

#: ce qu'on lit au plus d'un nom (d'une entrée, d'une personne, d'une app)
NAME_SHOWN = 120
#: ce que rend une capacité au runtime : la carte donnée (0 : l'entrée, qu'elle a déjà), l'entrée rangée, l'app liée
CARD_RESULT = re.compile(r"card=(\d{1,18})(?: expires=(\d{1,20}))?")
ENTRY_RESULT = re.compile(r"entry=(\d{1,18})")


def _ports(ports: Mapping[str, Any]) -> tuple[Any, Any]:
    frame_of = ports.get("frame")
    return ports.get("vault"), (frame_of() if frame_of is not None else None)


def name_of(frame: Any, person: str) -> str:
    """Le nom d'une personne (sa clé), rendu inerte ; sa clé si on ne le sait pas."""
    view = frame.get(identity_c.IDENTITY(person)) if frame is not None and person else None
    return inert(getattr(view, "name", "") or person, NAME_SHOWN)


def via_of(capability: str, args: Mapping[str, Any]) -> str:
    """Par où une demande passe, pour l'historique : le chat, ou l'app qui la fait (``app:<nom>``)."""
    return APP_PREFIX + str(args.get("app") or "")[:vault_c.APP_MAX] if capability in (LINK, USE) else VIA_CHAT


def _expired(args: Mapping[str, Any], frame: Any) -> bool:
    expires = rt.arg_int(args, rt.EXPIRES)
    return bool(expires) and frame is not None and frame.now > expires


def _entry(store: Any, args: Mapping[str, Any]) -> Any:
    """L'entrée qu'une demande nomme, si elle est encore dans le coffre de son propriétaire ; ``None`` sinon."""
    if store is None:
        return None
    entry = store.entry(rt.arg_int(args, "entry"))
    return entry if entry is not None and entry.owner == str(args.get("owner") or "") else None


# ── faire passer ────────────────────────────────────────────────────────────


def preview_pass(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Exactement ce qui partirait — quelle entrée, à qui, comment (une carte de 24 h, ou ce qu'elle a déjà) — et ce
    qui l'empêcherait : l'entrée partie, la demande échue."""
    store, frame = _ports(ports)
    entry = _entry(store, args)
    person = str(args.get("person") or "")
    who = name_of(frame, person)
    name = inert(entry.name, NAME_SHOWN) if entry is not None else "—"
    if bool(args.get("code")):
        lines = [phrase("vault.cards.pass.code", name=name, who=who)]
    else:
        lines = [phrase("vault.cards.pass.what", name=name, who=who)]
    if entry is not None and not reach(store, entry, person):
        hours = max(1, params_of(frame).card_us // 3_600_000_000) if frame is not None else 24
        lines.append(phrase("vault.cards.pass.limited", who=who, hours=hours))
    else:
        lines.append(phrase("vault.cards.pass.held", who=who))
    lines.append(phrase("vault.cards.pass.keep"))
    blocked = ""
    if store is None or entry is None:
        blocked = phrase("vault.cards.gone")
    elif _expired(args, frame):
        blocked = phrase("vault.cards.expired")
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[PASS]), blocked)


@VAULT.capability("pass", description=phrase("vault.cards.pass.capability"), preview=preview_pass)
async def pass_entry(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Faire passer une entrée : à qui l'a déjà (son propriétaire, un partage, durable ou donné à l'instant), rien à
    écrire ; sinon, sur l'accord de son propriétaire, une carte à usage limité."""
    store, frame = _ports(ports)
    entry = _entry(store, args)
    if entry is None or frame is None:
        return False, phrase("vault.cards.gone")
    person = person_key(str(args.get("person") or ""))
    if reach(store, entry, person):
        return True, "card=0"
    if not has_account(frame, str(args.get("person") or "")):  # une carte ne s'ouvre qu'à la session d'un compte
        return False, phrase("vault.cards.no_account")
    try:
        card = store.give_card(entry.id, person, frame.now + params_of(frame).card_us, Act(entry.owner, VIA_CHAT),
                               code=bool(args.get("code")))
    except VaultError as exc:
        return False, localized(str(exc))[:300]
    return True, f"card={card.id} expires={card.expires}"


# ── ranger une entrée ───────────────────────────────────────────────────────


def preview_store(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Ce qui serait rangé : le nom, ses sites, son identifiant, la catégorie ; la valeur, tirée par le serveur."""
    store, frame = _ports(ports)
    owner = str(args.get("owner") or "")
    category = store.category(rt.arg_int(args, "category")) if store is not None and args.get("category") else None
    lines = [phrase("vault.cards.store.what", name=inert(str(args.get("name") or ""), NAME_SHOWN),
                    who=name_of(frame, owner)),
             phrase("vault.cards.store.sites", sites=inert(", ".join(args.get("sites") or ()), 400) or "—"),
             phrase("vault.cards.store.where", category=inert(category.name, NAME_SHOWN) if category is not None
                    else phrase("vault.words.no_category"))]
    blocked = "" if store is not None else phrase("vault.cards.gone")
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[STORE]), blocked)


def stored_level(category: Any) -> str | None:
    """Le niveau d'une entrée qu'elle range (ADR 0399) : « Sur ton accord » à elle, pour qu'elle puisse poser le mot de
    passe là où il sert ; celui de sa catégorie (``None``) s'il lui en laisse déjà autant."""
    if category is not None and LEVEL_RANK.get(category.level, 0) >= LEVEL_RANK[ASK]:
        return None
    return ASK


@VAULT.capability("store", description=phrase("vault.cards.store.capability"), preview=preview_store)
async def store_entry(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Ranger une entrée dont le serveur tire la valeur, dans le coffre de qui le demande (``stored_level``)."""
    store, _frame = _ports(ports)
    if store is None:
        return False, phrase("vault.cards.gone")
    try:
        recipe = recipe_of(args)
        category = rt.arg_int(args, "category")
        entry = store.create(str(args.get("owner") or ""), EntryDraft(
            name=str(args.get("name") or ""), kind=str(args.get("kind") or LOGIN), category=category,
            login=str(args.get("login") or ""), generate=recipe, sites=tuple(args.get("sites") or ()),
            level=stored_level(store.category(category) if category else None)), Act(SELF, VIA_CHAT))
    except (VaultError, TypeError, ValueError) as exc:
        return False, localized(str(exc))[:300]
    return True, f"entry={entry.id}"


# ── renouveler une entrée ───────────────────────────────────────────────────


def recipe_of(args: Mapping[str, Any]) -> Recipe:
    """La recette qu'une demande nomme (``recipe``) : ce que le générateur tire."""
    raw = args.get("recipe") or {}
    return Recipe(**{k: v for k, v in dict(raw).items() if k in Recipe.__dataclass_fields__})


def preview_rotate(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Ce qui changerait : quelle entrée, de quel coffre ; la valeur neuve tirée par le serveur, l'ancienne gardée."""
    store, frame = _ports(ports)
    entry = _entry(store, args)
    lines = [phrase("vault.cards.rotate.what", name=inert(entry.name, NAME_SHOWN) if entry is not None else "—",
                    who=name_of(frame, str(args.get("owner") or ""))),
             phrase("vault.cards.rotate.kept")]
    if entry is not None and entry.sites:
        lines.append(phrase("vault.cards.rotate.sites", sites=inert(", ".join(entry.sites), 400)))
    blocked = phrase("vault.cards.gone") if store is None or entry is None else ""
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[ROTATE]), blocked)


@VAULT.capability("rotate", description=phrase("vault.cards.rotate.capability"), preview=preview_rotate)
async def rotate_entry(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Renouveler une entrée : le serveur tire sa valeur neuve, l'ancienne va à ses versions (``VaultPort.edit``)."""
    store, _frame = _ports(ports)
    entry = _entry(store, args)
    if entry is None:
        return False, phrase("vault.cards.gone")
    try:
        store.edit(entry.id, EntryChange(generate=recipe_of(args)), Act(SELF, VIA_CHAT))
    except (VaultError, TypeError, ValueError) as exc:
        return False, localized(str(exc))[:300]
    return True, f"entry={entry.id}"


# ── une app sur une entrée (lot C, la Forge) ────────────────────────────────


def preview_link(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """La carte « L'app … demande à se servir de … » : le réglage de l'entrée, les sites où sa valeur peut partir."""
    store, frame = _ports(ports)
    entry = _entry(store, args)
    title = inert(str(args.get("title") or args.get("app") or ""), NAME_SHOWN)
    lines = [phrase("vault.cards.link.title", app=title, name=inert(entry.name, NAME_SHOWN) if entry else "—")]
    if entry is not None:
        category = store.category(entry.category) if entry.category else None
        level = effective_level(entry.level, category.level if category is not None else None)
        lines.append(phrase("vault.cards.link.level", name=inert(entry.name, NAME_SHOWN),
                            level=localized(LEVEL_WORDS.get(level, level))))
        lines.append(phrase("vault.cards.link.sites", sites=inert(", ".join(entry.sites), 400) or "—"))
    lines.append(phrase("vault.cards.link.means"))
    blocked = phrase("vault.cards.gone") if entry is None else phrase("vault.cards.expired") \
        if _expired(args, frame) else ""
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[LINK]), blocked)


@VAULT.capability("link", description=phrase("vault.cards.link.capability"), preview=preview_link)
async def link_app(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """L'app acceptée sur l'entrée par son propriétaire : elle figure dans « Qui s'en sert »."""
    store, _frame = _ports(ports)
    entry = _entry(store, args)
    if entry is None:
        return False, phrase("vault.cards.gone")
    app = str(args.get("app") or "")
    try:
        link = store.link(entry.id, LINK_APP, app, Act(entry.owner, via_of(LINK, args)))
    except VaultError as exc:
        return False, localized(str(exc))[:300]
    return True, f"link={link.id}"


def preview_use(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """La carte « Mika voudrait se servir de … par l'app … » : vers quel hôte, et ce qui partira. Un hôte qui n'est
    pas un site de l'entrée bloque."""
    store, frame = _ports(ports)
    entry = _entry(store, args)
    host = inert(str(args.get("host") or ""), vault_c.HOST_MAX)
    title = inert(str(args.get("title") or args.get("app") or ""), NAME_SHOWN)
    lines = [phrase("vault.cards.use.title", app=title, name=inert(entry.name, NAME_SHOWN) if entry else "—",
                    host=host),
             phrase("vault.cards.use.what", what=inert(str(args.get("what") or ""), vault_c.WHAT_MAX) or "—"),
             phrase("vault.cards.use.means")]
    blocked = ""
    if entry is None:
        blocked = phrase("vault.cards.gone")
    elif not host_matches(str(args.get("host") or ""), entry.sites):
        blocked = phrase("vault.cards.use.elsewhere", host=host)
    elif _expired(args, frame):
        blocked = phrase("vault.cards.expired")
    return Preview("\n".join(lines), rt.call_digest(args, PINNED[USE]), blocked)


@VAULT.capability("use", description=phrase("vault.cards.use.capability"), preview=preview_use)
async def use_once(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Cet usage-là accepté : l'historique le dit ; l'app, qui attendait (``vault.request``), envoie."""
    store, _frame = _ports(ports)
    entry = _entry(store, args)
    if entry is None:
        return False, phrase("vault.cards.gone")
    try:
        store.note(entry.id, Act(SELF, via_of(USE, args)), ASKED, host=str(args.get("host") or ""), outcome=OK)
    except VaultError as exc:
        return False, localized(str(exc))[:300]
    return True, "ok"


# ── l'historique, et ce qui revient au journal ──────────────────────────────


def _note(store: Any, entry: int, act: Act, action: str, **kw: Any) -> None:
    """Une ligne de l'historique d'une entrée ; une entrée partie entre-temps n'en a plus."""
    if store is None or not entry:
        return
    try:
        store.note(entry, act, action, **kw)
    except VaultError as exc:
        log.info("coffre : l'historique d'une entrée n'a pas pris une ligne : %s", exc)


@VAULT.effect(rt.EFFECT_PROPOSED, when=lambda d: d.capability in vault_c.CAPABILITIES and d.approval)
async def _asked(ev: Any, ports: Mapping[str, Any]) -> None:
    """Une demande qui attend un accord s'inscrit à l'historique de son entrée (accord demandé, en attente)."""
    d = ev.data
    if d.capability not in vault_c.CAPABILITIES or not d.approval:
        return None
    args = rt.proposal_args(d.args_json)
    _note(ports.get("vault"), rt.arg_int(args, "entry"), Act(SELF, via_of(d.capability, args)), ASKED,
          host=str(args.get("host") or ""), outcome=WAITING, detail=person_key(str(args.get("person") or "")))
    return None


@VAULT.effect(rt.EFFECT_RESOLVED, when=lambda d: d.capability in vault_c.CAPABILITIES and not d.approved)
async def _refused(ev: Any, ports: Mapping[str, Any]) -> None:
    """Un accord refusé — ou au nom du délai — s'inscrit à l'historique : rien n'est parti."""
    d = ev.data
    if d.capability not in vault_c.CAPABILITIES or d.approved:
        return None
    args = rt.proposal_args(d.args_json)
    who = str(args.get("owner") or "") if d.by == rt.EXPIRER else person_key(d.by)
    _, frame = _ports(ports)
    if frame is not None and d.by != rt.EXPIRER:
        who = str(frame.get(identity_c.PERSON(d.by)) or who)
    _note(ports.get("vault"), rt.arg_int(args, "entry"), Act(who or SELF, via_of(d.capability, args)), ASKED,
          host=str(args.get("host") or ""), outcome=REFUSED, detail=rt.EXPIRER if d.by == rt.EXPIRER else "")
    return None


@VAULT.effect(rt.EFFECT_EXECUTED)
async def _done(ev: Any, ports: Mapping[str, Any]) -> list[Any] | None:
    """Ce qui est passé, rangé ou renouvelé revient au journal : la carte et le nom de l'entrée (un contenu), jamais
    une valeur."""
    store, frame = _ports(ports)
    if frame is None or store is None or not ev.data.ok:
        return None
    s: VaultState = frame.state(OWNER)
    req = s.requests.get(ev.data.proposal)
    if req is None or req.capability not in (PASS, STORE, ROTATE):
        return None
    args = rt.proposal_args(req.args_json)
    level = int(Sensitivity.PERSONAL)
    if req.capability == PASS:
        found = CARD_RESULT.search(ev.data.result or "")
        entry = store.entry(req.entry)
        if found is None or entry is None:
            return None
        card, expires = int(found.group(1)), int(found.group(2) or 0)
        return [vault_c.PASSED.draft(
            proposal=req.proposal, card=card, entry=entry.id, owner=entry.owner, person=req.person,
            handle=str(args.get("handle") or ""), expires=expires, code=req.code, granted=bool(card),
            name=Content.of(entry.name[:200], level=level), dedupe_key=f"coffre-passe:{req.proposal}")]
    found = ENTRY_RESULT.search(ev.data.result or "")
    entry = store.entry(int(found.group(1))) if found is not None else None
    if entry is None:
        return None
    passed = vault_c.PASSED.draft(proposal=req.proposal, card=0, entry=entry.id, owner=entry.owner,
                                  person=entry.owner, handle=str(args.get("handle") or ""), expires=0,
                                  name=Content.of(entry.name[:200], level=level),
                                  dedupe_key=f"coffre-passe:{req.proposal}")
    if req.capability == ROTATE:
        return [passed]
    return [vault_c.STORED.draft(proposal=req.proposal, entry=entry.id, owner=entry.owner, key=entry.key,
                                 name=Content.of(entry.name[:200], level=level),
                                 dedupe_key=f"coffre-range:{req.proposal}"), passed]


@VAULT.effect(vault_c.PASSED)
async def _passed(ev: Any, ports: Mapping[str, Any]) -> None:
    """Une entrée passée s'inscrit à son historique : par elle, dans le chat, à qui (et si c'est le code 2FA)."""
    d = ev.data
    _note(ports.get("vault"), d.entry, Act(SELF, VIA_CHAT), PASSED_ACTION,
          detail=f"{d.person} code" if d.code else d.person)
    return None


# ── l'échéance ──────────────────────────────────────────────────────────────


@VAULT.process("vault.expire", wake_on=[rt.EFFECT_PROPOSED, rt.EFFECT_RESOLVED], max_quantum_s=60, priority=60)
class Expire:
    """Une demande sans accord à temps est refusée au nom du délai (elle le saura comme un refus)."""

    def next_due(self, s: VaultState, frame: Any, last_run: int | None) -> int | None:
        waiting = [r.expires for r in s.requests.values() if r.status == rt.WAITING and r.expires]
        return max(frame.now, min(waiting)) if waiting else None

    async def run(self, ctx: Any) -> None:
        now = ctx.frame.now
        for r in [r for r in ctx.state.requests.values() if r.status == rt.WAITING and r.expires and r.expires <= now]:
            draft = rt.expiry_draft(phrase("approvals.no_answer"), proposal=r.proposal, capability=r.capability,
                                    owner=OWNER, args_json=r.args_json, context=r.context,
                                    about=(r.decider,) if r.decider else ())
            try:
                await ctx.emit(draft, guard=rt.still_pending(r.proposal), emitter=rt.OWNER)
            except Superseded:  # décidée entre-temps : rien à faire ; toute autre panne remonte, la santé la voit
                continue


__all__ = ["CARD_RESULT", "ENTRY_RESULT", "Expire", "link_app", "name_of", "pass_entry", "preview_link",
           "preview_pass", "preview_rotate", "preview_store", "preview_use", "recipe_of", "rotate_entry",
           "store_entry", "use_once", "via_of"]
