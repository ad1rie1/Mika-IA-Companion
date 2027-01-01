"""Vérifier la parole préparée pour un engagement daté, une fois sa forme définitive connue."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

from mika.contracts import agency as agency_c
from mika.contracts import expression as expression_c
from mika.contracts import goals as goals_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import needs as needs_c
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.kernel.frame import Frame
from mika.kernel.text import fold
from mika.vocab.episodes import goal_of, goal_target
from mika.vocab.words import stems, takes_up

# Dire « comme promis » ou « ton rappel de demain » ne précise pas de quoi on parle.
_GENERIC = stems(
    "rappel rappeler rappelle promis promesse penser pense oublie demander demande comment passé "
    "faire prendre rendez heure matin soir midi lundi mardi mercredi jeudi vendredi samedi dimanche "
    "acheter achète appeler appelle envoyer envoie dire demain aujourd'hui "
    "reminder remind promised promise remember forget tell ask appointment time morning evening "
    "today tomorrow call buy send monday tuesday wednesday thursday friday saturday sunday",
    min_len=3)


def on_topic(topic: str, said: str, name: str) -> bool:
    """Un indice du sujet, hors adresse et formules de rappel. Pour un intitulé très court, garder ses mots."""
    words = stems(topic, min_len=3)
    anchors = words - _GENERIC - stems(name or "", min_len=3)
    if not anchors:
        # Une consigne courte comme « eau » ou « RDV » doit pouvoir se dire telle quelle.
        short = fold(topic.strip())
        return bool(short and re.search(rf"(?<!\w){re.escape(short)}(?!\w)", fold(said)))
    return bool(anchors & stems(said, min_len=3))


def _mentioned(frame: Frame, text: str, shown: tuple[str, ...], subject: str | None,
               content: Callable[[Sequence[str]], Mapping[str, str]], told: str | None) -> str:
    """Ne pas empêcher un détour. Seuls les mots de la partie présentée peuvent attester le partage."""
    ep = frame.episode
    gid = goal_of(subject)
    if not ep or not gid or not subject or subject not in shown:
        return ""
    refs = frame.get(goals_c.SHARE_REFS(gid))
    if not refs:
        return ""
    level = (ep.attrs.get("args") or {}).get("share", social_c.MENTION)
    title, result = refs
    texts = content([title, result] if result and level != social_c.MENTION else [title])
    detail = texts.get(result, "")
    if level != social_c.FULL:
        detail = detail.split(". ")[0]
    person = frame.get(identity_c.PERSON(ep.target))
    names = (frame.get(identity_c.IDENTITY(person)).name,)
    if told is not None:
        # Une allusion au titre ne raconte pas la découverte. Elle juge elle-même ce qu'elle a dit,
        # et en cite les mots. Vérifier la citation sur la version finale et la partie du résultat autorisée.
        passage = expression_c.passage(text, told)
        anchors = stems(detail) - stems(texts.get(title, "")) - stems(names[0] or "")
        return subject if anchors & stems(passage) else ""
    return subject if takes_up(f"{texts.get(title, '')} {detail}", text, names) else ""


def _confided(frame: Frame, target: str, shown: tuple[str, ...], content: Callable, passage: str) -> str:
    """Ne retenir qu’une ouverture désignée sans ambiguïté par les mots de la parole finale."""
    presented = {i for ref in shown if (i := memory_c.cited_item(ref, self_c.ASPIRATION_PROVENANCE))}
    if not presented or not passage:
        return ""
    person = frame.get(identity_c.PERSON(target))
    refs = {a.id: a.opening for a in frame.get(self_c.ASPIRATIONS_FOR(person))
            if a.id in presented and a.opening}
    if set(refs) != presented:
        return ""
    texts = content(list(refs.values()))
    if not all(texts.get(r) for r in refs.values()):
        return ""
    names = (frame.get(identity_c.IDENTITY(person)).name, self_c.name_of(frame.get(self_c.PERSONA)))
    matched = [i for i, ref in refs.items() if takes_up(texts[ref], passage, names)]
    if len(matched) != 1:
        return ""
    aim = matched[0]
    opening = texts[refs[aim]]
    shared = (stems(opening) & stems(passage)) - {s for name in names if name for s in stems(name)}
    # Un seul mot commun (« temps ») dans deux phrases différentes ne suffit pas à clore une piste.
    if len(shared) < 2 and fold(opening) not in fold(passage):
        return ""
    return memory_c.provenance_of(aim, self_c.ASPIRATION_PROVENANCE)


def review(frame: Frame, text: str, shown: tuple[str, ...],
           content: Callable[[Sequence[str]], Mapping[str, str]], annotations: Mapping[str, str]) -> str | Mapping[str, str]:
    """Seul l'engagement retenu et effectivement montré peut être tenu par ce message.

    La garde de la proposition vérifie en parallèle que l'engagement existe toujours. Une abstention
    passe par les délais et limites d'essais de la faculté responsable.
    """
    ep = frame.episode
    if not ep or not ep.target:
        return ""
    raw, subject = agency_c.reasons_and_subject(ep.attrs)
    reasons = set(raw)
    if not reasons & {goals_c.REMIND, memory_c.KEEP_PROMISE}:
        if reasons & goals_c.SHARES:
            told = annotations.get(expression_c.TOLD, "") if goals_c.DISCOVERY in reasons else None
            proof = _mentioned(frame, text, shown, subject, content, told)
            return {expression_c.ADDRESSED: proof}
        marks = {}
        passage = expression_c.passage(text, annotations.get(expression_c.TOLD, ""))
        if not subject and (proof := _confided(frame, ep.target, shown, content, passage)):
            marks[expression_c.ADDRESSED] = proof
        # La suggestion effectivement affichée peut avoir changé depuis le début de la rédaction.
        if refs := needs_c.suggestions(shown):
            topic = content([refs[0]]).get(refs[0])
            person = frame.get(identity_c.PERSON(ep.target))
            names = (frame.get(identity_c.IDENTITY(person)).name, self_c.name_of(frame.get(self_c.PERSONA)))
            if topic and takes_up(topic, text, names):
                marks[needs_c.MENTIONED] = "1"
        return marks or ""
    person = frame.get(identity_c.PERSON(ep.target))
    ref = ""
    if goals_c.REMIND in reasons:
        goal = goal_of(subject)
        if goal is not None and goal_target(goal) in shown:
            ref = next((g.title_ref for g in frame.get(goals_c.LIVE)
                        if g.id == goal and g.kind == goals_c.REMINDER and g.status == goals_c.ACTIVE
                        and g.owner == person and not g.delivered and not g.pending_delivery), "")
    else:
        pid = memory_c.promise_of(subject)
        if pid is not None and memory_c.provenance_of(pid) in shown:
            ref = next((pr.text_ref for pr in frame.get(memory_c.PROMISES_TO(person)) if pr.id == pid), "")
    topic = content([ref]).get(ref) if ref else ""
    if not topic:
        return "engagement non présenté"
    if not on_topic(topic, text, frame.get(identity_c.IDENTITY(person)).name):
        return "engagement hors sujet"
    return {expression_c.ADDRESSED: subject}
