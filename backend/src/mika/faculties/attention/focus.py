"""L'attention d'un tour privé. Ni recherche supplémentaire, ni classement par thèmes."""

from __future__ import annotations

import json
from itertools import zip_longest

from mika.contracts import agency
from mika.faculties.attention.faculty import params
from mika.kernel.frame import Frame
from mika.kernel.prompt import ChatPrompt, ComposeTrace, Focus
from mika.vocab.episodes import Kind
from mika.vocab.phrasebook import phrase

# Des formes de données du composeur, pas une liste de sujets. Les fragments sans source
# (intertitres, réserve, secrets tus) ne sont pas des souvenirs que l'on peut mettre en avant.
FRAGMENTS = frozenset({"memories", "shared_memories", "past_exchanges", "autobiography", "aspirations"})
PERSONAL = frozenset({"thoughts", "life"})
# Des dispositions habituelles peuvent compter sans que leur seule présence justifie une passe à chaque tour.
OPTIONS = FRAGMENTS | PERSONAL | {"mood", "stance", "needs", "self_state", "self_model"}
MAX_OPTIONS, MAX_LINE, MAX_READ = 16, 720, 8000


def focus(frame: Frame, prompt: ChatPrompt, trace: ComposeTrace) -> Focus | None:
    ep, aud = frame.episode, frame.audience
    if (not ep or ep.kind not in (Kind.REPLY, Kind.INITIATIVE) or not ep.target or not aud
            or not aud.private_ok or aud.public or aud.room or ep.target not in aud.persons or trace.unkept
            or any(ep.attrs.get(k) for k in ("room", "mode", "strand"))):
        return None
    if ep.kind == Kind.INITIATIVE and not agency.spontaneous(*agency.reasons_and_subject(ep.attrs)):
        return None
    seconds = params(frame.env.params_of("attention", frame.root)).focus_seconds
    if not seconds:
        return None
    rendered = dict(prompt.bodies)
    titles = dict(trace.anchors)
    available = {key for key, _ in prompt.offsets} - set(trace.trimmed)
    if "mood" not in available or len(prompt.message) > MAX_READ:
        return None

    # Tour à tour, une ligne par rubrique. Une liste fournie ne masque pas les autres.
    groups = []
    for key, body in prompt.bodies:
        if key not in available or key not in OPTIONS:
            continue
        lines = []
        for n, line in enumerate(body.split("\n"), 1):
            if key in FRAGMENTS and (key, n) not in prompt.sourced:
                continue
            if line.strip() and len(line) <= MAX_LINE:
                lines.append((key, n, line))
        if lines:
            groups.append(lines)

    # Rien n'est relu du magasin. Les citations, la question livrée, les engagements et les
    # corrections restent inchangés dans l'appel principal, quel que soit le choix.
    thread = [(t.role, t.content) for t in prompt.history[-4:] if not t.pinned]
    context = {k: rendered[k] for k in ("reply_link", "promises", "subject", "continuity", "their_state", "motivations")
               if k in available}
    data = {"turn": ep.kind, "thread": thread, "now": prompt.message, "context": context}
    options: list[tuple[str, int]] = []
    choices: list[tuple[int, str, str]] = []
    seen = set()
    for row in zip_longest(*groups):
        for item in row:
            if not item or len(options) >= MAX_OPTIONS:
                continue
            key, n, line = item
            if line in seen:
                continue
            seen.add(line)
            options.append((key, n))
            choices.append((len(options), titles[key].strip(" -\n"), line))

    # À l'étroit, retirer des options entières puis les tours les plus anciens. La dernière
    # intervention et le contexte principal restent intacts. Deux vrais repères doivent tenir.
    def enough(picks: list[tuple[str, int]]) -> bool:
        return sum(key in FRAGMENTS or key in PERSONAL for key, _ in picks) >= 2

    if not enough(options):
        return None
    while True:
        question = json.dumps({**data, "options": choices}, ensure_ascii=False)
        if len(question) <= MAX_READ:
            break
        if enough(options[:-1]):
            options.pop()
            choices.pop()
        elif len(thread) > 1:
            thread.pop(0)
        else:
            return None
    return Focus(phrase("attention.focus.read"), question, tuple(options), phrase("attention.focus.mark") + " ",
                 ("mood", phrase("attention.focus.alone") + "\n"), seconds)
