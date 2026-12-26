"""La filiation d'un texte : de quoi il vient, et devant qui ses sources permettent de le redire.

Un texte écrit à partir de ce qu'elle sait — un rêve, une pensée, son journal, le portrait de quelqu'un — n'est pas
plus libre que ses sources : le secret que Bob lui a confié sur Sam ne devient pas dicible devant Sam parce qu'il a
traversé un rêve. Chaque source apporte une **exigence** (``Requirement``) : au moins une des façons dont elle l'a
appris (``any_of``, une restriction par témoignage) doit admettre l'audience ; **toutes** les exigences doivent tenir.
Un texte qu'elle ne garde que pour elle (``internal_only``) ne se dit à personne.

Une filiation **absente** (``None``, un texte d'avant qu'on ne la garde) n'est jamais une filiation vide : le lecteur
garde alors son ancienne règle. Une filiation vide (aucune source tirée de la mémoire) ne restreint rien.

Fonctions pures (le verdict lui-même : ``vocab.privacy.admissible``).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Sequence

from mika.kernel.events import Payload
from mika.kernel.frame import Audience
from mika.vocab.privacy import Sensitivity, Verdict, admissible


class Restriction(Payload):
    """Comment une chose lui a été dite : qui elle concerne, qui la lui a confiée, qui l'a entendue, ce qu'elle pèse,
    et si on lui a demandé de la garder pour soi. Le JSON est celui de l'ancien ``memory.Disclosure``."""

    about: tuple[str, ...] = ()
    told_by: tuple[str, ...] = ()
    heard_by: tuple[str, ...] = ()
    sensitivity: int = 2
    secret: bool = False


class Requirement(Payload):
    """Ce qu'exige une source : qu'au moins une de ses restrictions admette l'audience. Sans restriction, rien ne
    peut l'admettre (une source dont on ne sait rien ne se redit pas)."""

    item: int | None = None
    any_of: tuple[Restriction, ...] = ()


class Lineage(Payload):
    sources: tuple[int, ...] = ()
    requirements: tuple[Requirement, ...] = ()
    #: elle ne le garde que pour elle : rien ne l'admet
    internal_only: bool = False


def merged(*lineages: Lineage | None) -> Lineage:
    """La filiation d'un texte fait de plusieurs : toutes leurs exigences (une source en double ne compte qu'une
    fois)."""
    sources: list[int] = []
    reqs: list[Requirement] = []
    internal = False
    for lin in lineages:
        if lin is None:
            continue
        sources += [s for s in lin.sources if s not in sources]
        reqs += [r for r in lin.requirements if r not in reqs]
        internal = internal or lin.internal_only
    return Lineage(sources=tuple(sources), requirements=tuple(reqs), internal_only=internal)


def subjects(lineage: Lineage | None) -> tuple[str, ...]:
    """Qui le texte concerne par ses sources (les personnes concernées et celles qui les ont confiées) : l'oubli de
    l'une d'elles l'atteint."""
    if lineage is None:
        return ()
    return tuple(sorted({k for req in lineage.requirements for r in req.any_of for k in (*r.about, *r.told_by) if k}))


def _canon(keys: Sequence[str], resolve: Callable[[str], str] | None) -> tuple[str, ...]:
    if resolve is None:
        return tuple(sorted(set(keys)))
    return tuple(sorted({resolve(k) or k for k in keys}))


def verdict_of(r: Restriction, interlocutor: str | None, audience: Audience, *,
               resolve: Callable[[str], str] | None = None, presumed: Callable[[str], str] | None = None) -> Verdict:
    return admissible(_canon(r.about, resolve), int(r.sensitivity), interlocutor, audience,
                      told_by=_canon(r.told_by, resolve), heard_by=_canon(r.heard_by, resolve), secret=r.secret,
                      presumed=presumed)


def _best(verdicts: Iterable[Verdict]) -> Verdict | None:
    """Parmi les façons de l'avoir appris qui l'admettent, la plus ouverte (le niveau le plus bas)."""
    ok = [v for v in verdicts if v.ok]
    return min(ok, key=lambda v: (v.level, v.secret, len(v.tellers))) if ok else None


def admits(lineage: Lineage, interlocutor: str | None, audience: Audience, *,
           resolve: Callable[[str], str] | None = None, presumed: Callable[[str], str] | None = None) -> Verdict:
    """Le texte peut-il se dire devant cette audience ? Toutes ses sources doivent le permettre, chacune par au
    moins une façon dont elle l'a appris. ``resolve`` : la clé telle qu'elle vaut maintenant (une adresse reliée
    depuis à une personne) ; ``presumed`` : la personne qu'une mention désigne présumément (ADR 0075)."""
    if lineage.internal_only:
        return Verdict(False, secret=True)
    kept: list[Verdict] = []
    for req in lineage.requirements:
        verdicts = [verdict_of(r, interlocutor, audience, resolve=resolve, presumed=presumed) for r in req.any_of]
        best = _best(verdicts)
        if best is None:
            return verdicts[0] if verdicts else Verdict(False)
        kept.append(best)
    if not kept:
        return Verdict(True)
    return Verdict(True, others=tuple(sorted({p for v in kept for p in v.others})),
                   witness=all(v.witness for v in kept), level=max(v.level for v in kept),
                   tellers=tuple(sorted({p for v in kept for p in v.tellers})), secret=any(v.secret for v in kept),
                   tied=any(v.tied for v in kept))


def known_to(lineage: Lineage, about: Sequence[str], interlocutor: str, *,
             resolve: Callable[[str], str] | None = None) -> bool:
    """La personne sait-elle déjà tout ce que le texte reprend (ADR 0372) ? Chaque source lui a été dite par elle
    ou devant elle, ou ne concerne qu'elle (ou personne : une note qui n'est qu'à l'autrice) ; et quiconque le texte
    concerne (``about``) y figure par une de ces sources — une personne nommée sans source connue ferme, comme une
    source dont on ne sait rien. Ne dit pas que le texte peut se dire ici (``admits``, que l'appelant demande aussi) :
    seulement qu'il ne lui apprend rien de personne. Plus étroit que les niveaux d'une audience, et sans eux : une
    confidence que la relecture n'a pas notée secrète ne passe pas pour autant."""
    if lineage.internal_only:
        return False
    me = _canon((interlocutor,), resolve)[0]
    covered = {me}
    for req in lineage.requirements:
        theirs = [r for r in req.any_of
                  if me in _canon((*r.told_by, *r.heard_by), resolve)
                  or set(_canon((*r.about, *r.told_by), resolve)) <= {me}]
        if not theirs:
            return False
        covered |= {k for r in theirs for k in _canon((*r.about, *r.told_by), resolve)}
    return set(_canon(tuple(about), resolve)) <= covered


def confided(lineage: Lineage | None, items: Collection[int]) -> Lineage | None:
    """La filiation d'un texte dont ces sources sont devenues des confidences après coup (un sujet délicat de la
    personne, ADR 0099) : leurs exigences montent d'autant, comme s'il s'écrivait maintenant (ADR 0401). Qui les lui a
    dites l'entend encore, une amie qui ne sait rien ne l'entend plus. ``None`` : une de ces sources n'a pas
    d'exigence à elle, on ne sait pas devant qui la redire — l'appelant se tait."""
    if lineage is None:
        return None
    touched = {*items} & {*lineage.sources}
    if touched - {req.item for req in lineage.requirements}:
        return None

    def raised(r: Restriction) -> Restriction:
        return r.model_copy(update={"sensitivity": max(r.sensitivity, int(Sensitivity.CONFIDENCE))})

    return lineage.model_copy(update={"requirements": tuple(
        req.model_copy(update={"any_of": tuple(raised(r) for r in req.any_of)}) if req.item in touched else req
        for req in lineage.requirements)})


def without_whom(lineage: Lineage, ceiling: int) -> bool:
    """Peut-il se dire sans dire de qui (« un concert de jazz », ADR 0087) ? Rien d'interne, et chaque source apprise
    au moins une fois hors secret, au plus à ``ceiling`` — qui l'a confié, qui l'a entendu n'y comptent pas, puisque
    personne n'est nommé. Une source sans façon connue ferme."""
    if lineage.internal_only:
        return False
    return all(any(not r.secret and r.sensitivity <= ceiling for r in req.any_of) for req in lineage.requirements)


def requirement(item: int | None, about: Sequence[str], sensitivity: int, *, told_by: Sequence[str] = (),
                heard_by: Sequence[str] = (), secret: bool = False) -> Requirement:
    """L'exigence d'une source qu'elle a apprise d'une seule façon."""
    return Requirement(item=item, any_of=(Restriction(about=tuple(about), told_by=tuple(told_by),
                                                      heard_by=tuple(heard_by), sensitivity=int(sensitivity),
                                                      secret=secret),))


def of_message(item: int | None, person: str) -> Requirement:
    """Ce qu'exige un message qu'on lui a dit : ce que la personne lui a dit est personnel et à elle."""
    return requirement(item, (person,), int(Sensitivity.PERSONAL), told_by=(person,), heard_by=(person,))
