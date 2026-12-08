"""Ce qu'un opérateur peut faire des identités depuis la console : relier une
adresse à une personne, confirmer une liaison par recoupement, la délier,
verser une preuve au registre, relier un nom dont on lui a parlé (ou écarter
la suggestion de la console), dire que deux personnes qu'elle connaît n'en
font qu'une (ADR 0351).

Chaque action rend des brouillons d'événements d'``identity`` (le moteur les
journalise comme venant de l'extérieur, avec l'audit qui nomme l'opérateur),
sous garde : la liaison que l'opérateur a vue n'a pas changé entre-temps. Une
action qui change la confiance annonce son issue — qui sera reconnue, qui en
recevra les droits de propriétaire — et demande qu'on la confirme. Une session
authentifiée prouve déjà qui écrit : on ne la relie à personne. Un refus se dit
champ par champ. Rien ici ne touche à sa mémoire.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import SimpleNamespace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from mika.contracts import identity as c
from mika.faculties.identity.faculty import (
    IDENTITY,
    Handle,
    IdentityState,
    aliases_of,
    bound_to,
    chain,
    denial_target,
    joined_under,
    known_as,
    owner_person,
    params,
    people,
    root_person,
    view_of,
    with_evidence,
)
from mika.faculties.identity.inspect import (
    certainty_fr,
    detach_where,
    free_names,
    how_known,
    known_exists,
    written_as,
)
from mika.kernel.events import Content
from mika.kernel.forms import Knob
from mika.kernel.frame import Frame
from mika.kernel.guards import Guard
from mika.kernel.operate import ActionContext, Done, Refused, confirm_first
from mika.vocab import privacy
from mika.vocab.people import (
    NAME_BEARING,
    clean_display_name,
    fold,
    is_ephemeral,
    is_identifiable,
    is_internal,
    is_known_only,
    known_label,
    named_label,
    same_name,
)

#: Les preuves qu'un opérateur peut verser (celles que le réducteur sait peser).
OPERATOR_EVIDENCE = (
    (c.VOUCHED, "je m'en porte garant (appuie sa revendication)"),
    (c.CONTRADICTED, "j'en doute (contredit sa liaison ou sa revendication)"),
    (c.DENIED, "ce n'est pas cette personne (démenti d'un nom)"),
)
NOTE_MAX = 200
CONFIRM_HELP = ("Exigé quand l'action change qui elle reconnaît ici : ce que la personne lui a confié s'ouvre (ou se "
                "referme), et parfois ses droits de propriétaire.")


def _handle(s: IdentityState, key: str) -> Handle | None:
    return s.handles.get(key) if key and not is_internal(key) else None


def _seen(handle: str) -> Guard:
    """L'opération ne vaut que si l'adresse est toujours dans l'état où l'opérateur l'a vue
    (sa personne, sa liaison, sa revendication, son nom)."""
    return Guard("adresse inchangée", reads=(c.PERSON(handle), c.IDENTITY(handle)))


def _declared(frame: Frame) -> frozenset[str]:
    return frozenset(params(frame.env.params_of("identity", frame.root)).owners)


def _rights(s: IdentityState, frame: Frame, handle: str, h: Handle, person: str) -> str:
    """Ce qu'une liaison d'opérateur vers ``person`` donnerait de droits à qui écrit d'ici."""
    if not owner_person(s, person, _declared(frame)):
        return ""
    if h.trust is privacy.ChannelTrust.ACCOUNT:
        return (f" {known_as(s, person)} est propriétaire : qui écrit d'ici en recevra les droits (forge, caméra, "
                "courrier, projets…), hors des salons publics.")
    return (f" {known_as(s, person)} est propriétaire, mais rien ne prouve qui écrit d'ici : ce moyen de "
            "communication n'en recevra pas les droits.")


# ── Relier ────────────────────────────────────────────────────────────────


class LinkArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person: Annotated[str, Field(min_length=1, max_length=80), Knob(
        label="Personne", subject="person", advanced=False,
        help="Sa clé (user_7, ext_42…) ou le nom sous lequel elle la connaît.")]
    confirmed: Annotated[bool, Knob(label="Je confirme", advanced=False, help=CONFIRM_HELP)] = False


#: le refus de ``_resolve`` quand personne qui lui parle ne porte ce nom
UNKNOWN_PERSON = "Personne inconnue."


def _resolve(s: IdentityState, frame: Frame, text: str) -> str:
    """La personne que l'opérateur désigne : une clé connue (ou une adresse,
    ramenée à sa personne), sinon un nom qu'une seule personne porte."""
    text = text.strip()
    known = people(s, frame)
    if text in known or text in s.handles:
        person = root_person(s, text)
    else:
        found = sorted(p for p in known if not p.startswith("name:") and same_name(text, known_as(s, p)))
        exact = [p for p in found if fold(known_as(s, p)) == fold(text)]
        found = exact if len(exact) == 1 else found
        if not found:
            raise Refused(UNKNOWN_PERSON, {"person": f"Aucune personne connue sous « {text} » (ni clé, ni nom)."})
        if len(found) > 1:
            listed = ", ".join(f"{known_as(s, p)} ({p})" for p in found[:5])
            raise Refused("Plusieurs personnes portent ce nom.",
                          {"person": f"Plusieurs personnes s'appellent ainsi : {listed}. Indique sa clé."})
        person = found[0]
    if is_internal(person) or is_ephemeral(person):
        raise Refused("Cette personne ne peut pas en porter d'autres.",
                      {"person": "Une connexion jetable ne peut pas porter une personne."})
    return person


def _can_link(s: IdentityState, frame: Frame, key: str) -> bool:
    h = _handle(s, key)
    return h is not None and is_identifiable(key) and not h.authenticated


def _link_initial(s: IdentityState, frame: Frame, key: str) -> dict[str, str]:
    """Relier un moyen de communication qui revendique quelqu'un : la personne qu'il vise, à confirmer d'un coup
    d'œil (rien quand plusieurs personnes portent le nom revendiqué)."""
    h = _handle(s, key)
    target = h.claim.target if h is not None and h.claim is not None else None
    return {"person": target} if target and target != key else {}


@IDENTITY.action("relier", title="Relier à une personne", args=LinkArgs, emits=[c.LINKED], subject="handle",
                 description="Ce moyen de communication parlera pour la personne choisie (certitude « liée ») : sa "
                             "mémoire, ses liens, sa fiche et son fil s'y attachent — et, sur un compte extérieur, les "
                             "droits d'une propriétaire. Jamais sur une session authentifiée : elle prouve déjà qui "
                             "écrit.",
                 confirm="Relier ce moyen de communication ? Il recevra tout ce que la personne choisie lui a "
                         "confié.",
                 available=_can_link, initial=_link_initial, order=10)
def _link(s: IdentityState, frame: Frame, args: LinkArgs, ctx: ActionContext) -> Done:
    handle = ctx.subject
    h = _handle(s, handle)
    if h is None:
        raise Refused("Moyen de communication inconnu.")
    if h.authenticated:
        raise Refused("Une session authentifiée prouve déjà qui écrit : on ne la relie à personne.")
    person = _resolve(s, frame, args.person)
    if person == handle:
        raise Refused("C'est elle-même.", {"person": "C'est déjà elle-même : choisis une autre personne."})
    if h.person == person and h.via == c.VIA_OPERATOR:
        raise Refused("Déjà relié.",
                      {"person": f"Ce moyen de communication parle déjà pour {known_as(s, person)}."})
    followers = sorted(k for k, o in s.handles.items() if o.person == handle)
    if followers:
        raise Refused("D'autres moyens de communication parlent pour lui.", {"person": (
            f"D'autres moyens de communication parlent pour lui ({', '.join(followers[:5])}) : relie-les "
            f"d'abord à {known_as(s, person)}, ou délie-les.")})
    outcome = f"« {handle} » parlera pour {known_as(s, person)} : ce que cette personne lui a confié s'y ouvre." + \
        _rights(s, frame, handle, h, person)
    if not args.confirmed:
        raise confirm_first(outcome)
    done = f"« {handle} » parle désormais pour {known_as(s, person)}."
    if owner_person(s, person, _declared(frame)) and h.trust is privacy.ChannelTrust.ACCOUNT:
        done += " Qui écrit d'ici en a les droits de propriétaire."
    return Done(drafts=(c.LINKED.draft(handle=handle, person=person, by="operator"),), message=done,
                guard=_seen(handle))


# ── Confirmer une liaison par recoupement ─────────────────────────────────


class ConfirmArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Annotated[bool, Knob(label="Je confirme", advanced=False, help=CONFIRM_HELP)] = False


def _can_confirm(s: IdentityState, frame: Frame, key: str) -> bool:
    h = _handle(s, key)
    return h is not None and bool(h.person) and h.via not in c.CONFIRMED_VIA and not h.authenticated


@IDENTITY.action("confirmer", title="Confirmer la liaison", args=ConfirmArgs, emits=[c.LINKED], subject="handle",
                 description="Elle a reconnu cette personne par ce qu'elle seule savait ; tant qu'un opérateur ne "
                             "l'a pas confirmé, son fil des autres moyens de communication lui reste fermé et elle "
                             "ne lui écrit pas d'elle-même par ici.",
                 confirm="Confirmer cette liaison ? Le fil de ses autres moyens de communication s'y ouvre.",
                 available=_can_confirm, order=15)
def _confirm(s: IdentityState, frame: Frame, args: ConfirmArgs, ctx: ActionContext) -> Done:
    handle = ctx.subject
    h = _handle(s, handle)
    if h is None or not h.person or h.via in c.CONFIRMED_VIA:
        raise Refused("Aucune liaison à confirmer sur ce moyen de communication.")
    outcome = (f"« {handle} » est bien {known_as(s, h.person)} : son fil des autres moyens de communication s'y "
               "ouvre, et elle pourra lui écrire d'elle-même par ici." + _rights(s, frame, handle, h, h.person))
    if not args.confirmed:
        raise confirm_first(outcome)
    return Done(drafts=(c.LINKED.draft(handle=handle, person=h.person, by="operator"),),
                message=f"Liaison confirmée : « {handle} » parle pour {known_as(s, h.person)}.", guard=_seen(handle))


# ── Délier ────────────────────────────────────────────────────────────────


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _can_unlink(s: IdentityState, frame: Frame, key: str) -> bool:
    h = _handle(s, key)
    return h is not None and bool(h.person)


@IDENTITY.action("delier", title="Délier", args=NoArgs, emits=[c.LINKED], subject="handle",
                 description="Ce moyen de communication ne parlera plus que pour lui-même ; sa revendication "
                             "éventuelle tombe aussi.",
                 confirm="Délier ce moyen de communication ? Ce que la personne lui avait confié se referme (et ses "
                         "droits de propriétaire, s'il en avait).",
                 available=_can_unlink, order=20)
def _unlink(s: IdentityState, frame: Frame, args: NoArgs, ctx: ActionContext) -> Done:
    handle = ctx.subject
    h = _handle(s, handle)
    if h is None or not h.person:
        raise Refused("Ce moyen de communication n'est relié à personne d'autre que lui-même.")
    return Done(drafts=(c.LINKED.draft(handle=handle, person=None, by="operator"),),
                message=f"« {handle} » ne parle plus pour {known_as(s, h.person)}.", guard=_seen(handle))


# ── Verser une preuve ─────────────────────────────────────────────────────


class EvidenceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Annotated[str, Knob(label="Preuve", choices=OPERATOR_EVIDENCE, advanced=False, order=10)] = c.VOUCHED
    name: Annotated[str, Field(max_length=40), Knob(
        label="Nom démenti", advanced=False, order=20, only=(("kind", (c.DENIED,)),),
        help="Le nom sous lequel elle la connaît, et qui n'est pas le sien.")] = ""
    note: Annotated[str, Field(max_length=NOTE_MAX), Knob(
        label="Raison", advanced=False, order=30,
        help="Quelques mots pour le registre. Gardée à part : l'oubli de la personne l'efface.")] = ""
    confirmed: Annotated[bool, Knob(label="Je confirme", advanced=False, order=40, help=CONFIRM_HELP)] = False

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        if value not in {k for k, _label in OPERATOR_EVIDENCE}:
            raise ValueError("preuve inconnue")
        return value


def _can_testify(s: IdentityState, frame: Frame, key: str) -> bool:
    h = _handle(s, key)
    return h is not None and not h.authenticated and bool(h.person or h.claim or h.name)


def _check(s: IdentityState, h: Handle, handle: str, args: EvidenceArgs, now: int) -> str:
    """Le nom démenti nettoyé ; refuse une preuve qui ne changerait rien."""
    view = view_of(s, handle, now)
    if args.kind == c.VOUCHED:
        claim = h.claim
        if not view.claim or claim is None or claim.target is None or claim.target == handle:
            raise Refused("Rien à garantir.", {"kind": "Aucune revendication en attente qui vise une personne "
                                                       "connue : rien à garantir."})
        if c.VOUCHED in claim.used:
            raise Refused("Déjà garantie.", {"kind": "Un opérateur s'en est déjà porté garant : une même preuve "
                                                     "ne compte qu'une fois."})
        return ""
    if args.kind == c.CONTRADICTED:
        if not (h.person or view.claim):
            raise Refused("Rien à contredire.", {"kind": "Elle ne dit être personne d'autre qu'elle-même : rien "
                                                         "à contredire."})
        return ""
    name = clean_display_name(args.name)
    if not name:
        raise Refused("Nom manquant.", {"name": "Indique le nom démenti."})
    names = [n for n in (h.name, h.claim.name if h.claim else "", known_as(s, h.person) if h.person else "") if n]
    if not any(same_name(name, n) for n in names):
        known = ", ".join(f"« {n} »" for n in names) or "aucun nom"
        raise Refused("Nom inconnu pour ce moyen de communication.", {"name": (
            f"Elle ne connaît pas ce moyen de communication sous ce nom ({known}) : un démenti n'y changerait "
            "rien.")})
    return name


def _outcome(s: IdentityState, before: Handle, after: Handle) -> str:
    if before.person and not after.person:
        return f"la liaison avec {known_as(s, before.person)} est défaite"
    if after.person and after.person != before.person:
        return f"la revendication est confirmée : il parle désormais pour {known_as(s, after.person)}"
    if before.person and after.certainty != before.certainty:
        return f"certitude de la liaison : {certainty_fr(before.certainty)} → {certainty_fr(after.certainty)}"
    if before.claim and after.claim is None:
        return "la revendication tombe"
    if before.claim and after.claim and after.claim.certainty != before.claim.certainty:
        low = privacy.effective(before.claim.certainty, before.trust)
        high = privacy.effective(after.claim.certainty, after.trust)
        return f"certitude de la revendication : {certainty_fr(low)} → {certainty_fr(high)}"
    if before.name and not after.name:
        return "elle ne lui prête plus ce nom"
    return "notée au registre"


def _heavy(s: IdentityState, before: Handle, after: Handle, handle: str) -> str:
    """L'issue d'une preuve qui change qui elle reconnaît ici, dite en clair (vide : rien de lourd)."""
    if after.person and after.person != before.person:
        return (f"« {handle} » sera lié à {known_as(s, after.person)} : ce que cette personne lui a confié "
                "s'y ouvrira (sans ses droits de propriétaire : seule « Relier » les donne).")
    if before.person and not after.person:
        return (f"« {handle} » ne parlera plus pour {known_as(s, before.person)} : ce que cette personne lui "
                "avait confié s'y refermera.")
    return ""


def _evidence_initial(s: IdentityState, frame: Frame, key: str) -> dict[str, str]:
    """Le nom qu'un démenti viserait : celui que ce moyen de communication revendique, sinon celui qu'elle lui prête
    (il ne compte que pour un démenti)."""
    h = _handle(s, key)
    if h is None:
        return {}
    name = h.claim.name if h.claim is not None else h.name
    return {"name": name} if name else {}


@IDENTITY.action("preuve", title="Verser une preuve", args=EvidenceArgs, emits=[c.EVIDENCE], subject="handle",
                 description="Une raison de croire ou de ne plus croire, pesée comme les autres : un opérateur "
                             "ne fait pas monter la confiance au-delà du plafond du canal.",
                 confirm="Verser cette preuve ? Elle peut relier ce moyen de communication à quelqu'un, ou l'en "
                         "délier.",
                 available=_can_testify, initial=_evidence_initial, order=30)
def _testify(s: IdentityState, frame: Frame, args: EvidenceArgs, ctx: ActionContext) -> Done:
    handle = ctx.subject
    h = _handle(s, handle)
    if h is None:
        raise Refused("Moyen de communication inconnu.")
    if h.authenticated:
        raise Refused("Une session authentifiée prouve déjà qui écrit : aucune preuve n'y change rien.")
    name = _check(s, h, handle, args, frame.now)
    note = " ".join(args.note.split())[:NOTE_MAX]
    denies = denial_target(h, name, frame.now, known_as(s, h.person) if h.person else "") \
        if args.kind == c.DENIED else ""
    about = tuple(p for p in (h.person, h.claim.target if h.claim else None) if p and p != handle)
    draft = c.EVIDENCE.draft(handle=handle, kind=args.kind, by="operator", denies=denies, about=about,
                             name=Content.of(name, level=int(privacy.Sensitivity.ANODYNE)) if name else None,
                             note=Content.of(note, level=int(privacy.Sensitivity.PERSONAL)) if note else None)
    after = with_evidence(h, SimpleNamespace(data=draft.data, at=frame.now))
    heavy = _heavy(s, h, after, handle)
    if heavy and not args.confirmed:
        raise confirm_first(heavy)
    return Done(drafts=(draft,), message=f"Preuve versée : {_outcome(s, h, after)}.", guard=_seen(handle))


# ── Un nom dont on lui a parlé : c'était elle ─────────────────────────────


class NameArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=60), Knob(
        label="Le nom sous lequel on lui en a parlé", advanced=False, order=10,
        help="Tel qu'on lui en parlait (« Alice », « Alice Martin ») : ce que les autres lui ont dit de « Alice » "
             "est désormais su d'elle — chacun garde qui le lui a confié, et ce qui ne se répète pas reste tu.")]
    confirmed: Annotated[bool, Knob(label="Je confirme", advanced=False, order=20, help=CONFIRM_HELP)] = False
    #: la mention exacte que la console propose (``name:<portée>:<nom>`` : l'« Alice » d'une conversation
    #: précise) ; vide, le nom tapé (``name:alice``)
    key: Annotated[str, Knob(label="Mention", widget="hidden")] = Field(default="", max_length=512)


def _named_key(name: str) -> str:
    """La clé « connue seulement de nom », comme la mémoire la forme (``name:alice martin``)."""
    return "name:" + " ".join(fold(clean_display_name(name)).split())


def _label(key: str) -> str:
    """Le nom d'une clé de sa mémoire, replié comme on le taperait : celui d'une mention, celui que le téléphone
    écrit pour un expéditeur."""
    return named_label(key) if key.startswith("name:") else named_label(_named_key(known_label(key)))


def _mention(args: NameArgs) -> str:
    """La clé à relier : celle que la console propose — une mention (portée par sa conversation : sans elle, la
    liaison visait ``name:alice`` et laissait l'« Alice » dont on avait parlé à jamais sans personne, audit du
    2026-10-08) ou un expéditeur du téléphone (ADR 0351) —, sinon celle du nom tapé."""
    typed = _named_key(args.name)
    if not args.key:
        return typed
    key = args.key.strip()
    if not is_known_only(key) or _label(key) != named_label(typed):
        raise Refused("Mention inconnue.", {"name": f"« {args.name} » n'est pas le nom de cette mention."})
    return key


def _nameable(s: IdentityState, frame: Frame, key: str) -> bool:
    """Une personne à qui une clé de sa mémoire peut se relier : identifiable et une racine du registre — ni une
    adresse reliée à une autre, ni une clé elle-même reliée à quelqu'un. Une personne qu'elle connaît seulement en
    est une (ADR 0351)."""
    return is_identifiable(key) and root_person(s, key) == key


def _said(s: IdentityState, keys: Sequence[str]) -> str:
    shown = ", ".join(f"« {known_as(s, k)} »" for k in keys[:5])
    return shown + ("…" if len(keys) > 5 else "")


def _binding_outcome(s: IdentityState, key: str, target: str, said: str, ctx: ActionContext) -> str:
    """Ce que relier cette clé à cette personne changera, dit avant de confirmer : qui elle devient, ce qui la suit
    (les clés déjà réunies à elle), et ce que cela ouvre — rien, sauf un nom dont on lui a parlé relié à quelqu'un
    qui lui parle (ADR 0048). Ce qu'un téléphone a montré reste à qui l'a montré (ADR 0120). Où cela se défait ne se
    dit que là où c'est vrai (``detach_where``)."""
    person = root_person(s, target)
    who = written_as(s, ctx.ports, ctx.store, person)
    followers = aliases_of(s, key)

    def carried() -> str:
        return f" Ce qu'on avait réuni à « {said} » la suit : {_said(s, followers)}." if followers else ""

    if is_known_only(person):
        # la personne qu'elle connaît seulement qu'on réunit garde sa page : celle de l'annuaire si une fiche l'est
        undo = detach_where(s, ctx.ports, ctx.store, target)
        return (f"« {said} » et {who} seront une seule personne pour elle : elle retrouvera ensemble ce qu'elle sait "
                f"de l'une et de l'autre. Rien ne s'ouvre à personne, aucun souvenir n'est réécrit ; {undo} les sépare "
                f"(ADR 0359).{carried()}")
    # ce que l'annuaire avait relié d'office sous cette clé ne suit pas vers quelqu'un qui lui parle (ADR 0355)
    apart = joined_under(s, key)
    stay = {k for a in apart for k in (a, *aliases_of(s, a))}
    followers = tuple(k for k in followers if k not in stay)
    carried = carried()
    if apart:
        carried += (f" {_said(s, apart)}, que l'annuaire lui avait relié d'office, ne suit pas : relier à quelqu'un "
                    "qui lui parle est toujours ta décision.")
    moved = (key, *followers)
    parts = [f"« {said} », {how_known(key)}, sera {who} pour elle."]
    if any(k.startswith("name:") for k in moved):
        parts.append(f"Ce qu'on lui a dit de « {said} » sera su de {who} — chacun garde qui le lui a confié.")
    if any(not k.startswith("name:") for k in moved):
        parts.append(f"Ce qu'un téléphone lui a montré reste à qui l'a montré : rien n'en est dit à {who}, ni ne "
                     "passe pour ses propres mots.")
    return " ".join(parts) + carried


def _can_bind_name(s: IdentityState, frame: Frame, key: str, ports: Mapping[str, Any]) -> bool:
    """« C'est la personne dont on lui a parlé » n'est offerte que si au moins un nom dont on lui a parlé attend
    encore d'être relié (``free_names``, l'index de sa mémoire : les noms que lit la file « À valider ») : sans lui,
    l'action était en vue sur chaque fiche alors qu'elle n'avait rien à rattacher — c'est la file qui propose les
    noms et ouvre la fiche, le formulaire pré-rempli (ADR 0180 ; audit du 2026-11-05, C3-08). Dès qu'un nom attend,
    elle revient sur toute fiche qui s'y prête : relier un surnom que la file ne propose pas, ou un nom qu'un
    opérateur avait écarté, reste possible. Un nom déjà relié à quelqu'un, quand plus aucun n'attend, se libère
    d'abord (« Détacher un nom », sur la fiche de celle qu'il désigne). Un expéditeur du téléphone ne compte pas
    ici (ils attendent presque tous) : il se relie de sa fiche à lui, « C'est la même personne que… ». Sans
    magasin, l'offre ne dépend que de la personne, comme avant."""
    if not _nameable(s, frame, key):
        return False
    store = ports.get("store")
    return store is None or bool(free_names(s, store))


@IDENTITY.action("nommer", title="C'est la personne dont on lui a parlé", args=NameArgs, emits=[c.NAME_BOUND],
                 subject="person", available=_can_bind_name, order=40,
                 description="Quelqu'un lui avait parlé d'une « Alice » qu'elle ne connaissait pas : c'était cette "
                             "personne. Ce qu'on lui a dit d'elle s'y rattache (chacun garde qui le lui a confié). "
                             "Jamais deviné d'une ressemblance de nom : deux Alice ne se confondent pas d'elles-mêmes.",
                 confirm="Relier ce nom à cette personne ?")
def _bind_name(s: IdentityState, frame: Frame, args: NameArgs, ctx: ActionContext) -> Done:
    person = ctx.subject
    key = _mention(args)
    if key == "name:":
        raise Refused("Nom manquant.", {"name": "Indique le nom sous lequel on lui en a parlé."})
    if key == person:
        raise Refused("C'est elle-même.", {"name": f"« {args.name} » est déjà cette personne."})
    if root_person(s, key) == person:
        raise Refused("Déjà relié.", {"name": f"« {args.name} » désigne déjà {known_as(s, person)}."})
    if key in chain(s, person):
        raise Refused("Déjà la même personne.", {"name": f"{known_as(s, person)} est déjà reliée à « {args.name} »."})
    current = s.names.get(key)
    taken = f" Il désignait jusqu'ici {known_as(s, current)}." if current else ""
    outcome = _binding_outcome(s, key, person, args.name, ctx) + taken
    if not args.confirmed:
        raise confirm_first(outcome)
    return Done(drafts=(c.NAME_BOUND.draft(name=key, person=person, by="operator"),),
                message=f"« {args.name} », c'était {known_as(s, person)}.",
                guard=_bound_guard(key, person))


def _bound_guard(key: str, person: str) -> Guard:
    """Ce qu'une liaison a montré avant de confirmer : qui la clé désigne, ce qui la suit, qui la cible désigne. Un
    autre opérateur qui change l'un des trois entre-temps, et la confirmation ne vaut plus."""
    return Guard("nom inchangé", reads=(c.KNOWN(key), c.KEYS(key), c.KNOWN(person)))


class UnnameArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=60), Knob(
        label="Le nom à détacher", advanced=False, order=10,
        help="Un nom qu'on lui avait relié : ce qu'on a dit sous ce nom ne la désigne plus. Ce qui avait été réuni "
             "à ce nom part avec lui.")]
    #: une seule clé, quand plusieurs portent ce nom (l'« Arthur » d'une conversation précise) ; vide : toutes
    #: celles de ce nom
    key: Annotated[str, Knob(label="Clé", widget="hidden")] = Field(default="", max_length=512)


def _can_unname(s: IdentityState, frame: Frame, key: str) -> bool:
    return bool(bound_to(s, key))


@IDENTITY.action("denommer", title="Détacher un nom", args=UnnameArgs, emits=[c.NAME_BOUND], subject="person",
                 available=_can_unname, order=41,
                 description="Ce n'était pas elle : ce qu'on avait dit sous ce nom redevient « quelqu'un dont on lui "
                             "a parlé ». Ce qui avait été réuni à ce nom part avec lui.")
def _unbind_name(s: IdentityState, frame: Frame, args: UnnameArgs, ctx: ActionContext) -> Done:
    # les clés de ce nom reliées à elle directement (ou à l'une de ses adresses) : le nom tapé, celles des
    # conversations où on l'a nommée, celles des téléphones où elle écrit sous ce nom. Une clé reliée à l'une
    # d'elles la suit : la décision « ces deux-là sont la même personne » reste entière
    bound = bound_to(s, ctx.subject)
    label = named_label(_named_key(args.name))
    wanted = args.key.strip()
    keys = [k for k in bound if (k == wanted if wanted else _label(k) == label)]
    if not keys:
        listed = ", ".join(dict.fromkeys(f"« {_label(k)} »" for k in bound)) or "aucun"
        raise Refused("Nom inconnu.", {"name": f"Noms reliés à cette personne : {listed}."})
    return Done(drafts=tuple(c.NAME_BOUND.draft(name=k, person=None, by="operator") for k in keys),
                message=f"« {args.name} » ne désigne plus {known_as(s, ctx.subject)}.",
                guard=Guard("nom inchangé", reads=tuple(c.KNOWN(k) for k in keys)))


# ── Deux personnes qu'elle connaît n'en font qu'une (ADR 0351) ─────────────


class SameArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person: Annotated[str, Field(min_length=1, max_length=512), Knob(
        label="La même personne que", subject="person", advanced=False, order=10,
        help="La clé d'une personne (user_7, ou celle d'une autre personne qu'elle connaît seulement), ou le nom de "
             "quelqu'un qui lui parle.")]
    confirmed: Annotated[bool, Knob(label="Je confirme", advanced=False, order=20, help=CONFIRM_HELP)] = False


def _can_unite(s: IdentityState, frame: Frame, key: str) -> bool:
    """Sur la fiche d'une personne qu'elle connaît seulement, tant que sa clé ne désigne personne d'autre."""
    return is_known_only(key) and key not in s.names


def _known_as_said(s: IdentityState, store: Any, text: str, but: str) -> list[str]:
    """Les personnes qu'elle connaît seulement sous ce nom (leur clé au registre), sauf celle-ci : un nom tapé
    désigne aussi quelqu'un qui ne lui parle pas."""
    label = named_label(_named_key(text))
    if not label or store is None:
        return []
    found = {root_person(s, k) for prefix in NAME_BEARING for k in store.subjects(prefix) if _label(k) == label}
    return sorted(p for p in found if is_known_only(p) and p != but)


def _same_as(s: IdentityState, frame: Frame, store: Any, key: str, text: str) -> str:
    """La personne que l'opérateur désigne pour « la même que » : une clé de sa mémoire (telle qu'il la donne : la
    liaison se garde comme elle est dite), la clé ou le nom de quelqu'un qui lui parle, sinon le nom d'une seule
    autre personne qu'elle connaît seulement."""
    if is_known_only(text):
        if not known_exists(store, text):
            raise Refused("Personne inconnue.", {"person": "Son journal ne garde rien sous cette clé."})
        return text
    try:
        return _resolve(s, frame, text)
    except Refused as refused:
        if refused.message != UNKNOWN_PERSON:
            raise  # plusieurs personnes qui lui parlent portent ce nom, une connexion jetable : dit tel quel
        found = _known_as_said(s, store, text, root_person(s, key))
        if len(found) > 1:
            listed = ", ".join(f"{known_as(s, p)} ({p})" for p in found[:5])
            raise Refused("Plusieurs personnes portent ce nom.",
                          {"person": f"Elle en connaît plusieurs sous ce nom : {listed}. Indique sa clé."}) from None
        if not found:
            raise
        return found[0]


@IDENTITY.action("reunir", title="C'est la même personne que…", args=SameArgs, emits=[c.NAME_BOUND],
                 subject="person", available=_can_unite, order=42,
                 description="Elle connaît cette personne sans qu'elle lui parle (on lui en a parlé, un téléphone la "
                             "lui a montrée) : c'est la même que celle-ci — quelqu'un qui lui parle, ou une autre "
                             "personne qu'elle connaît seulement. Elle retrouve alors ensemble ce qu'elle sait de "
                             "l'une et de l'autre ; aucun souvenir n'est réécrit. Jamais deviné d'une ressemblance "
                             "de nom vers quelqu'un qui lui parle.",
                 confirm="Réunir ces deux personnes ?")
def _same_person(s: IdentityState, frame: Frame, args: SameArgs, ctx: ActionContext) -> Done:
    key = ctx.subject
    if not _can_unite(s, frame, key):
        raise Refused(f"Cette clé désigne déjà quelqu'un : {detach_where(s, ctx.ports, ctx.store, key)} la libère "
                      "d'abord.")
    target = _same_as(s, frame, ctx.store, key, args.person.strip())
    if key in chain(s, target) or root_person(s, target) == key:
        raise Refused("C'est elle-même.", {"person": "C'est déjà elle-même : choisis une autre personne."})
    said = written_as(s, ctx.ports, ctx.store, key)
    if not args.confirmed:
        raise confirm_first(_binding_outcome(s, key, target, said, ctx))
    return Done(drafts=(c.NAME_BOUND.draft(name=key, person=target, by="operator"),),
                message=f"« {said} », c'est {written_as(s, ctx.ports, ctx.store, root_person(s, target))}.",
                guard=_bound_guard(key, target))


class DismissArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Knob(label="Nom", widget="hidden")] = Field(min_length=len("name:") + 1, max_length=512)
    person: Annotated[str, Knob(label="Personne", widget="hidden")] = Field(min_length=1, max_length=80)


@IDENTITY.action("ecarter_nom", title="Ce n'est pas elle", args=DismissArgs, emits=[c.NAME_DISMISSED],
                 section="identites", order=45,
                 description="La console proposait de relier un nom dont on lui a parlé à cette personne : ce n'est "
                             "pas elle. Rien n'est relié ni délié ; ce couple ne sera plus proposé.",
                 confirm="Ne plus proposer ce nom pour cette personne ?")
def _dismiss_name(s: IdentityState, frame: Frame, args: DismissArgs, ctx: ActionContext) -> Done:
    key, person = args.name.strip(), args.person.strip()
    if not key.startswith("name:") or person not in s.by_person or not _nameable(s, frame, person):
        raise Refused("Suggestion inconnue : ni ce nom ni cette personne ne se proposent ici.")
    if s.names.get(key) == person:
        raise Refused(f"« {known_as(s, key)} » désigne déjà {known_as(s, person)} : « Détacher un nom », sur sa "
                      "fiche, défait la liaison.")
    if person in s.dismissed.get(key, ()):
        raise Refused(f"Déjà écartée : « {known_as(s, key)} » n'est plus proposé pour {known_as(s, person)}.")
    return Done(drafts=(c.NAME_DISMISSED.draft(name=key, person=person, by="operator"),),
                message=f"« {known_as(s, key)} » n'est plus proposé pour {known_as(s, person)}.",
                guard=Guard("nom inchangé", reads=(c.PERSON(key),)))
