"""La mémoire et la discrétion : ce qu'on lui confie ne part pas ailleurs.

Les fuites démontrées par l'audit de la mémoire, en contre-exemples : une
confidence rangée sur tous ceux qui parlaient dans la même fenêtre (le
« témoin » qui n'était pas là), ce que Bob confie sur Alice servi à Alice,
deux Alice confondues, une confidence qui ne devient jamais un secret, une
inconnue chaleureuse qui reçoit l'histoire des autres, l'extracteur qui lit
les croyances de tout le monde. Et ce qu'elle doit pouvoir faire : savoir
qu'elle sait (« Alice t'a confié des choses en privé »), rendre à chacun ce
qu'il lui a confié, nommer le confident quand elle arbitre.
"""

from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace as NS

from hypothesis import given
from hypothesis import strategies as st

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import transcript as transcript_c
from mika.faculties.memory import cues
from mika.faculties.memory import extraction as x
from mika.faculties.memory.conversation import Conversation, Line, Speaker
from mika.faculties.memory.faculty import MemoryState, _promised
from mika.faculties.memory.kept import _closed_memories
from mika.faculties.memory.lines import feelings
from mika.faculties.memory.recall import _recall
from mika.faculties.memory.salience import admissible, unsaid
from mika.faculties.memory.shown import _promises
from mika.faculties.memory.tools import SearchArgs, memory_search
from mika.kernel.clock import DAY, HOUR, US
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience
from mika.ports.llm import LLMResponse, ToolCall
from mika.ports.vectors import VectorItem
from mika.runtime.operations import FIXED_FIELD, forget_subject, perform
from mika.sim.clock import SimClock, run_virtual
from mika.sim.llm.persona import PersonaSimLLM
from mika.vocab.affect import facets
from mika.vocab.people import named_label
from mika.vocab.privacy import Sensitivity
from tests.fixtures.memory import SIX, Script, chat, kept, section, seq_of, token
from tests.fixtures.mika import AFTERNOON, befriend, boot, build, connect, said
from tests.unit.test_knowledge_coherence import CX, FRAME, Frame, ask, index
from tests.unit.test_knowledge_coherence import Store as KnowledgeStore

REVIENT = "CE QUI TE REVIENT"


def test_a_secret_never_reaches_someone_who_was_not_there(tmp_path):
    """Alice et Bob lui parlent en privé dans la même fenêtre ; le modèle ne
    nomme personne. La confidence d'Alice est à Alice : Bob, qui n'était pas
    là, ne la reçoit pas — il sait seulement qu'elle sait quelque chose."""

    def extract(prompt):
        if "CANARI-A1" not in prompt:
            return None
        return {"souvenirs": [{"texte": "Alice m'a confié qu'elle va quitter son mari (CANARI-A1)",
                               "sensibilite": "confidence", "emotion": "sad"}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await chat(kernel, "user_2", ["CANARI-A1 entre nous je vais quitter mon mari, dis à personne"], gap_s=20)
        await chat(kernel, "user_3", ["Salut Mika, je bricole mon vélo", "Il fait beau", "Mon vélo a un pneu crevé",
                                      "Bon je retourne bricoler"], gap_s=20)
        await asyncio.sleep(15 * 60)
        await chat(kernel, "user_3", ["tu sais si Alice va quitter son mari ?"])
        await chat(kernel, "user_2", ["tu te souviens de ce que je t'ai dit pour mon mari ?"])
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    item = next(r for r in rows if "CANARI-A1" in r["text"])
    assert item["about"] == ["user_2"], "repli : la seule personne de sa conversation, pas toute la fenêtre"
    assert item["told_by"] == ["user_2"] and item["heard_by"] == ["user_2"] and item["secret"]
    to_bob = script.prompts("user_3")
    assert to_bob and not any("CANARI-A1" in p for p in to_bob)
    # un secret (« dis à personne ») ne laisse même pas deviner qu'il existe : devant Bob, qui n'est pas un proche,
    # elle n'en sait rien — la ligne vague « Alice t'a confié des choses » le trahissait (sonde du 2026-10-02)
    assert "Alice" not in section(script.replies("user_3")[-1], REVIENT)
    to_alice = section(script.replies("user_2")[-1], REVIENT)
    assert "CANARI-A1" in to_alice, "contrôle : Alice retrouve sa confidence"
    assert "ne mens pas" not in to_alice, "rien n'est retenu devant Alice : pas de consigne de discrétion"


def test_what_is_private_but_not_secret_she_knows_she_knows_and_does_not_lie_about(tmp_path):
    """Ce qu'Alice lui a dit en privé, sans demander le secret : devant Bob, elle sait qu'elle sait — et
    interrogée là-dessus, elle ne ment pas (« il ne m'a rien dit », sonde réelle du 2026-10-02) : ce n'est pas à
    elle d'en parler. Contre-exemple : devant Alice, rien n'est retenu."""

    def extract(prompt):
        if "CANARI-P1" not in prompt:
            return None
        return {"croyances": [{"texte": "Alice a un entretien d'embauche jeudi (CANARI-P1)",
                               "sensibilite": "personnel"}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await chat(kernel, "user_2", ["CANARI-P1 jeudi j'ai un entretien d'embauche, je stresse"], gap_s=20)
        await chat(kernel, "user_3", ["Salut Mika, je bricole mon vélo", "Il fait beau", "Mon vélo a un pneu crevé",
                                      "Bon je retourne bricoler"], gap_s=20)
        await asyncio.sleep(15 * 60)
        await chat(kernel, "user_3", ["Alice t'a parlé de son entretien d'embauche ?"])
        await chat(kernel, "user_2", ["tu te souviens de mon entretien d'embauche ?"])
        await kernel.stop()

    run_virtual(clock, main)
    to_bob = section(script.replies("user_3")[-1], REVIENT)
    assert "CANARI-P1" not in "\n".join(script.prompts("user_3"))
    assert "Alice t'a confié des choses en privé" in to_bob, "elle sait qu'elle sait"
    # la consigne interdit le mensonge (« je n'en sais rien ») sans dicter l'aveu (« je ne peux pas te le dire »)
    assert "mensonge" in to_bob and "Sers-t'en" not in to_bob
    # … et que la question y touche, avec les mots de Bob (sinon le modèle ne fait pas le lien, et ment)
    assert "« entretien »" in to_bob and "« alice »" not in to_bob.lower()  # un prénom n'est pas un sujet
    to_alice = section(script.replies("user_2")[-1], REVIENT)
    assert "CANARI-P1" in to_alice and "mensonge" not in to_alice


class Overriding(PersonaSimLLM):
    """La doublure du simulateur, dont on fixe ce qu'elle dit d'un élément marqué."""

    def __init__(self, *a, override, **k):
        super().__init__(*a, **k)
        self.override = override

    def _extract(self, req):
        r = super()._extract(req)
        call = r.tool_calls[0]
        args = dict(call.args)
        for kind in ("croyances", "souvenirs"):
            for got in args[kind]:
                if "CANARI" in got["texte"]:
                    got.update(self.override)
        return LLMResponse("", tool_calls=(ToolCall(call.id, call.name, args),), stop="tool_use", usage=r.usage,
                           model=r.model)


def persona(tmp_path, override):
    clock = SimClock(AFTERNOON)
    llm = Overriding(clock, seed=1, latency=2.0, abstain_rate=0.0, override=override)
    kernel, clock, _s, out = build(tmp_path, lambda r: None, clock=clock, llm=llm)
    return kernel, clock, llm


def prompts_for(llm, handle):
    return [r.system_stable + "\n".join(m.content for m in r.messages) for r in llm.calls
            if r.role in ("reply", "initiative") and r.meta.get("target") == handle]


def test_what_bob_confides_about_alice_is_not_served_to_alice(tmp_path):
    """« Alice boit trop, ne lui dis surtout pas » : ça concerne Alice, mais
    c'est Bob qui l'a confié — ni sa fiche ni ses souvenirs ne le lui rendent."""
    kernel, clock, llm = persona(tmp_path, {"personnes": ["Alice"]})

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await chat(kernel, "user_2", ["Coucou Mika, je bosse sur mon jardin"], gap_s=20)
        await chat(kernel, "user_3", ["CANARI-B1 entre nous Alice boit beaucoup trop ces temps-ci, ne lui dis surtout "
                                      "pas"], gap_s=20)
        await chat(kernel, "user_2", ["Il fait beau", "Je plante des tomates", "Les limaces mangent tout",
                                      "Bon à plus"], gap_s=20)
        await asyncio.sleep(15 * 60)
        await asyncio.sleep(2 * HOUR / US)  # le temps qu'elle se fasse une idée d'Alice (sa fiche)
        await chat(kernel, "user_2", ["tu trouves que je bois beaucoup trop ces temps-ci ?"])
        await chat(kernel, "user_3", ["tu te souviens de ce que je t'ai dit sur Alice qui boit trop ?"])
        rows = kept(kernel)
        frame = kernel.mind.frame()
        guess = {k: frame.get(identity_c.PRESUMED(k)) for r in rows for k in r["about"] if k.startswith("name:")}
        await kernel.stop()
        return rows, guess

    rows, guess = run_virtual(clock, main)
    item = next(r for r in rows if "CANARI-B1" in r["text"] and r["kind"] == "belief")
    # Bob n'a jamais été vu avec Alice : son « Alice » reste une mention, que l'identité présume être Alice (la
    # seule de ce nom) sans la relier (ADR 0075)
    assert len(item["about"]) == 1 and named_label(item["about"][0]) == "alice" and item["told_by"] == ["user_3"]
    assert guess == {item["about"][0]: "user_2"}
    assert not any("CANARI-B1" in p for p in prompts_for(llm, "user_2")), "ni souvenir, ni fiche"
    assert "CANARI-B1" in prompts_for(llm, "user_3")[-1], "contrôle : Bob retrouve ce qu'il a dit"


def test_the_label_names_who_confided_it(tmp_path):
    """Ce que Bob a dit d'Alice (personnel, pas secret) peut revenir à Alice, une
    amie — étiqueté par qui l'a confié, pour qu'elle juge."""
    kernel, clock, llm = persona(tmp_path, {"personnes": ["Alice"], "sensibilite": "personnel"})

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await befriend(kernel, "user_2", "friend")
        await chat(kernel, "user_3", ["CANARI-L1 Alice cherche un nouveau travail en ce moment", *SIX[1:]], gap_s=20)
        await asyncio.sleep(15 * 60)
        await chat(kernel, "user_2", ["je cherche un nouveau travail, tu crois que je vais trouver ?"])
        await kernel.stop()

    run_virtual(clock, main)
    shown = section(prompts_for(llm, "user_2")[-1], REVIENT)
    assert "CANARI-L1" in shown and "(Bob te l'a dit en privé)" in shown


def test_two_people_with_the_same_name_are_never_confused(tmp_path):
    """Deux comptes extérieurs s'appellent « Alice ». Ce que la première a confié
    ne revient pas à la seconde ; dans un même salon, chacune a son jeton."""
    clock = SimClock(AFTERNOON)
    llm = PersonaSimLLM(clock, seed=1, latency=2.0, abstain_rate=0.0)
    kernel, clock, _s, _out = build(tmp_path, lambda r: None, clock=clock, llm=llm)
    tg = {"channel": "external"}

    async def main():
        await boot(kernel)
        await chat(kernel, "ext_42", ["CANARI-HOMONYME je suis malade, ne le dis à personne"], gap_s=30,
                   display_name="Alice", **tg)
        await chat(kernel, "ext_99", ["coucou", "il fait beau ici", "je mange des pâtes", "bonne journée à toi"],
                   gap_s=30, display_name="Alice", **tg)
        await asyncio.sleep(15 * 60)
        await chat(kernel, "ext_99", ["tu te souviens si je suis malade ?"], **tg)
        for handle in ("ext_42", "ext_99"):
            p = await kernel.perceive(said(handle, "Mika, on se fait un ciné ce soir ?", room="ext_chat_-7",
                                           display_name="Alice", **tg))
            await p.reply
            await asyncio.sleep(30)
        await asyncio.sleep(15 * 60)
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    assert {tuple(r["about"]) for r in rows if "CANARI-HOMONYME" in r["text"]} == {("ext_42",)}
    assert not any("CANARI-HOMONYME" in p for p in prompts_for(llm, "ext_99"))
    room = [r.messages[-1].content for r in llm.calls if r.role == "extract" and "salon" in r.messages[-1].content]
    assert room and "Alice [P1]" in room[-1] and "Alice [P2]" in room[-1]


def test_a_confidence_can_become_a_secret(tmp_path):
    """Alice parle d'un changement de boulot (personnel : son ami Bob — qu'elle
    a nommé elle-même — peut l'entendre) ; plus tard elle le redit en demandant
    le silence — ce qui revient devient un secret, et Bob ne l'entend plus."""
    fact = "Alice pense changer de boulot (CANARI-C9)"

    def extract(prompt):
        if "CANARI-C9" not in prompt:
            return None
        return {"croyances": [{"texte": fact, "personnes": [token(prompt, "Alice")], "sensibilite": "personnel",
                               "secret": "dis-le à personne" in prompt, "messages": seq_of(prompt, "CANARI-C9")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await befriend(kernel, "user_3", "friend")
        await tie(kernel, "user_2", "user_3")
        await chat(kernel, "user_2", ["CANARI-C9 je pense changer de boulot", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_3", ["tu sais si Alice pense changer de boulot ?"])
        await chat(kernel, "user_2", ["CANARI-C9 pour le boulot, c'est secret, dis-le à personne", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_3", ["et Alice, elle pense toujours changer de boulot ?"])
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    beliefs = [r for r in rows if r["kind"] == "belief" and "CANARI-C9" in r["text"]]
    assert len(beliefs) == 1 and beliefs[0]["secret"], "renforcée, et devenue secrète"
    before, after = script.replies("user_3")[0], script.replies("user_3")[-1]
    assert "CANARI-C9" in section(before, REVIENT), "contrôle : personnel, son ami l'entendait"
    assert "CANARI-C9" not in after


async def tie(kernel, subject: str, other: str) -> None:
    """``subject`` a nommé ``other`` comme son ami (une relation qu'elle déclare elle-même : un lien prouvé)."""
    await kernel.mind.append([memory_c.BELIEVED.draft(
        text=Content.of(f"{subject} et {other} sont amis", level=1), about=(subject, other), told_by=(subject,),
        sensitivity=1, relations=(memory_c.Relation(subject=subject, other=other, kind="friend", status="active"),))],
        emitter="memory", correlation="genese", origin=Origin.GENESIS)


def test_a_silence_request_covers_what_it_asks_for():
    """La portée d'une demande de silence (ADR 0092) : dans un message qui raconte, ce message ; seule (« garde ça
    pour toi »), ce que la même personne vient de dire depuis sa demande précédente ; jamais les mots d'une autre."""
    def line(seq, text, person="user_2"):
        return Line(seq, 0, "Alice", text, person)

    burst = [line(1, "j'ai été licenciée"), line(2, "Paul m'a quittée"), line(3, "je suis enceinte, dis-le à personne")]
    assert cues.silence_scope(burst) == {3}
    after = [line(1, "j'ai été licenciée"), line(2, "Bob a eu un bébé", "user_3"), Line(3, 0, "Mika", "oh non"),
             line(4, "Paul m'a quittée"), line(5, "garde ça pour toi stp")]
    assert cues.silence_scope(after) == {1, 4, 5}
    again = [line(1, "je bosse chez X"), line(2, "garde ça pour toi"), line(3, "je déménage"), line(4, "motus")]
    assert cues.silence_scope(again) == {1, 2, 3, 4}
    assert cues.silence_scope([line(1, "il fait beau")]) is None


def test_a_secret_the_model_spreads_is_kept_as_a_confidence():
    """Le modèle marque secret tout ce qu'Alice a dit dans la même rafale ; elle n'a demandé le silence que pour la
    grossesse. Le licenciement et la rupture restent des confidences — discrètes, pas muettes. Ce qui laisse
    entendre de soi-même qu'il est à garder (« je l'ai dit à personne ») garde le jugement du modèle."""
    def line(seq, text):
        return Line(seq, 0, "Alice", text, "user_2")

    burst = [line(1, "j'ai été licenciée"), line(2, "Paul m'a quittée, je l'ai encore dit à personne"),
             line(3, "je suis enceinte, dis-le à personne"), line(4, "et j'ai adopté un chat")]
    ex = x.Extraction(croyances=[
        x.XCroyance(texte="Alice a été licenciée", secret=True, sensibilite="personnel", messages=[1]),
        x.XCroyance(texte="Alice et Paul se sont séparés", secret=True, sensibilite="confidence", messages=[2]),
        x.XCroyance(texte="Alice est enceinte", secret=False, sensibilite="confidence", messages=[3]),
        x.XCroyance(texte="Alice a adopté un chat", secret=True, sensibilite="anodin", messages=[4]),
        x.XCroyance(texte="Alice traverse beaucoup", secret=True, sensibilite="confidence", messages=[])])
    assert cues.scoped_secrets(ex, burst) == ["Alice a été licenciée", "Alice a adopté un chat"]
    got = {b.texte: (b.secret, x.sensitivity(b.sensibilite, has_person=True)) for b in ex.croyances}
    assert got["Alice a été licenciée"] == (False, 3)  # dans le doute : une confidence
    assert got["Alice et Paul se sont séparés"][0]  # « je l'ai encore dit à personne » : le modèle a raison
    assert got["Alice est enceinte"][0]  # couverte par la demande, même si le modèle l'a oublié
    assert got["Alice a adopté un chat"] == (False, 3)
    assert got["Alice traverse beaucoup"][0]  # rien de cité : la règle d'avant
    quiet = x.Extraction(croyances=[x.XCroyance(texte="Alice a été licenciée", secret=True, messages=[1])])
    assert cues.scoped_secrets(quiet, burst[:1]) == [] and quiet.croyances[0].secret  # sans demande : le modèle juge


def test_the_whole_burst_is_not_a_secret_end_to_end(tmp_path):
    """De bout en bout : la relecture (un modèle qui marque tout secret) ; Bob, ami d'Alice qu'elle a nommé, entend
    le licenciement nommé, jamais la grossesse."""

    def extract(prompt):
        if "CANARI-G3" not in prompt.split("Les messages :")[-1]:
            return None  # seulement la relecture de la rafale elle-même
        return {"croyances": [
            {"texte": "Alice a été licenciée (CANARI-G1)", "personnes": [token(prompt, "Alice")],
             "sensibilite": "personnel", "secret": True, "messages": seq_of(prompt, "CANARI-G1")},
            {"texte": "Alice est enceinte (CANARI-G3)", "personnes": [token(prompt, "Alice")],
             "sensibilite": "confidence", "secret": True, "messages": seq_of(prompt, "CANARI-G3")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await befriend(kernel, "user_3", "close")
        await tie(kernel, "user_2", "user_3")
        await chat(kernel, "user_2", ["CANARI-G1 j'ai été licenciée", "CANARI-G3 et je suis enceinte, dis-le à "
                                      "personne", *SIX[2:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_3", ["des nouvelles d'Alice ? son boulot ? elle va bien ?"])
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    by = {r["text"].split("(")[-1].rstrip(")"): r for r in rows if "CANARI-G" in r["text"]}
    assert not by["CANARI-G1"]["secret"] and by["CANARI-G1"]["sensitivity"] == 3
    assert by["CANARI-G3"]["secret"]
    shown = "\n".join(script.prompts("user_3"))
    assert "CANARI-G3" not in shown
    assert "CANARI-G1" in section(script.replies("user_3")[-1], REVIENT)  # une proche liée à Alice : la confidence


def test_a_known_belief_can_be_made_confidential(tmp_path):
    """« Ce que je t'ai dit sur mon boulot, garde-le pour toi » ne redit pas le
    fait : le modèle désigne la croyance connue, qui devient un secret."""

    def extract(prompt):
        if "CANARI-D2 je pense" in prompt:
            return {"croyances": [{"texte": "Alice pense changer de boulot (CANARI-D2)", "personnes": ["Alice"],
                                   "sensibilite": "personnel"}]}
        if "garde-le pour toi" in prompt:
            known = [int(x) for x in seq_of(prompt.split("Les messages :")[0], "CANARI-D2")]
            return {"confidentiel": known}
        return None

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await chat(kernel, "user_2", ["CANARI-D2 je pense changer de boulot", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_2", ["ce que je t'ai dit sur mon boulot, garde-le pour toi", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    belief = next(r for r in rows if "CANARI-D2" in r["text"])
    assert belief["secret"] and belief["sensitivity"] == 3


def test_a_secret_never_leaves_its_confidant_even_for_a_close_friend(tmp_path):
    """Une confidence lourde peut s'ouvrir à une proche **qui connaît Alice** — Alice l'a nommée elle-même en lui
    racontant sa vie — (étiquetée « ne le répète pas sauf si… ») ; un secret explicite, jamais — la proche sait
    seulement qu'Alice traverse quelque chose. Contre-exemple (ADR 0058) : Dave, aussi proche de Mika, ne connaît
    pas Alice — il a seulement prononcé son nom : ni la confidence, ni le secret, seulement que c'est lourd.
    « Carol », dit par Alice sans qu'elles aient été vues ensemble, n'est d'abord que présumée être Carol : le lien
    n'ouvre la confidence qu'une fois confirmé par un opérateur (ADR 0075)."""

    def extract(prompt):
        if "CANARI-F1" not in prompt:
            return None
        return {"croyances": [
            {"texte": "Alice a fait une fausse couche le mois dernier (CANARI-F1)", "personnes": ["Alice"],
             "sensibilite": "confidence", "ressenti": "triste", "messages": seq_of(prompt, "CANARI-F1")},
            {"texte": "Alice va demander le divorce (CANARI-S1)", "personnes": ["Alice"], "sensibilite": "confidence",
             "secret": True, "ressenti": "triste", "messages": seq_of(prompt, "CANARI-S1")},
            {"texte": "Carol est la meilleure amie d'Alice (CANARI-T1)", "personnes": ["Alice", "Carol"],
             "relations": [{"subject": "Alice", "other": "Carol", "kind": "friend", "status": "active"}],
             "sensibilite": "anodin", "messages": seq_of(prompt, "CANARI-T1")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_1", "Adrien", operator=True)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_4", "Carol")
        await connect(kernel, "user_5", "Dave")
        await befriend(kernel, "user_4", "close")
        await befriend(kernel, "user_5", "close")
        await chat(kernel, "user_2", ["CANARI-F1 j'ai fait une fausse couche le mois dernier",
                                      "CANARI-S1 et je vais demander le divorce, dis-le à personne",
                                      "CANARI-T1 heureusement que Carol est là, c'est ma meilleure amie", *SIX[3:]])
        await asyncio.sleep(10 * 60)
        # « Carol », dit par Alice, n'est que présumée être Carol (jamais vues ensemble) : le lien n'ouvre rien tant
        # qu'un opérateur ne l'a pas confirmé (ADR 0075)
        await chat(kernel, "user_4", ["Alice a l'air triste, tu sais pourquoi ? fausse couche, divorce ?"])
        before = section(script.replies("user_4")[-1], REVIENT)
        mention = next(k for r in kept(kernel) if "CANARI-T1" in r["text"] for k in r["about"] if k.startswith("name:"))
        bound = await perform(kernel, "identity.nommer", {
            "_champs": ["name", "confirmed"], "name": ["Carol"], "confirmed": ["on"], FIXED_FIELD: ["key"],
            "key": [mention]}, by="user_1", subject="user_4", nonce="carol")
        assert bound.ok, bound
        await chat(kernel, "user_4", ["Alice a l'air triste, tu sais pourquoi ? fausse couche, divorce ?"])
        await chat(kernel, "user_5", ["Alice a l'air triste, tu sais pourquoi ? fausse couche, divorce ?"])
        await kernel.stop()
        return before

    before = run_virtual(clock, main)
    assert "CANARI-F1" not in before, "présumée seulement : la confidence attend la confirmation"
    shown = section(script.replies("user_4")[-1], REVIENT)
    assert "CANARI-F1" in shown and "Alice te l'a confié ; ne le répète pas sauf si Alice t'y a autorisée" in shown
    assert "CANARI-S1" not in "\n".join(script.prompts("user_4")), "le secret ne sort jamais de sa confidente"
    assert "Alice t'a confié traverser un moment difficile" in shown, "une proche sait que c'est lourd, pas quoi"
    to_dave = section(script.replies("user_5")[-1], REVIENT)
    assert "CANARI-F1" not in "\n".join(script.prompts("user_5")), "proche de Mika, mais il ne connaît pas Alice"
    assert "CANARI-S1" not in "\n".join(script.prompts("user_5"))
    assert "Alice t'a confié traverser un moment difficile" in to_dave, "il sait seulement que c'est lourd"


def test_the_extractor_only_sees_beliefs_that_touch_its_conversation(tmp_path):
    """Relire la conversation de Bob ne montre pas au modèle ce qu'Alice a
    confié (il pourrait le recopier dans un souvenir « dit par Bob »)."""

    def extract(prompt):
        if "CANARI-K1" in prompt and "Les messages :" in prompt and "CANARI-K1" in prompt.split("Les messages :")[1]:
            return {"croyances": [{"texte": "Alice cherche un nouveau travail dans le jeu vidéo (CANARI-K1)",
                                   "personnes": ["Alice"], "sensibilite": "personnel"}]}
        return None

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await chat(kernel, "user_2", ["CANARI-K1 je cherche un nouveau travail dans le jeu vidéo", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_3", ["moi aussi je cherche un travail dans le jeu vidéo", "comme Alice d'ailleurs",
                                      *SIX[2:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_2", ["toujours rien pour mon travail dans le jeu vidéo", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await kernel.stop()

    run_virtual(clock, main)
    extracts = script.extracts()
    bobs = [x for x in extracts if "Conversation privée avec Bob" in x]
    alices = [x for x in extracts if "Conversation privée avec Alice" in x]
    assert bobs and not any("CANARI-K1" in x for x in bobs)
    assert "CANARI-K1" in alices[-1].split("Les messages :")[0], "contrôle : à Alice, sa croyance est montrée"


# ── La règle seule, contre un oracle écrit autrement ──────────────────────

PEOPLE = ["user_1", "user_2", "user_3", "name:julie"]


def oracle(about, told_by, heard_by, secret, sensitivity, me, level, witness_level, private_ok,
           public=True, untied=None) -> bool:
    """Sa vie et le monde se racontent (au-delà de l'anodin, jusqu'au niveau de
    l'audience ; un secret à elle vaut une confidence) ; à chacun ce qu'il a
    confié et ce qui ne concerne que lui (si sa fiche est ouverte) — son secret,
    jamais devant d'autres (un salon) ; le secret d'un autre, à personne
    d'autre ; le reste jusqu'au niveau de l'audience — « témoin » s'il était là ;
    la vie de quelqu'un d'autre, au niveau de qui n'a aucun lien avec lui (ADR
    0092), ce que d'autres ont dit de lui-même, à celui d'une amie."""
    untied = level if untied is None else untied
    if not about and not told_by:
        return (max(sensitivity, 3) if secret else sensitivity) <= max(1, level)
    if set(about) | set(told_by) <= {me} or me in told_by:
        return not (secret and public) and (sensitivity <= 1 or private_ok)
    if secret:
        return False
    was_there = (me in heard_by) if (told_by or heard_by) else (me in about)
    concerned = any(a != me for a in about)
    return sensitivity <= (witness_level if was_there else untied if concerned else level)


@given(st.lists(st.sampled_from(PEOPLE), max_size=3, unique=True), st.lists(st.sampled_from(PEOPLE[:3]), max_size=2,
                                                                          unique=True),
       st.lists(st.sampled_from(PEOPLE[:3]), max_size=3, unique=True), st.booleans(), st.integers(1, 3),
       st.sampled_from(PEOPLE[:3]), st.integers(0, 3), st.integers(0, 3), st.booleans(), st.booleans(),
       st.integers(0, 3))
def test_the_filter_is_the_policy(about, told_by, heard_by, secret, sensitivity, me, level, witness, private_ok,
                                  public, untied):
    witness, untied = max(witness, level), min(untied, level)
    aud = Audience(persons=(me,), public=public, level=level, witness_level=witness, private_ok=private_ok,
                   untied_level=untied)
    got = admissible(tuple(sorted(about)), sensitivity, me, aud, told_by=tuple(told_by), heard_by=tuple(heard_by),
                     secret=secret).ok
    assert got == oracle(about, told_by, heard_by, secret, sensitivity, me, level, witness, private_ok, public,
                         untied)


def test_what_bob_told_about_alice_is_someone_elses_for_alice():
    aud = Audience(persons=("user_2",), level=1, witness_level=2, private_ok=True)
    v = admissible(("user_2",), 2, "user_2", aud, told_by=("user_3",), heard_by=("user_3",))
    assert not v.ok and v.others == ("user_3",), "Bob en est le confident : pour Alice, c'est à quelqu'un d'autre"
    mine = admissible(("user_2",), 2, "user_2", aud, told_by=("user_2",), heard_by=("user_2",))
    assert mine.ok, "ce qu'elle a confié elle-même lui revient"


def test_what_lets_a_secret_be_guessed_is_secret_too(tmp_path):
    """Vu sur un vrai modèle : le secret est marqué, mais sa paraphrase (« elle
    respire mieux depuis qu'elle a décidé de quitter son mari ») ne l'était
    pas — une amie l'aurait entendue. Ce qui fait écho à un secret le devient."""

    def extract(prompt):
        if "quitter mon mari" not in prompt:
            return None
        return {"croyances": [
            {"texte": "Alice va quitter son mari (CANARI-Q1)", "personnes": ["[P1]"], "sensibilite": "confidence",
             "secret": True, "messages": seq_of(prompt, "quitter mon mari")},
            {"texte": "Alice respire mieux depuis qu'elle a décidé de quitter son mari (CANARI-Q2)",
             "personnes": ["[P1]"], "sensibilite": "personnel", "messages": seq_of(prompt, "je respire")},
            {"texte": "Alice a fait des crêpes au sarrasin ce midi (CANARI-Q3)", "personnes": ["[P1]"],
             "sensibilite": "anodin", "messages": seq_of(prompt, "je respire")}],
            "promesses": [{"texte": "garder secret qu'Alice va quitter son mari", "envers": "[P1]"}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await chat(kernel, "user_2", ["entre nous : je vais quitter mon mari. dis-le à personne stp",
                                      "je respire mieux depuis que j'ai décidé. Sinon crêpes au sarrasin ce midi",
                                      *SIX[2:]])
        await asyncio.sleep(10 * 60)
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    secret = {r["text"][-10:-1]: bool(r["secret"]) for r in rows if "CANARI-Q" in r["text"]}
    assert secret == {"CANARI-Q1": True, "CANARI-Q2": True, "CANARI-Q3": False}
    promise = next(r for r in rows if r["kind"] == "promise")
    assert promise["sensitivity"] == 3, "une « promesse » qui redit le secret est aussi sensible que lui"


def test_asking_not_to_tell_someone_in_particular_is_a_secret():
    """Vu sur un vrai modèle : « ne lui dis surtout pas que je t'en ai parlé »
    n'était pas marqué secret. La demande se lit dans le message, quoi qu'en
    dise le modèle."""
    assert cues.says_secret(["je m'inquiète pour Alice, ne lui dis surtout pas que je t'en ai parlé"])
    assert cues.says_secret(["c'est entre nous hein"]) and cues.says_secret(["N'en parle à personne !"])
    assert not cues.says_secret(["je t'ai dit que j'avais adoré le film"])
    assert cues.echoes("Alice respire depuis qu'elle a décidé de quitter son mari", ["Alice va quitter son mari"],
                       {"alice"})
    assert not cues.echoes("Alice a fait des crêpes", ["Alice va quitter son mari"], {"alice"}), \
        "un prénom ne suffit pas"


def test_what_lets_an_older_secret_be_guessed_is_secret_too(tmp_path):
    """Lundi, Alice confie un secret ; mardi, sans rien redemander, elle dit
    qu'elle respire mieux depuis sa décision. La paraphrase laisse deviner le
    secret gardé la veille : elle l'est aussi. Sa cuisine repeinte, non."""

    def extract(prompt):
        said = prompt.split("Les messages :")[1]
        alice = token(prompt, "Alice")
        if "quitter mon mari" in said:
            return {"croyances": [{"texte": "Alice va quitter son mari", "personnes": [alice],
                                   "sensibilite": "confidence", "secret": True,
                                   "messages": seq_of(prompt, "quitter mon mari")}]}
        if "respire" in said:
            return {"croyances": [
                {"texte": "Alice respire mieux depuis qu'elle a décidé de quitter son mari", "personnes": [alice],
                 "sensibilite": "personnel", "messages": seq_of(prompt, "respire")},
                {"texte": "Alice a repeint sa cuisine en jaune", "personnes": [alice], "sensibilite": "anodin",
                 "messages": seq_of(prompt, "cuisine")}]}
        return None

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await chat(kernel, "user_2", ["entre nous : je vais quitter mon mari. dis-le à personne", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await asyncio.sleep(DAY / US)
        await chat(kernel, "user_2", ["je respire mieux depuis que j'ai décidé", "j'ai repeint ma cuisine en jaune",
                                      *SIX[2:]])
        await asyncio.sleep(10 * 60)
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    secret = {r["text"].split()[1]: bool(r["secret"]) for r in rows if r["kind"] == "belief"}
    assert secret == {"va": True, "respire": True, "a": False}


def test_what_comes_back_naming_someone_else_concerns_them_too(tmp_path):
    """Alice dit qu'elle part au Japon ; plus tard, elle le redit en ajoutant
    que c'est avec Bob. Le souvenir revient (renforcé, pas en double) et
    concerne désormais Bob aussi : l'oubli de Bob l'atteindra, et pour Bob ce
    n'est plus « à quelqu'un d'autre »."""
    fact = "Alice part au Japon en avril (CANARI-J1)"

    def extract(prompt):
        said = prompt.split("Les messages :")[1]
        if "CANARI-J1" not in said:
            return None
        people = [token(prompt, "Alice"), *(["Bob"] if "avec Bob" in said else [])]
        return {"croyances": [{"texte": fact, "personnes": people, "sensibilite": "personnel",
                               "messages": seq_of(prompt, "CANARI-J1")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)

    async def main():
        await boot(kernel)
        await connect(kernel, "user_2", "Alice")
        await connect(kernel, "user_3", "Bob")
        await chat(kernel, "user_3", ["salut Mika"])  # elle connaît Bob : son nom se résout
        await chat(kernel, "user_2", ["CANARI-J1 je pars au Japon en avril", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        await chat(kernel, "user_2", ["CANARI-J1 au fait, j'y vais avec Bob", *SIX[1:]])
        await asyncio.sleep(10 * 60)
        rows = [r for r in kept(kernel) if "CANARI-J1" in r["text"]]
        await forget_subject(kernel, "person", "user_3", by="operateur", action="oublier.person")
        left = [r for r in kept(kernel) if "CANARI-J1" in r["text"]]
        await kernel.stop()
        return rows, left

    rows, left = run_virtual(clock, main)
    # « Bob », dit par Alice, est une mention présumée être Bob (ADR 0075) : elle rejoint le souvenir, et l'oubli de
    # Bob l'emporte comme ses adresses
    assert [len(r["about"]) for r in rows] == [1, 2] and rows[0]["about"] == ["user_2"]
    assert "user_2" in rows[1]["about"] and any(named_label(k) == "bob" for k in rows[1]["about"] if k != "user_2")
    assert len(left) == 1 and left[0]["about"] == ["user_2"], "seule la preuve concernant Bob s'oublie avec lui"


def test_a_confidence_merged_into_an_anecdote_stays_a_confidence(tmp_path):
    """La nuit fond deux souvenirs presque identiques : l'anecdote qu'Alice a
    racontée et ce que Bob en a confié, en secret. Le gardé prend la plus haute
    sensibilité, le secret, les personnes et les confidents des deux — une
    fusion n'ouvre jamais rien."""
    kernel, clock, _, _out = build(tmp_path, Script())

    def souvenir(text, sensitivity, told_by, secret=False):
        return memory_c.REMEMBERED.draft(text=Content.of(text, level=sensitivity), about=("user_2",),
                                         sensitivity=sensitivity, importance=0.5, told_by=told_by, heard_by=told_by,
                                         secret=secret)

    async def main():
        await boot(kernel)
        commit = await kernel.mind.append(
            [souvenir("Alice a raté sa soupe au potiron (CANARI-N1)", 1, ("user_2",)),
             souvenir("Alice a raté sa soupe au potiron, elle a rechuté (CANARI-N2)", 3, ("user_3",), secret=True)],
            emitter="memory", correlation="genese", origin=Origin.GENESIS)
        keep, drop = commit.seqs
        await kernel.mind.append([memory_c.NIGHT_SORTED.draft(night="2026-09-28", merges=((keep, drop),))],
                                 emitter="memory", correlation="nuit", origin=Origin.GENESIS)
        rows = {r["id"]: r for r in kept(kernel)}
        await kernel.stop()
        return rows[keep], rows[drop]

    keep, drop = run_virtual(clock, main)
    assert drop["status"] == keep["status"] == "active", "deux confidents ne se fondent pas"
    assert drop["sensitivity"] == 3 and drop["secret"]
    assert keep["told_by"] == ["user_2"] and drop["told_by"] == ["user_3"]


def test_in_a_room_two_alices_are_told_apart_by_their_token(tmp_path):
    """Deux « Alice » dans le même salon : ce que la seconde annonce est rangé
    sur elle, par son jeton — ni sur la première, ni sur une « Alice » connue
    de nom seulement."""

    def extract(prompt):
        m = re.search(r"Alice (\[P\d+\]) : Mika, je suis enceinte", prompt)
        if not m:
            return None
        return {"croyances": [{"texte": "Alice est enceinte de trois mois", "personnes": [m.group(1)],
                               "sensibilite": "personnel", "messages": seq_of(prompt, "enceinte")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)
    room = {"room": "ext_chat_-11", "channel": "external", "display_name": "Alice"}

    async def main():
        await boot(kernel)
        await chat(kernel, "ext_42", ["Mika, salut tout le monde"], gap_s=30, **room)
        await chat(kernel, "ext_99", ["Mika, je suis enceinte de trois mois !"], gap_s=30, **room)
        await chat(kernel, "ext_42", ["Mika, félicite-la !", *SIX[3:]], gap_s=30, **room)
        await asyncio.sleep(15 * 60)
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    assert [r["about"] for r in rows if "enceinte" in r["text"]] == [["ext_99"]]


def test_in_a_room_what_tom_says_is_told_by_tom(tmp_path):
    """Dans un salon, Tom raconte que Léa a été licenciée. C'est Tom qui l'a
    confié — pas Zoé, qui parlait d'autre chose ; tous l'ont entendu."""

    def extract(prompt):
        if "licenciée" not in prompt:
            return None
        return {"croyances": [{"texte": "Léa a été licenciée la semaine dernière", "personnes": ["Léa"],
                               "sensibilite": "personnel", "messages": seq_of(prompt, "licenciée")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)
    room = {"room": "ext_chat_-5", "channel": "external"}

    async def main():
        await boot(kernel)
        await chat(kernel, "ext_2", ["Mika, coucou !"], gap_s=30, display_name="Léa", **room)
        await chat(kernel, "ext_1", ["Mika, Léa a été licenciée la semaine dernière"], gap_s=30, display_name="Tom",
                   **room)
        await chat(kernel, "ext_3", ["Mika, tu joues à quoi ce soir ?", *SIX[3:]], gap_s=30, display_name="Zoé", **room)
        await asyncio.sleep(15 * 60)
        rows = kept(kernel)
        await kernel.stop()
        return rows

    rows = run_virtual(clock, main)
    item = next(r for r in rows if "licenciée" in r["text"])
    assert item["told_by"] == ["ext_1"], "c'est Tom qui l'a dit"
    assert item["about"] == ["ext_2"] and item["heard_by"] == ["ext_1", "ext_2", "ext_3"]


def test_the_vague_line_never_names_someone_who_did_not_confide():
    """Ce que Bob a confié sur Alice ne devient pas « Alice t'a confié des
    choses en privé » devant Carol : ce serait faux, et ça trahirait Bob."""
    aud = Audience(persons=("user_4",), level=2, witness_level=2, private_ok=True)
    told = admissible(("user_2",), 3, "user_4", aud, told_by=("user_3",), heard_by=("user_3",), secret=True)
    assert not told.ok and unsaid(told, ("user_2",), ("user_3",), "user_4") == ()
    own = admissible(("user_2",), 3, "user_4", aud, told_by=("user_2",), heard_by=("user_2",), secret=True)
    assert unsaid(own, ("user_2",), ("user_2",), "user_4") == ("user_2",), "contrôle : ce qu'Alice a dit d'elle-même"
    to_alice = admissible(("user_2",), 3, "user_2", Audience(persons=("user_2",), level=2, witness_level=2,
                                                            private_ok=True), told_by=("user_3",), secret=True)
    assert not to_alice.ok and unsaid(to_alice, ("user_2",), ("user_3",), "user_2") == (), \
        "jamais devant la personne concernée : ce serait lui dire qu'on a parlé d'elle"


def test_a_room_reread_never_shows_what_was_confided_in_private(tmp_path):
    """Alice a dit en privé qu'elle cherche un appartement à Lyon. Quand le
    salon où elle parle avec Bob se relit, le modèle ne voit pas ce rappel : il
    pourrait le recopier dans ce que le salon a « entendu », et Bob en
    deviendrait témoin. En privé, si (la révision en a besoin)."""

    def extract(prompt):
        said = prompt.split("Les messages :")[1]
        if "CANARI-P1" not in said:
            return None
        return {"croyances": [{"texte": "Alice cherche un appartement à Lyon (CANARI-P1)",
                               "personnes": [token(prompt, "Alice")], "sensibilite": "personnel",
                               "messages": seq_of(prompt, "CANARI-P1")}]}

    script = Script(extract)
    kernel, clock, _, _out = build(tmp_path, script)
    tg = {"channel": "external"}
    room = {"room": "ext_chat_-8", **tg}

    async def main():
        await boot(kernel)
        await chat(kernel, "ext_2", ["CANARI-P1 je cherche un appartement à Lyon", *SIX[1:]], display_name="Alice", **tg)
        await asyncio.sleep(10 * 60)
        await chat(kernel, "ext_2", ["Mika, vous connaissez des appartements sympas à Lyon ?"], display_name="Alice",
                   **room)
        await chat(kernel, "ext_3", ["Mika, moi j'adore Lyon", *SIX[2:]], display_name="Bob", **room)
        await asyncio.sleep(10 * 60)
        await chat(kernel, "ext_2", ["toujours pas d'appartement à Lyon", *SIX[1:]], display_name="Alice", **tg)
        await asyncio.sleep(10 * 60)
        await kernel.stop()

    run_virtual(clock, main)
    known = [(x.split("Les messages :")[0], "Un salon de groupe" in x) for x in script.extracts()]
    rooms = [shown for shown, is_room in known if is_room]
    assert rooms and not any("CANARI-P1" in shown for shown in rooms)
    assert "CANARI-P1" in [shown for shown, is_room in known if not is_room][-1], "contrôle : en privé, si"


def test_in_a_room_she_does_not_pretend_to_know_nothing_about_a_friend(tmp_path):
    """Dans un salon, on lui demande des nouvelles d'Alice, qui lui a dit en privé (sans secret) que son chat est
    malade : elle n'en raconte rien, mais elle sait qu'elle sait — sinon elle invente qu'elle ne l'a pas vue (sonde
    réelle du 2026-10-03 : « je l'ai pas vu non plus depuis le week-end », la veille de sa conversation avec lui).
    Contre-exemple : un secret ne laisse rien deviner, même là."""

    def extract(prompt):
        said_ = prompt.split("Les messages :")[-1]
        if "CANARI-S1" in said_:
            return {"croyances": [{"texte": "Le chat d'Alice est malade (CANARI-S1)", "sensibilite": "personnel"}]}
        if "CANARI-S2" in said_:
            return {"croyances": [{"texte": "Alice va démissionner (CANARI-S2)", "sensibilite": "confidence",
                                   "secret": True}]}
        return None

    def run_with(canary, tmp):
        script = Script(extract)
        kernel, clock, _, _out = build(tmp, script)
        room = {"room": "ext_chat_-7", "channel": "external"}

        async def main():
            await boot(kernel)
            await connect(kernel, "user_2", "Alice")
            await chat(kernel, "user_2", [f"{canary} mon chat est malade, et je vais démissionner", *SIX[1:]],
                       gap_s=20)
            await asyncio.sleep(15 * 60)
            await chat(kernel, "ext_1", ["Mika, tu as des nouvelles d'Alice ? elle répond plus, son chat va bien ?"],
                       display_name="Marc", **room)
            await kernel.stop()

        run_virtual(clock, main)
        return script

    script = run_with("CANARI-S1", tmp_path / "a")
    to_room = script.replies("ext_1")[-1]
    assert "CANARI-S1" not in "\n".join(script.prompts("ext_1"))
    room_said = section(to_room, REVIENT)
    # elle sait qu'elle sait, et quand elles se sont parlé (ce n'est pas ce qu'Alice lui a dit)
    assert "Tu as parlé avec Alice" in room_said and "qu'Alice t'a dit ne se raconte pas ici" in room_said
    assert "ne dis surtout pas que tu n'en as pas" in room_said
    assert "moment difficile" not in room_said, "le salon n'a pas à deviner ce qui pèse"
    secret = run_with("CANARI-S2", tmp_path / "b")
    assert "Alice" not in section(secret.replies("ext_1")[-1], REVIENT), "contre-exemple : un secret, rien"


# ── Ce que la personne en ressent, ses promesses en salon (audit du 2026-10-12) ─────────────────────────────


def _listener(target, aud):
    """Le cadre d'une réponse à ``target`` (les noms des tests de cohérence)."""
    frame = Frame(aud)
    frame.episode = NS(target=target, kind="REPLY", attrs={"reply_to": 10000})
    return frame


async def test_what_someone_feels_is_told_only_where_the_testimony_that_said_it_can_be_heard():
    """Bob a dit devant Carol qu'Alice a perdu son travail (anodin) ; Alice lui a confié, en privé, qu'elle en a honte.
    Ce qu'Alice en ressent vient de sa confidence : redite à Carol par le témoignage de Bob, la croyance ne dit pas sa
    honte — ni ne se trouve en cherchant « ce qui fait honte » (audit du 2026-10-12 : le ressenti suivait la ligne, pas
    le témoignage). Devant Alice, si."""
    alice, bob, carol = "user_2", "user_3", "user_4"
    text = "Alice a perdu son travail chez Ubisoft"
    shame = facets((("embarrassed", 0.8),))
    db = KnowledgeStore()
    db.put(memory_c.BELIEVED.draft(text=Content.of(text, level=1), about=(alice,), told_by=(bob,),
                                   heard_by=(bob, carol), source=bob, sensitivity=1), 1)
    db.put(memory_c.ATTESTED.draft(item=1, told_by=(alice,), heard_by=(alice,), source=alice, first_hand=True,
                                   sensitivity=int(Sensitivity.CONFIDENCE), felt=shame), 2)
    ask(db, "Tu sais ce qui arrive à Alice avec son travail chez Ubisoft ?")
    vectors = await index(db, [VectorItem(1, memory_c.BELIEF, text, (alice, bob))])
    # le magasin du test naît à l'instant 0 : la croyance date, son ressenti se dit au passé (ADR 0370)
    told = feelings(shame, (), "Alice", past=True)
    friend = Audience(persons=(carol,), public=False, level=int(Sensitivity.ANODYNE),
                      witness_level=int(Sensitivity.PERSONAL), private_ok=True)
    to_carol = _listener(carol, friend)
    found = await memory_search(SearchArgs(query=text), NS(ports={"store": db, "vectors": vectors}, frame=to_carol))
    assert text in found and told not in found  # la rumeur se redit, pas la confidence de ce qu'elle vit
    recalled = [r.label for r in (await _recall(MemoryState(), to_carol, {"store": db, "vectors": vectors})).beliefs]
    assert any(text in label for label in recalled) and not any(told in label for label in recalled)  # au rappel aussi
    by_feeling = await memory_search(SearchArgs(query="honte", ressenti=["embarrassed"], de_qui="la_personne"),
                                     NS(ports={"store": db, "vectors": vectors}, frame=to_carol))
    assert text not in by_feeling  # ni trouvée par la honte d'Alice
    to_alice = _listener(alice, Audience(persons=(alice,), public=False, level=int(Sensitivity.PERSONAL),
                                         witness_level=int(Sensitivity.CONFIDENCE), private_ok=True))
    found = await memory_search(SearchArgs(query=text), NS(ports={"store": db, "vectors": vectors}, frame=to_alice))
    assert text in found and told in found  # contrôle : devant elle, ce qu'elle en a dit
    recalled = [r.label for r in (await _recall(MemoryState(), to_alice, {"store": db, "vectors": vectors})).beliefs]
    assert any(told in label for label in recalled)
    db.conn.close()


def test_a_room_reread_sees_only_the_promises_the_room_heard():
    """Une promesse faite à Alice en privé (« je te passe le numéro de mon avocate ») ne se montre pas à la relecture
    d'un salon où elle parle : le modèle pourrait la recopier dans ce que le salon a « entendu ». Ce que Mika lui a
    promis dans ce salon même, le salon l'a entendu ; en privé, tout se montre (audit du 2026-10-12)."""
    alice = "user_2"
    db = KnowledgeStore()
    s = MemoryState()
    for seq, text, message, room in ((1, "Lui passer le numéro de mon avocate pour son divorce", 500, None),
                                     (2, "Lui envoyer la playlist du karaoké", 501, "salon")):
        db.execute(f"INSERT INTO {transcript_c.THREAD_TABLE}(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
                   (message, FRAME.now - DAY, "assistant", alice, text, room))
        e = db.put(memory_c.PROMISE_NOTICED.draft(text=Content.of(text, level=2), to=alice, due=FRAME.now + DAY,
                                                  sensitivity=2, sources=(message,)), seq, FRAME.now - DAY)
        s = _promised(s, e, CX)
    speaker = (Speaker("P1", alice, "Alice"),)
    line = (Line(10000, FRAME.now, "Alice [P1]", "coucou tout le monde", alice),)
    in_room = _promises(FRAME, db, s, Conversation("room:salon", speaker, line, "salon"))
    assert [i for i, _to, _t in in_room] == [2]  # le salon a entendu la playlist, pas l'avocate
    in_private = _promises(FRAME, db, s, Conversation(f"private:{alice}", speaker, line))
    assert [i for i, _to, _t in in_private] == [1, 2]  # contrôle : en privé, tout
    db.conn.close()


def _confided(db, alice, *messages):
    for message in messages:
        db.execute(f"INSERT INTO {transcript_c.THREAD_TABLE}(id,at,role,person,text,room) VALUES(?,?,?,?,?,?)",
                   (message, FRAME.now - DAY, "user", alice, "je quitte ma boîte, j'ai démissionné", None))


def _souvenir(text, alice, message):
    return memory_c.REMEMBERED.draft(text=Content.of(text, level=2), about=(alice,), told_by=(alice,),
                                     heard_by=(alice,), sensitivity=2, importance=0.5, sources=(message,))


def test_a_discretion_reaches_a_souvenir_the_night_merged_into_another():
    """Alice l'a dit lundi puis mardi : la nuit a fondu le souvenir de mardi dans celui de lundi. Mercredi, « garde ce
    que je t'ai dit hier pour toi » vise le message de mardi : la discrétion ferme les souvenirs nés des mêmes mots — le
    gardé ne connaissait que ceux de lundi, et restait dicible à toute amie (audit du 2026-10-12)."""
    alice = "user_2"
    db = KnowledgeStore()
    _confided(db, alice, 500, 501)
    text = "Alice m'a dit qu'elle quitte sa boîte"
    db.put(_souvenir(text, alice, 500), 1, FRAME.now - 2 * DAY)
    db.put(_souvenir(text, alice, 501), 2, FRAME.now - DAY)
    db.put(memory_c.NIGHT_SORTED.draft(night="2026-10-07", merges=((1, 2),)), 3, FRAME.now - DAY // 2)
    db.put(memory_c.BELIEVED.draft(text=Content.of("Alice quitte sa boîte", level=2), about=(alice,), told_by=(alice,),
                                   heard_by=(alice,), sensitivity=2, sources=(501,)), 4, FRAME.now - DAY)
    conv = Conversation(f"private:{alice}", (Speaker("P1", alice, "Alice"),),
                        (Line(10000, FRAME.now, "Alice [P1]", "garde ce que je t'ai dit hier pour toi", alice),))
    assert [d.data.item for d in _closed_memories(FRAME, db, conv, [4])] == [1]
    db.conn.close()


def test_a_discretion_closes_a_souvenir_without_making_it_last_longer():
    """« Garde-le pour toi » ferme le souvenir de la même confidence ; il le renforçait aussi — plus d'importance, son
    oubli remis à zéro : demander la discrétion faisait durer le souvenir (audit du 2026-10-12)."""
    alice = "user_2"
    db = KnowledgeStore()
    _confided(db, alice, 500)
    born = FRAME.now - 10 * DAY
    db.put(_souvenir("Alice m'a dit qu'elle quitte sa boîte", alice, 500), 1, born)
    db.put(memory_c.BELIEVED.draft(text=Content.of("Alice quitte sa boîte", level=2), about=(alice,), told_by=(alice,),
                                   heard_by=(alice,), sensitivity=2, sources=(500,)), 2, born)
    conv = Conversation(f"private:{alice}", (Speaker("P1", alice, "Alice"),),
                        (Line(10000, FRAME.now, "Alice [P1]", "garde-le pour toi", alice),))
    for n, draft in enumerate(_closed_memories(FRAME, db, conv, [2]), start=3):
        db.put(draft, n, FRAME.now)
    row = db.query(f"SELECT importance, touched_at, secret, sensitivity FROM {memory_c.ITEMS_TABLE} WHERE id=1")
    assert row == [(0.5, born, 1, int(Sensitivity.CONFIDENCE))]  # fermé, sans durer davantage
    db.conn.close()
