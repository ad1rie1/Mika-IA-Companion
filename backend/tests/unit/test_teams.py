"""Teams (ADR 0069), par ses intentions.

- un message qu'on adresse à la personne et qui pose une question à laquelle elle peut aider devient une réponse
  préparée **à sa place** ; le message est cité, sa voix (réglée par un opérateur) est de confiance ;
- **le texte d'une réponse n'entre jamais dans le journal** : une proposition ne porte que son identifiant et le
  condensé de ce qui a été montré ;
- **trois façons de partir** : posée dans Teams (la personne l'envoie, ou pas — et elle le sait, retouchée ou non),
  après un accord (une carte va à la personne ; sans accord à temps, rien ne part), sans accord ;
- un « [À COMPLÉTER » ne part jamais tout seul ; posé dans Teams, la personne le remplit ;
- elle ne prépare rien hors de propos : un canal où personne ne la mentionne, une conversation où la personne a
  déjà répondu, un message trop vieux, une conversation exclue ;
- une tâche Teams n'a pas sa mémoire (sa mémoire contient la vie de la personne et ce que d'autres lui ont confié) ;
- la signature est ajoutée par le serveur, jamais écrite par elle ;
- personne ne l'envoie à temps : elle ne part plus ;
- oublier un collègue atteint le journal et le cache ;
- ce qu'un message lui fait, c'est le tri qui le dit, parmi toutes ses émotions ; le repli ne lui fait rien
  ressentir (ADR 0147) ;
- la personne a répondu elle-même : sa réponse en attente d'accord ne s'approuve plus et se refuse, une réponse
  demandée avant ne se prépare plus, une demandée après tient (ADR 0199) ;
- sans titre de Teams, seul un tête-à-tête prend le nom de l'autre personne : un groupe n'en a pas, nulle part ;
- où elle prépare, une réponse en chemin, une demande qui vit encore : dits une fois par le plugin, que l'action, ses
  tâches, sa voix et ``/api/moi`` lisent.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from types import SimpleNamespace

import pytest

from mika.adapters.teams import TeamsConfig, TeamsStore
from mika.app import composition
from mika.app.domains.teams.console.subject import _journey
from mika.app.domains.teams.desk import TeamsDesk, batch_of, digest
from mika.app.me import form
from mika.app.mindport import KernelPort
from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import runtime as rt
from mika.contracts import teams as teams_c
from mika.kernel.clock import HOUR, MINUTE, US
from mika.kernel.events import Content, Origin
from mika.kernel.state import FrozenDict
from mika.plugins.teams import (
    ANSWERED,
    RECEIVED,
    TEAMS,
    WRITTEN,
    AskSeen,
    DraftSeen,
    Seen,
    TeamsParams,
    TeamsState,
    Written,
    _resolved,
    asked_still,
    pending_draft,
    under_way,
)
from mika.plugins.teams import expire as teams_expire
from mika.plugins.teams import tools as teams_tools
from mika.plugins.teams.inspect import not_preparing
from mika.plugins.teams.triage import heuristic, place_of, read_triage, triage_system
from mika.ports.llm import LLMResponse, ToolCall
from mika.ports.teams import DEFAULT_ACCOUNT as PRINCIPAL
from mika.ports.teams import Draft as TeamsDraft
from mika.ports.teams import Preview as TeamsPreview
from mika.ports.teams import message_ref
from mika.runtime.operations import perform
from mika.sim.clock import SimClock, run_virtual
from mika.vocab.affect import FELT_NAMES
from mika.vocab.episodes import PREEMPTION_GUARD, Kind, task_target
from mika.vocab.phrasebook import phrase
from tests.fixtures.mika import DOC, at_paris, build, connect

START = at_paris(2026, 10, 6, 10, 0)
KEY = "mtk_cle-de-test"
DM = "19:alice_adrien@unq.gbl.spaces"
GROUP = "19:projet@thread.v2"
CHANNEL = "19:general@thread.tacv2"
HR = "19:rh@thread.v2"
ALICE = "8:orgid:alice"
SELF = "8:orgid:adrien"
QUESTION = "Tu peux me rappeler la différence entre TCP et UDP ?"


class Settings:
    """Ce que la porte lit des réglages : la clé de chaque compte (son empreinte) et ce qu'un opérateur a réglé."""

    def __init__(self, cfg: TeamsConfig) -> None:
        self.cfg = cfg
        self.keys = {PRINCIPAL: {"digest": digest(KEY), "hint": KEY[:8], "created_at": 0, "by": "test"}}

    def teams(self) -> TeamsConfig:
        return self.cfg

    def teams_keys(self) -> dict:
        return self.keys


class Model:
    """Un modèle scripté : le tri dit « une question où elle peut aider » ; une tâche rédige."""

    def __init__(self, body="TCP garantit l'ordre et la livraison, UDP non : plus léger, sans garantie."):
        self.body = body

    def __call__(self, req):
        if req.role == "triage":
            return LLMResponse('{"importance": 0.6, "resume": "", "question": true, "aide": true, "emotion": ""}')
        if req.role == "step":
            if any(m.role == "tool" for m in req.messages):
                return LLMResponse("Réponse prête.")
            found = re.search(r"message=\[(t[0-9a-f]{12})\]", prompt_text(req))
            if found is None:
                return LLMResponse("Rien à faire.")
            return LLMResponse("", tool_calls=(ToolCall(f"{req.call_id}:d", "teams_draft",
                                                        {"message": found.group(1), "body": self.body}),),
                               stop="tool_use")
        return LLMResponse("d'accord [EMOTION:neutral:0.3]")


def prompt_text(req) -> str:
    return "\n".join([req.system_stable, req.system_volatile, *(str(m.content) for m in req.messages)])


def events(kernel, event_type) -> list:
    return [kernel.mind.decode(s) for s in kernel.mind.store.read(types={event_type.name})]


def raw_journal(kernel) -> str:
    return "\n".join(s.data for s in kernel.mind.store.read())


def sleep(us: int):
    return asyncio.sleep(us / US)


def msg(clock, n: int, text: str, *, conv: str = DM, author: str = "Alice Martin", author_id: str = ALICE,
        own: bool = False, mentions_me: bool = False, ago_us: int = 0) -> dict:
    return {"id": f"{1_759_000_000_000 + n}", "conv": conv, "author": author, "author_id": author_id,
            "time": (clock.now() - ago_us) // 1000, "text": text, "own": own, "mentions_me": mentions_me}


#: le mode d'avant l'ADR 0132, en règle d'envoi
SENDS = {"brouillon": "brouillon", "validation": "accord", "autonome": "seule"}


def live(tmp_path, model, scenario, *, cfg: TeamsConfig | None = None, inputs: dict | None = None,
         overrides=None, start=START, mode: str = "brouillon", autodraft: bool = True, skip: tuple[str, ...] = (),
         **built):
    """``built`` : ce que le noyau reçoit en plus (``build`` : la seconde passe, ses autrices…) ; ``mode``,
    ``autodraft``, ``skip`` : ses règles d'envoi de Teams (ADR 0132) — ses « jamais pour », puis tout le monde."""
    cfg = cfg or TeamsConfig()
    clock = SimClock(start)
    store = TeamsStore(lambda: cfg, tmp_path / "teams.db", now=clock.now)
    kernel, clock, llm, _ = build(tmp_path, model, clock=clock, ports={"teams": store}, **built)
    desk = TeamsDesk(Settings(cfg), clock.now, store)
    desk.port = SimpleNamespace(kernel=kernel)
    lines = [{"who": [f"adresse:{d}"], "canal": ["teams"], "prepare": False, "reply": SENDS[mode]} for d in skip]
    lines.append({"who": ["tous"], "canal": ["teams"], "prepare": autodraft, "reply": SENDS[mode]})
    teams_inputs = {"enabled": cfg.enabled, "canaux": {"tables": {"teams": {"lines": lines, "default": {}}}},
                    **(inputs or {})}

    # l'envie de rédiger au plus haut : la tâche part en quelques minutes, quel que soit le tirage de l'arbitre
    overrides = {**(overrides or {}), "teams": {"draft_evidence": 12.0, **(overrides or {}).get("teams", {})}}

    async def main():
        await kernel.start(configure=lambda k: composition.configure(k, DOC, overrides, {"teams": teams_inputs}))
        try:
            return await scenario(kernel, llm, desk, store, clock)
        finally:
            await kernel.lanes.join()
            await kernel.stop()

    return run_virtual(clock, main)


async def push(desk, *messages, conversations=()):
    got = await desk.inbox(KEY, {"self": {"id": SELF, "name": "Adrien Dupont"}, "conversations": list(conversations),
                                 "messages": list(messages)})
    assert got.outcome == "accepted", got
    return got


def conv(id_: str, title: str = "", kind: str = "dm") -> dict:
    return {"id": id_, "title": title, "kind": kind}


# ── Elle prépare, posée dans Teams ; la personne l'envoie ─────────────────


def test_a_question_she_can_help_with_becomes_a_reply_posted_in_teams_in_her_place(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM, kind="dm")])
        await sleep(30 * MINUTE)
        out = {"noticed": events(kernel, teams_c.NOTICED), "proposed": events(kernel, rt.EFFECT_PROPOSED),
               "tasks": [c for c in llm.calls if c.role == "step"], "outbox": store.outbox(PRINCIPAL, clock.now())}
        [item] = out["outbox"]
        out["placed"] = await desk.ack(KEY, item.id, {"result": "placed"})
        out["placed again"] = await desk.ack(KEY, item.id, {"result": "placed"})
        out["after placed"] = store.outbox(PRINCIPAL, clock.now())
        # la personne l'envoie, en retouchant la fin : son message arrive par l'extension
        await push(desk, msg(clock, 2, item.text.replace("sans garantie.", "sans garantie, mais plus rapide !"),
                             author="Adrien Dupont", author_id=SELF, own=True))
        await sleep(2 * MINUTE)
        out["sent"] = events(kernel, teams_c.SENT)
        out["attention"] = events(kernel, attention_c.NOTICED)
        out["state"] = kernel.mind.frame().state("teams")
        out["journal"] = raw_journal(kernel)
        out["draft"] = store.draft(item.id)
        return out

    out = live(tmp_path, Model(), scenario, cfg=TeamsConfig(display_name="Adrien"))
    ref = message_ref(DM, "1759000000001")
    [noticed] = out["noticed"]
    assert noticed.data.message == ref and noticed.data.needs_reply and noticed.data.where == "dm"
    assert noticed.data.about == ("teams:8:orgid:alice",)
    # une tâche silencieuse : à la place de la personne, le message cité, sa voix de confiance ; ni mémoire ni identité
    [task, *_] = out["tasks"]
    text = prompt_text(task)
    assert "à la place** de Adrien" in text and "[À COMPLÉTER" in text
    assert re.search(r"^> .*TCP et UDP", text, re.M)  # le message : cité
    assert {t.name for t in task.tools} == {"teams_conversations", "teams_read", "teams_search", "teams_image",
                                            "teams_draft"}
    # une proposition sans corps : l'identifiant et le condensé, jamais le texte ; partie sans accord (posée)
    [proposal] = out["proposed"]
    args = json.loads(proposal.data.args_json)
    assert set(args) == {"draft", "conversation", "message", "mode", "_apercu", "account"} and args["mode"] == "brouillon"
    assert args["account"] == PRINCIPAL  # elle part du compte de la conversation (ADR 0186)
    assert not proposal.data.approval and args["message"] == ref
    assert "garantit l'ordre" not in out["journal"]
    # la file : à poser, puis posée (rejoué, rien ne change)
    [item] = out["outbox"]
    assert item.mode == "draft" and item.status == "queued" and item.text.startswith("TCP garantit")
    assert out["placed"].outcome == out["placed again"].outcome == "accepted"
    assert [i.status for i in out["after placed"]] == ["placed"]
    # partie, retouchée par la personne : elle le sait
    assert out["draft"].state == "parti" and out["draft"].edited and "plus rapide" in out["draft"].sent_text
    [sent] = out["sent"]
    assert sent.data.edited and sent.data.draft == item.id
    assert sent.seq in {e.data.signal for e in out["attention"]}
    [d] = out["state"].drafts.values()
    assert d.state == "parti" and d.edited


def test_the_owner_writing_something_else_means_the_reply_was_not_used(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        [item] = store.outbox(PRINCIPAL, clock.now())
        await desk.ack(KEY, item.id, {"result": "placed"})
        await push(desk, msg(clock, 2, "Je regarde ça demain, promis.", author="Adrien", author_id=SELF, own=True))
        await sleep(MINUTE)
        return store.draft(item.id), kernel.mind.frame().state("teams"), events(kernel, teams_c.SENT)

    draft, state, sent = live(tmp_path, Model(), scenario)
    assert draft.state == "inutilise" and "autre chose" in draft.reason
    assert [d.state for d in state.drafts.values()] == ["inutilise"] and sent == []


# ── Après un accord ───────────────────────────────────────────────────────


def test_in_validation_mode_a_card_goes_to_her_and_nothing_leaves_without_it(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        out = {"proposed": events(kernel, rt.EFFECT_PROPOSED), "before": store.outbox(PRINCIPAL, clock.now())}
        out["cards"] = await KernelPort(kernel).approval_cards("user_1")
        [card] = out["cards"]
        out["decided"] = await KernelPort(kernel).decide_card("user_1", card["id"], True, card["digest"])
        await sleep(MINUTE)
        out["after"] = store.outbox(PRINCIPAL, clock.now())
        return out

    out = live(tmp_path, Model(), scenario, mode="validation")
    [proposal] = out["proposed"]
    args = json.loads(proposal.data.args_json)
    assert proposal.data.approval and args[rt.DECIDER] == "user_1" and args[rt.EXPIRES] > proposal.at
    assert out["before"] == []  # rien en file avant l'accord
    [card] = out["cards"]
    assert card["text"].startswith("Dans Teams") and "TCP garantit" in card["text"]
    assert out["decided"] == "approved"
    [item] = out["after"]
    assert item.mode == "send" and item.status == "queued"


def test_without_an_answer_in_time_the_reply_does_not_leave(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(3 * HOUR)
        return (events(kernel, rt.EFFECT_RESOLVED), events(kernel, rt.EFFECT_EXECUTED), store.outbox(PRINCIPAL, clock.now()),
                kernel.mind.frame().state("teams"))

    resolved, executed, outbox, state = live(tmp_path, Model(), scenario, mode="validation")
    [r] = resolved
    assert not r.data.approved and r.data.by == rt.EXPIRER
    assert executed == [] and outbox == []
    assert [d.state for d in state.drafts.values()] == ["expire"]  # pas d'accord à temps (pas « refusée »)


def test_a_journal_signed_by_the_old_delay_still_reads_as_expired():
    """Avant l'ADR 0211, Teams signait « teams.delai » : le journal ne se réécrit pas, il se relit pareil."""
    waiting = DraftSeen(5, "d1", DM, "m1", 1, "validation", "attend")
    state = TeamsState(drafts=FrozenDict({5: waiting}))
    for by, expected in (("teams.delai", "expire"), (rt.EXPIRER, "expire"), ("user_1", "refuse")):
        event = SimpleNamespace(at=9, data=rt.EffectResolved(proposal=5, approved=False, by=by))
        got = _resolved(state, event, None).drafts[5]
        assert got.state == expected and got.by == by
        said = _journey(SimpleNamespace(names=SimpleNamespace(name_of=lambda who: who)),
                        SimpleNamespace(ago=lambda at: "à l'instant"), got)[1]["text"]
        assert said == ("" if expected == "expire" else "par user_1")  # le délai n'est personne


@pytest.mark.parametrize(("process", "answered"), [(teams_expire.Expire, 0), (teams_expire.Answered, 1)])
@pytest.mark.parametrize("deduped", [False, True])
async def test_a_decision_taken_before_ours_keeps_its_draft(monkeypatch, process, answered, deduped):
    """Une décision déjà journalisée n'est pas une erreur : l'ajout est dédoublonné. Elle a pu accepter la réponse, dont
    le brouillon doit alors rester pour partir."""
    monkeypatch.setattr(teams_expire, "decider", lambda frame, account: "user_1")
    discarded: list[str] = []
    draft = DraftSeen(5, "d1", DM, "m1", 1, "validation", "attend", expires=1, answered=answered)

    async def emit(event, guard=None, emitter=None):
        return SimpleNamespace(deduped=deduped)

    await process().run(SimpleNamespace(frame=SimpleNamespace(now=2), state=TeamsState(drafts=FrozenDict({5: draft})),
                                        ports={"teams": SimpleNamespace(discard_draft=discarded.append)}, emit=emit))
    assert discarded == ([] if deduped else ["d1"])


# ── Sans accord ; jamais de blanc qui part seul ───────────────────────────


def test_autonomous_replies_are_sent_without_asking(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        return events(kernel, rt.EFFECT_PROPOSED), store.outbox(PRINCIPAL, clock.now())

    proposed, outbox = live(tmp_path, Model(), scenario, mode="autonome")
    [proposal] = proposed
    assert not proposal.data.approval
    [item] = outbox
    assert item.mode == "send"


def test_a_blank_never_leaves_alone_but_can_be_posted_for_the_owner_to_fill(tmp_path):
    blank = Model(body="Oui, c'est prévu pour [À COMPLÉTER : la date].")

    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, "C'est prévu pour quand ?"), conversations=[conv(DM)])
        await sleep(HOUR)
        return events(kernel, rt.EFFECT_PROPOSED), store.outbox(PRINCIPAL, clock.now())

    proposed, outbox = live(tmp_path / "seule", blank, scenario, mode="autonome")
    assert proposed == [] and outbox == []
    # contre-exemple : posée dans Teams, la personne la complète avant de l'envoyer
    proposed, outbox = live(tmp_path / "posee", blank, scenario, mode="brouillon")
    [item] = outbox
    assert len(proposed) == 1 and "[À COMPLÉTER : la date]" in item.text


# ── Où, quand, avec quoi ──────────────────────────────────────────────────


def test_she_prepares_replies_only_where_and_when_it_makes_sense(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk,
                   msg(clock, 1, QUESTION),  # en privé : oui
                   msg(clock, 2, "Quelqu'un sait où est le doc ?", conv=CHANNEL, author="Bob", author_id="8:b"),
                   msg(clock, 3, "On décale la démo ?", conv=GROUP, author="Chloé", author_id="8:c"),
                   msg(clock, 4, "Tu as vu mon mail d'hier ?", conv="19:old@unq.gbl.spaces", author="Dan",
                       author_id="8:d", ago_us=3 * HOUR),
                   msg(clock, 5, "Tu as rempli le formulaire ?", conv=HR, author="Eve", author_id="8:e"),
                   conversations=[conv(DM), conv(CHANNEL, "Général", "channel"), conv(GROUP, "Projet", "group"),
                                  conv("19:old@unq.gbl.spaces"), conv(HR, "RH", "group")])
        # la personne a déjà répondu dans le groupe
        await push(desk, msg(clock, 6, "Oui, jeudi.", conv=GROUP, author="Adrien", author_id=SELF, own=True))
        await sleep(2 * HOUR)
        starts = [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]
        return [e.data.target for e in starts], events(kernel, teams_c.NOTICED)

    targets, noticed = live(tmp_path, Model(), scenario, skip=("rh",))
    assert set(targets) == {f"task:teams:{message_ref(DM, '1759000000001')}"}
    by_conv = {e.data.conversation: e.data for e in noticed}
    assert not by_conv[CHANNEL].needs_reply  # un canal où personne ne la mentionne : pas pour elle
    assert by_conv[GROUP].needs_reply  # une question pour elle… à laquelle la personne a déjà répondu


def test_without_initiative_she_only_drafts_when_asked(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(HOUR)
        before = [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]
        ref = message_ref(DM, "1759000000001")
        asked = await perform(kernel, "teams.rediger", {"_champs": ["instruction"], "instruction": ["Fais court."],
                                                        "_fixes": ["message"], "message": [ref]},
                              by="user_1", subject=DM, nonce="a1")
        await sleep(30 * MINUTE)
        task = [c for c in llm.calls if c.role == "step" and "teams_draft" in prompt_text(c)]
        return before, asked, task, store.outbox(PRINCIPAL, clock.now())

    before, asked, task, outbox = live(tmp_path, Model(), scenario, autodraft=False)
    assert before == [] and asked.ok
    text = prompt_text(task[0])
    assert "CE QU'ON TE DEMANDE D'Y RÉPONDRE" in text and "Fais court." in text
    assert len(outbox) == 1


def test_a_reply_you_ask_for_starts_within_seconds_even_asleep(tmp_path):
    """« Préremplir avec Mika » (ADR 0306) : quelqu'un attend. La tâche part en quelques secondes — pas au tirage des
    tâches, une toutes les cinq minutes en moyenne —, au premier plan chez le fournisseur, même endormie : sa ligne est
    attendue, et le corps ne la retient pas (ses lignes à elle gardent le veto du sommeil : ``test_inner_life``)."""
    ref = message_ref(DM, "1759000000001")

    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(MINUTE)
        asleep = kernel.mind.frame().get(body_c.SLEEP)
        asked = await perform(kernel, "teams.rediger", {"_champs": ["instruction"], "instruction": [""],
                                                        "_fixes": ["message"], "message": [ref]},
                              by="user_1", subject=DM, nonce="a1")
        at = clock.now()
        table = {r.target: r for r in kernel.arbiter.rows(kernel.mind.frame(), record=False)}
        await sleep(20 * US)
        starts = [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]
        return asleep, asked, at, starts, [c for c in llm.calls if c.role == "step"], table

    asleep, asked, at, starts, task, table = live(tmp_path, Model(), scenario, start=at_paris(2026, 10, 6, 3, 0))
    assert asleep is not body_c.SleepPhase.AWAKE and asked.ok
    assert [e.data.target for e in starts] == [f"task:teams:{ref}"]
    mine = table[f"task:teams:{ref}"]
    assert mine.awaited and not mine.vetoes and mine.hazard > 0.9
    assert starts[0].at - at < 5 * US
    assert task and {c.priority for c in task} == {0}


def test_a_rule_tightened_after_the_triage_holds_for_what_she_writes(tmp_path):
    """2026-10-25 : le mode décidé au tri l'emportait — une règle resserrée depuis laissait partir seul ce qu'elle
    écrivait ensuite. Ce qui part relit la règle d'aujourd'hui (ADR 0132)."""
    accord = {"enabled": True, "canaux": {"tables": {"teams": {"lines": [
        {"who": ["tous"], "canal": ["teams"], "prepare": True, "reply": "accord"}], "default": {}}}}}

    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(HOUR)
        [noticed] = events(kernel, teams_c.NOTICED)
        await composition.configure(kernel, DOC, {"teams": {"draft_evidence": 12.0}}, {"teams": accord})
        ref = message_ref(DM, "1759000000001")
        asked = await perform(kernel, "teams.rediger", {"_champs": ["instruction"], "instruction": ["Fais court."],
                                                        "_fixes": ["message"], "message": [ref]},
                              by="user_1", subject=DM, nonce="a1")
        await sleep(30 * MINUTE)
        return noticed, asked, events(kernel, rt.EFFECT_PROPOSED), store.outbox(PRINCIPAL, clock.now())

    noticed, asked, proposed, outbox = live(tmp_path, Model(), scenario, mode="autonome", autodraft=False)
    assert noticed.data.send == "seule" and asked.ok  # au tri, elle l'aurait envoyée seule
    [proposal] = proposed
    assert proposal.data.approval and json.loads(proposal.data.args_json)["mode"] == "validation"
    assert outbox == []  # rien ne part sans l'accord


def test_a_rule_that_stops_her_preparing_holds_for_a_message_already_noticed(tmp_path):
    stop = {"enabled": True, "canaux": {"tables": {"teams": {"lines": [
        {"who": ["tous"], "canal": ["teams"], "prepare": False, "reply": "brouillon"}], "default": {}}}}}

    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        for _ in range(120):  # dès qu'elle l'a remarqué, avant qu'elle n'y réponde
            if events(kernel, teams_c.NOTICED):
                break
            await sleep(5 * US)
        started = [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]
        await composition.configure(kernel, DOC, {"teams": {"draft_evidence": 12.0}}, {"teams": stop})
        await sleep(HOUR)
        tasks = [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]
        return started, events(kernel, teams_c.NOTICED), tasks, events(kernel, rt.EFFECT_PROPOSED)

    started, [noticed], tasks, proposed = live(tmp_path, Model(), scenario)
    assert started == [] and noticed.data.prepare  # remarqué quand elle préparait encore
    assert tasks and proposed == []  # la tâche est partie, mais rien ne se propose : la règle a changé


def test_the_signature_is_added_by_the_server_never_written_by_her(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        return [c for c in llm.calls if c.role == "step"][0], store.outbox(PRINCIPAL, clock.now())

    task, outbox = live(tmp_path, Model(), scenario, cfg=TeamsConfig(sign=True))
    [item] = outbox
    assert item.text.endswith("\n\n— rédigé avec Mika") and item.text.count("rédigé avec Mika") == 1
    assert "est ajoutée à l'envoi : ne l'écris pas" in prompt_text(task)


# ── Personne ne l'envoie ; oublier ────────────────────────────────────────


def test_a_reply_nobody_sends_in_time_does_not_leave_later(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        [item] = store.outbox(PRINCIPAL, clock.now())
        await sleep(9 * HOUR)
        return item, store.draft(item.id), store.outbox(PRINCIPAL, clock.now()), kernel.mind.frame().state("teams")

    item, draft, outbox, state = live(tmp_path, Model(), scenario)
    assert draft.state == "inutilise" and outbox == []
    assert [d.state for d in state.drafts.values()] == ["inutilise"]


def test_forgetting_a_colleague_reaches_the_journal_and_the_cache(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        [noticed] = events(kernel, teams_c.NOTICED)
        before = kernel.mind.store.content([noticed.data.summary.ref])
        out = await kernel.forget("teams:8:orgid:alice")
        after = kernel.mind.store.content([noticed.data.summary.ref])
        return before, after, out, store.message(noticed.data.message), store.conversation(PRINCIPAL, DM), store.drafts(10)

    before, after, out, message, conversation, drafts = live(tmp_path, Model(), scenario)
    assert "TCP" in next(iter(before.values()))
    assert not any(after.values())
    assert out["teams"] >= 1 and message is None and conversation is None and drafts == []


def test_the_cache_forgets_by_the_prefix_of_the_contract(tmp_path, monkeypatch):
    """Le cache reconnaît le sujet d'un correspondant par le préfixe du contrat (``teams_c.HANDLE_PREFIX``), celui
    que ``person_handle`` écrit, jamais par une copie : s'il changeait, l'oubli atteindrait encore la personne."""
    monkeypatch.setattr(teams_c, "HANDLE_PREFIX", "teams-autre:")
    clock = SimClock(START)
    store = TeamsStore(lambda: TeamsConfig(), tmp_path / "teams.db", now=clock.now)
    lot = {"self": {"id": SELF, "name": "Adrien Dupont"}, "conversations": [conv(DM)],
           "messages": [msg(clock, 1, QUESTION)]}
    try:
        store.store_batch(PRINCIPAL, batch_of(lot, clock.now() // 1000)[0], clock.now())
        [m] = store.thread(PRINCIPAL, DM, 10)
        assert asyncio.run(store.forget("teams:" + ALICE)) == 0  # l'ancien préfixe ne désigne plus personne
        assert teams_c.person_handle(ALICE) == "teams-autre:" + ALICE
        assert asyncio.run(store.forget(teams_c.person_handle(ALICE))) >= 1 and store.message(m.ref) is None
    finally:
        store.close()


# ── Ce que la relecture a trouvé ──────────────────────────────────────────


def test_her_answering_is_judged_on_teams_time_not_on_arrival(tmp_path):
    """Un vieux message de la personne qui arrive avec une question plus récente (un même lot, un rattrapage) ne
    répond pas à la question."""
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, "Oui c'est bon.", author="Adrien", author_id=SELF, own=True, ago_us=20 * US),
                   msg(clock, 2, QUESTION, ago_us=5 * US), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        return [e.data.target for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]

    assert live(tmp_path, Model(), scenario) == [f"task:teams:{message_ref(DM, '1759000000002')}"]


def test_a_refused_reply_is_not_proposed_again(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)
        [card] = await KernelPort(kernel).approval_cards("user_1")
        await KernelPort(kernel).decide_card("user_1", card["id"], False, "")
        await sleep(HOUR)
        return events(kernel, rt.EFFECT_PROPOSED), kernel.mind.frame().state("teams")

    proposed, state = live(tmp_path, Model(), scenario, mode="validation")
    assert len(proposed) == 1 and [d.state for d in state.drafts.values()] == ["refuse"]


def test_a_large_backlog_is_triaged_to_the_end(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, *[msg(clock, i, f"Message {i}", conv=GROUP, author="Bob", author_id="8:b")
                           for i in range(1, 8)], conversations=[conv(GROUP, "Projet", "group")])
        await sleep(30 * MINUTE)
        return events(kernel, teams_c.NOTICED)

    noticed = live(tmp_path, Model(), scenario, overrides={"teams": {"per_run": 2}})
    assert len(noticed) == 7


def test_a_task_only_answers_the_message_it_was_given(tmp_path):
    other = message_ref(CHANNEL, "1759000000009")

    class Elsewhere(Model):
        def __call__(self, req):
            if req.role == "step" and not any(m.role == "tool" for m in req.messages) \
                    and "message=[" in prompt_text(req):
                return LLMResponse("", tool_calls=(ToolCall(f"{req.call_id}:d", "teams_draft",
                                                            {"message": other, "body": "Hop."}),), stop="tool_use")
            return super().__call__(req)

    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, QUESTION), msg(clock, 9, "salut", conv=CHANNEL, author="Bob", author_id="8:b"),
                   conversations=[conv(DM), conv(CHANNEL, "Général", "channel")])
        await sleep(30 * MINUTE)
        return events(kernel, rt.EFFECT_PROPOSED)

    assert live(tmp_path, Elsewhere(), scenario, mode="autonome") == []


def test_disabled_teams_proposes_nothing(tmp_path):
    """Désactivé, rien n'est préparé, même avec l'initiative permise (la porte refuse l'extension ; ce qui est déjà
    reçu reste, sans réponse)."""
    async def scenario(kernel, llm, desk, store, clock):
        batch, _ = batch_of({"self": {}, "conversations": [conv(DM)], "messages": [msg(clock, 1, QUESTION)]},
                            clock.now() // 1000)
        store.store_batch(PRINCIPAL, batch, clock.now())
        await kernel.mind.append([RECEIVED.draft(new=1)], emitter="teams", correlation="t", origin=Origin.EXTERNAL)
        await sleep(HOUR)
        tasks = [e for e in events(kernel, rt.EPISODE_STARTED) if e.data.kind == Kind.TASK]
        return events(kernel, teams_c.NOTICED), tasks, events(kernel, rt.EFFECT_PROPOSED)

    noticed, tasks, proposed = live(tmp_path, Model(), scenario, cfg=TeamsConfig(enabled=False))
    assert len(noticed) == 1 and tasks == [] and proposed == []


def test_a_message_deleted_in_teams_leaves_the_cache(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await push(desk, msg(clock, 1, "Mon code de badge est 4471"), conversations=[conv(DM)])
        await push(desk, {**msg(clock, 1, ""), "deleted": True})
        return store.message(message_ref(DM, "1759000000001"))

    assert live(tmp_path, Model(), scenario).text == ""


# ── Ce qu'un message lui fait ─────────────────────────────────────────────


class Upset(Model):
    """Le tri dit que le message la met en colère."""

    def __call__(self, req):
        if req.role == "triage":
            return LLMResponse('{"importance": 0.7, "resume": "", "question": true, "aide": true, "emotion": "angry", '
                               '"intensite": 0.7}')
        return super().__call__(req)


def test_what_a_message_does_to_her_is_what_the_triage_says(tmp_path):
    """Le tri dit ce que le message lui fait, parmi toutes ses émotions : le signal porte son intensité, que la veille
    dose ensuite comme pour toute source (ADR 0147)."""
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM, kind="dm")])
        await sleep(10 * MINUTE)
        return {"noticed": events(kernel, teams_c.NOTICED), "heard": events(kernel, attention_c.NOTICED),
                "triage": [c for c in llm.calls if c.role == "triage"]}

    out = live(tmp_path, Upset(), scenario, cfg=TeamsConfig(display_name="Adrien"))
    [noticed] = out["noticed"]
    assert (noticed.data.emotion, noticed.data.intensity) == ("angry", 0.7)
    assert noticed.data.errand  # le compte d'Adrien : elle le lit pour lui (ADR 0366)
    assert noticed.data.read_for == ("user_1",)  # … et il le sait déjà (ADR 0374)
    [heard] = [h for h in out["heard"] if h.data.source == "teams"]
    assert heard.data.emotion == "angry" and heard.data.intensity == 0.6  # « Émotion par source au plus »
    [call] = out["triage"]
    assert "angry" in call.system_stable and "Adrien" in call.system_stable
    assert call.messages[0].content.startswith(phrase("teams.triage.place", place=phrase("teams.where.dm")))
    assert "TCP et UDP" in call.messages[0].content


def test_the_triage_reads_any_emotion_she_knows_and_never_invents_one():
    """Un alias est compris, un nom inconnu ou sans intensité ne compte pas ; le repli ne pose jamais d'émotion ; la
    consigne cite chacune de ses émotions (ADR 0147)."""
    guess = heuristic("Tu peux m'aider ?", True, "dm")
    assert (guess["question"], guess["emotion"], guess["intensite"]) == (True, "", 0.0)
    told = read_triage('{"importance": 0.8, "resume": "", "question": false, "aide": false, "emotion": "dégoût", '
                       '"intensite": 0.4}', guess)
    assert (told["importance"], told["emotion"], told["intensite"]) == (0.8, "disgusted", 0.4)
    assert read_triage('{"importance": 0.8, "emotion": "angry"}', guess)["emotion"] == ""
    assert read_triage('{"importance": 0.8, "emotion": "bof", "intensite": 0.4}', guess)["emotion"] == ""
    system = triage_system("Adrien", "Nova", "Tu es Nova. PORTRAIT-CANARI")
    assert all(name in system for name in FELT_NAMES) and "in_love" not in system  # ADR 0363
    assert "PORTRAIT-CANARI" in system  # ce qu'un message lui fait se juge à qui elle est (ADR 0153)
    assert place_of("chat", "") == phrase("teams.where.other")  # une sorte inconnue
    assert "Projet" in place_of("group", "Projet")


# ── Répondu autrement (ADR 0199) ──────────────────────────────────────────


def test_a_reply_answered_meanwhile_can_no_longer_be_approved():
    """Entre ton message et le refus que ``teams.answered`` journalise, rien ne l'approuve : l'aperçu de la capacité
    la dit bloquée (la console, le chat et le client web décident tous par lui)."""
    written = next(r.fn for r in TEAMS.reducers if WRITTEN in r.types)
    waiting = DraftSeen(7, "t000000000007", DM, "m1", 100, "validation", account=PRINCIPAL)
    other = DraftSeen(8, "t000000000008", GROUP, "m2", 100, "validation", account=PRINCIPAL)
    before = TeamsState(drafts=FrozenDict({7: waiting, 8: other}))
    after = written(before, SimpleNamespace(data=Written(conversation=DM, account=PRINCIPAL), at=500), None)
    assert after.drafts[7].answered == 500 and after.drafts[7].state == "attend"
    assert after.drafts[8].answered == 0  # une autre conversation : rien
    port = SimpleNamespace(preview=lambda draft, her="": TeamsPreview(DM, "Alice", "Oui, 14 h.", "d1"),
                           conversation=lambda account, conversation: None)

    def shown(state: TeamsState) -> str:
        frame = SimpleNamespace(now=600, state=lambda name: state, get=lambda ref: SimpleNamespace(name="Mika"))
        got = teams_tools.preview({"draft": "t000000000007"}, {"teams": port, "frame": lambda: frame})
        return got.blocked

    assert shown(before) == "" and shown(after) == "on a répondu autrement dans cette discussion"


def test_a_reply_proposed_after_your_answer_is_dropped_unless_asked_after():
    """Relue au moment même de la proposer : la personne a déjà répondu à ce message pendant qu'elle l'écrivait —
    d'elle-même, sa réponse n'a plus lieu d'être ; demandée après ta réponse (la demande vit encore), elle tient."""
    proposed = next(r.fn for r in TEAMS.reducers if rt.EFFECT_PROPOSED in r.types)
    seen = Seen(1, DM, "Alice", ALICE, "dm", 0.6, True, False, 100, "", answered="toi", account=PRINCIPAL)
    s = TeamsState(messages=FrozenDict({"m1": seen}))

    def offer(state: TeamsState, seq: int) -> DraftSeen:
        args = {"draft": f"t{seq}", "conversation": DM, "message": "m1", "mode": "validation", "account": PRINCIPAL}
        data = rt.EffectProposed(capability=teams_c.SEND, owner=teams_c.OWNER, summary=Content.of("Répondre"),
                                 context="teams", args_json=json.dumps(args))
        return proposed(state, SimpleNamespace(seq=seq, at=900, data=data), None).drafts[seq]

    assert offer(s, 5).answered == 900
    asked = replace(s, asked=FrozenDict({"m1": AskSeen(2, "m1", DM, "user_1", 800, account=PRINCIPAL)}))
    assert offer(asked, 6).answered == 0
    assert offer(replace(s, messages=FrozenDict({"m1": replace(seen, answered="")})), 7).answered == 0


def test_your_message_drops_a_reply_asked_before_and_keeps_one_asked_after(tmp_path):
    """Écrire soi-même remplit la demande d'une réponse faite avant : elle ne se prépare plus (ou, déjà écrite, elle
    se refuse) ; une demande faite après ton message, elle, tient — comme au courrier (ADR 0188)."""
    ref = message_ref(DM, "1759000000001")

    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(HOUR)  # remarqué ; sans initiative, elle n'y répond pas d'elle-même
        asked = await perform(kernel, "teams.rediger", form(fixed={"message": ref}), by="user_1", subject=DM,
                              nonce="a1")
        wrote = await perform(kernel, "teams.ecrire", form(fixed={"conversation": DM}, body="Je regarde ça."),
                              by="user_1", nonce="w1")
        await sleep(30 * MINUTE)
        first = kernel.mind.frame().state("teams")
        again = await perform(kernel, "teams.rediger", form(fixed={"message": ref}), by="user_1", subject=DM,
                              nonce="a2")
        await sleep(30 * MINUTE)
        return asked, wrote, first, again, kernel.mind.frame().state("teams"), store.outbox(PRINCIPAL, clock.now())

    asked, wrote, first, again, last, outbox = live(tmp_path, Model(), scenario, mode="validation", autodraft=False)
    assert asked.ok and wrote.ok and again.ok
    assert not first.asked and first.messages[ref].answered == "toi"
    assert all(d.state == "refuse" and d.answered for d in first.drafts.values())
    [kept] = [d for d in last.drafts.values() if d.state == "attend"]
    assert kept.asked and not kept.answered  # demandée après ton message : elle attend ton accord
    assert [i.text for i in outbox] == ["Je regarde ça."]  # seul ton message part


def test_her_reply_refused_for_your_answer_says_why(tmp_path):
    async def scenario(kernel, llm, desk, store, clock):
        await connect(kernel, "user_1", "Adrien", operator=True)
        await push(desk, msg(clock, 1, QUESTION), conversations=[conv(DM)])
        await sleep(30 * MINUTE)  # sa réponse attend ton accord
        await push(desk, msg(clock, 2, "Je te réponds ce soir.", author="Adrien", author_id=SELF, own=True))
        await sleep(MINUTE)
        [resolved] = events(kernel, rt.EFFECT_RESOLVED)
        note = kernel.mind.store.content([resolved.data.note.ref]).get(resolved.data.note.ref)
        return resolved, note, kernel.mind.frame().state("teams"), await KernelPort(kernel).approval_cards("user_1")

    resolved, note, state, cards = live(tmp_path, Model(), scenario, mode="validation")
    assert not resolved.data.approved and note == ANSWERED and resolved.data.by == "user_1"  # en son nom
    [d] = state.drafts.values()
    assert d.state == "refuse" and d.answered and cards == []  # sa carte d'accord n'est plus là


# ── Le nom d'une conversation (relecture du lot L11) ──────────────────────


def test_only_a_one_to_one_is_named_after_the_other_person(tmp_path):
    """Sans titre de Teams, un tête-à-tête prend le nom de l'autre personne (reconnu aussi à son identifiant, quand
    l'extension n'a pas dit sa sorte) ; un groupe ne prend pas celui de qui y a parlé en dernier — il en changerait à
    chaque auteur, et se confondrait avec le tête-à-tête de cette personne : ni dans la liste et sa recherche, ni dans
    l'aperçu de sa réponse (la carte dit alors « dans un groupe »), ni dans la file que relève l'extension (« une
    conversation »)."""
    clock = SimClock(START)
    store = TeamsStore(lambda: TeamsConfig(), tmp_path / "teams.db", now=clock.now)
    unsorted = "19:x9_adrien@unq.gbl.spaces"  # un tête-à-tête dont l'extension n'a pas dit la sorte
    lot = {"self": {"id": SELF, "name": "Adrien Dupont"},
           "conversations": [conv(GROUP, kind="group"), conv(unsorted, kind="other")],
           "messages": [msg(clock, 1, "On fait le point ?", conv=GROUP, author="Marc Petit", author_id="8:orgid:m"),
                        msg(clock, 2, QUESTION, conv=GROUP),
                        msg(clock, 3, "Tu as vu ?", conv=unsorted)]}
    try:
        store.store_batch(PRINCIPAL, batch_of(lot, clock.now() // 1000)[0], clock.now())
        assert (store.title(PRINCIPAL, GROUP), store.title(PRINCIPAL, unsorted)) == ("", "Alice Martin")
        assert {c.id: (c.kind, c.title) for c in store.conversations(10)} == {
            GROUP: ("group", ""), unsorted: ("other", "Alice Martin")}
        assert [c.id for c in store.conversations(10, text="alice")] == [unsorted]
        draft = store.save_draft(TeamsDraft(id="", conversation=GROUP, body="Demain, 10 h."))
        shown = store.preview(draft.id)
        assert shown is not None and shown.title == ""
        assert store.enqueue(draft.id, mode="send", digest=shown.digest, expires_at=0, now=clock.now()) == ""
        assert [(i.title, i.kind) for i in store.outbox(PRINCIPAL, clock.now())] == [("", "group")]
    finally:
        store.close()


def test_a_one_to_one_is_named_after_the_other_person_even_with_a_teams_title(tmp_path):
    """Teams donne à un tête-à-tête, qui ne se renomme pas, la liste de ses membres, toi compris : son nom est
    l'autre personne, dans la liste comme dans l'aperçu ; ton nom ne fait pas sortir tous tes tête-à-tête d'une
    recherche. Personne d'autre n'y a encore écrit : ce que Teams en dit, faute de mieux."""
    clock = SimClock(START)
    store = TeamsStore(lambda: TeamsConfig(), tmp_path / "teams.db", now=clock.now)
    alone = "19:bruno_adrien@unq.gbl.spaces"
    lot = {"self": {"id": SELF, "name": "Adrien Dupont"},
           "conversations": [conv(DM, title="Adrien Dupont, Alice Martin"),
                             conv(alone, title="Adrien Dupont, Bruno Roy"),
                             conv(GROUP, title="Projet Adrien", kind="group")],
           "messages": [msg(clock, 1, "Tu as vu ?"),
                        msg(clock, 2, "Je t'écris d'abord", conv=alone, author="Adrien Dupont", author_id=SELF,
                            own=True),
                        msg(clock, 3, "On fait le point ?", conv=GROUP, author="Marc Petit", author_id="8:orgid:m")]}
    try:
        store.store_batch(PRINCIPAL, batch_of(lot, clock.now() // 1000)[0], clock.now())
        assert store.title(PRINCIPAL, DM) == "Alice Martin"
        assert store.title(PRINCIPAL, alone) == "Adrien Dupont, Bruno Roy"
        assert {c.id: c.title for c in store.conversations(10)} == {
            DM: "Alice Martin", alone: "Adrien Dupont, Bruno Roy", GROUP: "Projet Adrien"}
        assert [c.id for c in store.conversations(10, text="alice")] == [DM]
        assert {c.id for c in store.conversations(10, text="dupont")} == {alone}
    finally:
        store.close()


# ── La demande en cours et le compte où elle prépare, dits une fois (audit du 2026-11-05, K10-03) ──


def test_where_she_prepares_is_said_once_by_the_plugin():
    """Teams coupé ou ce compte décoché, elle n'y prépare rien : le refus de l'action, que « Préremplir » de
    ``/api/moi`` rend tel quel ; ailleurs, rien à dire."""
    assert not_preparing(TeamsParams(), PRINCIPAL) == ""
    assert not_preparing(TeamsParams(accounts_off=("autre",)), PRINCIPAL) == ""
    assert not_preparing(TeamsParams(enabled=False), PRINCIPAL) == "Teams est désactivé : elle n'y prépare rien."
    assert not_preparing(TeamsParams(accounts_off=(PRINCIPAL,)), PRINCIPAL) == \
        "Ce compte Teams est décoché : elle n'y prépare rien."
    # coupé et décoché : c'est Teams coupé qui le dit
    assert not_preparing(TeamsParams(enabled=False, accounts_off=(PRINCIPAL,)), PRINCIPAL).startswith("Teams est")


def test_a_request_lives_until_its_attempts_are_spent():
    """Une demande vit tant que ses essais ne sont pas épuisés ; un message qu'on ne lui a pas demandé n'en a pas."""
    p = TeamsParams(draft_attempts_max=2)
    asked = TeamsState(asked=FrozenDict({"m1": AskSeen(2, "m1", DM, "user_1", 800, account=PRINCIPAL)}))
    assert asked_still(asked, "m1", p)
    assert asked_still(replace(asked, attempts=FrozenDict({"m1": 1})), "m1", p)
    assert not asked_still(replace(asked, attempts=FrozenDict({"m1": 2})), "m1", p)  # elle y a renoncé
    assert not asked_still(asked, "m2", p)  # jamais demandée
    assert not asked_still(TeamsState(attempts=FrozenDict({"m1": 0})), "m1", p)  # essayée d'elle-même, pas demandée


def test_the_reply_under_way_is_the_one_still_on_its_way():
    """La réponse en chemin dans une conversation d'un compte : en attente d'accord, en file, posée — pas une
    refusée, partie ou laissée, ni celle d'une autre conversation ou d'un autre compte."""
    def drafts(*states: str) -> TeamsState:
        return TeamsState(drafts=FrozenDict({i: DraftSeen(i, f"t{i:012d}", DM, f"m{i}", 100, "validation", state,
                                                            account=PRINCIPAL)
                                             for i, state in enumerate(states, start=1)}))

    for state in ("attend", "approuve", "en_file", "pose"):
        found = pending_draft(drafts("refuse", state), PRINCIPAL, DM)
        assert found is not None and found.state == state and under_way(drafts(state), PRINCIPAL, DM)
    for state in ("refuse", "expire", "parti", "inutilise", "echec"):
        assert pending_draft(drafts(state), PRINCIPAL, DM) is None and not under_way(drafts(state), PRINCIPAL, DM)
    assert pending_draft(drafts("attend"), PRINCIPAL, GROUP) is None  # une autre conversation
    assert pending_draft(drafts("attend"), "autre", DM) is None  # un autre compte


def test_a_task_that_gave_way_to_what_someone_waits_for_keeps_its_try(tmp_path):
    """ADR 0306 : sa tâche d'elle-même préemptée dans sa voie, ou supplantée sur son bail par ce qu'on attend, n'a pas
    fait d'essai — il lui est rendu ; une panne, ou un bail pris par un autre, en est un."""
    target = task_target("teams", "t000000000001")

    async def scenario(kernel, *_):
        async def episode(outcome, guard=None):
            await kernel.mind.append([rt.EPISODE_STARTED.draft(kind=Kind.TASK, target=target)], emitter="runtime",
                                     correlation="essai")
            await kernel.mind.append([rt.EPISODE_ENDED.draft(kind=Kind.TASK, target=target, outcome=outcome,
                                                             guard=guard)], emitter="runtime", correlation="essai")
            return kernel.mind.frame().state("teams").attempts.get("t000000000001", 0)

        return [await episode("preempted"), await episode("superseded", PREEMPTION_GUARD),
                await episode("superseded", "baux"), await episode("failed")]

    assert live(tmp_path, Model(), scenario) == [0, 0, 1, 2]
