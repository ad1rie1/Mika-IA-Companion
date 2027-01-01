"""Suivre les fils personnels encore accessibles, sans ouvrir les manuscrits ni les souvenirs."""

from __future__ import annotations

from mika.contracts import attention as attention_c
from mika.contracts import projects as projects_c
from mika.contracts import self_ as c
from mika.faculties.self.activities import waiting
from mika.faculties.self.faculty import SelfState
from mika.faculties.self.inner import affinity_text, keeper_of, personal_sources
from mika.faculties.self.inspect_timeline import Milestone, timeline, versions
from mika.faculties.self.work_memory import words
from mika.kernel.clock import DAY
from mika.kernel.frame import Frame
from mika.kernel.inspect import Badge, Block, Column, Fields, InspectContext, Meter, Ref, Table, When, pct_fr

AIM_COLUMNS = tuple(Column(k, detail=k not in {"aspiration", "état", "depuis"}) for k in (
    "fil", "aspiration", "état", "depuis", "échéance", "question", "suite", "date", "tentatives", "budget",
    "solde", "arbitrage", "origine", "lien", "appui", "version gardée", "ouverture", "projet",
    "question différée", "intuition", "frein",
))


def _stage(a: c.AspirationRef, frame: Frame, budget: int) -> tuple[Badge, str, When | None]:
    """La date est une disponibilité, jamais la promesse qu’une tentative aura lieu."""
    if not budget:
        return Badge("Suspendu", "warn", "off"), "L’atelier est désactivé.", None
    if a.reconsider_at > frame.now and not a.deferred and a.test_question:
        return Badge("En attente", "", "later"), "Elle a choisi de réexaminer cette piste à partir du", When(a.reconsider_at)
    if (q := waiting(a, frame)) and a.attempts <= a.limit(budget):
        if q.project_trial:
            if q.outcome:
                return Badge("À relire", "info", "project"), "Le résultat du projet attend son bilan.", When(q.until)
            if q.project:
                return Badge("En projet", "info", "project"), "Elle attend le résultat de son objectif jusqu’au", When(q.until)
            return Badge("Projet envisagé", "info", "project"), "Elle peut encore y renoncer jusqu’au", When(q.until)
        if q.readings:
            return Badge("À relire", "info", "reading"), "Une lecture est disponible pour son bilan.", When(q.until)
        return Badge("En recherche", "info", "search"), "Elle attend une lecture jusqu’à", When(q.until)
    if a.withheld:
        later = When(a.due) if a.attempts < a.limit(budget) and frame.now < a.due < a.expires_at else None
        detail = "La proposition a été retenue par le contrôle de transmission. Aucun projet lancé."
        return Badge("Objectif non transmis", "warn", "paused"), detail, later
    if a.deferred:
        return Badge("Essai différé", "", "paused"), "Elle garde sa question sans programmer de nouvel essai.", None
    if a.attempt and a.due > frame.now:
        return Badge("Essai réservé", "info", "reserved"), "Aucun bilan enregistré pour cette tentative.", None
    if a.question:
        if a.attempts >= a.limit(budget):
            if a.unfinished:
                return Badge("Budget atteint", "warn", "limit"), "Question ouverte, en attente d’une autre occasion.", None
            return Badge("Budget atteint", "warn", "limit"), "Aucun nouvel essai disponible pour cette version.", None
        if a.due > frame.now:
            return Badge("Planifié", "info", "later"), "Prochain essai possible", When(a.due)
        return Badge("Disponible", "ok", "ready"), "Elle peut y revenir dès qu’elle est disponible.", None
    if a.paused:
        return Badge("En pause", "", "paused"), "Elle attend une nouvelle occasion.", None
    return Badge("En réflexion", "", "idea"), "Elle n’a pas encore posé de question.", None


def _method(result: c.Comparison | c.Study | c.ProjectExperience) -> Badge:
    if isinstance(result, c.ProjectExperience):
        source = f" · fichier nº {result.artifact}" if result.artifact else ""
        if result.status == projects_c.BLOCKED:
            return Badge("Objectif bloqué" + source, "warn", "project")
        return Badge("Objectif réalisé" + source, "ok", "project")
    if isinstance(result, c.Study):
        return Badge("Exploration" if result.searched else "Relecture", "info", "study")
    if result.medium != "writing":
        name = "Dessin" if result.medium == "drawing" else "Calcul"
        return Badge(f"{name} · v{result.version}" if result.version > 1 else name, "ok", result.medium)
    if result.version > 1:
        return Badge(f"Réécriture · v{result.version - 1} → v{result.version}", "ok", "rewrite")
    return Badge("Deux écrits", "", "writing")


_METHODS = {"writing": "Deux écrits", "reading": "Lecture", "blocked": "Projet bloqué",
            "project": "Projet réalisé", "drawing": "Dessin", "calculation": "Calcul"}


def _affinity(s: SelfState, frame: Frame, ctx: InspectContext, keeper: str) -> list[Block]:
    life = s.inner.life
    cards: list[Block] = []
    work = {w.id: w for w in life.history}
    for note in life.affinities:
        if not (text := affinity_text(s.inner, keeper, ctx.store, frame, note)):
            continue
        first, last = (work[i] for i in note.sources)
        status = "Relue avant un choix" if note.consulted else "À confronter à un prochain choix"
        pairs = [("relecture", When(note.at)), ("usage", status),
                 ("avant", _METHODS[first.method]), ("début", When(first.at)),
                 ("maintenant", _METHODS[last.method]), ("fin", When(last.at))]
        if any(w.id in note.sources for w in life.archive):
            pairs.append(("mémoire", "Bilan retrouvé en archive"))
        if note.style:
            pairs.append(("geste", text))
            after = [_METHODS[w.method] for w in life.work if w.style_seen == note.revision]
            if after:
                pairs.append(("essais", " · ".join(after)))
            text = ctx.store.content([note.ref]).get(note.ref)
        cards.append(Fields((("intuition", text), *pairs), title="Affinité créative"))
    return cards


def _portrait(frame: Frame, ctx: InspectContext, points: list[Milestone], keeper: str) -> list[Block]:
    view = frame.get(c.SELF_VIEW(keeper)) if keeper else None
    if not view or not personal_sources(view.anchors, view.lineage, keeper, (), ctx.store, frame):
        return []
    parts = words(view, ctx.store)
    if not parts:
        return []
    past, present, influence, wish = parts
    points.append(Milestone(view.at, view.revision, Badge("Regard sur elle", "info", "interieur"),
                            present, influence, before=past))
    pairs = [("relecture", When(view.at)), ("avant", past), ("maintenant", present),
             ("début", When(view.citations[0][1])), ("fin", When(view.citations[-1][1]))]
    if influence:
        pairs.extend([("influence", influence), ("entre les deux", When(view.citations[1][1]))])
    for i, (seq, _) in enumerate(view.citations):
        if method := dict(view.results).get(seq):
            when = "avant" if not i else "maintenant" if i == len(view.citations) - 1 else "influence"
            pairs.append(("source " + when, _METHODS[method]))
    if wish:
        pairs.append(("souhait", wish))
        if view.revision == frame.get(c.VIEW_SEEN):
            pairs.append(("atelier", "Souhait relu avant de choisir"))
    return [Fields(tuple(pairs), title="Son regard sur elle-même")]


def evolution(s: SelfState, frame: Frame, ctx: InspectContext, points: list[Milestone]) -> list[Block]:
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
        if a.deferral:
            refs.update(a.deferral.private_refs())
        if a.inspiration:
            refs.add(a.inspiration.reason)
        for result in a.experiences:
            refs.update((result.question, result.finding, result.assessment, *result.appraisal.private_refs()))
    ids = {x.id for x in (*works, *trials, *wishes)}
    ids.update(i for a in works for i in a.previous)
    ids.update(r.matured_at for a in works for r in a.experiences if r.matured_at)
    ids.update(r.id for a in works for r in a.experiences)
    events = {e.seq: e for e in store.get_events(sorted(ids))} if ids else {}
    stories = {i: c.InnerNarrated.model_validate_json(e.data) for i, e in events.items()
               if e.type == c.INNER_NARRATED.name}
    previous = versions(works, keeper, stories, ctx, frame)
    refs.update(previous.values())
    texts = store.content(sorted(refs - {""})) if refs else {}
    dates = {i: When(e.at) for i, e in events.items()}
    assessed = {r.id for a in works if texts.get(a.ref) for r in a.experiences
                if not r.pending and texts.get(r.question) and (texts.get(r.assessment) or texts.get(r.finding))}

    def reviewed(seq: int) -> tuple[int, ...]:
        # Aucun rapprochement par proximité de date. Chaque bilan est encore accessible dans l’atelier.
        d = stories.get(seq)
        if not d or d.keeper != keeper:
            return ()
        return tuple(i for i in dict.fromkeys(d.comparisons_seen) if i < seq and i in assessed)

    def link(project: int) -> Ref | None:
        if project and frame.get(projects_c.STATUS(project)) in (projects_c.ACTIVE, projects_c.PAUSED):
            return Ref("subject", f"project/{project}", f"Voir le projet nº {project}")
        return None

    aims, history = [], []
    for a in works:
        if not texts.get(a.ref):
            continue
        for i in (a.id, *a.previous):
            title = texts.get(a.ref if i == a.id else previous.get(i, ""))
            if not title or i not in events:
                continue
            meta = a.aim if i == a.id else stories[i].aspiration
            if not meta:
                continue
            name = "Aspiration reprise" if meta.revisits else "Pistes réunies" if meta.parents else "Nouvelle aspiration"
            if meta.encounter:
                name = "Aspiration née d’une exploration personnelle"
            if meta.discovery:
                name = "Aspiration née avec le recul" if meta.perspective else "Aspiration née d’un essai"
            if meta.continuation:
                name = "Question reprise"
            if meta.project_review:
                name = "Cap revu après un projet"
            old = texts.get(previous.get(meta.revisits, ""), "")
            points.append(Milestone(events[i].at, i, Badge(name, "", "atelier"), title,
                                    before=old if old != title else "", work=a.id, reviewed=reviewed(i)))
        stage, next_step, due = _stage(a, frame, budget)
        origin = "Rapprochement de deux aspirations" if a.inspiration else "Moment partagé"
        if a.inspiration and a.inspiration.encounter:
            kind = f"Projet personnel nº {a.inspiration.project}" if a.inspiration.project else "Lecture personnelle"
            origin = f"{kind} · bilan nº {a.inspiration.encounter}"
        if a.inspiration and a.inspiration.discovery:
            origin = f"Découverte personnelle · bilan nº {a.inspiration.discovery}"
        if a.inspiration and a.inspiration.perspective:
            ids = ", ".join(map(str, a.inspiration.results))
            origin = f"Relecture nº {a.inspiration.perspective} · bilans {ids} · appui nº {a.inspiration.discovery}"
        if a.aim.utterance:
            origin = "Initiative transmise"
        if a.aim.continuation:
            origin = "Question reprise après un nouveau souvenir"
        if a.recall_budget:
            origin = "Question reprise grâce à un essai cédé"
        limit = a.limit(budget)
        pending = waiting(a, frame)
        project = link(pending.project) if pending and pending.project_trial else None
        hold = a.deferral if a.deferral and texts.get(a.deferral.question) else None
        opening = None
        if a.shared_by:
            opening = "Confidence remise au canal, lecture inconnue."
        elif a.opening:
            if a.can_offer(frame.get(attention_c.AWAITING(keeper)).last_in):
                opening = "Une ouverture au partage est disponible."
            elif a.opening_pending:
                opening = "Confidence en attente de confirmation du canal."
            else:
                opening = "Idée envisagée, à reconsidérer après un nouvel échange."
        aims.append((str(a.id), texts[a.ref], stage, dates.get(a.id, When(a.at)), When(a.expires_at), texts.get(a.test_question),
                     next_step, due, a.attempts, limit, a.balance, texts.get(a.investment), origin,
                     texts.get(a.inspiration.reason) if a.inspiration else None, texts.get(a.support),
                     Badge(str(a.kept.version), "", a.kept.medium) if a.kept else None,
                     opening, project,
                     texts.get(hold.question) if hold else None, texts.get(hold.hypothesis) if hold else None,
                     texts.get(hold.limitation) if hold else None))
        for result in reversed(a.experiences):
            if not texts.get(result.question):
                continue
            seq = result.matured_at
            if seq and (story := stories.get(seq)) and (choice := story.maturation):
                ref = a.ref if choice.aspiration == a.id else previous.get(choice.aspiration, "")
                if (choice.assessment == result.id and result.id in reviewed(seq) and texts.get(ref)
                        and choice.aspiration in (a.id, *a.previous)):
                    points.append(Milestone(events[seq].at, seq, Badge("Motif précisé", "", "atelier"),
                                            texts[ref], work=a.id, reviewed=(result.id,)))
            method = _method(result)
            project = link(result.project) if isinstance(result, c.ProjectExperience) else None
            if result.id in events:
                points.append(Milestone(events[result.id].at, result.id, Badge(method.text, method.tone, "atelier"),
                                        texts[result.question], texts.get(result.assessment) or texts.get(result.finding, ""),
                                        experiment=result.id))
            history.append((str(a.id), str(result.id), dates.get(result.id), method, texts[result.question],
                            texts.get(result.finding), texts.get(result.assessment),
                            Badge("À intégrer", "info", "pending") if result.pending else Badge("Relu", "", "seen"),
                            "Version actuelle" if result.id > a.id else "Avant la reprise", project,
                            texts.get(result.appraisal.observation), texts.get(result.appraisal.hypothesis),
                            texts.get(result.appraisal.limitation)))
    motives = []
    for v in wishes:
        if not texts.get(v.ref):
            continue
        remaining = v.remaining(frame.now)
        pull, restraint = v.motive.pull * remaining, v.motive.restraint * remaining
        need = "Lien social" if v.motive.need == "social" else "Expression"
        points.append(Milestone(v.at, v.id, Badge("Motivation", "info", "interieur"), texts[v.ref],
                                f"{need} · {pct_fr(v.motive.pull)} d’élan · {pct_fr(v.motive.restraint)} de retenue",
                                reviewed=reviewed(v.id)))
        motives.append((need, texts[v.ref],
                        Meter(pull, pct_fr(pull)), Meter(restraint, pct_fr(restraint)),
                        When(v.at), When(v.at + v.motive.days * DAY),
                        f"{pct_fr(v.motive.pull)} d’élan · {pct_fr(v.motive.restraint)} de retenue"))
    for t in trials:
        if texts.get(t.ref) and t.id in events:
            points.append(Milestone(events[t.id].at, t.id, Badge("Hypothèse", "info", "interieur"),
                                    texts[t.ref], reviewed=reviewed(t.id)))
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
        *_portrait(frame, ctx, points, keeper),
        *_affinity(s, frame, ctx, keeper),
        Table(AIM_COLUMNS, tuple(aims),
              title="Aspirations en cours", empty="Aucune aspiration disponible pour le moment."),
        Table(("fil", "essai", "quand", "méthode", "question", "impression", "bilan", "récit", "période", "projet",
               "constat", "hypothèse", "limite"),
              tuple(sorted(history, key=lambda row: -int(row[1]))), title="Expériences récentes",
              empty="Aucun essai abouti à relire."),
        Table(("besoin", "motivation", "élan", "retenue", "depuis", "échéance", "au départ"), tuple(motives),
              title="Motivations acquises", empty="Aucune motivation acquise active."),
        Table(("hypothèse", "quand", "observations", "réactions", "inflexion"), tuple(hypotheses),
              title="Hypothèses personnelles", empty="Aucune hypothèse en cours."),
        *timeline(frame, ctx, points, keeper if visible else ""),
    ]
