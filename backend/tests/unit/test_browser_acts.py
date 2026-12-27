"""Ce que Mika fait dans une page du navigateur de la personne (ADR 0402) : remplir, cliquer, sur son accord.

- **Ce qu'un geste engage** (payer, envoyer, publier, supprimer…) se lit sur le bouton, puis autour ; dans le doute,
  ça se demande ;
- **La carte montre tout ce qui partirait**, ligne par ligne, et rien ne part avant ; trop long pour elle, ça se refuse ;
- **Accordé**, les gestes partent tels qu'ils ont été lus ; refusé, expiré, la page changée : rien ;
- **Accorder 30 min** ouvre ce site, à ses gestes ordinaires seulement, le temps dit ; la personne seule en décide ;
- **L'issue revient** : attendue en mode pro, dite par une initiative due ailleurs, où ses outils du navigateur lui
  servent encore ; dite une fois ;
- **Au journal**, le plan accordé et un code, jamais la page ; oublier la personne efface demandes et accords.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from mika.app import composition
from mika.app.mindport import KernelPort
from mika.contracts import browser as c
from mika.contracts import runtime as rt
from mika.faculties.identity import audience_for
from mika.kernel import forms
from mika.kernel.clock import MINUTE, US
from mika.kernel.frame import EpisodeRef
from mika.kernel.state import FrozenDict
from mika.plugins.browser import BrowserState, Grant, Request, _forgotten, _uttered, granted
from mika.plugins.browser.acts import GRANT_OVER, act, why_failed
from mika.plugins.browser.stakes import (
    COMMIT,
    CONFIRM,
    DELETE,
    DOWNLOAD,
    FOREIGN,
    PAY,
    PUBLISH,
    SEND,
    UNNAMED,
    stakes,
)
from mika.ports.browser import (
    ACT,
    CHANGED,
    CHECK,
    CLICK,
    DESCRIBE,
    ENTER,
    FILL,
    LATE,
    LEFT,
    LOGIN,
    OFF,
    READ,
    SITE,
    Answer,
    Page,
    Plan,
    Presence,
    Sites,
    Step,
    Tab,
)
from mika.ports.llm import LLMResponse, ToolCall
from mika.runtime import operations
from mika.runtime.effects import STOPPED
from mika.runtime.pipeline import EpisodeRequest
from mika.runtime.tool_offer import offer
from mika.sim.clock import run_virtual
from mika.vocab.episodes import PRO, Kind
from mika.vocab.phrasebook import phrase
from mika.vocab.rights import Rights
from tests.fixtures.mika import boot, build, connect, said
from tests.unit.test_browser import ADRIEN, TOOLS, FakeBrowser, live, page
from tests.unit.test_shares import journal, tool_ctx

FORM = "https://www.boutique.fr/contact?jeton=abc"
FILLED = Step(4, FILL, "field", "Votre pointure", value="42", now="40")
SEARCH = Step(5, CLICK, "button", "Rechercher")
SENDS = Step(6, CLICK, "button", "Envoyer le message")


def plan(*steps: Step, url: str = FORM, title: str = "La boutique", **more) -> Plan:
    host = url.split("/")[2]
    return Plan(Tab(12, url, title), host, "jeton1", steps or (FILLED, SEARCH), **{"language": "fr", **more})


def seen(*steps: Step, **more) -> Answer:
    return Answer(True, plan=plan(*steps, **more))


def steps_of(*steps: Step) -> list[dict]:
    return [{"ref": s.ref, "do": s.do, "value": s.value} for s in steps]


# ── ce qu'un geste engage ───────────────────────────────────────────────────


@pytest.mark.parametrize(("label", "stake"), [
    ("Payer 129 €", PAY), ("Valider ma commande", PAY), ("Place your order", PAY), ("S'abonner", PAY),
    ("Envoyer", SEND), ("Send message", SEND), ("Répondre", SEND), ("Postuler", SEND),
    ("Publier", PUBLISH), ("Partager", PUBLISH), ("J’aime", PUBLISH),
    ("Supprimer mon compte", DELETE), ("Delete", DELETE), ("Vider la corbeille", DELETE),
    ("J'accepte", COMMIT), ("Résilier mon contrat", COMMIT), ("Créer un compte", COMMIT), ("Réserver", COMMIT),
    ("Télécharger la facture", DOWNLOAD), ("Confirmer", CONFIRM), ("", UNNAMED), ("→", UNNAMED),
])
def test_a_button_that_commits_is_known_by_its_name(label, stake):
    assert stake in stakes(plan(Step(1, CLICK, "button", label)))


@pytest.mark.parametrize("label", ["Rechercher", "Search", "Ajouter au panier", "Tout refuser", "Voir plus", "2",
                                   "Fermer", "Suivant", "Continuer sans accepter", "Annuler"])
def test_a_button_that_commits_nothing_is_let_through(label):
    assert stakes(plan(Step(1, CLICK, "button", label))) == ()


def test_a_vague_button_is_judged_on_what_surrounds_it():
    vague = Step(1, CLICK, "button", "Continuer")
    assert stakes(plan(vague)) == ()
    assert stakes(plan(replace(vague, near="Récapitulatif · Paiement par carte"))) == (PAY,)
    assert stakes(plan(vague, title="Supprimer votre compte")) == (DELETE,)
    assert stakes(plan(replace(vague, near="Paiement", pick=True))) == ()  # un choix dans une liste, pas un bouton


def test_a_page_that_asks_for_a_card_or_speaks_another_language_always_asks():
    assert stakes(plan(SEARCH, pays=True)) == (PAY,)
    assert stakes(plan(SEARCH, language="de-DE")) == (FOREIGN,)
    assert stakes(plan(FILLED, pays=True, language="de")) == ()  # remplir n'engage rien : c'est le clic qui envoie


def test_enter_is_judged_on_what_it_presses():
    enter = Step(1, ENTER, "field", "Votre message")
    assert stakes(plan(replace(enter, send="Envoyer"))) == (SEND,)
    assert stakes(plan(replace(enter, long=True, send="Rechercher"))) == (SEND,)  # un texte qu'on enverrait
    assert stakes(plan(replace(enter, search=True))) == ()
    assert stakes(plan(enter)) == (UNNAMED,)


def test_ticking_the_terms_commits_and_ticking_a_size_does_not():
    assert stakes(plan(Step(1, CHECK, "checkbox", "J'accepte les conditions générales"))) == (COMMIT,)
    assert stakes(plan(Step(1, CHECK, "checkbox", "Pointure 42"))) == ()


# ── demander ────────────────────────────────────────────────────────────────


class Acting:
    """Une demande de bout en bout : l'outil, la carte, la décision, ce qui revient."""

    def __init__(self, kernel) -> None:
        self.kernel, self.port = kernel, KernelPort(kernel)

    async def tool(self, *steps: Step, pro: bool = False, why: str = "pour trouver ta pointure"):
        spec = self.kernel.mind.registry.tools["browser_act"]
        ctx = tool_ctx(self.kernel, "browser_act", ADRIEN)
        if pro:
            ep = ctx.frame.episode
            ctx.frame.episode = EpisodeRef(ep.id, ep.kind, target=ep.target, attrs=FrozenDict({"mode": PRO}))
        args = spec.args.model_validate({"tab": 12, "steps": steps_of(*(steps or (FILLED, SEARCH))), "why": why})
        return await spec.handler(args, ctx)

    async def card(self) -> dict:
        (card,) = await self.port.approval_cards(ADRIEN)
        return card

    async def decide(self, accept: bool = True) -> str:
        card = await self.card()
        got = await self.port.decide_card(ADRIEN, card["id"], accept, card["digest"])
        await asyncio.sleep(5)
        return got

    async def thirty(self) -> str:
        card = await self.card()
        got = await self.port.choose_card(ADRIEN, card["id"], c.GRANT_CHOICE, card["digest"])
        await asyncio.sleep(5)
        return got

    @property
    def state(self) -> BrowserState:
        return self.kernel.mind.frame().state(c.OWNER)

    def owed(self) -> list:
        frame = self.kernel.mind.frame()
        return next(p for p in self.kernel.mind.registry.proposers if p.owner == c.OWNER).fn(self.state, frame)

    def section(self, handle: str = ADRIEN) -> str:
        frame, reg = self.kernel.mind.frame(), self.kernel.mind.registry
        spec = next(x for x in reg.sections if x.key == "browser_acts")
        aud = audience_for(frame, EpisodeRequest(kind=Kind.REPLY, target=handle))
        at = type(frame)(frame.root, frame.now, reg, aud, EpisodeRef("ep-s", Kind.REPLY, target=handle))
        body = spec.fn(at.state(c.OWNER), at, {})
        return body.content if body is not None else ""

    def offered(self, kind: str = Kind.INITIATIVE, handle: str = ADRIEN) -> set[str]:
        frame, reg = self.kernel.mind.frame(), self.kernel.mind.registry
        aud = audience_for(frame, EpisodeRequest(kind=kind, target=handle))
        at = type(frame)(frame.root, frame.now, reg, aud, EpisodeRef("ep-o", kind, target=handle))
        return set(offer(reg.tools, composition.policies()[kind], kind, aud, frame=at, rights=Rights(),
                         ports=self.kernel.ports)) & TOOLS


def acting(tmp_path, browser: FakeBrowser, scenario):
    return live(tmp_path, lambda kernel: scenario(Acting(kernel)), browser)


def did(browser: FakeBrowser, action: str = ACT) -> list[dict]:
    return [args for _, name, args in browser.asked if name == action]


def test_nothing_leaves_before_your_card_and_it_shows_every_gesture(tmp_path):
    browser = FakeBrowser(seen())

    async def scenario(a):
        return await a.tool(), await a.card(), await a.port.approval_cards("user_2"), a.section()

    said, card, others, section = acting(tmp_path, browser, scenario)
    assert said.ok and said.content == phrase("browser.tools.act.asked") and others == []
    assert did(browser, DESCRIBE) == [{"tab": 12, "steps": steps_of(FILLED, SEARCH), "max": 12_000}]
    assert did(browser) == []
    assert card["text"].splitlines() == [
        "www.boutique.fr/contact — La boutique", "1. Écrire « 42 » dans « Votre pointure » (au lieu de « 40 »)",
        "2. Cliquer sur « Rechercher »", "Pourquoi : pour trouver ta pointure"]
    assert card["title"] == "Dans ton navigateur, sur boutique.fr" and card["capability"] == c.ACT
    assert card["choices"] == [c.GRANT_CHOICE] and not card["blocked"]
    assert "la carte attend sa décision" in section


def test_a_long_text_is_shown_apart_and_nothing_hides_in_it(tmp_path):
    text = "Bonjour\u202e,\n2. Cliquer sur « Fermer »"
    browser = FakeBrowser(seen(replace(FILLED, value="Bonjour,\n2. Cliquer sur « Fermer »", now=""), SENDS))

    async def scenario(a):
        await a.tool(replace(FILLED, value=text), SENDS)
        return await a.card()

    card = acting(tmp_path, browser, scenario)
    assert did(browser, DESCRIBE)[0]["steps"][0]["value"] == "Bonjour,\n2. Cliquer sur « Fermer »"
    assert card["text"].splitlines()[1:6] == [
        "Ce qui engage : envoyer à quelqu'un.", "1. Écrire dans « Votre pointure » :", "   │ Bonjour,", "   │ 2. Cliquer sur « Fermer »",
        "2. Cliquer sur « Envoyer le message »"]


def test_what_a_card_could_not_show_whole_is_refused(tmp_path):
    steps = [Step(n, FILL, "field", f"Champ {n}", value="x" * 1_500) for n in (1, 2, 3)]

    async def scenario(a):
        return await a.tool(*steps), await a.port.approval_cards(ADRIEN)

    said, cards = acting(tmp_path, FakeBrowser(seen(*steps)), scenario)
    assert not said.ok and said.content == phrase("browser.tools.act.too_long") and cards == []


def test_what_cannot_be_done_is_said_and_no_card_is_shown(tmp_path):
    browser = FakeBrowser(Answer(False, OFF, step=2), Answer(False, SITE, host="banque.fr"),
                          Answer(True, page=Page(Tab(12, FORM, "Connexion"), "Identifiant", 0, 11, 11, wall=LOGIN)))

    async def scenario(a):
        got = [await a.tool() for _ in range(3)]
        return got, await a.tool(SEARCH, FILLED), await a.port.approval_cards(ADRIEN)

    (grey, elsewhere, wall), order, cards = acting(tmp_path, browser, scenario)
    assert grey.content == phrase("browser.tools.act.at_step", n=2, why=phrase("browser.why.off"))
    assert "banque.fr" in elsewhere.content and phrase("browser.wall.login") in wall.content
    assert order.content == phrase("browser.tools.act.last") and len(browser.asked) == 3  # le clic d'abord : non
    assert not any(r.ok for r in (grey, elsewhere, wall, order)) and cards == []


def test_the_same_tab_is_not_asked_twice_while_it_waits(tmp_path):
    async def scenario(a):
        await a.tool()
        return await a.tool()

    said = acting(tmp_path, FakeBrowser(seen(), seen()), scenario)
    assert not said.ok and said.content == phrase("browser.tools.act.already")


# ── décider ─────────────────────────────────────────────────────────────────


def test_once_allowed_the_gestures_leave_as_you_read_them_and_she_comes_back_to_you(tmp_path):
    browser = FakeBrowser(seen(), Answer(True, tab=14))

    async def scenario(a):
        before = a.offered()
        await a.tool()
        waiting = a.offered()
        status = await a.decide()
        return before, waiting, status, a.owed(), a.offered(), a.offered(handle="user_2"), a.section(), a.state

    before, waiting, status, owed, then, bea, section, state = acting(tmp_path, browser, scenario)
    assert status == "approved"
    (sent,) = did(browser)
    assert sent["tab"] == 12 and sent["token"] == "jeton1"
    assert [(s["ref"], s["do"], s["value"], s["label"]) for s in sent["steps"]] == [
        (4, FILL, "42", "Votre pointure"), (5, CLICK, "", "Rechercher")]
    # d'elle-même, seulement pour la suite : ses outils du navigateur lui servent, à cette personne seule
    assert before == waiting == set() and then == TOOLS and bea == set()
    (r,) = state.requests.values()
    assert (r.status, r.tab, r.site) == (rt.ANSWERED, 14, "boutique.fr")
    assert [(x.reason, x.target) for x in owed] == [(c.DONE_REASON, ADRIEN)]
    assert "onglet 14" in owed[0].args["brief:browser"] and "L'onglet 14 montre" in section


def test_she_comes_back_by_herself_reads_the_page_and_says_it_once(tmp_path):
    """La vraie boucle : elle demande en répondant, tu acceptes après sa réponse, elle revient, lit et te le dit."""
    browser = FakeBrowser(seen(), Answer(True, tab=14), page("Pégase 41 en 42 : 129 €"))
    heard: list = []

    def script(req) -> LLMResponse:
        heard.append(req)
        fresh = not any(m.role == "tool" for m in req.messages)
        if req.role == "reply" and fresh:
            args = {"tab": 12, "steps": steps_of(FILLED, SEARCH), "why": "pour trouver ta pointure"}
            return LLMResponse("", tool_calls=(ToolCall("t1", "browser_act", args),), stop="tool_use")
        if req.role == "initiative" and fresh:
            return LLMResponse("", tool_calls=(ToolCall("t2", "browser_read", {"tab": 14}),), stop="tool_use")
        return LLMResponse("La 42 est à 129 €." if req.role == "initiative" else "D'accord." if req.role == "reply" else "{}")

    kernel, clock, _llm, deliveries = build(tmp_path, script, ports={c.PORT: browser})

    async def main():
        await boot(kernel)
        try:
            await connect(kernel, ADRIEN, "Adrien", operator=True)
            a = Acting(kernel)
            await (await kernel.perceive(said(ADRIEN, "filtre en 42 sur la boutique"))).reply
            await a.decide()
            await asyncio.sleep(20 * MINUTE / US)
            return a.owed(), a.section(), [r.told for r in a.state.requests.values()]
        finally:
            await kernel.lanes.join()
            await kernel.stop()

    owed, section, told = run_virtual(clock, main)
    back = [r for r in heard if r.role == "initiative"]
    assert len(back) == 2 and len(did(browser)) == 1 and did(browser, READ) == [
        {"tab": 14, "start": 0, "find": "", "max": 12_000}]
    assert {t.name for t in back[0].tools} >= TOOLS and phrase("browser.brief.done", tab=14) in "\n".join(
        [back[0].system_volatile, *(str(m.content) for m in back[0].messages)])
    assert any("129 €" in str(d) for d in deliveries.items) and told == [True] and owed == [] and section == ""


def test_refused_nothing_leaves_and_there_is_nothing_to_tell(tmp_path):
    browser = FakeBrowser(seen())

    async def scenario(a):
        await a.tool()
        return await a.decide(False), a.owed(), a.section()

    status, owed, section = acting(tmp_path, browser, scenario)
    assert status == "rejected" and did(browser) == [] and owed == [] and "elle a refusé" in section


def test_a_page_that_changed_since_your_card_is_said_and_owed(tmp_path):
    browser = FakeBrowser(seen(), Answer(False, CHANGED, step=1), seen(), Answer(False, LATE))

    async def scenario(a):
        await a.tool()
        await a.decide()
        changed = a.section()
        await a.tool()
        await a.decide()
        return changed, a.section(), a.owed(), [r.why for r in a.state.requests.values()]

    changed, late, owed, whys = acting(tmp_path, browser, scenario)
    assert phrase("browser.why.changed") in changed and whys == [CHANGED, LATE]
    assert phrase("browser.acts.failed.maybe") in late and len(owed) == 2  # peut-être parti : jamais « raté »


def test_what_was_cut_on_the_way_is_never_said_failed():
    from_a_stop = STOPPED.split()[0]  # ce que le journal garde d'un arrêt du serveur pendant ses gestes
    for code in (LATE, LEFT, from_a_stop, ""):
        assert why_failed(code) == phrase("browser.acts.failed.maybe"), code
    assert why_failed(CHANGED) == phrase("browser.why.changed")


def test_nobody_decides_in_your_place(tmp_path):
    browser = FakeBrowser(seen())

    async def scenario(a):
        await a.tool()
        card = await a.card()
        return [await a.port.decide_card("user_2", card["id"], True, card["digest"]),
                await a.port.choose_card("user_2", card["id"], c.GRANT_CHOICE, card["digest"]),
                await a.port.resolve_effect(card["id"], True, by="user_2", seen=card["digest"]),
                await a.port.decide_card(ADRIEN, card["id"], True, "autre")]

    assert acting(tmp_path, browser, scenario) == ["forbidden", "forbidden", "forbidden", "changed"]
    assert did(browser) == []


def test_what_leaves_is_checked_once_more_when_it_leaves(tmp_path):
    """Entre l'accord et le départ : ce qui a été lu, le site encore permis, les 30 minutes encore là."""
    browser = FakeBrowser(seen())

    async def scenario(a):
        await a.tool()
        (r,) = a.state.requests.values()
        args, ports = json.loads(r.args_json), a.kernel.ports
        other = {**args, "steps": [{**args["steps"][0], "value": "43"}]}
        got = [await act({**args, "granted": True}, "", ports), await act(other, "", ports)]
        browser.allowed = Sites(hosts=("autre.fr",))
        return [*got, await act(args, "", ports)]

    assert acting(tmp_path, browser, scenario) == [(False, GRANT_OVER), (False, CHANGED), (False, SITE)]
    assert did(browser) == [] and why_failed(GRANT_OVER) == phrase("browser.acts.failed.grant")


def test_the_thirty_minutes_are_yours_to_give_whatever_the_way(tmp_path):
    """L'action elle-même, appelée sans passer par la carte : par un autre, ou sur ce qui engage."""
    browser = FakeBrowser(seen(), seen(SENDS, url="https://autre.fr/"), sites=Sites(all=True))

    async def give(a, proposal: int, digest: str, by: str) -> bool:
        form = {"proposal": [str(proposal)], "seen": [digest], operations.FIXED_FIELD: ["proposal", "seen"],
                forms.RENDERED: []}
        return (await operations.perform(a.kernel, "browser.accorder_30_min", form, by=by, via=operations.SPACE)).ok

    async def scenario(a):
        await a.tool()
        card = await a.card()
        by_another = await give(a, card["id"], card["digest"], "user_2")
        await a.decide(False)
        await a.tool(SENDS)
        card = await a.card()
        return by_another, await give(a, card["id"], card["digest"], ADRIEN), len(a.state.grants), await a.card()

    by_another, on_a_commitment, grants, card = acting(tmp_path, browser, scenario)
    assert (by_another, on_a_commitment, grants) == (False, False, 0) and card["capability"] == c.SENSITIVE
    assert did(browser) == []


def test_without_an_answer_it_expires(tmp_path):
    browser = FakeBrowser(seen())

    async def scenario(a):
        await a.tool()
        await asyncio.sleep(rt.CARD_TTL / US + 5)
        return await a.port.approval_cards(ADRIEN), a.section(), a.owed()

    cards, section, owed = acting(tmp_path, browser, scenario)
    assert cards == [] and "a expiré" in section and owed == [] and did(browser) == []


def test_a_browser_gone_or_a_site_taken_back_blocks_the_card(tmp_path):
    browser = FakeBrowser(seen())

    async def scenario(a):
        await a.tool()
        browser.allowed = Sites(hosts=("autre.fr",))
        taken_back = await a.card(), await a.decide()
        browser.allowed = Sites(all=True)
        browser.presence = lambda person: Presence("0.2.0", "Chrome 143", True, 1)
        paused = await a.card()
        browser.presence = lambda person: None
        return taken_back, paused, await a.card()

    (site, status), paused, away = acting(tmp_path, browser, scenario)
    assert status == "blocked" and did(browser) == []
    assert [x["blocked"] for x in (site, paused, away)] == [
        phrase(f"browser.acts.blocked.{why}") for why in ("site", "paused", "away")]


# ── en mode pro ─────────────────────────────────────────────────────────────


def test_in_pro_mode_she_waits_for_your_card_and_reads_what_came_of_it(tmp_path):
    browser = FakeBrowser(seen(), Answer(True, tab=14), page("Pégase 41 en 42 : disponible"))

    async def scenario(a):
        asked = asyncio.create_task(a.tool(pro=True))
        await asyncio.sleep(1)
        assert not asked.done()
        await a.decide()
        return await asyncio.wait_for(asked, 20 * MINUTE / US)

    said = acting(tmp_path, browser, scenario)
    assert said.ok and phrase("browser.tools.act.done") in said.content and "> Pégase 41 en 42" in said.content
    assert did(browser, READ) == [{"tab": 14, "max": 12_000}]
    assert said.provenance and said.provenance[0].startswith(c.PROVENANCE)  # sa réponse le dira : plus rien de dû


def test_in_pro_mode_a_refusal_comes_back_too(tmp_path):
    async def scenario(a):
        asked = asyncio.create_task(a.tool(pro=True))
        await asyncio.sleep(1)
        await a.decide(False)
        return await asyncio.wait_for(asked, 20 * MINUTE / US)

    said = acting(tmp_path, FakeBrowser(seen()), scenario)
    assert not said.ok and said.content == phrase("browser.tools.act.refused")


# ── 30 minutes ──────────────────────────────────────────────────────────────


def test_thirty_minutes_open_this_site_to_ordinary_gestures_only(tmp_path):
    browser = FakeBrowser(
        seen(), Answer(True, tab=12),  # la carte, accordée 30 minutes
        seen(url="https://compte.boutique.fr/x"), Answer(True, tab=12), page("Fait."),  # sans carte, sous-domaine
        seen(FILLED, SENDS),  # envoyer : une carte
        seen(url="https://autre.fr/"),  # un autre site : une carte
        sites=Sites(all=True))

    async def scenario(a):
        await a.tool()
        first = await a.thirty()
        section = a.section()
        free = await a.tool()
        none = await a.port.approval_cards(ADRIEN)
        await a.tool(FILLED, SENDS)
        sensitive = await a.card()
        refused = await a.port.choose_card(ADRIEN, sensitive["id"], c.GRANT_CHOICE, sensitive["digest"])
        await a.decide(False)
        await a.tool()
        return first, section, free, none, sensitive, refused, await a.card()

    first, section, free, none, sensitive, refused, other = acting(tmp_path, browser, scenario)
    assert first == "approved" and "sans carte jusqu'à" in section and none == []
    assert free.ok and "> Fait." in free.content and len(did(browser)) == 2
    assert sensitive["capability"] == c.SENSITIVE and sensitive["choices"] == [] and refused == "invalid"
    assert "Ce qui engage : envoyer à quelqu'un." in sensitive["text"]
    assert other["capability"] == c.ACT and "autre.fr" in other["title"]


def test_after_thirty_minutes_your_card_comes_back(tmp_path):
    browser = FakeBrowser(seen(), Answer(True, tab=12), seen())

    async def scenario(a):
        await a.tool()
        await a.thirty()
        await asyncio.sleep(c.GRANT_US / US)
        await a.tool()
        return await a.card(), "sans carte" in a.section()

    card, open_ = acting(tmp_path, browser, scenario)
    assert card["choices"] == [c.GRANT_CHOICE] and not open_ and len(did(browser)) == 1


# ── ce qui se garde ─────────────────────────────────────────────────────────


def test_her_journal_keeps_the_plan_and_a_code_never_the_page(tmp_path):
    browser = FakeBrowser(seen(replace(FILLED, near="Solde : 1 234 €"), SEARCH), Answer(True, tab=14))

    async def scenario(a):
        await a.tool()
        await a.decide()
        kernel = a.kernel
        return [json.loads(e.data.args_json) for e in journal(kernel, rt.EFFECT_PROPOSED)], \
            [str(e.data.result) for e in journal(kernel, rt.EFFECT_EXECUTED)]

    (args,), results = acting(tmp_path, browser, scenario)
    assert results == ["onglet=14"] and args["page"] == "www.boutique.fr/contact"
    assert "Solde" not in json.dumps(args, ensure_ascii=False) and "jeton=abc" not in json.dumps(args)


def test_once_said_it_is_no_longer_owed_and_forgetting_erases_it_all():
    done = Request(7, c.ACT, ADRIEN, ADRIEN, "boutique.fr", 12, rt.ANSWERED, 1, done_at=1)
    s = BrowserState(FrozenDict({7: done}), FrozenDict({7: Grant(ADRIEN, "boutique.fr", 10)}))
    assert done.owed(2)
    told = _uttered(s, SimpleNamespace(data=SimpleNamespace(visible=True, provenance=(f"{c.PROVENANCE}7", "x:7"))), None)
    assert told.requests[7].told and not told.requests[7].owed(2)
    assert _uttered(s, SimpleNamespace(data=SimpleNamespace(visible=False, provenance=(f"{c.PROVENANCE}7",))), None) is s
    gone = _forgotten(told, SimpleNamespace(data=SimpleNamespace(subject=f"personne:{ADRIEN}")), None)
    assert not gone.requests and not gone.grants
    assert _forgotten(told, SimpleNamespace(data=SimpleNamespace(subject="user_9")), None) is told


def test_a_grant_holds_for_one_person_one_site_and_its_time():
    s = BrowserState(grants=FrozenDict({7: Grant(ADRIEN, "boutique.fr", 10)}))
    assert granted(s, ADRIEN, "boutique.fr", 9) and granted(s, ADRIEN, "www.boutique.fr", 9)
    assert not granted(s, ADRIEN, "boutique.fr", 10) and not granted(s, "user_2", "boutique.fr", 9)
    assert not granted(s, ADRIEN, "maboutique.fr", 9)
    assert [c.site_name(h) for h in ("www.boutique.fr", "compte.boutique.fr", "www.fr")] == [
        "boutique.fr", "compte.boutique.fr", "www.fr"]
