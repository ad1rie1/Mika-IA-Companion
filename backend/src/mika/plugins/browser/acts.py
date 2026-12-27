"""Remplir et cliquer dans une page du navigateur de la personne (ADR 0402) : l'outil ``browser_act`` et les deux
capacités par lesquelles ses gestes partent.

- **En deux temps.** L'extension dit d'abord ce que chaque geste toucherait (``DESCRIBE``) : ce plan va sur la carte, et
  son empreinte est ce que la personne accorde. Puis elle le fait (``ACT``), seulement si la page est restée la même.
- **Sur accord, toujours**, de la personne dont c'est le navigateur : une carte, ou les 30 minutes qu'elle a accordées sur
  ce site (``actions``). Ce qui engage (``stakes`` : payer, envoyer, supprimer…) part par ``browser.sensitive``, dont la
  carte n'offre qu'Accorder ou Refuser, même pendant ces 30 minutes.
- **Jamais un secret** : l'extension refuse un mot de passe, un code reçu, une carte bancaire.
- **Ce que la page montre ensuite** se relit dans l'onglet, jamais du journal : au journal, le plan (les noms des champs
  et ce qu'elle y met, comme une commande) et l'issue en un code.
- En mode pro, ou dans les 30 minutes, l'outil attend l'issue et rend la page ; ailleurs il rend la main, et l'issue
  revient par une initiative due (``prompt``), où ses outils du navigateur lui servent encore pour la suite.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

from mika.contracts import browser as c
from mika.contracts import runtime as rt
from mika.kernel.clock import US
from mika.kernel.events import Content
from mika.kernel.faculty import REMOTE, ToolResult
from mika.kernel.frame import Frame
from mika.kernel.operate import Preview
from mika.plugins.browser import BROWSER, BrowserState, Request, granted, params_of
from mika.plugins.browser.stakes import stakes
from mika.plugins.browser.tools import EPISODES, FLOOR, desk, in_talk, page_words, refused, shown, why
from mika.ports.browser import (
    ACT,
    CHANGED,
    CHECK,
    CHOOSE,
    CLICK,
    DESCRIBE,
    ENTER,
    FILL,
    LATE,
    LEFT,
    PRESSES,
    READ,
    REFUSALS,
    SITE,
    STEPS_MAX,
    TITLE_MAX,
    UNREADABLE,
    VALUE_MAX,
    Answer,
    Plan,
)
from mika.ports.preprocess import inert, visible
from mika.vocab.access import CARD
from mika.vocab.episodes import waits_for_card
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

TOOL = "browser_act"
#: ce qui fait ses gestes : l'empreinte qu'on accepte porte sur ces champs (et qui décide)
PINNED = ("person", "tab", "site", "page", "token", "steps", "stakes")
#: la clé des arguments qui porte l'empreinte de ce que la personne a accepté (``runtime.decisions``)
SEEN = "_apercu"
#: ce qu'une carte montre au plus (caractères, ``mindport.approval_cards``) : au-delà, un geste s'y cacherait
CARD_MAX = 4_000
#: ce que des gestes accordés ont au plus pour se faire (s)
WAIT_S = 75.0
#: un accord de 30 min qui a fini avant que ses gestes partent
GRANT_OVER = "grant"


class StepArgs(BaseModel):
    ref: int = Field(ge=1, description=phrase("browser.tools.act.ref"))
    do: Literal["fill", "choose", "check", "uncheck", "click", "enter"] = Field(
        description=phrase("browser.tools.act.do"))
    value: str = Field(default="", max_length=VALUE_MAX, description=phrase("browser.tools.act.value"))

    @field_validator("value")
    @classmethod
    def _seen(cls, value: str) -> str:
        """Ce qu'elle écrit est ce que la carte montre : aucun caractère invisible, une seule sorte de fin de ligne."""
        return visible("\n".join(value.splitlines()))


class ActArgs(BaseModel):
    tab: int = Field(ge=1, description=phrase("browser.tools.act.tab"))
    steps: list[StepArgs] = Field(min_length=1, max_length=STEPS_MAX, description=phrase("browser.tools.act.steps"))
    why: str = Field(min_length=1, max_length=400, description=phrase("browser.tools.act.why"))


# ── ce que la carte montre ──


def step_words(step: Mapping[str, Any]) -> str:
    """Un geste, tel que la personne le lit : ce qui s'écrit et où ; les noms viennent de la page, une ligne chacun."""
    do, label = str(step.get("do") or ""), inert(str(step.get("label") or ""), 160) or phrase("browser.acts.unnamed")
    value, now = str(step.get("value") or ""), inert(str(step.get("now") or ""), 80)
    if do in (FILL, CHOOSE):
        was = phrase("browser.acts.step.instead", now=now) if now and now != inert(value, 80) else ""
        if not value:
            return phrase("browser.acts.step.clear", label=label) + was
        if "\n" in value:  # un texte de plusieurs lignes : à part, pour qu'aucune ne se lise comme un geste de plus
            return "\n".join((phrase("browser.acts.step.fill_long", label=label) + was,
                              *("   │ " + line for line in value.split("\n"))))
        return (phrase("browser.acts.step.fill", label=label, value=value) if do == FILL
                else phrase("browser.acts.step.choose", label=label, value=inert(value, 200))) + was
    if do == ENTER:
        return phrase("browser.acts.step.enter_sends", label=label, send=inert(str(step["send"]), 160)) \
            if step.get("send") else phrase("browser.acts.step.enter", label=label)
    if do == CLICK:
        return phrase("browser.acts.step.follow", label=label, to=inert(str(step["to"]), 200)) if step.get("to") \
            else phrase("browser.acts.step.click", label=label)
    return phrase("browser.acts.step.check", label=label) if do == CHECK else phrase("browser.acts.step.uncheck", label=label)


def _steps(args: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    got = args.get("steps")
    return [s for s in got if isinstance(s, Mapping)] if isinstance(got, list) else []


def words(args: Mapping[str, Any]) -> str:
    """Exactement ce qui partirait : la page, ce que ça engage (d'abord : la suite peut être longue), chaque geste, puis
    **ses mots**."""
    lines = [phrase("browser.acts.page", page=inert(str(args.get("page") or ""), 300),
                    title=inert(str(args.get("title") or ""), TITLE_MAX) or "—")]
    hits = [phrase(f"browser.acts.stake.{s}") for s in args.get("stakes") or ()]
    if hits:
        lines.append(phrase("browser.acts.stakes", stakes=", ".join(hits)))
    lines += [f"{i}. {step_words(s)}" for i, s in enumerate(_steps(args), 1)]
    lines.append(phrase("browser.acts.why", why=inert(str(args.get("why") or ""), 400)))
    return "\n".join(lines)


def _page(url: str) -> str:
    """L'adresse d'une page sans ce qui suit le « ? » : souvent long, parfois un jeton de sa session."""
    parts = urlsplit(url)
    return (parts.hostname or "") + (parts.path if parts.path != "/" else "")


def _call(plan: Plan, person: str, args: ActArgs, hits: tuple[str, ...], by_grant: bool) -> dict[str, Any]:
    steps = [{"ref": s.ref, "do": s.do, "kind": s.kind, "label": s.label, "value": s.value, "now": s.now, "to": s.to,
              "send": s.send, "long": s.long} for s in plan.steps]
    return {"person": person, "tab": plan.tab.tab, "site": c.site_name(plan.host), "host": plan.host,
            "page": _page(plan.tab.url), "title": plan.tab.title, "token": plan.token, "steps": steps,
            "stakes": list(hits), "why": args.why.strip(), "granted": by_grant}


def preview(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Ce qui partirait, tel que l'extension l'a décrit ; la page est revérifiée au moment d'agir. Une demande expirée,
    un navigateur débranché ou coupé, un site retiré : ça ne part pas."""
    port, frame_of = ports.get(c.PORT), ports.get("frame")
    frame = frame_of() if frame_of is not None else None
    person, expires = str(args.get("person") or ""), rt.arg_int(args, rt.EXPIRES)
    here = port.presence(person) if port is not None else None
    blocked = ""
    if expires and frame is not None and frame.now > expires:
        blocked = phrase("browser.acts.blocked.expired")
    elif here is None:
        blocked = phrase("browser.acts.blocked.away")
    elif here.paused:
        blocked = phrase("browser.acts.blocked.paused")
    elif not port.sites(person).covers(str(args.get("host") or "")):
        blocked = phrase("browser.acts.blocked.site")
    return Preview(words(args), rt.call_digest(args, PINNED), blocked)


# ── les gestes partent ──


async def act(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    """Ses gestes, sur la page même qui a été accordée. Au journal, un code et des numéros, jamais la page."""
    port, frame_of = ports.get(c.PORT), ports.get("frame")
    frame = frame_of() if frame_of is not None else None
    person = str(args.get("person") or "")
    if port is None or frame is None or not person:
        return False, UNREADABLE
    if args.get(SEEN) != rt.call_digest(args, PINNED):
        return False, CHANGED
    if args.get("granted") and granted(frame.state(c.OWNER), person, str(args.get("host") or ""), frame.now) is None:
        return False, GRANT_OVER
    host = str(args.get("host") or "")
    if not port.sites(person).covers(host):
        return False, SITE
    got = await port.ask(person, ACT, {"tab": rt.arg_int(args, "tab"), "token": str(args.get("token") or ""),
                                       "steps": [dict(s) for s in _steps(args)]})
    if got.ok:
        return True, f"onglet={got.tab or rt.arg_int(args, 'tab')}"
    return False, got.why + (f" geste={got.step}" if got.step else "")


@BROWSER.capability("act", description=phrase("browser.acts.act_capability"), preview=preview, slots=REMOTE)
async def act_ordinary(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    return await act(args, context, ports)


@BROWSER.capability("sensitive", description=phrase("browser.acts.sensitive_capability"), preview=preview, slots=REMOTE)
async def act_sensitive(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    return await act(args, context, ports)


# ── l'outil ──


def _settled(frame: Frame, proposal: int) -> bool:
    r = frame.state(c.OWNER).requests.get(proposal)
    return r is not None and r.status in rt.FINAL


def _pending(s: BrowserState, person: str, tab: int) -> bool:
    """Des gestes attendent-ils déjà sa décision, ou se font-ils, dans cet onglet ?"""
    return any(r.person == person and r.tab == tab and r.status in (rt.WAITING, rt.APPROVED)
               for r in s.requests.values())


def why_failed(code: str) -> str:
    """Pourquoi des gestes n'ont pas abouti : la phrase de leur code (``Request.why``). Trop long, coupé en route, ou
    sans code connu (le serveur s'est arrêté pendant) : on ne sait pas jusqu'où c'est allé, et ça se dit."""
    if code == SITE:
        return phrase("browser.site.refused", host=phrase("browser.site.unnamed"))
    if code == GRANT_OVER:
        return phrase("browser.acts.failed.grant")
    if code in (LATE, LEFT) or code not in REFUSALS:
        return phrase("browser.acts.failed.maybe")
    return phrase(f"browser.why.{code}")


async def _came_back(port: Any, person: str, r: Request | None, limit: int) -> ToolResult:
    """L'issue de gestes qu'elle attendait : la page telle qu'elle est maintenant, ou pourquoi rien."""
    if r is None or r.status == rt.WAITING:
        return ToolResult(content=phrase("browser.tools.act.waiting"))
    if r.status == rt.APPROVED:
        return ToolResult(content=phrase("browser.tools.act.running", tab=r.tab))
    told = (f"{c.PROVENANCE}{r.proposal}",)  # son message suivant le dit : l'initiative due n'a plus lieu d'être
    if r.status == rt.EXPIRED:
        return ToolResult(ok=False, content=phrase("browser.tools.act.expired"), provenance=told)
    if r.status == rt.REFUSED:
        return ToolResult(ok=False, content=phrase("browser.tools.act.refused"), provenance=told)
    if r.status == rt.FAILED:
        return ToolResult(ok=False, content=why_failed(r.why), provenance=told)
    page = await port.ask(person, READ, {"tab": r.tab, "max": limit})
    then = page_words(page.page, limit) if page.ok and page.page is not None else why(page).content
    return ToolResult(content=phrase("browser.tools.act.done") + "\n" + then, floor=FLOOR, provenance=told)


@BROWSER.tool(TOOL, acts=True, description=phrase("browser.tools.act.description"),
              label=phrase("browser.tools.act.label"), args=ActArgs, bundle=c.BUNDLE, episodes=EPISODES,
              owner_only=True, outside=True, here=in_talk)
async def browser_act(args: ActArgs, ctx: Any) -> Any:
    got = desk(ctx, TOOL, acts=True)
    if isinstance(got, ToolResult):
        return got
    port, person = got
    frame: Frame = ctx.frame
    target, in_chat = rt.approval_route(frame.episode, frame.audience, CARD)
    if not in_chat:
        return refused(phrase("browser.tools.act.nobody"))
    if any(s.do in PRESSES for s in args.steps[:-1]):
        return refused(phrase("browser.tools.act.last"))
    s: BrowserState = frame.state(c.OWNER)
    if _pending(s, person, args.tab):  # les mêmes gestes ne s'empilent pas
        return refused(phrase("browser.tools.act.already"))
    limit = params_of(frame).shown_chars
    seen: Answer = await port.ask(person, DESCRIBE, {
        "tab": args.tab, "steps": [s.model_dump() for s in args.steps], "max": limit})
    if seen.ok and seen.page is not None:  # un contrôle ou une connexion : la page dit ce qui l'arrête
        return shown(seen, limit)
    if not seen.ok or seen.plan is None:
        said = why(seen).content
        return refused(phrase("browser.tools.act.at_step", n=seen.step, why=said) if seen.step else said)
    hits = stakes(seen.plan)
    by_grant = not hits and granted(s, person, seen.plan.host, frame.now) is not None
    asked = _call(seen.plan, person, args, hits, by_grant)
    if len(words(asked)) > CARD_MAX:
        return refused(phrase("browser.tools.act.too_long"))
    payload = rt.call_request(asked, PINNED,
                              request=f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}", target=target, in_chat=True,
                              now=frame.now)
    site = str(payload["site"])
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=c.SENSITIVE if hits else c.ACT, owner=c.OWNER,
        args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("browser.acts.title", site=site)[:400], level=int(Sensitivity.PERSONAL)),
        approval=not by_grant, context=f"browser:{site}", about=(target,)))
    proposal = commit.seqs[-1]
    if not by_grant and not waits_for_card(frame.episode):  # ailleurs qu'en mode pro, l'outil rend la main (ADR 0165)
        return ToolResult(content=phrase("browser.tools.act.asked"), proof=True)
    patience = 0.0 if by_grant else (payload[rt.EXPIRES] - frame.now) / US + rt.EXPIRY_GRACE_S
    done = await ctx.until(lambda f: _settled(f, proposal), patience + WAIT_S)
    r = (done or ctx.mind.frame()).state(c.OWNER).requests.get(proposal)
    return await _came_back(port, person, r, limit)


__all__ = ["GRANT_OVER", "PINNED", "TOOL", "WAIT_S", "act", "browser_act", "preview", "step_words", "why_failed",
           "words"]
