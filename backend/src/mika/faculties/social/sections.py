"""Ce que ``social`` met dans le prompt.

- **Ce que tu sais de cette personne** : son profil et votre rythme — sa
  fiche, donc seulement quand elle est ouverte (jamais en public, jamais
  sous la barre de certitude). Le profil ne se nourrit que de ce que la
  personne a dit elle-même (``profile``) ; ce qu'il dit d'autres gens, elle
  l'a raconté elle-même : la section se mesure au niveau « témoin ». Que ce
  soit presque toujours elle qui écrit la première n'y est plus : c'est une
  pensée à elle (``reciprocity``), dite une fois, dans ce qui lui trotte dans
  la tête.

- **Ce qui vous lie** : ce qu'est la personne pour elle (une inconnue, une
  connaissance, une amie, une proche) — le lien, jamais la conduite qui irait
  avec, dit une seule fois dans le prompt, même quand la fiche est fermée — et,
  avec une amie ou une proche, en privé, ce qui n'appartient qu'à vous (comment
  elle t'appelle, le surnom que tu lui donnes, vos blagues : ``memory``, colonne
  ``between_us``, ADR 0055). Jamais avec une inconnue, jamais en public.

- **Sa journée** (ADR 0137) : quand ce que vivent les autres l'intéresse (son
  tempérament), une fois par jour et à partir d'une heure qu'il en dérive, elle
  a envie de savoir comment se passe la journée d'une amie ou d'une proche — en
  lui répondant, ou en la saluant. Jamais en public, ni quand quelque chose de
  grave la touche (sa mémoire le dit déjà, avec douceur).

Quand ils se sont parlé pour la dernière fois est dit dans « QUI TU AS EN
FACE » (``identity``). Ce que tu perçois de son état (le ton de son message,
et ce qui tranche avec son ton habituel) est tenu par ``others``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import social as c
from mika.faculties.social.faculty import SOCIAL, THEIR_DAY, Profile, SocialState, params
from mika.faculties.social.profile import lines_of, register
from mika.kernel.faculty import Zone
from mika.kernel.frame import Frame
from mika.kernel.language import also, english, quoted
from mika.kernel.prompt import Fragment, SectionBody, readable
from mika.vocab.episodes import CONVERSATIONAL, Kind, Tag
from mika.vocab.knowledge import knowns
from mika.vocab.lineage import admits
from mika.vocab.people import is_identifiable
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity


def profile_parts(profile: Profile, texts: Mapping[str, str]) -> tuple[str | None, str, tuple[str, ...],
                                                                         tuple[str, ...]]:
    """(portrait, ton, intérêts, sujets délicats) — gardés à part (ou en clair, pour
    un profil d'avant la version 2). Un texte oublié se tait."""
    summary = texts.get(profile.summary_ref) if profile.summary_ref else None
    tone = (texts.get(profile.tone_ref) or "") if profile.tone_ref else profile.tone
    interests = lines_of(texts.get(profile.interests_ref)) if profile.interests_ref else profile.interests
    sensitive = lines_of(texts.get(profile.sensitive_ref)) if profile.sensitive_ref else profile.sensitive
    return summary, tone, tuple(interests), tuple(sensitive)


def refs_of(profile: Profile) -> list[str]:
    return [r for r in (profile.summary_ref, profile.tone_ref, profile.interests_ref, profile.sensitive_ref) if r]


@SOCIAL.section("about_person", zone=Zone.VOLATILE, episodes=CONVERSATIONAL,
                trim_rank=65, title=phrase("social.about.title"),
                reads=[identity_c.PERSON, identity_c.IDENTITY, c.CONTACT])
def _about(s: SocialState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    aud, ep = frame.audience, frame.episode
    if aud is None or ep is None or not ep.target or not aud.private_ok:
        return None  # sa fiche : jamais en public, jamais sous la barre
    person = frame.get(identity_c.PERSON(ep.target))
    reading = frame.get(c.CONTACT(person))
    name = frame.get(identity_c.IDENTITY(person)).name or frame.get(identity_c.IDENTITY(ep.target)).name
    who = quoted(name) if name else phrase("social.about.someone")
    lines: list[str] = []  # ce qu'elle est pour toi : « CE QUI VOUS LIE » (``register``), une seule fois
    profile = s.profiles.get(person)
    if profile is not None:
        summary, tone, interests, sensitive = profile_parts(profile, enrich.get("profile_text") or {})
        if summary:
            lines.append(summary)
        if tone:
            lines.append(phrase("social.about.tone", tone=tone))
        if interests:
            lines.append(phrase("social.about.interests", interests=", ".join(interests)))
        if sensitive:
            lines.append(phrase("social.about.sensitive", who=who, topics=", ".join(sensitive)))
    if reading.days >= 3 and reading.measured:
        n = round(reading.rhythm_days)
        lines.append(phrase("social.about.rhythm_daily") if n <= 1 else phrase("social.about.rhythm_days", days=n))
    if not lines:
        return None
    # sa propre fiche : ce qu'elle dit d'autres gens, la personne l'a raconté elle-même (témoin)
    return SectionBody("\n".join(lines), level=int(Sensitivity.PERSONAL), witness=True)


#: avant cette heure, sa journée est en cours (« comment elle se passe ») ; après, elle est faite (« comment elle
#: s'est passée »)
EVENING_H = 17


@SOCIAL.section(THEIR_DAY, zone=Zone.VOLATILE, episodes=CONVERSATIONAL, tags=[Tag.AFFECTIVE],
                trim_rank=60, title=phrase("social.their_day.title"),
                reads=[identity_c.PERSON, identity_c.IDENTITY, c.CLOSENESS, memory_c.HARD_TIMES])
def _their_day(s: SocialState, frame: Frame, enrich: Mapping[str, Any]) -> str | None:
    """Elle a envie de savoir comment se passe la journée d'une amie (ADR 0137) : en lui répondant, ou en la saluant
    quand elle arrive ; une fois par jour (le réducteur d'un énoncé qui avait cette section la retient), à partir de
    l'heure que son intérêt pour les autres dérive. Une IA n'a pas de journée à raconter : c'est elle qui demande."""
    ep, aud = frame.episode, frame.audience
    if ep is None or not ep.target or not is_identifiable(ep.target) or aud is None or not aud.private_ok:
        return None
    if ep.kind == Kind.INITIATIVE and c.GREETING not in (ep.attrs.get("reasons") or ()):
        return None  # une relance, une inquiétude, une promesse ont chacune leur sujet
    local = frame.local(frame.now)
    if local.hour + local.minute / 60 < params(frame.env.params_of("social", frame.root)).their_day_from_h:
        return None
    person = frame.get(identity_c.PERSON(ep.target))
    if s.asked_day.get(person) == local.date().toordinal():
        return None
    if frame.get(c.CLOSENESS(person)) not in (c.FRIEND, c.CLOSE) or frame.get(memory_c.HARD_TIMES(person)):
        return None
    name = frame.get(identity_c.IDENTITY(person)).name or frame.get(identity_c.IDENTITY(ep.target)).name
    who = quoted(name) if name else phrase("social.about.someone")
    if local.hour >= EVENING_H:
        return phrase("social.their_day.done", who=who)
    return phrase("social.their_day.going", who=who)


#: ses notes sont à la première personne (« Sam m'appelle « Mikachu » ») ; l'état qu'on lui montre lui parle à la
#: deuxième — mêler les deux faisait répondre un modèle à la place de Sam (« merci Mikachu ! », sonde du 2026-10-03)
_TO_YOU = ((re.compile(r"\bm'(?=appell|surnomm)"), "t'"), (re.compile(r"\bme (?=surnomm|dit|traite)"), "te "),
           (re.compile(r"\bmoi\b"), "toi"), (re.compile(r"\bnotre\b"), "votre"), (re.compile(r"\bnos\b"), "vos"),
           *(((re.compile(r"\bme\b"), "you"), (re.compile(r"\bour\b"), "your"), (re.compile(r"\bus\b"), "you two"))
             if english() else ()))


#: ce qui reste à la première personne dans une note que ``_TO_YOU`` ne sait pas dire à elle (« je l'ai faite »)
_STILL_MINE = re.compile(r"\b(?:je|me|mon|ma|mes" + also("i|my|mine|myself|we|ours") + r")\b|\b[jm]['’](?=\w)", re.IGNORECASE)


def to_you(text: str) -> str:
    """Une note d'elle (« Sam m'appelle « Mikachu » »), dite à elle (« Sam t'appelle « Mikachu » ») — en entier ou pas
    du tout (ADR 0266) : une note qui garderait un « je » après coup reste telle qu'elle l'a écrite, à la première
    personne. Le 19 novembre 2026, « moi le poney » devenait « toi le poney » dans une ligne dont la suite disait
    encore « je l'ai faite… je la garde »."""
    told = text
    for pattern, repl in _TO_YOU:
        told = pattern.sub(repl, told)
    return text if _STILL_MINE.search(told) else told


def _tie(frame: Frame) -> str | None:
    """Ce qu'est la personne en face pour elle, en une phrase (``social.register.levels``) — rien pour qui n'est pas
    identifiable."""
    ep = frame.episode
    if ep is None or not ep.target or not is_identifiable(ep.target):
        return None
    return register(frame.get(c.CLOSENESS(frame.get(identity_c.PERSON(ep.target)))))


@SOCIAL.section("register", zone=Zone.VOLATILE, episodes=CONVERSATIONAL,
                trim_rank=70, title=phrase("social.register.title"), reads=[identity_c.PERSON, c.CLOSENESS])
def _register(s: SocialState, frame: Frame, enrich: Mapping[str, Any]) -> SectionBody | None:
    """Ce qu'est la personne en face pour elle (``social.register.levels``) : le lien, jamais la conduite — ce qu'elle
    en fait (taquiner, rester réservée), son caractère et la conversation le disent. Rien de la fiche : dit même quand
    la fiche est fermée."""
    ep, aud = frame.episode, frame.audience
    tie = _tie(frame)
    if ep is None or tie is None:
        return None
    level = frame.get(c.CLOSENESS(frame.get(identity_c.PERSON(ep.target))))
    ours = enrich.get("between_us") or ()
    if ours and aud is not None and aud.private_ok and level in (c.FRIEND, c.CLOSE):
        # ce que le fil montre encore ne se redit pas (ADR 0263) : une blague fraîche dont tous les messages sont
        # dans l'historique rendu s'y lit déjà ; quand le fil glisse hors de la fenêtre, ou qu'elle a vieilli, sa
        # ligne revient
        parts = (Fragment(tie), Fragment(phrase("social.register.ours"), heading=True),
                 *(Fragment(f"- {to_you(text)}", (memory_c.provenance_of(i),), tuple(shown)) for i, text, shown in ours))
        return SectionBody("\n".join(f.text for f in parts), provenance=tuple(memory_c.provenance_of(i) for i, _t, _s in ours),
                           fragments=parts)
    return SectionBody(tie)


@SOCIAL.enricher("profile_text", episodes=CONVERSATIONAL, deadline_ms=500)
async def _profile_text(s: SocialState, frame: Frame, ports: Mapping[str, Any]) -> dict[str, str] | None:
    store = ports.get("store")
    ep, aud = frame.episode, frame.audience
    if store is None or ep is None or not ep.target or aud is None or not aud.private_ok:
        return None
    profile = s.profiles.get(frame.get(identity_c.PERSON(ep.target)))
    if profile is not None and profile.masked:
        return None  # un élément qu'elle reprenait est devenu secret : elle se tait jusqu'à sa réécriture
    refs = refs_of(profile) if profile is not None else []
    return store.content(refs) if refs else None


#: ce qui n'appartient qu'à vous, montré au plus
BETWEEN_SHOWN = 4


def between_us(store: Any, frame: Frame, person: str) -> tuple[tuple[int, str, tuple[int, ...]], ...]:
    """Ce qui n'appartient qu'à elle et à cette personne (``memory`` : un surnom, leur blague) — de première main :
    ce que la personne lui en a dit, ou ce qu'elle-même en a dit, jamais ce qu'un tiers en raconte ; seulement ce qui
    ne concerne qu'elles deux (« Sam et Léa m'appellent Mimi » n'est pas à Sam seul), et ce que le verdict de la
    mémoire laisse dire ici (audit du 2026-10-09). Chacun : (son numéro, son texte, les tours du fil qui dispensent
    de le redire — ``memory.shown_by_thread``, ADR 0263)."""
    handles = identity_c.own_keys(frame.get, person)  # sa clé, ses adresses, les noms reliés (ADR 0351)
    v = memory_c.KNOWLEDGE
    rows = knowns(store.query_mind(
        memory_c.select_known().where(v.c.kind == memory_c.BELIEF, v.c.status == memory_c.ACTIVE_STATUS, v.c.between_us == 1,
                                      memory_c.concerning(v, handles))
        .order_by(v.c.importance.desc(), v.c.id.desc()).limit(BETWEEN_SHOWN * 2)), memory_c.KNOWN_COLUMNS)
    aud = frame.audience
    resolve, presumed = identity_c.resolvers(frame.get)
    out = []
    for k in rows:
        if not k.text or not set(k.told_by) <= set(handles) or not set(k.about) <= set(handles):
            continue
        if aud is None or not admits(k.lineage, person, aud, resolve=resolve, presumed=presumed).ok:
            continue
        out.append((k.id, k.text, memory_c.shown_by_thread(k.sources, k.touched_at, frame.now)))
    return tuple(out[:BETWEEN_SHOWN])


@SOCIAL.enricher("between_us", episodes=CONVERSATIONAL, deadline_ms=500)
async def _between_us(s: SocialState, frame: Frame, ports: Mapping[str, Any]
                      ) -> tuple[tuple[int, str, tuple[int, ...]], ...] | None:
    """Avec une amie ou une proche, en privé : ce qui n'appartient qu'à vous."""
    store = ports.get("store")
    ep, aud = frame.episode, frame.audience
    if store is None or ep is None or not ep.target or aud is None or not aud.private_ok:
        return None
    person = frame.get(identity_c.PERSON(ep.target))
    if not is_identifiable(person) or frame.get(c.CLOSENESS(person)) not in (c.FRIEND, c.CLOSE):
        return None
    return between_us(store, frame, person) or None


# ── Outil : relire sa fiche de la personne en face (même porte que la section) ──

SOCIAL.bundle("social", phrase("social.tools.bundle"))


class NoArgs(BaseModel):
    pass


@SOCIAL.tool("social_about", description=phrase("social.tools.about.description"),
             label=phrase("social.tools.about.label"), args=NoArgs, bundle="social",
             episodes=CONVERSATIONAL)
async def social_about(args: NoArgs, ctx: Any) -> str:
    aud = ctx.frame.audience
    if aud is None or not aud.private_ok:
        return phrase("social.tools.about.closed")
    enrich = {"profile_text": await _profile_text(ctx.state, ctx.frame, ctx.ports) or {}}
    # où vous en êtes (« CE QUI VOUS LIE »), puis sa fiche
    parts = (_tie(ctx.frame), readable(_about(ctx.state, ctx.frame, enrich), aud))
    return "\n".join(x for x in parts if x) or phrase("social.tools.about.empty")
