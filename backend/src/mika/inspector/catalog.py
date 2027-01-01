"""La carte de la console : groupes, destinations, onglets.

La composition (``app/console.py``) déclare la navigation ; les facultés
déclarent leurs vues avec une ``section`` (la clé d'une destination) ; la
console fournit ses propres onglets (``builtin``). ``check`` vérifie au
démarrage que tout se tient : aucune vue vers une section inconnue, aucun
onglet en double, aucune destination vide.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from mika.kernel.registry import CompositionError

#: ce que rend le badge d'un onglet de la console : un nombre, ou (nombre, indice)
Badged = int | tuple[int, str]


@dataclass(frozen=True, slots=True)
class Destination:
    key: str
    label: str
    description: str = ""
    #: les onglets fournis par la console, dans l'ordre (``"decisions.maintenant"``)
    builtin: tuple[str, ...] = ()
    #: ``tabs`` (des onglets) | ``menu`` (des pages rangées par rubrique, où mène le menu de gauche : la page porte
    #: le titre de la sous-page, et ses pages liées en onglets)
    layout: str = "tabs"
    #: prend aussi tous les onglets de la console dont la clé commence par « <clé>. »
    #: (rangés par ``Builtin.order``) : des pages connues seulement au démarrage
    dynamic: bool = False
    #: l'ordre des onglets (leurs noms courts) ; les autres suivent dans l'ordre déclaré
    order: tuple[str, ...] = ()
    #: les types d'objets dont la fiche « habite » ici (le menu s'y allume, le fil d'Ariane y mène)
    subjects: tuple[str, ...] = ()
    #: contexte commun conservé lorsqu'on change d'onglet (ex. le compte courrier)
    context: tuple[str, ...] = ()
    automatic_actions: bool = True
    #: des onglets rangés derrière le bouton en haut à droite de la page plutôt que dans sa barre d'onglets (ses
    #: paramètres : Courrier › Paramètres, ADR 0173)
    gear: tuple[str, ...] = ()
    #: le titre d'un premier onglet : la page à l'adresse même de la destination, dessinée à part (Personnes : ses
    #: cartes) ; les onglets des facultés le suivent et y ramènent (ADR 0176)
    lead: str = ""


@dataclass(frozen=True, slots=True)
class NavGroup:
    label: str
    items: tuple[Destination, ...]


@dataclass(frozen=True, slots=True)
class MenuLink:
    """Une entrée visible, vers une page existante (chemin relatif à /admin/)."""

    label: str
    target: str
    also: tuple[str, ...] = ()
    #: ce qu'on y trouve, en quelques mots, sous le lien dans le menu de sa rubrique (ADR 0176)
    hint: str = ""
    #: la colonne où il se range, dans une rubrique dont les pages se lisent en colonnes (Système, ADR 0202) : les
    #: liens qui se suivent sous un même nom y sont les pages de la colonne, et le fil d'Ariane dit ce nom
    column: str = ""


@dataclass(frozen=True, slots=True)
class MenuGroup:
    label: str
    icon: str
    items: tuple[MenuLink, ...]
    #: la rubrique porte son nom, lu dans sa persona au rendu (ADR 0070) ; ``label`` n'en est que le repli
    her: bool = False
    #: son nom dans la barre du haut, quand ``label`` y serait trop long (ADR 0176)
    short: str = ""
    #: la question de l'opératrice à laquelle la rubrique répond, en tête de son menu
    question: str = ""
    #: ses colonnes, quand ses liens en ont (``MenuLink.column``) : leur nom et ce qu'on y trouve (ADR 0202)
    columns: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Builtin:
    """Un onglet fourni par la console : ``fn(ui, request) -> blocs`` (ou une réponse)."""

    key: str
    title: str
    fn: Callable[..., Awaitable[Any]]
    #: ce qui demande une action : ``fn(ui) -> int``, ou ``(n, indice)`` comme le badge d'une vue
    #: (« 2 processus en échec : sommeil, courrier ») ; lu par ``badge_of``
    badge: Callable[..., Badged] | None = None
    #: la rubrique du sous-menu (destinations ``menu``)
    group: str = ""
    order: int = 100
    #: ce que montre la page, sous son titre
    description: str = ""

    @property
    def slug(self) -> str:
        return self.key.split(".", 1)[1] if "." in self.key else self.key

    def badge_of(self, ui: Any) -> tuple[int, str]:
        """Son badge, toujours en couple (n, indice) : 0 sans badge ; un indice vide quand il ne rend qu'un nombre."""
        if self.badge is None:
            return 0, ""
        got = self.badge(ui)
        if isinstance(got, tuple):
            return int(got[0] or 0), str(got[1] or "")
        return int(got or 0), ""


@dataclass(frozen=True, slots=True)
class Command:
    """Un bouton d'une section de réglages (« un jeton neuf ») : ``run() -> (ton, message)`` ; le message peut
    montrer une valeur une seule fois. Qui l'a pressé, la console l'audite (``console.reglages.<section>.<clé>``)."""

    key: str
    title: str
    run: Callable[[], Awaitable[tuple[str, str]]]
    confirm: str = ""
    danger: bool = False


@dataclass(frozen=True, slots=True)
class SettingsPage:
    """Une sous-page de la configuration : un seul sujet, jamais toute une section.

    ``fields`` : les chemins montrés (vide : toute la section) ; une liste
    d'enregistrements (``records``) parmi eux s'affiche en table, chaque entrée sur
    sa propre page. ``commands``, ``blocks`` et ``yaml`` disent si la page porte les
    boutons, les blocs d'explication et l'import YAML de sa section."""

    key: str
    title: str
    fields: tuple[str, ...] = ()
    description: str = ""
    order: int = 100
    commands: bool = False
    blocks: bool = False
    yaml: bool = False
    facts: bool = True
    #: la page n'a pas de formulaire (seulement l'import YAML, des commandes, des blocs)
    form: bool = True
    #: des blocs propres à cette page (un historique, une table de résolution)
    extra: Callable[[], Sequence[Any]] | None = None
    #: « destination/onglet » : la page vit là où l'on se sert de ce qu'elle règle (Courrier › Paramètres, ADR
    #: 0173), pas sous Réglages ; ses liens et ses retours y mènent (elle s'enregistre toujours sous Réglages)
    home: str = ""
    #: le propriétaire dont les paramètres internes se règlent aussi sur cette page (tous ses groupes)
    params: str = ""
    #: son propre gabarit (sous ``templates/``) et ses feuilles, à la place de ``handmade/reglages/page.html``
    template: str = ""
    styles: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SettingsSection:
    """Une section de réglages d'exploitation, décrite par un modèle pydantic
    (``kernel/forms.py`` en tire le formulaire : groupes, bloc « avancé » replié,
    secrets jamais réaffichés, enregistrements, correspondances).

    ``load()`` rend la valeur actuelle ; ``save(valeur)`` l'enregistre et rend les
    problèmes (rien n'est gardé s'il y en a ; qui l'a fait, c'est l'audit de la page
    qui l'appelle) ; ``loaders`` chargent des choix à la demande (``fn(valeurs) -> [(valeur, libellé)]``, qui lève
    ``ValueError`` avec un message) ; ``commands`` sont des boutons ;
    ``facts()`` et ``blocks()`` ajoutent ce qu'il faut savoir (l'état du robot, ce
    que pilote chaque curseur) ; ``preview(ui, valeur)`` rend ce que changerait une
    valeur tapée, sans l'enregistrer (un bouton « Voir l'effet »). Plusieurs
    sections peuvent partager un onglet."""

    key: str
    label: str
    tab: str
    model: type[Any] | None = None
    load: Callable[[], Any] = lambda: None
    save: Callable[[Any], Awaitable[list[str]]] | None = None
    description: str = ""
    order: int = 100
    loaders: Mapping[str, Callable[[Mapping[str, Any]], Awaitable[list[tuple[str, str]]]]] = \
        field(default_factory=dict)
    #: les chargeurs qui reçoivent aussi le nom de l'entrée (sous ``_cle`` ; vide pour une entrée neuve) : ce qu'ils
    #: lisent dépend de l'entrée enregistrée (les dossiers d'une boîte, sur son serveur, avec sa connexion)
    named_loaders: tuple[str, ...] = ()
    #: La destination de la clé d'API, vérifiée aussi avant de charger une liste avec une clé en réserve.
    key_scope: Callable[[Mapping[str, Any]], tuple[str, str]] | None = None
    commands: tuple[Command, ...] = ()
    facts: Callable[[], Sequence[tuple[str, str]]] | None = None
    blocks: Callable[[], Sequence[Any]] | None = None
    #: l'état de la section en JSON, pour le script d'une de ses pages (``GET /reglages/<page>/etat`` : la modale qui
    #: suit l'écriture de son caractère, ADR 0139)
    probe: Callable[[], Mapping[str, Any]] | None = None
    #: les chemins que ce formulaire ne montre pas (une autre section les règle)
    exclude: tuple[str, ...] = ()
    #: propose aussi d'importer / exporter le tout en YAML (sans secret)
    yaml: bool = False
    #: ses sous-pages (vide : une seule page, la section entière)
    pages: tuple[SettingsPage, ...] = ()
    #: des choix connus au rendu pour un champ texte (chemin → ``fn() -> [(valeur, libellé)]``) :
    #: il devient un sélecteur (les fuseaux horaires) — et ils sont appliqués à l'écriture, import
    #: YAML compris (une valeur hors liste est refusée, sauf celle déjà en place)
    choices: Mapping[str, Callable[[], Sequence[tuple[str, str]]]] = field(default_factory=dict)
    #: les clés d'une correspondance connues au rendu (chemin → ``fn() -> [(clé, libellé)]``) : une ligne par clé,
    #: quand elles dépendent d'autres réglages (les flux de ses autrices : une par boîte mail)
    keys: Mapping[str, Callable[[], Sequence[tuple[str, str]]]] = field(default_factory=dict)
    #: les listes dont le nom d'une entrée ne change plus une fois créée (ailleurs, des données le
    #: portent : les mails rangés d'une boîte) — renommer est refusé, en le disant
    fixed_names: tuple[str, ...] = ()
    #: la carte d'une entrée de liste, dite en mots plutôt qu'en champs bruts (chemin de la liste →
    #: ``fn(clé, entrée) -> {tags, lead, lead_label, facts, activity, activity_tone}``,
    #: ``handmade/reglages/enregistrements.html``) ; une description en panne retombe sur ses champs
    describe: Mapping[str, Callable[[str, Any], Mapping[str, Any]]] = field(default_factory=dict)
    #: des correspondances de mêmes clés rangées dans la table d'une autre (chemin de la correspondance décrite → les
    #: chemins posés à côté de son choix) : une colonne de plus par correspondance, pas une seconde table (l'effort
    #: d'un rôle à côté de son fournisseur, ADR 0285). Sans table (``describe``) ou sur une autre page, elles
    #: gardent leur place
    beside: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    #: d'autres valeurs que celles en place, proposées par l'adresse (``fn(paramètres) -> valeur | None`` : un profil
    #: de tempérament, ``?profil=…``) : le formulaire s'ouvre sur elles, rien n'est enregistré
    prefill: Callable[[Mapping[str, str]], Any] | None = None
    #: un dessin de la composition (ADR 0121), au-dessus du formulaire : ``fn(paramètres) -> HTML`` (déjà échappé)
    head: Callable[[Mapping[str, str]], Any] | None = None
    #: ce dessin se pose à côté du formulaire, dans une colonne à droite, plutôt qu'au-dessus (ADR 0176 : le tempérament,
    #: ses curseurs d'un coup à gauche, son caractère et sa forme à droite)
    aside: bool = False
    #: « Voir l'effet » : ``preview(ui, valeur validée)`` → des blocs, rien d'écrit (absent : pas de bouton)
    preview: Callable[[Any, Any], Sequence[Any]] | None = None
    #: juste avant ``save`` : ``adjust(valeur validée)`` → (valeur à enregistrer, notes) — ce qui se lit ailleurs pour
    #: la compléter (la fenêtre d'un modèle, chez son fournisseur : ADR 0136) ; les notes suivent le message de la page
    adjust: Callable[[Any], Awaitable[tuple[Any, list[str]]]] | None = None
    #: un verrou que d'autres prennent pour relire puis réécrire ces réglages (l'API par personne : ses boîtes, ses
    #: comptes Teams, ses serveurs) : une soumission le tient de sa lecture à son enregistrement, pour ne rien effacer
    #: de ce qu'ils viennent d'écrire
    lock: Any = None


@dataclass(frozen=True, slots=True)
class SettingsTab:
    key: str
    title: str


@dataclass(frozen=True, slots=True)
class Labels:
    """Les noms en français de ce que les facultés déclarent, décidés par la composition comme la
    carte (``app/console.py``) : la console n'en connaît aucun. Une clé sans libellé reste lisible
    (une forme générique : « Courrier · mail draft »), jamais un trou."""

    #: faculté → son nom pour un opérateur (« Humeur et postures »)
    faculties: Mapping[str, str] = field(default_factory=dict)
    #: section du prompt (sa clé) → ce qu'elle lui montre (« Sa posture envers la personne »)
    sections: Mapping[str, str] = field(default_factory=dict)
    #: raison d'une preuve de l'arbitre → ce qui pousse (« Envie de compagnie »)
    reasons: Mapping[str, str] = field(default_factory=dict)
    #: veto d'un modulateur → ce qui retient (« Elle dort »)
    vetoes: Mapping[str, str] = field(default_factory=dict)
    #: processus (« memory.consolidate ») → ce qu'il fait
    processes: Mapping[str, str] = field(default_factory=dict)
    #: type d'événement d'une faculté → ce qui s'est passé (« Un souvenir retenu »)
    events: Mapping[str, str] = field(default_factory=dict)
    #: effet de la file de sortie (« propriétaire:type », la clé de ses lignes : « expression:episode.utterance ») →
    #: (sa famille, son nom, ce que c'est) : (« dit », « Ses messages », « ce qu'elle répond ou lance… »). Système ›
    #: File de sortie le range par famille ; sa vue et la page d'un événement disent son nom (``Names.effect``)
    effects: Mapping[str, tuple[str, str, str]] = field(default_factory=dict)
    #: lot d'outils → sa famille pour un opérateur, quand ce n'est pas le nom de sa faculté (« L'atelier d'un
    #: projet ») ; « préfixe.* » nomme les lots qu'une source ajoute, par ce qui suit le préfixe (« Service « {} » »)
    bundles: Mapping[str, str] = field(default_factory=dict)
    #: capacité (« projects.push ») → son nom court, là où sa phrase serait coupée (« Push git ») ; sa phrase entière
    #: reste la description que déclare son propriétaire
    capabilities: Mapping[str, str] = field(default_factory=dict)
    #: enrichisseur (sa clé, « their_last_words ») → ce qu'il rassemble pour le prompt (« Les derniers messages de la
    #: personne ») : l'onglet Prompt d'un épisode les nomme
    enrichers: Mapping[str, str] = field(default_factory=dict)
    #: port qu'un outil attend (``ToolSpec.needs``, « imaging ») → (pourquoi il n'est pas offert tant que ce port n'est
    #: pas prêt, « aucun fournisseur d'images n'est configuré » ; la clé de la page de réglages où il se règle,
    #: « images-fournisseurs ») : la fiche d'un outil dit l'un et mène à l'autre
    needs: Mapping[str, tuple[str, str]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Panel:
    """Un onglet qui a besoin de son propre gabarit (des formulaires sur mesure),
    inclus dans la page commune avec ce contexte."""

    template: str
    context: Mapping[str, Any] = field(default_factory=dict)
    #: ses feuilles (sous ``inspector/static/``), chargées dans l'en-tête de la page
    styles: tuple[str, ...] = ()


@dataclass(slots=True)
class Builtins:
    items: dict[str, Builtin] = field(default_factory=dict)

    def tab(self, key: str, *, title: str, badge: Callable[..., Badged] | None = None, group: str = "",
            order: int = 100, description: str = ""):
        def deco(fn: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
            if key in self.items:
                raise ValueError(f"onglet de la console déclaré deux fois : {key}")
            self.items[key] = Builtin(key, title, fn, badge, group, order, description)
            return fn

        return deco


def builtin_keys(d: Destination, builtins: Mapping[str, Builtin]) -> list[str]:
    """Les onglets de console d'une destination : ceux qu'elle nomme, puis (``dynamic``)
    tous ceux de son préfixe, rangés par ``order``."""
    keys = list(d.builtin)
    if d.dynamic:
        prefix = d.key + "."
        extra = [b for k, b in builtins.items() if k.startswith(prefix) and k not in keys]
        keys += [b.key for b in sorted(extra, key=lambda b: b.order)]
    return keys


def destinations(nav: Sequence[NavGroup]) -> dict[str, Destination]:
    return {d.key: d for g in nav for d in g.items}


def menu_place(menu: Sequence[MenuGroup], nav: Sequence[NavGroup], target: str) -> tuple[int, int, str] | None:
    """Le lien du menu qui mène à une page (``target`` : « destination/onglet », relatif à /admin/) :
    ``(rubrique, lien, route)``, ``route`` étant l'adresse du lien qui la couvre. Le plus précis gagne (une page dont
    l'adresse prolonge celle du lien, par « / » ou par « - », lui appartient) ; à précision égale, le lien de la
    rubrique où sa destination est rangée — Système › Journaux mène à l'historique des réglages, qui reste dans
    Réglages (ADR 0202) —, puis le premier déclaré. Le menu l'allume, le fil d'Ariane en part."""
    home = {d.key: g.label for g in nav for d in g.items}.get(target.split("/", 1)[0])
    best: tuple[tuple[int, bool, int, int], int, int, str] | None = None
    for gi, group in enumerate(menu):
        for li, link in enumerate(group.items):
            for route in (link.target, *link.also):
                if target == route or (route and target.startswith((route + "/", route + "-"))):
                    rank = (len(route), group.label == home, -gi, -li)
                    if best is None or rank > best[0]:
                        best = (rank, gi, li, route)
    return (best[1], best[2], best[3]) if best is not None else None


def check(nav: Sequence[NavGroup], registry: Any, builtins: Mapping[str, Builtin]) -> None:
    """Refuse une carte incohérente (``CompositionError``, comme le registre)."""
    problems: list[str] = []
    seen: dict[str, str] = {}
    for g in nav:
        for d in g.items:
            if d.key in seen:
                problems.append(f"destination déclarée deux fois : {d.key}")
            seen[d.key] = d.label
    for d in destinations(nav).values():
        slugs: set[str] = set()
        for key in builtin_keys(d, builtins):
            b = builtins.get(key)
            if b is None:
                problems.append(f"destination {d.key} : onglet de console inconnu {key}")
                continue
            if b.slug in slugs:
                problems.append(f"destination {d.key} : onglet en double {b.slug}")
            slugs.add(b.slug)
        views = [v for v in registry.inspectors if v.section == d.key]
        for v in views:
            if v.name in slugs:
                problems.append(f"destination {d.key} : onglet en double {v.name}")
            slugs.add(v.name)
        if not slugs:
            problems.append(f"destination {d.key} : aucun onglet")
        problems += [f"destination {d.key} : bouton vers un onglet inconnu {name}" for name in d.gear
                     if name not in slugs]
        if slugs and slugs <= set(d.gear):
            problems.append(f"destination {d.key} : tous ses onglets sont derrière le bouton")
        for name in d.order:
            if name not in slugs:
                problems.append(f"destination {d.key} : ordre vers un onglet inconnu {name}")
    for v in registry.inspectors:
        if v.section and v.section not in seen:
            problems.append(f"vue {v.owner}/{v.name} : destination inconnue {v.section}")
    for a in registry.actions.values():
        if a.section and a.section not in seen:
            problems.append(f"action {a.key} : destination inconnue {a.section}")
    if problems:
        raise CompositionError(problems)
