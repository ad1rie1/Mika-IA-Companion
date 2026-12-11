"""Ce qui revient chez quelqu'un (ADR 0377).

L'appel qui écrit la fiche d'une personne dit aussi ce qui revient chez elle, en citant ses notes par leur numéro.
Le code ne garde une tendance que si deux notes au moins, de deux jours différents, la portent ; la console la
montre avec les notes qui la fondent, tant qu'il en reste assez.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

from mika.app.handmade import Look
from mika.app.handmade.person import knowledge
from mika.contracts import memory as memory_c
from mika.contracts import social as social_c
from mika.faculties.social.profile import (
    RECURRING_MAX,
    RECURRING_WIDTH,
    XProfile,
    XTendance,
    parse,
    recurring,
)
from mika.kernel.clock import DAY, US
from mika.kernel.events import Content, Origin
from mika.ports.llm import LLMResponse, ToolCall
from tests.fixtures.mika import connect, said
from tests.unit.test_what_she_keeps import MONDAY, Script, events, run

FLAT = "Le lundi, Sam est souvent à plat."
#: trois lundis de suite, ce que Sam lui a dit (la première note de chaque lundi : il est à plat) ; le premier
#: lundi, deux mots sur ce qu'il écoute ; le dernier, assez de nouveau pour que sa fiche se relise
WEEKS = (("Sam m'a dit qu'il était crevé : son fils l'a réveillé à six heures",
          "Sam écoute du jazz en ce moment", "Sam a ressorti ses vieux disques de jazz"),
         ("Sam a écourté la soirée, trop fatigué pour parler de son jeu",),
         ("Sam m'a écrit qu'il n'avait plus de jus aujourd'hui", "Sam a un chat qui s'appelle Pixel",
          "Sam court le dimanche matin"))


def trend(text: str, *notes: int) -> XTendance:
    return XTendance(texte=text, notes=list(notes))


# ── La règle, pure ────────────────────────────────────────────────────────


def test_a_trend_stands_on_two_notes_from_two_days():
    """Deux notes de deux jours différents la portent : elle reste, avec les éléments de mémoire qui la montrent.
    Contre-exemples : une seule note ; deux notes du même jour ; des numéros qui ne désignent rien."""
    items = [(11, "Sam m'a dit qu'il était crevé", 0.5), (12, "Sam écoute du jazz", 0.4),
             (13, "Sam était encore à plat", 0.5), (14, "Sam a ressorti ses disques de jazz", 0.4)]
    days = [date(2026, 10, 5), date(2026, 10, 5), date(2026, 10, 12), date(2026, 10, 5)]
    assert recurring([trend(FLAT, 1, 3)], items, days) == [(FLAT, (11, 13))]
    assert recurring([trend(FLAT, 3, 1, 3)], items, days) == [(FLAT, (11, 13))]  # chaque note une fois
    assert recurring([trend(FLAT, 1)], items, days) == []
    assert recurring([trend("Sam écoute du jazz le soir.", 2, 4)], items, days) == []  # le même jour
    assert recurring([trend(FLAT, 0, 7, 3)], items, days) == []  # un seul numéro qui existe


def test_a_trend_invents_nothing_and_is_a_note_about_the_person():
    """Une tendance ne dit pas de sa situation ce que ses notes ne disent pas, ne s'adresse à personne, tient en une
    phrase, ne se dit qu'une fois ; quatre au plus."""
    items = [(n, text, 0.5) for n, text in enumerate(
        ("Sam m'a dit qu'il était crevé", "Sam était encore à plat", "Sam bosse tard le jeudi",
         "Sam a encore bossé tard hier soir"), 1)]
    days = [date(2026, 10, 5), date(2026, 10, 12), date(2026, 10, 8), date(2026, 10, 16)]
    assert recurring([trend("Sam est célibataire et sort peu.", 1, 2)], items, days) == []
    assert recurring([trend("Sam a la trentaine fatiguée.", 1, 2)], items, days) == []
    # ce que ses notes disent de son travail, à leur radical près, reste
    assert recurring([trend("Le jeudi, Sam bosse tard.", 3, 4)], items, days) == \
        [("Le jeudi, Sam bosse tard.", (3, 4))]
    assert recurring([trend("Tu devrais le laisser dormir le lundi.", 1, 2)], items, days) == []
    assert recurring([trend("x" * (RECURRING_WIDTH + 1), 1, 2)], items, days) == []
    assert recurring([trend(FLAT, 1, 2), trend(FLAT.upper(), 1, 2)], items, days) == [(FLAT, (1, 2))]
    many = [trend(f"Le lundi, Sam est à plat ({n}).", 1, 2) for n in range(RECURRING_MAX + 2)]
    assert len(recurring(many, items, days)) == RECURRING_MAX


def test_a_malformed_list_of_trends_does_not_lose_the_profile():
    """Le modèle rend n'importe quoi à la place des tendances : la fiche se lit quand même, sans tendance."""
    def got(trends):
        args = {"resume": "Sam est quelqu'un de calme.", "tendances": trends}
        return parse(LLMResponse("", tool_calls=(ToolCall("p", "record_profile", args),), stop="tool_use"))

    assert got("le lundi il est à plat").tendances == []
    assert got([FLAT, None, 3]).tendances == []
    assert got([{"texte": FLAT, "notes": "1, 2"}, {"notes": [1, 2]}, {"texte": 4, "notes": ["1", 3, True, "x"]}]) \
        .tendances == [XTendance(texte=FLAT, notes=[]), XTendance(texte="", notes=[1, 2]),
                       XTendance(texte="", notes=[1, 3])]
    assert XProfile.model_validate({"resume": "Sam est calme."}).tendances == []


# ── Par le vrai noyau ─────────────────────────────────────────────────────


def numbers(prompt: str) -> dict[str, tuple[int, str]]:
    """Les notes telles que le modèle les lit : texte → (numéro, jour)."""
    return {text: (int(n), day) for n, day, text in re.findall(r"^- \[(\d+)\] ([^:]+) : (.+)$", prompt, re.M)}


def profile(prompt):
    seen = numbers(prompt)  # une relecture précoce n'a pas encore toutes les notes
    flat = [seen[week[0]][0] for week in WEEKS if week[0] in seen]
    jazz = [seen[t][0] for t in WEEKS[0][1:] if t in seen]
    return {"resume": "Sam est quelqu'un de calme, qui aime le jazz.", "ton": "posé", "interets": ["le jazz"],
            "sujets_sensibles": [],
            "tendances": [{"texte": FLAT, "notes": flat},
                          {"texte": "Sam écoute du jazz le soir.", "notes": jazz},  # deux notes du même lundi
                          {"texte": "Sam est célibataire.", "notes": flat},  # personne ne l'a dit
                          {"texte": "Sam rentre tard.", "notes": flat[:1]}]}


async def three_mondays(kernel):
    """Trois lundis de suite, Sam lui dit qu'il est à plat ; la fiche se relit le troisième."""
    await connect(kernel, "user_1", "Sam")
    ids = []
    for week, notes in enumerate(WEEKS):
        await asyncio.sleep((MONDAY + week * 7 * DAY + 3_600 * US - kernel.mind.clock.now()) / US)
        p = await kernel.perceive(said("user_1", "salut"))
        await p.reply
        got = await kernel.mind.append(
            [memory_c.BELIEVED.draft(text=Content.of(t, level=2), about=("user_1",), sensitivity=2, source="user_1",
                                     told_by=("user_1",), sources=(p.seq,)) for t in notes],
            emitter="memory", correlation=f"semaine-{week}", origin=Origin.GENESIS)
        ids.append([e.seq for e in got.events])
    await kernel.mind.append([memory_c.CONSOLIDATED.draft(upto=p.seq)], emitter="memory", correlation="c",
                             origin=Origin.GENESIS)
    await asyncio.sleep(60)
    return ids


def test_her_profile_keeps_what_comes_back_with_the_notes_that_show_it(tmp_path):
    """Trois lundis de suite, Sam lui dit qu'il est à plat. La fiche garde « Le lundi, Sam est souvent à plat. »
    avec ses trois notes ; elle ne garde ni ce que deux notes du même jour disent, ni ce que personne n'a dit, ni
    ce qu'une seule note porte. Le modèle a lu chaque note avec son numéro et son jour."""
    script = Script(profile=profile)

    async def scenario(kernel):
        ids = await three_mondays(kernel)
        revised = events(kernel, social_c.PROFILE_REVISED.name)
        store = kernel.ports["store"]
        last = revised[-1].data
        state = kernel.mind.frame().state("social").profiles["user_1"]
        return ids, store.content([last.recurring.ref]).get(last.recurring.ref), last.recurring_sources, \
            last.sources, state

    ids, text, sources, relu, state = run(tmp_path, scenario, script)
    assert text == FLAT
    assert sources == (tuple(sorted(week[0] for week in ids)),)
    assert set(sources[0]) <= set(relu)  # ce qui la montre est parmi ce que la fiche a relu (ADR 0082)
    assert state.recurring_ref and state.recurring_sources == sources
    seen = numbers(script.of("profile")[-1])
    assert [seen[week[0]][1] for week in WEEKS] == ["lundi 5 octobre", "lundi 12 octobre", "lundi 19 octobre"]
    assert sorted(n for n, _day in seen.values()) == list(range(1, len(seen) + 1))


def test_a_profile_without_anything_coming_back_keeps_none(tmp_path):
    """Contre-exemple : le modèle ne dit aucune tendance ; la fiche s'écrit comme avant, sans rien qui revient."""
    def plain(prompt):
        return {"resume": "Sam est quelqu'un de calme, qui aime le jazz.", "interets": ["le jazz"]}

    async def scenario(kernel):
        await three_mondays(kernel)
        last = events(kernel, social_c.PROFILE_REVISED.name)[-1].data
        return last.recurring, last.recurring_sources, kernel.mind.frame().state("social").profiles["user_1"]

    content, sources, state = run(tmp_path, scenario, Script(profile=plain))
    assert content is None and sources == ()
    assert state.recurring_ref == "" and state.recurring_sources == ()


# ── Ce que la console en montre ───────────────────────────────────────────


def test_the_console_shows_a_trend_with_the_notes_that_still_show_it(tmp_path):
    """La fiche d'une personne montre la tendance, combien de notes la portent et sur quelle période, puis chaque
    note : son jour, son texte, l'événement où elle est née. S'il n'en reste plus deux de deux jours (un souvenir
    oublié, remplacé), la tendance ne se montre plus."""
    async def scenario(kernel):
        ids = await three_mondays(kernel)
        frame = kernel.mind.frame()
        store = kernel.ports["store"]
        look = Look(SimpleNamespace(kernel=kernel), frame, frame.now, frame.now - 60 * DAY, None, store.content, None)
        state = frame.state("social").profiles["user_1"]
        texts = look.texts([state.recurring_ref])
        first, second, third = ids[0][0], ids[1][0], ids[2][0]
        before = (knowledge.recurring(look, state, texts),
                  knowledge.recurring(look, replace(state, recurring_sources=((first,),)), texts),
                  knowledge.recurring(look, replace(state, recurring_sources=((first, ids[0][1]),)), texts),
                  knowledge.recurring(look, replace(state, recurring_sources=((first, second, 999_999),)), texts),
                  knowledge.recurring(look, state, {}))
        # depuis : une des notes est remplacée par une autre, et Sam lui confie un secret, ce lundi-là aussi
        def said(text, **more):
            return memory_c.BELIEVED.draft(text=Content.of(text, level=2), about=("user_1",), sensitivity=2,
                                           source="user_1", told_by=("user_1",), **more)

        got = await kernel.mind.append(
            [said("Sam dit qu'en fait ses lundis vont mieux.", replaces=third),
             said("Sam n'a pas dormi de la nuit, mais il ne veut pas qu'on le sache.", secret=True)],
            emitter="memory", correlation="depuis", origin=Origin.GENESIS)
        secret = got.events[1].seq
        after = Look(SimpleNamespace(kernel=kernel), kernel.mind.frame(), frame.now, frame.now - 60 * DAY, None,
                     store.content, None)
        return (ids, *before, knowledge.recurring(after, state, texts),
                knowledge.recurring(after, replace(state, recurring_sources=((first, third),)), texts),
                knowledge.recurring(after, replace(state, recurring_sources=((first, secret),)), texts))

    ids, shown, one_note, same_day, one_gone, forgotten, later, replaced, kept_quiet = \
        run(tmp_path, scenario, Script(profile=profile))
    (got,) = shown
    assert got["text"] == FLAT and got["count"] == 3
    assert (got["since"], got["until"]) == ("5 oct.", "19 oct.")
    assert [n["day"] for n in got["notes"]] == ["lundi 5 oct.", "lundi 12 oct.", "lundi 19 oct."]
    assert [n["text"] for n in got["notes"]] == [week[0] for week in WEEKS]
    assert [n["href"] for n in got["notes"]] == [f"/admin/evenement/{week[0]}" for week in ids]
    assert one_note == [] and same_day == []  # contre-exemples : plus assez de notes, plus assez de jours
    assert [g["count"] for g in one_gone] == [2]  # une note disparue : les deux qui restent la portent encore
    assert forgotten == []  # son texte oublié : rien
    assert [g["count"] for g in later] == [2]  # la note remplacée ne la montre plus ; les deux autres, si
    assert replaced == []  # une note tenue et une note remplacée : plus assez
    assert kept_quiet == []  # un secret ne se montre pas comme preuve, même d'un autre jour
