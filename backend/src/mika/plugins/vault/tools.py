"""Ses outils du coffre (ADR 0329), la famille ``vault`` : ce qu'elle a le droit d'en connaître, et le faire passer —
jamais une valeur.

- **À qui** : offerts à qui est reconnu, en tête-à-tête, quand elle lui répond (``rights.offered``) ; chacun ne voit
  que les entrées que les portes laissent ici (``rights.here`` : la sienne ou un partage, puis son niveau, ses lignes
  fines, le canal et le plafond). Jamais dans un salon, jamais pour une inconnue.
- **Chercher** (``vault_search``) : le nom, la clé pour le code, la sorte, à qui, la catégorie, l'identifiant, les
  sites, ce qu'elle peut en faire ici, les apps acceptées. Ce sont des mots tapés par quelqu'un : rendus inertes, et
  l'outil est ``outside`` (sa réponse entre citée), ce qu'elle en tire au moins une confidence.
- **Faire passer** (``vault_pass``) : à la personne en face (son entrée, ou un partage), tout de suite — un événement
  ``vault.passed`` et la note ``vault`` que sa parole emporte, que l'API ouvre à la session de la personne ; à
  quelqu'un d'autre qui ne l'a pas, une carte d'accord chez le propriétaire (``vault.pass``) : refuser, partager
  durablement, ou une carte de 24 h. **Le code 2FA** (``vault_code``) : de même, la note ``vault_code``.
- **Ranger** (``vault_store``) : une entrée neuve dans le coffre de qui le lui demande, dont le serveur tire la valeur
  (``vault.store``, après le commit) ; elle ne la voit pas, et la lui passe une fois rangée. Un nom qu'une de ses
  entrées porte déjà ne se range pas une seconde fois : elle la renouvelle. Sans catégorie dite, celles de son coffre
  lui sont rendues et rien n'est rangé (ADR 0399). Ranger et renouveler disent ce qu'elle peut faire de l'entrée.
- **Renouveler** (``vault_rotate``) : une de ses entrées (un identifiant, une clé d'API), à sa demande, comme ranger —
  le serveur tire la valeur neuve, l'ancienne va à ses versions (``vault.rotate``) ; elle n'en voit aucune, et lui
  passe l'entrée une fois faite.
- Ses phrases sont dans sa voix (``vault.*``).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

from mika.contracts import identity as identity_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.contracts import vault as vault_c
from mika.contracts.vault import NOTE_CODE, NOTE_PASS, PASS, ROTATE, STORE, decider_of, note_ref
from mika.kernel.events import Content
from mika.kernel.faculty import ToolResult
from mika.kernel.frame import Frame
from mika.kernel.language import quoted
from mika.kernel.text import fold
from mika.kernel.translate import localized
from mika.plugins.vault import BUNDLE, OWNER, VAULT, params_of
from mika.plugins.vault.cards import NAME_SHOWN, name_of, preview_pass, preview_rotate, preview_store
from mika.plugins.vault.rights import Here, has_account, here, offered, person_in_front, reach
from mika.ports.preprocess import inert
from mika.ports.vault import (
    CHARACTERS,
    INVISIBLE,
    KEY,
    KIND_WORDS,
    LENGTH_MAX,
    LENGTH_MIN,
    LINK_APP,
    LOGIN,
    LOGIN_MAX,
    NAME_MAX,
    PASSPHRASE,
    SHARES,
    SITES_MAX,
    WORDS_MAX,
    WORDS_MIN,
    Category,
    Entry,
    VaultError,
    sites_of,
)
from mika.vocab.access import KEEP_FLOORS
from mika.vocab.episodes import Kind, is_work_target
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.rights import closeness_of, rights_of

log = logging.getLogger("mika.vault")

EPISODES = [Kind.REPLY]
#: ses appels par épisode : chercher ; faire passer, le code ; ranger, renouveler
SEARCH_CALLS, PASS_CALLS, STORE_CALLS = 4, 3, 3
#: les sortes d'entrées qu'elle renouvelle : celles dont la valeur est un mot de passe ou une clé tirés
ROTATED_KINDS = (LOGIN, KEY)
#: au plus tant d'entrées montrées d'une recherche
SHOWN_MAX = 30
#: ranger : elle attend au plus tant de secondes que ce soit fait avant de rendre la main
WAIT_S = 20.0
#: ce qu'elle tire de ce qu'elle lit du coffre : au moins une confidence (ADR 0128)
FLOOR = KEEP_FLOORS["prive"]
SHARE_WORDS = dict(SHARES)


# ── ce qu'un appel voit ───────────────────────────────────────────────────


@dataclass(slots=True)
class _Desk:
    """Ce qu'un appel d'outil voit du coffre ici : la base, la personne en face (sa clé, son adresse), et de quoi lire
    les droits."""

    ctx: Any
    store: Any
    person: str
    target: str
    kind: str
    rights: Any
    close: Any
    _categories: dict[int, Category | None] = field(default_factory=dict)

    @property
    def frame(self) -> Frame:
        return self.ctx.frame

    def category(self, entry: Entry) -> Category | None:
        if not entry.category:
            return None
        if entry.category not in self._categories:
            self._categories[entry.category] = self.store.category(entry.category)
        return self._categories[entry.category]

    def visible(self, text: str = "") -> list[Here]:
        """Les entrées qui servent ici, et qu'elle connaît : les siennes, puis celles qu'on lui partage ; ``text`` :
        dans le nom, la clé, l'identifiant ou un site, sans casse ni accents."""
        needle = fold(text.strip())
        shared = [e for e in self.store.shared_with(self.person)
                  if not needle or needle in fold(" ".join((e.name, e.key, e.login, *e.sites)))]
        out = []
        for e in [*self.store.entries(self.person, text=text.strip()), *shared]:
            got = here(self.store, self.rights, e, self.category(e), self.frame.audience, self.kind, close=self.close)
            if got is not None:
                out.append(got)
        return out


def _refused(text: str) -> ToolResult:
    return ToolResult(ok=False, content=text)


def _open(ctx: Any) -> _Desk | ToolResult:
    """Le coffre de qui est en face, ou pourquoi rien : reconnu, en tête-à-tête, quand elle lui répond."""
    store = ctx.ports.get("vault")
    if store is None:
        return _refused(phrase("vault.tools.no_port"))
    frame = ctx.frame
    ep, audience = frame.episode, frame.audience
    target = (ep.target if ep is not None else None) or ""
    kind = ep.kind if ep is not None else ""
    person = person_in_front(audience, kind)
    if not target or is_work_target(target) or audience is None or target not in audience.persons or not person:
        return _refused(phrase("vault.tools.not_here"))
    return _Desk(ctx, store, person, target, kind, rights_of(frame.env), closeness_of(frame.env, frame))


def _find(desk: _Desk, wanted: str) -> Here | ToolResult:
    """Une entrée qui sert ici, par sa clé pour le code, son nom, ou un morceau de son nom s'il n'en désigne qu'une."""
    seen = desk.visible()
    key, folded = wanted.strip().lower(), fold(wanted.strip())
    found = [h for h in seen if h.entry.key == key] or [h for h in seen if fold(h.entry.name) == folded] \
        or [h for h in seen if folded and folded in fold(h.entry.name)]
    if len(found) == 1:
        return found[0]
    if not found:
        return _refused(phrase("vault.tools.unknown_entry", name=inert(wanted, NAME_SHOWN)))
    names = ", ".join(f"{quoted(inert(h.entry.name, NAME_SHOWN))} ({h.entry.key})" for h in found[:8])
    return _refused(phrase("vault.tools.ambiguous", names=names))


def _whose(desk: _Desk, h: Here) -> str:
    if h.owned:
        return phrase("vault.words.yours")
    return phrase("vault.words.shared", name=name_of(desk.frame, h.entry.owner),
                  level=localized(SHARE_WORDS.get(h.reach, h.reach)).lower())


def _name(entry: Entry) -> str:
    return inert(entry.name, NAME_SHOWN)


def _passed(desk: _Desk, h: Here, code: bool) -> Any:
    """L'entrée passée à qui est en face, qui l'a déjà : ce que le journal en garde (le nom, en contenu)."""
    e = h.entry
    return vault_c.PASSED.draft(proposal=0, card=0, entry=e.id, owner=e.owner, person=desk.person, handle=desk.target,
                                expires=0, code=code, granted=False,
                                name=Content.of(e.name[:200], level=int(Sensitivity.PERSONAL)))


# ── chercher ──────────────────────────────────────────────────────────────


class SearchArgs(BaseModel):
    text: str = Field(default="", max_length=100, description=phrase("vault.tools.args.text"))


def entry_lines(desk: _Desk, h: Here) -> list[str]:
    """Une entrée telle qu'elle la lit : ce qu'elle a le droit d'en connaître, jamais une valeur."""
    e, cat = h.entry, h.category
    lines = [phrase("vault.tools.search.line", name=_name(e), key=e.key, kind=localized(KIND_WORDS.get(e.kind, e.kind)),
                    whose=_whose(desk, h),
                    category=inert(cat.name, NAME_SHOWN) if cat is not None else phrase("vault.words.no_category"),
                    level=phrase(f"vault.words.level.{h.level}"))]
    if e.login:
        lines.append(phrase("vault.tools.search.login", login=inert(e.login, NAME_SHOWN)))
    if e.sites:
        lines.append(phrase("vault.tools.search.sites", sites=inert(", ".join(e.sites), 400)))
    if e.has_totp:
        lines.append(phrase("vault.tools.search.totp"))
    apps = [link.name for link in desk.store.links(e.id) if link.kind == LINK_APP]
    if apps:
        lines.append(phrase("vault.tools.search.apps", apps=inert(", ".join(apps), 300)))
    return lines


@VAULT.tool("vault_search", description=phrase("vault.tools.search.description"),
            label=phrase("vault.tools.search.label"), args=SearchArgs, bundle=BUNDLE, episodes=EPISODES,
            max_calls_per_episode=SEARCH_CALLS, owner_only=True, owned=offered, outside=True, needs="vault")
async def vault_search(args: SearchArgs, ctx: Any) -> Any:
    desk = _open(ctx)
    if isinstance(desk, ToolResult):
        return desk
    seen = desk.visible(args.text)
    if not seen:
        return ToolResult(content=phrase("vault.tools.search.nothing"), floor=FLOOR)
    lines = [phrase("vault.tools.search.head")]
    for h in seen[:SHOWN_MAX]:
        lines += entry_lines(desk, h)
    if len(seen) > SHOWN_MAX:
        lines.append(phrase("vault.tools.search.more", n=len(seen) - SHOWN_MAX))
    return ToolResult(content="\n".join(lines), floor=FLOOR)


# ── faire passer ──────────────────────────────────────────────────────────


class PassArgs(BaseModel):
    entry: str = Field(min_length=1, max_length=200, description=phrase("vault.tools.args.entry"))
    to: str = Field(default="", max_length=120, description=phrase("vault.tools.args.to"))


def _named(frame: Frame, person: str) -> str:
    """Le nom d'une personne (sa clé), tel qu'on le compare : sans casse ni accents."""
    return fold(name_of(frame, person))


def _recipient(desk: _Desk, h: Here, wanted: str) -> str | None:
    """La clé de la personne nommée : qui est en face, le propriétaire de l'entrée, qui l'a en partage, ou quelqu'un
    qu'elle connaît (``social.known``) — par son nom ou sa clé, s'il n'en désigne qu'une ; ou une adresse que
    l'identité connaît (sa personne). ``None`` : personne, ou plusieurs."""
    view = desk.frame.get(identity_c.IDENTITY(wanted.strip()))
    if getattr(view, "known", False):
        return str(desk.frame.get(identity_c.PERSON(wanted.strip())) or wanted.strip())
    from_shares = [s.person for s in desk.store.shares(entry=h.entry.id)]
    if h.entry.category:
        from_shares += [s.person for s in desk.store.shares(category=h.entry.category)]
    known = [str(k) for k in (desk.frame.get(social_c.KNOWN) or ())]
    people = list(dict.fromkeys(p for p in (desk.person, h.entry.owner, *from_shares, *known) if p))
    folded = fold(wanted.strip())
    found = [p for p in people if fold(p) == folded] or [p for p in people if _named(desk.frame, p) == folded]
    return found[0] if len(found) == 1 else None


async def _ask(desk: _Desk, h: Here, person: str, code: bool) -> ToolResult:
    """Faire passer à qui ne l'a pas : une carte d'accord chez son propriétaire — dans ce chat si c'est lui en face,
    sinon là où il se trouve. Rien ne part avant sa décision."""
    ctx, frame, e = desk.ctx, desk.frame, h.entry
    decider = desk.target if e.owner == desk.person else decider_of(frame, e.owner)
    if not decider:
        return _refused(phrase("vault.tools.pass.no_owner", name=name_of(frame, e.owner)))
    payload: dict[str, Any] = {"entry": e.id, "owner": e.owner, "person": person, "handle": "", "code": code,
                               "target": desk.target, "approval": "conversation", rt.DECIDER: decider,
                               rt.EXPIRES: frame.now + params_of(frame).ask_us}
    shown = preview_pass(payload, ctx.ports)
    if shown.blocked:
        return _refused(phrase("vault.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    summary = phrase("vault.cards.pass.title", name=_name(e), who=name_of(frame, person))
    await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=PASS, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(summary[:400], level=int(Sensitivity.PERSONAL)), approval=True,
        context=f"coffre:{e.id}", about=tuple(dict.fromkeys(x for x in (desk.target, decider) if x))))
    who = phrase("vault.tools.pass.by_you") if e.owner == desk.person \
        else phrase("vault.tools.pass.by_owner", name=name_of(frame, e.owner))
    return ToolResult(content=phrase("vault.tools.pass.asked", name=_name(e), to=name_of(frame, person), who=who),
                      proof=True, floor=FLOOR)


@VAULT.tool("vault_pass", acts=True, description=phrase("vault.tools.pass.description"),
            label=phrase("vault.tools.pass.label"), args=PassArgs, bundle=BUNDLE, episodes=EPISODES,
            max_calls_per_episode=PASS_CALLS, owner_only=True, owned=offered, outside=True, needs="vault")
async def vault_pass(args: PassArgs, ctx: Any) -> Any:
    desk = _open(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.entry)
    if isinstance(h, ToolResult):
        return h
    person = desk.person if not args.to.strip() else _recipient(desk, h, args.to)
    if person is None:
        return _refused(phrase("vault.tools.pass.unknown_person", name=inert(args.to, NAME_SHOWN)))
    if person != desk.person:
        if reach(desk.store, h.entry, person):
            return ToolResult(content=phrase("vault.tools.pass.has_it", name=_name(h.entry),
                                             to=name_of(desk.frame, person)), floor=FLOOR)
        if not has_account(desk.frame, person):  # rien ne s'ouvrirait à sa session : entre comptes seulement
            return _refused(phrase("vault.tools.pass.no_account", name=name_of(desk.frame, person)))
        return await _ask(desk, h, person, code=False)
    commit = await ctx.emit(_passed(desk, h, code=False))
    return ToolResult(content=phrase("vault.tools.pass.done", name=_name(h.entry)), proof=True, floor=FLOOR,
                      attach=(note_ref(NOTE_PASS, commit.seqs[-1]),))


class CodeArgs(BaseModel):
    entry: str = Field(min_length=1, max_length=200, description=phrase("vault.tools.args.entry"))


@VAULT.tool("vault_code", acts=True, description=phrase("vault.tools.code.description"),
            label=phrase("vault.tools.code.label"), args=CodeArgs, bundle=BUNDLE, episodes=EPISODES,
            max_calls_per_episode=PASS_CALLS, owner_only=True, owned=offered, outside=True, needs="vault")
async def vault_code(args: CodeArgs, ctx: Any) -> Any:
    desk = _open(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.entry)
    if isinstance(h, ToolResult):
        return h
    if not h.entry.has_totp:
        return _refused(phrase("vault.tools.code.none", name=_name(h.entry)))
    commit = await ctx.emit(_passed(desk, h, code=True))
    return ToolResult(content=phrase("vault.tools.code.done", name=_name(h.entry)), proof=True, floor=FLOOR,
                      attach=(note_ref(NOTE_CODE, commit.seqs[-1]),))


# ── ranger ────────────────────────────────────────────────────────────────


class RecipeArgs(BaseModel):
    """Ce que le serveur tire : des caractères ou une phrase de passe."""

    passphrase: bool = Field(default=False, description=phrase("vault.tools.args.passphrase"))
    length: int = Field(default=20, ge=LENGTH_MIN, le=LENGTH_MAX, description=phrase("vault.tools.args.length"))
    words: int = Field(default=5, ge=WORDS_MIN, le=WORDS_MAX, description=phrase("vault.tools.args.words"))
    symbols: bool = Field(default=True, description=phrase("vault.tools.args.symbols"))


class StoreArgs(RecipeArgs):
    name: str = Field(min_length=1, max_length=NAME_MAX, description=phrase("vault.tools.args.name"))
    sites: list[str] = Field(default_factory=list, max_length=SITES_MAX, description=phrase("vault.tools.args.sites"))
    login: str = Field(default="", max_length=LOGIN_MAX, description=phrase("vault.tools.args.login"))
    category: str = Field(default="", max_length=80, description=phrase("vault.tools.args.category"))
    kind: Literal["login", "cle"] = Field(default="login", description=phrase("vault.tools.args.kind"))


def _recipe(args: RecipeArgs) -> dict[str, Any]:
    return {"kind": PASSPHRASE if args.passphrase else CHARACTERS, "length": args.length, "words": args.words,
            "symbols": args.symbols}


def _category_named(store: Any, owner: str, wanted: str) -> Category | None | ToolResult:
    """Une catégorie de son coffre par son nom ; ``None`` : hors catégorie, dit en toutes lettres, ou un coffre qui n'en
    a pas. Rien de dit : les siennes, pour qu'elle choisisse (ADR 0399)."""
    mine, wanted, outside = store.categories(owner), wanted.strip(), phrase("vault.words.no_category")
    found = [c for c in mine if fold(c.name) == fold(wanted)]
    if len(found) == 1:
        return found[0]
    if fold(wanted) == fold(outside) or not (wanted or mine):
        return None
    names = ", ".join(quoted(inert(c.name, NAME_SHOWN)) for c in mine) or "—"
    if not wanted:
        return _refused(phrase("vault.tools.store.which_category", names=names, outside=quoted(outside)))
    return _refused(phrase("vault.tools.store.unknown_category", name=inert(wanted, NAME_SHOWN), names=names))


def _use_words(desk: _Desk, entry: Entry | None) -> str:
    """Ce qu'elle peut faire ici d'une entrée qui vient d'être rangée."""
    h = here(desk.store, desk.rights, entry, desk.category(entry), desk.frame.audience, desk.kind,
             close=desk.close) if entry is not None else None
    return phrase(f"vault.words.level.{h.level if h is not None else INVISIBLE}")


def _stored(frame: Frame, proposal: int) -> bool:
    """Une entrée rangée ou renouvelée, et passée ; ou ratée."""
    req = frame.state(OWNER).requests.get(proposal)
    return req is not None and (req.status == rt.FAILED or (req.status == rt.ANSWERED
                                                             and proposal in frame.state(OWNER).passes))


@VAULT.tool("vault_store", acts=True, description=phrase("vault.tools.store.description"),
            label=phrase("vault.tools.store.label"), args=StoreArgs, bundle=BUNDLE, episodes=EPISODES,
            max_calls_per_episode=STORE_CALLS, owner_only=True, owned=offered, outside=True, needs="vault")
async def vault_store(args: StoreArgs, ctx: Any) -> Any:
    desk = _open(ctx)
    if isinstance(desk, ToolResult):
        return desk
    try:
        sites = list(sites_of(args.sites))
    except VaultError as exc:
        return _refused(phrase("vault.tools.store.bad_site", why=inert(localized(str(exc)), 200)))
    # un nom qu'une de ses entrées porte déjà (qu'elle connaît : une invisible ne se trahit pas) : la renouveler
    twin = next((h.entry for h in desk.visible() if h.owned and fold(h.entry.name) == fold(args.name.strip())), None)
    if twin is not None:
        return _refused(phrase("vault.tools.store.exists", name=_name(twin), key=twin.key))
    category = _category_named(desk.store, desk.person, args.category)
    if isinstance(category, ToolResult):
        return category
    payload: dict[str, Any] = {"owner": desk.person, "name": args.name.strip(), "kind": KEY if args.kind == KEY
                               else LOGIN, "sites": sites, "login": args.login.strip(),
                               "category": category.id if category is not None else 0, "recipe": _recipe(args),
                               "handle": desk.target, "target": desk.target}
    shown = preview_store(payload, ctx.ports)
    if shown.blocked:
        return _refused(phrase("vault.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=STORE, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("vault.cards.store.title", name=inert(args.name, NAME_SHOWN))[:400],
                           level=int(Sensitivity.PERSONAL)),
        approval=False, context="coffre:ranger", about=(desk.target,)))
    proposal = commit.seqs[-1]
    attach = (note_ref(NOTE_PASS, proposal),)
    done = await ctx.until(lambda f: _stored(f, proposal), WAIT_S)
    frame = done or ctx.mind.frame()
    req = frame.state(OWNER).requests.get(proposal)
    passed = frame.state(OWNER).passes.get(proposal)
    if req is not None and req.status == rt.FAILED:
        return _refused(phrase("vault.tools.store.failed", why=inert(req.why, 300) or "—"))
    if passed is None:
        return ToolResult(content=phrase("vault.tools.store.sent", name=inert(args.name, NAME_SHOWN)), proof=True,
                          attach=attach)
    entry = desk.store.entry(passed.entry)
    key = entry.key if entry is not None else ""
    where = inert(category.name, NAME_SHOWN) if category is not None else phrase("vault.words.no_category")
    return ToolResult(content=phrase("vault.tools.store.done", name=inert(args.name, NAME_SHOWN), key=key,
                                     category=where, level=_use_words(desk, entry)),
                      proof=True, attach=attach, floor=FLOOR)


# ── renouveler ────────────────────────────────────────────────────────────


class RotateArgs(RecipeArgs):
    entry: str = Field(min_length=1, max_length=200, description=phrase("vault.tools.args.entry"))


@VAULT.tool("vault_rotate", acts=True, description=phrase("vault.tools.rotate.description"),
            label=phrase("vault.tools.rotate.label"), args=RotateArgs, bundle=BUNDLE, episodes=EPISODES,
            max_calls_per_episode=STORE_CALLS, owner_only=True, owned=offered, outside=True, needs="vault")
async def vault_rotate(args: RotateArgs, ctx: Any) -> Any:
    desk = _open(ctx)
    if isinstance(desk, ToolResult):
        return desk
    h = _find(desk, args.entry)
    if isinstance(h, ToolResult):
        return h
    e = h.entry
    if not h.owned:  # le coffre d'un autre : à lui de le renouveler
        return _refused(phrase("vault.tools.rotate.not_yours", name=_name(e), owner=name_of(desk.frame, e.owner)))
    if e.kind not in ROTATED_KINDS:
        return _refused(phrase("vault.tools.rotate.kind", name=_name(e)))
    payload: dict[str, Any] = {"entry": e.id, "owner": e.owner, "recipe": _recipe(args), "handle": desk.target,
                               "target": desk.target}
    shown = preview_rotate(payload, ctx.ports)
    if shown.blocked:
        return _refused(phrase("vault.tools.blocked", why=inert(shown.blocked, 200)))
    payload["_apercu"] = shown.digest
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=ROTATE, owner=OWNER, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("vault.cards.rotate.title", name=_name(e))[:400], level=int(Sensitivity.PERSONAL)),
        approval=False, context=f"coffre:{e.id}", about=(desk.target,)))
    proposal = commit.seqs[-1]
    attach = (note_ref(NOTE_PASS, proposal),)
    done = await ctx.until(lambda f: _stored(f, proposal), WAIT_S)
    frame = done or ctx.mind.frame()
    req = frame.state(OWNER).requests.get(proposal)
    if req is not None and req.status == rt.FAILED:
        return _refused(phrase("vault.tools.rotate.failed", why=inert(req.why, 300) or "—"))
    if proposal not in frame.state(OWNER).passes:
        return ToolResult(content=phrase("vault.tools.rotate.sent", name=_name(e)), proof=True, attach=attach)
    return ToolResult(content=phrase("vault.tools.rotate.done", name=_name(e),
                                     level=phrase(f"vault.words.level.{h.level}")),
                      proof=True, attach=attach, floor=FLOOR)


__all__ = ["EPISODES", "FLOOR", "ROTATED_KINDS", "SHOWN_MAX", "CodeArgs", "PassArgs", "RecipeArgs", "RotateArgs",
           "SearchArgs", "StoreArgs", "entry_lines", "vault_code", "vault_pass", "vault_rotate", "vault_search",
           "vault_store"]
