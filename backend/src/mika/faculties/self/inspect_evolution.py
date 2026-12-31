"""Suivre les fils personnels encore accessibles, sans ouvrir les manuscrits ni les souvenirs."""

from __future__ import annotations

from mika.contracts import self_ as c
from mika.faculties.self.experiments import waiting
from mika.faculties.self.faculty import SelfState
from mika.faculties.self.inner import keeper_of, personal_sources
from mika.kernel.clock import DAY
from mika.kernel.frame import Frame
from mika.kernel.inspect import Badge, Block, Column, Fields, InspectContext, Meter, Table, When, pct_fr

AIM_COLUMNS = tuple(Column(k, detail=k not in {"aspiration", "état", "depuis"}) for k in (
    "fil", "aspiration", "état", "depuis", "échéance", "question", "suite", "date", "tentatives", "budget",
    "solde", "arbitrage", "origine", "lien", "appui", "version gardée", "ouverture",
))


def _stage(a: c.AspirationRef, frame: Frame, budget: int) -> tuple[Badge, str, When | None]:
    """La date est une disponibilité, jamais la promesse qu’une tentative aura lieu."""
    if not budget:
        return Badge("Suspendu", "warn", "off"), "L’atelier est désactivé.", None
    if (q := waiting(a, frame)) and a.attempts <= a.limit(budget):
        if q.readings:
            return Badge("À relire", "info", "reading"), "Une lecture est disponible pour son bilan.", When(q.until)
        return Badge("En recherche", "info", "search"), "Elle attend une lecture jusqu’à", When(q.until)
    if a.attempt and a.due > frame.now:
        return Badge("Essai réservé", "info", "reserved"), "Aucun bilan enregistré pour cette tentative.", None
    if a.question:
        if a.attempts >= a.limit(budget):
            return Badge("Budget atteint", "warn", "limit"), "Aucun nouvel essai disponible pour cette version.", None
        if a.due > frame.now:
            return Badge("Planifié", "info", "later"), "Prochain essai possible", When(a.due)
        return Badge("Disponible", "ok", "ready"), "Elle peut y revenir dès qu’elle est disponible.", None
    if a.paused:
        return Badge("En pause", "", "paused"), "Elle attend une nouvelle occasion.", None
    return Badge("En réflexion", "", "idea"), "Elle n’a pas encore posé de question.", None


def _method(result: c.Comparison | c.Study) -> Badge:
    if isinstance(result, c.Study):
        return Badge("Exploration" if result.searched else "Relecture", "info", "study")
    if result.version > 1:
        return Badge(f"Réécriture · v{result.version - 1} → v{result.version}", "ok", "rewrite")
    return Badge("Deux écrits", "", "writing")


def evolution(s: SelfState, frame: Frame, ctx: InspectContext) -> list[Block]:
    inner, store = s.inner, ctx.store
    keeper = keeper_of(frame)
    visible = bool(keeper and keeper == inner.keeper and not inner.masked)
    budget = frame.get(c.EXPERIMENT_BUDGET)
    works = [a for a in frame.get(c.ASPIRATIONS_FOR(keeper))
             if personal_sources(a.anchors, a.lineage, keeper, (), store, frame)] if visible else []
    wishes = [v for v in frame.get(c.MOTIVATIONS_FOR(keeper))
              if personal_sources(v.motive.sources, v.lineage, keeper, (), store, frame)] if visible else []
    trials = [t for t in frame.get(c.TRIAL_FOR(keeper))
              if len(t.observations) == len({i for i, _ in t.observations}) == 2
              and personal_sources(tuple(i for i, _ in t.observations), t.lineage, keeper, (), store, frame)
              ] if visible else []

    # Ne résoudre ni les preuves brutes, ni les ébauches, ni les messages qui lui ont servi de point de départ.
    refs = {item.ref for item in (*works, *wishes, *trials)}
    for a in works:
        refs.update((a.test_question, a.support, a.investment))
        if a.inspiration:
            refs.add(a.inspiration.reason)
        for result in a.experiences:
            refs.update((result.question, result.finding, result.assessment))
    texts = store.content(sorted(refs - {""})) if refs else {}
    ids = [r.id for a in works for r in a.experiences] + [t.id for t in trials]
    dates = {e.seq: When(e.at) for e in store.get_events(ids)} if ids else {}
    aims, history = [], []
    for a in works:
        if not texts.get(a.ref):
            continue
        stage, next_step, due = _stage(a, frame, budget)
        origin = "Rapprochement de deux aspirations" if a.inspiration else "Moment partagé"
        limit = a.limit(budget)
        aims.append((str(a.id), texts[a.ref], stage, When(a.at), When(a.expires_at), texts.get(a.test_question),
                     next_step, due, a.attempts, limit, a.balance, texts.get(a.investment), origin,
                     texts.get(a.inspiration.reason) if a.inspiration else None, texts.get(a.support),
                     a.kept.version if a.kept else None, "Ouverture disponible" if a.opening else None))
        for result in reversed(a.experiences):
            if not texts.get(result.question):
                continue
            history.append((str(a.id), str(result.id), dates.get(result.id), _method(result), texts[result.question],
                            texts.get(result.finding), texts.get(result.assessment),
                            Badge("À intégrer", "info", "pending") if result.pending else Badge("Relu", "", "seen"),
                            "Version actuelle" if result.id > a.id else "Avant la reprise"))
    motives = []
    for v in wishes:
        if not texts.get(v.ref):
            continue
        remaining = v.remaining(frame.now)
        pull, restraint = v.motive.pull * remaining, v.motive.restraint * remaining
        motives.append(("Lien social" if v.motive.need == "social" else "Expression", texts[v.ref],
                        Meter(pull, pct_fr(pull)), Meter(restraint, pct_fr(restraint)),
                        When(v.at), When(v.at + v.motive.days * DAY),
                        f"{pct_fr(v.motive.pull)} d’élan · {pct_fr(v.motive.restraint)} de retenue"))
    hypotheses = [(texts[t.ref], dates.get(t.id), len(t.observations), len(t.reactions),
                   Badge("Plus d’élan", "info") if t.shift > 0 else
                   Badge("Plus de retenue") if t.shift < 0 else Badge("Sans inflexion"))
                  for t in trials if texts.get(t.ref)]
    state = "À réécrire" if inner.stale else "À jour"
    if not visible:
        state = "Suspendu" if inner.masked else "Indisponible" if inner.keeper else "Pas encore écrit"
    elif not inner.stale and (inner.pending_feedback or any(a.pending_review for a in works)):
        state = "À relire"
    return [
        Fields((("récit", state), ("dernier récit", When(inner.at) if visible and inner.at else None),
                ("retours en attente", len(inner.pending_feedback) if visible else None)),
               title="Évolution personnelle"),
        Table(AIM_COLUMNS, tuple(aims),
              title="Aspirations en cours", empty="Aucune aspiration disponible pour le moment."),
        Table(("fil", "essai", "quand", "méthode", "question", "impression", "bilan", "récit", "période"),
              tuple(sorted(history, key=lambda row: -int(row[1]))), title="Expériences récentes",
              empty="Aucun essai abouti à relire."),
        Table(("besoin", "motivation", "élan", "retenue", "depuis", "échéance", "au départ"), tuple(motives),
              title="Motivations acquises", empty="Aucune motivation acquise active."),
        Table(("hypothèse", "quand", "observations", "réactions", "inflexion"), tuple(hypotheses),
              title="Hypothèses personnelles", empty="Aucune hypothèse en cours."),
    ]
