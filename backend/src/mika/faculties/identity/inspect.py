"""Ce qu'``identity`` montre à un opérateur : les personnes et leurs adresses,
ce que chacune prouve, et pourquoi elle ouvre ce qu'elle ouvre.

Deux types d'objets ont leur fiche : la **personne** (sa clé ; une adresse
reliée y renvoie) et l'**adresse**. Lecture seule. Le verdict est celui que
la faculté applique (les faits ``IDENTITY`` et ``DISCLOSURE``) ;
l'explication le déroule pas à pas avec les mêmes barres (``vocab.privacy``),
sans jamais le recalculer autrement.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from mika.contracts import affect as affect_c
from mika.contracts import identity as c
from mika.contracts import memory as memory_c
from mika.contracts import runtime as rt
from mika.contracts import social as social_c
from mika.contracts import transcript as transcript_c
from mika.faculties.identity.faculty import (
    IDENTITY,
    Handle,
    IdentityState,
    aliases_of,
    bearers,
    bound_to,
    declared_owners,
    first_seen_of,
    handles_of,
    keys_of,
    known_as,
    people,
    presumed,
    principal,
    proves_owner,
    root_person,
    view_of,
    worn_names,
)
from mika.kernel.events import Event
from mika.kernel.frame import Frame
from mika.kernel.inspect import (
    ActionSlot,
    Badge,
    Block,
    Cell,
    Column,
    Fields,
    Found,
    Head,
    InspectContext,
    Meter,
    Note,
    Pager,
    Param,
    Ref,
    Row,
    Section,
    Stat,
    Stats,
    Table,
    Text,
    Toolbar,
    When,
    agree,
    num_fr,
    paginate,
)
from mika.ports.contacts import ORG, key_identifiers, sender_digest, shown_person, subject_aliases
from mika.vocab import privacy
from mika.vocab.people import (
    ACCOUNT_PREFIX,
    PHONE_PREFIX,
    fold,
    is_identifiable,
    is_internal,
    is_known_only,
    known_label,
)
from mika.vocab.privacy import LEVEL_WORDS, ChannelTrust, Disclosure, Sensitivity
from mika.vocab.words import elided

#: Au plus tant de lignes au registre des preuves par page, tant de lignes par page d'une liste.
MAX_LEDGER = 50
PAGE = 50
#: la page d'un tableau d'adresses (une fiche n'en montre qu'un)
HANDLES_PAGE = "page_adresses"
#: les revendications en attente se décident dans la file « À valider » (ADR 0180), pas dans une page à elles
CLAIMS_QUEUE = Ref.approvals("les identités à confirmer", "identites")
#: Un nom dont on lui a parlé (``name:alice``). Une personne qu'elle connaît seulement se désigne par lui ou par une
#: clé d'un téléphone (``is_known_only``, ADR 0351) : pas d'adresse.
NAMED = "name:"


def how_known(key: str) -> str:
    """Comment elle connaît la personne d'une clé de sa mémoire, en mots."""
    return "dont on lui a parlé" if key.startswith(NAMED) else "qu'elle lit sur un téléphone"

TRUST_FR = {
    ChannelTrust.AUTHENTICATED: "authentifiée (session vérifiée)",
    ChannelTrust.ACCOUNT: "compte (le même compte revient)",
    ChannelTrust.PUBLIC: "publique (rien ne prouve qui écrit)",
    ChannelTrust.INTERNAL: "interne (pas une personne)",
}
TRUST_SHORT = {ChannelTrust.AUTHENTICATED: "authentifiée", ChannelTrust.ACCOUNT: "compte",
               ChannelTrust.PUBLIC: "publique", ChannelTrust.INTERNAL: "interne"}
TRUST_TONE = {ChannelTrust.AUTHENTICATED: "ok", ChannelTrust.ACCOUNT: "info", ChannelTrust.PUBLIC: "warn",
              ChannelTrust.INTERNAL: "muted"}
CERTAINTY_FR = {"unknown": "inconnue", "suspected": "soupçonnée", "claimed": "affirmée",
                "corroborated": "recoupée", "bound": "liée", "verified": "vérifiée"}
LEVEL_TONE = {Sensitivity.NONE: "muted", Sensitivity.ANODYNE: "muted", Sensitivity.PERSONAL: "info",
              Sensitivity.CONFIDENCE: "ok"}
#: Sans genre imposé : la console parle aussi d'Adrien.
CLOSENESS_FR = {social_c.STRANGER: "pas encore de lien", social_c.ACQUAINTANCE: "connaissance",
                social_c.FRIEND: "amitié", social_c.CLOSE: "proche"}
EVIDENCE_FR = {"self_declared": "affirmation", c.SHARED_MEMORY: "souvenir partagé recoupé (seconde preuve)",
               c.SHARED_HINT: "souvenir partagé recoupé (première preuve)", c.DENIED: "démenti",
               c.CONTRADICTED: "contredit", c.REVOKED: "liaison oubliée", c.VOUCHED: "un opérateur s'en porte garant",
               "passive_inference": "indice passif", "authenticated": "session authentifiée"}
VIA_FR = {c.VIA_CORROBORATED: "recoupement (pas encore confirmé)", c.VIA_OPERATOR: "opérateur",
          c.VIA_VOUCHED: "garantie d'un opérateur"}
BY_FR = {"kernel": "le noyau", "tool": "elle (outil)", "operator": "un opérateur",
         c.BY_DIRECTORY: "l'annuaire (d'office)"}
#: Un texte du registre que l'oubli a effacé.
FORGOTTEN = "(oublié)"


def certainty_fr(value: float, *, bound: bool = True) -> str:
    """Une certitude et son degré. Pour une adresse qui parle pour elle-même, le
    degré dit ce que prouve son canal — jamais « liée » : elle n'est liée à personne."""
    name = privacy.certainty_name(value)
    if not bound and name in ("bound", "corroborated"):
        return f"{num_fr(value, 2)} (sûre du compte)"
    return f"{num_fr(value, 2)} ({CERTAINTY_FR.get(name, '?')})"


def view_certainty(view: c.IdentityView) -> str:
    """La certitude d'une adresse, dite comme il faut selon qu'elle est liée ou non."""
    return certainty_fr(view.certainty, bound=view.bound)


def disclosure_fr(d: Disclosure) -> str:
    return f"{LEVEL_WORDS.get(d.level, '?')} · sa fiche {'ouverte' if d.own_file else 'fermée'}"


def person_ref(s: IdentityState, person: str, tab: str = "") -> Ref:
    return Ref.subject("person", person, known_as(s, person), tab)


def handle_ref(s: IdentityState, handle: str, tab: str = "") -> Ref:
    return Ref.subject("handle", handle, handle_label(s, handle), tab)


def reach_fr(h: Handle) -> str:
    """Peut-elle lui écrire d'elle-même, quand la personne n'est pas là ?"""
    if not h.push:
        return "non"
    return "oui (l'application du téléphone)" if h.channel == privacy.MOBILE else "oui (conversation privée)"


def kind_of(h: Handle) -> str:
    """Par où, en mots (un compte, un compte extérieur, le web…) : jamais la clé brute (``c.kind_words``)."""
    return c.kind_words(h)


def handle_label(s: IdentityState, key: str) -> str:
    """Une adresse telle qu'on la lit : le nom sous lequel elle la connaît, et par où
    (« adrien · compte », ``c.address_label``, que les autres facultés lisent par ``c.handle_label``). La clé
    (``user_1``) ne change jamais, même quand le nom change : elle reste sur la fiche et en colonne de détail, pas
    en titre."""
    h = s.handles.get(key)
    if h is None:
        return key
    name = h.name or (known_as(s, h.person) if h.person else "")
    return c.address_label(name, h)


def stance(frame: Frame, handle: str, person: str) -> tuple[str, float]:
    """Proximité et chaleur, lues comme le fait ``DISCLOSURE`` (rien pour une
    adresse jetable)."""
    if not is_identifiable(handle):
        return "", 0.0
    return frame.get(social_c.CLOSENESS(person)), frame.get(affect_c.WARMTH(person))


def disclosures(frame: Frame, handle: str, h: Handle) -> tuple[Disclosure, Disclosure]:
    return (frame.get(c.DISCLOSURE((handle, h.channel, False))),
            frame.get(c.DISCLOSURE((handle, h.channel, True))))


def _last_from(frame: Frame, handles: Sequence[str]) -> int:
    return max((frame.get(transcript_c.LAST_FROM(k)) for k in handles), default=0)


def known_exists(store: Any, key: str) -> bool:
    """Une personne qu'elle connaît seulement (un nom dont on lui a parlé, un expéditeur d'un téléphone) existe tant
    que son journal garde quelque chose sous sa clé (ADR 0351) : ce qu'on lui a dit d'elle, ce qu'elle a écrit sur
    le téléphone de quelqu'un — qu'elle en soit le sujet ou seulement la source —, même si sa mémoire n'en tient
    plus rien d'actif. L'index des sujets du journal : ce que l'oubli atteint, et rien d'autre. Un expéditeur que le
    téléphone ne nomme pas (« phone:<empreinte>: ») existe par son empreinte ; un nom, par son nom."""
    if not is_known_only(key) or store is None:
        return False
    if not (sender_digest(key) if key.startswith(PHONE_PREFIX) else known_label(key)):
        return False
    return key in store.subjects(key)


def awaits(s: IdentityState, store: Any, key: str) -> bool:
    """Cette clé attend-elle encore quelqu'un : libre, et — pour un nom — sa mémoire en garde quelque chose d'actif
    (``free_names``, comme la file) ; pour un expéditeur du téléphone, tant que son journal le nomme."""
    if key in s.names:
        return False
    return key in free_names(s, store) if key.startswith(NAMED) else known_exists(store, key)


def _named_exists(ctx: InspectContext, key: str) -> bool:
    return known_exists(ctx.store, key)


def canonical(s: IdentityState, frame: Frame, ctx: InspectContext, key: str) -> str | None:
    """La clé de personne d'une clé ou d'une adresse ; ``None`` si inconnue."""
    key = key.strip()
    if not key or is_internal(key):
        return None
    if is_known_only(key):
        return key if _named_exists(ctx, key) else None
    person = frame.get(c.PERSON(key))
    return person if person in people(s, frame) else None


def _why_owner(s: IdentityState, frame: Frame, person: str) -> str:
    owners = set(declared_owners(frame))
    for k in handles_of(s, person) or (person,):
        h = s.handles.get(k)
        if h is not None and h.authenticated and h.operator:
            return f"compte d'opérateur authentifié ({k})"
        if k in owners and (h is None or proves_owner(k, h, owners)):
            return f"moyen de communication déclaré propriétaire ({k})"
    return ""


def name_aliases(s: IdentityState, person: str) -> tuple[str, ...]:
    """Les clés « connue seulement de nom » (``name:alice``) qui ne peuvent désigner
    qu'elle : un nom qu'aucune autre personne connue ne porte. Oublier la personne
    les oublie aussi ; un homonyme les garde (on ne sait pas de qui on parlait)."""
    names = {known_as(s, person)} | {s.handles[k].name for k in handles_of(s, person) if k in s.handles}
    others = [fold(known_as(s, p)) for p in s.by_person.keys() if p != person]
    out: set[str] = set()
    for name in names:
        folded = " ".join(fold(name).split())
        if not folded or folded.startswith(NAMED):
            continue
        first = folded.split()[0]
        # le nom complet : personne d'autre ne le porte (ni un prénom seul qui pourrait être lui)
        if not any(o == folded or o == first for o in others):
            out.add(f"{NAMED}{folded}")
        # le prénom : personne d'autre n'a ce prénom
        if not any(o.split()[:1] == [first] for o in others if o):
            out.add(f"{NAMED}{first}")
    # les clés qu'un opérateur lui a reliées (« l'Alice dont Bob parlait », c'était elle) : à elle, sans conteste
    out |= set(aliases_of(s, person))
    return tuple(sorted(out))


def presumed_mentions(s: IdentityState, store: Any, person: str) -> tuple[str, ...]:
    """Les mentions (``name:<portée>:<nom>``) que l'identité présume être elle (ADR 0075) : la seule personne
    connue de ce nom. Oublier la personne les oublie aussi — dans le doute, on oublie plus, jamais moins ; un
    homonyme connu, et la présomption tombe (on ne sait pas de qui on parlait)."""
    if store is None:
        return ()
    # l'index des sujets du journal : une mention n'est pas seulement « à propos de » — elle tient une opinion
    # (``holder``), elle a raconté (``source``, ``told_by``), on lui a promis ; tout ce qui la désigne s'oublie
    worn = worn_names(s)
    return tuple(k for k in store.subjects(NAMED) if presumed(s, k, worn) == person)


# ── Les noms qui attendent quelqu'un ──────────────────────────────────────

#: le paramètre de la fiche d'une personne qui y pose le formulaire « C'est la personne dont on lui a parlé »,
#: pré-rempli de ce nom (``?nom=name:carol``)
NAMING_PARAM = "nom"
#: l'action « Ce n'est pas elle » (``actions.py``)
DISMISS = "identity.ecarter_nom"
#: la borne haute des clés « connue seulement de nom » : ``name:`` ≤ clé < ``name;`` (l'index par personne de la
#: mémoire se lit par plage)
_NAMED_END = "name;"
#: ce qu'un nom rattache à une personne : souvenirs, croyances, moments de sa vie
NAMED_KINDS = (memory_c.EPISODE_MEMORY, memory_c.BELIEF, memory_c.EVENT)
_KINDS_FR = {memory_c.EPISODE_MEMORY: ("souvenir", "souvenirs"), memory_c.BELIEF: ("croyance", "croyances"),
             memory_c.EVENT: ("moment de sa vie", "moments de sa vie")}
_SENSITIVITY_FR = {Sensitivity.NONE: ("sans rien sur autrui", "sans rien sur autrui"),
                   Sensitivity.ANODYNE: ("anodin", "anodins"), Sensitivity.PERSONAL: ("personnel", "personnels"),
                   Sensitivity.CONFIDENCE: ("confidence", "confidences")}


@dataclass(frozen=True, slots=True)
class Waiting:
    """Un nom dont on lui a parlé, encore libre (``name:carol``), et une personne connue qui le porte."""

    name: str
    person: str
    #: les autres personnes connues qui le portent aussi
    homonyms: tuple[str, ...] = ()


def _free(s: IdentityState, store: Any, lo: str, hi: str) -> list[str]:
    a, i = memory_c.KNOWLEDGE_ABOUT, memory_c.KNOWLEDGE
    # un intervalle de clés (``name:`` ≤ clé < ``name;``) : comparé en binaire sur les deux moteurs
    rows = store.query_mind(
        select(a.c.person).distinct().select_from(a.join(i, i.c.id == a.c.item))
        .where(a.c.person >= lo, a.c.person < hi, i.c.status == memory_c.ACTIVE_STATUS,
               i.c.kind.in_(list(NAMED_KINDS))))
    return sorted({str(k) for (k,) in rows} - set(s.names))


def free_names(s: IdentityState, store: Any) -> list[str]:
    """Les noms dont on lui a parlé (``name:carol``, ``name:<portée>:carol``) qu'aucun opérateur n'a encore reliés,
    triés : ceux dont sa mémoire garde un souvenir, une croyance ou un moment de sa vie actif. Lu dans le magasin, en
    lecture seule (l'index par personne de la mémoire), jamais dans une autre faculté ; la file « Noms à relier »
    (``waiting_names``) le lit."""
    return _free(s, store, NAMED, _NAMED_END)


def waiting_names(s: IdentityState, store: Any) -> list[Waiting]:
    """Les noms dont on lui a parlé, encore libres (``free_names``), qu'une personne connue porte : un couple par
    personne, sauf ceux qu'un opérateur a écartés ; les arrivées les plus récentes d'abord."""
    free = free_names(s, store)
    if not free:
        return []
    worn = worn_names(s)
    out: list[Waiting] = []
    for key in free:
        found = bearers(s, key, worn)
        gone = s.dismissed.get(key, ())
        out += [Waiting(key, p, tuple(o for o in found if o != p)) for p in found if p not in gone]
    out.sort(key=lambda w: (-first_seen_of(s, w.person, 0), w.name, w.person))
    return out


def naming_ref(s: IdentityState, name: str, person: str, text: str = "") -> Ref:
    """La fiche de la personne, le formulaire « C'est la personne dont on lui a parlé » pré-rempli de ce nom."""
    return Ref("subject", f"person/{person}", text or known_as(s, person),
               (("onglet", "synthese"), (NAMING_PARAM, name)))


def _named_items(store: Any, keys: Sequence[str]) -> dict[str, list[tuple[str, int, bool, tuple[str, ...], int]]]:
    """Ce que sa mémoire garde sous ces noms, par nom : (sorte, sensibilité, secret, qui le lui a confié, quand)."""
    if not keys:
        return {}
    a, i = memory_c.KNOWLEDGE_ABOUT, memory_c.KNOWLEDGE
    rows = store.query_mind(
        select(a.c.person, i.c.kind, i.c.sensitivity, i.c.secret, i.c.told_by, i.c.born_at)
        .select_from(a.join(i, i.c.id == a.c.item))
        .where(a.c.person.in_(list(keys)), i.c.status == memory_c.ACTIVE_STATUS, i.c.kind.in_(list(NAMED_KINDS))))
    out: dict[str, list[tuple[str, int, bool, tuple[str, ...], int]]] = {}
    for key, kind, sensitivity, secret, told_by, born_at in rows:
        try:
            told = tuple(str(h) for h in json.loads(told_by or "[]") if h)
        except (TypeError, ValueError):
            told = ()
        out.setdefault(str(key), []).append((str(kind), int(sensitivity), bool(secret), told, int(born_at)))
    return out


def _counted(n: int, words: tuple[str, str]) -> str:
    return f"{n} {words[0] if n == 1 else words[1]}"


def _told(s: IdentityState, ctx: InspectContext, items: Sequence[tuple[str, int, bool, tuple[str, ...], int]]) -> str:
    """Qui lui en a parlé, combien, depuis quand (« Alice, 3 éléments, depuis … »)."""
    by: dict[str, list[int]] = {}
    for _kind, _level, _secret, told, at in items:
        for who in {root_person(s, h) for h in told} or {""}:
            by.setdefault(who, []).append(at)
    return " ; ".join(
        f"{known_as(s, who) if who else 'elle-même (vécu, observé)'}, {_counted(len(ats), ('élément', 'éléments'))}, "
        f"depuis {_when(ctx, min(ats))}" for who, ats in sorted(by.items(), key=lambda kv: (-len(kv[1]), kv[0]))) \
        or "—"


def _what(items: Sequence[tuple[str, int, bool, tuple[str, ...], int]]) -> str:
    kinds = Counter(item[0] for item in items)
    return " · ".join(_counted(kinds[k], _KINDS_FR[k]) for k in NAMED_KINDS if kinds[k]) or "—"


def _how_sensitive(items: Sequence[tuple[str, int, bool, tuple[str, ...], int]]) -> str:
    levels = Counter(item[1] for item in items)
    out = " · ".join(_counted(n, _SENSITIVITY_FR.get(level, (str(level), str(level))))
                     for level, n in sorted(levels.items()))
    secrets = sum(1 for item in items if item[2])
    if secrets:
        out += f" (dont {_counted(secrets, ('secret', 'secrets'))} : un secret ne quitte jamais son confident)"
    return out or "—"


def _also(s: IdentityState, key: str, others: Sequence[str]) -> str:
    """Les homonymes, dits pour qu'un opérateur choisisse en connaissance de cause."""
    gone = s.dismissed.get(key, ())
    listed = ", ".join(f"{known_as(s, o)} ({_where(s, handles_of(s, o))}{', écartée' if o in gone else ''})"
                       for o in others[:5])
    return (f"Une autre personne qu'elle connaît porte aussi ce nom : {listed}. Rien ne dit de laquelle on lui "
            "parlait : choisis toi-même, sur la fiche de la bonne.")


def _closeness_fr(frame: Frame, person: str) -> str:
    if not is_identifiable(person):
        return "—"
    return CLOSENESS_FR.get(frame.get(social_c.CLOSENESS(person)), CLOSENESS_FR[social_c.STRANGER])


def _when(ctx: InspectContext, at: int, never: str = "jamais") -> str:
    return ctx.when(at) if at else never


# ── Les fiches : en-têtes et recherche ────────────────────────────────────


@IDENTITY.subject("person", label="Personne", plural="Personnes", forgettable=True, icon="☺")
def _person_head(s: IdentityState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    person = canonical(s, frame, ctx, key)
    if person is None:
        return None
    if is_known_only(person):
        # ses autres clés (reliées à elle par un opérateur) : oublier la personne les oublie aussi
        if person.startswith(NAMED):
            return Head(person, known_as(s, person),
                        "Connue seulement de nom : on lui a parlé d'elle, elle ne lui a jamais écrit.",
                        badges=(Badge("de nom seulement", "muted"),), aliases=aliases_of(s, person))
        return Head(person, known_as(s, person),
                    "Connue par un téléphone : elle y lit ses messages, elle ne lui a jamais écrit.",
                    badges=(Badge("par un téléphone", "muted"),), aliases=aliases_of(s, person))
    handles = handles_of(s, person)
    main = principal(s, person)
    owner = frame.get(c.IS_OWNER(person))
    first = first_seen_of(s, person, 0)
    relation = _closeness_fr(frame, person)
    if not is_identifiable(person):
        subtitle = "Une connexion de passage : rien de durable ne s'y attache."
    else:
        subtitle = relation[:1].upper() + relation[1:]
        subtitle += " · propriétaire" if owner else ""
        subtitle += f" — connue depuis {ctx.when(first)}" if first else ""
    badges: list[Badge] = []
    if owner:
        badges.append(Badge("propriétaire", "info"))
    badges.append(Badge(f"liée · {len(handles)} moyens de communication", "ok") if len(handles) > 1 else Badge("non liée", "muted"))
    facts: list[tuple[str, Cell]] = [("moyens de communication", len(handles))]
    if main is not None:
        h = s.handles[main]
        view = view_of(s, main, frame.now)
        private, _public = disclosures(frame, main, h)
        badges.append(Badge(f"en privé : {LEVEL_WORDS.get(private.level, '?')}", LEVEL_TONE.get(private.level, "")))
        facts += [("canal principal", f"{h.channel or '—'} · {TRUST_SHORT[h.trust]}"),
                  ("certitude", view_certainty(view))]
    if not is_identifiable(person):
        badges.append(Badge("jetable", "muted"))
    facts += [("proximité", relation), ("vue pour la première fois", _when(ctx, first, "—")),
              ("dernier message reçu", _when(ctx, _last_from(frame, handles)))]
    # ses adresses, et les noms qui ne désignent qu'elle : oublier la personne les oublie tous — et ce que l'annuaire
    # lit d'elle par ses fiches reliées (ses identifiants Teams, ses adresses, ses noms racontés : ADR 0298)
    aliases = tuple(dict.fromkeys((*handles, *name_aliases(s, person), *presumed_mentions(s, ctx.store, person),
                                   *directory_aliases(s, ctx, person))))
    return Head(person, known_as(s, person), subtitle, tuple(badges), tuple(facts[:6]), aliases)


def directory_aliases(s: IdentityState, ctx: InspectContext, person: str) -> tuple[str, ...]:
    """Ce que l'annuaire (le port ``contacts``) garde sous les fiches reliées à cette personne : ses identifiants
    Teams et ses adresses (``teams:``, ``mail:``) — oublier la personne atteint aussi ce que Teams et le courrier
    gardaient sous eux (ADR 0298). Une clé de sa mémoire (un nom dont on lui a parlé, un expéditeur du téléphone)
    n'en est que si le registre la range sous cette personne (ADR 0351) : une fiche peut tenir, sur une preuve ou
    par le juge, la clé de quelqu'un d'autre — l'oubli ne suit que l'identité, jamais l'annuaire seul."""
    port = ctx.ports.get("contacts") if ctx.ports is not None else None
    if port is None or not person:
        return ()
    out: list[str] = []
    for cid in port.links().get(person, ()):
        sheet = port.sheet(cid)
        if sheet is not None:
            out += [k for k in subject_aliases(((i.kind, i.value) for i in sheet.identifiers),
                                               ctx.store.subjects if ctx.store is not None else None)
                    if not is_known_only(k) or root_person(s, k) == person]
    return tuple(out)


def directory_page(s: IdentityState, ports: Mapping[str, Any] | None, store: Any, person: str) -> Any | None:
    """La fiche de l'annuaire qui est la page de cette personne qu'elle connaît seulement (ADR 0359) : elle tient une
    de ses clés, n'est reliée à personne qui lui parle, et la personne qu'elle montre est celle-ci (``shown_person``,
    la règle de la fiche et de l'oubli). Sa fiche du registre mène alors à elle, et chacune de ses clés s'y détache
    (« Détacher », dans « Ce qui l'identifie ») ; ``None`` : sa fiche du registre reste la sienne (« Détacher un
    nom »)."""
    port = ports.get("contacts") if ports is not None else None
    if port is None or not is_known_only(person):
        return None
    subjects = store.subjects if store is not None else None
    for key in keys_of(s, person):
        for sheet in _sheets_holding(port, key):
            if sheet.kind == ORG or sheet.person:
                continue
            _keys, shown = shown_person(((i.kind, i.value) for i in sheet.identifiers), subjects,
                                        lambda k: root_person(s, k))
            if shown == person:
                return sheet
    return None


def _sheets_holding(port: Any, key: str) -> list[Any]:
    out = []
    for kind, value in key_identifiers(key) if is_known_only(key) else ():
        cid = port.contact_of(kind, value)
        sheet = port.sheet(cid) if cid else None
        if sheet is not None:
            out.append(sheet)
    return out


def written_as(s: IdentityState, ports: Mapping[str, Any] | None, store: Any, key: str) -> str:
    """Le nom d'une clé tel que l'annuaire l'écrit (« Léa », jamais la forme repliée de sa clé, « Lea ») : pour une
    personne qu'elle connaît seulement, celui de sa page de l'annuaire (``directory_page``), sinon celui de la fiche
    qui tient cette clé ; sinon, et pour quelqu'un qui lui parle, ``known_as``."""
    port = ports.get("contacts") if ports is not None else None
    person = root_person(s, key)
    if port is not None and is_known_only(key) and is_known_only(person):
        page = directory_page(s, ports, store, person) if person == key else None
        named = [x.name for x in ([page] if page is not None else _sheets_holding(port, key)) if x.name]
        if named:
            return str(named[0])
    return known_as(s, key)


def detach_where(s: IdentityState, ports: Mapping[str, Any] | None, store: Any, key: str) -> str:
    """Où se détache cette clé, dit dans une phrase : dans « Ce qui l'identifie » de la fiche de l'annuaire de la
    personne qu'elle désigne quand cette fiche est sa page (``directory_page``), sinon sur sa fiche du registre."""
    if directory_page(s, ports, store, root_person(s, key)) is not None:
        return "« Détacher », dans « Ce qui l'identifie » de sa fiche,"
    return "« Détacher un nom », sur sa fiche,"


@IDENTITY.search("person")
def _search_people(s: IdentityState, frame: Frame, ctx: InspectContext, text: str, limit: int) -> list[Found]:
    q = fold(text)
    found: list[tuple[int, str, Found]] = []
    for person, handles in people(s, frame).items():
        name = known_as(s, person)
        if q and q not in fold(name) and q not in fold(person) and not any(q in fold(k) for k in handles):
            continue
        found.append((_last_from(frame, handles), person, Found(person, name, _where(s, handles))))
    found.sort(key=lambda x: (-x[0], x[1]))
    offset = max(0, ctx.int_param("_offset", 0))
    return [f for _last, _key, f in found[offset:offset + limit]]


def _where(s: IdentityState, handles: Sequence[str]) -> str:
    """Par où on la connaît, en mots (un compte, un compte extérieur…) : ce qui distingue deux homonymes sans
    montrer de clé brute."""
    words: list[str] = []
    for key in handles:
        h = s.handles.get(key)
        if h is None:
            continue
        word = kind_of(h)
        if word not in words:
            words.append(word)
    return " · ".join(words) or "déclarée (sans moyen de communication vu)"


@IDENTITY.subject("handle", label="Moyen de communication", plural="Moyens de communication", icon="◎")
def _handle_head(s: IdentityState, frame: Frame, ctx: InspectContext, key: str) -> Head | None:
    h = s.handles.get(key.strip())
    if h is None:
        return None
    handle = key.strip()
    view = view_of(s, handle, frame.now)
    if view.bound:
        subtitle = f"Parle pour {known_as(s, view.person)} (lié par {VIA_FR.get(h.via, h.via or '?')})."
    elif view.name:
        subtitle = f"Parle pour {view.name}, et n'est relié à personne d'autre."
    else:
        subtitle = "Relié à personne : rien ne dit encore qui écrit d'ici."
    badges = [Badge(TRUST_SHORT[h.trust], TRUST_TONE[h.trust]),
              Badge(f"certitude {view_certainty(view)}",
                    "ok" if view.certainty >= privacy.POLICY.private_threshold else "muted"),
              Badge("lié", "ok") if view.bound else Badge("non lié", "muted")]
    if view.claim:
        badges.append(Badge(f"revendique « {view.claim} »", "warn"))
    if frame.get(c.SPEAKS_AS_OWNER(handle)):
        badges.append(Badge("droits de propriétaire", "info"))
    elif frame.get(c.IS_OWNER(view.person)):
        badges.append(Badge("propriétaire, sans ses droits ici", "warn"))
    if view.bound and view.via == c.VIA_CORROBORATED:
        badges.append(Badge("liaison à confirmer", "warn"))
    if not is_identifiable(handle):
        badges.append(Badge("jetable", "muted"))
    facts: tuple[tuple[str, Cell], ...] = (
        ("canal", h.channel or "—"), ("clé", Text(handle, "mono")),
        ("parle pour", person_ref(s, view.person)),
        ("vue pour la première fois", _when(ctx, h.first_seen, "—")),
        ("dernier message reçu", _when(ctx, frame.get(transcript_c.LAST_FROM(handle)))),
        ("joignable d'elle-même", reach_fr(h)),
    )
    return Head(handle, handle_label(s, handle), subtitle, tuple(badges), facts)


@IDENTITY.search("handle")
def _search_handles(s: IdentityState, frame: Frame, ctx: InspectContext, text: str, limit: int) -> list[Found]:
    q = fold(text)
    ordered = sorted(s.handles.items(), key=lambda kv: (-kv[1].first_seen, kv[0]))
    out: list[Found] = []
    skip = max(0, ctx.int_param("_offset", 0))
    for key, h in ordered:
        if q and q not in fold(key) and q not in fold(h.name):
            continue
        if skip:
            skip -= 1
            continue
        # la clé d'un compte (« user_2 ») est interne, et le titre dit déjà « compte » : sa seule confiance ; une vraie
        # adresse (un mail, un numéro) reste, c'est ce qui distingue deux moyens de communication
        trust = TRUST_SHORT[h.trust]
        out.append(Found(key, handle_label(s, key), trust if key.startswith(ACCOUNT_PREFIX) else f"{key} · {trust}"))
        if len(out) >= limit:
            break
    return out


# ── Le verdict ────────────────────────────────────────────────────────────


def _stored(h: Handle) -> tuple[float, str]:
    """Le point de départ du verdict, tel que la faculté le lit."""
    if h.authenticated:
        return privacy.VERIFIED, "session authentifiée : le compte est prouvé"
    if h.person:
        return h.certainty, f"liée par {VIA_FR.get(h.via, h.via or '?')}"
    if h.trust is ChannelTrust.ACCOUNT:
        return privacy.CEILINGS[h.trust], "reliée à personne d'autre, et un compte stable prouve sa continuité"
    return 0.0, "reliée à personne d'autre, mais rien ne prouve la continuité de qui écrit"


def verdict_steps(h: Handle, effective: float) -> list[tuple[str, str, str]]:
    stored, why = _stored(h)
    floor, ceiling = privacy.FLOORS[h.trust], privacy.CEILINGS[h.trust]
    raised = max(stored, floor)
    capped = min(raised, ceiling)
    bound = bool(h.person)
    steps = [("certitude enregistrée", certainty_fr(stored, bound=bound), why),
             ("plancher du canal", num_fr(floor, 2),
              f"relevée de {num_fr(stored, 2)} à {num_fr(raised, 2)}" if raised > stored
              else "déjà au-dessus : inchangée"),
             ("plafond du canal", num_fr(ceiling, 2),
              f"le plafond mord : {num_fr(raised, 2)} ramenée à {num_fr(capped, 2)}" if capped < raised
              else "sous le plafond : inchangée"),
             ("certitude effective", certainty_fr(effective, bound=bound), "celle qui vaut sur ce canal")]
    if abs(capped - effective) > 1e-9:
        steps.append(("écart", num_fr(capped, 2), "le calcul pas à pas ne retombe pas sur la lecture de la faculté"))
    bar = privacy.POLICY.private_threshold
    steps.append(("barre de divulgation", num_fr(bar, 2),
                  "atteinte" if effective >= bar else "pas atteinte : rien de personnel sur autrui"))
    return steps


def why_level(certainty: float, trust: ChannelTrust, *, closeness: str, warmth: float, public: bool) -> str:
    """Pourquoi ce niveau — dans l'ordre des règles de ``privacy.disclosable``."""
    pol = privacy.POLICY
    if trust is ChannelTrust.INTERNAL:
        return "pas une personne : toute sa mémoire"
    if trust is ChannelTrust.PUBLIC:
        return "canal public : rien ne prouve qui écrit, donc jamais plus qu'anodin, à aucune certitude"
    if public:
        return "audience publique : d'autres lisent, donc jamais plus qu'anodin, à aucune certitude"
    if certainty < pol.private_threshold:
        return (f"certitude {num_fr(certainty, 2)} sous la barre ({num_fr(pol.private_threshold, 2)}) : "
                "anodin seulement")
    rank = privacy.closeness_rank(closeness)
    link = (f"pour elle, {CLOSENESS_FR.get(closeness, closeness or CLOSENESS_FR[social_c.STRANGER])} ; "
            f"chaleur {num_fr(warmth, 2)}")
    warm = warmth >= pol.warmth_min and rank >= privacy.CLOSENESS_RANK[social_c.ACQUAINTANCE]
    if not (rank >= privacy.CLOSENESS_RANK[social_c.FRIEND] or warm):
        return (f"aucun lien assez fort ({link}) : anodin — une amitié, un lien proche, ou une connaissance pour "
                f"qui elle a une chaleur d'au moins {num_fr(pol.warmth_min, 2)} ouvrirait le personnel")
    if certainty >= pol.confidence_threshold and rank >= privacy.CLOSENESS_RANK[social_c.CLOSE]:
        return (f"un lien proche, et une certitude d'au moins {num_fr(pol.confidence_threshold, 2)} ({link}) : le "
                "personnel sur autrui ; jusqu'aux confidences d'une personne qu'elle connaît (elles se sont parlé "
                "ensemble, ou cette personne l'a nommée) — être proche d'elle ne suffit pas")
    return (f"un lien ({link}) ouvre le personnel ; les confidences demandent un lien proche et une certitude d'au "
            f"moins {num_fr(pol.confidence_threshold, 2)}")


def why_file(certainty: float, trust: ChannelTrust, *, public: bool) -> str:
    if public or trust in (ChannelTrust.PUBLIC, ChannelTrust.INTERNAL):
        return "fermée : jamais en public, à aucune certitude"
    if trust is ChannelTrust.AUTHENTICATED:
        return "ouverte : la session prouve qui écrit"
    if certainty >= privacy.POLICY.private_threshold:
        return "ouverte : la certitude atteint la barre"
    return "fermée : la certitude n'atteint pas la barre"


def _opens(frame: Frame, handle: str, h: Handle, view: c.IdentityView) -> Table:
    closeness, warmth = stance(frame, handle, view.person)
    private, public = disclosures(frame, handle, h)
    rows = []
    for label, d, flag in (("en privé", private, False), ("en public", public, True)):
        # comme le fait : un canal public rend toute audience publique
        audience_public = flag or h.trust is ChannelTrust.PUBLIC
        rows.append((label, LEVEL_WORDS.get(d.level, "?"),
                     why_level(view.certainty, h.trust, closeness=closeness, warmth=warmth, public=audience_public),
                     LEVEL_WORDS.get(d.witness_level, "?"), LEVEL_WORDS.get(d.tied_level, "?"),
                     LEVEL_WORDS.get(d.untied_level, "?"), LEVEL_WORDS.get(d.veiled_level, "?"),
                     why_file(view.certainty, h.trust, public=audience_public)))
    return Table(("audience", "sur autrui", "pourquoi", "si la personne est concernée",
                  "sur quelqu'un qu'elle connaît",
                  # ce qui se dit sans lien prouvé (ADR 0092), et sans nommer personne (ADR 0091)
                  Column("sa vie, sans lien", hint="ce qu'elle sait de la vie de quelqu'un, dit nommément à qui n'a "
                                                   "aucun lien prouvé avec lui : l'anodin"),
                  Column("sans nommer personne", hint="à qui n'a aucun lien connu avec la personne : jamais un secret"),
                  "sa propre fiche"), tuple(rows), title="Ce que ça ouvre")


def _verdict(frame: Frame, handle: str, h: Handle, view: c.IdentityView) -> list[Block]:
    return [Table(("étape", "valeur", "pourquoi"), tuple(verdict_steps(h, view.certainty)), title="Le verdict, pas à pas"),
            _opens(frame, handle, h, view)]


def owner_here(s: IdentityState, frame: Frame, handle: str, h: Handle, person: str) -> str:
    """Les droits de propriétaire de qui écrit par cette adresse, et pourquoi (ou pourquoi pas)."""
    if not frame.get(c.IS_OWNER(person)):
        return "non"
    why = _why_owner(s, frame, person) or "par un autre de ses moyens de communication"
    if frame.get(c.SPEAKS_AS_OWNER(handle)):
        how = "" if not h.person else " ; un opérateur a relié ce moyen de communication"
        return f"oui — {why}{how} (jamais dans un salon public)"
    if h.trust not in (ChannelTrust.ACCOUNT, ChannelTrust.AUTHENTICATED):
        return f"la personne l'est ({why}), mais rien ne prouve qui écrit d'ici : pas ses droits"
    return (f"la personne l'est ({why}), mais ce moyen de communication a été relié par "
            f"{VIA_FR.get(h.via, h.via or '?')} : pas ses droits tant qu'un opérateur ne l'a pas reliée")


def _handle_fields(s: IdentityState, frame: Frame, handle: str, h: Handle, view: c.IdentityView) -> Fields:
    return Fields((
        ("clé", Text(handle, "mono")), ("nom", view.name or "—"), ("canal", h.channel or "—"),
        ("confiance du canal", TRUST_FR.get(h.trust, str(h.trust))),
        ("vue pour la première fois", When(h.first_seen) if h.first_seen else "—"),
        ("connue depuis (tous ses moyens de communication)", When(view.first_seen) if view.first_seen else "—"),
        ("compte authentifié", "oui" if h.authenticated else "non"),
        ("joignable d'elle-même", reach_fr(h)),
        ("parle pour", person_ref(s, view.person)),
        ("droits de propriétaire", owner_here(s, frame, handle, h, view.person)),
        ("jetable", "non" if is_identifiable(handle) else "oui : aucune mémoire durable ne s'y attache"),
    ), title="Le moyen de communication", columns=2)


def _used(mark: str) -> str:
    if mark.startswith("item:"):
        return f"élément de mémoire n°{mark[5:]}"
    return EVIDENCE_FR.get(mark, mark)


def _claim(s: IdentityState, h: Handle, view: c.IdentityView, ctx: InspectContext) -> list[Block]:
    claim = h.claim
    if claim is None:
        return [Note("Aucune revendication en attente.", tone="muted")]
    target: Cell = person_ref(s, claim.target) if claim.target else "plusieurs personnes portent ce nom"
    certainty = privacy.effective(claim.certainty, h.trust)
    bar = privacy.POLICY.private_threshold
    ttl = privacy.POLICY.pending_claim_ttl_days * 86_400_000_000
    blocks: list[Block] = [Fields((
        ("nom revendiqué", f"« {claim.name} »"), ("personne visée", target),
        ("certitude de la revendication", certainty_fr(certainty)),
        ("vers la barre", Meter(certainty / bar if bar else 0.0, f"{num_fr(certainty, 2)} / {num_fr(bar, 2)}",
                                "ok" if certainty >= bar else "")),
        ("preuves déjà comptées", ", ".join(_used(u) for u in claim.used) or "—"),
        ("premières preuves de recoupement",
         ", ".join(f"élément n°{x.item}{' (détail rare)' if x.rare else ''}" for x in claim.hints) or "aucune"),
        ("depuis", When(claim.at)),
        ("s'éteint", When(claim.at + ttl) if view.claim else "déjà éteinte"),
        ("état", "active" if view.claim else "éteinte (jamais confirmée à temps)"),
    ), title="Revendication en cours", columns=2)]
    if view.claim and claim.target and claim.target != view.handle:
        missing = max(0.0, bar - certainty)
        blocks.append(Note(
            f"Il manque {num_fr(missing, 2)} pour atteindre la barre. Ce qui peut la confirmer : ce que seule "
            f"{known_as(s, claim.target)} pouvait savoir, recoupé sur deux messages différents (jamais celui où "
            f"la personne se présente), dont un avec un détail rare — un nom propre, un nombre, une date "
            f"(+{num_fr(privacy.EVIDENCE[c.SHARED_MEMORY], 2)}) ; un opérateur qui s'en porte garant "
            f"(+{num_fr(privacy.EVIDENCE[c.VOUCHED], 2)}) ; ou qui relie directement ce moyen de communication "
            f"(certitude {num_fr(privacy.BOUND, 2)}). Le plafond du canal reste "
            f"{num_fr(privacy.CEILINGS[h.trust], 2)}. Une liaison "
            "par recoupement reste « à confirmer » : le fil de ses autres moyens de communication lui reste fermé tant qu'un opérateur "
            "ne l'a pas confirmée.", title="Pour la confirmer"))
    elif view.claim and claim.target == view.handle:
        blocks.append(Note(f"Elle se donne un autre nom que celui sous lequel elle la connaît : rien ne change tant "
                           f"que rien ne le confirme (« {claim.name} » ne délie ni ne renomme ce moyen de communication).",
                           tone="muted", title="Un autre nom"))
    return blocks


def _describe_event(e: Event[Any], s: IdentityState) -> tuple[str, str]:
    data = e.data
    if e.type.name == c.CLAIMED.name:
        target = data.target
        if target is None:
            aim = "plusieurs personnes portent ce nom"
        elif target == data.handle:
            aim = "personne d'autre ne le porte : la personne se présente"
        else:
            aim = f"vise {known_as(s, str(target))}"
        where = " (en public)" if data.public else ""
        return "revendication", f"« {data.name} » — {aim}{where}"
    if e.type.name == c.EVIDENCE.name:
        kind = str(data.kind)
        weight = privacy.EVIDENCE.get(kind, privacy.COUNTER_EVIDENCE.get(kind, 0.0))
        detail = f"{EVIDENCE_FR.get(kind, kind)} ({num_fr(weight, 2, signed=True)})"
        name = _said(data.name, data.legacy_name)
        if name:
            detail += f" — nom « {name} »" if name != FORGOTTEN else f" — nom {FORGOTTEN}"
        if data.item is not None:
            detail += f" — élément de mémoire n°{data.item}" + (" (détail rare)" if data.rare else "")
        note = _said(data.note, data.legacy_note)
        if note:
            detail += f" — {note}"
        return "preuve", detail
    person = data.person
    if person is None or person == data.handle:
        return "liaison", "déliée"
    return "liaison", f"reliée à {known_as(s, str(person))}"


_KIND_TONE = {"revendication": "warn", "preuve": "info", "liaison": "ok"}


def _said(content: Any, legacy: str = "") -> str:
    """Un texte du registre : gardé à part (« (oublié) » une fois oublié), ou en clair
    pour une preuve d'avant la version 2."""
    if content is None:
        return legacy
    text = getattr(content, "text", None)
    return text if text is not None else FORGOTTEN


def _ledger(s: IdentityState, handle: str, ctx: InspectContext) -> Block:
    """Le registre des raisons de croire (ou de ne plus croire), relu au
    journal. Le nom démenti et la note sont gardés à part : oubliés, ils se
    lisent « (oublié) ». L'opérateur qui a agi est lu dans l'audit de la console.
    On lit une ligne de plus que la page : « plus anciens » n'est offert que s'il
    en reste vraiment."""
    if ctx.journal is None:
        return Note("Le magasin n'est pas disponible : le registre des preuves ne peut pas être relu.", tone="muted")
    before = ctx.int_param("avant", 0) or None
    found = ctx.events((c.CLAIMED, c.EVIDENCE, c.LINKED), MAX_LEDGER + 1, where=("handle", handle), before=before)
    more = len(found) > MAX_LEDGER
    found = found[:MAX_LEDGER]
    operators: dict[int, str] = {}
    if any(str(getattr(e.data, "by", "")) == "operator" for e in found):
        for op in ctx.events((rt.OPERATED,), 200, where=("subject", handle)):
            for seq in op.data.seqs:
                operators[int(seq)] = str(op.data.by)
    rows = []
    for e in found:
        label, detail = _describe_event(e, s)
        by = str(getattr(e.data, "by", ""))
        who = BY_FR.get(by, by) or "le noyau"
        if e.seq in operators:  # l'opératrice par son nom ; sa clé seulement si elle n'en a pas
            who = f"{who} ({known_as(s, operators[e.seq])})"
        message = getattr(e.data, "message", None)
        rows.append(Row((Ref("event", str(e.seq), str(e.seq)), When(e.at), Badge(label, _KIND_TONE.get(label, "")),
                         detail, who, Ref("event", str(message), f"message {message}") if message is not None
                         else "—")))
    pager = Pager(older=(("avant", str(found[-1].seq)),)) if more else Pager()
    return Table((Column("n°", "fit"), Column("quand", "fit"), "sorte", "détail", "par", "message"), tuple(rows),
                 title="Registre des preuves (les plus récentes d'abord)", pager=pager,
                 empty="aucune revendication, preuve ni liaison")


def _handles_table(s: IdentityState, frame: Frame, ctx: InspectContext, handles: Sequence[str], *, title: str,
                   empty: str) -> Table:
    """Ces adresses, toutes, par pages."""
    page, pager = paginate([k for k in handles if k in s.handles], ctx.pager(HANDLES_PAGE, size=PAGE))
    rows = []
    for k in page:
        o = s.handles[k]
        view = view_of(s, k, frame.now)
        rows.append(Row((handle_ref(s, k), o.channel or "—", Badge(TRUST_SHORT[o.trust], TRUST_TONE[o.trust]),
                         view_certainty(view), "non liée" if not o.person else VIA_FR.get(o.via, o.via or "?"),
                         f"« {view.claim} »" if view.claim else "—",
                         When(o.first_seen) if o.first_seen else "—",
                         When(last) if (last := frame.get(transcript_c.LAST_FROM(k))) else "jamais",
                         Text(k, "mono")),
                        href=handle_ref(s, k)))
    return Table(("moyen de communication", "canal", "confiance", Column("certitude", detail=True),
                  Column("liée par", detail=True), Column("revendique", detail=True),
                  Column("vue pour la première fois", detail=True), "dernier message", Column("clé", detail=True)),
                 tuple(rows), title=title, empty=empty, pager=pager)


# ── Fiche d'une personne ──────────────────────────────────────────────────


def _person_of(s: IdentityState, frame: Frame, ctx: InspectContext) -> tuple[str | None, list[Block]]:
    key = ctx.subject or ctx.param("person")
    if not key:
        return None, [Note("Ouvre la fiche d'une personne : Personnes, puis la personne.", tone="muted")]
    person = canonical(s, frame, ctx, key)
    if person is None:
        return None, [Note(f"Personne inconnue : « {key} ».", tone="muted")]
    return person, []


def _naming(s: IdentityState, ctx: InspectContext, person: str) -> list[Block]:
    """Venue d'une ligne « Noms qui attendent quelqu'un » (``?nom=name:carol``) : le formulaire « C'est la personne
    dont on lui a parlé », pré-rempli de ce nom, avec la même confirmation ; « Ce n'est pas elle » à côté.

    Le formulaire n'est posé que là où il est offert : un nom libre attend (``free_names``, comme l'offre de
    ``actions.py``). Un nom dont sa mémoire ne garde plus rien d'actif (un moment de sa vie fini, une croyance
    remplacée) n'attend plus personne, et le dit ; un nom déjà relié ailleurs, quand plus rien n'attend, dit comment
    le libérer — jamais un titre de section sans formulaire (audit du 2026-11-05, C3-08)."""
    key = ctx.param(NAMING_PARAM)
    if not key.startswith(NAMED) or key == person or not _named_exists(ctx, key):
        return []  # un expéditeur du téléphone se relie de sa fiche à lui (« C'est la même personne que… »)
    said = known_as(s, key)
    current = s.names.get(key)
    if root_person(s, key) == person:
        return [Note(f"« {said} », {how_known(key)}, c'est {known_as(s, person)} : ce qu'elle en sait s'y "
                     "rattache.", tone="ok")]
    free = free_names(s, ctx.store)
    if not current and key not in free:
        # rien d'actif sous ce nom : la file ne le propose plus, et le relier n'y rattacherait rien
        return [Note(f"« {said} » n'attend plus d'être relié : sa mémoire n'en garde plus rien d'actif.",
                     tone="muted")]
    if not free:
        # « C'est la personne dont on lui a parlé » n'est offerte que si un nom attend encore (``actions.py``) : ce
        # nom-ci, déjà relié, se libère d'abord sur la fiche de celle qu'il désigne
        # une personne qu'elle connaît seulement qui a sa page dans l'annuaire : chaque clé s'y détache (ADR 0359)
        where = detach_where(s, ctx.ports, ctx.store, key)
        return [Note(f"« {said} » désigne aujourd'hui {known_as(s, current)} : {where} le libère ; il pourra alors se "
                     "relier ici.", tone="muted")]
    items: list[Block] = []
    if current:
        items.append(Note(f"« {said} » désigne aujourd'hui {known_as(s, current)} : le relier ici l'en détache.",
                          tone="warn"))
    others = [p for p in bearers(s, key) if p != person]
    if others:
        items.append(Note(_also(s, key, others), tone="warn"))
    dismissed = person in s.dismissed.get(key, ())
    if dismissed:
        items.append(Note("Un opérateur a dit que ce n'était pas elle : la console ne le propose plus. Le relier "
                          "reste possible.", tone="muted"))
    items.append(ActionSlot("identity.nommer", (("name", said), ("key", key)),
                            title="C'est la personne dont on lui a parlé"))
    # « Ce n'est pas elle » écarte une suggestion de la file : elle ne propose qu'un nom, porté par qui lui parle
    if not dismissed and key.startswith(NAMED) and person in s.by_person:
        items.append(Toolbar((ActionSlot(DISMISS, (("name", key), ("person", person)), title="Ce n'est pas elle",
                                         presentation="button"),), title="Sinon"))
    known = (f"Quelqu'un lui a parlé d'une « {said} »" if key.startswith(NAMED)
             else f"Elle lit sur un téléphone les messages d'une « {said} »")
    return [Section(f"« {said} », {how_known(key)}", tuple(items), description=(
        f"{known}, sans la savoir {known_as(s, person)}. Si c'est elle, ce qu'elle en sait s'y rattache — chacun "
        "garde qui le lui a confié, et ce qui ne se répète pas reste tu. Rien n'est relié tant que tu n'as pas "
        "confirmé."))]


def _also_known(s: IdentityState, person: str) -> list[Block]:
    """Les clés de sa mémoire reliées à cette personne (ADR 0351), de proche en proche : sous quels noms on lui en a
    parlé, sous lesquels elle la lit sur un téléphone, et à quoi chacune a été reliée. Chacune mène à sa fiche ;
    « Détacher un nom » sépare celles reliées directement à elle."""
    keys = aliases_of(s, person)
    if not keys:
        return []
    direct = set(bound_to(s, person))
    rows = tuple(Row((Ref.subject("person", k, f"« {known_as(s, k)} »"), how_known(k),
                      "à elle" if k in direct else f"à « {known_as(s, s.names.get(k, k))} »",
                      "l'annuaire, d'office" if k in s.joined else "un opérateur", Text(k, "mono")))
                 for k in keys)
    return [Table(("nom", "comment elle la connaît", "reliée", "par", Column("clé", detail=True)), rows,
                  title="C'est aussi elle",
                  caption="Elle retrouve ensemble ce qu'elle sait sous ces noms. Aucun souvenir n'est réécrit, et "
                          "rien ne s'ouvre de plus à personne : seul un nom dont on lui a parlé, relié à quelqu'un "
                          "qui lui parle, est su d'elle. L'annuaire relie d'office deux personnes qu'elle connaît "
                          "seulement quand une de ses fiches les réunit. « Détacher un nom » sépare.")]


def _bearing(s: IdentityState, key: str, store: Any) -> list[Block]:
    """Sur la fiche d'une clé de sa mémoire : la personne à qui on l'a reliée, ou celles qui lui parlent et portent
    ce nom (une suggestion). Pour un nom dont on lui a parlé, la ligne mène à la fiche de la personne, où un
    opérateur le relie ; un nom dont sa mémoire ne garde plus rien d'actif n'attend plus (``free_names``, comme la
    file). Un expéditeur du téléphone se relie d'ici : « C'est la même personne que… »."""
    current = s.names.get(key)
    if current:
        how = ("l'annuaire, d'office : une de ses fiches les réunit" if key in s.joined else "un opérateur")
        return [Fields((("c'est", person_ref(s, root_person(s, key))), ("reliée à", person_ref(s, current)),
                        ("par", how)), title="Reliée")]
    waits = awaits(s, store, key)
    named = key.startswith(NAMED)
    gone = s.dismissed.get(key, ())
    rows = []
    for p in bearers(s, key):
        first = first_seen_of(s, p, 0)
        badge = (Badge("écartée", "muted") if p in gone else Badge("à décider", "warn") if waits
                 else Badge("rien à relier", "muted"))
        rows.append(Row((person_ref(s, p), _where(s, handles_of(s, p)), When(first) if first else "—", badge),
                        href=naming_ref(s, key, p) if waits and named else None))
    caption = ("Jamais relié d'une ressemblance de nom : « C'est la même personne que… », sur cette fiche, la relie."
               if not named else
               "Jamais relié d'une ressemblance de nom : une ligne mène à la fiche de la personne, où un opérateur le "
               "relie (ou l'écarte)." if waits else
               "Jamais relié d'une ressemblance de nom. Sa mémoire ne garde plus rien d'actif sous ce nom : il "
               "n'attend plus d'être relié.")
    return [Table(("personne", "par où", "vue pour la première fois", "suggestion"), tuple(rows),
                  title="Qui porte ce nom", empty="personne qui lui parle ne porte ce nom", caption=caption)]


@IDENTITY.inspect("synthese", title="Synthèse", subject="person", order=10,
                  description="Qui c'est, à quel point elle en est sûre, et ce qu'elle peut lui dire.")
def _synthesis(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    person, blocks = _person_of(s, frame, ctx)
    if person is None:
        return blocks
    if is_known_only(person):
        how = ("Connue seulement de nom : quelqu'un lui a parlé d'elle, mais elle ne lui a jamais écrit."
               if person.startswith(NAMED) else
               "Connue par un téléphone : elle y lit ses messages, mais elle ne lui a jamais écrit.")
        return [Note(f"{how} Ce qu'elle en sait est dans sa mémoire.", tone="muted"), *_naming(s, ctx, person),
                Fields((("nom", known_as(s, person)), ("clé", Text(person, "mono")))), *_also_known(s, person),
                *_bearing(s, person, ctx.store)]
    blocks += _naming(s, ctx, person)
    handles = handles_of(s, person)
    owner = frame.get(c.IS_OWNER(person))
    why = _why_owner(s, frame, person)
    reachable = frame.get(c.REACHABLE(person))
    first = first_seen_of(s, person, 0)
    blocks.append(Fields((
        ("nom", known_as(s, person)), ("clé de personne", Text(person, "mono")),
        ("propriétaire", f"oui — {why}" if owner and why else "oui" if owner else "non"),
        ("connue depuis", When(first) if first else "—"),
        ("proximité", _closeness_fr(frame, person)),
        ("joignable d'elle-même", ", ".join(reachable) if reachable
         else "non : il faut que la personne écrive d'abord"),
    ), title="Qui", columns=2))
    blocks += _also_known(s, person)
    main = principal(s, person)
    if main is None:
        blocks.append(Note("Aucun moyen de communication connu : une propriétaire déclarée qui n'a encore jamais écrit.",
                           tone="muted"))
        return blocks
    h = s.handles[main]
    view = view_of(s, main, frame.now)
    blocks.append(Section("Ce qu'elle peut lui dire", (
        Fields((("moyen principal", handle_ref(s, main)), ("canal", f"{h.channel or '—'} · {TRUST_FR[h.trust]}"),
                ("certitude effective", view_certainty(view)),
                ("barre de divulgation", num_fr(privacy.POLICY.private_threshold, 2))), columns=2),
        _opens(frame, main, h, view),
    ), description="Sur son moyen de communication principal (celui dont le canal prouve le plus). Chacun a son verdict "
                   "pas à pas sur sa fiche."))
    # la liste de ses adresses vit dans l'onglet « Ce qui l'identifie » : ici, un renvoi (pas deux fois la table)
    blocks.append(Fields((("ses moyens de communication", Ref.subject("person", person, f"{len(handles)} : voir l'onglet "
                                                                          "Ce qui l'identifie", "adresses")),),
                         title="Ses moyens de communication"))
    return blocks


# « Ce qui l'identifie » (ADR 0298) : la console y ajoute les identifiants des fiches de l'annuaire reliées à elle
@IDENTITY.inspect("adresses", title="Ce qui l'identifie", subject="person", order=20,
                  description="Par où cette personne lui parle (son compte, son téléphone, sa boîte…), et comment "
                              "chacun a été relié à elle.")
def _person_handles(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    person, blocks = _person_of(s, frame, ctx)
    if person is None:
        return blocks
    if is_known_only(person):
        return [*blocks, Note("Elle ne lui parle pas : aucun moyen de communication, et aucun ne se relie à elle. "
                              "Si elle lui écrit un jour, « C'est la même personne que… », sur cette fiche, dira "
                              "que c'est elle.", tone="muted")]
    handles = handles_of(s, person)
    bound = sum(1 for k in handles if s.handles[k].person)
    claims = sum(1 for k in handles if view_of(s, k, frame.now).claim)
    blocks += [
        Stats((Stat(agree(len(handles), "moyen de communication", "moyens de communication"), len(handles)),
               Stat(agree(bound, "relié à elle", "reliés à elle"), bound, "par recoupement ou par un opérateur"),
               Stat(agree(claims, "revendication en attente", "revendications en attente"), claims))),
        _handles_table(s, frame, ctx, handles, title="Ses moyens de communication", empty="aucun moyen de communication connu"),
        # le champ « Personne » de « Relier » est un choix parmi les personnes connues : on y choisit un nom
        Note(f"Pour relier un autre moyen de communication à cette personne : ouvre sa fiche, puis « Relier », "
             f"et choisis {known_as(s, person)}.", tone="muted"),
    ]
    return blocks


# ── Fiche d'une adresse ───────────────────────────────────────────────────


def _handle_of(s: IdentityState, ctx: InspectContext) -> tuple[str, Handle | None, list[Block]]:
    handle = ctx.subject
    if not handle:
        return "", None, [Note("Ouvre la fiche d'un moyen de communication : Identités, puis le moyen de communication.", tone="muted")]
    h = s.handles.get(handle)
    if h is None:
        return handle, None, [Note(f"Moyen de communication inconnu : « {handle} ». Il n'a jamais été vu.", tone="muted")]
    return handle, h, []


@IDENTITY.inspect("verdict", title="Verdict", subject="handle", order=10,
                  description="Pourquoi ce moyen de communication ouvre ce qu'il ouvre, pas à pas.")
def _handle_verdict(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    handle, h, blocks = _handle_of(s, ctx)
    if h is None:
        return blocks
    view = view_of(s, handle, frame.now)
    return [_handle_fields(s, frame, handle, h, view), *_verdict(frame, handle, h, view)]


def _may_claim(s: IdentityState, key: str) -> bool:
    """Un moyen de communication authentifié prouve déjà qui écrit : aucune revendication n'y compte, l'onglet ne se montre pas."""
    h = s.handles.get(key)
    return h is None or not h.authenticated


@IDENTITY.inspect("revendication", title="Revendication", subject="handle", order=20,
                  shown=_may_claim, description="Qui elle dit être, et ce qui manque pour le croire.")
def _handle_claim(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    handle, h, blocks = _handle_of(s, ctx)
    if h is None:
        return blocks
    if h.authenticated:
        return [Note("Une session authentifiée prouve déjà qui écrit : aucune revendication n'y compte.",
                     tone="muted")]
    return _claim(s, h, view_of(s, handle, frame.now), ctx)


@IDENTITY.inspect("preuves", title="Preuves", subject="handle", order=30,
                  description="Chaque raison de croire, ou de ne plus croire.")
def _handle_evidence(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    handle, h, blocks = _handle_of(s, ctx)
    if h is None:
        return blocks
    return [_ledger(s, handle, ctx)]


@IDENTITY.inspect("autres", title="Ses autres moyens de communication", subject="handle", order=40,
                  description="Les autres moyens de communication de la même personne.")
def _handle_others(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    handle, h, blocks = _handle_of(s, ctx)
    if h is None:
        return blocks
    view = view_of(s, handle, frame.now)
    others = [k for k in handles_of(s, view.person) if k != handle]
    return [Fields((("personne", person_ref(s, view.person)),)),
            _handles_table(s, frame, ctx, others, title=f"Les autres moyens de communication {elided(known_as(s, view.person), 'de')}",
                           empty="aucun autre moyen de communication ne parle pour cette personne")]


# ── Les destinations ──────────────────────────────────────────────────────

SEARCH = Param("q", "nom ou moyen de communication", placeholder="Alice…")
#: la confiance du canal, toujours posée (« toutes » : pas de filtre) : quatre choix, un bouton à choix à côté de la
#: recherche (ADR 0176)
ALL_TRUSTS = "toutes"
TRUSTS = Param("confiance", "confiance du canal", kind="select", default=ALL_TRUSTS,
               choices=((ALL_TRUSTS, "toutes"),
                        *((t.value, TRUST_SHORT[t]) for t in ChannelTrust if t is not ChannelTrust.INTERNAL)))


# L'annuaire se parcourt, sans filtre : on cherche quelqu'un depuis la vue d'ensemble de Personnes (son nom ou un
# moyen de communication), seule à chercher dans la destination (ADR 0176 : pas d'onglet qui répète un filtre).
@IDENTITY.inspect("personnes", title="Annuaire", section="personnes", order=10, params=[],
                  description="Chaque personne qu'elle connaît : ses moyens de communication, ses échanges et son lien "
                              "avec elle.")
def _people(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    everyone = people(s, frame)
    listed = sorted(((_last_from(frame, handles), person, handles) for person, handles in everyone.items()),
                    key=lambda x: (-x[0], x[1]))
    page, pager = paginate(listed, ctx.pager(size=PAGE))
    rows = []
    for last, person, handles in page:
        main = principal(s, person)
        h = s.handles.get(main) if main else None
        view = view_of(s, main, frame.now) if main else None
        closeness = frame.get(social_c.CLOSENESS(person)) if is_identifiable(person) else ""
        rows.append(Row((
            person_ref(s, person), len(handles),
            Badge(TRUST_SHORT[h.trust], TRUST_TONE[h.trust]) if h else "—",
            view_certainty(view) if view else "—",
            Badge(CLOSENESS_FR.get(closeness, "—"), "info" if closeness in (social_c.FRIEND, social_c.CLOSE) else "")
            if closeness else "—",
            Badge("propriétaire", "info") if frame.get(c.IS_OWNER(person)) else "",
            When(last) if last else "jamais",
            When(first) if (first := first_seen_of(s, person, 0)) else "—",
        ), href=person_ref(s, person)))
    return [
        Stats((Stat("personnes", len(everyone)),
               Stat("propriétaires", len(frame.get(c.OWNERS))),
               Stat("avec plusieurs moyens de communication", sum(1 for hs in everyone.values() if len(hs) > 1)))),
        Table((Column("personne", role="title"), Column("moyens de communication", "num"), Column("canal principal", detail=True), Column("certitude", detail=True),
               Column("proximité", role="badge"), Column("propriétaire", role="badge"), "dernier message reçu", Column("vue pour la première fois", detail=True)),
              tuple(rows), title="Personnes", pager=pager, layout="cards", empty="personne pour l'instant"),
    ]


@IDENTITY.inspect("annuaire", title="Moyens de communication", section="identites", order=10, params=[SEARCH, TRUSTS],
                  description="Chaque moyen de communication vu, ce qu'il prouve et ce qu'il ouvre ; une ligne mène à sa "
                              "fiche.")
def _directory(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    q = fold(str(ctx.value("q") or ""))
    trust = str(ctx.value("confiance") or ALL_TRUSTS)
    trust = "" if trust == ALL_TRUSTS else trust
    ordered = sorted(s.handles.items(), key=lambda kv: (-kv[1].first_seen, kv[0]))
    matched = [(k, h) for k, h in ordered
               if (not q or q in fold(k) or q in fold(h.name)) and (not trust or h.trust.value == trust)]
    page, pager = paginate(matched, ctx.pager(size=PAGE))
    rows = []
    for handle, h in page:
        view = view_of(s, handle, frame.now)
        private, public = disclosures(frame, handle, h)
        rows.append(Row((
            handle_ref(s, handle), h.channel or "—", Badge(TRUST_FR[h.trust], TRUST_TONE[h.trust]),
            view_certainty(view), person_ref(s, view.person),
            "oui" if frame.get(c.IS_OWNER(view.person)) else "non",
            f"« {view.claim} »" if view.claim else "—", disclosure_fr(private), disclosure_fr(public),
            When(h.first_seen) if h.first_seen else "—", Text(handle, "mono"),
        ), href=handle_ref(s, handle)))
    owners = ", ".join(known_as(s, p) for p in frame.get(c.OWNERS)) or "aucun"
    return [
        Stats((Stat("moyens de communication connus", len(s.handles)),
               Stat("liées à une autre personne", sum(1 for h in s.handles.values() if h.person)),
               Stat("revendications en attente", len(pending_claims(s, frame.now)), href=CLAIMS_QUEUE),
               Stat("propriétaires", owners),
               Stat("barre de divulgation", num_fr(privacy.POLICY.private_threshold, 2),
                    href=Ref.view("identity", "politique", "politique")))),
        Table(("moyen de communication", "canal", "confiance du canal", Column("certitude", detail=True), "parle pour",
               Column("propriétaire", detail=True), "revendique", Column("divulgation en privé", detail=True),
               Column("divulgation en public", detail=True), Column("vue pour la première fois", detail=True),
               Column("clé", detail=True)),
              tuple(rows), title="Moyens de communication", pager=pager,
              empty="aucun ne correspond" if q or trust else "aucun moyen de communication vu pour l'instant"),
    ]


def pending_claims(s: IdentityState, now: int) -> list[tuple[str, Handle]]:
    """Les revendications en attente (pas encore éteintes), de la plus récente à la plus ancienne."""
    out = [(k, h) for k, h in s.handles.items() if h.claim is not None and view_of(s, k, now).claim]
    return sorted(out, key=lambda kv: (-(kv[1].claim.at if kv[1].claim else 0), kv[0]))


def _claims_badge(s: IdentityState, frame: Frame) -> int:
    return len(pending_claims(s, frame.now))


# hors de la navigation : la file « À valider » la lit, et c'est là seulement qu'on en décide (ADR 0180)
@IDENTITY.inspect("revendications", title="Identités à confirmer", section="identites", hidden=True,
                  badge=_claims_badge,
                  description="Qui dit être quelqu'un d'autre, sans preuve encore : à confirmer, garantir ou "
                              "démentir depuis la fiche du moyen de communication.")
def _claims(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    pending = pending_claims(s, frame.now)
    page, pager = paginate(pending, ctx.pager(size=PAGE))
    bar = privacy.POLICY.private_threshold
    ttl = privacy.POLICY.pending_claim_ttl_days * 86_400_000_000
    rows = []
    for handle, h in page:
        claim = h.claim
        if claim is None:
            continue
        certainty = privacy.effective(claim.certainty, h.trust)
        rows.append(Row((
            handle_ref(s, handle, tab="revendication"), f"« {claim.name} »",
            person_ref(s, claim.target) if claim.target else Text("plusieurs personnes portent ce nom", "muted"),
            Badge(TRUST_SHORT[h.trust], TRUST_TONE[h.trust]),
            Meter(certainty / bar if bar else 0.0, f"{num_fr(certainty, 2)} / {num_fr(bar, 2)}"),
            ", ".join(_used(u) for u in claim.used) or "—", When(claim.at), When(claim.at + ttl),
        ), href=handle_ref(s, handle, tab="revendication")))
    return [Table(("moyen de communication", "nom revendiqué", "vise", "canal", "vers la barre", "preuves comptées", "depuis",
                   "s'éteint"), tuple(rows), title="Revendications en attente", pager=pager,
                  empty="aucune revendication en attente"),
            Note(f"Une affirmation seule ne franchit jamais la barre ({num_fr(bar, 2)}) ; une revendication jamais "
                 f"confirmée s'éteint au bout de {privacy.POLICY.pending_claim_ttl_days} jours.", tone="muted")]


def _names_badge(s: IdentityState, frame: Frame, ports: Mapping[str, Any]) -> tuple[int, str]:
    store = ports.get("store")
    if store is None:
        return 0, ""
    n = len(waiting_names(s, store))
    return n, agree(n, "nom dont on lui a parlé que porte quelqu'un qu'elle connaît",
                    "noms dont on lui a parlé que porte quelqu'un qu'elle connaît")


# hors de la navigation : la file « À valider » la lit, et c'est là seulement qu'on en décide (ADR 0180)
@IDENTITY.inspect("noms", title="Noms à relier", section="identites", hidden=True, badge=_names_badge,
                  description="On lui a parlé de quelqu'un avant de le connaître, et une personne qu'elle connaît "
                              "porte ce nom : à relier ou à écarter depuis la fiche de la personne. Rien n'est relié "
                              "d'une ressemblance de nom.")
def _waiting(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    if ctx.store is None:
        return [Note("Le magasin n'est pas disponible : sa mémoire ne peut pas être relue.", tone="muted")]
    found = waiting_names(s, ctx.store)
    page, pager = paginate(found, ctx.pager(size=PAGE))
    items = _named_items(ctx.store, sorted({w.name for w in page}))
    rows = []
    for w in page:
        said, mine = known_as(s, w.name), items.get(w.name, [])
        first = first_seen_of(s, w.person, 0)
        detail: list[Block] = [Note(_also(s, w.name, w.homonyms), tone="warn")] if w.homonyms else []
        detail += [Fields((("relier", naming_ref(s, w.name, w.person, f"la fiche de {known_as(s, w.person)}, le "
                                                                      "formulaire pré-rempli")),)),
                   Toolbar((ActionSlot(DISMISS, (("name", w.name), ("person", w.person)), title="Ce n'est pas elle",
                                       presentation="button"),),
                           title=f"« {said} » n'est pas {known_as(s, w.person)} ?")]
        rows.append(Row((
            f"« {said} »", _told(s, ctx, mine), _what(mine), _how_sensitive(mine), person_ref(s, w.person),
            _where(s, handles_of(s, w.person)), When(first) if first else "—",
            Badge("homonyme", "warn") if w.homonyms else "—",
        ), href=naming_ref(s, w.name, w.person), detail=tuple(detail)))
    return [
        Stats((Stat("noms qui attendent", len({w.name for w in found})),
               Stat("personnes proposées", len(found)),
               Stat("avec un homonyme", sum(1 for w in found if w.homonyms)))),
        Table(("nom dont on lui a parlé", "qui lui en a parlé", "ce qui attend", Column("sensibilité", detail=True),
               "personne qui le porte", Column("par où", detail=True), "vue pour la première fois", "homonyme"),
              tuple(rows), title="Noms qui attendent quelqu'un", pager=pager,
              empty="aucun nom dont on lui a parlé n'est porté par quelqu'un qu'elle connaît"),
        Note("Une ligne ne relie rien : elle mène à la fiche de la personne, où « C'est la personne dont on lui a "
             "parlé » est pré-rempli et demande ta confirmation. Ce qu'on lui en a dit s'y rattache alors — chacun "
             "garde qui le lui a confié. « Ce n'est pas elle » ne propose plus ce nom pour cette personne.",
             tone="muted"),
    ]


def _opens_at_best(trust: ChannelTrust) -> str:
    """Au mieux, sur ce canal (au plafond, une proche, en privé)."""
    ceiling = privacy.CEILINGS[trust]
    level = privacy.disclosable(ceiling, trust, closeness=social_c.CLOSE, witness=True)
    own = "peut s'ouvrir" if privacy.may_disclose_private(ceiling, trust) else "jamais ouverte"
    return f"{LEVEL_WORDS.get(level, '?')} · sa fiche {own}"


@IDENTITY.inspect("politique", title="Règles de divulgation", section="identites", order=30,
                  description="Ce qu'il faut de certitude pour qu'elle dise du personnel ou des confidences, et ce "
                              "que chaque canal peut prouver.")
def _policy(s: IdentityState, frame: Frame, ctx: InspectContext) -> list[Block]:
    pol = privacy.POLICY
    channels = tuple((Badge(TRUST_SHORT[t], TRUST_TONE[t]), TRUST_FR[t], num_fr(privacy.FLOORS[t], 2),
                      num_fr(privacy.CEILINGS[t], 2), _opens_at_best(t)) for t in ChannelTrust)
    levels = tuple((CERTAINTY_FR.get(name, name), num_fr(value, 2),
                    "atteint la barre" if value >= pol.private_threshold else "sous la barre")
                   for name, value in privacy.CERTAINTY_NAMES)
    weights = tuple((EVIDENCE_FR.get(kind, kind), Text(kind, "mono"), num_fr(w, 2, signed=True), "pour")
                    for kind, w in pol.evidence.items()) + \
        tuple((EVIDENCE_FR.get(kind, kind), Text(kind, "mono"), num_fr(w, 2), "contre")
              for kind, w in pol.counter_evidence.items())
    ranks = tuple((CLOSENESS_FR.get(k, k), Text(k, "mono"), rank) for k, rank in privacy.CLOSENESS_RANK.items())
    problem = pol.check()
    owners = declared_owners(frame)
    return [
        Table(("confiance", "ce que prouve le canal", "plancher", "plafond", "au mieux"), channels,
              title="Les canaux",
              caption="Le plancher relève la certitude, le plafond la borne : aucune conversation ne rend une "
                      "affirmation faite en public aussi sûre qu'une connexion."),
        Fields((("barre de divulgation (personnel sur autrui, sa propre fiche)", num_fr(pol.private_threshold, 2)),
                ("confidences (proche, en privé)", num_fr(pol.confidence_threshold, 2)),
                ("chaleur qui ouvre le personnel sans amitié", num_fr(pol.warmth_min, 2)),
                ("une revendication s'éteint après", f"{pol.pending_claim_ttl_days} jours")),
               title="Les barres", columns=2),
        Table(("degré", "certitude", "barre"), levels, title="Les degrés de certitude"),
        Table(("preuve", "clé", Column("poids", "num"), "sens"), weights, title="Le poids des preuves",
              caption="Une même sorte de preuve ne compte qu'une fois par revendication."),
        Table(("proximité", "clé", Column("rang", "num")), ranks, title="Les rangs de proximité"),
        Note("Calibration vérifiée : une affirmation seule reste sous la barre, affirmation et souvenir partagé "
             "l'atteignent." if problem is None else f"Calibration fausse : {problem}.",
             tone="ok" if problem is None else "danger", title="Calibration"),
        Fields((("déclarés dans les réglages", ", ".join(owners) or "aucun"),
                ("en vigueur (comptes d'opérateur compris)", ", ".join(known_as(s, p) for p in frame.get(c.OWNERS))
                 or "aucun")), title="Propriétaires"),
    ]
