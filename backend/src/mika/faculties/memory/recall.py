"""Le rappel : ce qui lui revient pendant qu'elle parle à quelqu'un.

L'enrichisseur cherche ce qui ressemble à la conversation — le dernier
message, et les quelques précédents (« et lui, il va mieux ? » se comprend
avec ce qui précède). Rien sur un tour phatique (« bonne nuit », « ah
d'accord ») : on ne repense pas à sa vie à chaque politesse. Ne revient que
ce qui dépasse un seuil absolu **et** reste près du meilleur candidat ; ce qui
dort ne revient que sur un indice fort. Puis il garde ce qui peut se dire
devant cette audience, le classe (pertinence × ce qu'il en reste × lien avec
la personne × humeur × pas montré à l'instant), et rend :

- ses souvenirs et ce qu'elle sait (``CE QUI TE REVIENT``) — une personne
  qu'elle connaît, nommée dans le message ou juste avant, y fait revenir ce
  qu'elle sait d'elle ; « comment je t'appelle ? », ce qui n'appartient qu'à
  eux (ADR 0055) ; ce qui vient
  d'autres au-delà de l'anodin porte une étiquette qui nomme qui l'a confié ;
  ce qui ne peut pas se dire ici devient une ligne vague (elle sait qu'elle
  sait, sans un mot du contenu) ;
- ce qu'elle a vécu avec l'interlocuteur et d'autres (il était là) ;
- des extraits d'échanges passés **avec cette personne** (ou dans ce salon),
  cherchés à part — les extraits des autres n'étouffent pas ses souvenirs —
  et jamais ce que le fil montré contient déjà ; ni un échange qui n'apprend
  rien (« coucou Mika ! »), ni deux fois le même ;
- les promesses qu'elle lui a faites (sa fiche, donc seulement si elle est
  ouverte), et celle qu'il est temps de tenir (un jour sans heure : toute la
  journée) — quand quelque chose de grave la touche, seulement ce qui est dû
  aujourd'hui ; ce qui se passe dans sa vie (un entretien jeudi, et après :
  « alors ? » — envers une amie, la première chose qu'elle demanderait si ça
  compte ; une situation qui dure, son chat malade ; le jour d'un anniversaire,
  ses vœux). Quand quelque chose de grave la touche ces jours-ci (un deuil, une
  rupture), le banal se tait et ce qui compte passe après des nouvelles d'elle ;
- au premier mot d'une conversation (« salut ! »), ou quand elle écrit
  d'elle-même, ce que la personne lui a raconté de sa vie ces derniers jours
  (sa fiche, de première main) : « et Moustache, il va mieux ? » ne dépend plus
  du hasard d'une ressemblance ;
- quand on lui parle d'elle (« ton plat préféré ? »), ce qu'elle a déjà dit de
  ses goûts, de ses avis, de sa vie : elle ne se contredit pas.

Une croyance apprise il y a plus d'une semaine dit depuis quand (« appris il y
a 3 semaines ») ; un souvenir vécu avec quelqu'un à qui elle tient s'endort
moins vite.

Toute panne → rien (le tour part sans mémoire, jamais avec trop).

Ce module cherche et trie : ce qu'on cherche, les candidats et leur classement, l'enrichisseur ``recall``, ce qui
revient de la vie de la personne, de ses échanges passés et de ce qu'elle voit venir, et les formes qu'il rend
(``Recall``, ``Recalled``, ``Moment``). Ce qu'il a trouvé se dit en mots, section par section, dans
``recall_sections.py``. Il lit d'ailleurs, comme ses sections et ses outils :

- ce qui décide si un élément peut se dire devant qui écoute — son verdict, l'élément relu par son numéro, les
  personnes que ses clés désignent maintenant et leurs noms — dans ``hearing.py`` (la relecture de la nuit et la
  console le lisent aussi) ;
- les mots d'une ligne — ce qui en fait douter, ce qu'on en ressent, qui elle concerne, un jour dit comme on le dit —
  dans ``lines.py``.

Le temps d'un moment — s'il se passe aujourd'hui, si elles viennent d'en reparler, si la personne vient de le dire
fini (``happens_today``, ``followed_lately``, ``ended_lately``) — est dans ``life.py``, que ses sections lisent aussi.

La règle des sujets délicats — ce qui en devient une confidence (ADR 0099) — est dans ``delicate.py`` ; comment se lit
une ligne de ``memory_items`` ou de ``memory_testimonies`` (ses colonnes, ``item_columns``, ``testimony_of``), dans
``tables.py``.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select

from mika.contracts import affect as affect_c
from mika.contracts import agency as agency_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.memory import tables as tb
from mika.faculties.memory.cues import same_moment
from mika.faculties.memory.delicate import sensitivity_of
from mika.faculties.memory.faculty import (
    MEMORY,
    Feedback,
    MemoryState,
    by_motive,
    initiative_scopes,
    over,
    trial_proofs,
)
from mika.faculties.memory.hearing import (
    canon,
    felt_here,
    heard_confidence,
    items_by_id,
    names_of,
    presumed_of,
    presumer,
    verdict_of,
)
from mika.faculties.memory.life import (
    ended_lately,
    followed_lately,
    happens_today,
    still_followed,
    takes_up_moment,
)
from mika.faculties.memory.life_archive import by_ids
from mika.faculties.memory.lines import (
    concerned_name,
    contested_line,
    doubted,
    expected_line,
    faded,
    feelings,
    mood_of,
    sensed,
    settled,
)
from mika.faculties.memory.params import MemoryParams, params
from mika.faculties.memory.promises import due_now, due_today
from mika.faculties.memory.salience import (
    Item,
    Verdict,
    admissible,
    dormant,
    facets_sign,
    rank,
    salience,
    tag,
    touched,
    unsaid,
    unsaid_line,
    unsaid_public_line,
)
from mika.faculties.memory.speakers import mention_scope, scope_of
from mika.faculties.memory.tables import ITEM_COLUMNS, handle_key, item_columns
from mika.faculties.memory.veiled import Candidate, Veiled, asks_news, choose
from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.frame import Audience, Frame
from mika.kernel.language import english, quoted
from mika.kernel.prompt import neutral
from mika.ports.sql import alias_of
from mika.vocab import affect as A
from mika.vocab.days import when_fr, window_of
from mika.vocab.episodes import CONVERSATIONAL, Kind, goal_of
from mika.vocab.interests import CURIOSITY, asked_subject
from mika.vocab.people import is_identifiable, named_label, phone_label
from mika.vocab.phrasebook import phrase
from mika.vocab.privacy import Sensitivity
from mika.vocab.words import WORD, addresses_her, fold, stems, words

#: les mots d'une politesse : un tour qui n'a rien d'autre ne réveille aucun souvenir
PHATIC = frozenset("""
bonne bonnes nuit soiree soir journee matinee aprem bonjour bonsoir hello coucou salut hey yop accord daccord okay oki
cool super top genial parfait nickel bisous bises bisou plus tard bientot dodo ciao bye byebye lol mdr haha hahaha
hihi yes yep nope voila bref ouf merci beaucoup grave clair carrement exact exactement tranquille tkt dac fais quoi
ahah ahh ohh hmm hum mmh ptdr xptdr sinon allez drole marrant dingue wow waouh ouah chouette comment pourquoi
combien lequel laquelle appelle appelles appelait souvenir rappeler rappel
""".split()) | (frozenset("""
good night evening morning afternoon day hello hi hiya hey bye goodbye goodnight later soon tomorrow okay cool great
perfect nice lovely awesome brilliant super sure fine agreed deal thanks thank cheers welcome exactly right true fair
enough indeed totally absolutely definitely clear wow whoa damn gosh funny hilarious crazy haha hahaha hehe lol lmao
rofl omg idk tbh btw hmm yes yeah yep yup nope nah guess suppose whatever anyway doing what why how which remember
remind called name sleep well
""".split()) if english() else frozenset())
#: le poids des messages précédents dans la recherche (le dernier compte davantage)
CONTEXT_WEIGHT = 0.9
#: les messages précédents ne comptent que s'ils sont de la même conversation (pas d'hier)
CONTEXT_SPAN_US = HOUR
#: ce que vaut, en plus de la similarité des vecteurs, un élément qui contient tous les mots qui portent le
#: sujet du message (« samedi », « Moustache ») : un plongement multilingue rapproche volontiers « samedi »
#: de « hier soir » ; le mot lui-même ne trompe pas
LEXICAL_BONUS = 0.35
#: un échange encore à l'écran (sans fil connu) ne se répète pas
RECENT_EXCHANGE_US = 10 * MINUTE
#: au premier mot d'une conversation, ce qui la concerne, cherché parmi au plus tant d'éléments récents
_THEIR_LIFE_POOL = 40
#: Garder de quoi confronter deux expériences, sans évincer les autres sujets de sa vie.
_FEEDBACK_SHOWN = 2
#: on lui demande comment on l'appelle, son surnom, leur blague (replié) : ce qui n'appartient qu'à eux revient
_ABOUT_US = re.compile(r"\b(?:nick\s?names?|pet names?|what (?:do|did|should) (?:i|you|we) call|"
                       r"our (?:joke|inside joke|running joke|thing|bit|expression)|surnoms?|petits? noms?|comment (?:est-ce qu'?|est ce qu'?)?(?:(?:je|j'|j) "
                       r"(?:te |t'|t )?|on (?:te |t'))appel\w*|comment tu (?:m'|m |me )?appel\w*|"
                       r"tu m'?\s?appel\w* comment|"
                       r"je t'?\s?appel\w* comment|not(?:re|'?) (?:blague|expression|delire|truc)|"
                       r"nos (?:blagues|expressions|delires|trucs))")
#: ce qui n'appartient qu'à eux, rendu au plus
_BETWEEN_SHOWN = 4
#: au plus tant de personnes nommées dont ce qu'elle sait revient (« t'as des nouvelles de Sam ? »)
_NAMED_PEOPLE = 2
#: ce qui dit un lien de qui parle ou d'une personne nommée (qui elle est pour qui), rendu d'office, au plus tant
#: par personne
_LINKS_SHOWN = 3


# ── Ce que le rappel rend ─────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Recalled:
    item: Item
    verdict: Verdict
    label: str  # le texte à montrer, étiquette comprise
    evidence: tuple[int, ...] = ()
    #: ce qu'il en reste, en mots (``lines.faded``, ADR 0370) : « » tant que c'est net
    faded: str = ""
    lesson: str = ""
    trial: str = ""
    trial_id: int = 0
    trial_reactions: tuple[int, ...] = ()
    history: str = ""
    history_id: int = 0
    initiative: bool = False
    reactions: tuple[int, ...] = ()


def _add_recalled(bucket: list[Recalled], recalled: Recalled, cap: int, *,
                  separate: set[int] | None = None) -> None:
    """Présentation commune, après autorisation individuelle ; toutes les preuves restent distinctes."""
    def key(r):
        it = r.item
        return (it.kind, it.text.strip(), tuple(sorted(it.about)), it.knowledge_kind, it.holder,
                it.born_at // DAY, r.verdict.witness, r.label)
    for i, prior in enumerate(bucket):
        if separate and (prior.item.id in separate or recalled.item.id in separate):
            continue  # même formulation, expériences distinctes : chacune garde son propre verdict
        if key(prior) == key(recalled):
            ids = tuple(sorted({*(prior.evidence or (prior.item.id,)), recalled.item.id}))
            bucket[i] = replace(prior, evidence=ids)
            return
    if len(bucket) < cap:
        bucket.append(recalled)


@dataclass(frozen=True, slots=True)
class Exchange:
    id: int
    at: int
    user_text: str
    reply_text: str
    person: str = ""  # qui parlait (un salon en compte plusieurs)
    question: int | None = None
    #: le moment que sa question désigne (« ce que je t'ai dit lundi matin ») : il se cite même s'il est dans le fil
    dated: bool = False


@dataclass(frozen=True, slots=True)
class Moment:
    """Un moment de la vie de l'interlocuteur, tel qu'il peut se dire."""

    event: c.LifeEvent
    text: str
    verdict: Verdict
    label: str
    #: elle en a déjà parlé dans cette conversation (un moment à venir : pas la peine d'y revenir)
    mentioned: bool = False


@dataclass(slots=True)
class Recall:
    memories: list[Recalled] = field(default_factory=list)
    beliefs: list[Recalled] = field(default_factory=list)
    #: Les références communes pour le registre de social (numéro, texte, messages déjà dans le fil).
    between_us: tuple[tuple[int, str, tuple[int, ...]], ...] = ()
    exchanges: list[Exchange] = field(default_factory=list)
    #: (id, texte, échéance, échéance implicite, un jour sans heure)
    promised: list[tuple[int, str, int | None, bool, bool]] = field(default_factory=list)
    #: parmi elles, celles qu'il est temps de tenir (le moment dit est là)
    due_now: set[int] = field(default_factory=set)
    unsaid: list[str] = field(default_factory=list)
    moments: list[Moment] = field(default_factory=list)
    #: ce qu'elle voit venir : le monde, et ce qu'elle vivra à travers quelqu'un (ADR 0084)
    ahead: list[Moment] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    name: str = ""
    #: ce qu'elle a déjà dit d'elle-même (ses goûts, ses avis, sa vie) et qui touche le message
    self_said: list[Item] = field(default_factory=list)
    #: proche, ou amie : la première chose qu'une amie demanderait
    close: bool = False
    #: quelque chose de grave la touche ces jours-ci (``memory.hard_times``) : le banal se tait
    hard: bool = False
    #: … et c'est qu'elle a dit aller très mal (``memory.distressed``, ADR 0327)
    distressed: bool = False
    #: les prénoms dits ici qu'elle connaît dans son cercle : (prénom, combien de personnes de ce nom, ce que la seule
    #: est pour elle — ``social.CLOSE``, ``FRIEND``, ou propriétaire)
    acquainted: list[tuple[str, int, str]] = field(default_factory=list)
    #: ce qu'elle peut raconter sans nommer personne à qui l'écoute (ADR 0091)
    veiled: list[Veiled] = field(default_factory=list)
    #: sa réserve envers qui lui parle, qu'elle ne connaît que par on-dit (``reserve``, ADR 0361, à l'essai)
    reserve: str = ""
    #: ce qu'elle a déjà raconté à qui est en face : élément → quand, pour la dernière fois (``told_here``, ADR 0367)
    told: dict[int, int] = field(default_factory=dict)


# ── Ce que dit le message, et les gens qu'il nomme ────────────────────────


#: au plus tant de prénoms connus signalés par réponse
ACQUAINTED_SHOWN = 3
#: ses avis sur une personne nommée lus pour trouver celui qui peut se dire ici, au plus (ADR 0361)
VIEWS_TRIED = 4
#: ce qu'est pour elle une propriétaire, dans ``Recall.acquainted``
OWNER = "owner"


def acquainted(frame: Frame, text: str, interlocutor: str | None) -> list[tuple[str, int, str]]:
    """Les prénoms dits ici qu'elle connaît : quelqu'un de son cercle (une amie, une proche, sa propriétaire) qui le
    porte, hors l'interlocuteur. Sans rien sur cette personne : savoir qu'elle la connaît — et que ce n'est peut-être
    pas la même — suffit à ne pas répondre « je ne la connais pas » (sonde réelle du 2026-10-10 : « Carol, je ne lui
    ai jamais parlé », d'une amie qui lui avait écrit le matin même)."""
    said = set(WORD.findall(fold(text)))
    if not said:
        return []
    her = WORD.findall(fold(self_c.name_of(frame.get(self_c.PERSONA))))
    owners = set(frame.get(identity_c.OWNERS) or ())
    by_name: dict[str, set[str]] = {}
    shown: dict[str, str] = {}
    for person in sorted({*(frame.get(social_c.CIRCLE) or ()), *owners}):
        if person == interlocutor or not is_identifiable(person):
            continue
        name = " ".join(frame.get(identity_c.IDENTITY(person)).name.split())
        first = next(iter(WORD.findall(fold(name))), "")
        if len(first) < 3 or first in her:
            continue
        by_name.setdefault(first, set()).add(person)
        shown.setdefault(first, name.split()[0])
    out: list[tuple[str, int, str]] = []
    for first, persons in sorted(by_name.items()):
        if first not in said:
            continue
        one = next(iter(persons))
        relation = OWNER if one in owners else frame.get(social_c.CLOSENESS(one))
        out.append((shown[first], len(persons), relation if len(persons) == 1 else ""))
    return out[:ACQUAINTED_SHOWN]


def phatic(text: str) -> bool:
    """Une politesse, un acquiescement : rien qui oriente un souvenir."""
    return not [w for w in words(text) if w not in PHATIC]


def about_any(keys: Sequence[str]) -> Any:
    """La condition « l'élément concerne l'une de ces clés » (``memory_about``, indexée par personne)."""
    ab = tb.about()
    return tb.items().c.id.in_(select(ab.c.item).where(ab.c.person.in_(sorted({handle_key(k) for k in keys}))))


def about_us(text: str) -> bool:
    """On lui demande ce qui n'appartient qu'à eux : comment on l'appelle, son surnom, leur blague (« tu te souviens
    comment je t'appelle ? » — une question faite de mots qui, sinon, ne réveillent rien)."""
    return bool(_ABOUT_US.search(fold(text)))


def between_us(frame: Frame, store: Any, person: str, aud: Audience, memo: dict[str, str]) -> list[tuple[Item,
                                                                                                         Verdict]]:
    """Ce qui n'appartient qu'à elle et à cette personne (un surnom, leur blague), tel que ça peut se dire ici :
    à la personne elle-même, en privé (dit en privé : jamais en public)."""
    if not is_identifiable(person) or not aud.private_ok or aud.public or aud.room or (aud.person and aud.person != person):
        return []
    # ses clés devant elle (ADR 0351) : la sienne, ses adresses, les noms qu'on lui a reliés — jamais ce qu'un
    # téléphone a montré d'elle, qui reste à qui l'a montré
    keys = identity_c.own_keys(frame.get, person)
    t = tb.items()
    rows = store.query_mind(select(*item_columns())
                            .where(t.c.kind == c.BELIEF, t.c.status == c.ACTIVE_STATUS, t.c.between_us == 1,
                                   about_any(keys))
                            .order_by(t.c.importance.desc(), t.c.id.desc()).limit(_BETWEEN_SHOWN * 2))
    out = []
    for row in rows:
        item = Item.of(dict(zip(ITEM_COLUMNS, row, strict=True)))
        if not item.text or not set((*item.told_by, *item.about)) <= set(keys):
            continue
        verdict = verdict_of(frame, item, person, aud, memo, store)
        if verdict.ok:
            out.append((item, verdict))
    return out[:_BETWEEN_SHOWN]


def references(frame: Frame, store: Any, person: str, aud: Audience,
               memo: dict[str, str]) -> tuple[tuple[int, str, tuple[int, ...]], ...]:
    """La même lecture pour le registre et pour une question explicite sur un surnom (ADR 0443)."""
    return tuple((it.id, it.text, c.shown_by_thread(it.sources, it.touched_at, frame.now))
                 for it, _ in between_us(frame, store, person, aud, memo))


def named_people(frame: Frame, store: Any, text: str, interlocutor: str | None,
                 memo: dict[str, str], scope: str | None = None) -> dict[str, tuple[str, ...]]:
    """Les personnes qu'elle connaît (dont elle sait quelque chose) nommées dans ce texte — par leur nom ou leur
    prénom, quand un seul le porte (deux Alice ne se devinent pas) —, hors l'interlocuteur : la personne (sa clé) →
    les clés sous lesquelles elle est notée. « qq a des nouvelles de Sam ? », puis « toi tu sais comment il va ? »
    (sonde réelle du 2026-10-03 : rien ne revenait, et elle répondait « j'ai pas de nouvelles non plus »).

    Une « Alice » dont on lui a parlé ailleurs, que personne n'a reliée (``scope`` : la portée de cette
    conversation-ci), n'est pas celle qu'on nomme ici : elle ne rend pas le prénom ambigu. Une mention que
    l'identité présume être une personne connue (la seule de ce nom, ADR 0075) se range sous elle : elle y pense,
    ce que dit la mention restant marqué d'un doute (``doubted``).

    On retrouve quelqu'un par le registre (``registered``, ADR 0351) : deux clés d'une même personne du registre —
    un nom qu'on lui a relié, ce qu'un téléphone a montré d'elle — ne font pas deux « Élodie » qu'on ne saurait
    départager. Ce qui revient d'elle passe ensuite par le verdict, clé par clé."""
    said = " ".join(WORD.findall(fold(text)))
    if not said:
        return {}
    her = " ".join(WORD.findall(fold(self_c.name_of(frame.get(self_c.PERSONA)))))
    # son prénom seul aussi : « salut Léa ! » s'adresse à elle, pas à une autre Léa qu'elle connaît
    her_first = her.split()[0] if " " in her else her
    tokens = set(said.split())
    a, i = alias_of(tb.about(), "a"), alias_of(tb.items(), "i")
    rows = store.query_mind(select(a.c.person).distinct().select_from(a.join(i, i.c.id == a.c.item))
                            .where(i.c.status == c.ACTIVE_STATUS, i.c.kind.in_((c.EPISODE_MEMORY, c.BELIEF))))
    raw = {str(k) for (k,) in rows if k}
    by_name: dict[str, set[str]] = {}
    keys_of: dict[str, set[str]] = {}
    here: dict[str, str] = {}
    for k in sorted(raw):
        person = registered(frame, k, memo)
        # une mention faite ici même est ce que ce nom désigne dans cette conversation (la collègue dont Bob parle,
        # pas l'Alice qu'elle connaît) ; d'ailleurs, présumée, elle rejoint la personne qu'on présume (ADR 0075)
        local = person == k and scope is not None and scope_of(k) == scope
        if person == k and not local:
            person = presumed_of(frame, k, memo) or k
        if scope is not None and person == k and scope_of(k) not in (None, scope):
            continue  # une mention d'une autre conversation, reliée à personne
        keys_of.setdefault(person, set()).add(k)
        name = named_label(k) if k.startswith("name:") else phone_label(k) or frame.get(identity_c.IDENTITY(k)).name
        folded = " ".join(WORD.findall(fold(name or "")))
        for n in {folded, *folded.split()[:1]}:
            if len(n) >= 3:
                by_name.setdefault(n, set()).add(person)
                if local:
                    here[n] = person
    out: dict[str, tuple[str, ...]] = {}
    me = registered(frame, interlocutor, memo) if interlocutor else None
    for n in sorted(by_name, key=lambda n: (-len(n), n)):
        persons = {here[n]} if n in here else by_name[n]
        hit = re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said) if " " in n else n in tokens
        if not hit or len(persons) != 1:
            continue
        person = next(iter(persons))
        if person not in (interlocutor, me) and person not in out and n not in (her, her_first):
            out[person] = tuple(sorted(keys_of.get(person, ())))
    return dict(list(out.items())[:_NAMED_PEOPLE])


def registered(frame: Frame, key: str, memo: dict[str, str]) -> str:
    """La personne qu'une clé désigne quand il s'agit de la *retrouver* (ADR 0351) : celle du verdict (``canon``),
    sinon celle du registre (``identity.KNOWN`` : une liaison d'office, une clé du téléphone qu'on a reliée), sinon
    elle-même. Ce qui peut s'en dire reste au verdict. Lue une fois par clé (``memo``, à côté de ``canon``)."""
    slot = "@" + key
    if slot not in memo:
        person = canon(frame, (key,), memo)[0]
        memo[slot] = person if person != key else frame.get(identity_c.KNOWN(key)) or key
    return memo[slot]


def about_named(frame: Frame, store: Any, named: Mapping[str, tuple[str, ...]], p: MemoryParams) -> list[Item]:
    """Ce qu'elle sait de chaque personne nommée, quelques éléments, les plus importants et les plus frais d'abord
    (ils passent ensuite par les verdicts habituels : en salon, « pas à toi d'en parler » ; un secret, rien)."""
    out: list[Item] = []
    for keys in named.values():
        if keys:
            out += _held_about(frame, store, p, about_any(keys))
    return out


#: une période, pas un moment : au-delà d'un jour (un week-end, une semaine, un mois), le temps ramène aussi ce
#: qu'elle a vécu et appris (ADR 0371)
WIDE_US = 36 * HOUR
#: ce qui est né dans une période, lu au plus (les plus importants)
_PERIOD_POOL = 24


def wide(window: tuple[int, int]) -> bool:
    """Une période (« la semaine dernière », « en octobre dernier »), pas un moment (« hier soir », « lundi »)."""
    return window[1] - window[0] > WIDE_US


def born_within(store: Any, window: tuple[int, int], limit: int = _PERIOD_POOL) -> list[Item]:
    """Ses souvenirs et ses croyances encore tenus nés dans cette période (ADR 0371), les plus importants d'abord,
    relus entiers (une croyance avec ses témoignages, comme ``_held_about``). Ses avis sur les gens n'y sont pas."""
    t = tb.items()
    ids = [int(i) for (i,) in store.query_mind(
        select(t.c.id).where(t.c.kind.in_((c.EPISODE_MEMORY, c.BELIEF)), t.c.status == c.ACTIVE_STATUS,
                             c.not_own(t.c.origin), t.c.born_at >= window[0], t.c.born_at < window[1])
        .order_by(t.c.importance.desc(), t.c.id.desc()).limit(limit))]
    return list(items_by_id(store, ids).values())


def _held_about(frame: Frame, store: Any, p: MemoryParams, *where: Any) -> list[Item]:
    """Ses souvenirs et ses croyances encore tenus qui répondent à ``where`` : quelques-uns, les plus importants et
    les plus frais d'abord (parmi les ``_THEIR_LIFE_POOL`` plus importants), relus entiers — une croyance avec ses
    témoignages (``items_by_id``) : sans eux, le verdict et ce que la personne en ressent se liraient sur l'élément
    entier, et ce qu'un témoin a confié en secret passerait par la voix d'un autre (ADR 0080, 0083). Ses avis sur les
    gens n'y sont pas : choisis avant tout verdict, ils y prendraient la place de ce qui peut se dire (ADR 0361)."""
    t = tb.items()
    rows = store.query_mind(select(*item_columns())
                            .where(t.c.kind.in_((c.EPISODE_MEMORY, c.BELIEF)), t.c.status == c.ACTIVE_STATUS,
                                   c.not_own(t.c.origin), *where)
                            .order_by(t.c.importance.desc(), t.c.id.desc()).limit(_THEIR_LIFE_POOL))
    items = [Item.of(dict(zip(ITEM_COLUMNS, r, strict=True))) for r in rows]
    items.sort(key=lambda it: (-it.importance * min(1.0, salience(it, frame.now, p)), -it.id))
    chosen = [it.id for it in items[: max(1, p.max_person_items)]]
    whole = items_by_id(store, chosen)
    return [whole[i] for i in chosen if i in whole]


def between_named(frame: Frame, store: Any, named: Mapping[str, tuple[str, ...]], p: MemoryParams,
                  person: str | None, memo: dict[str, str]) -> list[Item]:
    """Ce qui concerne à la fois deux personnes nommées (ADR 0357) : « ça en est où entre Karim et Léa ? » parle
    d'eux deux — les fleurs qu'il lui a offertes —, pas de ce que chacun a de plus important. Quelques éléments par
    paire ; le rappel les passe devant, sous ses règles habituelles (le sommeil, les verdicts).

    Passer devant, c'est revenir d'office : sous les clés reliées de chacun seulement (pas une mention qu'on présume
    être lui, ADR 0075), et jamais ce qui se serait dit dans le dos de qui parle (``behind_their_back``)."""
    kept = {who: tuple(k for k in keys if registered(frame, k, memo) == who) for who, keys in named.items()}
    out: list[Item] = []
    for (_, mine), (_, theirs) in combinations(kept.items(), 2):
        if mine and theirs:
            out += [item for item in _held_about(frame, store, p, about_any(mine), about_any(theirs))
                    if not behind_their_back(frame, item, person, memo)]
    return out


def her_views(frame: Frame, store: Any, named: Mapping[str, tuple[str, ...]], person: str | None, aud: Audience,
              memo: dict[str, str]) -> list[Item]:
    """Son avis sur chaque personne nommée (ADR 0361) : le dernier qui peut se dire ici, un par personne — après un
    on-dit, ce qu'elle s'est forgé en lui parlant. Il revient en plus de ce que le rappel en garde, même endormi,
    sous le verdict ; seulement quand on nomme la personne, jamais par les liens d'office (un sermon tout prêt)."""
    t = tb.items()
    out: list[Item] = []
    for keys in named.values():
        if not keys:
            continue
        ids = [int(i) for (i,) in store.query_mind(
            select(t.c.id).where(t.c.kind == c.BELIEF, t.c.status == c.ACTIVE_STATUS, t.c.origin.in_(sorted(c.OWN)),
                                 about_any(keys)).order_by(t.c.id.desc()).limit(VIEWS_TRIED))]
        whole = items_by_id(store, ids)
        sayable = (whole[i] for i in ids if i in whole)
        if (view := next((it for it in sayable if verdict_of(frame, it, person, aud, memo, store).ok), None)):
            out.append(view)
    return out


def wary(origin: str | None, empathy: Sequence[tuple[str, float]]) -> bool:
    """Un avis préliminaire qu'elle a vécu mal — son ressenti envers la personne, jugé par la relecture, jamais
    deviné : si la personne lui écrit, elle reste un peu sur la réserve (``reserve``, ADR 0361, à l'essai). La console
    le lit d'ici."""
    return origin == c.OWN_PRELIMINARY and facets_sign(tuple(empathy)) < 0


def reserve(frame: Frame, store: Any, person: str, aud: Audience, p: MemoryParams, name: str) -> str:
    """Sa réserve envers qui lui parle, quand elle ne le connaît que par on-dit (ADR 0361, à l'essai) : un avis
    préliminaire sur la personne qu'elle vit mal (son ressenti, jugé par la relecture), aucun avis forgé encore, et
    peu de messages d'elle (``reserve_messages`` ; 0 l'éteint). Une exception à 0082 et à ``unsaid`` : une ligne sans
    contenu, sans source, sans même dire qu'on lui a parlé de la personne ; en privé seulement (pas de salon)."""
    if not p.reserve_messages or not aud.private_ok or not is_identifiable(person):
        return ""
    t = tb.items()
    rows = store.query_mind(select(*item_columns()).where(
        t.c.kind == c.BELIEF, t.c.status == c.ACTIVE_STATUS, t.c.origin.in_(sorted(c.OWN)),
        about_any(identity_c.own_keys(frame.get, person))))
    views = [Item.of(dict(zip(ITEM_COLUMNS, row, strict=True))) for row in rows]
    if any(v.origin == c.OWN_FORMED for v in views) or not any(wary(v.origin, v.empathy) for v in views):
        return ""
    try:
        if frame.get(social_c.CONTACT(person)).inbound > p.reserve_messages:
            return ""  # elle a eu le temps de s'en faire son idée
    except KeyError:
        pass
    return phrase("memory.recall.reserve", who=name or phrase("memory.names.someone"))


def behind_their_back(frame: Frame, item: Item, person: str | None, memo: dict[str, str]) -> bool:
    """L'élément concerne-t-il qui parle sans qu'il l'ait dit ni entendu lui-même ? Le lui ramener d'office serait
    lui dire qu'on a parlé de lui (ADR 0357). « Le concerne » se lit au plus large : par le verdict, par le registre
    (une clé du téléphone qu'on lui a reliée) et par la présomption (une mention qu'on présume être lui, ADR 0075) —
    ici on retient, on n'ouvre rien. « Dit ou entendu » : l'un de ses témoignages compris."""
    if person is None:
        return False
    me = {person, registered(frame, person, memo)}
    subjects = (*item.about, *((item.holder,) if item.holder else ()))
    if not any(registered(frame, k, memo) in me or presumed_of(frame, k, memo) in me for k in subjects):
        return False
    keys = {*item.told_by, *item.heard_by, *(k for t in item.testimonies for k in (*t.told_by, *t.heard_by))}
    return not any(registered(frame, k, memo) in me for k in keys)


def tied_beliefs(frame: Frame, store: Any, named: Mapping[str, tuple[str, ...]], person: str | None,
                 memo: dict[str, str]) -> tuple[list[Item], set[int]]:
    """Ce qui dit un lien de qui parle et de chaque personne nommée (ADR 0357) : les croyances encore tenues d'où
    viennent leurs liens du graphe social, lus dans les deux sens (``social.links_touching``) — « Sam a un fils,
    Hugo », « Karim et Léa se sont connus à l'asso de jeux ». Rend celles que le rappel montre d'office (quelques-unes
    par personne) et toutes celles qui ne dorment pas (leurs numéros).

    - De qui parle : seulement les liens qu'il a dits lui-même (« le petit », « mon ex » ne nomment personne).
    - D'une personne nommée : ses liens, sous ses clés reliées — une mention seulement présumée la désigner n'en
      est pas (ADR 0075 : y penser, jamais la traiter comme elle).
    - Jamais d'office ce qui se serait dit dans le dos de qui parle (``behind_their_back``) : nommer Karim devant
      Léa ne lui ramène pas ce que Sam a raconté d'eux deux (le rappel ordinaire en décide, sous le verdict).
    - L'ordre : ce qui relie à une autre personne présente (nommée, ou qui parle), puis la famille et le couple (qui
      quelqu'un est pour un autre), puis le plus récent.
    - Pour une même paire et une même sorte, le dernier dit *qui peut se dire ici* : ce qu'un autre a confié depuis
      ne fait pas taire ce que la personne a dit elle-même.

    Le rappel les repasse par les verdicts habituels : revenir d'office n'ouvre rien."""
    people: dict[str, tuple[str, ...]] = {}
    if person is not None and is_identifiable(person):
        people[person] = identity_c.own_keys(frame.get, person)
    for who, keys in named.items():
        people.setdefault(who, tuple(k for k in keys if registered(frame, k, memo) == who))
    t = social_c.relations_table()
    first: dict[int, Item] = {}
    awake: set[int] = set()
    for who, keys in people.items():
        if not keys:
            continue
        rows = store.query_mind(social_c.links_touching(keys).order_by(t.c.item.desc(), t.c.subject, t.c.key)
                                .limit(social_c.LINKS_READ))
        edges = [(str(subject), social_c.known_relation(payload)) for subject, _item, payload in rows]
        if who == person:  # avant de rien relire : ce que d'autres ont dit de ses liens ne compte pas dans la borne
            edges = [(subject, edge) for subject, edge in edges if person in canon(frame, edge.told_by, memo)]
        whole = items_by_id(store, sorted({edge.item for _, edge in edges}))
        mine, selves = set(keys), {who, registered(frame, who, memo)}
        present = {person, *named} - selves - {None}
        ranked: list[tuple[tuple[bool, bool, int, int], tuple[str, str], Item]] = []
        for subject, edge in edges:
            item = whole.get(edge.item)
            if item is None or item.kind != c.BELIEF or item.status != c.ACTIVE_STATUS:
                continue  # la croyance ne tient plus : le lien ne dit plus rien
            far = registered(frame, edge.other if subject in mine else subject, memo)
            if far in selves or behind_their_back(frame, item, person, memo):
                continue  # deux clés d'une même personne ne font pas un lien ; rien dans le dos de qui parle
            awake.add(item.id)
            ranked.append(((far not in present, edge.kind not in social_c.DEFINING, -edge.at, -item.id),
                           (far, edge.kind), item))
        taken: set[tuple[str, str]] = set()
        picked: set[int] = set()
        for _rank, pair, item in sorted(ranked, key=lambda r: r[0]):
            if pair in taken or not verdict_of(frame, item, person, frame.audience, memo, store).ok:
                continue  # la même paire, la même sorte, dit plus récemment ailleurs — ou qui ne peut pas se dire ici
            taken.add(pair)
            picked.add(item.id)
            first.setdefault(item.id, item)
            if len(picked) == _LINKS_SHOWN:
                break
    return list(first.values()), awake


# ── Ce qu'on cherche ──────────────────────────────────────────────────────


def query_of(frame: Frame, store: Any) -> str:
    """Le dernier message (ou, pour une initiative, ce qui la motive)."""
    ep = frame.episode
    if ep is None:
        return ""
    reply_to = ep.attrs.get("reply_to")
    if reply_to is not None:
        thread = transcript_c.thread_table()
        rows = store.query_mind(select(thread.c.text).where(thread.c.id == reply_to))
        if rows:
            return str(rows[0][0])
    args = ep.attrs.get("args") or {}
    return " ".join(str(v) for k, v in args.items() if str(k).startswith("brief:"))


def context_of(frame: Frame, store: Any, n: int) -> str:
    """Les messages qui précèdent le dernier, de la même personne (ou du
    même salon) et de la même conversation (moins d'une heure avant), jusqu'à
    ``n`` en tout : la conversation, pas une phrase — ni celle d'hier."""
    ep = frame.episode
    reply_to = ep.attrs.get("reply_to") if ep is not None else None
    if ep is None or reply_to is None or n <= 1:
        return ""
    since = frame.now - CONTEXT_SPAN_US
    room = ep.attrs.get("room")
    t = transcript_c.thread_table()
    where = (t.c.room == handle_key(room),) if room else (t.c.person == handle_key(ep.target), t.c.room.is_(None))
    rows = store.query_mind(select(t.c.text).where(*where, t.c.role == "user", t.c.id < reply_to, t.c.at >= since)
                            .order_by(t.c.id.desc()).limit(n - 1))
    return " ".join(str(r[0]) for r in reversed(rows))


def topic(text: str) -> set[str]:
    """Les mots qui portent le sujet d'un message (radicaux, sans les mots
    vides ni les politesses)."""
    return {w[:6] for w in words(text, min_len=4) if w not in PHATIC}


def relevance(similarity: float, wanted: set[str], text: str) -> float:
    """La similarité des vecteurs, plus un bonus pour la part des mots du
    sujet que l'élément contient (un mot sur deux vaut déjà 70 % du bonus) :
    la recherche hybride."""
    if not wanted:
        return similarity
    return similarity + LEXICAL_BONUS * math.sqrt(len(wanted & stems(text)) / len(wanted))


# ── Ce qu'elle raconterait sans nommer personne (ADR 0091) ────────────────


def candidate_of(frame: Frame, item: Item, person: str | None, memo: dict[str, str], store: Any) -> Candidate:
    return Candidate(item, canon(frame, item.about, memo), canon(frame, item.told_by, memo),
                     canon(frame, item.heard_by, memo), sensitivity_of(frame, item, person, store))


def news(frame: Frame, store: Any, person: str, aud: Audience, p: MemoryParams, memo: dict[str, str]) \
        -> list[Candidate]:
    """On lui demande des nouvelles : ce qu'elle a appris de récent sur d'autres et qui ne se dit pas nommé ici, le
    plus important d'abord — de quoi raconter sans nommer personne (ADR 0091)."""
    since = frame.now - round(p.veiled_fresh_days * DAY)
    t = tb.items()
    ids = [int(i) for (i,) in store.query_mind(
        select(t.c.id).where(t.c.status == c.ACTIVE_STATUS, t.c.veiled != "", t.c.kind.in_((c.EPISODE_MEMORY, c.BELIEF)),
                             t.c.born_at >= since).order_by(t.c.importance.desc(), t.c.id.desc()).limit(30))]
    found = items_by_id(store, ids)
    return [candidate_of(frame, found[i], person, memo, store) for i in ids
            if i in found and not verdict_of(frame, found[i], person, aud, memo, store).ok]


#: les éléments qui ont une version sans nom parmi lesquels on cherche à part (les plus récents)
VEILED_POOL = 500


def veiled_pool(store: Any) -> tuple[int, ...]:
    """Les souvenirs et croyances qui ont une version sans nom (ADR 0091), les plus récents d'abord."""
    t = tb.items()
    return tuple(int(i) for (i,) in store.query_mind(
        select(t.c.id).where(t.c.status == c.ACTIVE_STATUS, t.c.veiled != "", t.c.kind.in_((c.EPISODE_MEMORY, c.BELIEF)))
        .order_by(t.c.id.desc()).limit(VEILED_POOL)))


# ── Chercher et classer ───────────────────────────────────────────────────


async def search(vectors: Any, query: str, context: str, k: int, **kw: Any) -> tuple[dict[int, float],
                                                                                dict[int, float]]:
    """Les plus proches du dernier message, et de la conversation qui le
    précède : les similarités des deux recherches (la seconde vide sans contexte)."""
    near = {key: float(sim) for key, sim in await vectors.search(query, k, **kw)}
    wider: dict[int, float] = {}
    if context.strip():
        wider = {key: float(sim) for key, sim in await vectors.search(f"{context} {query}", k, **kw)}
    return near, wider


def best_of_searches(a: dict[int, float], b: dict[int, float]) -> dict[int, float]:
    """Deux recherches réunies : pour chaque candidat, sa meilleure similarité."""
    out = dict(a)
    for key, sim in b.items():
        out[key] = max(sim, out.get(key, sim))
    return out


def scored(near: dict[int, float], wider: dict[int, float], texts: Mapping[int, str], query: str,
           context: str) -> dict[int, float]:
    """La pertinence de chaque candidat : la meilleure du message seul et de
    la conversation (un peu moins), chacune hybride (vecteurs + mots du sujet)."""
    own, around = topic(query), topic(f"{context} {query}")
    out: dict[int, float] = {}
    for key in {*near, *wider}:
        text = texts.get(key, "")
        best = relevance(near[key], own, text) if key in near else 0.0
        if key in wider:
            best = max(best, CONTEXT_WEIGHT * relevance(wider[key], around, text))
        out[key] = best
    return out


def above_floor(sims: dict[int, float], p: MemoryParams) -> dict[int, float]:
    """Le seuil absolu, et l'écart au meilleur : le rappel suit le sujet."""
    if not sims:
        return {}
    floor = max(p.recall_floor, max(sims.values()) - p.recall_margin)
    return {k: s for k, s in sims.items() if s >= floor}


#: au plus tant de l'attachement d'une proche, d'une amie (quand l'attachement mesuré est plus faible)
_BOND_FLOOR = {social_c.CLOSE: 1.0, social_c.FRIEND: 0.5}


def bond_of(frame: Frame, keys: Sequence[str], memo: dict[str, float]) -> float:
    """Ce qui l'attache aux personnes d'un souvenir (0 à 1) : l'attachement mesuré, au moins ce que vaut une
    proche (1) ou une amie (½) — un souvenir avec elles s'endort moins vite."""
    best = 0.0
    for k in keys:
        if k.startswith("name:") or not is_identifiable(k):
            continue
        if k not in memo:
            memo[k] = max(frame.get(affect_c.BOND(k)), _BOND_FLOOR.get(frame.get(social_c.CLOSENESS(k)), 0.0))
        best = max(best, memo[k])
    return best


# ── L'enrichisseur ────────────────────────────────────────────────────────


@MEMORY.enricher("recall", episodes=CONVERSATIONAL, deadline_ms=2500,
                 reads=[identity_c.PERSON, identity_c.PRESUMED, identity_c.IDENTITY, identity_c.HANDLES,
                        identity_c.KEYS, identity_c.KNOWN, identity_c.OWNERS, social_c.CIRCLE, c.PROMISES_TO,
                        c.LIFE_EVENTS, c.AHEAD, self_c.TRIAL_FOR, c.PACE_FOR,
                        c.HARD_TIMES, c.DISTRESSED, affect_c.MOOD, affect_c.BOND, social_c.CLOSENESS,
                        social_c.CONTACT, social_c.HISTORY_FOR, social_c.COMPARISON])
async def _recall(s: MemoryState, frame: Frame, ports: Mapping[str, Any]) -> Recall | None:
    matches = await feedback_for(s, frame, ports) if s.feedback else ()
    out = await _gathered(frame, ports, matches)
    if out is not None:
        out.told = told_here(frame, ports.get("store"), out)
        if matches and out.memories:
            _feedback(s, frame, ports["store"], out, matches)
            _trial(s, frame, ports["store"], out)
        if s.dialogues and out.memories and not any(r.trial for r in out.memories):
            pairs = [(r.item, r.verdict) for r in out.memories if not r.evidence]
            if shared := history_of(s, frame, ports["store"], pairs, matches):
                item, line, revision = shared
                index = next(i for i, r in enumerate(out.memories) if not r.evidence and r.item.id == item)
                out.memories[index] = replace(out.memories[index], history=line, history_id=revision)
    return out


async def _comparable(s: MemoryState, frame: Frame, ports: Mapping[str, Any], person: str, current: int,
                      reasons: Sequence[str], notes: tuple[Feedback, ...]) -> set[int]:
    """Un autre fil du même sujet peut suggérer une comparaison, sans fusionner les deux moments.

    On rapproche les intitulés de première main, jamais les noms des personnes. Les deux moments et
    le souvenir restent soumis à leurs propres droits. Les anciennes empreintes de motif restent lisibles.
    """
    store = ports["store"]
    events = {ev.key: ev for ev in s.events.values()
              if ev.about == ev.told_by == (person,) and not ev.secret and ev.sensitivity < Sensitivity.CONFIDENCE
              and ev.text_ref and ev.outcome not in (c.CANCELLED, c.MOVED)}
    now = events.get(current)
    if not now or not c.can_raise(now, person):
        return set()
    # La durée de suivi et celle du rappel sont indépendantes. Ne recharge ni la vie entière, ni
    # le calendrier de l'arbitre. Seule la comparaison a besoin de ces anciens intitulés.
    missing = [f for f in notes if f.moment and f.moment not in s.events]
    if missing:
        p = params(frame.env.params_of("memory", frame.root))
        since = frame.now - round(p.person_recall_days * DAY)
        for ev in by_ids(store, {f.moment for f in missing if f.at >= since}):
            if (ev.about == ev.told_by == (person,) and not ev.secret and ev.sensitivity < Sensitivity.CONFIDENCE
                    and ev.text_ref and ev.outcome not in (c.CANCELLED, c.MOVED)):
                events.setdefault(ev.key, ev)
    candidates = {}
    for key, ev in events.items():
        if key == current or ev.ongoing != now.ongoing:
            continue
        eligible = by_motive(notes, reasons, f"{c.MOMENT_SUBJECT}{key}")
        if eligible:
            candidates[ev.id] = {f.reaction for f in eligible}
    if not candidates:
        return set()
    memo: dict[str, str] = {}
    allowed = {}
    for i, it in items_by_id(store, [now.id, *candidates]).items():
        if (it.kind != c.EVENT or it.status != c.ACTIVE_STATUS or it.secret or it.constraints
                or it.sensitivity >= Sensitivity.CONFIDENCE or it.about != it.told_by or it.about != (person,)):
            continue
        verdict = verdict_of(frame, it, person, frame.audience, memo, store)
        if verdict.ok and not verdict.witness and not verdict.secret and verdict.level < Sensitivity.CONFIDENCE:
            allowed[i] = it.text
    if not allowed.get(now.id):
        return set()
    names = (frame.get(identity_c.IDENTITY(person)).name,)
    text = allowed.pop(now.id)
    near = {i for i, old in allowed.items() if same_moment(text, old, names)}
    # La même expérience peut être décrite tout autrement. Limiter la recherche aux moments déjà autorisés.
    remaining = set(allowed) - near
    vectors = ports.get("vectors")
    if vectors is not None and remaining:
        p = params(frame.env.params_of("memory", frame.root))
        hits = await vectors.search(text, _FEEDBACK_SHOWN, kinds={c.EVENT}, keys=sorted(remaining), document=True)
        near.update(i for i, score in hits if i in remaining and score >= p.dedup_similarity)
    return {reaction for i in near for reaction in candidates[i]}


def _private_person(frame: Frame) -> str | None:
    ep, aud = frame.episode, frame.audience
    if (not ep or ep.kind not in (Kind.REPLY, Kind.INITIATIVE) or not ep.target
            or not aud or not aud.private_ok or aud.public or aud.room
            or any(ep.attrs.get(k) for k in ("room", "mode", "strand"))):
        return None
    person = frame.get(identity_c.PERSON(ep.target))
    return person if is_identifiable(person) and person == aud.person else None


def _private_notes(s: MemoryState, frame: Frame) -> tuple[Feedback, ...]:
    person = _private_person(frame) if s.feedback else None
    return tuple(f for f in reversed(s.feedback) if f.person == person) if person else ()


def _matching(s: MemoryState, frame: Frame, notes: tuple[Feedback, ...] | None = None) -> tuple[Feedback, ...]:
    """Fil et motif identiques. Une réponse ordinaire reste guidée par la conversation."""
    if notes is None:
        notes = _private_notes(s, frame)
    if not notes or frame.episode.kind == Kind.REPLY:
        return notes
    reasons, subject = agency_c.reasons_and_subject(frame.episode.attrs)
    exact = by_motive(notes, reasons, subject)
    if not agency_c.voluntary_talk(reasons, subject) or not any(f.pace for f in notes):
        return exact
    # Une question de rythme peut éclairer un autre sujet. Elle garde le même budget et le même verdict.
    pace = frame.get(c.PACE_FOR(frame.episode.target))
    current = tuple(f for f in notes if pace and f.reaction == pace.reaction)
    return current + tuple(f for f in exact if not f.pace)


async def feedback_for(s: MemoryState, frame: Frame, ports: Mapping[str, Any]) -> tuple[Feedback, ...]:
    """Le fil choisi passe avant les rapprochements possibles du même motif, y compris dans la recherche."""
    notes = _private_notes(s, frame)
    exact = _matching(s, frame, notes)
    ep = frame.episode
    if not ep or ep.kind != Kind.INITIATIVE or ports.get("store") is None:
        return exact
    reasons, subject = agency_c.reasons_and_subject(ep.attrs)
    current = c.moment_of(subject)
    if not current:
        return exact
    others = tuple(f for f in notes if f.scopes and f not in exact)
    if not others:
        return exact
    if not initiative_scopes(reasons, subject):
        return exact
    similar = await _comparable(s, frame, ports, others[0].person, current, reasons, others)
    return exact + tuple(f for f in others if f.reaction in similar)


def _allowed(item: Item, verdict: Verdict, person: str) -> bool:
    return (verdict.ok and not verdict.witness and not verdict.secret and verdict.level < Sensitivity.CONFIDENCE
            and item.status == c.ACTIVE_STATUS and item.kind == c.EPISODE_MEMORY
            and item.about == item.told_by == item.heard_by == (person,)
            and not item.constraints and not item.secret and not item.internal_only
            and item.sensitivity < Sensitivity.CONFIDENCE)


def lessons(matches: tuple[Feedback, ...], frame: Frame, store: Any,
            pairs: Sequence[tuple[Item, Verdict]]) -> dict[int, tuple[str, tuple[int, ...]]]:
    """Deux observations au plus, après le verdict, dans l'ordre vécu même sur un seul souvenir."""
    eligible = {item.id: (item, v) for item, v in pairs}
    notes = [f for f in matches
             if f.item in eligible and _allowed(*eligible[f.item], f.person)][:_FEEDBACK_SHOWN]
    if not notes:
        return {}
    texts = store.content([f.ref for f in notes])
    grouped: dict[int, list[tuple[str, int]]] = {}
    for note in sorted(notes, key=lambda f: f.reaction):
        if text := texts.get(note.ref):
            if note.requested and frame.episode.kind == Kind.INITIATIVE:
                text = phrase("memory.recall.requested", text=text)
            # Le souvenir porte la date du premier jour. Un renforcement peut être bien plus récent.
            if note.entry != note.item or any(n.item == note.item and n != note for n in notes):
                text = phrase("memory.recall.observed", age=c.age_words(note.at, frame.now), text=text)
            grouped.setdefault(note.item, []).append((text, note.reaction))
    return {item: (" / ".join(text for text, _ in lines), tuple(seq for _, seq in lines))
            for item, lines in grouped.items()}


def lesson_words(text: str, *, initiative: bool) -> str:
    words = quoted(neutral(text))
    if initiative:
        return phrase("memory.recall.before_contact", text=words)
    return phrase("memory.recall.lesson", text=words)


def _feedback(s: MemoryState, frame: Frame, store: Any, out: Recall, matches: tuple[Feedback, ...] | None = None) -> None:
    if matches is None:
        matches = _matching(s, frame)
    notes = lessons(matches, frame, store, [(r.item, r.verdict) for r in out.memories if not r.evidence])
    for i, r in enumerate(out.memories):
        if not r.evidence and r.item.id in notes:
            text, reactions = notes[r.item.id]
            out.memories[i] = replace(r, lesson=text, reactions=reactions, initiative=frame.episode.kind == Kind.INITIATIVE)


def _trial(s: MemoryState, frame: Frame, store: Any, out: Recall) -> None:
    """Un essai n'ouvre aucun souvenir. Il éclaire un retour déjà admis, si les deux preuves restent valides."""
    notes = _private_notes(s, frame)
    if not notes or frame.audience.level < Sensitivity.PERSONAL or not any(r.reactions for r in out.memories):
        return
    person = notes[0].person
    resolve, presumed = identity_c.resolvers(frame.get)
    if person not in {resolve(owner) for owner in frame.get(identity_c.OWNERS)}:
        return
    for trial in frame.get(self_c.TRIAL_FOR(person)):
        if not trial.allowed(person, frame.audience, resolve, presumed):
            continue
        if _show_trial(trial, notes, person, frame, store, out):
            break


def _sources_allowed(ids: set[int], frame: Frame, store: Any, person: str) -> bool:
    memo: dict[str, str] = {}
    items = items_by_id(store, sorted(ids))
    return items.keys() == ids and all(
        _allowed(it, verdict_of(frame, it, person, frame.audience, memo, store), person) for it in items.values())


def history_of(s: MemoryState, frame: Frame, store: Any, pairs: Sequence[tuple[Item, Verdict]],
               matches: tuple[Feedback, ...]) -> tuple[int, str, int] | None:
    """Une impression datée accompagne un souvenir déjà choisi, même si sa réaction est sortie du cache."""
    person = _private_person(frame)
    if not person or frame.audience.level < Sensitivity.PERSONAL:
        return None
    dialogue = s.dialogues.get(person)
    history = frame.get(social_c.HISTORY_FOR(person)) if dialogue else None
    if not history:
        return None
    notes = tuple(n for n in dialogue.reviewed if n.reaction in history.citations)
    if frame.episode.kind == Kind.INITIATIVE:
        reasons, subject = agency_c.reasons_and_subject(frame.episode.attrs)
        # Le rapprochement de situations récentes reste valable. Une ancienne ne donne aucun nouvel élan.
        allowed = {n.reaction for n in by_motive(notes, reasons, subject)} | {f.reaction for f in matches}
        # Le sujet retenu peut éclairer un souvenir déjà revenu. Ne pas ramener celui
        # qui a précisément fait renoncer à un autre sujet.
        proofs = (frame.episode.attrs.get("args") or {}).get("choice_sources")
        if proofs and (compared := frame.get(social_c.COMPARISON(frame.episode.target))):
            allowed.update(r for g, r, value in compared.links if value > 0 and g == (goal_of(subject) or 0)
                           and (compared.seq, r) in proofs)
        notes = tuple(n for n in notes if n.reaction in allowed)
    items = {n.item for n in notes}
    target = next((it.id for it, verdict in pairs if it.id in items and _allowed(it, verdict, person)), None)
    if target is None or not _sources_allowed({item for item, _ in history.readings}, frame, store, person):
        return None
    text = store.content([history.ref]).get(history.ref)
    if text:
        line = phrase("memory.recall.history", age=c.age_words(history.at, frame.now), text=quoted(neutral(text)))
        return target, line, history.revision
    return None


def _show_trial(trial: self_c.TrialRef, notes: tuple[Feedback, ...], person: str, frame: Frame,
                store: Any, out: Recall) -> bool:
    sources = trial_proofs(trial, notes)
    if not sources:
        return False
    ids = {f.item for f in sources}
    evidence = {f.reaction for f in sources}
    pos = next((i for i, r in enumerate(out.memories)
                if any(f.item == r.item.id and f.reaction in r.reactions for f in sources)), None)
    if pos is None:
        return False
    if not _sources_allowed(ids, frame, store, person):
        return False
    texts = store.content([trial.ref, *(f.ref for f in sources)])
    if texts.get(trial.ref) and all(texts.get(f.ref) for f in sources):
        r = out.memories[pos]
        reactions = r.reactions if r.initiative else tuple(sorted(set(r.reactions) | evidence))
        out.memories[pos] = replace(r, trial=quoted(neutral(texts[trial.ref])), reactions=reactions,
                                    trial_id=trial.id, trial_reactions=tuple(sorted(evidence)))
        return True
    return False


def told_here(frame: Frame, store: Any, recall: Recall) -> dict[int, int]:
    """Parmi ce qui lui revient, ce qu'elle a déjà raconté à qui est en face, et quand pour la dernière fois
    (ADR 0367). Seulement ce que sa réponse a vraiment repris (``memory_told.said_at``), jamais ce qu'on lui a
    seulement montré. Ce que la personne lui a dit elle-même, ou ce qui s'est dit devant elle, ne compte pas : elle
    le sait déjà, ce n'est pas « raconté » — sauf ce qu'elle a dit d'elle-même, dit à qui l'a entendu. En tête à
    tête seulement : dans un salon, « à qui » n'a pas une seule réponse. Un fait vrai ou rien : sans trace, elle ne
    sait pas, et rien ne dit « pas encore »."""
    ep, aud = frame.episode, frame.audience
    if store is None or ep is None or aud is None or not ep.target or ep.attrs.get("room") or aud.room:
        return {}
    person = frame.get(identity_c.PERSON(ep.target))
    memo: dict[str, str] = {}
    out: dict[int, int] = {}
    wanted: list[int] = []
    for item in recall.self_said:
        wanted.append(item.id)
        if is_identifiable(person) and person in canon(frame, item.heard_by, memo):
            out[item.id] = item.born_at  # elle l'a dit devant cette personne, ce jour-là
    for r in (*recall.memories, *recall.beliefs):
        if not (is_identifiable(person) and person in canon(frame, (*r.item.heard_by, *r.item.told_by), memo)):
            wanted.append(r.item.id)
    if not wanted:
        return out
    handles = {ep.target, *(identity_c.own_keys(frame.get, person) if is_identifiable(person) else ())}
    for item, at in tb.said_to(store, handles, wanted).items():
        out[item] = max(out.get(item, 0), at)
    return out


async def _gathered(frame: Frame, ports: Mapping[str, Any], matches: tuple[Feedback, ...]) -> Recall | None:
    vectors, store = ports.get("vectors"), ports.get("store")
    ep, aud = frame.episode, frame.audience
    if store is None or ep is None or aud is None or not ep.target:
        return None
    p = params(frame.env.params_of("memory", frame.root))
    person = frame.get(identity_c.PERSON(ep.target))
    out = Recall(name=frame.get(identity_c.IDENTITY(ep.target)).name,
                 close=is_identifiable(person) and frame.get(social_c.CLOSENESS(person)) in _BOND_FLOOR,
                 hard=is_identifiable(person) and frame.get(c.HARD_TIMES(person)) > 0)
    out.distressed = out.hard and frame.get(c.DISTRESSED(person)) > 0
    room = ep.attrs.get("room") or aud.room
    out.reserve = reserve(frame, store, person, aud, p, out.name) if not room else ""
    memo: dict[str, str] = {}
    if aud.private_ok:
        pending = sorted(frame.get(c.PROMISES_TO(person)), key=lambda pr: (pr.due or 2**62, pr.id))
        out.due_now = {pr.id for pr in pending if due_now(pr, frame, p)}
        if out.hard:
            # un soir de deuil, pas de logistique (sonde réelle du 2026-10-03 : « demain je te rappellerai pour ton
            # rdv chez le dentiste », juste après « on l'a endormi ») : ce qui n'est pas dû aujourd'hui attend son
            # jour — la promesse reste due, elle reviendra le jour dit
            pending = [pr for pr in pending if pr.id in out.due_now or due_today(pr, frame)]
        selected = c.promise_of(ep.attrs.get("subject"))
        if selected is not None:
            pending.sort(key=lambda pr: pr.id != selected)
        pending = pending[: p.max_promises]
        texts = {i: it.text for i, it in items_by_id(store, [pr.id for pr in pending]).items()}
        out.promised = [(pr.id, texts[pr.id], pr.due, pr.implicit_due, pr.all_day) for pr in pending
                        if texts.get(pr.id)]
        out.due_now &= {pr.id for pr in pending}
    out.moments = _already_mentioned(_moments(frame, store, person, aud, p, memo, hard=out.hard), frame, store,
                                     ep.target)
    out.ahead = _ahead_moments(frame, store, person, aud, p, memo)
    bonds: dict[str, float] = {}
    is_reply = ep.attrs.get("reply_to") is not None
    query = query_of(frame, store) if is_reply else ""
    context = context_of(frame, store, p.context_messages) if is_reply else ""
    if out.close and not room:
        out.between_us = references(frame, store, person, aud, memo)
    elif is_reply and not room and about_us(query):
        # « tu te souviens comment je t'appelle ? » : ce qui n'appartient qu'à eux revient (ADR 0055)
        mine = between_us(frame, store, person, aud, memo)
        out.names = names_of(frame, {o for it, v in mine for o in (*v.others, *it.about)})
        out.beliefs += [Recalled(it, v, it.text + tag(v, out.names)) for it, v in mine]
    # une personne qu'elle connaît, nommée dans le message ou juste avant : elle y pense (ADR 0055)
    here = mention_scope(f"room:{room}" if room else f"private:{person}")
    named = named_people(frame, store, f"{context} {query}", person, memo, scope=here) if is_reply else {}
    # quelqu'un de son cercle qu'on nomme, même sans rien savoir de sa vie : elle le connaît
    out.acquainted = acquainted(frame, query, person) if is_reply else []
    # « tu te souviens de ce que je t'ai dit hier soir ? » est fait des mots d'une politesse (« hier », « soir »),
    # mais désigne un moment : elle s'en souvient aussi par le temps (ADR 0059)
    window = window_of(query, frame.now, frame.env.tz_of(frame.root)) if is_reply else None
    dated = window is not None
    # « quoi de neuf ? » : ce qu'elle a appris de récent sur d'autres, à raconter sans nommer personne (ADR 0091)
    told_news = news(frame, store, person, aud, p, memo) if ep.kind == Kind.REPLY and is_reply and asks_news(query) \
        else []
    if not is_reply or (phatic(query) and not context.strip() and not named):
        # le premier mot d'une conversation (« salut ! »), ou elle qui écrit d'elle-même : ce qui se passe dans sa
        # vie à elle — pas les mots d'une consigne ni d'une politesse, qui ne désignent rien
        _their_life(out, frame, store, person, aud, p, memo, bonds, matches)
        out.veiled = choose(frame, store, told_news, person, aud, p)
        if not dated:
            return out
    searching = vectors is not None and bool(query.strip()) and not phatic(query)
    thread_sources = set()
    if ep.kind == Kind.REPLY and p.max_person_items and is_identifiable(person) and addresses_her(query):
        thread_sources = _previous_sources(frame, store, frame.now - round(p.person_recall_days * DAY))
    if not searching and not named and not dated and not thread_sources:
        out.veiled = choose(frame, store, told_news, person, aud, p)
        return out  # une politesse ne réveille rien
    near: dict[int, float] = {}
    wider: dict[int, float] = {}
    if searching:
        if addresses_her(query):
            # ce qu'elle a confié d'elle en demandant le silence ne se redit pas à tous (audit du 2026-10-08)
            out.self_said = [it for it in await _self_said(vectors, store, query, p)
                             if verdict_of(frame, it, person, aud, memo, store).ok]
        near, wider = await search(vectors, query, context, p.recall_k, kinds={c.EPISODE_MEMORY, c.BELIEF})
        if is_identifiable(person):
            # ce qu'elle a vécu ou appris avec la personne, cherché à part : des souvenirs que l'audience ne peut pas
            # entendre, plus proches de la question, ne le chassent pas des candidats (audit du 2026-10-08)
            own = tuple(sorted({ep.target, *identity_c.own_keys(frame.get, person)}))
            own_near, own_wider = await search(vectors, query, context, p.recall_k, kinds={c.EPISODE_MEMORY, c.BELIEF},
                                               persons=own)
            near, wider = best_of_searches(near, own_near), best_of_searches(wider, own_wider)
        if ep.kind == Kind.REPLY and aud.veiled_level > Sensitivity.ANODYNE and (pool := veiled_pool(store)):
            # ce qu'elle pourrait raconter sans nommer personne, cherché à part : ce qui peut se dire ici, plus proche
            # de la question, ne le chasse pas des candidats (ADR 0099)
            v_near, v_wider = await search(vectors, query, context, p.recall_k, keys=pool)
            near, wider = best_of_searches(near, v_near), best_of_searches(wider, v_wider)
    found = items_by_id(store, sorted({*near, *wider, *thread_sources}))
    sims = scored(near, wider, {i: it.text for i, it in found.items()}, query, context)
    verdicts = {i: verdict_of(frame, found[i], person, aud, memo, store) for i in sims if i in found}
    # l'écart au meilleur se mesure parmi ce qui peut se dire ici (et à part, parmi ce qui se tait) : un secret
    # d'un autre, tout proche de la question, ne relève pas le seuil au-dessus de ce qu'elle peut répondre
    sayable = {i: v for i, v in sims.items() if i in verdicts and verdicts[i].ok}
    candidates = {**above_floor({i: v for i, v in sims.items() if i not in sayable}, p), **above_floor(sayable, p)}
    # Une question qui lui est adressée peut prolonger sa dernière parole. Le classement reste commun.
    for i in sorted(thread_sources):
        if i not in found or found[i].origin in c.OWN or found[i].origin == c.LIED:
            continue
        verdict = verdicts.get(i) or verdict_of(frame, found[i], person, aud, memo, store)
        if _allowed(found[i], verdict, person):
            verdicts[i] = verdict
            candidates[i] = max(candidates.get(i, 0.0), p.recall_floor)
    for item in about_named(frame, store, named, p):
        found.setdefault(item.id, item)
        candidates[item.id] = max(candidates.get(item.id, 0.0), p.recall_floor)
    if window is not None and wide(window):
        # le temps comme indice (ADR 0371) : « la semaine dernière », « en octobre dernier » ne portent aucun mot du
        # souvenir. Ce qu'elle a vécu ou appris à ce moment-là revient ; ce qui touche qui lui parle, comme un indice
        # fort (même endormi), le reste s'il y a de la place — les verdicts habituels ensuite
        for item in born_within(store, window):
            found.setdefault(item.id, item)
            theirs = person is not None and person in canon(frame, (*item.about, *item.told_by, *item.heard_by), memo)
            # … en plus de ce que ses mots valaient déjà : « mon entretien, la semaine dernière » reste devant
            candidates[item.id] = candidates.get(item.id, 0.0) + (p.strong_cue if theirs else p.recall_floor)
    # qui est quelqu'un pour qui : ce qui dit un lien de qui parle ou d'une personne nommée ne dort pas, et
    # quelques-uns reviennent d'office ; avec ce qui concerne deux personnes nommées ensemble, ils passent devant,
    # sans prendre la place de ce que la question réveille (ADR 0357)
    tied, awake = tied_beliefs(frame, store, named, person, memo) if searching or named else ([], set())
    # son avis sur qui l'on nomme lui revient aussi, même endormi (ADR 0361)
    views = her_views(frame, store, named, person, aud, memo)
    awake = awake | {item.id for item in views}
    first = {item.id: item for item in (*tied, *between_named(frame, store, named, p, person, memo), *views)}
    for item in first.values():
        found.setdefault(item.id, item)
        candidates[item.id] = max(candidates.get(item.id, 0.0), p.recall_floor)
    said_ids = {it.id for it in out.self_said} | {r.item.id for r in out.beliefs}
    said_ids.update(i for i, _text, _shown in out.between_us)
    items = {i: found[i] for i in candidates if i in found and i not in said_ids}
    mood = frame.get(affect_c.MOOD)
    mood_valence = A.valence(mood.felt) * mood.felt_intensity if mood.felt_intensity >= 0.1 else 0.0
    now = frame.now
    ranked: list[tuple[float, Item, Verdict]] = []
    bonds_of: dict[int, float] = {}  # ce qui l'attache aux personnes de chaque souvenir retenu : sa netteté en dépend
    hidden: dict[str, list[Item]] = {}
    veil: list[tuple[float, Candidate]] = []
    asked: dict[str, tuple[str, ...]] = {}
    close = aud.level >= Sensitivity.PERSONAL
    for item in items.values():
        if item.status != c.ACTIVE_STATUS or item.kind not in (c.EPISODE_MEMORY, c.BELIEF):
            continue
        if item.about_self and item.knowledge_kind == "preference":
            continue  # son propos sur un goût n'est rappelé qu'avec son statut dans self_said
        if item.valid_until is not None and item.valid_until < now and candidates[item.id] < p.strong_cue:
            continue  # ce qui ne valait que jusqu'à une date passée ne revient plus de lui-même (ADR 0081)
        if item.testimonies:  # sa confiance devant cette audience : ce qu'elle peut en entendre (ADR 0080)
            item = replace(item, confidence=heard_confidence(frame, item, person, aud, memo, store))
        bond = bond_of(frame, canon(frame, item.about, memo), bonds) if item.kind == c.EPISODE_MEMORY else 0.0
        asleep = dormant(item, now, p, bond) and candidates[item.id] < p.strong_cue
        if asleep and item.id not in awake:
            continue  # il dort ; seul un indice fort le réveille — ou la présence de qui il relie à quelqu'un
        verdict = verdicts.get(item.id) or verdict_of(frame, item, person, aud, memo, store)
        if asleep and not verdict.ok:
            continue  # un lien réveillé d'office qui ne peut pas se dire ici reste endormi : pas même une ligne vague
        if not verdict.ok and item.veiled and ep.kind == Kind.REPLY:
            veil.append((candidates[item.id], candidate_of(frame, item, person, memo, store)))
        if not verdict.ok:
            # un secret ne laisse même pas deviner qu'il existe : devant les autres, elle n'en sait rien (« aucune
            # idée, demande-lui ») — la ligne vague « il t'a confié des choses » le trahissait à qui on le cachait
            # (sonde réelle du 2026-10-02 : « dis rien à Chloé », puis devant Chloé). Seule une proche peut sentir
            # qu'un secret lourd pèse (« traverse un moment difficile »), jamais ce qu'il dit.
            # … et un mensonge qu'elle a dit ne se devine jamais : « Bob t'a confié… » serait faux, et le trahirait ;
            # son avis sur quelqu'un non plus : personne ne le lui a confié (ADR 0361)
            guessable = item.origin != c.LIED and item.origin not in c.OWN and (not item.secret or (close and sensed(item)))
            whom = unsaid(verdict, canon(frame, item.about, memo), canon(frame, item.told_by, memo),
                          person) if guessable else ()
            for who in whom:
                hidden.setdefault(who, []).append(item)
                asked[who] = asked.get(who, ()) + tuple(w for w in touched(query, item.text) if w not in asked.get(who, ()))
            continue
        bonds_of[item.id] = bond
        ranked.append((rank(item, candidates[item.id], now, p, interlocutor=person, mood_valence=mood_valence,
                            bond=bond), item, verdict))
    ranked.sort(key=lambda r: (r[1].id not in first, -r[0], r[1].id))
    names = {**out.names, **names_of(frame, {o for _, it, v in ranked for o in (*v.others, *it.about)} | set(hidden))}
    out.names = names
    # ce qui passe devant s'ajoute au plafond de sa sorte : il ne chasse rien de ce que la question réveille
    ahead = Counter(it.kind for _, it, _v in ranked if it.id in first)
    observed = {f.item for f in matches}
    for _score, item, verdict in ranked:
        bucket, cap = (out.memories, p.max_souvenirs) if item.kind == c.EPISODE_MEMORY else (out.beliefs, p.max_beliefs)
        cap += ahead[item.kind]
        # un souvenir se raconte déjà avec ses mots à elle ; une note sur elle n'a personne en face (ADR 0083)
        own = item.empathy if item.kind == c.BELIEF and not item.about_self else ()
        _add_recalled(bucket, Recalled(item, verdict, item.text + tag(verdict, names, own=item.origin in c.OWN) +
                                       doubted(frame, item, memo, person, verdict) +
                                       contested_line(frame, item, person, aud, memo, store, names) +
                                       expected_line(item, frame) +
                                       feelings(felt_here(frame, item, person, aud, memo, store), own,
                                                concerned_name(frame, item.about, names, memo),
                                                past=settled(item, now)),
                                       faded=faded(item, now, p, bonds_of.get(item.id, 0.0))), cap, separate=observed)
    relevant = [cand for _score, cand in sorted(veil, key=lambda v: (-v[0], v[1].item.id))]
    out.veiled = choose(frame, store, [*relevant, *(n for n in told_news if n.item.id not in {r.item.id for r in relevant})],
                        person, aud, p)
    # ce qu'elle raconte sans nom ne se double pas d'une ligne qui nomme la personne (« Alice t'a confié… ») : les deux
    # ensemble la désigneraient
    hidden = {who: its for who, its in hidden.items() if who not in {v.person for v in out.veiled}}
    if hidden and p.max_unsaid:
        for who in sorted(hidden, key=lambda w: (-max(candidates[i.id] for i in hidden[w]), w))[: p.max_unsaid]:
            out.unsaid.append(unsaid_public_line(who, names, _last_talk(frame, who)) if aud.public else
                              unsaid_line(who, names, heavy=any(sensed(i) for i in hidden[who]), close=close,
                                          tone=mood_of(hidden[who]),
                                          asked=asked.get(who, ())[:3]))
    if searching or dated:
        out.exchanges = await _exchanges_for(frame, store, vectors if searching else None, query, context, aud, p,
                                             (self_c.name_of(frame.get(self_c.PERSONA)), out.name))
    return out


def _last_talk(frame: Frame, person: str) -> str:
    """Quand cette personne lui a écrit pour la dernière fois, en mots (« hier soir », « il y a 3 jours ») ; « »
    sans trace ou au-delà d'un mois (là, ce n'est plus « avoir des nouvelles »)."""
    try:
        last = frame.get(social_c.CONTACT(person)).last_in
    except KeyError:
        return ""
    if not last or frame.now - last > 30 * DAY:
        return ""
    return when_fr(last, frame.now, frame.env.tz_of(frame.root))


# ── Sa vie à lui, et ce qu'elle a dit d'elle ──────────────────────────────


def _topic_words(text: str) -> set[str]:
    """Pour une simple allusion, préférer le mot entier, au singulier ou au pluriel."""
    return {w.removesuffix("s") for w in words(text, min_len=4)}


def _previous_sources(frame: Frame, store: Any, since: int) -> set[int]:
    """Du dernier tour privé au suivant, sans enchaîner les initiatives. Les droits restent à vérifier."""
    ep, aud = frame.episode, frame.audience
    if (not ep or ep.kind not in (Kind.INITIATIVE, Kind.REPLY) or not ep.target or not aud or not aud.private_ok
            or ep.attrs.get("room") or aud.room or ep.attrs.get("strand") or ep.attrs.get("mode")):
        return set()
    t = transcript_c.thread_table()
    query = select(t.c.id, t.c.kind, t.c.handed_at, t.c.restricted, t.c.text).where(
        t.c.person == handle_key(ep.target), t.c.room.is_(None), t.c.mode.is_(None), t.c.strand.is_(None),
        t.c.at >= since)
    expected = (Kind.REPLY,)
    if ep.kind == Kind.REPLY:
        if not (reply_to := ep.attrs.get("reply_to")):
            return set()
        query = query.where(t.c.id < reply_to)
        expected = (Kind.REPLY, Kind.INITIATIVE)
    rows = store.query_mind(query.order_by(t.c.id.desc()).limit(1))
    if not rows:
        return set()
    seq, kind, delivered, restricted, said = rows[0]
    if kind not in expected or not delivered or delivered > frame.now or restricted is not False:
        return set()
    for event in store.get_events([seq]):
        if event.seq != seq or event.type != rt.UTTERANCE.name:
            continue
        try:
            d = rt.Utterance.model_validate_json(event.data)
        except ValidationError:
            return set()
        if (d.kind == kind and d.visible and d.tracked and d.target == ep.target and not d.room
                and not d.mode and not d.strand and not d.unkept and d.floor < Sensitivity.CONFIDENCE):
            # La provenance dit ce qui était visible. Le projecteur des souvenirs distingue ce qu'elle
            # semble avoir utilisé. Une simple présentation ne doit pas entretenir son propre rappel.
            ids = {i for ref in d.provenance if (i := c.cited_item(ref)) and 0 < i < seq}
            if ids:
                items = tb.items().c
                # Une allusion peut prolonger un usage attesté dans ce même fil. Sa date reste celle
                # de cet usage. Ni la présentation ni l’allusion ne déplacent recalled_at (ADR 0442).
                earlier = select(t.c.id).where(
                    *transcript_c.thread_where(t, handles=(handle_key(ep.target),)), t.c.mode.is_(None),
                    t.c.kind.in_((Kind.REPLY, Kind.INITIATIVE)), t.c.id < seq, t.c.at == items.recalled_at,
                    t.c.tracked.is_(True), t.c.handed_at <= event.at, t.c.restricted.is_(False)).exists()
                rows = store.query_mind(select(items.id, items.text, items.recalled_at, earlier).where(
                    items.id.in_(sorted(ids)), items.status == c.ACTIVE_STATUS, items.recalled_at > 0,
                    items.recalled_at.between(event.at - (frame.now - since), event.at)))
                names = [*names_of(frame, {ep.target}).values(), self_c.name_of(frame.get(self_c.PERSONA))]
                mentioned = _topic_words(said or "") - _topic_words(" ".join(names))
                return {int(i) for i, text, at, same_thread in rows
                        if at == event.at or same_thread and mentioned.intersection(_topic_words(text or ""))}
    return set()


def _their_life(out: Recall, frame: Frame, store: Any, person: str, aud: Audience, p: MemoryParams,
                memo: dict[str, str], bonds: dict[str, float], matches: tuple[Feedback, ...] = ()) -> None:
    """Ce que la personne lui a raconté de sa vie ces derniers jours — de première main (jamais ce qu'un tiers a
    dit d'elle), sa fiche (seulement si elle est ouverte) —, les plus importants et les plus frais d'abord : au
    premier « salut » de la semaine, « et Moustache, il va mieux ? » lui vient."""
    if p.max_person_items <= 0 or not aud.private_ok or not is_identifiable(person):
        return
    keys = identity_c.own_keys(frame.get, person)
    since = frame.now - round(p.person_recall_days * DAY)
    t = tb.items()
    rows = store.query_mind(select(*item_columns())
                            .where(t.c.kind.in_((c.EPISODE_MEMORY, c.BELIEF)), t.c.status == c.ACTIVE_STATUS, t.c.born_at >= since,
                                   about_any(keys))
                            .order_by(t.c.importance.desc(), t.c.id.desc()).limit(_THEIR_LIFE_POOL))
    picked: list[tuple[float, Item, Verdict]] = []
    items = [Item.of(dict(zip(ITEM_COLUMNS, row, strict=True))) for row in rows]
    # Un retour récent peut renforcer un souvenir très ancien, hors du lot courant. Même verdict et même budget.
    observed = {f.item for f in matches}
    recent = {f.item for f in matches if f.at >= since} if matches and frame.episode.kind == Kind.INITIATIVE else set()
    previous = _previous_sources(frame, store, since) if frame.episode and frame.episode.kind == Kind.INITIATIVE else set()
    missing = (recent | previous).difference(item.id for item in items)
    if missing:
        items.extend(it for it in items_by_id(store, sorted(missing)).values()
                     if it.status == c.ACTIVE_STATUS and it.kind == c.EPISODE_MEMORY)
    relevant = set()
    for item in items:
        if set(canon(frame, item.told_by, memo)) - {person} or item.origin == c.LIED or item.origin in c.OWN:
            # de première main seulement ; un mensonge qu'elle lui a dit, son avis sur lui, ne sont pas sa vie à lui
            # (ADR 0361)
            continue
        verdict = verdict_of(frame, item, person, aud, memo, store)
        if not verdict.ok:
            continue
        bond = bond_of(frame, canon(frame, item.about, memo), bonds) if item.kind == c.EPISODE_MEMORY else 0.0
        continued = item.id in previous and (item.valid_until is None or item.valid_until >= frame.now)
        if (item.id in recent or continued) and _allowed(item, verdict, person):
            if item.id in recent:
                relevant.add(item.id)
        elif item.id in missing:
            continue
        picked.append((item.importance * min(1.0, salience(item, frame.now, p, bond)), item, verdict))
    latest = [f for f in matches if f.item in relevant and f.at >= since][:_FEEDBACK_SHOWN]
    priority = {f.item: n for n, f in enumerate(reversed(latest), 1)}
    picked.sort(key=lambda x: (-priority.get(x[1].id, 0), -x[0], -x[1].id))
    taken = {r.item.id for r in (*out.memories, *out.beliefs)}
    picked = [x for x in picked if x[1].id not in taken]
    names = {**out.names, **names_of(frame, {o for _, it, v in picked for o in (*v.others, *it.about)})}
    out.names = names
    for _w, item, verdict in picked[: p.max_person_items]:
        bucket = out.memories if item.kind == c.EPISODE_MEMORY else out.beliefs
        bond = bond_of(frame, canon(frame, item.about, memo), bonds) if item.kind == c.EPISODE_MEMORY else 0.0
        _add_recalled(bucket, Recalled(item, verdict, item.text + tag(verdict, names),
                                       faded=faded(item, frame.now, p, bond)), len(bucket) + 1, separate=observed)


async def _self_said(vectors: Any, store: Any, query: str, p: MemoryParams) -> list[Item]:
    """Des propos sur le sujet. Une impression reste rappelable sans devenir un trait de caractère."""
    if p.max_self_said <= 0:
        return []
    t = tb.items()
    rows = store.query_mind(
        select(t.c.id, t.c.text).where(t.c.kind == c.BELIEF, t.c.status == c.ACTIVE_STATUS,
            (t.c.about_self >= c.DEFINES) |
            ((t.c.about_self == c.ANECDOTE) & (t.c.knowledge_kind == "preference")))
        .order_by(t.c.id.desc()).limit(200))
    if not rows:
        return []
    ids = [int(i) for i, _ in rows]
    subject = asked_subject(query).strip()
    if not subject:
        return []
    hits = await vectors.search(subject, p.recall_k, kinds={c.BELIEF}, keys=ids) if vectors is not None else []
    scores = {int(i): sim for i, sim in hits}
    wanted = topic(subject) - _PREFERENCE_CUES - CURIOSITY
    ranked = []
    for i, text in rows:
        similarity = scores.get(int(i), 0.0)
        if not (wanted & stems(text)) and similarity < p.recall_floor:
            continue
        ranked.append((relevance(similarity, wanted, text), int(i)))
    order = [i for _, i in sorted(ranked, reverse=True)[:p.max_self_said]]
    found = items_by_id(store, order)
    return [found[i] for i in order if i in found]


_PREFERENCE_CUES = stems("aime aimes préfères préféré plaît plaisent moment toujours intéresse envie toi aussi "
                         "like love prefer favorite favourite still enjoy currently")


# ── Les échanges passés ───────────────────────────────────────────────────


#: deux échanges dont ce qu'on lui a dit porte à ce point les mêmes mots du sujet sont le même échange
SAME_EXCHANGE = 0.8
_EXCHANGE_COLUMNS = ("id", "at", "user_text", "reply_text", "person", "question")


def contentless(text: str, names: Sequence[str] = ()) -> bool:
    """Ce qu'on lui a dit ne porte aucun sujet : une salutation, un « ok », un prénom (« coucou Mika ! ») — un échange
    qui n'apprend rien à se rappeler."""
    named = {w[:6] for n in names for w in words(n, min_len=4)}
    return not (topic(text) - named)


def same_exchange(a: Exchange, b: Exchange) -> bool:
    """Le même échange, redit : ce qu'on lui a dit porte presque les mêmes mots du sujet."""
    x, y = topic(a.user_text), topic(b.user_text)
    return bool(x and y) and len(x & y) / len(x | y) >= SAME_EXCHANGE


def distinct(exchanges: Sequence[Exchange], taken: Sequence[Exchange] = ()) -> list[Exchange]:
    """Dans cet ordre de préférence, un seul de chaque échange redit (ni deux fois le même, ni ce que ``taken``
    montre déjà)."""
    out: list[Exchange] = []
    for e in exchanges:
        if not any(same_exchange(e, o) for o in (*taken, *out)):
            out.append(e)
    return out


#: les échanges d'une période parmi lesquels chercher ceux qui touchent la question (les plus récents)
_PERIOD_EXCHANGES = 400


async def _nearest_within(store: Any, vectors: Any, query: str, context: str, within: Sequence[Any],
                          columns: Sequence[Any], exchanges: Any, p: MemoryParams) -> list[Exchange]:
    """Les échanges d'une période qui touchent la question, les plus proches d'abord (ADR 0371) ; aucun quand elle
    ne porte que des mots de temps (« on s'était dit quoi la semaine dernière ? ») : rien ne passe le seuil."""
    t = c.chunks_table()
    ids = [int(i) for (i,) in store.query_mind(select(t.c.id).where(*within).order_by(t.c.id.desc())
                                               .limit(_PERIOD_EXCHANGES))]
    if not ids:
        return []
    near, wider = await search(vectors, query, context, p.max_chunks * 4, kinds={c.CHUNK}, keys=ids)
    found = exchanges(store.query_mind(select(*columns).where(*within, t.c.id.in_(sorted({*near, *wider})))
                                       .order_by(t.c.id)))
    sims = above_floor(scored(near, wider, {e.id: f"{e.user_text}\n{e.reply_text}" for e in found}, query, context),
                       p)
    return sorted((e for e in found if e.id in sims), key=lambda e: (-sims[e.id], -e.at, -e.id))


async def _exchanges_for(frame: Frame, store: Any, vectors: Any, query: str, context: str, aud: Audience,
                         p: MemoryParams, names: Sequence[str] = ()) -> list[Exchange]:
    """Les échanges passés avec cette personne (ou dans ce salon), cherchés
    parmi les siens seulement : ceux des autres ne prennent pas leur place. Ni un échange qui n'apprend rien
    (« coucou Mika ! » : ce qu'on lui a dit ne porte aucun sujet), ni deux fois le même — avec les années, les
    salutations se ressemblent et se multiplient (ADR 0059). Jamais la liste de tous ses échanges : le temps se lit
    sur l'intervalle, les vecteurs se filtrent par personne. Sans ``vectors`` : seulement le moment désigné."""
    ep = frame.episode
    if ep is None or p.max_chunks <= 0:
        return []
    room = ep.attrs.get("room") or aud.room
    before = ep.attrs.get("reply_to") or frame.now
    t = c.chunks_table()
    columns = [t.c[n] for n in _EXCHANGE_COLUMNS]
    # ce qui est encore à l'écran (sans fil connu) ne se répète pas (le fil exact se vérifie à la composition)
    shown_after = frame.now - RECENT_EXCHANGE_US
    if room:
        # dans un salon : seulement ce qui s'y est dit (public pour ce salon)
        scope: tuple[Any, ...] = (t.c.room == handle_key(room),)
        ids = [int(r[0]) for r in store.query_mind(select(t.c.id).where(*scope).order_by(t.c.id))]
        if not ids:
            return []
        among: dict[str, Any] = {"keys": ids}
    else:
        # en privé : ses échanges privés — sur ses autres adresses seulement si sa fiche est ouverte
        # (une liaison par simple recoupement, pas encore confirmée : ses seuls échanges)
        handles = tuple(frame.get(identity_c.THREAD(ep.target))) if aud.private_ok else ()
        handles = tuple(sorted({ep.target, *handles}))
        scope = (t.c.room.is_(None), t.c.person.in_(sorted({handle_key(h) for h in handles})))
        among = {"kinds": {c.CHUNK}, "persons": handles}
    # Une correspondance dans l'index brut ne suffit pas pour citer un échange. Le fil fait foi,
    # y compris quand une réponse a été transmise après l'indexation ou oubliée depuis.
    thread = transcript_c.thread_table()
    usable = select(thread.c.id).where(thread.c.id == t.c.id, transcript_c.conveyed(thread),
                                       thread.c.restricted.is_not(True), thread.c.mode.is_(None),
                                       thread.c.strand.is_(None)).exists()
    scope = (*scope, usable)
    speakers: dict[str, str] = {}

    def worth(e: Exchange) -> bool:
        if e.person and e.person not in speakers:
            speakers[e.person] = frame.get(identity_c.IDENTITY(e.person)).name
        return not contentless(e.user_text, (*names, speakers.get(e.person, "")))

    def exchanges(rows: Sequence[tuple[Any, ...]]) -> list[Exchange]:
        got = [Exchange(int(i), int(at), u, r, who or "", q) for i, at, u, r, who, q in rows]
        return [e for e in got if e.at < shown_after and e.id < before and worth(e)]

    # se souvenir par le temps : « ce que je t'ai dit lundi matin » ne contient aucun mot du souvenir (sonde réelle
    # du 2026-10-02 : elle ne retrouvait pas l'entretien) — les échanges de ce moment-là, les plus fournis d'abord
    dated: list[Exchange] = []
    window = window_of(query, frame.now, frame.env.tz_of(frame.root)) if ep.attrs.get("reply_to") else None
    if window is not None:
        within = (*scope, t.c.at >= window[0], t.c.at < window[1], t.c.at < shown_after, t.c.id < before)
        # la longueur en caractères (``char_length`` : ``length`` compte des octets sous MariaDB)
        longest = exchanges(store.query_mind(
            select(*columns).where(*within)
            .order_by(func.char_length(t.c.user_text).desc(), t.c.id).limit(p.max_chunks * 4)))
        if wide(window) and vectors is not None:
            # une période (ADR 0371) : parmi ses échanges de ce temps-là, ceux qui touchent la question d'abord —
            # les plus fournis d'une semaine entière ne sont pas forcément ceux qu'on lui demande
            longest = await _nearest_within(store, vectors, query, context, within, columns, exchanges, p) + longest
        dated = distinct(longest)[: p.max_chunks]
        dated = [replace(e, dated=True) for e in dated]
    if vectors is None:
        return dated  # une question faite des mots d'une politesse : seulement le moment qu'elle désigne
    near, wider = await search(vectors, query, context, p.max_chunks * 4, **among)
    if not near and not wider:
        return dated
    hits = tuple(sorted({*near, *wider}))
    found = exchanges(store.query_mind(select(*columns).where(t.c.id.in_(hits), *scope).order_by(t.c.id)))
    ok = {e.id for e in found}
    sims = above_floor(scored({k: v for k, v in near.items() if k in ok}, {k: v for k, v in wider.items() if k in ok},
                       {e.id: f"{e.user_text}\n{e.reply_text}" for e in found}, query, context), p)
    found = [e for e in found if e.id in sims]
    # le plus proche d'abord ; entre deux fois le même échange, le plus récent
    found = distinct(sorted(found, key=lambda e: (-sims[e.id], -e.at, -e.id)), dated)
    found.sort(key=lambda e: (-sims[e.id], e.id))
    return (dated + found)[: p.max_chunks * 2]


# ── Les moments de sa vie ─────────────────────────────────────────────────


#: une conversation : ce qu'elle a dit depuis ce temps-là
MENTIONED_SPAN_US = 2 * HOUR


def _already_mentioned(moments: list[Moment], frame: Frame, store: Any, handle: str) -> list[Moment]:
    """Les moments à venir qu'elle a déjà évoqués dans cette conversation : « demain, c'est ton anniversaire » ne se
    redit pas à chaque réponse (sonde réelle du 2026-10-03 : trois fois de suite, à « ouais », « bof », « je sais
    pas »)."""
    if store is None or not any(not m.event.ongoing and m.event.when > frame.now for m in moments):
        return moments
    thread = transcript_c.thread_table()
    rows = store.query_mind(select(thread.c.text)
                            .where(*transcript_c.thread_where(thread, handles=(handle_key(handle),)),
                                   thread.c.role == "assistant", thread.c.restricted.is_not(True),
                                   thread.c.mode.is_(None), thread.c.at >= frame.now - MENTIONED_SPAN_US)
                            .order_by(thread.c.id.desc()).limit(12))
    said = [str(r[0] or "") for r in rows]
    names = (frame.get(identity_c.IDENTITY(handle)).name, self_c.name_of(frame.get(self_c.PERSONA)))
    return [replace(m, mentioned=True) if not m.event.ongoing and m.event.when > frame.now and any(
        takes_up_moment(m.event, m.label, line, names) for line in said) else m for m in moments]


def _moments(frame: Frame, store: Any, person: str, aud: Audience, p: MemoryParams,
             memo: dict[str, str], *, hard: bool = False) -> list[Moment]:
    """Ce qui se passe dans sa vie : à venir bientôt, tout juste passé et dont
    elles n'ont pas encore reparlé (en mots : pas seulement montré ; ce que la
    personne en a raconté le jour même compte), une situation qui dure — et ce
    dont elles viennent de reparler, le temps de la conversation. Une situation
    que la personne a dite finie ne revient que le temps de la conversation, au
    passé. Une date qui revient chaque année sans se fêter (la date d'un deuil),
    bientôt ou ce jour-là — passée, elle ne se demande pas. Quand quelque chose
    de grave la touche ces jours-ci, le banal (ni important, ni à fêter) se
    tait."""
    now = frame.now
    shown: list[tuple[c.LifeEvent, Verdict]] = []
    for ev in frame.get(c.LIFE_EVENTS(person)):
        if ev.wait_for_news and frame.episode and frame.episode.kind == Kind.INITIATIVE:
            continue
        if ev.ongoing and ev.ended_at:
            keep = ended_lately(ev, now)  # finie : ni redemandée, ni « en ce moment »
        elif ev.ongoing:
            # suivie tant qu'on en parle, pas depuis son début (ADR 0364)
            keep = still_followed(ev, now, p) and (not ev.followed_at or followed_lately(ev, now)
                                                   or now - ev.followed_at >= round(p.situation_reask_days * DAY))
        elif hard and not ev.festive and ev.importance < c.IMPORTANT_MOMENT:
            keep = False  # le lendemain d'un deuil, on ne demande pas comment s'est passé le coiffeur
        elif ev.followed_at:
            # repris (par elle, ou par ce que la personne en a raconté) : sous ses yeux le temps de la conversation
            keep = followed_lately(ev, now) and now <= ev.when + round(p.event_recent_days * DAY)
        elif ev.yearly and not ev.festive:
            # « comment ça s'est passé ? » n'a pas de sens pour la date d'un deuil : bientôt, ou ce jour-là
            keep = now <= ev.when <= now + round(p.event_ahead_days * DAY) or happens_today(ev, frame)
        elif ev.vague:
            # une période (« en novembre ») : quand elle approche, tant qu'elle dure (un mois au plus — une année
            # entière ne se redemande pas chaque jour), puis tout juste finie (ADR 0084)
            upcoming = now <= ev.when <= now + round(p.event_ahead_days * DAY)
            current = ev.when <= now <= ev.ends and ev.ends - ev.when <= 31 * DAY
            keep = upcoming or current or ev.ends < now <= ev.ends + round(p.event_recent_days * DAY)
        else:
            upcoming = now <= ev.when <= now + round(p.event_ahead_days * DAY)
            recent = ev.when < now <= ev.when + round(p.event_recent_days * DAY)
            keep = upcoming or recent
        if not keep:
            continue
        verdict = admissible(canon(frame, ev.about, memo), ev.sensitivity, person, aud,
                             told_by=canon(frame, ev.told_by, memo), heard_by=(), secret=ev.secret,
                             presumed=presumer(frame, memo))
        if verdict.ok:
            shown.append((ev, verdict))
    if not shown:
        return []
    texts = store.content([ev.text_ref for ev, _ in shown])
    names = names_of(frame, {o for _, v in shown for o in v.others})
    who = [*names_of(frame, {person, *(o for ev, _ in shown for o in ev.about)}).values()]
    out: list[Moment] = []
    for ev, verdict in shown:
        text = texts.get(ev.text_ref)
        if not text:
            continue  # oublié : rien
        day = frame.local(ev.when).date()
        if any(m.event.ongoing == ev.ongoing and frame.local(m.event.when).date() == day
               and same_moment(text, m.text, who) for m in out):
            continue  # « son anniversaire » et « l'anniversaire de Sam », le même samedi : un seul moment
        concerned = concerned_name(frame, ev.about, names, memo)
        if not concerned and canon(frame, ev.told_by, memo) == (person,) and person in canon(frame, ev.about, memo):
            # le moment d'un proche qu'elle a raconté (ADR 0360) : ce qu'il en ressent est ce qu'elle en a dit
            concerned = names_of(frame, {person}).get(person, "")
        # Le partage était prévu. Seule sa confirmation permet de dire qu'elle l'a vécu (ADR 0404).
        lived = ""
        if ev.shared and concerned:
            if ev.outcome == c.HAPPENED:
                lived = phrase("memory.ahead.shared_past", who=concerned)
            elif not ev.outcome and over(ev) >= frame.now:
                lived = phrase("memory.ahead.shared", who=concerned)
        out.append(Moment(ev, text, verdict, text + tag(verdict, names) + feelings(ev.felt, ev.empathy, concerned)
                          + lived))
    return out


# ── Ce qu'elle voit venir (ADR 0084), et le jour d'un moment ──────────────


#: au plus tant de moments dans « CE QUI VIENT » (les plus proches)
AHEAD_SHOWN = 6


def _ahead_moments(frame: Frame, store: Any, person: str | None, aud: Audience, p: MemoryParams,
                   memo: dict[str, str]) -> list[Moment]:
    """Ce qu'elle voit venir (ADR 0084) : ce qui arrive dans le monde, et ce qu'elle vivra à travers quelqu'un —
    commençant dans les ``ahead_days`` qui viennent, ou en cours —, ce que cette audience peut entendre (le monde
    reste un moment confié : son verdict, comme tout). La vie de la personne en face est dans sa propre section."""
    now, within = frame.now, round(p.ahead_days * DAY)
    shown: list[tuple[c.LifeEvent, Verdict]] = []
    for ev in frame.get(c.AHEAD) or ():
        about = canon(frame, ev.about, memo)
        if (person is not None and person in about) or ev.when > now + within:
            continue
        verdict = admissible(about, ev.sensitivity, person, aud, told_by=canon(frame, ev.told_by, memo),
                             heard_by=(), secret=ev.secret, presumed=presumer(frame, memo))
        if verdict.ok:
            shown.append((ev, verdict))
    shown = shown[:AHEAD_SHOWN]
    if not shown:
        return []
    texts = store.content([ev.text_ref for ev, _ in shown])
    names = names_of(frame, {o for ev, v in shown for o in (*v.others, *ev.about)})
    out = []
    for ev, verdict in shown:
        text = texts.get(ev.text_ref)
        if not text:
            continue  # oublié : rien
        concerned = concerned_name(frame, ev.about, names, memo)
        out.append(Moment(ev, text, verdict, text + tag(verdict, names) + feelings(ev.felt, ev.empathy, concerned) +
                          (phrase("memory.ahead.shared", who=concerned) if ev.shared and concerned else "")))
    return out
