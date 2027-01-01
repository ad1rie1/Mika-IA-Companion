"""Ce que le soi garde (typé : les instantanés le sérialisent)."""

from __future__ import annotations

from dataclasses import dataclass, replace

from mika.contracts.self_ import AspirationRef, DrawingChange, MotivationRef, SelfView, TrialRef
from mika.vocab.interests import Exploration
from mika.vocab.lineage import Lineage

# ce qu'elle a fait (``Deed.what``)
OPENED, DONE, BLOCKED, ABANDONED, REMINDED, WORKED = "opened", "done", "blocked", "abandoned", "reminded", "worked"
#: elle a laissé son esprit vagabonder (une rêverie écrite) : rien n'est arrivé, son journal le dit une fois
MUSED = "mused"
#: elle a pris le temps de repenser à ce qui pesait (une réflexion menée au bout) : pas un exploit (ADR 0096)
REFLECTED = "reflected"


@dataclass(frozen=True, slots=True)
class Encounter:
    """Un bilan en attente de relecture, sans texte ni faux numéro de souvenir."""

    id: int
    at: int
    result: str
    goal: int = 0
    readings: tuple[tuple[int, int], ...] = ()
    project: int = 0
    objective: int = 0


@dataclass(frozen=True, slots=True)
class Journal:
    day: str
    text_ref: str
    about: tuple[str, ...]
    dominant: str
    at: int
    #: combien de fois elle l'a réécrit (une nuit coupée par une conversation)
    rev: int = 0
    #: sa journée à elle, sans personne d'autre : ce qui se montre à qui n'est pas le seul concerné
    shareable_ref: str = ""
    #: devant qui sa version intime peut se montrer (``None`` : un journal d'avant)
    lineage: Lineage | None = None
    #: une de ses sources est devenue secrète depuis : seule sa version partageable se montre (ADR 0082)
    masked: bool = False


@dataclass(frozen=True, slots=True)
class WorkMemory:
    """L’essai relu, sans manuscrit, extrait, attente ni instruction de travail."""

    id: int
    method: str
    pieces: tuple[str, ...]  # deux versions, un document ou une clôture
    finding: str
    observation: str
    limitation: str
    anchors: tuple[int, ...]
    lineage: Lineage
    about: tuple[str, ...]
    aspiration: int = 0
    roots: tuple[int, ...] = ()
    documents: tuple[int, ...] = ()
    crafted: bool = False  # comparaison ou extrait du fichier réellement produit
    style_seen: int = 0
    drawing_change: DrawingChange = ""
    at: int = 0
    stopped: bool = False
    encounter: Encounter | None = None
    recalled: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Affinity:
    """Une lecture possible de ses gestes. Ni trait de caractère, ni poids de décision."""

    revision: int
    at: int
    ref: str
    sources: tuple[int, ...]  # les deux bilans, dans l’ordre
    anchors: tuple[int, ...]  # les droits portent sur toute la relecture
    lineage: Lineage
    about: tuple[str, ...]
    consulted: int = 0
    style: str = ""
    tried: tuple[int, ...] = ()  # racines déjà exposées à cette manière de faire
    reports: tuple[int, ...] = ()  # comptes rendus dont l’autorisation doit rester vérifiable

    def fits(self, a: AspirationRef) -> bool:
        # Ne jamais ajouter une confidence, une personne ou une dépendance à une autre piste.
        fresh = not self.consulted or bool(self.style and a.roots and set(a.roots).isdisjoint(self.tried))
        return (fresh and not self.lineage.internal_only
                and set(self.lineage.sources) <= set(a.lineage.sources)
                and set(self.lineage.requirements) <= set(a.lineage.requirements)
                and set(self.about) <= set(a.about))


@dataclass(frozen=True, slots=True)
class Life:
    """Des repères sans texte. Les preuves citées et les extrémités de la période restent relisibles."""

    moments: tuple[tuple[int, int], ...] = ()
    through: int = 0
    at: int = 0
    view: SelfView | None = None
    work: tuple[WorkMemory, ...] = ()
    consulted: int = 0  # dernière lecture proposée à l’atelier, y compris sans suite

    affinities: tuple[Affinity, ...] = ()
    # Les bilans relus en complément ne déplacent pas les douze repères.
    archive: tuple[WorkMemory, ...] = ()

    def remember(self, reports: tuple[WorkMemory, ...]) -> Life:
        if not reports:
            return self
        unique = {w.id: w for w in (*self.archive, *reports)}
        archive = tuple(unique[i] for i in sorted(unique)[-128:])
        evicted = unique.keys() - {w.id for w in archive}
        if not evicted:
            return replace(self, archive=archive)
        notes = tuple(n for n in self.affinities if evicted.isdisjoint((*n.sources, *n.reports)))
        view = self.view if not self.view or evicted.isdisjoint(dict(self.view.results)) else None
        return replace(self, archive=archive, affinities=notes, view=view)

    @property
    def history(self) -> tuple[WorkMemory, ...]:
        return (*self.archive, *self.work)

    def mark_affinity_seen(self, a: AspirationRef, revision: int, seq: int) -> Life:
        note = next((n for n in self.affinities if n.revision == revision), None)
        if not note or not 0 < revision < a.attempt < seq or not note.fits(a) or a.inquiry:
            return self
        tried = (*note.tried, *a.roots) if note.style else ()
        revised = replace(note, consulted=seq, tried=tried)
        return replace(self, affinities=tuple(revised if n == note else n for n in self.affinities))

    def style_at(self, seq: int) -> int:
        return next((n.revision for n in self.affinities if n.style and n.consulted == seq), 0)

    def reading(self, extra: tuple[int, ...]) -> Life | None:
        """Fenêtre temporaire, reconstituée à l’identique au rejeu."""
        if not extra:
            return self
        by_id = {w.id: w for w in self.archive}
        if len(set(extra)) != len(extra) or not set(extra) <= by_id.keys() or not set(extra).isdisjoint(dict(self.moments)):
            return None
        selected = tuple(by_id[i] for i in extra)
        moments = (*self.moments, *((w.id, w.at) for w in selected))
        return replace(self, moments=tuple(sorted(moments, key=lambda x: (x[1], x[0]))),
                       work=(*self.work, *selected), archive=())

    @property
    def episodes(self) -> tuple[int, ...]:
        work = {w.id for w in self.work}
        return tuple(i for i, _ in self.moments if i not in work)

    @property
    def anchors(self) -> tuple[int, ...]:
        return tuple(dict.fromkeys((*self.episodes, *(i for w in self.work for i in w.anchors))))

    @property
    def about(self) -> tuple[str, ...]:
        return tuple(sorted({p for w in self.work for p in w.about}))

    @property
    def sources(self) -> set[int]:
        return {*self.episodes, *(i for w in self.work for i in w.lineage.sources)}

    def add(self, fresh: tuple[tuple[int, int], ...], result: WorkMemory | None = None) -> Life:
        if not fresh:
            return self
        dates = dict((*self.moments, *fresh))
        keep = {min(dates, key=dates.__getitem__), max(dates, key=dates.__getitem__), max(dates)}
        if self.view:
            keep.update(i for i, _ in self.view.citations if i in dates)
        # Le dernier rapprochement garde ses deux appuis comme avant 0458. Les autres peuvent passer en archive.
        if self.affinities:
            keep.update(i for i in self.affinities[0].sources if i in dates)
        # Couvrir les intervalles les moins représentés, même après des mois très denses.
        while len(keep) < min(12, len(dates)):
            keep.add(max(dates.keys() - keep, key=lambda i: (min(abs(dates[i] - dates[j]) for j in keep), i)))
        work = (*self.work, replace(result, at=dates[result.id])) if result else self.work
        life = self.remember(tuple(w for w in work if w.id not in keep))
        return replace(life, moments=tuple(sorted(((i, dates[i]) for i in keep), key=lambda x: (x[1], x[0]))),
                       work=tuple(w for w in work if w.id in keep))

    def without(self, ids: set[int], subject: str = "") -> Life:
        removed = ids | {w.id for w in self.work if not ids.isdisjoint(w.lineage.sources) or subject in w.about}
        view = self.view
        if view and (not ids.isdisjoint(view.lineage.sources) or subject in view.about):
            view = None
        notes = tuple(n for n in self.affinities if ids.isdisjoint(n.lineage.sources) and subject not in n.about
                      and removed.isdisjoint((*n.sources, *n.reports)))
        archive = tuple(w for w in self.archive if w.id not in ids and ids.isdisjoint(w.lineage.sources)
                        and subject not in w.about)
        return replace(self, archive=archive, moments=tuple(pair for pair in self.moments if pair[0] not in removed),
                       work=tuple(w for w in self.work if w.id not in removed), view=view, affinities=notes)


@dataclass(frozen=True, slots=True)
class Inner:
    """Son récit intime (ADR 0391), et où en était ce qui la fait changer quand elle l'a écrit."""

    text_ref: str = ""
    at: int = 0
    keeper: str = ""
    #: les personnes de ses sources, et celles à travers qui elle a vécu ce qu'il reprend
    about: tuple[str, ...] = ()
    lineage: Lineage | None = None
    sources: tuple[int, ...] = ()
    #: une de ses sources a changé : il se réécrit ; elle est devenue secrète : il se tait d'ici là (ADR 0082)
    stale: bool = False
    masked: bool = False
    souvenirs: int = 0
    self_beliefs: int = 0
    changes: int = 0
    revised: int = 0
    lived: int = 0
    knows: tuple[str, ...] = ()
    interests: tuple[tuple[str, str], ...] = ()
    reflection_ref: str = ""
    reflection_sources: tuple[int, ...] = ()
    trials: tuple[TrialRef, ...] = ()
    motivations: tuple[MotivationRef, ...] = ()
    aspirations: tuple[AspirationRef, ...] = ()
    resting: tuple[AspirationRef, ...] = ()
    last_offer: int = 0  # identifiant d’une parole spontanée remise depuis le dernier récit, sans le texte
    feedback_through: int | None = None
    pending_feedback: tuple[int, ...] = ()
    life: Life = Life()

    def perspective(self, now: int) -> tuple[WorkMemory, ...]:
        """Même vérification à la présentation du souhait et au rejeu de la décision."""
        view = self.life.view
        if (self.masked or self.stale or not view or not view.wish or view.revision <= self.life.consulted
                or len(view.citations) not in (2, 3) or not set(view.citations) <= {*self.life.moments, *((w.id, w.at) for w in self.life.archive)}
                or not view.grounded(self.keeper)
                or view.lineage.internal_only):
            return ()
        # Le premier examen d'un bilan a déjà sa propre occasion de choix.
        ids = dict(view.citations)
        if any(r.pending and r.id in ids for a in self.aspirations if a.active(now) for r in a.experiences):
            return ()
        methods = dict(view.results)
        work = {w.id: w for w in self.life.history}
        if any(i not in work if i in methods else i not in view.anchors for i in ids):
            return ()
        cited = tuple(work[i] for i in ids if i in methods)
        for w in cited:
            if (w.stopped or not 0 < w.aspiration < w.id < view.revision or not w.roots or w.method != methods[w.id]
                    or not (w.finding or w.observation) or not set(w.anchors) <= set(view.anchors)
                    or w.lineage.internal_only or not set(w.lineage.sources) <= set(view.lineage.sources)
                    or not set(w.lineage.requirements) <= set(view.lineage.requirements)
                    or not set(w.about) <= set(view.about)):
                return ()
        return cited

    @property
    def trial_ref(self) -> str:
        return self.trials[0].ref if self.trials else ""

    @property
    def trial_id(self) -> int:
        return self.trials[0].id if self.trials else 0

    @property
    def observations(self) -> tuple[tuple[int, int], ...]:
        return self.trials[0].observations if self.trials else ()


@dataclass(frozen=True, slots=True)
class Dream:
    id: int
    night: str
    text_ref: str
    kind: str
    vividness: float
    emotion: str
    about: tuple[str, ...]
    sensitivity: int
    at: int
    #: revenu dans un prompt où elle parlait : il s'est effacé
    recalled: bool = False
    #: au réveil, elle s'en est souvenue (un tirage enregistré dans ``self.woke_with``)
    remembered: bool = False
    #: devant qui il peut se raconter (``None`` : un rêve d'avant)
    lineage: Lineage | None = None
    #: une de ses sources est devenue secrète depuis : il ne se raconte plus (ADR 0082)
    masked: bool = False
    #: les moments dont il est fait (``Dreamt.moments``) : elle ne les rêve pas deux fois de suite (ADR 0390)
    moments: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Knock:
    """Un coup porté à son estime : quand, pourquoi, de combien."""

    at: int
    cause: str
    delta: float


@dataclass(frozen=True, slots=True)
class Effort:
    """Ce qu'un but (ou un objectif de projet) lui a demandé jusqu'ici."""

    steps: int
    proven: bool
    at: int


@dataclass(frozen=True, slots=True)
class Deed:
    """Une chose qu'elle a faite de son côté : se lancer dans quelque chose, le
    mener à bout, y bloquer, y renoncer, travailler sur un projet."""

    at: int
    what: str  # OPENED | ACHIEVED | STUCK | ABANDONED | REMINDED | WORKED
    title_ref: str = ""
    owner: str = ""
    project: int = 0
    #: qui ce qu'elle a fait concerne, et à quel point c'est sensible (un but né d'une confidence)
    about: tuple[str, ...] = ()
    sensitivity: int = 0


@dataclass(frozen=True, slots=True)
class Mark:
    """Une réussite ou un raté qui dit quelque chose d'elle (ADR 0088) : tenir parole (``promises``), mener au bout
    (``finishing``), voir venir (``foresight`` : ``value``, l'écart au carré entre ce qu'elle attendait et ce qui est
    arrivé) ; ``ref`` : la promesse, le but, l'objectif, le moment."""

    at: int
    domain: str
    outcome: str
    value: float = 0.0
    ref: int = 0


@dataclass(frozen=True, slots=True)
class Interest:
    """Un de ses centres d'intérêt, vivant (ADR 0089) : de sa persona (``line``, il s'endort sans disparaître) ou
    vécu (``label_ref``, ``detail_ref`` : son sujet et ce qu'il est, dits par elle ; ``about`` : de qui il est né, ce
    que l'oubli emporte). ``glow`` : sa vivacité à ``glow_at`` ; ``touched`` : ce que ses flux lui ont rendu la
    journée vécue ``touched_day``."""

    key: str
    origin: str
    line: str = ""
    label_ref: str = ""
    detail_ref: str = ""
    about: tuple[str, ...] = ()
    born_at: int = 0
    glow: float = 0.5
    glow_at: int = 0
    fed_at: int = 0
    feeds: int = 0
    path: tuple[Exploration, ...] = ()
    touched_day: str = ""
    touched: float = 0.0
    born_seq: int = 0
    initial: tuple[int, str] | None = None


@dataclass(frozen=True, slots=True)
class Lead:
    """Une piste (ADR 0089) : quelque chose qui pourrait devenir un intérêt — ce qu'on lui a raconté et qu'elle a
    médité (``talk``), un article lu (``reading``), ce qu'elle a trouvé en explorant (``found``). Jamais une
    confidence ; ``about`` : de qui elle vient."""

    seq: int
    at: int
    kind: str
    ref: str
    about: tuple[str, ...] = ()
    sensitivity: int = 0
    #: ce dont elle vient (un article, un but) : relu quatre fois, un article reste une piste
    key: str = ""
