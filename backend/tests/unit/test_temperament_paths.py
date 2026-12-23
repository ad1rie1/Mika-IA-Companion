"""Chaque chemin de la matrice de personnalité, vécu par le vrai noyau (ADR 0100).

``test_temperament_matrix.py`` vérifie ce que chaque curseur dérive. Ici, chaque chemin est suivi de bout en bout :
la persona porte un tempérament, la configuration journalise les paramètres qu'il dérive, et la vie de Mika s'en
ressent. Chaque test fait vivre la même scène sous deux ou trois tempéraments contrastés (le curseur en bas, au
milieu, en haut, ou un archétype), et compare ce qui s'observe :

- ce que les mêmes mots font à son humeur, à sa posture, à ce qu'une relation installe ;
- son visage, ce qui la pousse à parler, ses pensées, son estime, son énergie ;
- ce qui se dit au modèle ;
- les paramètres réellement en vigueur, faculté par faculté.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import pytest

from mika.app.cli.common import with_settings
from mika.app.cli.sim import profile_command
from mika.app.composition import faculties
from mika.contracts import affect as affect_c
from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import needs as needs_c
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.affect import overflow_evidence
from mika.faculties.affect import physics as ph
from mika.faculties.social.initiative import _arrivals
from mika.kernel import forms
from mika.kernel.clock import DAY, HOUR, MINUTE, US
from mika.kernel.events import Origin
from mika.ports.llm import LLMRequest, LLMResponse
from mika.sim.clock import run_virtual
from mika.vocab import affect as A
from mika.vocab import temperament as T
from mika.vocab.phrasebook import phrase
from tests.fixtures.memory import retained
from tests.fixtures.mika import AFTERNOON, DOC, at_paris, befriend, boot, build, connect, said

#: ce que le modèle factice écrit de son caractère, quel que soit le tempérament (ADR 0139)
CHARACTER = "Tu prends le temps avant de répondre, et tu repenses longuement à ce qui t'a marquée."


class Voice:
    """Le modèle factice : il répond avec la balise d'émotion et la lecture de la personne qu'on lui dicte (un texte
    qui change à chaque fois : une redite ne part pas), et garde ce qu'on lui a montré."""

    def __init__(self) -> None:
        self.tag = ""
        self.their = ""
        self.n = 0
        self.prompts: list[str] = []
        self.asked: list[tuple[str, str]] = []  # (rôle, ce qu'on lui a montré) pour les autres rôles
        self.delivered: list = []  # ce qui est parti vers les écrans (``Delivery``)
        #: ce que la relecture garde des échanges (``tests.fixtures.memory.retained``) ; vide : elle ne garde rien
        self.marks: dict[str, tuple[str, int]] = {}

    def __call__(self, req: LLMRequest) -> LLMResponse:
        if req.role == "character":
            self.asked.append((req.role, req.system_stable + "\n".join(m.content for m in req.messages)))
            return LLMResponse(CHARACTER)  # son caractère écrit (ADR 0139) : une phrase qui vaut pour tous
        if req.role == "extract" and self.marks:
            return retained(req, self.marks)
        if req.role != "reply":
            return LLMResponse("[SILENCE]")
        self.n += 1
        self.prompts.append(req.system_stable + "\n".join(m.content for m in req.messages))
        return LLMResponse(f"réponse numéro {self.n} {self.tag} {self.their}".strip())


def live(tmp: Path, temperament: T.Temperament, scenario, *, start: int = AFTERNOON):  # type: ignore[no-untyped-def]
    voice = Voice()
    kernel, clock, _llm, out = build(tmp, voice, start=start)
    voice.delivered = out.items
    doc = DOC.model_copy(update={"temperament": temperament})

    async def main():  # type: ignore[no-untyped-def]
        await boot(kernel, doc)
        try:
            return await scenario(kernel, voice)
        finally:
            await kernel.stop()

    return run_virtual(clock, main)


def each(tmp_path: Path, temperaments: dict[str, T.Temperament], scenario, **kw) -> dict:  # type: ignore[no-untyped-def]
    """La même scène sous chaque tempérament, chacune dans sa propre vie."""
    out = {}
    for name, t in temperaments.items():
        d = tmp_path / name
        d.mkdir(parents=True)
        out[name] = live(d, t, scenario, **kw)
    return out


def extremes(slider: str) -> dict[str, T.Temperament]:
    """Le curseur au plus bas et au plus haut que la console permet, et au milieu."""
    return {"bas": T.Temperament(**{slider: T.LOWEST}), "milieu": T.Temperament(),
            "haut": T.Temperament(**{slider: T.HIGHEST})}


def profile(key: str) -> T.Temperament:
    return T.apply_profile(T.Temperament(), key)


async def say(kernel, voice: Voice, handle: str, tag: str = "", their: str = "", text: str = "") -> None:  # type: ignore[no-untyped-def]
    voice.tag, voice.their = tag, their
    p = await kernel.perceive(said(handle, text or f"message {voice.n + 1} de {handle}"))
    await p.reply


async def wait(seconds: float) -> None:
    await asyncio.sleep(seconds)


def fact(kernel, key):  # type: ignore[no-untyped-def]
    return kernel.mind.frame().get(key)


def in_force(kernel, owner: str):  # type: ignore[no-untyped-def]
    """Les paramètres journalisés en vigueur pour cette faculté."""
    frame = kernel.mind.frame()
    return frame.env.params_of(owner, frame.root)


# ── la persona jusqu'aux paramètres en vigueur ────────────────────────────


def test_a_profile_reaches_every_faculty_through_the_journal(tmp_path):
    """Une persona « anxieuse » : chaque faculté qui dérive du tempérament a, en vigueur, exactement ce que ce
    tempérament dérive — le chemin persona → configuration → journal est branché partout."""
    t = profile("anxieuse")

    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        return {f.name: forms.flatten(in_force(kernel, f.name)) for f in faculties()
                if f.derive is not None and f.params is not None}

    got = live(tmp_path, t, scenario)
    for fac in faculties():
        if fac.derive is not None and fac.params is not None:
            assert got[fac.name] == forms.flatten(fac.derive(t, None)), fac.name


# ── ce qu'elle ressent ────────────────────────────────────────────────────


def test_negativity_the_same_sorrow_weighs_more_and_the_same_joy_less(tmp_path):
    def scene(tag):  # type: ignore[no-untyped-def]
        async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
            await befriend(kernel, "user_1")
            for _ in range(3):
                await say(kernel, voice, "user_1", tag)
                await wait(60)
            m = fact(kernel, affect_c.MOOD)
            return A.distance(m.position, m.home)
        return scenario

    sad = each(tmp_path / "triste", extremes("negativity"), scene("[EMOTION:sad:0.6]"))
    happy = each(tmp_path / "joie", extremes("negativity"), scene("[EMOTION:happy:0.6]"))
    assert sad["haut"] > sad["milieu"] > sad["bas"]
    assert happy["bas"] > happy["milieu"] > happy["haut"]


# ── ce qu'elle montre ─────────────────────────────────────────────────────


def test_expressiveness_shows_on_her_face(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await say(kernel, voice, "user_1", "[EMOTION:sad:0.6]")
        return fact(kernel, affect_c.FACE("user_1")).intensity

    got = each(tmp_path, {"kuudere": profile("kuudere"), "neutre": T.Temperament(), "solaire": profile("solaire")},
               scenario)
    assert got["kuudere"] < got["neutre"] < got["solaire"]


def test_what_she_is_told_of_herself(tmp_path):
    """Son caractère, c'est le texte que le modèle en a écrit (ADR 0139) : en conversation, elle le lit, encadré pour
    elle seule, et aucune mesure ne lui parvient. Ce que lit le modèle qui l'écrit, c'est chaque trait avec sa
    mesure — sa défense et la précision de l'opératrice comprises (sans elle, une tsundere n'était plus reconnue :
    banc de recherche, 2026-10-15) ; au milieu partout, chaque trait à 50 %, comme la plupart des gens."""
    tsundere = profile("tsundere").model_copy(update={"notes": {"reactivity": "tu t'énerves quand on t'appelle poulet"}})

    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await say(kernel, voice, "user_1")
        asked = [p for p in voice.asked if p[0] == "character"]
        return voice.prompts[-1], asked[-1][1] if asked else ""

    got = each(tmp_path, {"tsundere": tsundere, "neutre": T.Temperament()}, scenario)
    for key in ("tsundere", "neutre"):
        prompt, _asked = got[key]
        assert phrase("self.character.frame", text=CHARACTER) in prompt
        assert " % — " not in prompt and phrase("self.temperament.name.mask") + " :" not in prompt
    mask = phrase("self.temperament.trait.mask.high")
    for line in (phrase("self.temperament.name.mask") + " : 90 % — " + mask[0].lower() + mask[1:],
                 phrase("self.temperament.trait.defense.attack"),
                 phrase("self.temperament.precisely", note="tu t'énerves quand on t'appelle poulet")):
        assert line in got["tsundere"][1]
    assert phrase("self.temperament.name.mask") + " : 50 % — " + phrase("self.temperament.middle") in got["neutre"][1]


HURT = "[EN_FACE: angry 0.7 | geste : blessant]"


def test_reaction_what_a_hurt_turns_into(tmp_path):
    """Une amie la blesse deux fois ; le modèle la dit triste. Sa réaction fait le reste : la colérique a aussi de la
    colère, la peureuse se méfie, celle qui se referme ferme son visage et ses initiatives. Et dans tous les cas, être
    blessée refroidit la relation, jamais ne l'attendrit (constat G4)."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        for _ in range(2):
            await say(kernel, voice, "user_1", "[EMOTION:sad:0.6]", HURT)
            await wait(120)
        st = fact(kernel, affect_c.STANCE("user_1"))
        return {"facettes": {e for e, _x in st.declared.all} if st.declared else set(),
                "hostilite": fact(kernel, affect_c.HOSTILITY("user_1")), "regard": st.regard, "lien": st.bond,
                "refermee": st.withdrawn_until > kernel.mind.clock.now(),
                "visage": fact(kernel, affect_c.FACE("user_1")).intensity}

    got = each(tmp_path, {r or "rien": T.Temperament(reaction=r) for r in ("", "anger", "fear", "withdrawal")},
               scenario)
    assert "angry" in got["anger"]["facettes"] and "angry" not in got["rien"]["facettes"]
    assert "scared" in got["fear"]["facettes"]
    assert got["fear"]["hostilite"] > got["rien"]["hostilite"]  # elle se méfie de qui l'a blessée
    assert got["withdrawal"]["refermee"] and not got["rien"]["refermee"]
    assert got["withdrawal"]["visage"] < got["rien"]["visage"]
    for name, r in got.items():
        assert r["regard"] < 0 and r["lien"] == 0, name  # blessée : ni tendresse ni attachement


def test_withdrawn_she_does_not_write_first_to_whoever_hurt_her(tmp_path):
    """Refermée, ses initiatives vers qui l'a blessée reculent ; sans cette réaction, rien ne recule."""
    from mika.faculties.affect import _withdrawn
    from mika.kernel.arbitration import RowView

    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        await say(kernel, voice, "user_1", "[EMOTION:sad:0.6]", HURT)
        frame = kernel.mind.frame()
        return _withdrawn(frame.state("affect"), frame, RowView("INITIATIVE", "user_1", 9.0, ("chat",))).shift

    got = each(tmp_path, {"refermee": T.Temperament(reaction="withdrawal"), "rien": T.Temperament()}, scenario)
    assert got["refermee"] < 0 == got["rien"]


def test_defense_her_face_when_a_compliment_touches_her(tmp_path):
    """Un compliment la touche (le modèle la dit tendre) : la tsundere pique, celle qui en rit s'amuse, celle qui nie
    n'en montre presque rien, celle qui l'avoue le montre franchement."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        await say(kernel, voice, "user_1", "[EMOTION:love:0.6]", "[EN_FACE: happy 0.7 | geste : compliment]")
        face = fact(kernel, affect_c.FACE("user_1"))
        return face.emotion.value, face.intensity

    got = each(tmp_path, {d or "rien": T.Temperament(defense=d) for d in ("", "attack", "laugh", "deny", "admit")},
               scenario)
    assert got["rien"][0] == "love"
    assert got["attack"][0] == "frustrated" and got["laugh"][0] == "amused"
    assert got["deny"][1] < got["rien"][1] < got["admit"][1]


def test_what_her_screen_shows_as_she_speaks_is_the_face_she_lets_show(tmp_path):
    """La trame de sa réplique montre son visage tel qu'elle le laisse voir à cette personne — celui que l'écran
    garde ensuite pendant qu'elle parle —, pas la balise brute : la tsundere complimentée par une proche pique en
    rougissant dès sa réplique (« amour » ne passe pas), et sa défense n'est pas cachée une seconde fois par son masque ;
    son ambivalence déclarée passe encore."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1", "close")
        await say(kernel, voice, "user_1", "[EMOTION:love:0.6]", "[EN_FACE: happy 0.7 | geste : compliment]")
        touched = voice.delivered[-1].emotion
        face = fact(kernel, affect_c.FACE("user_1"))
        await say(kernel, voice, "user_1", "[EMOTION: sad 0.6, anxious 0.3]")
        return touched, face, voice.delivered[-1].emotion

    got = each(tmp_path, {"milieu": T.Temperament(), "tsundere": T.Temperament(defense="attack", mask=T.HIGHEST),
                          "pique": T.Temperament(defense="attack")}, scenario)
    touched, face, mixed = got["tsundere"]
    assert (touched.emotion, touched.intensity) == (face.emotion.value, face.intensity) == ("frustrated", 0.48)
    blush = dict(touched.blend)
    assert blush.get("embarrassed") == dict(got["pique"][0].blend).get("embarrassed") > 0.2  # elle rougit encore
    assert got["milieu"][0].emotion == "love"  # sans défense : sa tendresse
    assert [e for e, _w in mixed.blend] == ["sad", "anxious"] and [e for e, _w in got["milieu"][2].blend] == \
        ["sad", "anxious"]


def test_mask_who_sees_her_face(tmp_path):
    """La même tendresse, à une inconnue et à une proche : la dandere en montre moins à l'inconnue, la tsundere la
    cache à sa proche ; au milieu, la même avec toutes les deux."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1", "close")
        await say(kernel, voice, "user_1", "[EMOTION:love:0.6]")
        await say(kernel, voice, "user_9", "[EMOTION:love:0.6]")
        return fact(kernel, affect_c.FACE("user_9")).intensity, fact(kernel, affect_c.FACE("user_1")).intensity

    got = each(tmp_path, extremes("mask"), scenario)
    assert got["milieu"][0] == got["milieu"][1]
    assert got["bas"][0] < got["bas"][1]  # elle s'ouvre à mesure qu'elle connaît
    assert got["haut"][1] < got["haut"][0]  # elle cache sa tendresse à qui elle aime


def test_jealousy_she_waits_for_an_answer_and_they_write_to_others(tmp_path):
    """Son dernier message à une amie attend la réponse ; l'amie écrit dans un salon, sans s'adresser à elle. La
    jalouse le ressent (une fois par attente) ; au milieu, un peu — sans coupure (ADR 0150)."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        await say(kernel, voice, "user_1", "[EMOTION:happy:0.4]")
        waiting = fact(kernel, attention_c.AWAITING("user_1")).unanswered
        for i in range(2):
            await kernel.perceive(said("user_1", f"vous faites quoi ce soir {i}", room="salon", addressed=False))
            await wait(60)
        envied = [kernel.mind.decode(e).data for e in kernel.mind.store.read() if e.type == attention_c.ENVIED.name]
        return waiting, envied, fact(kernel, affect_c.STANCE("user_1")).felt

    got = each(tmp_path, {"jalouse": T.Temperament(jealousy=T.HIGHEST), "milieu": T.Temperament(),
                          "yandere": profile("yandere")}, scenario)
    assert got["jalouse"][0]
    assert len(got["jalouse"][1]) == 1 and got["jalouse"][1][0].intensity > 0  # une fois par attente
    assert len(got["yandere"][1]) == 1
    assert len(got["milieu"][1]) == 1 and 0 < got["milieu"][1][0].intensity < got["jalouse"][1][0].intensity


def test_shyness_greeting_a_stranger_who_arrives(tmp_path):
    """Une inconnue se connecte : l'ouverte a de quoi la saluer, la timide à peine (sous le seuil d'initiative)."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await connect(kernel, "user_9")
        frame = kernel.mind.frame()
        return [cand.evidence for cand in _arrivals(frame.state("social"), frame) if cand.reason == "greeting"]

    got = each(tmp_path, extremes("shyness"), scenario)
    assert got["bas"][0] > got["milieu"][0] > 9.0 > got["haut"][0]


def test_sociability_perseverance_introspection_what_they_set(tmp_path):
    """Les réglages qu'ils dérivent, en vigueur : la sociable prend la parole plus souvent et relance plus tôt ; la
    tenace bloque plus tard ; l'introspective digère davantage la nuit."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        return (in_force(kernel, "agency").daily_cap, in_force(kernel, "agency").follow_up_min_us,
                in_force(kernel, "goals").silent_before_blocked, in_force(kernel, "attention").digest_factor)

    social = each(tmp_path / "sociable", extremes("sociability"), scenario)
    assert social["haut"][0] > social["milieu"][0] > social["bas"][0]
    assert social["haut"][1] < social["milieu"][1] < social["bas"][1]
    tenace = each(tmp_path / "tenace", extremes("perseverance"), scenario)
    assert tenace["haut"][2] > tenace["milieu"][2] > tenace["bas"][2]
    intro = each(tmp_path / "introspective", extremes("introspection"), scenario)
    assert intro["haut"][3] < intro["milieu"][3] < intro["bas"][3]


# ── ce qu'elle fait de ses émotions ───────────────────────────────────────


def test_impulsivity_lets_the_same_feeling_push_her_to_speak_and_sooner_again(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1", "close")
        for _ in range(4):
            await say(kernel, voice, "user_1", "[EMOTION:sad:0.8]")
            await wait(60)
        return (overflow_evidence(fact(kernel, affect_c.MOOD), in_force(kernel, "affect")),
                in_force(kernel, "agency").refractory_us)

    got = each(tmp_path, extremes("impulsivity"), scenario)
    assert got["haut"][0] > got["milieu"][0] >= got["bas"][0] and got["haut"][0] > 0
    assert got["haut"][1] < got["milieu"][1] < got["bas"][1]


def test_introspection_turns_a_lighter_thought_into_a_reflection(tmp_path):
    """Une amie confie quelque chose qui la peine : l'introspective en fait une réflexion (la laisse mûrir, puis y
    repense) ; celle qui passe vite à autre chose, non."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        voice.marks = {"mon frère part": ("sad", 3)}
        await befriend(kernel, "user_1")
        await say(kernel, voice, "user_1", "[EMOTION:sad:0.6]", text="mon frère part vivre à l'étranger")
        await wait(3 * HOUR / US * US / US)
        events = [e for e in kernel.mind.store.read() if e.type == "goals.opened"]
        return len(events)

    got = each(tmp_path, {"bas": T.Temperament(introspection=T.LOWEST),
                          "haut": T.Temperament(introspection=T.HIGHEST)}, scenario)
    assert got["haut"] >= 1 and got["bas"] == 0, got


# ── les autres ────────────────────────────────────────────────────────────


def test_empathy_sadness_shared_brings_her_closer(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        for _ in range(4):
            await say(kernel, voice, "user_1", "[EMOTION:sad:0.7]", "[EN_FACE: sad 0.8]")
            await wait(120)
        return fact(kernel, affect_c.REGARD("user_1"))

    got = each(tmp_path, extremes("empathy"), scenario)
    assert got["haut"] > got["milieu"] > got["bas"]


def test_inquisitiveness_she_asks_a_friend_about_their_day_once_a_day(tmp_path):
    """L'intérêt pour les autres (ADR 0137) : au plus haut, à partir de midi, elle a envie de savoir comment se passe
    la journée d'un ami — une fois par jour, de nouveau le lendemain ; jamais avant l'heure, jamais à une inconnue ;
    au milieu, jamais."""
    title = phrase("social.their_day.title")

    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        seen = []
        for pause in (0, 3 * HOUR / US, 60, DAY / US):  # 10 h, 13 h, 13 h, le lendemain 13 h
            await wait(pause)
            await say(kernel, voice, "user_1")
            seen.append(title in voice.prompts[-1])
        await say(kernel, voice, "user_2")
        return seen, title in voice.prompts[-1], voice.prompts[1]

    got = each(tmp_path, {"milieu": T.Temperament(), "haut": T.Temperament(inquisitiveness=T.HIGHEST)}, scenario,
               start=at_paris(2026, 9, 28, 10, 0))
    seen, stranger, prompt = got["haut"]
    assert seen == [False, True, False, True] and not stranger
    assert "comment se passe la journée" in prompt  # avant 17 h, sa journée est en cours
    assert got["milieu"][0] == [False] * 4 and not got["milieu"][1]


def test_shyness_a_stranger_fills_her_less(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await wait(3 * HOUR / US * US / US)
        for _ in range(3):
            await say(kernel, voice, "user_9", "[EMOTION:curious:0.4]")
            await wait(60)
        return fact(kernel, needs_c.NEEDS).social

    got = each(tmp_path, extremes("shyness"), scenario)
    assert got["haut"] > got["milieu"] > got["bas"]


def test_attachment_and_stability_what_a_relation_installs(tmp_path):
    async def warm_then_harsh(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        for _ in range(5):
            await say(kernel, voice, "user_1", "[EMOTION:love:0.8]")
            await wait(120)
        bond, before = fact(kernel, affect_c.BOND("user_1")), fact(kernel, affect_c.REGARD("user_1"))
        await say(kernel, voice, "user_1", "[EMOTION:angry:0.8]")
        return bond, before - fact(kernel, affect_c.REGARD("user_1"))

    attach = each(tmp_path / "attachement", extremes("attachment"), warm_then_harsh)
    assert attach["haut"][0] > attach["milieu"][0] > attach["bas"][0]
    stable = each(tmp_path / "stabilite", extremes("stability"), warm_then_harsh)
    assert stable["bas"][1] > stable["milieu"][1] > stable["haut"][1] > 0


async def _expect(kernel, kind: str, draft) -> None:  # type: ignore[no-untyped-def]
    await kernel.mind.append([draft], emitter="attention", correlation=f"test:{kind}", origin=Origin.PROCESS)


def test_abandonment_a_message_left_unanswered_weighs_more(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        await _expect(kernel, "missed", attention_c.EXPECTATION_MISSED.draft(
            kind=attention_c.REPLY, person="user_1", since=AFTERNOON - HOUR))
        m = fact(kernel, affect_c.MOOD)
        return A.distance(m.position, m.home), fact(kernel, affect_c.STANCE("user_1")).felt_intensity

    got = each(tmp_path, extremes("abandonment"), scenario)
    assert got["haut"][0] > got["milieu"][0] > got["bas"][0]
    assert got["haut"][1] > got["bas"][1]


def test_contagion_walled_off_a_return_leaves_her_unmoved(tmp_path):
    """Cloisonnée, ou de marbre : le retour d'une amie ne l'ébranle pas ; au milieu, il la réjouit."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        await _expect(kernel, "met", attention_c.EXPECTATION_MET.draft(
            kind=attention_c.RETURN, person="user_1", since=AFTERNOON - 4 * DAY, absence=4.0))
        m = fact(kernel, affect_c.MOOD)
        return A.distance(m.position, m.home)

    got = each(tmp_path, {"cloisonnee": T.Temperament(contagion=T.LOWEST), "de_marbre": profile("de_marbre"),
                          "milieu": T.Temperament()}, scenario)
    assert got["cloisonnee"] < 0.5 * got["milieu"] and got["de_marbre"] < 0.5 * got["milieu"]


def test_trust_and_grudge_how_long_she_holds_it_against_someone(tmp_path):
    """Une inconnue la blesse cinq fois : la méfiante en garde une méfiance plancher, la rancunière lui en veut
    encore une semaine après ; la confiante et celle qui pardonne, beaucoup moins."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        for _ in range(5):
            await say(kernel, voice, "user_9", "[EMOTION:angry:0.8]", "[EN_FACE: angry 0.7 | geste : blessant]")
            await wait(60)
        await wait(7 * DAY / US * US / US)
        return fact(kernel, affect_c.HOSTILITY("user_9"))

    trust = each(tmp_path / "confiance", {"mefiante": T.Temperament(trust=T.LOWEST),
                                          "confiante": T.Temperament(trust=T.HIGHEST)}, scenario)
    assert trust["mefiante"] > trust["confiante"]
    grudge = each(tmp_path / "rancune", {"pardonne": T.Temperament(grudge=T.LOWEST),
                                         "rancuniere": profile("rancuniere")}, scenario)
    assert grudge["rancuniere"] > grudge["pardonne"]


def test_devotion_her_owner_counts_more_and_never_less_than_a_close_friend(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await connect(kernel, "user_1", "Adrien", operator=True)
        await connect(kernel, "user_2", "Alice")
        return fact(kernel, social_c.WEIGHT("user_1")), fact(kernel, social_c.WEIGHT("user_2"))

    got = each(tmp_path, extremes("devotion"), scenario)
    assert got["haut"][0] > got["milieu"][0] > got["bas"][0] > 1.0
    assert {other for _owner, other in got.values()} == {1.0}


def test_devotion_what_her_owner_says_to_her_moves_her_more_than_a_close_friend(tmp_path):
    """La même réplique fâchée, à sa propriétaire et à une proche (ADR 0107) : son humeur et sa posture bougent
    davantage avec sa propriétaire, d'autant plus qu'elle lui est dévouée ; avec une proche, son dévouement n'y est
    pour rien."""
    def talk_to(handle: str):  # type: ignore[no-untyped-def]
        async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
            await connect(kernel, "user_1", "Adrien", operator=True)
            await connect(kernel, "user_2", "Alice")
            for h in ("user_1", "user_2"):
                await befriend(kernel, h, social_c.CLOSE)
            await say(kernel, voice, handle, "[EMOTION: angry 0.6]")
            m = fact(kernel, affect_c.MOOD)
            return A.distance(m.position, m.home), fact(kernel, affect_c.STANCE(handle)).felt_intensity
        return scenario

    got = {}
    for name, t in (("milieu", T.Temperament()), ("devouee", T.Temperament(devotion=T.HIGHEST))):
        for who, handle in (("proprietaire", "user_1"), ("proche", "user_2")):
            d = tmp_path / f"{name}-{who}"
            d.mkdir()
            got[name, who] = live(d, t, talk_to(handle))
    for name in ("milieu", "devouee"):
        owner, close = got[name, "proprietaire"], got[name, "proche"]
        assert owner[0] > close[0] and owner[1] > close[1], name  # humeur et posture
    assert got["devouee", "proprietaire"][0] > got["milieu", "proprietaire"][0]
    assert abs(got["devouee", "proche"][0] - got["milieu", "proche"][0]) < 1e-9


#: une déclaration amoureuse franche, répétée de minute en minute (au-delà de l'intervalle de fonte) ; le sens de ses
#: curseurs se lit sur une soirée, où chaque élan compte pleinement (``same_day`` : ``test_love`` garde le rythme des
#: jours, ADR 0363)
IN_LOVE_TURNS = 18


@pytest.fixture
def same_day(monkeypatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(ph, "LOVE_SAME_DAY", 1.0)


async def _in_love_with(kernel, voice, handle: str, n: int = IN_LOVE_TURNS) -> None:  # type: ignore[no-untyped-def]
    for _ in range(n):
        await say(kernel, voice, handle, "[EMOTION: in_love 0.9]")
        await wait(60)


def _love_toward(kernel, handle: str) -> tuple[float, bool, float]:  # type: ignore[no-untyped-def]
    """L'amour envers la personne, si elle en est amoureuse, et ce que la personne compte pour elle."""
    return (fact(kernel, affect_c.LOVE(handle)), fact(kernel, affect_c.STANCE(handle)).in_love,
            fact(kernel, social_c.WEIGHT(handle)))


def test_romance_she_falls_for_her_owner_fast_or_hardly_and_she_counts_more(tmp_path, same_day):
    """Les mêmes élans amoureux envers sa propriétaire (ADR 0363) : la yandere en tombe amoureuse — « Tu es
    amoureuse » au prompt, et sa propriétaire compte davantage —, la psychopathe à peine."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await connect(kernel, "user_1", "Adrien", operator=True)
        before = fact(kernel, social_c.WEIGHT("user_1"))
        await _in_love_with(kernel, voice, "user_1")
        await say(kernel, voice, "user_1")
        return (*_love_toward(kernel, "user_1"), before, fact(kernel, affect_c.STANCE("user_1")).in_love_since,
                voice.prompts[-1])

    got = each(tmp_path, {"yandere": profile("yandere"), "psychopathe": profile("psychopathe")}, scenario)
    love, in_love, weight, before, since, prompt = got["yandere"]
    assert in_love and since > 0 and weight > before
    assert "Tu es amoureuse de" in prompt
    love_p, in_love_p, weight_p, before_p, since_p, prompt_p = got["psychopathe"]
    assert 0 < love_p < love / 3 and not in_love_p and since_p == 0 and weight_p == before_p
    assert "Tu es amoureuse" not in prompt_p


def test_love_for_by_default_only_her_owner_and_never_with_nobody(tmp_path, same_day):
    """« Tombe amoureuse de » : par défaut sa propriétaire seulement — envers une amie, ce qu'elle ressent d'amoureux
    passe sans rester ; « n'importe qui » l'ouvre à elle ; « personne » le ferme à toutes."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await connect(kernel, "user_1", "Adrien", operator=True)
        await connect(kernel, "user_2", "Alice")
        await _in_love_with(kernel, voice, "user_2", n=6)
        return (fact(kernel, affect_c.LOVE("user_2")), fact(kernel, affect_c.LOVE_OPEN("user_2")),
                fact(kernel, affect_c.LOVE_OPEN("user_1")))

    fast = {"romance": T.HIGHEST}
    got = each(tmp_path, {"defaut": T.Temperament(**fast), "tous": T.Temperament(love_for=T.LOVE_ANYONE, **fast),
                          "personne": T.Temperament(love_for=T.LOVE_NOBODY, **fast)}, scenario)
    assert got["defaut"] == (0.0, False, True)
    assert got["tous"][0] > 0 and got["tous"][1:] == (True, True)
    assert got["personne"] == (0.0, False, False)


def test_fidelity_loving_one_slows_loving_another(tmp_path, same_day):
    """Amoureuse de sa propriétaire, puis les mêmes élans envers une autre (« n'importe qui ») : fidèle, l'amour
    envers l'autre naît bien plus lentement ; volage, presque aussi vite que le premier."""
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await connect(kernel, "user_1", "Adrien", operator=True)
        await connect(kernel, "user_2", "Alice")
        await _in_love_with(kernel, voice, "user_1")
        first = fact(kernel, affect_c.LOVE("user_1"))
        await _in_love_with(kernel, voice, "user_2", n=6)
        return first, fact(kernel, affect_c.LOVE("user_2"))

    base = {"romance": T.HIGHEST, "love_for": T.LOVE_ANYONE}
    got = each(tmp_path, {"fidele": T.Temperament(fidelity=T.HIGHEST, **base),
                          "volage": T.Temperament(fidelity=T.LOWEST, **base)}, scenario)
    assert got["fidele"][0] >= 0.5 and got["volage"][0] >= 0.5  # amoureuse de la première
    assert got["volage"][1] > 1.5 * got["fidele"][1] > 0


# ── elle-même ─────────────────────────────────────────────────────────────


def test_self_regard_fragility_and_admiration_her_esteem(tmp_path):
    async def rest(kernel, voice):  # type: ignore[no-untyped-def]
        return fact(kernel, self_c.ESTEEM)

    regard = each(tmp_path / "base", extremes("self_regard"), rest)
    assert regard["haut"] > regard["milieu"] == 0.5 > regard["bas"]

    def gesture(their):  # type: ignore[no-untyped-def]
        async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
            await befriend(kernel, "user_1")
            before = fact(kernel, self_c.ESTEEM)
            await say(kernel, voice, "user_1", "[EMOTION:sad:0.4]", their)
            return fact(kernel, self_c.ESTEEM) - before
        return scenario

    hurt = each(tmp_path / "fragile", extremes("fragility"), gesture("[EN_FACE: angry 0.6 | geste : blessant]"))
    assert hurt["haut"] < hurt["milieu"] < hurt["bas"] < 0
    praised = each(tmp_path / "admiration", extremes("admiration"), gesture("[EN_FACE: happy 0.6 | geste : merci]"))
    assert praised["haut"] > praised["milieu"] > praised["bas"] > 0


def test_scruples_a_sharp_reply_leaves_remorse_or_not(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        await befriend(kernel, "user_1")
        await say(kernel, voice, "user_1", "[EMOTION:angry:0.6]")
        await wait(30 * MINUTE / US * US / US)
        return [e for e in kernel.mind.store.read() if e.type == "attention.thought_born"
                and kernel.mind.decode(e).data.origin == attention_c.REMORSE]

    got = each(tmp_path, {"sans": T.Temperament(scruples=T.LOWEST), "scrupuleuse": T.Temperament(scruples=T.HIGHEST)},
               scenario)
    assert got["scrupuleuse"] and not got["sans"]


def test_anxiety_what_weighs_on_her_comes_back_more_often(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        voice.marks = {"perdu mon travail": ("sad", 4)}
        await befriend(kernel, "user_1")
        await say(kernel, voice, "user_1", "[EMOTION:sad:0.8]", text="j'ai perdu mon travail ce matin")
        await wait(4 * HOUR / US * US / US)
        return sum(1 for e in kernel.mind.store.read() if e.type == "attention.dwelt")

    got = each(tmp_path, extremes("anxiety"), scenario)
    assert got["haut"] > got["milieu"] > got["bas"], got


# ── son corps ─────────────────────────────────────────────────────────────


def test_energy_fatigue_comes_later_for_the_tireless(tmp_path):
    async def scenario(kernel, voice):  # type: ignore[no-untyped-def]
        return fact(kernel, body_c.ENERGY), in_force(kernel, "body").tired_below

    got = each(tmp_path, extremes("energy"), scenario, start=at_paris(2026, 9, 28, 22, 30))
    assert got["haut"][0] > got["milieu"][0] > got["bas"][0]
    assert got["haut"][1] < got["milieu"][1] < got["bas"][1]


# ── appliquer un profil ───────────────────────────────────────────────────


def test_the_command_line_applies_a_profile_and_keeps_her_particulars(tmp_path):
    """« mika profil anxieuse » : sa persona prend le profil (son chronotype et ses précisions gardés), et la
    commande sans nom le reconnaît."""
    async def run(nom):  # type: ignore[no-untyped-def]
        return await with_settings(tmp_path, lambda settings, _store: profile_command(
            settings, argparse.Namespace(nom=nom)))

    assert asyncio.run(run(None))["le_sien"] == "reflechie"
    assert asyncio.run(run("anxieuse"))["appliqué"] == "anxieuse"
    assert asyncio.run(run(None))["le_sien"] == "anxieuse"
