"""Elle s'entend se répéter : une même ouverture, une même formule, un bonjour redit à quelqu'un qu'elle vient de
saluer, ce que son dernier message disait déjà d'elle. La consigne de style ne suffit pas — un vrai modèle a ouvert quatre réponses sur cinq par « Adrien… Je
t'entends dire que… » (sonde du 2026-10-02) : elle se relit, et le prompt le lui dit. Elle se relit sur le fil que
relit son historique : en privé, toutes les adresses confirmées de la personne quand sa fiche est ouverte."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

from sqlalchemy import insert

from mika.contracts import identity as identity_c
from mika.contracts import transcript as transcript_c
from mika.faculties.expression import pending_question, repeats, said_of_herself
from mika.faculties.expression.habits import _habits, _own_openings, _own_words
from mika.faculties.transcript import Thread
from mika.kernel.clock import HOUR, MINUTE
from mika.ports.llm import LLMResponse
from mika.ports.paging import fold_text
from mika.sim.clock import run_virtual
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase
from tests.fixtures.mika import at_paris, boot, build, connect, said
from tests.fixtures.sqldb import SqlDB

M = MINUTE

SAME_OPENING = [
    "Adrien… Je sais que tu viens de finir ton entretien, et je voulais juste être là pour toi",
    "Adrien… Je t'entends dire que ce n'était pas fou",
    "Je comprends tout à fait. Tu n'as pas à en parler si tu n'en as pas envie",
    "Adrien… Je t'entends dire ça, et ça me fait quelque chose, vraiment.",
]


def test_the_same_opening_is_heard():
    found = repeats([(i * M, t) for i, t in enumerate(SAME_OPENING)], 10 * M)
    assert found and "« Adrien… Je »" in found[0]


def test_the_same_formula_is_heard():
    said_ = [(0, "haha oui, tu vas tout déchirer jeudi"), (M, "franchement tu vas tout déchirer"),
             (2 * M, "t'inquiète, tu vas tout déchirer, je le sens")]
    assert any("tu vas tout déchirer" in f for f in repeats(said_, 3 * M))


def test_an_ordinary_conversation_is_not_flagged():
    """Contre-exemple : des messages variés ne déclenchent rien."""
    said_ = [(0, "Salut ! ça va ?"), (M, "Haha trop bien"), (2 * M, "Ah oui je vois"), (3 * M, "Pas mal ton idée")]
    assert repeats(said_, 4 * M) == []


def test_saying_hello_twice_is_heard_but_not_the_next_day():
    assert repeats([(0, "Salut Adrien ! Ça te dirait de papoter ?")], 5 * M)
    assert repeats([(0, "Salut Adrien !")], 20 * HOUR) == [], "le lendemain, on se redit bonjour"


def test_the_reply_prompt_tells_her_she_repeats_herself(tmp_path):
    """Un modèle qui ouvre toujours pareil : à la troisième réponse, le prompt le lui fait remarquer ; à la
    première, rien (contre-exemple)."""
    # la même ouverture, des fins différentes (une phrase redite à l'identique ne part plus du tout)
    tails = iter(["Je t'entends dire ça.", "Je comprends, c'est dur.", "Je suis là pour toi, tu sais.",
                  "Je pense à toi.", "Je reste avec toi."])

    def respond(req):
        if req.role in ("extract", "profile"):
            return LLMResponse("{}")
        return LLMResponse(f"Adrien… {next(tails, 'Je vois.')} [EMOTION:thinking:0.4]")

    kernel, clock, llm, _ = build(tmp_path, respond, start=at_paris(2026, 9, 28, 15, 0))

    async def main():
        await boot(kernel)
        await connect(kernel, "user_1", "Adrien")
        await asyncio.sleep(2 * HOUR / 1e6)
        for text in ("ça va pas fort", "j'ai raté mon examen", "je sais pas quoi faire"):
            await (await kernel.perceive(said("user_1", text))).reply
            await asyncio.sleep(90)
        await kernel.stop()

    run_virtual(clock, main)
    prompts = [c.messages[-1].content for c in llm.calls if c.role == "reply"]
    assert "CE QUE TU TE RÉPÈTES" not in prompts[0]
    assert "CE QUE TU TE RÉPÈTES" in prompts[-1] and "« Adrien… Je »" in prompts[-1]


def test_an_emoji_at_the_head_of_her_messages_is_heard():
    """Un émoji n'est pas un mot : ses ouvertures par 😂 ou 😄 ne se voyaient pas (audit du 2026-12-08 : 18 de ses 50
    derniers messages). Deux des trois derniers, ou trois des six ; quel que soit l'émoji (ADR 0368)."""
    said_ = [(0, "😂 mais non"), (M, "Ah ça dépend"), (2 * M, "😄 trop bien, raconte"), (3 * M, "😂 j'avoue")]
    assert phrase("expression.habits.emoji_opener", emojis="😂 😄") in repeats(said_, 4 * M)
    # sa balise de voix ne cache pas l'émoji qui la suit
    tagged = [(0, "ok"), (M, "[EMOTION:happy:0.4] 😄 trop bien"), (2 * M, "😄 grave")]
    assert any("commencent par un émoji" in f for f in repeats(tagged, 3 * M))
    # contre-exemples : un seul sur trois ; un émoji ailleurs qu'en tête
    assert not any("commencent par un émoji" in f
                   for f in repeats([(0, "😂 mais non"), (M, "Ah ça dépend"), (2 * M, "ok je vois")], 3 * M))
    assert not any("commencent par un émoji" in f
                   for f in repeats([(0, "mais non 😂"), (M, "trop bien 😄"), (2 * M, "j'avoue 😂")], 3 * M))


def test_an_emoji_in_nearly_every_message_is_counted():
    """42 de ses 50 derniers messages portaient un émoji : elle se l'entend dire, comptée (ADR 0368). Un fait, pas
    un reproche : qui déborde d'émojis par caractère le reste."""
    texts = ["ah ouais 😄", "trop bien ça ✨", "mais non 😂", "je vois", "grave 😅", "allez raconte 👀"]
    assert phrase("expression.habits.emoji", count=5, total=6) in repeats([(i * M, t) for i, t in enumerate(texts)],
                                                                         7 * M)
    # un cœur avec sa variante, une teinte de peau, une famille : un émoji chacun
    rich = ["merci ❤️", "top 👍🏽", "les voilà 👨‍👩‍👧", "ok 🙂", "super ☀️"]
    assert phrase("expression.habits.emoji", count=5, total=5) in repeats([(i * M, t) for i, t in enumerate(rich)],
                                                                         6 * M)
    # contre-exemples : quatre messages seulement ; deux messages sans émoji
    assert not any("portent un émoji" in f for f in repeats([(i * M, t) for i, t in enumerate(texts[:4])], 5 * M))
    plain = ["ah ouais 😄", "trop bien ça", "mais non 😂", "je vois", "grave 😅", "allez raconte 👀"]
    assert not any("portent un émoji" in f for f in repeats([(i * M, t) for i, t in enumerate(plain)], 7 * M))
    # une flèche ou un symbole de texte n'est pas un émoji
    arrows = ["a → b", "c ← d", "prix : 3 € ± 1", "n° 4 – ok", "« oui » — non"]
    assert not any("émoji" in f for f in repeats([(i * M, t) for i, t in enumerate(arrows)], 6 * M))


def test_one_word_that_opens_her_messages_again_and_again_is_heard():
    """« haha » en tête de trois de ses six derniers messages : les deux premiers mots, eux, changeaient (ADR 0368).
    Contre-exemples : une élision ou un mot vide ouvrent une phrase sur deux sans être un tic."""
    said_ = [(0, "Haha mais non"), (M, "haha trop bien ça"), (2 * M, "Franchement oui"), (3 * M, "Haha j'avoue")]
    assert phrase("expression.habits.opener", opener="haha") in repeats(said_, 4 * M)
    for word in ("J'ai", "C'est", "Mais", "Tu", "Oui"):
        usual = [(i * M, f"{word} {tail}") for i, tail in enumerate(["vu ça", "trop ri hier", "pas faux du tout"])]
        assert not any("commencent souvent" in f for f in repeats(usual, 4 * M)), word


def test_the_same_hello_each_time_they_meet_is_heard():
    """13 de ses 25 dernières initiatives commençaient par « coucou », suivi d'autre chose à chaque fois : le même
    premier mot à deux retrouvailles sur trois (ADR 0368). Contre-exemple : trois bonjours différents."""
    same = ["Coucou toi ! Ça va ?", "Hey, j'ai pensé à un truc", "coucou 😄 t'es là ?"]
    found = repeats([(0, "ah ok")], M, same)
    assert phrase("expression.habits.reunion", opener="coucou") in found
    assert not any("quand vous vous retrouvez" in f
                   for f in repeats([(0, "ah ok")], M, ["Coucou toi", "Salut !", "Hey, ça va ?"]))
    # au fil d'une conversation, un bonjour en tête n'est pas un tic : « tu lui as dit bonjour » le dit déjà
    hello = [(0, "Coucou !"), (20 * HOUR, "Coucou toi"), (40 * HOUR, "Coucou, bien dormi ?")]
    assert not any("commencent souvent" in f for f in repeats(hello, 60 * HOUR))


def test_long_messages_are_left_to_the_author():
    """La longueur est une forme : elle n'a qu'une maison, les codes de l'autrice (ADR 0140, 0154). Trois longs
    messages d'affilée ne se remarquent plus ici."""
    long = "Oh wow, " + "c'est vraiment une super nouvelle et je suis tellement contente pour toi, " * 6
    assert not any("long" in f for f in repeats([(0, long), (M, long + " encore"), (2 * M, long + " et puis")], 3 * M))


def test_the_same_way_of_coming_to_someone_is_heard_across_conversations():
    """« Yooo, Adrien ! » en tête de chaque initiative, un soir après l'autre (sonde finale : six fois) : entre deux,
    une conversation entière — seul le relevé de ses initiatives le voit. Contre-exemple : des façons variées."""
    same = ["Yooo, Adrien ! Te voilà ~", "Yooo, Adrien ! Contente de te voir", "Yooo, Adrien ! Te revoilà"]
    found = repeats([(0, "ah ok"), (M, "haha")], 2 * M, same)
    assert any("Yooo, Adrien" in f and "quand vous vous retrouvez" in f for f in found)
    varied = ["Yooo, Adrien !", "Hey toi, ça va ?", "Coucou Adrien"]
    assert not any("quand vous vous retrouvez" in f for f in repeats([(0, "ah ok")], M, varied))
    # deux sur trois, même séparées (sonde : « Yooo, te revoilà », « Hey Adrien », « Yooo, te revoilà »)
    apart = ["Yooo, te revoilà !", "Hey Adrien ~", "Yooo, te revoilà ~"]
    assert any("« Yooo, te »" in f for f in repeats([(0, "ah ok")], M, apart))


def test_a_question_she_just_asked_is_not_asked_again_when_the_answer_is_only_hello():
    """Elle arrive avec une question, la personne répond « re » : elle ne la repose pas (sonde réelle du 2026-10-03 :
    « comment s'est passé ton anniversaire hier ? » puis, à « re », « comment s'est passé hier ? »). Contre-exemples :
    une vraie réponse, une question vieille d'une heure, un message à elle sans question."""
    asked = [(0, "Hey Sam… je pensais à toi, comment s'est passé ton anniversaire hier ?")]
    assert "anniversaire hier ?" in (pending_question(asked, "re", M) or "")
    assert pending_question(asked, "salut !", M)
    assert pending_question(asked, "bof, pas terrible", M) is None
    assert pending_question(asked, "re", HOUR) is None
    assert pending_question([(0, "Hey Sam, je pensais à toi.")], "re", M) is None


def test_the_reply_prompt_tells_her_her_question_is_still_open(tmp_path):
    """De bout en bout : son message se termine par une question, la personne dit « re » : le prompt de la réponse
    le lui dit, comme un fait (ADR 0154) ; à une vraie réponse, rien."""
    # des phrases différentes (une phrase redite à l'identique ne part plus du tout), une question à chaque fois
    lines = iter(["Hey ! te voilà, ça roule ?", "Coucou ! tu as passé une bonne journée ?", "Et sinon, ton week-end ?",
                  "Ah trop bien, raconte ?"])

    def respond(req):
        if req.role in ("extract", "profile"):
            return LLMResponse("{}")
        return LLMResponse(f"{next(lines, 'Ah ok ?')} [EMOTION:happy:0.4]")

    kernel, clock, llm, _ = build(tmp_path, respond, start=at_paris(2026, 9, 28, 15, 0))

    async def main():
        await boot(kernel)
        await connect(kernel, "user_1", "Adrien")
        await asyncio.sleep(2 * HOUR / 1e6)
        for text in ("salut", "re", "oui super"):
            await (await kernel.perceive(said("user_1", text))).reply
            await asyncio.sleep(60)
        await kernel.stop()

    run_virtual(clock, main)
    prompts = [c.messages[-1].content for c in llm.calls if c.role == "reply"]
    still_open = "son bonjour n'y répond pas encore"
    assert still_open in prompts[1] and "Ne repose pas" not in prompts[1]
    assert still_open not in prompts[2], "contre-exemple : une vraie réponse"


def test_she_never_says_the_same_message_twice_in_a_row(tmp_path):
    """Son initiative, puis, à « re », la même phrase à l'identique (sonde réelle du 2026-10-03) : la redite ne part
    pas — mieux vaut se taire. Contre-exemple : une autre phrase part."""
    same = "Hey Sam, j'espère que tu as pu un peu souffler hier avec tes parents. [EMOTION:hopeful:0.5]"

    def respond(req):
        if req.role in ("extract", "profile"):
            return LLMResponse("{}")
        if req.role == "reply" and "ça va et toi" in req.messages[-1].content:
            return LLMResponse("Ça va, merci ! [EMOTION:happy:0.4]")
        return LLMResponse(same)

    kernel, clock, llm, out = build(tmp_path, respond, start=at_paris(2026, 9, 28, 15, 0))

    async def main():
        await boot(kernel)
        await connect(kernel, "user_1", "Sam")
        await asyncio.sleep(10 * M / 1e6)
        for text in ("re", "ça va et toi"):
            await (await kernel.perceive(said("user_1", text))).reply
            await asyncio.sleep(60)
        await kernel.stop()

    run_virtual(clock, main)
    said_ = [d.text for d in out.items if d.target == "user_1"]
    assert sum("souffler hier" in t for t in said_) == 1, said_
    assert any(t.startswith("Ça va, merci") for t in said_), "contre-exemple : une autre phrase part"


def test_almost_the_same_message_after_a_mere_hey_does_not_go_out(tmp_path):
    """Son initiative « joyeux anniversaire pour tes 30 ans… », puis, à « hey », la même phrase à peine retouchée
    (sonde réelle du 2026-10-03) : elle ne part pas. Contre-exemple : à une vraie phrase, une réponse qui ressemble à
    la précédente reste une réponse (la remarque « CE QUE TU TE RÉPÈTES » s'en charge)."""
    first = "Hey Sam ! joyeux anniversaire pour tes 30 ans, je pense fort à toi aujourd'hui. [EMOTION:happy:0.5]"
    again = "Hey Sam ! joyeux anniv' pour tes 30 ans, je pense fort à toi aujourd'hui. [EMOTION:happy:0.5]"

    def respond(req):
        if req.role in ("extract", "profile"):
            return LLMResponse("{}")
        if req.role == "initiative":
            return LLMResponse(first)
        if "bof" in req.messages[-1].content:
            return LLMResponse(first.replace("Hey", "Oh"))
        return LLMResponse(again)

    kernel, clock, llm, out = build(tmp_path, respond, start=at_paris(2026, 9, 28, 15, 0))

    async def main():
        await boot(kernel)
        await connect(kernel, "user_1", "Sam")
        await asyncio.sleep(10 * M / 1e6)
        for text in ("hey", "bof, pas terrible aujourd'hui"):
            await (await kernel.perceive(said("user_1", text))).reply
            await asyncio.sleep(60)
        await kernel.stop()

    run_virtual(clock, main)
    said_ = [d.text for d in out.items if d.target == "user_1"]
    assert not any("anniv'" in t for t in said_), said_
    assert any(t.startswith("Oh Sam") for t in said_), "contre-exemple : à une vraie phrase, elle répond"


AQUARELLE = ("Coucou, te revoilà. Je dessine à mon bureau depuis un bon moment, une aquarelle qui n'arrive pas à se "
             "décider. Ça va de ton côté ? [EMOTION:happy:0.4]")


def test_what_she_just_said_of_herself_is_quoted():
    """2026-10-14 : « je dessine… une aquarelle », puis à « ça va et toi », « je suis toujours à mon aquarelle ». Ce
    que son dernier message disait d'elle est cité (ses affirmations, sans ses balises) ; pas ses questions, pas ce
    qu'elle dit de l'autre, plus rien une heure après."""
    assert said_of_herself([(0, AQUARELLE)], M) == \
        "Je dessine à mon bureau depuis un bon moment, une aquarelle qui n'arrive pas à se décider."
    assert said_of_herself([(0, AQUARELLE)], 2 * HOUR) is None
    assert said_of_herself([(0, "Et ce shopping, tu as trouvé quelque chose ?")], M) is None
    assert said_of_herself([(0, "Ton frère a l'air content. Tu lui as dit ?")], M) is None
    assert said_of_herself([], M) is None
    long = "J'ai " + "beaucoup " * 60 + "dessiné."
    assert len(said_of_herself([(0, long)], M)) == 200


def test_the_reply_prompt_reminds_her_what_she_already_told(tmp_path):
    """De bout en bout : sa réponse dit ce qu'elle fait ; au tour suivant, le prompt le lui rappelle comme déjà dit."""
    replies = iter([AQUARELLE, "Et ce shopping, tu as trouvé quoi ? [EMOTION:curious:0.4]"])

    def respond(req):
        if req.role == "reply":
            return LLMResponse(next(replies, "D'accord. [EMOTION:calm:0.3]"))
        return LLMResponse("{}" if req.role in ("extract", "profile") else "[SILENCE]")

    kernel, clock, llm, _ = build(tmp_path, respond, start=at_paris(2026, 10, 14, 17, 0))

    async def main():
        await boot(kernel)
        await connect(kernel, "user_1", "Adrien")
        await asyncio.sleep(2 * HOUR / 1e6)
        for text in ("coucou", "ça va et toi je reviens de shopping"):
            await (await kernel.perceive(said("user_1", text))).reply
            await asyncio.sleep(60)
        await kernel.stop()

    run_virtual(clock, main)
    prompts = [c.messages[-1].content for c in llm.calls if c.role == "reply"]
    assert "déjà raconté" not in prompts[0]
    assert "tu lui as déjà raconté « Je dessine à mon bureau depuis un bon moment" in prompts[-1]


def test_three_messages_asking_questions_in_a_row_are_heard():
    """2026-10-14, avec Sonnet : chaque réponse finissait par « …, ou … ? » — un interrogatoire. Trois messages qui
    posent des questions se remarquent ; contre-exemple : un message qui réagit sans question entre deux."""
    asking = [(0, "Et ce shopping, tu as trouvé quelque chose, ou tu as surtout tourné en rond ?"),
              (M, "Des jeans, bien. Un seul ou tu en as pris plusieurs ?"),
              (2 * M, "Voilà ce que je lis. C'est ce sujet-là que tu avais en tête, ou autre chose ? [EMOTION:curious:0.4]")]
    assert phrase("expression.habits.questions") in repeats(asking, 3 * M)
    calm = [asking[0], (M, "Des jeans, valeur sûre. Mission accomplie."), asking[2]]
    assert phrase("expression.habits.questions") not in repeats(calm, 3 * M)


def test_what_she_said_of_herself_earlier_in_the_conversation_is_quoted_too():
    """Trois messages plus tôt, elle traînait dans sa chambre : le rappel le cite encore, le plus récent d'abord ; au
    bout d'une heure, plus rien."""
    said_ = [(0, "Je traînais dans ma chambre sans but."), (M, "Ah, le parking, toujours un enfer."),
             (2 * M, "Moi j'ai relu un chapitre de mon livre.")]
    got = said_of_herself(said_, 3 * M)
    assert got == "Moi j'ai relu un chapitre de mon livre. » ; « Je traînais dans ma chambre sans but."
    assert said_of_herself(said_, 2 * HOUR) is None


def test_her_repetitions_are_counted_on_every_address_her_history_rereads():
    """Adrien a deux adresses dont la liaison est confirmée (son compte et une adresse qu'un opérateur lui a
    reliée) : son historique relit les deux, ses redites aussi. Ce qu'elle lui a dit sur la première (son entrée en
    matière, sa formule) se voit quand elle lui répond sur la seconde. Contre-exemple : quand l'audience n'ouvre pas
    son fil privé, chaque adresse ne relit que le sien."""
    db = SqlDB()
    Thread().create(db, "")
    rows = [(1, 0, "user", "user_1", "salut"), (2, M, "assistant", "user_1", "Yooo, Adrien ! Te voilà ~"),
            (3, 5 * HOUR, "user", "ext_5", "re")]  # après un silence, sur son autre adresse
    db.execute(insert(transcript_c.thread_table()), [
        {"id": i, "at": at, "role": role, "person": who, "text": text, "folded": fold_text(text)}
        for i, at, role, who, text in rows])
    facts = {identity_c.THREAD("ext_5"): ("ext_5", "user_1")}

    def frame(private_ok: bool) -> NS:
        return NS(episode=NS(kind=Kind.REPLY, target="ext_5", attrs={}), audience=NS(private_ok=private_ok),
                  get=lambda ref: facts[ref], env=NS(params_of=lambda *a: None), root=None)

    opened = asyncio.run(_own_openings(None, frame(True), {"store": db}))
    assert opened.said == ("Yooo, Adrien ! Te voilà ~",) and opened.opens
    assert asyncio.run(_own_words(None, frame(True), {"store": db})) == ((M, "Yooo, Adrien ! Te voilà ~"),)
    closed = asyncio.run(_own_openings(None, frame(False), {"store": db}))
    assert closed.said == () and closed.opens
    assert asyncio.run(_own_words(None, frame(False), {"store": db})) == ()


async def test_two_initiatives_can_echo_across_many_replies_only_on_the_right_thread():
    db = SqlDB()
    Thread().create(db, "")
    text = "Est-ce que ton projet avance comme prévu ?"
    ep = NS(target="user_1", kind=Kind.INITIATIVE, attrs={})
    frame = NS(episode=ep, audience=NS(private_ok=True, public=False, room=None),
               get=lambda ref: ("user_1",), env=NS(params_of=lambda *a: None), root=None, now=9 * HOUR)

    def say(i, kind=Kind.INITIATIVE, words=text, **kw):
        db.execute(insert(transcript_c.thread_table()), [
            dict(id=i, at=i * M, role="assistant", person="user_1", text=words, kind=kind) | kw])

    async def marked():
        return await _own_openings(None, frame, {"store": db})

    say(1)
    say(2, person="user_2")
    say(3, room="café")
    say(4, strand="travail")
    say(5, mode="pro")
    for i in range(6, 14):
        say(i, Kind.REPLY)
    assert not (await marked()).refrain
    say(14, words=text.upper())
    opened = await marked()
    assert text in opened.refrain
    assert text in _habits(None, frame, {"own_openings": opened})
    frame.audience.private_ok = False
    assert not (await marked()).refrain
    frame.audience.private_ok = True
    ep.kind = Kind.REPLY
    assert not (await marked()).refrain
