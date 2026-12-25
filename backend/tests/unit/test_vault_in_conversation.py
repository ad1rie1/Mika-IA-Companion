"""Ce que Mika fait du coffre en conversation (ADR 0329), dans le vrai noyau composé, avec la vraie base du coffre.

- ses outils sont offerts à qui est reconnu en tête-à-tête, jamais à une inconnue ni dans un salon ;
- ``vault_search`` rend ce qu'elle a le droit de connaître (le nom, la clé, l'identifiant, les sites, les apps
  acceptées), jamais une valeur ; une entrée « Invisible » n'y est pas ;
- ``vault_pass`` à la personne en face : tout de suite, ``vault.passed`` et la note ``vault`` de sa parole, que le port
  d'entrée relit (le nom, et ``e<n>`` à ouvrir) ; à quelqu'un qui l'a déjà : rien à passer ; à quelqu'un qui ne l'a
  pas : une carte d'accord chez le propriétaire, puis chacune des trois issues — refuser, accepter (une carte de
  24 h dans la base), partager durablement (un partage, et la carte lui va comme à qui l'a) ; sans décision, la
  demande expire ;
- ``vault_code`` : la note ``vault_code`` ; ``vault_store`` : une entrée rangée, sa valeur tirée par le serveur (un
  nom qu'elle a déjà : refusé ; sans catégorie dite : les siennes, rien de rangé), dont elle se sert au moins sur
  accord, où que ce soit (ADR 0399) ; ``vault_rotate`` : une entrée à elle renouvelée, l'ancienne valeur en version ;
- **aucune valeur** (ni le mot de passe, ni les notes, ni la graine 2FA, ni un champ scellé, ni ce que le serveur a
  tiré) n'est dans le journal, dans ce que ses outils lui ont rendu, dans ses prompts, dans une carte d'accord, ni
  dans ses paramètres.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from cryptography.fernet import Fernet

from mika.adapters.vault import VaultStore
from mika.app import composition
from mika.app.mindport import KernelPort
from mika.app.settings import SecretBox
from mika.contracts import runtime as rt
from mika.contracts import vault as vault_c
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience
from mika.kernel.registry import ArbitrationPolicy
from mika.ports.llm import LLMRequest, LLMResponse, ToolCall
from mika.ports.vault import (
    ALONE,
    ASK,
    ASKED,
    CARD_GIVEN,
    EDIT,
    INVISIBLE,
    KNOWS,
    LINK_APP,
    PASSED,
    REFUSED,
    USE,
    VIA_WEB,
    WAITING,
    Act,
    EntryDraft,
    ExtraDraft,
)
from mika.runtime.effects import with_content
from mika.runtime.operations import perform
from mika.runtime.tool_offer import offer
from mika.sim.clock import SimClock, run_virtual
from mika.vocab.episodes import Kind
from mika.vocab.privacy import ChannelTrust
from mika.vocab.rights import Rights
from tests.fixtures import backend
from tests.fixtures.mika import AFTERNOON, befriend, boot, build, connect, said

LEA, JULIEN, MARC = "user_2", "user_3", "user_4"
VAULT_TOOLS = {"vault_search", "vault_pass", "vault_code", "vault_store", "vault_rotate"}
#: ce qu'on cherchera partout où une valeur n'a rien à faire
MARK = "s3cr3t-du-coffre"
SEED = "JBSWY3DPEHPK3PXP"


class Script:
    """Un modèle scripté : à tel message, tel appel d'outil (une fois), puis une réponse."""

    def __init__(self) -> None:
        self.calls: dict[str, tuple[str, dict[str, Any]]] = {}

    def __call__(self, req: LLMRequest) -> LLMResponse:
        if req.role == "initiative":
            return LLMResponse("Léa m'a demandé de te faire passer ça. [EMOTION:happy:0.3]")
        if req.role != "reply":
            return LLMResponse("{}")
        asked = next((m.content for m in reversed(req.messages) if m.role == "user"), "")
        if not any(m.role == "tool" for m in req.messages):
            for trigger, (tool, args) in self.calls.items():
                if trigger in asked:
                    return LLMResponse("", tool_calls=(ToolCall("t1", tool, args),), stop="tool_use")
        return LLMResponse("Voilà. [EMOTION:happy:0.3]")


class World:
    def __init__(self, kernel, llm, script, store, deliveries) -> None:
        self.kernel, self.llm, self.script, self.store, self.deliveries = kernel, llm, script, store, deliveries
        self.port = KernelPort(kernel)


def live(tmp_path, scenario, *, rights: Rights | None = None, arbitration: ArbitrationPolicy | None = None):
    clock = SimClock(AFTERNOON)
    store = VaultStore(backend.target(tmp_path, "vault"), SecretBox(Fernet.generate_key()), now=clock.now)
    script = Script()
    kernel, clock, llm, deliveries = build(tmp_path, script, clock=clock,
                                           arbitration=arbitration or ArbitrationPolicy(),
                                           ports={"vault": store}, access_tables=lambda: rights or Rights())

    async def main():
        await boot(kernel)
        try:
            await connect(kernel, "user_1", "Adrien", operator=True)
            await connect(kernel, LEA, "Léa")
            await connect(kernel, JULIEN, "Julien")
            await connect(kernel, MARC, "Marc")
            await befriend(kernel, MARC, "acquaintance")
            return await scenario(World(kernel, llm, script, store, deliveries))
        finally:
            await kernel.stop()

    try:
        return run_virtual(clock, main)
    finally:
        store.close()


def seed(store) -> dict[str, Any]:
    """Le coffre de Léa : une maison qu'elle connaît (le Wi-Fi, GitHub et son code 2FA), ses papiers invisibles."""
    me = Act(LEA, VIA_WEB)
    home = store.add_category(LEA, "Maison", level=KNOWS)
    papers = store.add_category(LEA, "Banque et papiers", level=INVISIBLE)
    wifi = store.create(LEA, EntryDraft(name="Wi-Fi maison", key="wifi", login="maison-5G", secret=f"{MARK}-wifi",
                                        category=home.id, notes=f"{MARK}-notes",
                                        fields=(ExtraDraft("Code de la box", f"{MARK}-pin", True),)), me)
    github = store.create(LEA, EntryDraft(name="GitHub", key="github", login="lea@example.test",
                                          secret=f"{MARK}-github", sites=("github.com",), totp=SEED,
                                          category=home.id, level=ALONE), me)
    bank = store.create(LEA, EntryDraft(name="Banque Populaire", key="banque", login="0042",
                                        secret=f"{MARK}-banque", category=papers.id), me)
    store.link(github.id, LINK_APP, "sauvegarde-depots", me)
    return {"home": home, "wifi": wifi, "github": github, "bank": bank}


async def ask(w: World, who: str, text: str, **kw):
    perceived = await w.kernel.perceive(said(who, text, **kw))
    report = await perceived.reply
    await w.kernel.traces.flush()
    return report


def replies(llm) -> list[LLMRequest]:
    return [r for r in llm.calls if r.role == "reply"]


def tool_said(llm) -> str:
    return next(m.content for m in reversed(replies(llm)[-1].messages) if m.role == "tool")


def tools_read(llm) -> str:
    """Tout ce que ses outils lui ont rendu, sur toute la scène."""
    return "\n".join(str(m.content) for r in replies(llm) for m in r.messages if m.role == "tool")


def everything(kernel) -> str:
    """Tout le journal, ses contenus lus."""
    mind = kernel.mind
    return "\n".join(with_content(mind, mind.decode(e)).data.model_dump_json() for e in mind.store.read())


def pending(kernel) -> dict[int, dict[str, Any]]:
    effects = kernel.mind.frame().state("runtime").effects
    return {p.proposal: json.loads(effects[p.proposal].args_json) for p in kernel.mind.frame().get(rt.PENDING_EFFECTS)}


def last_attachments(w: World, who: str) -> tuple[str, ...]:
    return next(d.attachments for d in reversed(w.deliveries.items) if d.target == who and d.text)


def test_her_tools_are_offered_face_to_face_never_to_a_stranger_or_a_room(tmp_path):
    async def scenario(w: World):
        seed(w.store)
        await ask(w, LEA, "salut !")
        offered = {t.name for t in replies(w.llm)[-1].tools}
        frame, reg = w.kernel.mind.frame(), w.kernel.mind.registry
        policy = composition.policies()[Kind.REPLY]
        stranger = Audience(persons=("web_9",), channel="web", public=False, trust=ChannelTrust.ACCOUNT.value)
        room = Audience(persons=(LEA, JULIEN), channel="web", room="salon", public=True,
                        trust=ChannelTrust.AUTHENTICATED.value, person=LEA)
        others = [set(offer(reg.tools, policy, Kind.REPLY, aud, frame=frame, rights=Rights(), ports=w.kernel.ports))
                  for aud in (stranger, room)]
        return offered, others

    offered, (stranger, room) = live(tmp_path, scenario)
    assert VAULT_TOOLS <= offered
    assert not VAULT_TOOLS & stranger and not VAULT_TOOLS & room


def test_search_says_what_she_may_know_never_a_value_nor_an_invisible_entry(tmp_path):
    async def scenario(w: World):
        seed(w.store)
        w.script.calls["coffre"] = ("vault_search", {})
        await ask(w, LEA, "qu'est-ce que tu as dans mon coffre ?")
        mine = tool_said(w.llm)
        w.script.calls = {"cherche": ("vault_search", {"text": "github"})}
        await ask(w, LEA, "cherche github")
        return mine, tool_said(w.llm)

    mine, found = live(tmp_path, scenario)
    assert "« Wi-Fi maison » (clé wifi)" in mine and "maison-5G" in mine and "« GitHub » (clé github)" in mine
    assert "github.com" in mine and "sauvegarde-depots" in mine and "code 2FA est rangé" in mine
    assert "Banque" not in mine and "0042" not in mine  # « Invisible » : elle ignore qu'elle existe
    assert "tu t'en sers seule" in mine and "tu la connais" in mine
    assert MARK not in mine and SEED not in mine
    assert "GitHub" in found and "Wi-Fi" not in found


def test_passing_to_the_one_in_front_is_at_once_with_its_note(tmp_path):
    async def scenario(w: World):
        made = seed(w.store)
        w.script.calls["wifi"] = ("vault_pass", {"entry": "wifi"})
        await ask(w, LEA, "c'est quoi le mot de passe du wifi ?")
        said_then = tool_said(w.llm)
        refs = last_attachments(w, LEA)
        notes = w.port.notes(list(refs))
        history = w.store.history(made["wifi"].id)
        passed = [e for e in w.kernel.mind.store.read() if w.kernel.mind.decode(e).type.name == "vault.passed"]
        return made, said_then, refs, notes, history, passed, pending(w.kernel)

    made, said_then, refs, notes, history, passed, waiting = live(tmp_path, scenario)
    assert "C'est passé" in said_then and MARK not in said_then and waiting == {}
    (ref,) = refs
    assert vault_c.note_of(ref) is not None and ref.startswith("vault:")
    (note,) = notes
    assert note.kind == vault_c.NOTE_PASS and note.text == "Wi-Fi maison" and note.ref == f"e{made['wifi'].id}"
    assert len(passed) == 1
    assert history[0].action == PASSED and history[0].who == "elle" and history[0].detail == LEA


def test_passing_to_someone_who_has_it_is_nothing_to_do(tmp_path):
    async def scenario(w: World):
        made = seed(w.store)
        w.store.share(LEA, JULIEN, USE, Act(LEA, VIA_WEB), entry=made["wifi"].id)
        w.script.calls["Julien"] = ("vault_pass", {"entry": "wifi", "to": "Julien"})
        await ask(w, LEA, "passe le wifi à Julien")
        first = tool_said(w.llm)
        # Julien, qui l'a en partage, le demande lui-même : tout de suite
        w.script.calls = {"wifi": ("vault_pass", {"entry": "Wi-Fi maison"})}
        await ask(w, JULIEN, "tu me passes le wifi de Léa ?")
        return first, tool_said(w.llm), w.port.notes(list(last_attachments(w, JULIEN))), pending(w.kernel)

    first, his, notes, waiting = live(tmp_path, scenario)
    assert "Julien a déjà « Wi-Fi maison »" in first and waiting == {}
    assert "C'est passé" in his and [n.text for n in notes] == ["Wi-Fi maison"]


async def asked_for_marc(w: World) -> tuple[dict[str, Any], int, list[dict[str, Any]]]:
    """Léa demande de passer le Wi-Fi à Marc, qui ne l'a pas : la carte d'accord est dans son chat."""
    made = seed(w.store)
    w.script.calls["Marc"] = ("vault_pass", {"entry": "wifi", "to": "Marc"})
    await ask(w, LEA, "passe le wifi à Marc, il vient ce soir")
    (proposal,) = pending(w.kernel)
    return made, proposal, await w.port.approval_cards(LEA)


def test_passing_to_someone_without_it_asks_the_owner_and_a_refusal_passes_nothing(tmp_path):
    async def scenario(w: World):
        made, proposal, cards = await asked_for_marc(w)
        said_then = tool_said(w.llm)
        status = await w.port.decide_card(LEA, proposal, False, "")
        await asyncio.sleep(1)
        return made, said_then, cards, status, w.store.cards(), w.store.history(made["wifi"].id), \
            w.kernel.mind.frame().get(vault_c.REQUEST(proposal))

    made, said_then, cards, status, given, history, request = live(tmp_path, scenario)
    assert "rien n'est encore parti" in said_then and "votre conversation" in said_then
    (card,) = cards
    assert card["capability"] == vault_c.PASS and "Mika voudrait faire passer « Wi-Fi maison »" in card["title"]
    assert "valable 24 h" in card["text"] and MARK not in card["text"] and card["expires_at"]
    assert status == "rejected" and given == [] and request == rt.REFUSED
    assert [(h.action, h.outcome) for h in history[:2]] == [(ASKED, REFUSED), (ASKED, WAITING)]


def test_accepting_gives_a_card_of_a_day_and_passes_it(tmp_path):
    async def scenario(w: World):
        made, proposal, cards = await asked_for_marc(w)
        status = await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        state = w.kernel.mind.frame().state(vault_c.OWNER)
        return made, status, w.store.cards(person=MARC), state.passes.get(proposal), w.kernel.mind.clock.now(), \
            w.store.history(made["wifi"].id)

    made, status, given, passed, now, history = live(tmp_path, scenario)
    assert status == "approved"
    (card,) = given
    assert card.entry == made["wifi"].id and card.person == MARC and card.actor == LEA
    assert 0 < card.expires - now <= 24 * 3600 * 1_000_000
    assert passed is not None and passed.card == card.id and passed.granted and passed.person == MARC
    assert passed.expires == card.expires
    assert {h.action for h in history} >= {CARD_GIVEN, PASSED}


def test_sharing_for_good_shares_then_passes_as_to_someone_who_has_it(tmp_path):
    async def scenario(w: World):
        made, proposal, cards = await asked_for_marc(w)
        # seul qui décide le fait : pas Julien, pas l'opérateur à sa place
        stolen = await perform(w.kernel, "vault.partager_durablement",
                               form({"level": USE}, {"proposal": str(proposal)}), by=JULIEN)
        operator = await perform(w.kernel, "vault.partager_durablement",
                                 form({"level": USE}, {"proposal": str(proposal)}), by="user_1")
        done = await perform(w.kernel, "vault.partager_durablement",
                             form({"level": USE}, {"proposal": str(proposal), "seen": cards[0]["digest"]}), by=LEA)
        await asyncio.sleep(1)
        state = w.kernel.mind.frame().state(vault_c.OWNER)
        return made, stolen, operator, done, w.store.shared_level(made["wifi"].id, MARC), w.store.cards(), \
            state.passes.get(proposal)

    made, stolen, operator, done, shared, given, passed = live(tmp_path, scenario)
    assert not stolen.ok and not operator.ok and done.ok
    assert shared == USE and given == []  # un partage, pas une carte de 24 h
    assert passed is not None and passed.card == 0 and not passed.granted and passed.person == MARC


def test_its_card_shares_for_good_when_its_owner_chooses_it(tmp_path):
    """« Partager durablement » depuis la carte du chat (``KernelPort.choose_card``, la trame ``approval`` avec
    ``decision: "share"``) : seulement pour une demande ``vault.pass``, seulement par qui la décide, sur ce qu'elle a
    lu."""
    async def scenario(w: World):
        made, proposal, cards = await asked_for_marc(w)
        digest = cards[0]["digest"]
        wrong = await w.port.choose_card(JULIEN, proposal, "share", digest)
        unknown = await w.port.choose_card(LEA, proposal, "partout", digest)
        blind = await w.port.choose_card(LEA, proposal, "share", "")
        stale = await w.port.choose_card(LEA, proposal, "share", "0" * 32)
        done = await w.port.choose_card(LEA, proposal, "share", digest)
        again = await w.port.choose_card(LEA, proposal, "share", digest)
        await asyncio.sleep(1)
        return made, cards, (wrong, unknown, blind, stale, done, again), \
            w.store.shared_level(made["wifi"].id, MARC), w.store.cards(), \
            w.kernel.mind.frame().get(vault_c.REQUEST(proposal))

    made, cards, said, shared, given, request = live(tmp_path, scenario)
    assert cards[0]["choices"] == ["share"]
    assert said == ("forbidden", "invalid", "changed", "changed", "approved", "unknown")
    assert shared == USE and given == [] and request == rt.ANSWERED


def test_nothing_passes_to_someone_without_an_account(tmp_path):
    """M4 (relecture du lot G) : une entrée ne passe qu'entre personnes qui ont un compte (ADR 0329) — à une adresse
    connue sans compte (un contact de messagerie), elle le dit, rien n'est demandé ; une demande écrite quand même ne
    donne ni carte ni partage."""
    from tests.fixtures.mika import connect as join

    async def scenario(w: World):
        made = seed(w.store)
        await join(w.kernel, "tg_9", "Zoé", authenticated=False)
        w.script.calls["Zoé"] = ("vault_pass", {"entry": "wifi", "to": "tg_9"})
        await ask(w, LEA, "passe le wifi à Zoé")
        said_then, asked = tool_said(w.llm), pending(w.kernel)
        # des demandes écrites au journal quand même (comme d'anciennes) : rien ne part
        async def proposed() -> dict[str, Any]:
            payload = {"entry": made["wifi"].id, "owner": LEA, "person": "tg_9", "code": False,
                       "approval": "conversation", rt.DECIDER: LEA,
                       rt.EXPIRES: w.kernel.mind.clock.now() + 3_600_000_000}
            payload["_apercu"] = rt.call_digest(payload, vault_c.PINNED[vault_c.PASS])
            commit = await w.kernel.mind.append([rt.EFFECT_PROPOSED.draft(
                capability=vault_c.PASS, owner=vault_c.OWNER, args_json=json.dumps(payload), summary=Content.of("x"),
                approval=True, context=f"coffre:{made['wifi'].id}", about=(LEA,))], emitter=rt.OWNER,
                correlation="t", origin=Origin.EXTERNAL)
            return next(c for c in await w.port.approval_cards(LEA) if c["id"] == commit.seqs[-1])

        card = await proposed()
        accepted = await w.port.decide_card(LEA, card["id"], True, card["digest"])
        other = await proposed()
        shared = await perform(w.kernel, "vault.partager_durablement",
                               form({"level": USE}, {"proposal": str(other["id"]), "seen": other["digest"]}), by=LEA)
        await asyncio.sleep(1)
        return said_then, asked, accepted, shared, w.store.cards(), w.store.shared_level(made["wifi"].id, "tg_9"), \
            w.kernel.mind.frame().get(vault_c.REQUEST(card["id"]))

    said_then, asked, accepted, shared, given, level, request = live(tmp_path, scenario)
    assert "n'a pas de compte" in said_then and asked == {}
    assert not shared.ok and "compte" in shared.message
    assert given == [] and level == "" and request == rt.FAILED and accepted == "approved"


#: ses initiatives se déclenchent en quelques secondes
FAST = ArbitrationPolicy(thresholds={Kind.INITIATIVE: 9.0}, max_rates={Kind.INITIATIVE: 1.0})


def prompt_of(req: LLMRequest) -> str:
    return "\n".join([req.system_stable, req.system_volatile, *(str(m.content) for m in req.messages)])


def test_a_card_granted_she_writes_herself_to_whom_it_goes_and_her_words_carry_it(tmp_path):
    """I7, sa décision du 2026-12-02 : Léa accepte « Faire passer · 24 h » vers Marc — la carte est créée, et Mika écrit
    elle-même à Marc (une initiative due, que l'arbitre juge) ; sa parole porte la note ``vault`` de la carte (``c<n>``,
    le nom de l'entrée). Elle la compose : la consigne dit pourquoi, la section le nom ; jamais une valeur. Dite, plus
    rien."""
    async def scenario(w: World):
        _made, proposal, cards = await asked_for_marc(w)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(3 * 60)
        said = [d for d in w.deliveries.items if d.target == MARC and d.text]
        notes = w.port.notes(list(said[-1].attachments)) if said else []
        prompts = [r for r in w.llm.calls if r.role == "initiative"]
        passed = w.kernel.mind.frame().state(vault_c.OWNER).passes[proposal]
        await asyncio.sleep(20 * 60)
        again = [d for d in w.deliveries.items if d.target == MARC and d.text]
        return said, notes, prompts, passed, again, w.store.cards(person=MARC)

    said, notes, prompts, passed, again, cards = live(tmp_path, scenario, arbitration=FAST)
    assert said and len(again) == len(said) == 1, "une fois"
    (card,) = cards
    assert [(n.kind, n.text, n.ref) for n in notes] == [("vault", "Wi-Fi maison", f"c{card.id}")]
    prompt = prompt_of(prompts[-1])
    assert "CE QUE TU AS À FAIRE PASSER" in prompt and "« Wi-Fi maison », de la part de Léa" in prompt
    assert "a accepté que tu fasses passer" in prompt and MARK not in prompt
    assert passed.owed and passed.told


def test_a_card_that_expires_before_she_speaks_drops_her_initiative(tmp_path):
    """Si la carte échoit avant qu'elle ait parlé, l'initiative tombe : plus proposée, et celle qui serait en route est
    arrêtée par sa garde."""
    from dataclasses import replace

    from mika.plugins.vault import initiative

    async def scenario(w: World):
        _made, proposal, cards = await asked_for_marc(w)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        frame = w.kernel.mind.frame()
        s = frame.state(vault_c.OWNER)
        p = s.passes[proposal]
        before = initiative._owed(s, frame)
        late = replace(s, passes=s.passes.set(proposal, replace(p, expires=frame.now - 1)))
        guard = before[0].guards[0] if before else None
        return before, initiative._owed(late, frame), p, guard, frame

    before, after, p, guard, frame = live(tmp_path, scenario)
    assert [c.reason for c in before] == [vault_c.CARD_REASON] and after == []
    assert before[0].args["attach"] == (vault_c.note_ref(vault_c.NOTE_PASS, p.key),)
    assert p.expires > frame.now


def test_an_undecided_request_expires(tmp_path):
    async def scenario(w: World):
        made, proposal, _cards = await asked_for_marc(w)
        await asyncio.sleep(2 * 3600 + 120)
        return w.kernel.mind.frame().get(vault_c.REQUEST(proposal)), w.store.cards(), \
            await w.port.approval_cards(LEA), w.store.history(made["wifi"].id)

    request, given, cards, history = live(tmp_path, scenario)
    assert request == rt.EXPIRED and given == [] and cards == []
    assert history[0].action == ASKED and history[0].outcome == REFUSED and history[0].detail == rt.EXPIRER


def test_the_code_of_the_moment_is_its_own_note(tmp_path):
    async def scenario(w: World):
        made = seed(w.store)
        w.script.calls["code"] = ("vault_code", {"entry": "github"})
        await ask(w, LEA, "le code github stp")
        said_then = tool_said(w.llm)
        notes = w.port.notes(list(last_attachments(w, LEA)))
        w.script.calls = {"code": ("vault_code", {"entry": "wifi"})}
        await ask(w, LEA, "et le code du wifi")
        return made, said_then, notes, tool_said(w.llm)

    made, said_then, notes, none = live(tmp_path, scenario)
    assert "code 2FA de « GitHub »" in said_then and SEED not in said_then
    (note,) = notes
    assert note.kind == vault_c.NOTE_CODE and note.text == "GitHub" and note.ref == f"e{made['github'].id}"
    assert "pas de code 2FA" in none


def test_storing_ranges_an_entry_whose_value_the_server_draws(tmp_path):
    async def scenario(w: World):
        made = seed(w.store)
        w.script.calls["range"] = ("vault_store", {"name": "Wi-Fi invités", "login": "maison-invites",
                                                   "category": "maison", "passphrase": True, "words": 4})
        await ask(w, LEA, "génère un mot de passe pour le wifi invités et range-le")
        said_then = tool_said(w.llm)
        stored = w.store.by_key(LEA, "wi-fi-invites")
        value = w.store.unseal(stored.id, Act(LEA, VIA_WEB)) if stored is not None else ""
        notes = w.port.notes(list(last_attachments(w, LEA)))
        return made, said_then, stored, value, notes, everything(w.kernel), tools_read(w.llm)

    made, said_then, stored, value, notes, journal, read = live(tmp_path, scenario)
    assert stored is not None and stored.category == made["home"].id and stored.level == ASK
    assert value.count("-") >= 3 and len(value) > 12
    assert "C'est rangé" in said_then and "wi-fi-invites" in said_then and "sur son accord" in said_then
    assert [(n.kind, n.text, n.ref) for n in notes] == [(vault_c.NOTE_PASS, "Wi-Fi invités", f"e{stored.id}")]
    assert value not in journal and value not in read


def test_what_she_stores_she_can_use_on_approval_wherever_it_goes(tmp_path):
    """« Reset mon mot de passe et range-le » : pour le poser là où il sert, elle doit pouvoir se servir de l'entrée
    qu'elle vient de ranger (ADR 0399) — hors catégorie, dans une catégorie « Le connaît » ou « Invisible ». Une
    catégorie qui lui en laisse autant ou plus donne le sien, et le reste d'une catégorie invisible le reste."""
    async def scenario(w: World):
        made = seed(w.store)
        w.store.add_category(LEA, "Serveurs maison", level=ASK)
        w.store.add_category(LEA, "Jeux", level=ALONE)
        out = {}
        for n, place in enumerate(("Maison", "Banque et papiers", "Serveurs maison", "Jeux", "hors catégorie")):
            w.script.calls = {f"entrée {n}": ("vault_store", {"name": f"Site {n}", "category": place})}
            await ask(w, LEA, f"range l'entrée {n}")
            entry = w.store.by_key(LEA, f"site-{n}")
            out[place] = (entry.level, bool(entry.category), tool_said(w.llm))
        w.script.calls = {"coffre": ("vault_search", {})}
        await ask(w, LEA, "montre mon coffre")
        return made, out, tool_said(w.llm), w.store.entry(made["bank"].id).level

    _made, out, seen, bank = live(tmp_path, scenario)
    assert {place: got[:2] for place, got in out.items()} == {
        "Maison": (ASK, True), "Banque et papiers": (ASK, True), "Serveurs maison": (None, True), "Jeux": (None, True),
        "hors catégorie": (ASK, False)}
    for place, (_level, _filed, words) in out.items():
        assert ("tu t'en sers seule" if place == "Jeux" else "tu t'en sers sur son accord") in words, place
    assert "Site 1" in seen and "Banque Populaire" not in seen and bank is None


def test_without_a_category_she_is_told_the_ones_there_are_and_nothing_is_stored(tmp_path):
    """Une entrée ne finit pas hors catégorie faute d'avoir su (ADR 0399) : sans catégorie dite, ou d'un nom inconnu,
    celles du coffre lui sont rendues ; un coffre qui n'en a pas range sans rien demander."""
    async def scenario(w: World):
        seed(w.store)
        before = len(w.store.entries(LEA))
        w.script.calls = {"range": ("vault_store", {"name": "Agent commercial"})}
        await ask(w, LEA, "range un mot de passe pour mon agent commercial")
        silent, after = tool_said(w.llm), len(w.store.entries(LEA))
        w.script.calls = {"range": ("vault_store", {"name": "Agent commercial"})}
        await ask(w, JULIEN, "range un mot de passe pour mon agent commercial")
        return silent, before, after, w.store.by_key(JULIEN, "agent-commercial")

    silent, before, after, bare = live(tmp_path, scenario)
    assert "« Maison », « Banque et papiers »" in silent and "« hors catégorie »" in silent and before == after
    assert bare is not None and bare.category == 0 and bare.level == ASK


def test_renewing_draws_a_new_value_keeps_the_old_one_and_a_name_she_has_is_not_stored_twice(tmp_path):
    """« Change le mot de passe du wifi » : le serveur tire la valeur neuve, l'ancienne reste en version (on peut la
    reprendre), la carte part avec sa parole et elle ne voit aucune des deux. Ranger un nom qu'elle a déjà : refusé,
    rien de rangé. Le coffre d'un autre, même partagé « modifier », ne se renouvelle pas ici."""
    async def scenario(w: World):
        made, me = seed(w.store), Act(LEA, VIA_WEB)
        netflix = w.store.create(JULIEN, EntryDraft(name="Netflix", key="netflix", secret=f"{MARK}-netflix",
                                                    level=KNOWS), Act(JULIEN, VIA_WEB))
        w.store.share(JULIEN, LEA, EDIT, Act(JULIEN, VIA_WEB), entry=netflix.id)
        w.script.calls = {"range": ("vault_store", {"name": "wi-fi Maison"})}
        await ask(w, LEA, "range un mot de passe neuf pour le wi-fi maison")
        twice, entries = tool_said(w.llm), len(w.store.entries(LEA))
        w.script.calls = {"Netflix": ("vault_rotate", {"entry": "netflix"})}
        await ask(w, LEA, "renouvelle le Netflix")
        theirs = tool_said(w.llm)
        w.script.calls = {"wifi": ("vault_rotate", {"entry": "wifi", "passphrase": True, "words": 4})}
        await ask(w, LEA, "renouvelle le mot de passe du wifi")
        said_then = tool_said(w.llm)
        notes = w.port.notes(list(last_attachments(w, LEA)))
        value = w.store.unseal(made["wifi"].id, me)
        (old,) = w.store.versions(made["wifi"].id)
        back = w.store.unseal(w.store.restore(made["wifi"].id, old.id, me).id, me)
        kept = w.store.unseal(netflix.id, Act(JULIEN, VIA_WEB))
        return (made, twice, entries, theirs, said_then, notes, value, back, kept, everything(w.kernel),
                tools_read(w.llm))

    made, twice, entries, theirs, said_then, notes, value, back, kept, journal, read = live(tmp_path, scenario)
    assert "déjà « Wi-Fi maison » (clé wifi)" in twice and "vault_rotate" in twice and entries == 3
    assert "à Julien" in theirs and kept == f"{MARK}-netflix"
    assert "C'est renouvelé" in said_then and "pas t'en servir" in said_then  # et le niveau de son choix ne bouge pas
    assert [(n.kind, n.text, n.ref) for n in notes] == [(vault_c.NOTE_PASS, "Wi-Fi maison", f"e{made['wifi'].id}")]
    assert value.count("-") >= 3 and MARK not in value and back == f"{MARK}-wifi"
    assert value not in journal and value not in read and MARK not in journal and MARK not in read


def test_no_value_ever_reaches_the_journal_her_tools_or_her_params(tmp_path):
    async def scenario(w: World):
        seed(w.store)
        w.script.calls = {"Marc": ("vault_pass", {"entry": "wifi", "to": "Marc"}),
                          "coffre": ("vault_search", {}), "wifi": ("vault_pass", {"entry": "wifi"}),
                          "code": ("vault_code", {"entry": "github"})}
        for text in ("montre mon coffre", "le wifi stp", "le code github", "passe le wifi à Marc"):
            await ask(w, LEA, text)
        (proposal,) = pending(w.kernel)
        cards = await w.port.approval_cards(LEA)
        await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        params = json.dumps(w.kernel.mind.frame().env.params_of(vault_c.OWNER, w.kernel.mind.root).model_dump())
        prompts = "\n".join("\n".join([r.system_stable, r.system_volatile, *(str(m.content) for m in r.messages)])
                            for r in w.llm.calls)
        return everything(w.kernel), tools_read(w.llm), params, json.dumps(cards, ensure_ascii=False), prompts

    journal, read, params, cards, prompts = live(tmp_path, scenario)
    assert '"granted":true' in journal and "Wi-Fi maison" in journal  # le journal garde la carte et le nom…
    for text in (journal, read, params, cards, prompts):
        assert MARK not in text and SEED not in text  # … jamais une valeur


def form(values: dict[str, str], fixed: dict[str, str] | None = None) -> dict[str, list[str]]:
    out = {"_champs": [k for k in values if not k.startswith("_")], **{k: [v] for k, v in values.items()}}
    if fixed:
        out["_fixes"] = list(fixed)
        out.update({k: [v] for k, v in fixed.items()})
    return out


def test_an_app_asks_for_an_entry_and_its_owner_decides_once_then_each_use(tmp_path):
    """Ce que la Forge demandera (lot C) : l'effet que rend le contrat, écrit au nom du runtime ; la carte va au
    propriétaire ; accepté, l'app figure sur l'entrée ; un usage « Sur ton accord » vers un hôte qui n'est pas un site
    de l'entrée est bloqué."""

    async def scenario(w: World):
        made = seed(w.store)
        github, frame = made["github"], w.kernel.mind.frame()
        decider = vault_c.decider_of(frame, LEA)
        until = w.kernel.mind.clock.now() + rt.CARD_TTL
        link = vault_c.link_request(entry=github.id, owner=LEA, name=github.name, app="releves", title="Relevés",
                                    decider=decider, expires=until)
        commit = await w.kernel.mind.append([link], emitter=rt.OWNER, correlation="forge:releves",
                                            origin=Origin.EXTERNAL)
        proposal = commit.seqs[-1]
        cards = await w.port.approval_cards(LEA)
        status = await w.port.decide_card(LEA, proposal, True, cards[0]["digest"])
        await asyncio.sleep(1)
        linked = [lk.name for lk in w.store.links(github.id)]
        uses = []
        for host in ("evil.example.test", "github.com"):
            use = vault_c.use_request(entry=github.id, owner=LEA, name=github.name, app="releves", title="Relevés",
                                      host=host, what=f"GET https://{host}/user", decider=decider, expires=until)
            commit = await w.kernel.mind.append([use], emitter=rt.OWNER, correlation="forge:releves",
                                                origin=Origin.EXTERNAL)
            uses.append(commit.seqs[-1])
        shown = {c["id"]: c for c in await w.port.approval_cards(LEA)}
        decided = await w.port.decide_card(LEA, uses[1], True, shown[uses[1]]["digest"])
        await asyncio.sleep(1)
        facts = [w.kernel.mind.frame().get(vault_c.REQUEST(n)) for n in (proposal, *uses)]
        return decider, cards, status, linked, shown, uses, decided, facts, w.store.history(github.id)

    decider, cards, status, linked, shown, uses, decided, facts, history = live(tmp_path, scenario)
    assert decider == LEA and len(cards) == 1 and cards[0]["capability"] == vault_c.LINK
    assert "L'app « Relevés » demande à se servir de « GitHub »" in cards[0]["title"]
    assert "S'en sert seule" in cards[0]["text"] and "github.com" in cards[0]["text"]
    assert status == "approved" and linked == ["sauvegarde-depots", "releves"]
    assert "n'est pas un site" in shown[uses[0]]["blocked"] and not shown[uses[1]]["blocked"]
    assert decided == "approved" and facts == [rt.ANSWERED, rt.WAITING, rt.ANSWERED]
    assert (history[0].action, history[0].outcome, history[0].host, history[0].via) == (ASKED, "ok", "github.com",
                                                                                        "app:releves")
