"""La liste de composition : quelles facultés forment Mika, et comment le
noyau les fait parler.

Ajouter une faculté = ajouter son paquet et l'inscrire ici. Tout le reste
(registre, rejeu, prompt, arbitrage, inspecteur) la découvre seul.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from mika.app.paths import PERSONA
from mika.contracts import agency as agency_c
from mika.contracts import attention as attention_c
from mika.contracts import body as body_c
from mika.contracts import expression as expression_c
from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import presence as presence_c
from mika.contracts import runtime as rt
from mika.contracts import self_ as self_c
from mika.contracts import social as social_c
from mika.faculties.affect import AFFECT
from mika.faculties.agency import AGENCY, task_brief
from mika.faculties.agency import brief as initiative_brief
from mika.faculties.agency.commitments import review as review_initiative
from mika.faculties.attachments import ATTACHMENTS
from mika.faculties.attention import ATTENTION
from mika.faculties.attention.focus import focus
from mika.faculties.body import BODY
from mika.faculties.expression import EXPRESSION, polish_draft, pro_style
from mika.faculties.expression import parse as parse_reply
from mika.faculties.expression import polish as polish_reply
from mika.faculties.expression import reannotate as reannotate_reply
from mika.faculties.goals import GOALS, step_brief
from mika.faculties.identity import IDENTITY, audience_for
from mika.faculties.memory import MEMORY
from mika.faculties.needs import NEEDS
from mika.faculties.others import OTHERS
from mika.faculties.presence import PRESENCE
from mika.faculties.projects import PROJECTS, job_brief, strand_scope, work_brief
from mika.faculties.self import SELF, load, persona_for
from mika.faculties.shares import SHARES
from mika.faculties.social import SOCIAL
from mika.faculties.transcript import TRANSCRIPT, asked_effort
from mika.kernel.episode import EpisodeMode, EpisodePolicy, EpisodeScope
from mika.kernel.events import Origin
from mika.kernel.facts import FactView
from mika.kernel.faculty import Faculty
from mika.kernel.frame import Audience, Frame
from mika.kernel.guards import Guard, combine
from mika.kernel.registry import ArbitrationPolicy
from mika.plugins.agenda import AGENDA
from mika.plugins.bastion import BASTION
from mika.plugins.bastion.presence import terminal_scope
from mika.plugins.bench import BENCH
from mika.plugins.browser import BROWSER
from mika.plugins.camera import CAMERA
from mika.plugins.contacts import CONTACTS
from mika.plugins.email import EMAIL
from mika.plugins.forge import FORGE
from mika.plugins.imaging import IMAGING
from mika.plugins.location import LOCATION, initiative_guard
from mika.plugins.mcp import MCP
from mika.plugins.phone import PHONE
from mika.plugins.rss import RSS
from mika.plugins.sensors import SENSORS
from mika.plugins.teams import TEAMS
from mika.plugins.trips import TRIPS
from mika.plugins.vault import VAULT
from mika.plugins.wakeup import WAKEUP
from mika.plugins.wakeup.prompt import or_wake, wake_brief
from mika.plugins.web import WEB
from mika.runtime import params
from mika.runtime.bootstrap import Kernel, KernelDeps
from mika.sim.world import Composition
from mika.vocab.episodes import CONVERSATIONAL, PRO, REVIEW, VOICE_ROLES, Kind, Role, Tag

log = logging.getLogger("mika.composition")


def faculties() -> list[Faculty[Any, Any]]:
    """Les facultés de Mika, puis ses plugins (M7)."""
    return [PRESENCE, IDENTITY, TRANSCRIPT, MEMORY, BODY, AFFECT, NEEDS, OTHERS, ATTENTION, SELF, EXPRESSION, SOCIAL,
            AGENCY, GOALS, PROJECTS, SHARES, ATTACHMENTS, EMAIL, RSS, CAMERA, FORGE, SENSORS, IMAGING, MCP, WEB,
            WAKEUP, TEAMS, LOCATION, PHONE, TRIPS, CONTACTS, AGENDA, VAULT, BASTION, BENCH, BROWSER]


def _reply_guard(frame: Frame, target: str | None, audience: Audience | None) -> Guard | None:
    """Une réponse composée avec ce qu'on pouvait dire à cette audience est
    supplantée si la divulgation change en plein tour (un démenti d'identité)."""
    if not target or audience is None:
        return None
    return Guard("divulgation", reads=(identity_c.DISCLOSURE((target, audience.channel, audience.public)),))


def _feedback_guard(frame: Frame, provenance: tuple[str, ...]) -> Guard | None:
    """Un retour retiré ou une piste intime qui cesse d’être disponible invalide la parole en cours."""
    reactions = {i for p in provenance if (i := memory_c.cited_item(p, memory_c.FEEDBACK_PROVENANCE))}
    trials = {i for p in provenance if (i := memory_c.cited_item(p, memory_c.TRIAL_PROVENANCE))}
    wishes = {i for p in provenance if (i := memory_c.cited_item(p, self_c.MOTIVATION_PROVENANCE))}
    aims = {i for p in provenance if (i := memory_c.cited_item(p, self_c.ASPIRATION_PROVENANCE))}
    histories = {i for p in provenance if (i := memory_c.cited_item(p, social_c.HISTORY_PROVENANCE))}
    views = {i for p in provenance if (i := memory_c.cited_item(p, self_c.VIEW_PROVENANCE))}
    if not reactions and not trials and not wishes and not aims and not histories and not views:
        return None
    person = frame.audience.person
    target, audience = frame.episode.target, frame.audience
    trial = next((t for t in frame.get(self_c.TRIAL_FOR(person)) if t.id in trials), None) if trials else None
    disclosure = identity_c.DISCLOSURE((target, audience.channel, audience.public))

    def valid(view: FactView) -> bool:
        notes = view.get(memory_c.FEEDBACK_TO(person))
        if view.get(identity_c.PERSON(target)) != person or not reactions <= {f.reaction for f in notes}:
            return False
        if histories:
            history = view.get(social_c.HISTORY_FOR(person))
            if not history or histories != {history.revision}:
                return False
            # Au-delà des retours récents, la lecture reste attachée à un souvenir effectivement rendu.
            shown = {i for p in provenance if (i := memory_c.cited_item(p))}
            if not any(item in shown and reaction in history.citations for item, reaction in history.readings):
                return False
        if wishes or aims or views:
            if not view.get(identity_c.SPEAKS_AS_OWNER(target)):
                return False
            resolve, presumed = identity_c.resolvers(view.get)
            if views:
                current = view.get(self_c.SELF_VIEW(person))
                if (not current or views != {current.revision}
                        or not current.allowed(person, audience, resolve, presumed)):
                    return False
            if aims:
                available = view.get(self_c.ASPIRATIONS_FOR(person))
                last_in = view.get(attention_c.AWAITING(person)).last_in
                if not aims <= {v.id for v in available if v.can_offer(last_in)
                                and v.allowed(person, audience, resolve, presumed)}:
                    return False
            active = view.get(self_c.MOTIVATIONS_FOR(person)) if wishes else ()
            if not wishes <= {v.id for v in active if v.allowed(person, audience, resolve, presumed)}:
                return False
        if not trials:
            return True
        if not trial or trials != {trial.id} or trial not in view.get(self_c.TRIAL_FOR(person)):
            return False
        resolve, presumed = identity_c.resolvers(view.get)
        if (person not in {resolve(owner) for owner in view.get(identity_c.OWNERS)}
                or not trial.allowed(person, audience, resolve, presumed)):
            return False
        latest = {f.item: f for f in notes}
        return all((f := latest.get(item)) and f.reaction in reactions and trial.matches(item, f.at, f.reaction)
                   for item, _ in trial.observations)

    return Guard("retours et motivations relus", reads=(disclosure,), predicate=valid)


def _initiative_sources(frame: Frame, provenance: tuple[str, ...]) -> Guard | None:
    sources = _feedback_guard(frame, provenance)
    ep = frame.episode
    if not ep or not ep.target or not agency_c.spontaneous(*agency_c.reasons_and_subject(ep.attrs)):
        return sources
    # Comparer la demande elle-même. Une autre écriture en mémoire ou le simple vieillissement de
    # son poids ne doit pas faire tomber le tour. Une expiration ou une nouvelle demande le peut.
    key = memory_c.PACE_FOR(ep.target)
    basis = frame.get(key)

    def valid(view: FactView) -> bool:
        current = view.get(key)
        return current == basis and not (current and current.pace.pause)

    thread = None
    if expression_c.EXCHANGE_PROVENANCE in provenance and frame.audience:
        # Une précision peut arriver sur une autre adresse confirmée pendant la rédaction.
        turns = tuple(rt.TURN((handle, None, None)) for handle in identity_c.thread_handles(frame, ep.target))
        thread = Guard("fil privé relu", reads=(identity_c.THREAD(ep.target), identity_c.PERSON(ep.target),
                                               identity_c.DISCLOSURE((ep.target, frame.audience.channel, False)),
                                               *turns))
    return combine(sources, thread, Guard("rythme encore actuel", predicate=valid))


def _reply_wait(frame: Frame, seq: int) -> int | None:
    """La nuit, la réponse à un message qui ne l'a pas réveillée attend son
    réveil (``body``) : ``0`` tant qu'elle dort, puis l'instant de son réveil.
    En privé, elle attend aussi que la personne ait fini d'écrire (``presence``,
    borné) : ``0`` tant qu'elle écrit encore — on ne répond pas à la moitié
    d'une pensée ; la fin de la saisie la libère, le message suivant se lit avec."""
    due = frame.get(body_c.REPLY_WAIT(seq))
    if due == 0:
        return 0
    pending = frame.state(rt.OWNER).pending.get(seq)
    if pending is not None and pending.room is None and frame.get(presence_c.COMPOSING(pending.handle)) is not None:
        return 0
    return due


def _feels_gesture(frame: Frame) -> bool:
    """Sent-elle un geste sur son avatar (ADR 0369) ? Éveillée seulement : une caresse ne la réveille pas (son écran
    le montre, 0354), et elle n'en saura rien."""
    return frame.get(body_c.SLEEP) == body_c.SleepPhase.AWAKE


def _answers_gesture(frame: Frame, handle: str) -> bool:
    """Peut-elle répondre maintenant à un geste de ``handle`` (ADR 0369) ? Pas pendant que la personne écrit : sa
    réponse au message lira le geste avec lui."""
    return frame.get(presence_c.COMPOSING(handle)) is None


#: les lots des outils venus d'ailleurs (ADR 0064) : une famille, ``mcp.<serveur>`` — chaque serveur dit lui-même
#: dans quelles sortes d'épisodes il sert ; un but ou un projet ne s'en sert que s'il a pris son lot
EXTERNAL = "mcp.*"
#: les lots qu'un projet peut avoir (chaque projet choisit les siens parmi eux)
PROJECT_TOOLS = frozenset({"projects", "workshop", "memory", "email", "rss", "camera", "forge", "forge_apps",
                           EXTERNAL})
#: le lot d'une relecture indépendante (ADR 0276) : lire l'atelier, y lancer une commande, conclure — le seul que
#: son candidat demande, et aucun projet ne le choisit : une relecture n'a donc aucun outil qui écrit
REVIEW_TOOLS = frozenset({"project_review"})
#: les lots qu'un réveil par API sans projet peut avoir (ADR 0068) : chacun choisit les siens parmi eux, et garde de
#: quoi conclure (``wakeup``) ; ``goals`` y plante un rappel, y ouvre une exploration (ADR 0117)
WAKE_TOOLS = frozenset({"wakeup", "memory", "email", "rss", "camera", "forge", "forge_apps", "goals", EXTERNAL})

# Les lots « en main » de chaque sorte d'épisode : ce qu'une conversation ordinaire sert vraiment — chercher
# dans sa mémoire, dire qu'une promesse est tenue, poser un rappel. Le reste (l'identité, les projets, le
# courrier, la Forge…) reste offert, à la demande : le modèle le cherche quand il en a besoin, et une
# réponse ordinaire ne porte plus trente outils d'emblée (ni l'invitation à « vérifier » ce que ses sections
# lui disent déjà). Un épisode dont le candidat a choisi ses lots (un pas sur un but, une exécution de
# projet) les a tous en main.
# Les dessins (« imaging », ADR 0063) restent à la demande : le catalogue dit « dessiner pour la personne », la
# section « TES DESSINS » nomme ``show_drawing`` quand un dessin est prêt, et l'initiative qui le montre a son lot en
# main (son candidat le choisit).
REPLY_IN_HAND = frozenset({"memory", "goals"})
INITIATIVE_IN_HAND = frozenset({"memory", "location"})
STEP_IN_HAND = frozenset({"goals", "memory"})
PROJECT_IN_HAND = frozenset({"projects", "workshop", "memory"})
WAKE_IN_HAND = frozenset({"wakeup"})

#: le budget d'une exécution sur un projet (ADR 0145) : ses tours d'outils, son délai, ce qu'un résultat d'outil peut
#: rendre (un fichier entier qu'elle relit), autant d'appels à chaque outil d'un service que de tours (ADR 0162) —
#: une exécution de fond garde ses bornes ; le mode pro n'en a plus (ADR 0336)
WORK_TURNS, WORK_DEADLINE_S, WORK_OUTSIDE_CHARS = 24, 900.0, 120_000
#: la borne de temps d'une réponse du mode pro (ADR 0336) : sans plafond de tours, c'est elle qui l'arrête
PRO_DEADLINE_S = 7200.0
#: le budget d'une relecture indépendante (ADR 0276) : elle lit et vérifie, elle n'écrit pas
REVIEW_TURNS, REVIEW_DEADLINE_S = 16, 600.0

#: les ouvriers de chaque voie d'épisodes : trois réponses à des personnes différentes se composent en même temps
#: — Bob qui écrit « coucou » n'attend pas la fin d'une recherche faite pour Alice — ; une seule par personne, une
#: seule initiative à la fois (``runtime/lanes.py``). La passerelle ordonne déjà leurs appels de modèle (ADR 0038).
#: Le mode pro a la sienne (ADR 0336) : un travail de deux heures dans un fil n'occupe pas un ouvrier de la
#: conversation, et deux fils travaillent en même temps.
LANES = {"conversation": 3, "background": 2, "pro": 2}


#: L'ordre de lecture de son prompt (ADR 0151), section par section : chacune y figure une fois, et le registre
#: refuse une composition qui en oublie une. Après sa persona, la zone stable ; puis l'historique ; puis son état
#: interne, de ce qui l'entoure à ce qui touche la personne en face, sa parole en dernier, juste avant le message.
#: Chaque épisode n'en lit que les siennes, dans cet ordre.
READING = (
    # la zone stable, après sa persona : qui elle est devenue, comment on parle ici
    "narrative", "style", "form",
    "history",
    # le moment
    "rhythm", "absence",
    # le monde autour d'elle : ses flux, ce qu'elle voit, ses boîtes, ses apps, ce qu'elle a lu, ce qui vient
    "headlines", "views", "mails", "teams_messages", "apps", "app_news", "learned", "ahead",
    # elle : ce qu'elle ressent, ce qu'elle sait d'elle, ce qui lui trotte dans la tête, sa nuit
    "mood", "needs", "self_state", "self_model", "autobiography", "self_said", "thoughts", "noticed", "dream", "yesterday",
    # ce qu'elle fait : ses buts, ses projets, ses réveils, ce qu'elle prépare pour sa propriétaire
    "goals", "projects", "wake_reports", "drafts", "teams_drafts", "phone_offers",
    # ce qui est en cours avec la personne en face : ce que ses apps et ses services ont rendu, ce qu'elle a fait sur
    # ses machines (ADR 0333) et le terminal du fil de l'une (ADR 0343), ses commandes avec le réseau dans son établi
    # (ADR 0335), ses gestes dans son navigateur (ADR 0402), ses dessins, ce qu'elle lui a envoyé, ce qu'elle a
    # proposé dans ses agendas (ADR 0309), ce qu'elle lui a promis
    "app_calls", "services", "servers", "terminal", "bench_network", "browser_acts", "dessins", "sent_files",
    "agenda_writes", "promises",
    # la personne en face : qui, ce qui vous lie, ce qu'elle en sait, sa vie, sa journée — ce qu'elle n'en sait pas
    # encore, puis ce que disent ses agendas (ADR 0309) —, les gens qu'on nomme
    "who", "crossed", "register", "stance", "about_person", "life", "their_day", "agenda_day", "acquainted",
    # vos souvenirs
    "memories", "shared_memories", "past_exchanges", "veiled",
    # ce qu'elle perçoit de la personne en face, là, juste avant son message ; son envie d'avoir de ses nouvelles
    "their_state", "heard_of", "reply_link",
    # une initiative : ce qui la fait parler — le rendez-vous qu'elle rappelle (ADR 0309), l'entrée du coffre qu'elle
    # fait passer (ADR 0329) compris
    "matter", "subject", "agenda_reminder", "vault_cards", "project_share", "mail_mention", "greeting_tone",
    # comment elle écrit ailleurs (un mail, Teams)
    "voice", "teams_voice",
    # ce qu'on lui demande : un pas sur un but, un projet, un réveil, une tâche de rédaction — la matière, puis la
    # demande ; ce que ses services ont rendu à ce travail après un accord, à côté de ce que le réseau a rendu ; ce
    # qui amène une exécution quand ce n'est pas sa cadence (ADR 0265), son registre (ADR 0268), ce qu'il a demandé
    # aux autres projets (ADR 0271), puis ce qu'il en lit (ADR 0257), juste après lui
    "step_origin", "step_exchange", "step_life", "step",
    # sa branche et sa pull request (ADR 0274) juste après le projet : où elle travaille, avant ce qu'elle y fait
    # une relecture indépendante (ADR 0276) : ce qu'elle juge, puis le diff ; et, pour l'exécution qu'elle a
    # renvoyée, ses constats juste après sa branche
    "review", "review_said", "review_diff",
    "project", "project_pull", "project_review", "project_stirs", "project_items", "project_tickets", "project_asks", "project_links",
    # sa documentation (ADR 0289), un espace à part de son dépôt, juste après ce qu'il lit des autres
    "project_docs",
    "project_network",
    "work_services",
    "project_answer", "wake_text",
    "wake_order",
    "app_consignes", "app_signals", "task_mail", "edits", "task_ask", "teams_task", "teams_ask",
    # l'invitation dont elle prépare la réponse (ADR 0309)
    "agenda_invitation",
    # sa parole : ce qu'elle se répète, l'essai qu'elle envisage, puis sa réponse
    "journey", "habits", "continuity", "motivations", "aspirations", "own_choice", "answer",
)


def policies() -> dict[str, EpisodePolicy]:
    return {
        Kind.REPLY: EpisodePolicy(kind=Kind.REPLY, role=Role.REPLY, priority=0, lane="conversation",
                                  guard=_reply_guard, focus=focus, provenance_guard=_feedback_guard, max_tokens=1024, deadline_s=180.0,
                                  tool_bundles=frozenset({"memory", "identity", "goals", "projects", "email", "rss",
                                                          "camera", "forge", "forge_apps", "self", "attention",
                                                          "social", "shares", "attachments", "imaging", "teams",
                                                          "location", "phone", "trips", "contacts", "agenda",
                                                          "vault", "bastion", "bench", "browser", EXTERNAL}),
                                  core_bundles=REPLY_IN_HAND),
        Kind.INITIATIVE: EpisodePolicy(kind=Kind.INITIATIVE, role=Role.INITIATIVE, priority=1, lane="conversation",
                                       brief=initiative_brief, guard=initiative_guard, focus=focus, review=review_initiative,
                                       provenance_guard=_initiative_sources,
                                       max_tokens=600, deadline_s=180.0,
                                       tool_bundles=frozenset({"memory", "identity", "rss", "forge_apps", "self",
                                                               "attention", "social", "shares", "attachments",
                                                               "imaging", "agenda", "location", "browser", EXTERNAL}),
                                       core_bundles=INITIATIVE_IN_HAND),
        # un pas de travail : sa voix (compacte), pour elle seule — ni fil, ni livraison ; le verdict fait l'affect
        Kind.STEP: EpisodePolicy(kind=Kind.STEP, role=Role.STEP, priority=2, lane="background",
                                 persona_depth="compact", visible=False, delivered=False, brief=step_brief,
                                 max_tool_turns=12, max_tokens=2048, deadline_s=300.0,
                                 tool_bundles=frozenset({"goals", "memory", "attachments", "projects", "email",
                                                         "rss", "camera", "forge", "forge_apps", EXTERNAL}),
                                 core_bundles=STEP_IN_HAND),
        # une exécution sur un projet, dans son mode à elle : sa voix (compacte), son humeur, ses avis — pour
        # elle seule, ni fil ni livraison ; ses outils, ceux du projet (``bundles`` du candidat). Le budget d'une
        # séance de travail, celui du mode pro (ADR 0145) : une app s'écrit, s'essaie et se corrige dans une exécution
        Kind.WORK: EpisodePolicy(kind=Kind.WORK, role=Role.PROJECT, priority=2, lane="background",
                                 persona_depth="compact", visible=False, delivered=False, brief=or_wake(work_brief),
                                 max_tool_turns=WORK_TURNS, max_tokens=8192, deadline_s=WORK_DEADLINE_S,
                                 outside_chars=WORK_OUTSIDE_CHARS, outside_calls=WORK_TURNS,
                                 tool_bundles=PROJECT_TOOLS, core_bundles=PROJECT_IN_HAND),
        # une exécution impersonnelle : aucune persona, aucune section affective
        Kind.JOB: EpisodePolicy(kind=Kind.JOB, role=Role.JOB, voice=False, priority=2, lane="background",
                                visible=False, delivered=False, brief=or_wake(job_brief), max_tool_turns=WORK_TURNS,
                                max_tokens=8192, deadline_s=WORK_DEADLINE_S, outside_chars=WORK_OUTSIDE_CHARS,
                                outside_calls=WORK_TURNS, tool_bundles=PROJECT_TOOLS | REVIEW_TOOLS,
                                core_bundles=PROJECT_IN_HAND | REVIEW_TOOLS,
                                muted_tags=frozenset({Tag.AFFECTIVE, Tag.INNER})),
        # un réveil par API sans projet (ADR 0068) : ce qu'un appel lui demande, avec les outils du réveil — dans son
        # mode à elle (sa voix compacte, comme un projet), ou impersonnel ; pour elle seule, ni fil ni livraison
        Kind.WAKE: EpisodePolicy(kind=Kind.WAKE, role=Role.PROJECT, priority=2, lane="background",
                                 persona_depth="compact", visible=False, delivered=False, brief=wake_brief,
                                 max_tool_turns=16, max_tokens=4096, deadline_s=600.0, tool_bundles=WAKE_TOOLS,
                                 core_bundles=WAKE_IN_HAND),
        Kind.WAKE_JOB: EpisodePolicy(kind=Kind.WAKE_JOB, role=Role.JOB, voice=False, priority=2, lane="background",
                                     visible=False, delivered=False, brief=wake_brief, max_tool_turns=16,
                                     max_tokens=4096, deadline_s=600.0, tool_bundles=WAKE_TOOLS,
                                     core_bundles=WAKE_IN_HAND, muted_tags=frozenset({Tag.AFFECTIVE, Tag.INNER})),
        # une tâche qu'une faculté lui confie (préparer un brouillon de réponse) : sa voix, pour elle seule ; ses
        # outils sont ceux que le candidat choisit parmi ceux-ci (une réponse Teams n'a sa mémoire que si on le permet)
        Kind.TASK: EpisodePolicy(kind=Kind.TASK, role=Role.STEP, priority=2, lane="background",
                                 persona_depth="compact", visible=False, delivered=False, brief=task_brief,
                                 max_tool_turns=6, max_tokens=2048, deadline_s=240.0,
                                 tool_bundles=frozenset({"email", "memory", "identity", "teams", "forge_signals",
                                                         "forge_apps", "agenda", EXTERNAL})),
        # une pensée à voix haute : sa voix brève, pas dans le fil, à l'écran seulement
        Kind.MURMUR: EpisodePolicy(kind=Kind.MURMUR, role=Role.MURMUR, priority=1, lane="conversation",
                                   persona_depth="compact", visible=False, max_tokens=80, deadline_s=60.0,
                                   max_paragraphs=1),
    }


def modes() -> dict[str, EpisodeMode]:
    """Les façons de répondre qu'un message peut demander. Le mode pro (ADR 0116) : un travail que son opératrice lui
    demande dans le chat, comme dans Claude Code — son rôle de modèle à lui (``pro``, qui retombe sur la réponse), une
    persona sans voix de chat ni tempérament, ses sections affectives et intérieures coupées avec sa consigne de
    style et « TA RÉPONSE », ni seconde passe ; d'écrire long, en Markdown ; ses outils montrés en direct. Sans
    limite (ADR 0336) : ni plafond de tours, ni plafond d'appels par outil — le message suivant ou le bouton d'arrêt
    l'arrêtent, et une borne de deux heures ; sa voie à elle ; l'atelier admis, qui n'a prise que dans un fil où elle
    travaille sur un projet (``faculties/projects/strands.py``)."""
    return {
        # un service branché (un dépôt, des fichiers) rend des fichiers entiers qu'elle récrit ensuite : la borne
        # ordinaire (24 000 caractères) en cacherait la fin ; éprouver une API, c'est appeler le même outil avec
        # chaque filtre : le plafond de son service (3 par défaut) l'arrêtait au quatrième
        PRO: EpisodeMode(kinds=frozenset({Kind.REPLY}), role=Role.PRO, persona_depth=PRO, unbounded=True,
                         max_tokens=8192, deadline_s=PRO_DEADLINE_S, outside_chars=120_000, lane="pro",
                         bundles=frozenset({"workshop"}),
                         muted_tags=frozenset({Tag.AFFECTIVE, Tag.INNER, Tag.CHAT}),
                         polished=False, live=True, markdown=True, instruction=pro_style),
        # la relecture indépendante (ADR 0276) : demandée par son candidat, jamais par un message — une exécution
        # impersonnelle sous son rôle de modèle à elle (``review``, qui retombe sur celui des exécutions
        # impersonnelles), avec un budget plus court
        REVIEW: EpisodeMode(kinds=frozenset({Kind.JOB}), role=Role.REVIEW, max_tool_turns=REVIEW_TURNS,
                            deadline_s=REVIEW_DEADLINE_S, polished=False),
    }


def arbitration() -> ArbitrationPolicy:
    """Seuils en log-odds, taux maximaux par seconde. Une raison forte (saluer
    quelqu'un qui arrive) se déclenche en secondes ; le fond (une présence
    sans raison) presque jamais ; une humeur qui déborde, en minutes. Un pas de
    travail, en quelques minutes quand l'envie est là ; rarement quand elle
    s'use. Un réveil par API, en quelques secondes : quelqu'un l'attend. Ce qu'on lui demande et qu'on attend
    (« Préremplir avec Mika », une ligne attendue : ADR 0306), en une seconde environ, quelle qu'en soit la sorte."""
    return ArbitrationPolicy(
        thresholds={Kind.INITIATIVE: 9.0, Kind.STEP: 8.0, Kind.TASK: 8.0, Kind.WORK: 8.0, Kind.JOB: 8.0,
                    Kind.WAKE: 8.0, Kind.WAKE_JOB: 8.0},
        max_rates={Kind.INITIATIVE: 0.1, Kind.STEP: 1 / 120, Kind.TASK: 1 / 300, Kind.WORK: 1 / 120,
                   Kind.JOB: 1 / 120, Kind.WAKE: 0.1, Kind.WAKE_JOB: 0.1},
        aging_per_hour={Kind.INITIATIVE: 0.0, Kind.STEP: 0.0, Kind.TASK: 0.0, Kind.WORK: 0.0, Kind.JOB: 0.0,
                        Kind.WAKE: 0.0, Kind.WAKE_JOB: 0.0},
        awaited_rate=1.0,
        focus={Kind.INITIATIVE: agency_c.FOCUS},
        carriers={Kind.INITIATIVE: agency_c.CARRIERS},
    )


def reply_scope(frame: Frame, req: Any, audience: Audience | None = None) -> EpisodeScope:
    """Ce qu'une réponse tient en plus de sa politique (``pipeline.ScopeOf``) : l'atelier du projet de son fil pro
    (ADR 0336), et les outils du bastion dans le fil d'une machine (ADR 0343)."""
    held = (strand_scope(frame, req, audience), terminal_scope(frame, req, audience))
    return EpisodeScope(in_hand=frozenset().union(*(h.in_hand for h in held)))


def deps(**kw: Any) -> KernelDeps:
    """Les dépendances du noyau pour cette composition ; horloge, magasin,
    identifiants et passerelle sont fournis par l'appelant (serveur ou
    simulateur)."""
    base: dict[str, Any] = {
        "faculties": faculties(),
        "reading": READING,
        "policies": policies(),
        "arbitration": arbitration(),
        "persona": persona_for,
        "audience_of": audience_for,
        "parsers": [parse_reply],
        # la seconde passe, l'autrice : seulement si l'opératrice donne un modèle au rôle « polish » ; sur ses
        # réponses et ses initiatives, pour qu'un message qu'elle lance sonne comme ses réponses (ADR 0115)
        "polishers": [polish_reply],
        "polished": sorted(CONVERSATIONAL),
        # ses brouillons d'outils (un courriel, un message Teams, un SMS) récrits par l'autrice de leur flux (ADR 0124)
        "draft_polishers": [polish_draft],
        # ce qui décrit la forme de sa réponse (une question, le passage faux) suit le message que l'autrice envoie
        "reannotators": [reannotate_reply],
        "modes": modes(),
        # l'effort de réflexion que la personne a forcé dans sa conversation ou son fil de travail (ADR 0287)
        "effort": asked_effort,
        # ce qu'une réponse tient en plus de sa politique : l'atelier du projet de son fil pro (ADR 0336), les outils
        # du bastion dans le fil d'une machine (ADR 0343)
        "scope": reply_scope,
        "reply_kind": Kind.REPLY,
        "reply_wait": _reply_wait,
        "feels_gesture": _feels_gesture,
        "answers_gesture": _answers_gesture,
        "lanes": LANES,
    }
    base.update(kw)
    return KernelDeps(**base)


async def configure(kernel: Kernel, doc: self_c.PersonaDoc, overrides: Mapping[str, Mapping[str, Any]] | None = None,
                    inputs: Mapping[str, Mapping[str, Any]] | None = None) -> bool:
    """Journalise la persona si elle a changé, puis les paramètres (fuseau, et
    ceux de chaque faculté : défaut ← tempérament ← réglages ← surcharges,
    ``runtime/params.py``). Une surcharge refusée est ignorée et signalée, jamais
    fatale. Rend ``True`` si quelque chose a été ajouté."""
    changed = False
    state = kernel.mind.root.slices["self"]
    if state.revisions == 0 or state.persona != doc:
        await kernel.mind.append([self_c.PERSONA_REVISED.draft(persona=doc)], emitter="self",
                                 correlation="persona", origin=Origin.GENESIS)
        changed = True
    # le fuseau de sa persona est un réglage du noyau (jamais une surcharge qu'un plan effacerait)
    given = {k: dict(v) for k, v in (inputs or {}).items()}
    given["kernel"] = {**given.get("kernel", {}), "tz": doc.timezone}
    inputs = given
    faculties = list(kernel.registry.faculties.values())
    planned = params.plan(faculties, doc.temperament, overrides, inputs)
    for owner, p in planned.items():
        if p.refused:
            log.warning("surcharges de %s ignorées : %s", owner, dict(p.refused))
    for owner, value in params.to_journal(kernel, planned, overrides, inputs):
        changed |= await kernel.set_params(owner, value)
    return changed


def for_simulation(persona: self_c.PersonaDoc | None = None) -> Composition:
    """La même racine, pour le simulateur (qui ne connaît aucune faculté)."""

    return Composition(deps=deps, configure=configure, persona=persona or load(PERSONA),
                       voice_roles=frozenset(str(r) for r in VOICE_ROLES))
