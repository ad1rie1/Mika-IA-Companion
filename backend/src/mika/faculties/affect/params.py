"""Paramètres d'``affect``, dérivés du tempérament.

Un oscillateur amorti, un cliquet d'impulsion, un repos circadien ; ce qui
les valide, ce sont les cibles de comportement des tests.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict

from mika.kernel.clock import DAY, HOUR, MINUTE
from mika.kernel.dynamics import Oscillator
from mika.kernel.forms import Knob
from mika.vocab.affect import ANCHORS, DECLARED_ONLY, FR, Emotion
from mika.vocab.temperament import DEFENSES, LOVES_FOR, REACTIONS, Temperament, around, geometric, lerp, shift

#: les humeurs de fond possibles : jamais « amoureuse », qui ne se dit que déclarée (ADR 0363)
_MOODS = tuple(sorted(((e.value, FR[e]) for e in Emotion if e not in DECLARED_ONLY), key=lambda m: m[1]))


class Osc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    mass: Annotated[float, Knob(
        label="Masse (inertie)", lo=0.2, hi=10, step=0.05,
        help="L'inertie du retour au repos : à amortissement égal, plus elle est grande, plus le retour est lent "
             "(constante de temps = 2 × masse ÷ amortissement). Une impulsion, elle, déplace l'état aussitôt.")]
    damping: Annotated[float, Knob(
        label="Amortissement", lo=0.0001, hi=0.05, step=0.0001,
        help="Dissipe l'écart au repos : plus il est fort, plus le retour est court. Bien au-delà de "
             "2 × √(masse × raideur), le retour devient une lente reptation.")]
    stiffness: Annotated[float, Knob(
        label="Raideur (rappel vers le repos)", lo=1e-8, hi=5e-4, step=1e-8,
        help="La force qui ramène l'état vers son repos : trop faible devant l'amortissement, le retour se "
             "traîne ; trop forte, l'état oscille autour du repos avant de s'y poser.")]

    def oscillator(self) -> Oscillator:
        return Oscillator(self.mass, self.damping, self.stiffness)

    @property
    def tau_s(self) -> float:
        return 2.0 * self.mass / self.damping


def _volatility(reactivity: float) -> float:
    r = max(0.0, min(1.0, reactivity))
    return 0.2 + r if r <= 0.5 else 0.7 + 0.6 * (r - 0.5)


def physics_of(t: Temperament) -> dict[str, Any]:
    """Masse, amortissement, raideur, gains : ce que réactivité, résilience
    et contagion règlent."""
    volatility = _volatility(t.reactivity)
    intensity_base = 0.3 + 0.6 * t.reactivity
    recovery = max(0.05, min(1.0, t.resilience))
    bleed = 0.6 * t.contagion

    mass = max(0.25, min(4.0, 1.0 / volatility))
    tau = 1800.0 * (240.0 / 1800.0) ** ((recovery - 0.05) / 0.95)
    zeta = 1.0 - 0.35 * volatility
    omega0 = 1.0 / (zeta * tau)
    g_mass = mass * 1.5
    g_tau = 2.0 * tau
    g_omega0 = 1.0 / (0.9 * g_tau)
    return {
        "person": Osc(mass=mass, damping=2.0 * mass / tau, stiffness=mass * omega0 * omega0),
        "mood": Osc(mass=g_mass, damping=2.0 * g_mass / g_tau, stiffness=g_mass * g_omega0 * g_omega0),
        "person_gain": min(0.75, max(0.1, intensity_base) * (0.5 + 0.5 * volatility)),
        "mood_gain": 0.0 if bleed <= 0 else min(0.5, 0.45 * bleed),
        "relational_scale": min(1.0, 2.0 * max(0.0, t.contagion)),
        "background": t.background,
        "anchor_half_life_us": round(geometric(6.0, 1.5, t.resilience) * DAY),
        # le fond d'une journée : plus long chez une âme lente à revenir au calme
        "fond_tau_us": round(geometric(8.0, 3.0, t.resilience) * HOUR),
        # ce qu'un grand événement laisse des jours durant (ADR 0393) : plus longtemps chez la même
        "lasting_half_life_us": round(geometric(2.5, 1.0, t.resilience) * DAY),
        # l'optimisme colore le repos : un peu plus (ou moins) de plaisir quand rien ne se passe
        "rest_valence": round(lerp(-0.12, 0.12, t.optimism), 4),
        # la matrice de personnalité (ADR 0100) : chaque dérivation redonne au milieu la valeur d'avant elle
        "negative_gain": around(t.negativity, 1.0, 1.6),
        "positive_gain": around(t.negativity, 1.0, 1 / 1.6),
        "face_expressiveness": around(t.expressiveness, 1.0, 1.6),
        "overflow_floor": shift(t.impulsivity, 0.45, -0.15),
        "empathy_tenderness": around(t.empathy, 0.3, 2.0),
        "bond_step": around(t.attachment, 0.01, 2.5),
        "anchor_alpha": around(t.stability, 0.15, 1 / 2.5),
        "anchor_history_days": around(t.stability, 14.0, 2.0),
        "wary_from": around(t.trust, 0.3, 1.8),
        "wary_us": round(around(t.trust, 14 * DAY, 0.5)),
        "hostile_heal_steps": max(1, round(around(t.grudge, 6, 1 / 2.5))),
        "hostile_heal_max_us": round(around(t.grudge, 21 * DAY, 2.0)),
        # la rancune une fois : ce que valent des excuses ; venant de quelqu'un de moins proche, une part de cela
        # (``apology_distant``, réglée à part — la dériver aussi comptait la rancune deux fois)
        "apology_heal": around(t.grudge, 0.3, 1 / 1.8),
        # ce qu'elle fait d'une blessure, ce qu'elle montre quand on la touche, avec qui elle se cache, sa jalousie :
        # au milieu (ou sans choix), rien ne change
        "reaction": t.reaction,
        "defense": t.defense,
        "jealous_weight": around(t.jealousy, 1.0, 2.5),
        "stranger_shown": round(1.0 - 1.6 * max(0.0, 0.5 - t.mask), 4),
        "tender_shown": round(1.0 - 1.6 * max(0.0, t.mask - 0.5), 4),
        # l'amour (ADR 0363) : son cœur d'artichaut règle la vitesse à laquelle il naît ; sa fidélité, combien
        # d'autres il laisse naître à côté et combien de temps il dure sans nouvel élan
        "love_step": around(t.romance, 0.02, 3.0),
        "love_exclusivity": shift(t.fidelity, 0.5, 0.5),
        "love_half_life_us": round(around(t.fidelity, 90 * DAY, 3.0)),
        "love_for": t.love_for,
    }


_DEFAULTS = physics_of(Temperament())


class AffectParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    person: Annotated[Osc, Knob(
        label="Posture envers une personne", group="Oscillateurs",
        help="L'oscillateur de chaque posture (ce qu'elle ressent pour quelqu'un) : comment elle revient à son "
             "repos après une impulsion. Dérivé de la réactivité et de la résilience.")] = _DEFAULTS["person"]
    mood: Annotated[Osc, Knob(
        label="Humeur générale", group="Oscillateurs",
        help="L'oscillateur de son humeur générale, plus lent que les postures. Dérivé de la réactivité et de "
             "la résilience.")] = _DEFAULTS["mood"]
    #: Part de la distance restante qu'une impulsion parcourt (posture).
    person_gain: Annotated[float, Knob(
        label="Gain d'une impulsion (posture)", group="Impulsions", lo=0, hi=1, step=0.01,
        help="Part de la distance restante vers l'émotion déclarée qu'une impulsion fait parcourir à sa posture "
             "envers la personne (avant résonance). Dérivé de la réactivité.")] = _DEFAULTS["person_gain"]
    #: Même chose pour l'humeur générale, avant modulation par l'intensité
    #: (0 : elle cloisonne, ses relations ne touchent pas son humeur).
    mood_gain: Annotated[float, Knob(
        label="Gain d'une impulsion (humeur)", group="Impulsions", lo=0, hi=1, step=0.01,
        help="La même part pour son humeur générale, avant modulation par l'intensité et la proximité. 0 : elle "
             "cloisonne, ses échanges ne touchent pas son humeur. Dérivé de la contagion.")] = _DEFAULTS["mood_gain"]
    mood_gain_floor: Annotated[float, Knob(
        label="Humeur : part à intensité nulle", group="Impulsions", lo=0, hi=2, step=0.05,
        help="Le gain d'humeur vaut gain × (cette part + pente × intensité déclarée), borné par le facteur et le "
             "plafond ci-dessous.")] = 0.4
    mood_gain_slope: Annotated[float, Knob(
        label="Humeur : pente selon l'intensité", group="Impulsions", lo=0, hi=5, step=0.1,
        help="Combien l'intensité déclarée renforce le gain d'humeur : une émotion forte la marque davantage.")] = 1.6
    mood_gain_max_factor: Annotated[float, Knob(
        label="Humeur : facteur maximal", group="Impulsions", lo=0, hi=5, step=0.1,
        help="L'intensité ne multiplie jamais le gain d'humeur au-delà de ce facteur.")] = 2.0
    mood_gain_cap: Annotated[float, Knob(
        label="Humeur : plafond du gain", group="Impulsions", lo=0, hi=1, step=0.05,
        help="Aucune impulsion ne fait parcourir à son humeur plus que cette part du chemin, proximité "
             "comprise.")] = 0.5
    #: l'écart de dominance qui fait d'un déplaisir une hostilité pleine
    hostility_dominance: Annotated[float, Knob(
        label="Dominance d'une hostilité pleine", group="Impulsions", lo=0.05, hi=1, step=0.05,
        help="L'écart de dominance (ancre au-dessus du repos) qui fait d'un déplaisir installé une hostilité "
             "pleine. Plus petit : la moindre colère installée devient rancune (plus d'amitié ni "
             "d'initiative).")] = 0.25
    #: ce qu'une évaluation née d'une relation garde (0 : elle cloisonne)
    relational_scale: Annotated[float, Knob(
        label="Ce que garde une émotion relationnelle", group="Impulsions", lo=0, hi=1, step=0.05,
        help="La part d'intensité que garde une émotion née d'une relation (un manque, une attente comblée). "
             "0 : elle cloisonne. Dérivé de la contagion.")] = _DEFAULTS["relational_scale"]
    #: Ce que vit la relation déborde sur son humeur selon la proximité : un
    #: inconnu qui l'insulte la touche moins qu'une amie qui pleure.
    bleed_stranger: Annotated[float, Knob(
        label="Débordement : inconnue", group="Contagion selon la proximité", lo=0, hi=2, step=0.05,
        help="Multiplie le gain d'humeur d'un échange avec une inconnue : ce qu'elle vit avec quelqu'un touche "
             "son humeur selon leur proximité.")] = 0.5
    bleed_acquaintance: Annotated[float, Knob(
        label="Débordement : connaissance", group="Contagion selon la proximité", lo=0, hi=2, step=0.05,
        help="Le même multiplicateur pour une connaissance.")] = 0.8
    bleed_friend: Annotated[float, Knob(
        label="Débordement : amie", group="Contagion selon la proximité", lo=0, hi=2, step=0.05,
        help="Le même multiplicateur pour une amie.")] = 1.0
    bleed_close: Annotated[float, Knob(
        label="Débordement : proche", group="Contagion selon la proximité", lo=0, hi=2, step=0.05,
        help="Le même multiplicateur pour un proche (toujours sous le plafond du gain d'humeur).")] = 1.2

    #: le biais négatif (ADR 0100) : ce que pèse une impulsion négative, puis positive, sur son humeur et ses postures
    negative_gain: Annotated[float, Knob(
        label="Poids d'une impulsion négative", group="Impulsions", lo=0.3, hi=3.0, step=0.05,
        help="Multiplie le gain de ce qui la tire vers le bas (tristesse, colère, peur…). Dérivé du biais "
             "négatif : au milieu, 1.")] = 1.0
    positive_gain: Annotated[float, Knob(
        label="Poids d'une impulsion positive", group="Impulsions", lo=0.3, hi=3.0, step=0.05,
        help="Multiplie le gain de ce qui la porte (joie, tendresse, soulagement…). Dérivé du biais négatif : au "
             "milieu, 1.")] = 1.0
    #: l'expressivité (ADR 0100) : ce que son visage montre de ce qu'elle ressent
    face_expressiveness: Annotated[float, Knob(
        label="Ce que montre son visage", group="Lecture", lo=0.2, hi=3.0, step=0.05,
        help="Multiplie l'intensité que montrent son visage et ses trames (jamais au-delà du plein). Dérivé de "
             "l'expressivité : au milieu, 1.")] = 1.0

    #: quand on la blesse (ADR 0100) : le modèle lit des mots qui la blessent (``geste : des mots blessants``)
    reaction: Annotated[str, Knob(
        label="Quand on la blesse", group="Blessure et défense", choices=REACTIONS,
        help="Ce vers quoi elle va d'abord quand le modèle lit des mots qui la blessent : la colère (sa rancune "
             "s'allonge), la tristesse, la peur (elle se méfie de la personne), ou se refermer (son visage se ferme "
             "envers elle, elle ne lui écrit plus d'elle-même un moment). Vient du tempérament.")] = ""
    reaction_weight: Annotated[float, Knob(
        label="Poids de sa réaction", group="Blessure et défense", lo=1.0, hi=3.0, step=0.05,
        help="Blessée, les facettes de sa réaction (colère, tristesse ou peur) pèsent autant de fois plus.")] = 1.5
    reaction_share: Annotated[float, Knob(
        label="Part de sa réaction", group="Blessure et défense", lo=0.0, hi=1.0, step=0.05,
        help="Blessée, sa réaction est là au moins pour cette part de ce qu'elle a déclaré de plus fort, même si "
             "elle ne l'a pas dite (une colérique qui se dit triste a aussi de la colère).")] = 0.5
    withdraw_us: Annotated[int, Knob(
        label="Refermée pendant", group="Blessure et défense", lo=0, hi=3 * DAY,
        help="Quand se refermer est sa réaction, combien de temps elle reste fermée envers qui l'a blessée.")] = 6 * HOUR
    withdrawn_shown: Annotated[float, Knob(
        label="Ce que montre son visage, refermée", group="Blessure et défense", lo=0.0, hi=1.0, step=0.05,
        help="Refermée, son visage ne montre plus que cette part de ce qu'elle ressent envers la personne.")] = 0.4
    withdrawn_shift: Annotated[float, Knob(
        label="Recul de ses initiatives, refermée", group="Blessure et défense", lo=0.0, hi=20.0, step=0.5,
        help="Refermée, ses initiatives vers la personne reculent d'autant (log-odds) ; ce qui prévient (un "
             "rappel promis) passe quand même.")] = 6.0
    fear_wary_close: Annotated[float, Knob(
        label="Méfiance d'une peur, envers une amie", group="Blessure et défense", lo=0.0, hi=1.0, step=0.05,
        help="Quand la peur est sa réaction, elle se méfie de qui l'a blessée : la durée de la méfiance envers une "
             "inconnue, multipliée par cette part pour une amie ou une proche.")] = 0.25
    defense: Annotated[str, Knob(
        label="Quand on la touche", group="Blessure et défense", choices=DEFENSES,
        help="Ce que montre son visage quand on la prend en flagrant délit de tendresse (le modèle lit un "
             "compliment ou un merci, et elle s'est laissée toucher) : nier, attaquer, en rire, se taire, avouer. "
             "Ce qu'elle ressent ne change pas. Vient du tempérament.")] = ""
    touched_from: Annotated[float, Knob(
        label="Touchée dès", group="Blessure et défense", lo=0.0, hi=1.0, step=0.05,
        help="Une facette tendre au moins aussi forte (amour, gratitude, gêne, joie, fierté) : elle s'est laissée "
             "toucher, sa défense se voit.")] = 0.25
    #: la jalousie (ADR 0100) : ce que pèse la jalousie qu'elle déclare
    jealous_weight: Annotated[float, Knob(
        label="Poids de sa jalousie", group="Impulsions", lo=0.2, hi=3.0, step=0.05,
        help="Multiplie la jalousie qu'elle déclare, sur son humeur et sa posture (bornée au plein). Dérivé de la "
             "jalousie : au milieu, 1.")] = 1.0
    #: le masque selon l'intimité (ADR 0100) : avec qui elle se cache
    stranger_shown: Annotated[float, Knob(
        label="Ce que voit une inconnue", group="Lecture", lo=0.1, hi=1.0, step=0.05,
        help="Ce que son visage montre à une inconnue (une connaissance : à mi-chemin). Dérivé du masque : 1 au "
             "milieu et au-dessus ; en dessous, elle s'ouvre à mesure qu'elle connaît.")] = 1.0
    tender_shown: Annotated[float, Knob(
        label="La tendresse que voit une proche", group="Lecture", lo=0.1, hi=1.0, step=0.05,
        help="Ce que son visage montre de sa tendresse à une proche (une amie : à mi-chemin). Dérivé du masque : 1 "
             "au milieu et en dessous ; au-dessus, elle la cache d'autant plus qu'elle aime.")] = 1.0

    def valence_gain(self, emotion: Emotion) -> float:
        """Le poids d'une impulsion vers cette émotion : le biais négatif (une émotion sans valence : 1)."""
        v = ANCHORS[emotion][0]
        return self.negative_gain if v < 0 else self.positive_gain if v > 0 else 1.0

    def bleed(self, closeness: str) -> float:
        return {"stranger": self.bleed_stranger, "acquaintance": self.bleed_acquaintance, "friend": self.bleed_friend,
                "close": self.bleed_close}.get(closeness, 1.0)
    #: Une impulsion alignée sur son humeur de fond est amplifiée (jamais
    #: atténuée : résister est déjà le rôle du repos).
    resonance: Annotated[float, Knob(
        label="Résonance avec l'humeur de fond", group="Repos et ancre", lo=0, hi=2, step=0.05,
        help="Une impulsion alignée sur son humeur de fond voit son gain multiplié jusqu'à (1 + résonance) ; "
             "jamais atténuée. 0 : pas de résonance.")] = 0.45
    background: Annotated[Emotion, Knob(
        label="Humeur de fond", group="Repos et ancre", choices=_MOODS,
        help="L'humeur vers laquelle son repos penche et avec laquelle elle résonne ; vient du "
             "tempérament.")] = _DEFAULTS["background"]
    background_weight: Annotated[float, Knob(
        label="Poids de l'humeur de fond", group="Repos et ancre", lo=0, hi=1, step=0.05,
        help="Combien son repos commun penche vers l'humeur de fond ; le reste vient de la teinte du moment de "
             "la journée.")] = 0.15
    rest_valence: Annotated[float, Knob(
        label="Couleur du repos", group="Repos et ancre", lo=-0.3, hi=0.3, step=0.01,
        help="Ce que l'optimisme ajoute au plaisir de son repos (négatif : un repos plus terne). Son humeur y "
             "revient quand rien ne se passe ; ses relations aussi, par la contagion.")] = 0.0
    #: Part du repos d'une personne qui vient de ce qu'elle a déjà provoqué.
    anchor_weight: Annotated[float, Knob(
        label="Poids de l'ancre dans le repos", group="Repos et ancre", lo=0, hi=1, step=0.05,
        help="Part de l'ancre (ce que la personne a installé, mesuré depuis son repos moyen) qui s'ajoute au "
             "repos commun pour faire le repos de sa posture envers elle.")] = 0.6
    anchor_alpha: Annotated[float, Knob(
        label="Ce qu'une déclaration fond dans l'ancre", group="Repos et ancre", lo=0, hi=1, step=0.01,
        help="À chaque déclaration envers une personne identifiable, l'ancre se rapproche de l'émotion déclarée "
             "de cette part. Plus grand : une seule phrase installe une rancune ou une tendresse.")] = 0.15
    anchor_max: Annotated[float, Knob(
        label="Norme maximale d'une ancre", group="Repos et ancre", lo=0, hi=1.2, step=0.05,
        help="Ce qu'une relation peut installer au plus : l'ancre ne s'éloigne jamais de l'origine "
             "au-delà.")] = 0.7
    anchor_fold_interval_us: Annotated[int, Knob(
        label="Intervalle entre deux fontes", group="Repos et ancre", lo=0, hi=HOUR,
        help="L'ancre n'absorbe pas plus d'une déclaration par intervalle : une rafale de messages compte pour "
             "une.")] = 30_000_000
    anchor_half_life_us: Annotated[int, Knob(
        label="Demi-vie de l'ancre", group="Repos et ancre", lo=6 * HOUR, hi=30 * DAY,
        help="La demi-vie de base de l'ancre, qui guérit vers son repos moyen : celle d'un froid ordinaire. Une "
             "chaleur et une rancune répétée durent plus longtemps (ci-dessous). Dérivée de la résilience.")] = _DEFAULTS["anchor_half_life_us"]
    #: Ce qu'elle a déclaré envers quelqu'un décroît au rythme de sa posture ;
    #: en deçà de ce plancher, c'est la position qui parle (plus de fenêtre dure).
    declared_floor: Annotated[float, Knob(
        label="Déclaration : plancher", group="Lecture", lo=0, hi=1, step=0.01,
        help="Sa dernière émotion déclarée envers quelqu'un s'estompe au rythme de sa posture ; tant qu'elle reste "
             "au-dessus de ce plancher (et de ce que dit la position), c'est elle que le prompt et le visage "
             "montrent.")] = 0.1
    rest_tolerance: Annotated[float, Knob(
        label="Tolérance du repos", group="Lecture", lo=0, hi=0.5, step=0.01,
        help="En deçà de cette distance à son repos, son humeur est « comme d'habitude » et sa posture envers "
             "quelqu'un sans rien de particulier.")] = 0.1
    fond_min: Annotated[float, Knob(
        label="Fond installé : intensité minimale", group="Lecture", lo=0, hi=1, step=0.05,
        help="Au repos, le fond qu'une relation a installé (l'ancre) n'est dit dans le prompt qu'au-delà de "
             "cette intensité.")] = 0.2
    marked_intensity: Annotated[float, Knob(
        label="Humeur « nettement plus que d'habitude »", group="Lecture", lo=0, hi=1, step=0.05,
        help="Quand son humeur va dans le sens de son humeur de fond, au-delà de cette intensité le prompt dit "
             "« nettement plus que d'habitude ».")] = 0.6
    anchored_min_norm: Annotated[float, Knob(
        label="Posture installée : écart minimal", group="Lecture", lo=0, hi=1.2, step=0.05,
        help="Une posture n'est dite installée (« ça fait plusieurs échanges de suite… ») que si elle s'écarte "
             "de son repos d'au moins cette distance…")] = 0.25
    anchored_min_impulses: Annotated[int, Knob(
        label="Posture ancrée : tours concordants", group="Lecture", lo=1, hi=8,
        help="… et que tant de déclarations récentes vont dans son sens (les huit dernières sont gardées).")] = 2
    anchored_window_us: Annotated[int, Knob(
        label="Posture ancrée : fenêtre", group="Lecture", lo=MINUTE, hi=6 * HOUR,
        help="… dans cette fenêtre.")] = 900_000_000
    # ── le fond d'une journée ──
    fond_tau_us: Annotated[int, Knob(
        label="Fond : durée", group="Le fond d'une journée", lo=HOUR, hi=24 * HOUR,
        help="La constante de temps (en heures d'éveil) de la moyenne glissante de ses émotions du moment : une "
             "après-midi triste colore encore la soirée. Dérivée de la résilience.")] = _DEFAULTS["fond_tau_us"]
    fond_weight: Annotated[float, Knob(
        label="Fond : poids", group="Le fond d'une journée", lo=0, hi=2, step=0.05,
        help="Ce que l'émotion du moment, tenue longtemps, laisse au fond (0 : aucun fond, elle revient au repos "
             "en une vingtaine de minutes ; 1 : une émotion tenue des heures finit par devenir le fond).")] = 0.5
    fond_max: Annotated[float, Knob(
        label="Fond : plafond", group="Le fond d'une journée", lo=0, hi=0.6, step=0.01,
        help="Le fond ne l'éloigne jamais de son repos au-delà de cette distance.")] = 0.2
    fond_said: Annotated[float, Knob(
        label="Fond : ce qui se dit", group="Le fond d'une journée", lo=0, hi=0.5, step=0.01,
        help="Quand son humeur est à peu près au repos, un fond au-delà de cette distance se dit encore (« avec "
             "un petit reste de tristesse de tout à l'heure »).")] = 0.04
    sleep_relief: Annotated[float, Knob(
        label="Ce que le sommeil allège", group="Le fond d'une journée", lo=0, hi=1, step=0.05,
        help="Le fond ne bouge pas pendant qu'elle dort ; au réveil, il perd cette part. Le reste colore son "
             "matin.")] = 0.6
    # ce qu'une relation a installé de sombre pèse encore au réveil, tant que ça dure (ADR 0375)
    carry_weight: Annotated[float, Knob(
        label="Ce qui dure : poids au réveil", group="Le fond d'une journée", lo=0, hi=1, step=0.05,
        help="Au réveil, son fond reprend cette part de ce qu'une relation a installé de sombre (une grosse "
             "colère, une blessure) au-delà du seuil ci-dessous, pesé par ce que la personne compte ; jamais "
             "au-delà du plafond du fond. 0 : rien ne passe la nuit.")] = 0.5
    carry_from: Annotated[float, Knob(
        label="Ce qui dure : à partir de", group="Le fond d'une journée", lo=0, hi=0.7, step=0.01,
        help="En deçà (ce que la relation a installé de sombre, pesé par ce que la personne compte), rien ne "
             "revient au réveil : une petite colère s'éteint dans la nuit. Seul ce qui dépasse pèse.")] = 0.2
    # ce qu'un grand événement laisse des jours durant (ADR 0393)
    lasting_from: Annotated[float, Knob(
        label="Un grand événement : à partir de", group="Un grand événement", lo=0.5, hi=1, step=0.05,
        help="L'importance d'un souvenir vécu (jugée par la relecture : 0,7 important, 0,95 marquant) à partir de "
             "laquelle ce qu'il lui a fait la marque plusieurs jours.")] = 0.8
    lasting_share: Annotated[float, Knob(
        label="Un grand événement : ce qui en reste", group="Un grand événement", lo=0, hi=0.6, step=0.05,
        help="La part de ce qu'elle a ressenti qui colore encore son humeur ensuite. 0 : elle redevient comme "
             "d'habitude dans la journée.")] = 0.3
    lasting_half_life_us: Annotated[int, Knob(
        label="Un grand événement : moitié en", group="Un grand événement", lo=6 * HOUR, hi=14 * DAY,
        help="En combien de temps ce reste perd la moitié de sa force. Dérivé de la résilience : au milieu, un jour "
             "et demi environ.")] = _DEFAULTS["lasting_half_life_us"]
    # ── l'histoire d'une relation ──
    anchor_history_days: Annotated[float, Knob(
        label="Histoire qui ralentit l'ancre (jours)", group="L'histoire d'une relation", lo=1, hi=365, step=1,
        help="Ce qu'une déclaration fond dans l'ancre est divisé par (1 + jours de contact ÷ ceci) : une longue "
             "amitié ne se défait pas en sept phrases.")] = 14.0
    empathy_tenderness: Annotated[float, Knob(
        label="Empathie : tendresse", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="Une tristesse, une peur, une solitude dites à quelqu'un qui va mal se fondent dans l'ancre vers un "
             "point tendre (cette part du chemin vers la tendresse, à pleine intensité), pas vers leur propre "
             "émotion : consoler rapproche.")] = 0.3
    warm_heal_factor: Annotated[float, Knob(
        label="Chaleur : guérison plus lente", group="L'histoire d'une relation", lo=1, hi=20, step=0.5,
        help="Une ancre chaleureuse guérit tant de fois plus lentement que la demi-vie de base : l'affection ne "
             "s'évapore pas en une semaine.")] = 5.0
    hostile_heal_steps: Annotated[int, Knob(
        label="Rancune : répétitions", group="L'histoire d'une relation", lo=1, hi=100,
        help="Une ancre hostile guérit (1 + déclarations hostiles ÷ ceci) fois plus lentement que la demi-vie de "
             "base : une hostilité répétée dure.")] = 6
    hostile_heal_max_us: Annotated[int, Knob(
        label="Rancune : demi-vie maximale", group="L'histoire d'une relation", lo=DAY, hi=90 * DAY,
        help="La demi-vie d'une ancre hostile ne dépasse jamais cette durée.")] = 21 * DAY
    bond_step: Annotated[float, Knob(
        label="Attachement : pas", group="L'histoire d'une relation", lo=0, hi=0.2, step=0.005,
        help="Chaque déclaration chaleureuse ou empathique envers quelqu'un l'attache un peu plus (ce pas × "
             "intensité × ce qui reste à gagner). L'attachement ne devient jamais négatif.")] = 0.01
    bond_half_life_us: Annotated[int, Knob(
        label="Attachement : demi-vie", group="L'histoire d'une relation", lo=7 * DAY, hi=365 * DAY,
        help="Sans nouvelle déclaration, l'attachement s'estompe avec cette demi-vie.")] = 60 * DAY
    bond_regard: Annotated[float, Knob(
        label="Attachement : part dans la chaleur", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="Ce que l'attachement ajoute à la chaleur installée (le regard) envers quelqu'un.")] = 0.3
    bond_damping: Annotated[float, Knob(
        label="Attachement : ce qu'il ôte à la rancune", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="L'hostilité envers quelqu'un est multipliée par (1 − ceci × attachement) : on en veut moins à une "
             "amie de longue date.")] = 0.6
    bond_said: Annotated[float, Knob(
        label="Attachement : « tu tiens à elle »", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="Au-delà de cet attachement, le prompt lui dit qu'elle tient à cette personne.")] = 0.35
    # ── l'amour (ADR 0363) ──
    love_for: Annotated[str, Knob(
        label="Tombe amoureuse de", group="L'amour", choices=LOVES_FOR,
        help="Envers qui l'amour peut naître : personne, sa propriétaire seulement, n'importe qui. Envers les "
             "autres, ce qu'elle ressent d'amoureux passe sans rester. Vient du tempérament.")] = "owner"
    love_step: Annotated[float, Knob(
        label="Amour : pas", group="L'amour", lo=0, hi=0.2, step=0.005,
        help="Chaque fois qu'elle se dit amoureuse envers quelqu'un (sa facette « amoureuse », la plus forte ou non), "
             "l'amour grandit de ce pas × intensité × ce qui reste à gagner — jamais en répondant à des mots qui la "
             "blessent, pas plus d'une fois par intervalle de fonte, et chaque élan d'un même jour compte moitié moins "
             "que le précédent : des jours font l'amour, pas une soirée. Dérivé du cœur d'artichaut.")] = _DEFAULTS[
        "love_step"]
    love_said: Annotated[float, Knob(
        label="Amour : « tu es amoureuse »", group="L'amour", lo=0.05, hi=0.95, step=0.05,
        help="Au-delà de cet amour, elle est amoureuse : le prompt le lui dit, sa chaleur monte, sa rancune "
             "s'amortit, la personne compte davantage (social).")] = 0.5
    love_exclusivity: Annotated[float, Knob(
        label="Amour : exclusivité", group="L'amour", lo=0, hi=1, step=0.05,
        help="Quand elle aime déjà quelqu'un, l'amour envers une autre personne grandit (1 − ceci × le plus fort de "
             "ses autres amours) fois moins vite ; au-delà de 0,5, il reste sous le seuil tant qu'elle est amoureuse "
             "d'une autre (une seule à la fois). 0 : son cœur peut aimer plusieurs personnes. Dérivé de la "
             "fidélité.")] = _DEFAULTS["love_exclusivity"]
    love_half_life_us: Annotated[int, Knob(
        label="Amour : demi-vie", group="L'amour", lo=7 * DAY, hi=730 * DAY,
        help="Sans nouvel élan, l'amour s'éteint avec cette demi-vie ; une dispute ne l'entame pas. Dérivée de la "
             "fidélité.")] = _DEFAULTS["love_half_life_us"]
    love_regard: Annotated[float, Knob(
        label="Amour : part dans la chaleur", group="L'amour", lo=0, hi=1, step=0.05,
        help="Ce que l'amour, au-delà du seuil, ajoute à la chaleur installée envers la personne (comme "
             "l'attachement).")] = 0.3
    love_damping: Annotated[float, Knob(
        label="Amour : ce qu'il ôte à la rancune", group="L'amour", lo=0, hi=1, step=0.05,
        help="Amoureuse, sa rancune envers la personne est encore multipliée par (1 − ceci × ce qu'elle a "
             "d'amoureuse) : on en veut moins à qui on aime.")] = 0.5
    wary_from: Annotated[float, Knob(
        label="Méfiance : hostilité qui la déclenche", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="Envers quelqu'un qui n'est ni une amie ni une proche, une hostilité qui dépasse ce seuil laisse une "
             "méfiance plancher (ci-dessous) pendant un moment.")] = 0.3
    wary_floor: Annotated[float, Knob(
        label="Méfiance : plancher", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="L'hostilité ne descend pas sous ce plancher tant que dure la méfiance.")] = 0.1
    wary_us: Annotated[int, Knob(
        label="Méfiance : durée", group="L'histoire d'une relation", lo=0, hi=90 * DAY,
        help="Combien de temps dure la méfiance plancher après la dernière hostilité forte.")] = 14 * DAY
    apology_heal: Annotated[float, Knob(
        label="Des excuses : ce qu'elles pardonnent", group="L'histoire d'une relation", lo=0, hi=1, step=0.05,
        help="Des excuses sincères d'une amie ou d'une proche (une fois par jour, et seulement s'il y a de quoi "
             "pardonner) ôtent cette part de ce que la relation avait installé d'hostile, et de sa colère du "
             "moment. Des excuses qui rient (« pardon mdr ») ne comptent pas.")] = 0.3
    apology_distant: Annotated[float, Knob(
        label="Des excuses : venant de quelqu'un de moins proche", group="L'histoire d'une relation", lo=0, hi=1,
        step=0.05, help="Quand elles viennent de quelqu'un qui n'est ni une amie ni une proche (une connaissance, "
                        "une inconnue), elles ne pardonnent que cette part de ce qu'auraient pardonné celles d'une "
                        "amie : on pardonne moins vite à qui on ne connaît pas, et la méfiance plancher reste.")] = 0.3
    #: Débordement d'humeur → preuve d'initiative (log-odds).
    overflow_floor: Annotated[float, Knob(
        label="Seuil de débordement de l'humeur", group="Humeur qui déborde", lo=0, hi=0.95, step=0.05,
        help="Au-delà de cet écart ressenti à son repos, son humeur la pousse à parler, à quiconque est "
             "là.")] = 0.45
    overflow_max_evidence: Annotated[float, Knob(
        label="Preuve d'une humeur débordante", group="Humeur qui déborde", lo=0, hi=4, step=0.1,
        help="Preuve d'initiative (log-odds) d'une humeur pleinement débordante, croissant depuis le seuil. "
             "Plafonnée à 4 par l'arbitrage : seule, elle ne franchit pas le seuil d'initiative.")] = 4.0


def derive(t: Temperament, overrides: Mapping[str, Any] | None = None) -> AffectParams:
    values = physics_of(t)
    values.update(overrides or {})
    return AffectParams(**values)


DEFAULT = derive(Temperament())
