"""La réciprocité : qui ouvre leurs conversations.

On compte, sur leurs dernières conversations (un long silence les sépare),
qui a écrit la première : elle, ou la personne — une réponse à sa relance
n'ouvre rien, une salutation à l'arrivée non plus, et prendre soin d'elle ne
se compte pas (s'inquiéter, l'encourager, lui souhaiter, lui demander comment
ça s'est passé : ``agency.FOR_THEM``). Quand c'est presque toujours elle,
deux choses :

- **elle le remarque** : une pensée à elle (« C'est presque toujours moi qui
  écris la première à … », écrite par le code : jamais citée comme venue
  d'ailleurs), au plus une fois par semaine, et un pincement de solitude —
  c'est là, et là seulement, que son prompt le dit ;
- **ses relances s'espacent** : envies de relancer, de discuter, pensées qui
  insistent vers cette personne deviennent moins probables. Un rappel promis,
  une prise de nouvelles inquiète ou un réconfort cherché n'en dépendent pas.

Quand quelque chose de grave touche la personne ces jours-ci
(``memory.HARD_TIMES``), elle ne le remarque pas : on ne compte pas qui écrit
à quelqu'un qui traverse ça.
"""

from __future__ import annotations

from typing import Any

from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import expression as expression_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import runtime as rt
from mika.contracts import social as c
from mika.faculties.social.faculty import SOCIAL, SocialState, params, reciprocity
from mika.kernel.arbitration import Modulation, RowView
from mika.kernel.events import Content
from mika.kernel.faculty import CatchUp
from mika.kernel.frame import Frame
from mika.vocab import causes
from mika.vocab.affect import Appraisal, Emotion
from mika.vocab.episodes import Kind
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity

#: Les élans qui s'espacent quand c'est toujours elle qui écrit.
DAMPENED = frozenset({*agency_c.TALK_NEEDS, *agency_c.TALK_SUPPORT, goals_c.DISCOVERY, attention_c.THOUGHT})
#: Ce qu'elle en ressent, sur le moment : un pincement, pas une peine.
LONELINESS = 0.1
#: La pertinence du signal pour son attention (assez pour qu'une pensée en naisse).
PERTINENCE = 0.7


def _due(s: SocialState, frame: Frame, p: Any) -> list[str]:
    out = []
    for person, ct in sorted(s.contacts.items()):
        if not is_identifiable(person) or person.startswith("name:"):
            continue
        if not reciprocity(ct, p)[2]:
            continue
        if frame.now - s.noticed.get(person, -p.one_sided_spacing_us) < p.one_sided_spacing_us:
            continue
        if frame.get(memory_c.HARD_TIMES(person)) > 0:
            continue  # ses jours durs : on ne tient pas de comptes
        out.append(person)
    return out


@SOCIAL.process("social.reciprocity", wake_on=[rt.UTTERANCE, expression_c.HANDED_OVER], catch_up=CatchUp.ONCE,
                max_quantum_s=3600, reads=[memory_c.HARD_TIMES])
class Notice:
    """Elle remarque que c'est toujours elle qui écrit (une pensée, par l'attention)."""

    def next_due(self, state: SocialState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("social", frame.root))
        return frame.now if _due(state, frame, p) else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: SocialState = ctx.state
        p = params(frame.env.params_of("social", frame.root))
        for person in _due(state, frame, p)[:3]:
            name = frame.get(identity_c.IDENTITY(person)).name or phrase("social.reciprocity.someone")
            text = phrase("social.reciprocity.thought", name=name)
            # la clé suit la remarque précédente (``noticed`` ne bouge qu'à une remarque écrite) : la suivante n'a
            # jamais la clé d'une ancienne, même quand le décompte n'a pas changé
            last = state.noticed.get(person, 0)
            await ctx.emit(c.ONE_SIDED.draft(
                source="social", kind="one_sided", summary=Content.of(text, level=int(Sensitivity.PERSONAL)),
                pertinence=PERTINENCE, emotion=Emotion.THINKING.value, intensity=0.0, about=(person,),
                sensitivity=int(Sensitivity.PERSONAL), foreign=False, dedupe_key=f"réciprocité:{person}:{last}"))


@SOCIAL.appraisal(c.ONE_SIDED)
def _one_sided_felt(e: Any, cx: Any) -> list[Appraisal]:
    """S'apercevoir qu'on écrit toujours la première : un pincement de solitude — et, envers cette personne, un peu
    de peine, qu'elle sentira encore si elle lui écrit dans la foulée."""
    # ce que les autres lui font vivre suit la contagion du tempérament (ADR 0100)
    out = [Appraisal(Emotion.LONELY, LONELINESS, reason=causes.ONE_SIDED, relational=True)]
    out += [Appraisal(Emotion.SAD, LONELINESS, toward=person, reason=causes.ONE_SIDED, relational=True)
            for person in e.data.about[:1]]
    return out


@SOCIAL.modulate(kinds=[Kind.INITIATIVE], reads=[identity_c.PERSON, c.CONTACT])
def _one_sided(s: SocialState, frame: Frame, row: RowView) -> Modulation:
    """Quand c'est presque toujours elle qui écrit la première, ses élans vers
    cette personne s'espacent (pas un rappel promis, ni une inquiétude)."""
    if row.target in ("any", "none") or not is_identifiable(row.target):
        return Modulation()
    motives = set(row.reasons) - agency_c.CARRIERS
    if row.awaited or not motives or not motives <= DAMPENED:
        return Modulation()
    if row.subject and not {goals_c.DISCOVERY, attention_c.THOUGHT} & motives:
        return Modulation()
    person = frame.get(identity_c.PERSON(row.target))
    if not frame.get(c.CONTACT(person)).one_sided:
        return Modulation()
    return Modulation(shift=params(frame.env.params_of("social", frame.root)).one_sided_shift)
