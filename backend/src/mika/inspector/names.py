"""Le nom affiché de tout ce que la console montre — à un seul endroit.

Une adresse devient le nom de la personne qui parle derrière (« Adrien »),
une sorte d'épisode un mot (« réponse »), un rôle, un processus, une voie, un
type d'événement, son origine et ses champs de contenu, un effet de la file de sortie, une raison de
l'arbitre, un veto, une section du prompt, un enrichisseur, un port qu'un outil
attend : une phrase française. Les clés techniques (``user_1``, ``memory.consolidate``,
``woken_at_night``) ne paraissent que dans le détail ou au survol.

Ce que déclarent les facultés est nommé par la composition (``Labels``,
``app/console.py``) ; ce qui appartient au noyau et au runtime (sortes,
voies, rôles, événements du noyau) est nommé ici. L'issue d'un épisode se dit
à l'étage du vocabulaire (``vocab/episodes.py``, ``outcome_words``) : les
onglets d'un but ou d'un projet, que les facultés dessinent, la disent avec
les mêmes mots que la page Épisodes. Une clé sans libellé reste lisible sous
une forme générique, jamais un trou.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple

from mika.adapters.llm.config import ROLE_LABELS
from mika.contracts import identity as identity_c
from mika.inspector.catalog import Labels
from mika.kernel.events import Origin
from mika.kernel.faculty import NIGHT_LANE
from mika.kernel.inspect import Cell, Ref, Text
from mika.ports.errors import describe_error
from mika.runtime import operations as ops
from mika.runtime.boundary import Failed, call
from mika.vocab.episodes import GOAL_PREFIX, PROJECT_PREFIX, TASK_PREFIX, Kind, goal_of, project_of, task_of
from mika.vocab.people import is_known_only, known_label, named_label

#: les sortes d'épisodes, au singulier (« une réponse »)
KINDS: dict[str, str] = {
    Kind.REPLY: "réponse", Kind.INITIATIVE: "initiative", Kind.STEP: "séance de travail", Kind.MURMUR: "murmure",
    Kind.TASK: "tâche silencieuse", Kind.WORK: "travail sur un projet", Kind.JOB: "exécution impersonnelle",
    Kind.WAKE: "réveil extérieur", Kind.WAKE_JOB: "réveil extérieur impersonnel",
}
#: les voies d'exécution
LANES: dict[str, str] = {"conversation": "conversation", "background": "fond", "night": "nuit"}
#: la voie d'un processus, seulement quand elle dit quelque chose : la nuit, exclusive ; sans voie, rien
#: (le registre refuse toute autre voie de processus)
PROCESS_LANE_LABELS: dict[str, str] = {"": "", NIGHT_LANE: "nuit (une à la fois)"}
#: les événements du noyau et du runtime (ceux des facultés : ``Labels.events``)
EVENTS: dict[str, str] = {
    "kernel.boot": "Démarrage", "kernel.stopped": "Arrêt", "kernel.lease_acquired": "Bail pris", "kernel.lease_released": "Bail rendu",
    "kernel.params_changed": "Paramètres journalisés", "kernel.selected": "Choix de l'arbitre",
    "kernel.subject_forgotten": "Associations d'une personne oubliées",
    "perception.received": "Message ou signal reçu", "perception.gesture": "Caresse sur sa tête",
    "episode.started": "Début d'épisode",
    "episode.utterance": "Parole", "episode.ended": "Fin d'épisode", "effect.proposed": "Demande pour sortir",
    "effect.resolved": "Décision d'un opérateur", "effect.executed": "Effet exécuté",
    "runtime.operated": "Geste audité", "runtime.process_failed": "Échec d'un processus",
}
#: d'où vient un événement du journal (``kernel.events.Origin``) ; d'où vient un geste d'opérateur se dit à part
#: (``ORIGINS``)
EVENT_ORIGINS: dict[str, str] = {
    Origin.EXTERNAL: "de l'extérieur", Origin.PROCESS: "un processus", Origin.TOOL: "un outil",
    Origin.KERNEL: "le noyau", Origin.GENESIS: "la genèse",
}
#: les champs de contenu d'un événement (``EventType.content_fields``), tels que la page d'un événement les titre ;
#: un champ sans libellé garde son nom
CONTENT_FIELDS: dict[str, str] = {
    "past": "avant", "present": "plus récemment", "influence": "ce qui a pu compter",
    "wish": "ce qu’elle souhaite préserver",
    "affinity": "ce qui semble lui plaire dans sa façon de créer",
    "style": "un geste qu’elle reconnaît dans ses créations",
    "question": "la question", "hypothesis": "l'hypothèse", "preference": "la préférence",
    "reflection": "sa réflexion", "hope": "son attente", "lesson": "ce qu'elle en retire",
    "trial": "ce qu'elle aimerait essayer",
    "aim": "son aspiration",
    "sketch": "son ébauche privée",
    "first": "sa première variante",
    "second": "sa seconde variante",
    "first_program": "le programme de sa première variante",
    "second_program": "le programme de sa seconde variante",
    "expectation": "son attente avant la relecture",
    "objective": "sa proposition de projet local",
    "finding": "son impression provisoire",
    "assessment": "ce qui motive son choix après l’essai",
    "observation": "son constat sur les pièces relues", "limitation": "ce qui reste en suspens",
    "support": "ce qui lui permet de reprendre ou de relier des pistes",
    "opening": "ce qu’elle envisagerait de partager",
    "feeling": "ce qui l’attire et la retient",
    "text": "le texte", "summary": "le résumé", "title": "le titre", "note": "la note", "name": "le nom",
    "instruction": "la consigne", "instructions": "les consignes", "description": "la description",
    "details": "les précisions", "detail": "le détail", "result": "le résultat", "label": "le libellé",
    "reason": "la raison", "why": "pourquoi", "excerpt": "l'extrait", "done_when": "fini quand",
    "link": "la référence", "source": "l’adresse d’origine", "brief": "la consigne de qui a validé son plan",
    "word": "le mot sur ce qui a changé", "tool": "le nom du jeton de l'outil",
    "routine": "ce que chaque passage doit faire", "command": "la commande qui le vérifie",
    "how": "comment c'est rempli", "proof": "la preuve", "said": "ce que l'hôte en dit",
    "findings": "les constats d'une relecture",
    "words": "les mots", "coords": "les coordonnées", "kind": "la sorte", "seen": "ce qui a été vu",
    "veiled": "sans qu'on reconnaisse personne", "gist": "l'essentiel", "tell": "ce qu'elle en dira",
    "keep": "ce qu'elle en garde", "shareable": "ce qu'elle en raconterait", "prompt": "la demande d'image",
    "caption": "la légende", "path": "le chemin", "tone": "le ton", "interests": "les centres d'intérêt",
    "sensitive": "les sujets délicats", "recurring": "ce qui revient", "thought": "son impression sur leur lien",
    "request": "la demande", "need": "le besoin", "options": "les options",
    "context": "le contexte", "choice": "le choix", "plan": "le plan", "questions": "les questions",
    "comment": "le commentaire", "sender_name": "le nom de l'expéditeur", "body": "le message",
    "query": "la recherche", "found": "ce qui a été trouvé", "places": "les lieux", "line": "le tracé",
}
#: la famille d'un effet de la file de sortie sans libellé (``Labels.effects``) : Système › File de sortie le range avec
#: le reste
OTHER_EFFECTS = "autre"


class EffectWords(NamedTuple):
    """Un effet de la file de sortie en mots (``Names.effect``) : sa famille, son nom, ce que c'est."""

    family: str
    name: str
    what: str


#: les processus du noyau, sans faculté (ceux des facultés : ``Labels.processes``)
PROCESSES: dict[str, str] = {"arbitre": "Décider d'agir (l'arbitre)", "séries": "Relever les courbes de sa journée"}
#: issues d'un geste audité (``runtime.operated``)
OPERATED: dict[str, tuple[str, str]] = {"done": ("faite", "ok"), "refused": ("refusée", "warn"),
                                        "superseded": ("la situation avait changé", "warn"),
                                        "failed": ("échouée", "danger")}
#: d'où vient un geste audité (``runtime.operations.origin``)
ORIGINS: dict[str, str] = {ops.CONSOLE: "la console", ops.SPACE: "son espace", ops.CLI: "la ligne de commande"}
#: ce que la console, l'espace d'une personne (``app/me/``) et la ligne de commande auditent eux-mêmes
#: (``operations.audit``), par leur clé ; une action déclarée garde son titre (``ActionSpec.title``), et d'où vient le
#: geste se dit à part (``ORIGINS``)
GESTURES: dict[str, str] = {
    "console.comptes.creer": "Compte créé", "console.comptes.modifier": "Compte modifié",
    "console.comptes.revoquer_jeton": "Application révoquée", "console.comptes.jeton": "Jeton créé",
    "console.comptes.sessions": "Sessions fermées",
    "console.canaux.regler": "Tableau d'un canal réglé", "console.outils.familles": "Familles d'outils réglées",
    "console.outils.place": "Place d'un outil réglée",
    "console.droits.partage_retire": "Partage retiré", "console.droits.agenda": "Tableau de droits d'un agenda réglé",
    "console.droits.coffre": "Tableau de droits d'une catégorie ou d'une entrée du coffre réglé",
    "console.droits.serveurs": "Tableau de droits d'une machine réglé",
    "console.mcp.jeton": "Jeton de la console en MCP renouvelé", "console.mcp.fermer": "Console en MCP fermée",
    "console.mcp.reseau.ouvrir": "Console en MCP ouverte au réseau",
    "console.mcp.reseau.fermer": "Console en MCP réservée à cette machine",
    "console.mcp.servir": "Ce que sert la console en MCP réglé",
    "console.mcp.pret.declarer": "Point de prêt déclaré", "console.mcp.pret.regler": "Point de prêt réglé",
    "console.mcp.pret.jeton": "Jeton d'un point de prêt renouvelé", "console.mcp.pret.retirer": "Point de prêt retiré",
    "console.sorties.relancer": "Effet relancé", "console.sorties.vu": "Effet marqué comme vu",
    "console.systeme.reconstruire": "Tranche reconstruite", "console.systeme.reessayer": "Processus relancé",
    "console.rejouer": "Rejoué avec un autre modèle",
    "console.relais.creer": "Relais déclaré", "console.relais.zip": "Nouveau zip d'un relais, clé neuve",
    "cli.secrets.lever": "Secrets levés",
    "cli.relais.creer": "Relais déclaré", "cli.relais.cle": "Clé d'un relais changée",
    "cli.relais.retirer": "Relais retiré", "cli.relais.attacher": "Machine jointe par un relais",
    "cli.relais.detacher": "Machine plus jointe par un relais",
    "moi.nom": "Nom changé", "moi.mot_de_passe": "Mot de passe changé",
    "moi.boite": "Boîte branchée ou réglée", "moi.boite_retiree": "Boîte retirée",
    "moi.compte_teams": "Compte Teams branché ou réglé", "moi.compte_teams_retire": "Compte Teams retiré",
    "moi.partage": "Partage modifié", "moi.service_branche": "Service branché", "moi.service": "Service réglé",
    "moi.service_outils": "Outils d'un service réglés", "moi.service_retire": "Service retiré",
    "moi.telephone_revoque": "Téléphone révoqué",
    "moi.agenda_compte": "Compte d'agenda branché ou réglé", "moi.agenda_compte_retire": "Compte d'agenda retiré",
    "moi.agenda_connexion": "Compte d'agenda connecté", "moi.agenda_deconnexion": "Compte d'agenda déconnecté",
    "moi.agenda_reglage": "Agenda réglé", "moi.agenda_droits": "Tableau de droits d'un agenda réglé",
    "moi.projet_accord": "Accord donné ou refusé sur un projet",
    "moi.serveur_accord": "Accord donné ou refusé sur un serveur",
    "moi.serveur_procedure": "Procédure lancée sur un serveur",
    "moi.serveur_procedure_ecrite": "Procédure d'un serveur écrite, modifiée ou supprimée",
    "moi.serveur_machine": "Serveur déclaré, modifié ou supprimé", "moi.serveur_niveau": "Niveau d'un serveur réglé",
    "moi.serveur_compte": "Compte d'un serveur ajouté, modifié ou retiré",
    "moi.serveur_cle_hote": "Clé d'hôte d'un serveur confirmée ou oubliée",
    "moi.serveur_sensibles": "Commandes sensibles d'un serveur réglées",
    "moi.serveur_partage": "Partage d'un serveur modifié", "moi.serveur_session": "Session d'un serveur fermée",
    "moi.navigateur_cle": "Clé du navigateur créée", "moi.navigateur_cle_retiree": "Clé du navigateur retirée",
    "moi.navigateur_sites": "Sites du navigateur réglés", "moi.navigateur_main": "Main prise sur le navigateur",
}
#: les familles de gestes que la console et la ligne de commande nomment par une partie de leur clé
#: (« console.reglages.<section> », « console.parametres.<faculté> ») ; l'oubli à part (« …oublier.<sorte> »)
GESTURE_FAMILIES: dict[str, str] = {"reglages": "Réglages", "parametres": "Paramètres", "sorties": "File de sortie"}


def kind(value: str | None) -> str:
    return KINDS.get(str(value or ""), str(value or "épisode").lower())


def role(value: str | None) -> str:
    return ROLE_LABELS.get(str(value or ""), str(value or "—"))


def event_origin(value: str) -> str:
    """D'où vient un événement, en mots (« le noyau ») ; une origine inconnue telle quelle."""
    return EVENT_ORIGINS.get(str(value), str(value))


def content_field(name: str) -> str:
    """Le champ de contenu d'un événement, en mots (« le texte ») ; un champ sans libellé garde son nom."""
    return CONTENT_FIELDS.get(name, name)


def lane(value: str | None) -> str:
    return LANES.get(str(value or ""), str(value or "—"))


def process_lane(value: str) -> str:
    """La voie d'un processus telle que la console la montre : « nuit (une à la fois) », ou rien quand elle
    ne dit rien ; une voie qu'on ne connaît pas se montre telle quelle."""
    return PROCESS_LANE_LABELS.get(value, value)


#: un nom de rôle cité dans un détail technique (« aucun modèle associé au rôle « reply » »)
_ROLE_QUOTED = re.compile(r"rôle « ([a-z_]+) »")


def detail(text: str | None) -> str:
    """Un détail d'issue tel qu'un humain le lit : sans nom de classe Python en tête
    (« UnconfiguredRole: … », « TimeoutError() ») ni nom interne de rôle (« reply » → « répondre »)."""
    return _ROLE_QUOTED.sub(lambda m: f"rôle « {_role_word(m.group(1))} »", describe_error((text or "").strip()))


def _role_word(key: str) -> str:
    """Le rôle en un mot (« répondre », sans la famille entre parenthèses) ; la clé si elle n'en a pas."""
    label = ROLE_LABELS.get(key)
    return label.split(" (")[0] if label else key


def humanize(key: str) -> str:
    """``mail_draft`` → « mail draft » : la forme générique d'une clé sans libellé."""
    return key.replace("_", " ").replace(".", " · ").strip() or key


def unready(port: str) -> str:
    """Pourquoi un outil n'est pas offert quand le port qu'il attend n'est pas prêt, pour un port sans libellé
    (``Labels.needs``) : « « imaging » n'est pas configuré »."""
    return f"« {port} » n'est pas configuré"


class Names:
    """Les noms d'une console : ce qui dépend de son noyau (les personnes, ses facultés)."""

    def __init__(self, kernel: Any, labels: Labels | None = None) -> None:
        self.kernel = kernel
        self.labels = labels or Labels()
        self._frame: tuple[int, Any] | None = None

    # ── le moment ──
    def frame(self) -> Any:
        head = self.kernel.mind.head
        if self._frame is None or self._frame[0] != head:
            self._frame = (head, self.kernel.mind.frame())
        return self._frame[1]

    def _fact(self, key: Any) -> Any:
        """Un fait, ou ``None`` s'il n'existe pas dans cette composition ou si son fournisseur échoue :
        nommer ne casse jamais une page (on ouvre la console quand quelque chose ne va pas)."""
        got = call(self.frame().get, key, label="nom affiché")
        return None if isinstance(got, Failed) else got

    # ── les gens ──
    def person_of(self, handle: str) -> str:
        """La clé de la personne qui parle derrière une adresse (l'adresse elle-même sinon)."""
        got = self._fact(identity_c.PERSON(handle)) if handle else None
        return str(got or handle)

    def name_of(self, handle: str) -> str:
        """Le nom sous lequel elle connaît qui parle derrière cette adresse (vide : inconnu)."""
        if not handle:
            return ""
        person = self.person_of(handle)
        for key in dict.fromkeys((person, handle)):
            view = self._fact(identity_c.IDENTITY(key))
            name = getattr(view, "name", "") if view is not None else ""
            if name:
                return str(name)
        if person.startswith("name:"):
            return named_label(person).title()  # la portée d'une mention n'est pas un nom
        return known_label(person) if is_known_only(person) else ""

    def who(self, target: str | None) -> str:
        """À qui (ou à quoi) s'adresse un épisode, une ligne de l'arbitre : un nom, jamais une clé."""
        if not target or target == "none":
            return "personne en particulier"
        if target == "any":
            return "n'importe qui de présent"
        if target.startswith(GOAL_PREFIX):
            return f"le but n° {goal_of(target) or target[len(GOAL_PREFIX):]}"
        if target.startswith(PROJECT_PREFIX):
            return f"le projet n° {project_of(target) or target[len(PROJECT_PREFIX):]}"
        if target.startswith(TASK_PREFIX):
            got = task_of(target)
            return f"une tâche ({self.faculty(got[0])})" if got else "une tâche"
        return self.name_of(target) or target

    def who_cell(self, target: str | None) -> Cell:
        """``who`` en cellule : un lien vers la fiche (personne, but, projet), la clé au survol."""
        label = self.who(target)
        if not target or target in ("none", "any"):
            return Text(label, "muted")
        if (n := goal_of(target)) is not None:
            return Ref.subject("goal", str(n), label)
        if (n := project_of(target)) is not None:
            return Ref.subject("project", str(n), label)
        if target.startswith(TASK_PREFIX):
            return Text(label, hint=target)
        return Ref.subject("person", self.person_of(target), label)

    def handles_named(self, text: str, search: Callable[[str, str, int], Sequence[Any]] | None = None
                      ) -> tuple[str, ...]:
        """Les adresses de qui l'on désigne par un nom tapé (« Adrien ») ou par une clé exacte
        (« user_1 ») — pour un filtre « vers » ; vide : personne ne correspond."""
        text = text.strip()
        if not text:
            return ()
        found: dict[str, None] = {}
        folded = text.casefold()
        if getattr(self._fact(identity_c.IDENTITY(text)), "known", False):
            found[text] = None
        for h in self._fact(identity_c.HANDLES(text)) or ():  # une clé de personne (le lien depuis sa fiche)
            found[str(h)] = None
        for person in [f.key for f in (search("person", text, 20) if search is not None else ())]:
            name = self.name_of(person)
            if name and folded not in name.casefold() and folded != person.casefold():
                continue
            found[person] = None
            for h in self._fact(identity_c.HANDLES(person)) or ():
                found[str(h)] = None
        return tuple(found)

    # ── ce que déclarent les facultés ──
    def faculty(self, owner: str) -> str:
        return self.labels.faculties.get(owner, owner)

    def bundle(self, key: str) -> str:
        """Une famille d'outils (un lot) : son nom à elle, celui des lots de sa source (« mcp.* »), ou celui de sa
        faculté."""
        if key in self.labels.bundles:
            return self.labels.bundles[key]
        head, dot, rest = key.partition(".")
        pattern = self.labels.bundles.get(f"{head}.*") if dot else None
        return pattern.format(rest) if pattern else self.faculty(key)

    def section(self, key: str) -> str:
        """Une section du prompt : ce qu'elle lui montre."""
        if key in self.labels.sections:
            return self.labels.sections[key]
        spec = next((s for f in self.kernel.registry.faculties.values() for s in f.sections if s.key == key), None)
        title = getattr(spec, "title", None) if spec is not None else None
        if title:
            return title[:1] + title[1:].lower()
        return humanize(key)

    def enricher(self, key: str) -> str:
        """Un enrichisseur : ce qu'il rassemble pour le prompt (« Le fil de la conversation ») ; sans libellé, sa
        faculté et sa clé (« Courrier · mail draft »), d'après le registre."""
        if key in self.labels.enrichers:
            return self.labels.enrichers[key]
        spec = next((s for s in getattr(self.kernel.registry, "enrichers", ()) if s.key == key), None)
        return f"{self.faculty(spec.owner)} · {humanize(key)}" if spec is not None else humanize(key)

    def need(self, port: str) -> tuple[str, str]:
        """Un port qu'un outil attend (``ToolSpec.needs``) et qui n'est pas prêt : (pourquoi l'outil n'est pas offert,
        « aucun fournisseur d'images n'est configuré » ; la clé de la page de réglages où il se règle). Sans libellé,
        « « imaging » n'est pas configuré » et aucune page."""
        return self.labels.needs.get(port) or (unready(port), "")

    def reason(self, owner: str, code: str) -> str:
        """Une raison de l'arbitre (une preuve) : ce qui pousse à agir."""
        return self.labels.reasons.get(code) or f"{self.faculty(owner)} · {humanize(code)}"

    def veto(self, owner: str, code: str) -> str:
        """Un veto : ce qui l'en empêche, en mots."""
        return self.labels.vetoes.get(code) or f"{self.faculty(owner)} · {humanize(code)}"

    def process(self, name: str) -> str:
        if name in self.labels.processes:
            return self.labels.processes[name]
        if name in PROCESSES:
            return PROCESSES[name]
        owner, _, rest = name.partition(".")
        return f"{self.faculty(owner)} · {humanize(rest or name)}"

    def event(self, type_name: str) -> str:
        if type_name in EVENTS:
            return EVENTS[type_name]
        if type_name in self.labels.events:
            return self.labels.events[type_name]
        owner, _, rest = type_name.partition(".")
        return f"{self.faculty(owner)} · {humanize(rest or type_name)}"

    def effect(self, key: str) -> EffectWords:
        """Un effet de la file de sortie (« expression:episode.utterance » : qui le fait partir, et le type de
        l'événement) en mots, que la composition lui donne : sa famille, son nom (« Ses messages »), ce que c'est.
        Sans libellé, le nom de son type (``event``), rangé avec le reste, sa clé pour ce que c'est."""
        if key in self.labels.effects:
            return EffectWords(*self.labels.effects[key])
        owner, _, type_name = key.partition(":")
        return EffectWords(OTHER_EFFECTS, self.event(type_name or owner), key)

    def action(self, key: str) -> str:
        """Le titre d'un geste audité (``runtime.operated``) : celui de l'action déclarée qu'il a faite (« projects.creer »,
        ou précédée d'où il vient : « moi.email.ecrire », « cli.identity.relier »), sinon celui que la console,
        l'espace d'une personne ou la ligne de commande donnent à ce qu'ils font eux-mêmes (``GESTURES``, l'oubli, les
        familles). Une clé inconnue garde sa forme générique, sans son origine (la colonne « depuis » la dit)."""
        spec = self.kernel.registry.actions.get(key)
        if spec is not None:
            return spec.title
        if key in GESTURES:
            return GESTURES[key]
        head, _, rest = key.partition(".")
        if head not in ORIGINS or not rest:
            return humanize(key)
        inner = self.kernel.registry.actions.get(rest)
        if inner is not None:
            return inner.title
        what, _, more = rest.partition(".")
        if what == "oublier":
            kind = self.kernel.registry.subjects.get(more)
            return f"Oublier{' · ' + kind.label.lower() if kind is not None else ''}"
        if what in GESTURE_FAMILIES:
            tail = self.faculty(more) if what == "parametres" else humanize(more)
            return f"{GESTURE_FAMILIES[what]} · {tail}" if more else GESTURE_FAMILIES[what]
        return humanize(rest)

    def capability(self, name: str) -> str:
        spec = getattr(self.kernel.registry, "capabilities", {}).get(name)
        return getattr(spec, "description", "") or humanize(name)

    def capability_phrase(self, name: str) -> str:
        """Ce que fait une capacité, sans la parenthèse de sa description (« Envoyer un mail »)."""
        said = self.capability(name)
        return said.split(" (", 1)[0].rstrip(" .") or said

    def capability_short(self, name: str) -> str:
        """Le nom court d'une capacité (« Commande réseau »), que la composition lui donne ; sans lui, sa phrase."""
        return self.labels.capabilities.get(name) or self.capability_phrase(name)

    def resource(self, res: str) -> str:
        """Une ressource réservée par un bail : « la parole avec Adrien », « l'atelier du but n° 3 »."""
        head, _, rest = res.partition(":")
        if head == "floor":
            return f"la parole avec {self.who(rest)}"
        if head == "workshop":
            if rest.startswith("projet-"):
                return f"l'atelier du projet n° {rest[7:]}"
            return f"l'atelier du but n° {rest}"
        return res

    def arbiter_row(self, kind_: str, target: str) -> str:
        """Une ligne de la table de l'arbitre : « initiative envers Adrien »."""
        return f"{kind(kind_)} envers {self.who(target)}" if target not in ("", "none") else kind(kind_)
