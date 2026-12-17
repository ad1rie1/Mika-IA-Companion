"""Le cadre de l'API par personne (ADR 0187) : qui est connecté, ce qu'une route reçoit, comment elle refuse, comment
une route se déclare. Les modules (``mail``, ``teams``…) l'importent d'ici ; le paquet les réunit (``mika.app.me``).

Qui demande est lu par ``adapters.web.session`` (le jeton d'un client natif sans ``Origin``, sinon la session) : c'est
la même lecture que le transport web.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from mika.adapters.web.accounts import CLIENT_MOBILE, Account, Accounts
from mika.adapters.web.body import BODY_MAX_BYTES, PayloadTooLarge, bounded_stream, json_object
from mika.adapters.web.gate import SlidingWindow
from mika.adapters.web.session import account_of, csrf_header_ok, native_token
from mika.contracts import identity as identity_c
from mika.kernel.forms import RENDERED, errors_fr
from mika.kernel.language import COLON, SEMICOLON
from mika.kernel.language import either as in_language
from mika.kernel.translate import localized
from mika.runtime.bootstrap import Kernel
from mika.runtime.operations import FIXED_FIELD, SPACE, Outcome, perform, sent

#: où vit l'API
PREFIX = "/api/moi"
#: une réponse de l'API ne se garde nulle part : elle dit ce qui est à quelqu'un
NO_STORE = {"Cache-Control": "no-store"}
#: changer son mot de passe : au plus tant d'essais par compte dans la fenêtre (les bornes de ``/auth/login`` ; un essai
#: réussi est rendu)
PASSWORD_TRIES = (5, 60.0)
#: tester une boîte ou un service, relever ses boîtes (un clic les relève toutes) : au plus tant de fois par compte dans
#: la fenêtre, car chaque essai fait joindre un serveur au moteur
PROBES = (30, 60.0)
#: ce qui fait sortir une demande vers un service du dehors pour la carte (un itinéraire, une adresse, un ordre,
#: un GPX) : au plus tant par compte dans la fenêtre. Le serveur d'itinéraires public (une demande par seconde pour
#: tout ce serveur) reste ainsi à tous, et à ses outils à elle : une seule personne ne le tient pas. Le GPX qu'un
#: opérateur tire de la console compte dans la borne de son compte, la même (``spend``, ADR 0204).
OUTBOUND = (20, 60.0)
#: une demande de trop vers le serveur d'itinéraires (``OUTBOUND``), dans l'écran Carte comme dans la console
ROUTES_BUSY = "Trop de trajets demandés d'affilée : attends une minute."
#: une adresse cherchée, à la Géoplateforme (qui en permet 50 par seconde) : au plus tant par compte dans la fenêtre —
#: une saisie en cours en demande plusieurs, sans priver qui que ce soit du serveur d'itinéraires
ADDRESSES = (60, 60.0)
#: l'écran Carte (ADR 0259) : ce qui peut faire appeler un service compté (DATAtourisme, Google Places) — ouvrir une
#: fiche ou chercher des événements (une case jamais vue se lit en direct, un lieu se lit chez Google), relever une
#: photo la première fois, « Actualiser » une fiche, précharger autour de soi —, au plus tant par compte dans la
#: fenêtre : une personne n'use pas seule les quotas de tout le serveur
MAP_READS = (60, 60.0)
#: « Corriger » (ADR 0307) : au plus tant de corrections par compte dans la fenêtre — chacune est un appel au modèle
CORRECTIONS = (20, 60.0)
PHOTO_READS = (120, 60.0)
REFRESHES = (10, 60.0)
PRELOADS = (10, 600.0)
#: ce qu'une personne qui n'est pas opératrice branche à elle : au plus tant de boîtes, de comptes Teams, de services
OWN_MAX = 10
#: les créations dont on garde la réponse, pour qu'une création redite avec la même clé ne refasse rien
CREATED_MAX = 512
#: un envoi avec ses fichiers (``upload``) en porte au plus tant, et tant d'octets en tout : au-delà il est refusé
#: avant d'être lu. Ce sont les bornes d'un mail (ADR 0214), que l'action qui joint les pièces redit à sa façon — un
#: domaine qui en accepterait plus les relèverait ici (``tests/unit/test_moi_bounds.py`` les compare)
UPLOAD_FILES_MAX = 10
UPLOAD_TOTAL_MAX = 50 * 1024 * 1024
#: son corps entier : ses fichiers, et de quoi porter ses champs et ses délimiteurs
UPLOAD_BODY_MAX = UPLOAD_TOTAL_MAX + 1024 * 1024
#: les champs d'un envoi avec ses fichiers : ceux d'un mail, avec de la marge (chacun est borné par ``Call.arg``)
UPLOAD_FIELDS = 32


class Denied(Exception):
    """Un refus à rendre tel quel : son statut HTTP et ce qu'il dit, en français ; ``code`` : un mot stable qu'un
    client reconnaît sans lire la phrase (``insecure_transport`` : le coffre refusé en http hors du réseau local)."""

    def __init__(self, status: int, message: str, fields: Mapping[str, str] | None = None, *,
                 code: str = "") -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.fields = dict(fields or {})
        self.code = code


#: ce qu'on ne trouve pas, ou qui n'est pas à qui demande : une seule réponse, qui ne dit pas laquelle
NOT_FOUND = "Introuvable."


def missing() -> Denied:
    return Denied(404, NOT_FOUND)


def either(choices: Iterable[str]) -> str:
    """Ce qu'un refus propose, dans l'ordre où ses parts le disent : « a, b ou c » (un seul : lui-même). Un message
    qui énumère les sortes ou les canaux les tire ainsi de leur liste, sans en nommer aucun."""
    said = list(choices)
    return in_language(" ou ", " or ").join(filter(None, (", ".join(said[:-1]), *said[-1:])))


def refused(exc: Exception) -> Denied:
    """Un réglage refusé (400), dit en mots — la seule forme d'un refus de formulaire, pour toutes les routes. Pour
    pydantic, ``fields`` (un message par champ, que le client place sous le sien) et un message qui dit la même chose
    en une phrase, chaque champ et ce qu'il demande, pour un client qui ne les place pas — jamais la dernière ligne du
    message de pydantic, l'adresse de sa documentation. Sinon, la première ligne de l'erreur, sans champs."""
    if isinstance(exc, ValidationError):
        fields = errors_fr(exc)
        said = SEMICOLON.join(f"{path}{COLON}{localized(message)}" if path else localized(message)
                              for path, message in fields.items())
        return Denied(400, said[:300] or "Réglage refusé.", fields)
    said = (str(exc).splitlines() or [""])[0]
    return Denied(400, said[:300] or "Réglage refusé.")


def spend(throttle: SlidingWindow, account: Account) -> bool:
    """Une demande de plus pour ce compte dans ``throttle`` ; faux, sans rien compter, s'il est à sa borne. La clé est
    le compte : l'écran Carte et la console (le GPX d'un voyage, ADR 0204) usent ainsi la même borne ``OUTBOUND``."""
    key = f"compte:{account.id}"
    if throttle.blocked(key):
        return False
    throttle.fail(key)
    return True


@dataclass(frozen=True, slots=True)
class Me:
    """Qui est connecté : son compte, sa personne, et si elle est une de ses propriétaires."""

    account: Account
    #: la clé de sa personne (``identity.person`` de son adresse ; l'adresse elle-même si rien ne l'a reliée)
    person: str
    #: une de ses propriétaires : ce qui est « à toi » (sans propriétaire nommé) est à elle
    owner: bool

    @property
    def handle(self) -> str:
        return self.account.handle

    @property
    def name(self) -> str:
        return self.account.display_name

    @property
    def operator(self) -> bool:
        return self.account.operator


def person_of(frame: Any, handle: str) -> str:
    """La personne derrière une adresse, telle que l'identité la relie maintenant."""
    return str(frame.get(identity_c.PERSON(handle)) or handle)


def me_of(frame: Any, account: Account) -> Me:
    person = person_of(frame, account.handle)
    return Me(account, person, person in set(frame.get(identity_c.OWNERS) or ()))


def form(fixed: Mapping[str, str] | None = None, **values: Any) -> dict[str, list[str]]:
    """Une soumission telle que la console l'enverrait (``kernel.forms`` : chaque valeur une liste, les champs rendus
    nommés dans ``_champs``) : un booléen faux est absent, une suite donne une valeur par élément. ``fixed`` : les
    champs cachés (l'objet visé : un brouillon, le mail auquel on répond), que la page pose et que personne ne tape —
    nommés dans ``_fixes``, jamais parmi les champs rendus."""
    out: dict[str, list[str]] = {RENDERED: list(values)}
    if fixed:
        out[FIXED_FIELD] = list(fixed)
        out.update({key: [str(value)] for key, value in fixed.items()})
    for key, value in values.items():
        if isinstance(value, bool):
            out[key] = ["1"] if value else []
        elif isinstance(value, list | tuple):
            out[key] = [str(v) for v in value]
        elif value is None:
            out[key] = []
        else:
            out[key] = [str(value)]
    return out


def done(outcome: Outcome, **more: Any) -> dict[str, Any]:
    """Ce qu'une action a donné, ou le refus qu'elle a dit (400, ses messages par champ)."""
    if not outcome.ok:
        raise Denied(400 if outcome.errors else 409, outcome.message, outcome.errors)
    return {"ok": True, "message": outcome.message, "deduped": outcome.deduped, **more}


@dataclass(frozen=True, slots=True)
class Upload:
    """Un fichier qu'un geste apporte (``ActionContext.files``) : son nom, sa sorte, ses octets, tels qu'ils sont
    arrivés. L'action qui le joint le juge et en fait ce qu'il lui faut (une pièce d'un mail, une image)."""

    name: str
    mime: str
    data: bytes


class Call:
    """Ce qu'une route reçoit : la requête, qui la fait, le noyau, et le corps JSON lu (``{}`` pour une lecture)."""

    __slots__ = ("request", "me", "kernel", "data", "api", "files")

    def __init__(self, request: Request, me: Me, kernel: Kernel, data: dict[str, Any], api: MeApiBase,
                 files: tuple[Upload, ...] = ()) -> None:
        self.request = request
        self.me = me
        self.kernel = kernel
        self.data = data
        #: les fichiers d'un envoi en multipart (``upload``), tels qu'ils sont arrivés : l'action qui les joint les juge
        self.files = files
        #: l'API (ses comptes, ses origines, où est l'application du téléphone)
        self.api = api

    @property
    def frame(self) -> Any:
        return self.kernel.mind.frame()

    def port(self, name: str) -> Any:
        """Un port du monde, lu à chaque requête (un test, une reconfiguration le remplacent)."""
        return self.kernel.ports.get(name)

    def arg(self, name: str, default: str = "", limit: int = 500) -> str:
        """Un paramètre de la requête (``?nom=``), sinon du corps : une chaîne, refusée au-delà de sa borne — jamais
        coupée (un destinataire, un texte tronqué partiraient sans rien dire)."""
        raw = self.request.query_params.get(name)
        if raw is None:
            raw = self.data.get(name, default)
        if raw is None:
            return default
        if isinstance(raw, bool | int | float):
            raw = str(raw)
        if not isinstance(raw, str):
            raise Denied(400, f"« {name} » : une chaîne.", {name: "une chaîne"})
        if len(raw) > limit:
            raise Denied(400, f"« {name} » : {limit} caractères au plus.", {name: f"{limit} caractères au plus"})
        return raw

    def flag(self, name: str) -> bool:
        raw = self.request.query_params.get(name)
        got: Any = raw if raw is not None else self.data.get(name)
        return got is True or (isinstance(got, str) and got.lower() in ("1", "true", "oui", "on"))

    def number(self, name: str, default: int, low: int = 1, high: int = 1_000_000) -> int:
        raw = self.request.query_params.get(name)
        got: Any = raw if raw is not None else self.data.get(name, default)
        try:
            value = int(got)
        except (TypeError, ValueError):
            raise Denied(400, f"« {name} » : un nombre.") from None
        return max(low, min(high, value))

    def strings(self, name: str, limit: int = 100, size: int = 500) -> list[str]:
        """Une liste de chaînes du corps (``refs``…), bornée en nombre et en taille."""
        raw = self.data.get(name)
        if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
            raise Denied(400, f"« {name} » : une liste de chaînes.")
        if len(raw) > limit:
            raise Denied(400, f"« {name} » : {limit} au plus.")
        return [x[:size] for x in raw]

    def nonce(self) -> str:
        """La clé d'un envoi (un double clic ne refait rien) : ``Idempotency-Key``, sinon ``nonce`` dans le corps."""
        given = self.request.headers.get("idempotency-key") or self.data.get("nonce") or ""
        cleaned = "".join(ch for ch in str(given) if ch.isalnum() or ch in "-_.")[:80]
        return f"moi:{self.me.handle}:{cleaned}" if cleaned else ""

    async def act(self, key: str, values: dict[str, list[str]], *, subject: str = "", part: str = "") -> Outcome:
        """Une action déclarée par une faculté, au nom de qui est connecté (``by`` : son adresse), auditée comme faite
        depuis son espace (``moi.<action>``). ``part`` : quand un même envoi mène plusieurs actions (une section de
        réglages que deux actions se partagent), chacune a sa clé, tirée de celle de l'envoi — sans quoi la seconde
        se verrait répondre « déjà envoyé » et ne ferait rien ; une redite de l'envoi les retrouve toutes."""
        nonce = self.nonce()
        return await perform(self.kernel, key, values, by=self.me.handle, subject=subject,
                             nonce=f"{nonce}:{part}" if nonce and part else nonce, via=SPACE, files=self.files)

    def repeated(self, part: str = "") -> bool:
        """Cet envoi redit-il un envoi déjà fait (la même clé d'envoi, qu'une action a consommée) ? Une route qui
        juge avant d'agir (une page écrite depuis la version lue) ne rejuge pas la redite : après une coupure, le
        premier envoi est peut-être arrivé, et sa propre version le ferait passer pour périmé."""
        nonce = self.nonce()
        return sent(self.kernel, f"{nonce}:{part}" if nonce and part else nonce)

    async def once(self, make: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
        """Une création qui ne passe pas par une action (une boîte, un compte Teams, un service) : redite avec la même
        clé d'envoi, elle rend la même réponse sans rien refaire (``deduped``), tant que le serveur tourne. Les
        créations d'un compte se font l'une après l'autre (deux envois simultanés de la même clé n'en font qu'une) ;
        celles d'un autre compte ne les attendent pas."""
        nonce = self.nonce()
        if not nonce:
            return await make()
        async with self.api.creating.setdefault(self.me.account.id, asyncio.Lock()):
            known = self.api.created.get(nonce)
            if known is not None:
                return {**known, "deduped": True}
            got = await make()
            self.api.created[nonce] = got
            while len(self.api.created) > CREATED_MAX:
                self.api.created.popitem(last=False)
            return got

    def probe(self) -> None:
        """Un essai qui fait joindre un serveur (tester, relever) : borné par compte (429 au-delà), compté par
        ``spend`` comme ce qui sort vers la carte."""
        if not spend(self.api.probes, self.me.account):
            raise Denied(429, "Trop d'essais d'affilée : attends une minute avant de réessayer.")

    def outbound(self, *, addresses: bool = False) -> None:
        """Une demande de la carte qui sort vers un service du dehors : bornée par compte, 429 au-delà — le serveur
        d'itinéraires public est à tous (``OUTBOUND``, que la console use aussi) ; une adresse a sa propre borne, plus
        large (``ADDRESSES``)."""
        if not spend(self.api.address_tries if addresses else self.api.outbound, self.me.account):
            raise Denied(429, "Trop d'adresses cherchées d'affilée : attends une minute." if addresses else
                         ROUTES_BUSY)


Handler = Callable[[Call], Awaitable[Any]]


def _is_multipart(request: Request) -> bool:
    return request.headers.get("content-type", "").lower().startswith("multipart/form-data")


async def read_upload(request: Request) -> tuple[dict[str, Any], tuple[Upload, ...]]:
    """Un envoi en ``multipart/form-data`` : ses champs, comme un corps JSON, et ses fichiers. Le corps est borné pendant
    qu'il arrive (``PayloadTooLarge``), et les fichiers attendent sur le disque le temps de le lire. Ce qu'ils valent
    (taille, nombre, nom, sorte) se juge dans l'action qui les joint."""
    parser = MultiPartParser(request.headers, bounded_stream(request, UPLOAD_BODY_MAX), max_files=UPLOAD_FILES_MAX + 1,
                             max_fields=UPLOAD_FIELDS)
    try:
        form_data = await parser.parse()
    except (MultiPartException, ValueError):  # une erreur de ``python-multipart`` est une ValueError
        raise Denied(400, f"Cet envoi n'a pas pu être lu : un formulaire abîmé, ou plus de {UPLOAD_FILES_MAX} pièces.") from None
    try:
        data: dict[str, Any] = {}
        files: list[Upload] = []
        for name, value in form_data.multi_items():
            if isinstance(value, UploadFile):
                files.append(Upload(value.filename or "", value.content_type or "", await value.read()))
            else:  # un formulaire écrit ses fins de ligne en CRLF : un champ se compte comme en JSON
                data[name] = value.replace("\r\n", "\n")
    finally:
        await form_data.close()
    return data, tuple(files)


class MeApiBase:
    """Le cadre de l'API par personne : ce que toute route a en commun (qui demande, le jeton CSRF, le corps, les bornes
    par compte). Les routes elles-mêmes viennent des modules, que le paquet réunit (``mika.app.me.assembly.MeApi``)."""

    def __init__(self, kernel: Kernel, accounts: Accounts, *, origins: Iterable[str] = (),
                 apk: Path | None = None, extension: Path | None = None, settings: Any = None,
                 reconfigure: Callable[[], Awaitable[list[str]]] | None = None, tiles: Any = None,
                 render: Callable[[Any], Any] | None = None) -> None:
        self.kernel = kernel
        #: les mots du serveur dans la langue des interfaces (ADR 0381) ; ``None`` : tels quels. Un refus passe par
        #: ``SpokenErrors``, d'où qu'il vienne
        self.render = render
        self.accounts = accounts
        #: les réglages du serveur (ses boîtes, ses comptes Teams), et de quoi rejournaliser ce qui en dérive
        self.settings = settings
        self.reconfigure = reconfigure
        #: les essais pour changer son mot de passe, par compte (les bornes de ``/auth/login``)
        self.password_tries = SlidingWindow(*PASSWORD_TRIES)
        #: les essais qui font joindre un serveur (tester une boîte ou un service, relever), par compte
        self.probes = SlidingWindow(*PROBES)
        #: les demandes de la carte qui sortent vers un service du dehors, par compte
        self.outbound = SlidingWindow(*OUTBOUND)
        #: les adresses cherchées, par compte (``ADDRESSES``)
        self.address_tries = SlidingWindow(*ADDRESSES)
        #: l'écran Carte, par compte : les fiches et les événements lus, les photos, « Actualiser », les préchargements
        self.map_reads = SlidingWindow(*MAP_READS)
        #: « Corriger », par compte (``CORRECTIONS``), et les comptes dont une correction est en cours (une à la fois)
        self.corrections = SlidingWindow(*CORRECTIONS)
        self.correcting: set[int] = set()
        self.photo_reads = SlidingWindow(*PHOTO_READS)
        self.refreshes = SlidingWindow(*REFRESHES)
        self.preloads = SlidingWindow(*PRELOADS)
        #: les créations faites, par clé d'envoi (``Call.once``), et ce qui fait celles d'un compte l'une après l'autre
        self.created: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.creating: dict[int, asyncio.Lock] = {}
        #: les origines du client web : un cadre de l'API (un mail HTML) se laisse poser par elles seules
        self.origins = tuple(origins)
        #: l'application du téléphone qu'on y dépose (ADR 0190), servie à qui est connecté (sa session, ou un jeton
        #: de son compte)
        self.apk = apk
        #: le dossier de l'extension de Teams (ADR 0246), servi en zip à qui est connecté ; ``None`` : pas d'extension
        self.extension = extension
        #: la carte de sa position (ADR 0193 : ``adapters.maps.MapTiles``) ; ``None`` : pas de carte, le plan dessiné
        self.tiles = tiles

    def _writes(self, token: str) -> bool:
        """Un jeton porteur qui peut écrire : celui d'un téléphone (client ``mobile``, ADR 0235), valide."""
        found = self.accounts.token(token)
        return found is not None and self.accounts.token_client(found[1]) == CLIENT_MOBILE

    def spoken(self, got: Any) -> Any:
        """Une réponse ou une trame, telle qu'elle sort : les mots du serveur dans la langue des interfaces."""
        return self.render(got) if self.render is not None else got

    def route(self, path: str, handler: Handler, *, write: bool = False,
              raw: bool = False, upload: bool = False, body_max: int = BODY_MAX_BYTES) -> Route:
        """Une route : ``write`` — un POST, qui exige le jeton CSRF (ou le jeton d'un téléphone, ADR 0235 : un écran ne
        fait que lire) et lit un corps JSON, borné par ``body_max`` (413 au-delà ; plus large que l'ordinaire pour une route
        dont les champs portent plus, un mail) ; ``upload`` — ce corps peut aussi être un ``multipart/form-data`` : ses
        champs valent ceux du JSON, ses fichiers vont à ``Call.files`` (ADR 0214) ; ``raw`` — le gestionnaire rend
        lui-même sa réponse (un fichier, un cadre)."""

        async def endpoint(request: Request) -> Response:
            account = account_of(request, self.accounts)
            if account is None:
                return JSONResponse({"error": "Authentification requise."}, status_code=401, headers=NO_STORE)
            data: dict[str, Any] = {}
            files: tuple[Upload, ...] = ()
            if write:
                token = native_token(request.headers)
                if token:
                    # le jeton d'un téléphone écrit comme une session (ADR 0235) : un en-tête Authorization ne part
                    # jamais tout seul d'une autre page, il n'y a pas de CSRF à craindre ; un autre client natif ne
                    # fait que lire, et un CSRF qu'il poserait lui-même ne prouve rien
                    if not self._writes(token):
                        return JSONResponse({"error": "Ce client ne fait que lire ici : écris depuis le navigateur ou "
                                                      "l'application du téléphone."}, status_code=403, headers=NO_STORE)
                elif not csrf_header_ok(request):
                    return JSONResponse({"error": "Requête refusée (CSRF)."}, status_code=403, headers=NO_STORE)
                if upload and _is_multipart(request):
                    try:
                        data, files = await read_upload(request)
                    except PayloadTooLarge:
                        return JSONResponse({"error": "Requête trop grande."}, status_code=413, headers=NO_STORE)
                    except Denied as exc:
                        return JSONResponse({"error": exc.message}, status_code=exc.status, headers=NO_STORE)
                else:  # trop grand, 413 ; illisible ou pas un objet, 400 ; vide, {}
                    got_body = await json_object(request, body_max, NO_STORE)
                    if isinstance(got_body, JSONResponse):
                        return got_body
                    data = got_body
            req = Call(request, me_of(self.kernel.mind.frame(), account), self.kernel, data, self, files)
            try:
                got = await handler(req)
            except Denied as exc:
                body: dict[str, Any] = {"error": exc.message}
                if exc.fields:
                    body["fields"] = exc.fields
                if exc.code:
                    body["code"] = exc.code
                return JSONResponse(body, status_code=exc.status, headers=NO_STORE)
            if raw:
                return got
            return JSONResponse(self.spoken(got), headers=NO_STORE)

        return Route(f"{PREFIX}{path}", endpoint, methods=["POST"] if write else ["GET"])
