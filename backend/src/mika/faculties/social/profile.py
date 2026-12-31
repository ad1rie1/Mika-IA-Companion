"""Se faire une idée de quelqu'un (théorie de l'esprit).

Quand assez de nouveau est su d'une personne (au plus une fois par jour), le
modèle (rôle ``profile``) relit ce qu'elle en sait — seulement ce qui ne
concerne qu'elle, et seulement de **première main** (la mémoire sait qui le
lui a dit) : ce que la personne lui a dit elle-même, ou ce que Mika a vécu
avec elle. Ce qu'un tiers lui a confié sur elle n'y entre jamais : une fiche
lue à la personne ne doit pas lui répéter ce que Bob a dit d'elle. Le modèle
dit qui elle est, comment lui parler, ce qui l'intéresse, ce qui est
délicat — des textes gardés à part, que l'oubli de la personne efface. La
proximité, elle, ne se juge pas : elle se vit (``faculty.lived``).

**Une fiche n'invente pas** (ADR 0055). Ce qu'elle dit de la situation de la
personne (en couple ou non, enfants, famille, travail, âge, où et avec qui
elle vit) doit se lire dans ce que le modèle a relu : sinon la proposition
tombe (la sonde réelle du 2026-10-03 avait écrit « Sam a 30 ans, célibataire »,
que personne n'avait dit). Se lire, pas se recopier (ADR 0153) : une seule de
ses notes doit en porter les mots de situation tels quels, les autres mots à
leur radical près, et la même négation. Ce qui l'intéresse, ce sont ses goûts, pas ses
tracas du moment (« sa santé dentaire », « son anniversaire »). Les matériaux
sont choisis par importance, sans les banalités (« allez j'y vais ») ni les
répliques de Mika recopiées par une extraction ancienne ; ce qui n'appartient
qu'à elles deux (un surnom) se vit dans leur registre, pas dans la fiche.

**Ce qui revient** (ADR 0377). Le même appel dit aussi ce qui revient chez la
personne (« Le lundi, il est souvent à plat. »), en citant les notes qui le
montrent : chacune lui est donnée avec son numéro et son jour. Le code ne garde
une tendance que si deux notes au moins, de deux jours différents, la portent.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from mika.contracts import identity as identity_c
from mika.contracts import memory as memory_c
from mika.contracts import self_ as self_c
from mika.contracts import social as c
from mika.faculties.social.faculty import SOCIAL, SocialState, params
from mika.kernel.clock import local_date_of_night
from mika.kernel.events import Content
from mika.kernel.faculty import CatchUp, schema_of
from mika.kernel.frame import Frame
from mika.kernel.language import COLON, also
from mika.ports.llm import LLMRequest, LLMResponse, Message, ToolDecl
from mika.vocab.circadian import day_fr
from mika.vocab.knowledge import knowns
from mika.vocab.lineage import admits
from mika.vocab.phrasebook import family, phrase
from mika.vocab.privacy import Sensitivity, private_to
from mika.vocab.words import banal, elided, fold, stems

TOOL_NAME = "record_profile"


class XTendance(BaseModel):
    """Ce qui revient chez la personne, et les numéros des notes qui le montrent."""

    # rien n'est borné ici : ce qui ne tient pas tombe plus loin (``recurring``), sans emporter la fiche
    model_config = ConfigDict(extra="ignore")

    texte: str = ""
    notes: list[int] = Field(default_factory=list)

    @field_validator("texte", mode="before")
    @classmethod
    def _text(cls, raw: Any) -> str:
        return raw if isinstance(raw, str) else ""

    @field_validator("notes", mode="before")
    @classmethod
    def _numbers(cls, raw: Any) -> list[int]:
        """Les numéros qui en sont (« 3 », 3) ; le reste est ignoré."""
        if not isinstance(raw, list):
            return []
        return [int(n) for n in raw
                if isinstance(n, int | str) and not isinstance(n, bool) and str(n).strip().isdigit()]


class XProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    resume: str = Field(min_length=3, max_length=900)
    ton: str = Field(default="", max_length=300)
    interets: list[str] = Field(default_factory=list)
    sujets_sensibles: list[str] = Field(default_factory=list)
    tendances: list[XTendance] = Field(default_factory=list)

    @field_validator("tendances", mode="before")
    @classmethod
    def _trends(cls, raw: Any) -> list[Any]:
        """Une liste mal formée ne fait pas perdre la fiche : ce qui n'est pas une tendance est ignoré."""
        return [t for t in raw if isinstance(t, dict)] if isinstance(raw, list) else []


def tool(name: str) -> ToolDecl:
    """L'outil de la fiche, au nom de celle qui la tient (celui de sa persona)."""
    return ToolDecl(TOOL_NAME, phrase("social.profile.tool", name=name), schema_of(XProfile))


def system(name: str, persona: str) -> str:
    """La consigne de la fiche, au nom de celle qui la tient (celui de sa persona : jamais écrit ici), puis qui elle
    est (``persona``, sa persona rendue : ``self.portrayed``, ADR 0153)."""
    intro = phrase("self.portrayed.intro", name=name, persona=persona)
    return phrase("social.profile.system", name=name) + "\n\n" + intro


_Record = TypeVar("_Record", bound=BaseModel)


def read_record(resp: LLMResponse, name: str, schema: type[_Record]) -> _Record | None:
    raw: Any = None
    for call in resp.tool_calls:
        if call.name == name:
            raw = dict(call.args)
            break
    if raw is None:
        match = re.search(r"\{.*\}", resp.text or "", re.DOTALL)
        if not match:
            return None
        try:
            raw = json.loads(match.group(0))
        except ValueError:
            return None
    try:
        return schema.model_validate(raw)
    except ValidationError:
        return None


def parse(resp: LLMResponse) -> XProfile | None:
    return read_record(resp, TOOL_NAME, XProfile)


#: au plus tant de caractères par élément d'une liste du profil : un goût se dit en quelques mots ; un sujet délicat
#: a besoin de sa phrase (« la discrétion sur ses données personnelles et celles de ses proches »)
SHORT = 60
SENSITIVE_WIDTH = 120


def _short(values: list[str], limit: int = 6, *, width: int = SHORT) -> tuple[str, ...]:
    """Une liste courte du profil : sans doublon, chaque élément tenu à ``width`` caractères — coupé à un mot
    entier et fini par « … », jamais au milieu d'un mot : « la discrétion sur ses données personnelles et celles
    de ses », lu dans son prompt, ne disait plus de qui."""
    out = []
    for v in values:
        v = " ".join(str(v).split())
        if len(v) > width:
            head = v[:width].rsplit(" ", 1)[0] if " " in v[:width] else v[:width - 1]
            v = head.rstrip(" ,;:'’") + "…"
        if v and v not in out:
            out.append(v)
    return tuple(out[:limit])


def _lines(values: Sequence[str]) -> Content | None:
    """Une liste courte, un élément par ligne, gardée à part (``None`` : vide)."""
    return Content.of("\n".join(values), level=int(Sensitivity.PERSONAL)) if values else None


def lines_of(text: str | None) -> tuple[str, ...]:
    return tuple(x.strip() for x in (text or "").splitlines() if x.strip())


#: ce qu'une fiche dit de la situation de quelqu'un, par domaine (replié) : un domaine que ses notes n'abordent pas,
#: la fiche n'en dit rien
SITUATION = {
    "couple": re.compile(r"\b(?:celibataire|en couple|mariee?s?|divorcee?s?|separee?s?|veuf|veuve|fiancee?s?|"
                         r"copain|copine|petite? amie?|compagnon|compagne|conjointe?|mari|epoux|epouse|sa femme|"
                         r"son homme|rupture|relation amoureuse"
                         + also(r"single|married|divorced|separated|widow(?:er|ed)?|engaged|fiancee?|boyfriend|"
                                r"girlfriend|partner|husband|wife|spouse|break-?up|in a relationship|dating") + r")\b"),
    "enfants": re.compile(r"\b(?:enfants?|fils|bebes?|enceinte|grossesse"
                          + also(r"child|children|kids?|sons?|daughters?|bab(?:y|ies)|pregnan\w*") + r")\b"),
    "famille": re.compile(r"\b(?:parents?|pere|mere|papa|maman|freres?|soeurs?|grands?-?parents?|"
                          r"grand-?(?:pere|mere)"
                          + also(r"father|mother|dad|mum|mom|brothers?|sisters?|grand(?:father|mother|ma|pa|dad)")
                          + r")\b"),
    "travail": re.compile(r"\b(?:metier|emploi|chomage|etudiante?s?|etudes|retraitee?|salariee?|profession\w*|"
                          r"travail\w*|boulot|bosse\w*|job|taf|collegues?|patron|bureau"
                          + also(r"work\w*|employed|unemployed|student|stud(?:y|ies|ying)|retired|employee|career|"
                                 r"colleagues?|coworkers?|boss|office") + r")\b"),
    "logement": re.compile(r"\b(?:vit (?:seule?|avec|en|a|chez)|habite\w*|appartement|appart|maison|colocation|"
                           r"coloc|demenag\w*|loge\w*"
                           + also(r"(?:live|living|lives) (?:alone|with|in|at)|apartment|flat|house|flatshare|"
                                  r"(?:room|flat|house)mates?|mov(?:e|ed|es|ing) (?:in|out|house|to)|rent(?:s|ing)?") + r")\b"),
}
#: un âge, qui doit être celui que ses notes disent (« 30 ans » ; pas « la trentaine » qu'elles ne disent pas)
_AGE = re.compile(r"\b(?:\d{1,3} ans|trentaine|quarantaine|vingtaine|cinquantaine|soixantaine|trentenaire|"
                  r"quarantenaire|cinquantenaire|jeune adulte"
                  + also(r"\d{1,3} years old|\d{1,3}-year-old|aged \d{1,3}|twenties|thirties|forties|fifties|sixties|"
                         r"young adult|middle-aged") + r")\b")
#: un intérêt qui n'est pas un goût : un tracas, un rendez-vous, un moment de sa vie (replié)
_WORRY = re.compile(r"\b(?:sante|dentaire|dentiste|medec\w*|medic\w*|docteur|veto|veterinaire|rendez|rdv|maladie|"
                    r"malade|hopital|operation|soins?|traitement|anniversaire|deuil|perte|examen|entretien|"
                    r"inquietude|soucis?|problemes?|stress|age"
                    + also(r"health|dental|dentist|doctor|medic\w*|vet|appointment|illness|ill|sick|hospital|surgery|"
                           r"treatment|birthday|anniversary|grief|loss|exam|interview|worr\w*|problems?") + r")\b")
#: tu, toi, ton… hors d'une citation : une réplique recopiée, pas une note sur la personne
_SECOND_PERSON = re.compile(r"\b(?:tu|toi|ton|ta|tes" + also(r"you|your|yours|yourself") + r")\b|\bt'")
_QUOTE = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"]*\"")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_CLAUSE = re.compile(r",\s+|;\s+|\s+[—–-]\s+")
#: une négation (repliée) : « il n'est pas marié » ne fonde pas « il est marié »
_NEGATION = re.compile(r"\b(?:ne|pas|plus|jamais|aucune?|sans|ni" + also("not|no|never|without|nor|neither") + r")\b|\bn'"
                       + also(r"n't\b"))
#: les mots qui ouvrent une note comme la consigne le demande (« C'est quelqu'un qui… ») : pas des mots de sa situation
_FRAMING = stems("quelqu'un quelqu'une someone somebody")


def _folded(text: str) -> str:
    return " ".join(fold(text).replace("’", "'").split())


def supported(clause: str, notes: Sequence[str], names: Sequence[str] = ()) -> bool:
    """Ce que cette proposition dit de sa situation, une de ses notes le dit-elle ? (``notes`` : repliées, une par
    élément relu ; ``names`` : les prénoms, qui ne comptent pas parmi ses mots)"""
    said = _folded(clause)
    joined = " ".join(notes)
    for found in _AGE.finditer(said):
        if found.group(0) not in joined:
            return False
    terms = {found.group(0) for pattern in SITUATION.values() for found in pattern.finditer(said)}
    if not terms:
        return True
    # Une même catégorie (« couple ») ne prouve ni le statut ni la polarité : une seule note porte ses mots de
    # situation tels quels, tous ses autres mots à leur radical près (« adore son boulot » : « il adore son
    # boulot ») — rien d'ajouté, ni une date (« depuis l'été ») — et la même négation.
    wanted = stems(said) - stems(" ".join(names)) - _FRAMING
    negated = bool(_NEGATION.search(said))

    def carries(part: str) -> bool:
        return all(re.search(rf"\b{re.escape(t)}\b", part) for t in terms)

    # la négation se juge sur la proposition de la note qui porte ces mots (« il vit avec sa copine, il n'a pas
    # d'enfants » fonde « il vit avec sa copine »)
    return any(carries(note) and wanted <= stems(note)
               and any(bool(_NEGATION.search(part)) == negated for part in _CLAUSE.split(note) if carries(part))
               for note in notes)


def grounded(summary: str, notes: Sequence[str], names: Sequence[str] = ()) -> str:
    """Le portrait sans ce qu'il invente de sa situation : une proposition qui en parle sans qu'une de ses notes le
    dise tombe — toute la phrase quand c'est son début (le sujet), sinon la proposition seule (« Sam a 30 ans,
    célibataire, vit avec son chat » → « Sam a 30 ans. »)."""
    out = []
    for sentence in _SENTENCE.split(" ".join(summary.split())):
        clauses = _CLAUSE.split(sentence)
        if not clauses or not supported(clauses[0], notes, names):
            continue
        kept = [c for c in clauses if supported(c, notes, names)]
        text = ", ".join(kept).strip()
        if text and text[-1] not in ".!?…":
            text += "."
        if text:
            out.append(text[0].upper() + text[1:])
    return " ".join(out)


#: au plus tant de tendances gardées, chacune tenue à tant de caractères (une phrase courte)
RECURRING_MAX = 4
RECURRING_WIDTH = 160
#: une tendance tient à au moins tant de notes, de tant de jours différents (ADR 0377)
RECURRING_NOTES = 2
RECURRING_DAYS = 2


def situation_said(text: str, notes: Sequence[str]) -> bool:
    """Ce que cette phrase dit de sa situation (un âge, un couple, un métier…), ces notes en portent-elles les mots,
    à leur radical près ? Plus large que ``supported`` : une tendance généralise, ses autres mots (« le lundi »,
    « souvent ») ne sont dans aucune note ; mais elle n'invente pas plus qu'un portrait."""
    said = _folded(text)
    joined = " ".join(notes)
    if any(found.group(0) not in joined for found in _AGE.finditer(said)):
        return False
    terms = " ".join(found.group(0) for pattern in SITUATION.values() for found in pattern.finditer(said))
    return stems(terms) <= stems(joined)


def recurring(found: Sequence[XTendance], items: Sequence[tuple[Any, ...]],
              days: Sequence[date]) -> list[tuple[str, tuple[int, ...]]]:
    """Ce qui revient chez la personne, tel que le code le garde (ADR 0377) : ``(la tendance, les éléments de mémoire
    qui la montrent)``. ``items`` et ``days`` : les notes relues et le jour vécu de chacune, dans l'ordre où le
    modèle les a lues (il les cite par leur numéro, à partir de 1). Une tendance tombe si elle ne cite pas deux
    notes au moins, de deux jours différents ; si elle s'adresse à quelqu'un ; si elle dit de sa situation ce que
    ses notes ne disent pas ; si elle est trop longue ou déjà dite."""
    out: list[tuple[str, tuple[int, ...]]] = []
    seen: set[str] = set()
    for trend in found:
        text = " ".join(trend.texte.split())
        cited = sorted({n for n in trend.notes if 1 <= n <= len(items)})
        key = _folded(text)
        if not text or len(text) > RECURRING_WIDTH or key in seen:
            continue
        if len(cited) < RECURRING_NOTES or len({days[n - 1] for n in cited}) < RECURRING_DAYS:
            continue
        if _SECOND_PERSON.search(_QUOTE.sub(" ", key)):
            continue
        if not situation_said(text, [_folded(str(items[n - 1][1])) for n in cited]):
            continue
        seen.add(key)
        out.append((text, tuple(sorted(int(items[n - 1][0]) for n in cited))))  # dans l'ordre où elles sont nées
        if len(out) == RECURRING_MAX:
            break
    return out


def tastes(interests: Sequence[str]) -> list[str]:
    """Ses goûts seulement : « sa santé dentaire », « son anniversaire » ne sont pas des intérêts."""
    return [i for i in interests if not _WORRY.search(_folded(i))]


def note_worthy(text: str, names: Sequence[str]) -> bool:
    """Un matériau de fiche : pas une banalité (« Sam est parti en disant 'allez j'y vais' »), pas une réplique de
    Mika recopiée (« Dors bien Sam… », adressée à quelqu'un)."""
    return not banal(text, names) and not _SECOND_PERSON.search(_QUOTE.sub(" ", _folded(text)))


def _due(s: SocialState, now: int, p: Any) -> list[tuple[int, str]]:
    """Les personnes dont assez de nouveau est su (les plus en retard d'abord)."""
    out = []
    for person, count in s.mentions.items():
        if person.startswith("name:"):
            continue
        profile = s.profiles.get(person)
        new = count - (profile.mentions_at if profile else 0)
        if new < p.profile_min_items and not (profile is not None and profile.stale):
            continue
        if profile is not None and profile.stale:
            # un élément repris a changé : la fiche se réécrit sans attendre du nouveau (ADR 0082)
            if now - profile.revised_at >= p.profile_stale_after_us:
                out.append((-max(new, 1), person))
            continue
        if profile is not None and now - profile.revised_at < p.profile_interval_us:
            continue
        out.append((-new, person))
    return sorted(out)


@SOCIAL.process("social.profile", wake_on=[memory_c.CONSOLIDATED], catch_up=CatchUp.ONCE,
                max_quantum_s=3600)
class Revise:
    def __init__(self) -> None:
        self.retry_at = 0
        #: personne → nombre de mentions lors de la dernière tentative (rien à
        #: relire tant que ça ne bouge pas : jamais de boucle à vide)
        self.tried: dict[str, int] = {}

    def _todo(self, state: SocialState, now: int, p: Any) -> list[tuple[int, str]]:
        return [(n, person) for n, person in _due(state, now, p) if self.tried.get(person) != self._mark(state, person)]

    @staticmethod
    def _mark(state: SocialState, person: str) -> Any:
        """Ce qui a changé depuis la dernière tentative : les mentions, ou une fiche devenue périmée."""
        profile = state.profiles.get(person)
        return (state.mentions.get(person, 0), profile.revised_at if profile and profile.stale else 0)

    def next_due(self, state: SocialState, frame: Frame, last_run: int | None) -> int | None:
        p = params(frame.env.params_of("social", frame.root))
        if self._todo(state, frame.now, p):
            return max(frame.now, self.retry_at)
        waiting = [pr.revised_at + p.profile_interval_us for person, pr in state.profiles.items()
                   if state.mentions.get(person, 0) - pr.mentions_at >= p.profile_min_items
                   and pr.revised_at + p.profile_interval_us > frame.now]
        return min(waiting) if waiting else None

    async def run(self, ctx: Any) -> None:
        frame: Frame = ctx.frame
        state: SocialState = ctx.state
        store = ctx.ports.get("store")
        if store is None or ctx.llm is None:
            return
        p = params(frame.env.params_of("social", frame.root))
        self.retry_at = frame.now + p.profile_retry_us  # si l'appel lève : pas de rafale
        todo = self._todo(state, frame.now, p)
        for _neg, person in todo[: p.profile_per_run]:
            self.tried[person] = self._mark(state, person)
            # ce qu'elle a dit elle-même, ou ce que Mika a vu — jamais ce qu'un autre a confié sur elle
            only = json.dumps([person], ensure_ascii=False)
            # par importance, sans banalités ni répliques recopiées ; ce qui n'appartient qu'à elles deux (un surnom)
            # vit dans leur registre, pas dans la fiche
            her = self_c.name_of(frame.get(self_c.PERSONA))
            names = [frame.get(identity_c.IDENTITY(person)).name or "", her]
            v = memory_c.KNOWLEDGE
            rows = knowns(store.query_mind(
                memory_c.select_known().where(
                    v.c.about == only, v.c.told_by.in_(["[]", only]), v.c.status == memory_c.ACTIVE_STATUS,
                    v.c.kind.in_([memory_c.EPISODE_MEMORY, memory_c.BELIEF]), v.c.between_us == 0, v.c.secret == 0,
                    v.c.knowledge_kind.not_in(["hypothesis", "opinion"]))
                .order_by(v.c.importance.desc(), v.c.id.desc()).limit(p.profile_max_items * 2)), memory_c.KNOWN_COLUMNS)
            # … et ce que la personne peut entendre de sa propre fiche (le verdict de la mémoire : une réflexion de
            # nuit qui reprend ce qu'un autre a confié n'y entre pas)
            floor, (resolve, presumed) = private_to(person), identity_c.resolvers(frame.get)
            kept = [k for k in rows if note_worthy(k.text, names)
                    and admits(k.lineage, person, floor, resolve=resolve, presumed=presumed).ok][: p.profile_max_items]
            items = [(k.id, k.text, k.importance) for k in kept]
            if not items:
                continue
            # le jour vécu de chaque note (avant 5 h, la nuit est encore à la veille) : ce qui revient se voit là
            tz = frame.env.tz_of(frame.root)
            days = [local_date_of_night(k.born_at, tz) for k in kept]
            notes = [_folded(str(t)) for _i, t, _imp in items]
            prompt = self._prompt(frame, state, person, items, store, notes, names, days)
            request = LLMRequest(role="profile", call_id=f"{ctx.run_id}#{person}",
                                 system_stable=system(her, frame.get(self_c.PORTRAYED("compact"))),
                                 messages=(Message("user", prompt),), tools=(tool(her),), max_tokens=900,
                                 lane="background", priority=3)
            response = await ctx.llm.call(request)
            got = parse(response)
            if got is None:
                continue
            summary = grounded(got.resume, notes, names)
            if not summary:
                continue  # rien qui tienne : la fiche d'avant reste
            tone = got.ton.strip()[:300]
            trends = recurring(got.tendances, items, days)
            await ctx.emit(c.PROFILE_REVISED.draft(
                person=person, summary=Content.of(summary, level=int(Sensitivity.PERSONAL)),
                tone=Content.of(tone, level=int(Sensitivity.PERSONAL)) if tone else None,
                interests=_lines(_short(tastes(got.interets))),
                sensitive=_lines(_short(got.sujets_sensibles, width=SENSITIVE_WIDTH)),
                recurring=_lines([text for text, _src in trends]),
                recurring_sources=tuple(src for _text, src in trends),
                upto=max(int(i) for i, _t, _imp in items), call_id=request.call_id, model=response.model,
                sources=tuple(sorted(int(i) for i, _t, _imp in items))))
        if len(todo) <= p.profile_per_run:
            self.retry_at = 0  # plus rien n'attend ; sinon le délai posé plus haut tient : pas de rafale

    def _prompt(self, frame: Frame, state: SocialState, person: str, items: list[tuple[Any, ...]], store: Any,
                notes: Sequence[str] = (), names: Sequence[str] = (), days: Sequence[date] = ()) -> str:
        view = frame.get(identity_c.IDENTITY(person))
        name = view.name or phrase("social.profile.someone")
        # ni comptes ni ressenti : un modèle qui voit « 15 messages » ou « de la sympathie » les recopie dans la
        # fiche (sonde du 2026-10-02 : « une connaissance récente de Mika, avec qui elle échange depuis 1 jour et
        # 15 messages », sous « fait partie de tes amis ») — la proximité se vit ailleurs (``faculty.lived``)
        lines = [phrase("social.profile.person", name=view.name or phrase("social.profile.no_name"))]
        previous = state.profiles.get(person)
        if previous is not None and not previous.stale:  # ce qu'il reprenait a changé : on ne le recopie pas
            text = store.content([previous.summary_ref]).get(previous.summary_ref) if previous.summary_ref else None
            # ce qu'une fiche d'avant avait inventé ne se redonne pas à recopier (« célibataire »)
            text = grounded(text, notes, names) if text and notes else text
            if text:
                lines.append(phrase("social.profile.previous", text=text))
        lines.append("")
        her = self_c.name_of(frame.get(self_c.PERSONA))
        lines.append(phrase("social.profile.material", her=her, name=name, that_name=elided(name, "que")))
        # chaque note avec son numéro et son jour : ce qui revient se cite (ADR 0377)
        lines += [f"- [{n}] {day_fr(days[n - 1])}{COLON}{text}" if days else f"- {text}"
                  for n, (_i, text, _imp) in enumerate(items, 1)]
        return "\n".join(lines)


def register(level: str) -> str:
    """Comment être avec elle, selon ce qui vous lie (jamais un nombre) — le registre de chaque lien (audit
    HUM-15) : rien ne traduisait la proximité en manière d'être, taquiner une inconnue dès son premier message, ou
    parler à une proche comme à une cliente. Un lien inconnu : celui d'une inconnue."""
    registers = family("social.register.levels")
    return registers.get(level) or registers[c.STRANGER]

