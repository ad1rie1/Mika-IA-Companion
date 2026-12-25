"""Le lien d'un signal d'app arrive entier jusqu'à elle (ADR 0398) : dans son champ, jamais coupé avec le texte."""

from __future__ import annotations

import pytest

from mika.adapters.forge.signals import LINK_MAX, TEXT_MAX, read_signal
from mika.contracts import projects as c
from mika.kernel.events import Content, Origin
from mika.kernel.frame import Audience, EpisodeRef, Frame
from mika.plugins.forge import WRITTEN, outcomes, params
from mika.plugins.forge.signals import _signal_texts, _signals_section
from mika.ports.forge import CallResult, Signaled
from mika.vocab.episodes import Kind, task_target
from tests.unit.test_projects import live

LONG = "https://journal.exemple.fr/article?" + "a=1&" * 100 + "fin=oui"


@pytest.mark.parametrize(("summary", "url", "text", "link"), [
    ("Un séisme au large", LONG, "Un séisme au large", LONG),
    # une app d'avant le champ : l'adresse qui termine son texte devient son lien
    (f"Un séisme au large — {LONG}", "", "Un séisme au large", LONG),
    ("Un séisme (https://a.fr/x).", "", "Un séisme", "https://a.fr/x"),
    ("Voir https://fr.wikipedia.org/wiki/Lyon_(ville)", "", "Voir", "https://fr.wikipedia.org/wiki/Lyon_(ville)"),
    ("https://a.fr/x", "", "https://a.fr/x", "https://a.fr/x"),  # rien d'autre à dire : le texte reste
    ("https://a.fr/x est tombé", "", "https://a.fr/x est tombé", ""),  # au milieu d'une phrase : elle le garde
    ("le CAC a bougé", "", "le CAC a bougé", ""),
])
def test_the_link_of_a_signal_is_kept_whole_and_apart(summary, url, text, link):
    assert read_signal(summary, url) == (text, link, "")


def test_what_is_lost_is_said_to_the_app():
    text, link, lost = read_signal("mot " * 200)
    assert len(text) <= TEXT_MAX and text.endswith("…") and not link and str(TEXT_MAX) in lost
    assert read_signal("titre", "javascript:alert(1)")[1] == "" and "http" in read_signal("titre", "ftp://x")[2]
    too_long = "https://a.fr/" + "x" * LINK_MAX
    assert read_signal("titre", too_long)[:2] == ("titre", "") and str(LINK_MAX) in read_signal("titre", too_long)[2]


def test_the_link_reaches_the_reading_of_the_queue(tmp_path):
    async def scenario(kernel, llm):
        made = await kernel.mind.append([c.PROJECT_CREATED.draft(
            title=Content.of("L'actualité", level=2), authority=c.SELF, source="conversation", sensitivity=2,
            about=("user_1",))], emitter="projects", correlation="genese", origin=Origin.GENESIS)
        await kernel.mind.append([WRITTEN.draft(app="veille", version=1, title="Veille", project=made.seqs[-1],
                                                signals=(20, 5, 1))],
                                 emitter="forge", correlation="genese", origin=Origin.GENESIS)
        frame = kernel.mind.frame()
        drafts = outcomes("veille", frame.state("forge").apps["veille"],
                          [CallResult(ok=True, signals=(Signaled("Un séisme au large", 0.9, "", LONG),
                                                        Signaled("Rien d'autre", 0.2)))],
                          frame.now, params(frame.env.params_of("forge", frame.root)))
        await kernel.mind.append(drafts, emitter="forge", correlation="appel", origin=Origin.PROCESS)
        mind = kernel.mind
        reading = Frame(mind.frame().root, mind.clock.now(), mind.registry, Audience(owner=True),
                        EpisodeRef("lecture", Kind.TASK, target=task_target("forge", "veille")))
        state = reading.state("forge")
        return _signals_section(state, reading, {"signals": await _signal_texts(state, reading, kernel.ports)}).content

    first, second = live(tmp_path, scenario).splitlines()[:2]
    assert "Un séisme au large" in first and first.endswith(LONG)
    assert second.endswith("Rien d'autre")  # sans lien, rien de plus
