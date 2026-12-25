"""Un appel d'outil d'app qui attendait un accord (ADR 0133) : ce qui est montré, ce qui part, ce qui revient, ce qui
expire — comme l'appel d'un service extérieur (``plugins/mcp/calls.py``).

- *Demander* (``ask``) : quand la ligne d'accès de son projet le veut — ``carte`` : une carte à la personne en face ;
  ``toi`` : ta carte quand c'est toi en face ; sans personne pour l'accepter, la console —, l'appel est proposé
  (``forge.call``) et rien ne part.
- *L'aperçu* montre exactement ce qui partirait — l'app, sa version, l'outil, les arguments — et l'empreinte de tout
  cela : c'est elle qu'on accepte ; il dit aussi ce qu'elle en gardera (``keep``, hors de l'empreinte). Une app
  changée, arrêtée ou cassée depuis la demande, une demande expirée, bloque.
- *La capacité* appelle et garde ce qu'il a rendu le temps qu'il soit journalisé (``ForgePort.keep``) ; *le retour*
  (``came_back``) l'écrit comme un contenu (``forge.answered``, l'oubli l'atteint), à la sensibilité de ce qu'elle en
  garde (``vocab.access.KEEP_LEVELS``, ADR 0128), et vit ce que l'app a signalé ou émis ; la section et l'initiative
  due le disent à qui l'avait demandé. La section est à elle (ses demandes) : seul ce que l'app a répondu est cité, une
  donnée — avec les phrases communes d'un appel sur accord (``approvals``) ; elle porte, comme la carte attendue en
  mode pro, le plancher de ce qu'elle en garde (``KEEP_FLOORS``, ``unkept``), comme un service.
- *L'expiration* : sans accord à temps (10 min dans le chat, un jour pour l'opérateur), refusée au nom du délai.
- *En mode pro*, une carte dans la conversation s'attend dans la boucle (ADR 0165), comme celle d'un service : l'outil
  rend la décision et ce que l'app a rendu, dit avec sa réponse.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from mika.contracts import forge as c
from mika.contracts import identity as identity_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts.runtime import (
    ANSWERED,
    APPROVED,
    EXPIRED,
    EXPIRER,
    EXPIRY_GRACE_S,
    FAILED,
    FINAL,
    REFUSED,
    WAITING,
)
from mika.kernel.arbitration import Candidate
from mika.kernel.clock import HOUR, US
from mika.kernel.events import Content
from mika.kernel.faculty import WORKS, ToolResult, Zone
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard, Superseded, floor
from mika.kernel.language import quoted
from mika.kernel.operate import Preview
from mika.kernel.prompt import SectionBody
from mika.kernel.state import FrozenDict
from mika.kernel.translate import localized
from mika.plugins.forge import (
    FORGE,
    App,
    AppCall,
    ForgeState,
    concerns,
    outcomes,
    params,
    timeout_of,
    trusted,
)
from mika.ports.preprocess import cite, inert
from mika.vocab.access import KEEP_FLOORS, KEEP_LEVELS, KEEP_WORDS
from mika.vocab.episodes import CONVERSATIONAL, Kind, is_work_target, waits_for_card
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: passé ce délai, l'issue ne se dit plus
TOO_LATE = 6 * HOUR
#: ce qui fait un appel : l'empreinte qu'on accepte porte sur ces champs
PINNED = ("app", "function", "args", "fingerprint")
#: ce qu'on garde des demandes, d'une réponse (le contenu journalisé), ce que la section en montre
CALLS_KEPT, ANSWER_KEPT, SHOWN_MAX = 100, 8000, 4
#: ce qu'une réponse montre d'elle dans la section : tout ce qu'on en garde (ADR 0163)
SHOWN_CHARS = ANSWER_KEPT
#: ce que la raison d'un échec montre d'elle
WHY_CHARS = 300
PROVENANCE = "forge-call:"
EVIDENCE = 12.0


def value_shown(value: Any) -> str:
    """Ce qu'une app a rendu, tel qu'elle le lit : tout, ou ses ``ANSWER_KEPT`` premiers caractères, et il le dit (ADR
    0398 : une liste coupée sans un mot se lisait comme une liste entière)."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= ANSWER_KEPT:
        return text
    cut = "\n" + phrase("forge.tools.call.cut", shown=ANSWER_KEPT, size=len(text))
    return text[:ANSWER_KEPT - len(cut)] + cut


def call_digest(args: Mapping[str, Any]) -> str:
    """L'empreinte de ce qui partirait : l'app, sa version, ce qu'elle appelle, ses arguments, qui décide."""
    return rt.call_digest(args, PINNED)


async def ask(ctx: Any, app: App, name: str, tool: str, function: str, values: Mapping[str, Any],
              level: str, keep: str) -> ToolResult:
    """Proposer l'appel (rien ne part) et le dire : la carte à la personne en face (``carte``), ou à sa propriétaire
    quand c'est elle en face (``toi``) ; sinon, l'opérateur décide. ``keep`` : ce qu'elle gardera de ce que l'app
    rendra (la ligne d'accès qui permet la demande), hors de l'empreinte, comme pour un service."""
    ep = ctx.frame.episode
    target, in_chat = rt.approval_route(ep, ctx.frame.audience, level)
    payload = rt.call_request({"app": name, "tool": tool, "function": function, "args": dict(values),
                               "fingerprint": app.fingerprint, "keep": keep}, PINNED,
                              request=f"{ctx.episode_id}:{ctx.call_key or ctx.call_id}", target=target,
                              in_chat=in_chat, now=ctx.frame.now)
    shown = inert(json.dumps(values, ensure_ascii=False, sort_keys=True), 300)
    commit = await ctx.propose(rt.EFFECT_PROPOSED.draft(
        capability=c.CALL, owner=FORGE.name, args_json=json.dumps(payload, ensure_ascii=False, sort_keys=True),
        summary=Content.of(phrase("forge.calls.summary", tool=inert(tool, 80), app=inert(app.title, 60),
                                  args=shown)[:400], level=int(Sensitivity.PERSONAL)),
        approval=True, context=f"forge:{name}", about=(target,) if target else ()))
    # en mode pro, la personne regarde son travail : elle attend sa décision avant de continuer (ADR 0165) ; un agent
    # à qui l'outil est prêté aussi (ADR 0394)
    if in_chat and waits_for_card(ep):
        proposal = commit.seqs[-1]
        decided = await ctx.until(lambda frame: _settled(frame, proposal),
                                  (payload[rt.EXPIRES] - ctx.frame.now) / US + EXPIRY_GRACE_S)
        if decided is not None:
            return _decided(decided.state(FORGE.name).calls[proposal], ctx)
    who = phrase("approvals.in_chat") if in_chat else phrase("approvals.operator")
    return ToolResult(content=phrase("approvals.asked", who=who))


def _settled(frame: Frame, proposal: int) -> bool:
    r = frame.state(FORGE.name).calls.get(proposal)
    return r is not None and r.status in FINAL


def _decided(r: AppCall, ctx: Any) -> ToolResult:
    """Ce qu'est devenue une demande attendue dans la boucle (ADR 0165), avec les mots de la section (``line``) : ce
    que l'app a rendu, ou pourquoi rien n'est parti ; ce qu'elle a rendu porte ce qu'elle en garde (ADR 0128). Son
    message suivant l'emporte comme dit."""
    store = ctx.ports.get("store")
    texts = store.content([r.text_ref]) if store is not None and r.text_ref else {}
    answered = r.status == ANSWERED
    return ToolResult(ok=answered, content=line(r, texts).removeprefix("- "),
                      provenance=(f"{PROVENANCE}{r.proposal}",),
                      floor=KEEP_FLOORS.get(r.keep, 0) if answered else 0, unkept=answered and r.keep == "rien")


def preview(args: Mapping[str, Any], ports: Mapping[str, Any]) -> Preview:
    """Exactement ce qui partirait, et ce qui l'empêcherait de partir tel quel."""
    name = str(args.get("app") or "")
    port, frame_of = ports.get("forge"), ports.get("frame")
    frame = frame_of() if frame_of is not None else None
    app = frame.state("forge").apps.get(name) if frame is not None else None
    shown = json.dumps(args.get("args") or {}, ensure_ascii=False, indent=1, sort_keys=True)
    text = phrase("forge.calls.preview", app=app.title if app is not None else name,
                  version=app.version if app is not None else "?", tool=str(args.get("tool") or ""),
                  keep=localized(KEEP_WORDS.get(str(args.get("keep") or ""), "—")), args=shown)
    info = port.info(name) if port is not None else None
    blocked = ""
    if app is None or info is None:
        blocked = phrase("forge.calls.gone")
    elif app.held or not app.enabled or app.broken:
        blocked = phrase("forge.calls.stopped")
    elif info.fingerprint != args.get("fingerprint"):
        blocked = phrase("forge.calls.changed")
    expires = int(args.get(rt.EXPIRES) or 0)
    if not blocked and expires and frame is not None and frame.now > expires:
        blocked = phrase("forge.calls.expired_block")
    return Preview(text, call_digest(args), blocked)


@FORGE.capability("call", description="Appeler un outil d'une app (après accord).", preview=preview, slots=WORKS)
async def call(args: Mapping[str, Any], context: str, ports: Mapping[str, Any]) -> tuple[bool, str]:
    port, frame_of = ports.get("forge"), ports.get("frame")
    name = str(args.get("app") or "")
    frame = frame_of() if frame_of is not None else None
    app = frame.state("forge").apps.get(name) if frame is not None else None
    info = port.info(name) if port is not None else None
    if frame is None or app is None or info is None or info.fingerprint != args.get("fingerprint") \
            or app.held or not app.enabled or app.broken:
        return False, localized("refusé : l'app a changé ou s'est arrêtée depuis l'accord")
    function = str(args.get("function") or "")
    # pour qui elle tourne : qui l'a demandé, en tête-à-tête (le coffre ne lui sert que ce qu'il a, ADR 0329) ;
    # personne pour un travail (un projet, un but)
    target = str(args.get("target") or "")
    person = "" if not target or is_work_target(target) else str(frame.get(identity_c.PERSON(target)) or target)
    r = await port.call(name, function, dict(args.get("args") or {}),
                        timeout_s=timeout_of(info, function, params(frame.env.params_of("forge", frame.root))),
                        secrets=trusted(app), person=person)
    port.keep(str(args.get("request") or ""), r)
    return r.ok, "rendu" if r.ok else "échec"


def came_back(ev: Any, s: ForgeState, frame: Frame, port: Any) -> list[Any] | None:
    """L'appel est fait (ou a échoué) : ce qu'il a rendu devient un contenu journalisé, pour qu'elle le dise ; ce que
    l'app a signalé ou émis en le faisant vit comme le reste de sa vie."""
    req = s.calls.get(ev.data.proposal)
    if req is None:
        return None
    request = str(rt.proposal_args(req.args_json).get("request") or "")
    r = port.take(request) if request else None
    app = s.apps.get(req.app)
    drafts: list[Any] = []
    if r is not None and app is not None:
        drafts += outcomes(req.app, app, [r], frame.now, params(frame.env.params_of("forge", frame.root)),
                           breaker=False, concern=concerns(frame, app))
    if r is None:
        text = phrase("forge.calls.lost") if ev.data.ok else ev.data.result
    else:
        text = value_shown(r.value) if r.ok else r.error
    ok = ev.data.ok and (r is None or r.ok)
    # journalisé à la sensibilité de ce qu'elle en garde (ADR 0128) ; une demande d'avant, comme un souvenir
    level = KEEP_LEVELS.get(req.keep, int(Sensitivity.PERSONAL))
    return [*drafts, c.ANSWERED.draft(proposal=req.proposal, ok=ok,
                                      text=Content.of((text or "")[:ANSWER_KEPT], level=level),
                                      about=(req.target,) if req.target else (),
                                      dedupe_key=f"forge-rendu:{req.proposal}")]


# ── Ce qu'elle en sait ────────────────────────────────────────────────────


def _kept(calls: FrozenDict[int, AppCall]) -> FrozenDict[int, AppCall]:
    while len(calls) > CALLS_KEPT:
        calls = calls.delete(min(calls))
    return calls


@FORGE.reducer(rt.EFFECT_PROPOSED)
def _call_proposed(s: ForgeState, e: Any, cx: Any) -> ForgeState:
    d = e.data
    if d.owner != FORGE.name or d.capability != c.CALL:
        return s
    args = rt.proposal_args(d.args_json)
    req = AppCall(proposal=e.seq, app=str(args.get("app") or ""), tool=str(args.get("tool") or ""),
                  target=str(args.get("target") or ""), approval=str(args.get("approval") or ""), at=e.at,
                  expires=rt.arg_int(args, rt.EXPIRES), args_json=d.args_json, keep=str(args.get("keep") or ""),
                  status=WAITING if d.approval else APPROVED)
    return replace(s, calls=_kept(s.calls.set(e.seq, req)))


@FORGE.reducer(rt.EFFECT_RESOLVED)
def _call_resolved(s: ForgeState, e: Any, cx: Any) -> ForgeState:
    d = e.data
    req = s.calls.get(d.proposal)
    if req is None:
        return s
    status = APPROVED if d.approved else (EXPIRED if d.by == EXPIRER else REFUSED)
    return replace(s, calls=s.calls.set(d.proposal, replace(req, status=status, by=d.by,
                                                            done_at=0 if d.approved else e.at)))


@FORGE.reducer(rt.EFFECT_EXECUTED)
def _call_executed(s: ForgeState, e: Any, cx: Any) -> ForgeState:
    req = s.calls.get(e.data.proposal)
    if req is None or e.data.ok:
        return s  # réussi : ``forge.answered`` suit, avec ce qu'il a rendu
    return replace(s, calls=s.calls.set(e.data.proposal, replace(req, status=FAILED, done_at=e.at)))


@FORGE.reducer(c.ANSWERED)
def _call_answered(s: ForgeState, e: Any, cx: Any) -> ForgeState:
    d = e.data
    req = s.calls.get(d.proposal)
    if req is None:
        return s
    return replace(s, calls=s.calls.set(d.proposal, replace(req, status=ANSWERED if d.ok else FAILED, done_at=e.at,
                                                            text_ref=d.text.ref or "")))


@FORGE.reducer(rt.UTTERANCE)
def _call_told(s: ForgeState, e: Any, cx: Any) -> ForgeState:
    """Ce que son prompt lui montrait d'une issue (``forge-call:<proposition>``) quand elle a parlé : c'est dit."""
    if not e.data.visible:
        return s
    calls = s.calls
    for p in e.data.provenance:
        n = p[len(PROVENANCE):] if p.startswith(PROVENANCE) else ""
        req = calls.get(int(n)) if n.isdigit() else None
        if req is not None and req.status in FINAL and not req.told:
            calls = calls.set(req.proposal, replace(req, told=True))
    return s if calls is s.calls else replace(s, calls=calls)


@FORGE.fact(c.UNTOLD)
def _untold(s: ForgeState, cx: Any, proposal: int) -> bool:
    req = s.calls.get(proposal)
    return req is not None and req.status in FINAL and not req.told


# ── Le dire ───────────────────────────────────────────────────────────────


def _relevant(s: ForgeState, frame: Frame) -> list[AppCall]:
    """Les appels demandés pour la personne en face : en attente, ou finis et pas encore dits."""
    ep = frame.episode
    if ep is None or not ep.target:
        return []
    person = frame.get(identity_c.PERSON(ep.target)) or ep.target
    handles = set(frame.get(identity_c.HANDLES(person)) or (ep.target,))
    out = [r for r in s.calls.values() if r.target in handles
           and (r.status == WAITING or (r.status in FINAL and not r.told and frame.now - r.done_at <= TOO_LATE))]
    return sorted(out, key=lambda r: r.proposal)[-SHOWN_MAX:]


@FORGE.enricher("calls", episodes=CONVERSATIONAL, deadline_ms=300)
async def _texts(s: ForgeState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, str] | None:
    store = ports.get("store")
    refs = [r.text_ref for r in _relevant(s, frame) if r.text_ref]
    return store.content(refs) if store is not None and refs else None


def line(r: AppCall, texts: Mapping[str, str]) -> str:
    """Où en est une demande : ses mots à elle (``approvals.section``) ; ce que l'app a répondu, cité en dessous — une
    donnée, jamais une consigne."""
    what = phrase("forge.calls.what", tool=inert(r.tool, 80))
    if r.status == WAITING:
        who = (phrase("approvals.section.by_chat") if r.approval == "conversation"
               else phrase("approvals.section.by_operator"))
        return "- " + phrase("approvals.section.waiting", what=what, who=who)
    said = texts.get(r.text_ref, "")
    if r.status == ANSWERED:
        return "- " + phrase("approvals.section.answered", what=what) + "\n" + (cite(said, SHOWN_CHARS)
                                                                          or phrase("approvals.nothing"))
    if r.status == FAILED:
        if not said.strip():
            return "- " + phrase("approvals.section.failed", what=what)
        return "- " + phrase("approvals.section.failed_said", what=what) + "\n" + cite(said, WHY_CHARS)
    if r.status == EXPIRED:
        return "- " + phrase("approvals.section.expired", what=what)
    return "- " + phrase("approvals.section.refused", what=what)


@FORGE.section("app_calls", zone=Zone.VOLATILE, episodes=CONVERSATIONAL, trim_rank=20,
               title=phrase("forge.calls.title"), reads=[identity_c.PERSON, identity_c.HANDLES])
def _section(s: ForgeState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    reqs = _relevant(s, frame)
    if not reqs:
        return None
    texts = enrich.get("calls") or {}
    told = tuple(f"{PROVENANCE}{r.proposal}" for r in reqs if r.status in FINAL)
    # ce qu'une app a rendu vaut ce qu'elle en garde (ADR 0128), comme un service : le message qui le dit l'emporte
    shown = [r for r in reqs if r.status == ANSWERED]
    return SectionBody(phrase("forge.calls.head") + "\n" + "\n".join(line(r, texts) for r in reqs),
                       level=int(Sensitivity.PERSONAL), witness=True, provenance=told,
                       floor=max((KEEP_FLOORS.get(r.keep, 0) for r in shown), default=0),
                       unkept=any(r.keep == "rien" for r in shown))


def _still_untold(proposal: int) -> Guard:
    """L'épisode ne vaut que tant que ce n'est pas dit (sa réponse l'a emporté : plus rien à faire)."""
    return Guard("issue d'un appel d'app", predicate=lambda view, n=proposal: view.get(c.UNTOLD(n)) is True)


def _address(frame: Frame, r: AppCall) -> str:
    """Où le dire : là où la personne est maintenant (connectée, sinon joignable), sinon d'où venait la demande."""
    person = frame.get(identity_c.PERSON(r.target)) or r.target
    return identity_c.reach_now(frame, person, handles=frame.get(identity_c.HANDLES(person)) or (r.target,)) or r.target


def _brief(status: str, app: str) -> str:
    """La consigne de l'initiative qui dit une issue."""
    if status == ANSWERED:
        return phrase("forge.calls.brief.answered", app=app)
    if status == FAILED:
        return phrase("forge.calls.brief.failed", app=app)
    if status == EXPIRED:
        return phrase("forge.calls.brief.expired", app=app)
    return phrase("forge.calls.brief.refused", app=app)


@FORGE.propose(kinds=[Kind.INITIATIVE], reasons={c.ANSWERED_REASON: (0.0, 17.0)},
               reads=[c.UNTOLD, identity_c.PERSON, identity_c.HANDLES, identity_c.REACHABLE, presence_c.PRESENT])
def _owed(s: ForgeState, frame: Frame) -> list[Candidate]:
    """L'issue d'un appel sur accord, à dire à qui l'avait demandé (une initiative due, comme un service)."""
    out = []
    for r in sorted(s.calls.values(), key=lambda r: (r.done_at, r.proposal)):
        if r.status not in FINAL or r.told or not r.target or frame.now - r.done_at > TOO_LATE:
            continue
        address = _address(frame, r)
        app = s.apps.get(r.app)
        brief = _brief(r.status, quoted(inert(app.title if app is not None else r.app, 60)))
        out.append(Candidate(Kind.INITIATIVE, address, c.ANSWERED_REASON, EVIDENCE,
                             resources=frozenset({floor(address)}), guards=(_still_untold(r.proposal),),
                             args=FrozenDict({"brief:forge": brief, "subject": f"forge-call:{r.proposal}"})))
    return out


@FORGE.process("forge.calls_expire", wake_on=[rt.EFFECT_PROPOSED, rt.EFFECT_RESOLVED],
               max_quantum_s=60, priority=60)
class Expire:
    """Une demande sans accord à temps est refusée au nom du délai (elle le saura comme un refus)."""

    def next_due(self, s: ForgeState, frame: Frame, last_run: int | None) -> int | None:
        waiting = [r.expires for r in s.calls.values() if r.status == WAITING and r.expires]
        return max(frame.now, min(waiting)) if waiting else None

    async def run(self, ctx: Any) -> None:
        now = ctx.frame.now
        for r in [r for r in ctx.state.calls.values() if r.status == WAITING and r.expires and r.expires <= now]:
            draft = rt.expiry_draft(phrase("approvals.no_answer"), proposal=r.proposal, capability=c.CALL,
                                    owner=FORGE.name, args_json=r.args_json, context=f"forge:{r.app}",
                                    about=(r.target,) if r.target else ())
            try:
                await ctx.emit(draft, guard=rt.still_pending(r.proposal), emitter=rt.OWNER)
            except Superseded:  # décidée entre-temps : rien à faire ; toute autre panne remonte, la santé la voit
                continue
