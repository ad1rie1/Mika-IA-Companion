"""Les réglages d'exploitation du bastion (ADR 0331, 0333, 0334) : ``app/domains/bastion/options.py`` et
``settings.py``, ce que ``contracts/bastion.py`` en lit, et ceux qui les honorent.

- la liste de départ des commandes sensibles se lit contre la liste par défaut : une ligne qui nomme une commande par
  défaut la garde, une commande par défaut absente ne vaut plus pour aucune machine, une autre ligne est un motif
  ajouté à toutes ; ce qu'une machine retire l'emporte ;
- le réseau local par la route serveur : réservé aux opérateurs, ouvert à tous les comptes (jamais le serveur
  lui-même), fermé à tous — une machine qu'un opérateur a ouverte n'y change rien quand il est fermé ;
- ses réglages ont les défauts des ADR (un an, 90 jours), refusent un écran gardé plus longtemps que sa session, se
  rangent revalidés et, illisibles, ne bloquent rien ; le plugin en reçoit la liste de départ et le réseau local ;
- l'entretien purge selon la garde réglée.
"""

from __future__ import annotations

import ast
import asyncio
import ipaddress
from pathlib import Path

import pytest
from pydantic import ValidationError

from mika.adapters.ssh.routes import ServerRoute
from mika.adapters.store_sql import SqlStore
from mika.app.domains.bastion import wiring
from mika.app.domains.bastion.options import BastionOptions
from mika.app.domains.bastion.settings import BASTION_KEY, BastionSettings
from mika.app.settings import SecretBox, Settings
from mika.contracts.bastion import (
    DEFAULT_START,
    KNOWS,
    LOCAL_CLOSED,
    LOCAL_EVERYONE,
    LOCAL_OPERATORS,
    REACH_ALL,
    REACH_NONE,
    REACH_PRIVATE,
    SENSITIVE_KEYS,
    START_MAX,
    BastionRule,
    StartList,
    local_reach,
    machine_resource,
    sensitive,
    start_of,
)
from mika.ports.ssh import RouteRefused
from mika.vocab.access import EVERYONE, Table

DAY = 24 * 3600 * 1_000_000


def test_the_start_list_reads_against_the_default_list():
    assert start_of(None) == StartList() and start_of(DEFAULT_START) == StartList()
    # une commande par défaut se nomme par son libellé (avec ou sans « … ») ou par sa clé, en majuscules ou non
    assert start_of([*DEFAULT_START[1:], "  RM   -RF "]) == StartList()
    assert start_of(["dd of=/dev/", "rm-rf"]).off == frozenset(SENSITIVE_KEYS) - {"dd", "rm-rf"}
    trimmed = start_of([x for x in DEFAULT_START if x != "reboot"] + ["", "systemctl stop", "systemctl stop"])
    assert trimmed.off == {"reboot"} and trimmed.extra == ("systemctl stop",)
    keys = [k for k, _label, _why in trimmed.entries()]
    assert "reboot" not in keys and keys[-1] == "systemctl stop" and keys[0] == "rm-rf"


def test_the_start_list_changes_what_every_machine_reads_unless_the_machine_said_otherwise():
    start = start_of([x for x in DEFAULT_START if x != "reboot"] + ["systemctl stop"])
    assert sensitive("reboot") == ("reboot",) and sensitive("reboot", start=start) == ()
    assert sensitive("sudo systemctl stop nginx", start=start) == ("systemctl stop",)
    assert sensitive("sudo systemctl stop nginx", start=start, removed=("systemctl stop",)) == ()
    assert sensitive("rm -rf /srv", start=start) == ("rm-rf",)
    assert sensitive("rm -rf /srv", start=start, removed=("rm-rf",)) == ()
    assert sensitive("uptime", start=start) == ()


@pytest.mark.parametrize(("mode", "opened", "operator", "reach"), [
    (LOCAL_OPERATORS, False, False, REACH_NONE),
    (LOCAL_OPERATORS, True, False, REACH_ALL),
    (LOCAL_OPERATORS, False, True, REACH_ALL),
    (LOCAL_EVERYONE, False, False, REACH_PRIVATE),
    (LOCAL_EVERYONE, False, True, REACH_ALL),
    (LOCAL_CLOSED, True, True, REACH_NONE),
    (LOCAL_CLOSED, False, False, REACH_NONE),
])
def test_the_local_network_follows_the_mode_of_the_server(mode, opened, operator, reach):
    assert local_reach(mode, opened=opened, operator=operator) == reach


def _route(local_ok, *ips: str, mine: tuple[str, ...] = ("192.168.1.5",), ports: tuple[int, ...] = (8001,)):
    async def resolve(_host, _port):
        return [ipaddress.ip_address(ip) for ip in ips]
    return ServerRoute(local_ok=local_ok, resolver=resolve, local=[ipaddress.ip_address(x) for x in mine],
                       server_ports=ports)


def _why(route: ServerRoute, port: int = 22) -> str:
    try:
        asyncio.run(route.addresses("machine.lan", port))
    except RouteRefused as exc:
        return exc.why
    return ""


def test_the_local_network_open_to_everyone_never_reaches_the_server_itself():
    assert _why(_route("prive", "192.168.1.31")) == ""
    assert _why(_route("prive", "10.0.0.8", "fd00::8")) == ""
    for server in ("127.0.0.1", "::1", "0.0.0.0", "192.168.1.5", "::ffff:127.0.0.1"):
        assert _why(_route("prive", server)) == "machine", server
    assert _why(_route("prive", "192.168.1.31", "192.168.1.5")) == "machine"  # une seule suffit
    assert _why(_route("", "192.168.1.31")) == "private"
    assert _why(_route("tout", "127.0.0.1")) == "" and _why(_route("tout", "192.168.1.5")) == ""
    assert _why(_route("tout", "192.168.1.31"), 8001) == "port"  # le port où Mika écoute, même à un opérateur
    assert _why(_route("prive", "192.168.1.31"), 8001) == "port"


def test_its_options_have_the_defaults_of_the_decisions_and_refuse_what_does_not_hold():
    options = BastionOptions()
    assert (options.sessions, options.screens, options.local) == ("1an", "90j", LOCAL_OPERATORS)
    assert options.sessions_us == 365 * DAY and options.screens_us == 90 * DAY
    assert options.start == DEFAULT_START and options.start_list() == StartList()
    assert BastionOptions(start=("  git   push  ", "git push", " ")).start == ("git push",)
    for wrong in ({"screens": "1an", "sessions": "6mois"}, {"local": "partout"}, {"sessions": "10ans"},
                  {"start": tuple(f"motif {n}" for n in range(START_MAX + 1))}, {"start": ("x" * 201,)}):
        with pytest.raises(ValidationError):
            BastionOptions(**wrong)
    assert BastionOptions(sessions="2ans", screens="1an").screens_us == 365 * DAY


def test_its_options_save_revalidated_never_block_and_give_the_plugin_its_list_and_its_network(tmp_path):
    async def run():
        store = SqlStore(tmp_path / "mind.db", tmp_path / "views.db", threaded=False)
        await store.open()
        try:
            settings = Settings(store, SecretBox.for_data(tmp_path))
            await settings.open()
            own = settings.of(BastionSettings)
            before = own.options()
            await own.save_options(BastionOptions(sessions="6mois", screens="30j", start=("reboot", "systemctl stop"),
                                                  local=LOCAL_EVERYONE))
            after, given = own.options(), wiring.inputs(settings)
            await own._put(BASTION_KEY, {"sessions": "1an", "screens": "2ans"})
            return before, after, given, own.options()
        finally:
            await store.close()

    before, after, given, broken = asyncio.run(run())
    assert before == BastionOptions()
    assert after.sessions_us == 182 * DAY and after.screens_us == 30 * DAY
    assert after.start_list().off == frozenset(SENSITIVE_KEYS) - {"reboot"}
    assert given == {"bastion": {"start": ("reboot", "systemctl stop"), "local": LOCAL_EVERYONE}}
    assert broken == BastionOptions()  # illisible : les défauts, jamais une panne


class _Purged:
    """Une base qui retient ce que l'entretien lui demande de garder."""

    def __init__(self) -> None:
        self.asked: list[dict[str, int]] = []

    def purge(self, **keep: int) -> str:
        self.asked.append(keep)
        return "fait"


class _Options:
    def __init__(self, options: BastionOptions) -> None:
        self._options = options

    def options(self) -> BastionOptions:
        return self._options


def test_the_upkeep_honours_the_keep_that_was_set():
    store = _Purged()
    set_ = wiring.Upkeep(store, None, None, _Options(BastionOptions(sessions="3mois", screens="30j")))  # type: ignore[arg-type]
    unset = wiring.Upkeep(store, None, None)  # type: ignore[arg-type]
    assert set_.purge() == "fait" and unset.purge() == "fait"
    assert store.asked == [{"sessions_keep_us": 91 * DAY, "screens_keep_us": 30 * DAY}, {}]


class _Machines:
    """Une base où seule la machine 1 existe encore."""

    def machine(self, machine: int):
        return object() if machine == 1 else None


def test_forgetting_a_person_takes_her_out_of_the_rights_tables(tmp_path):
    """L'oubli passe aussi par ses tableaux (``wiring.TablesForgetting``, un port que le noyau oublie après la base) :
    le tableau d'une machine partie avec elle s'en va ; une ligne ne la nomme plus, et part si elle ne nommait
    qu'elle (vide, elle vaudrait pour tous)."""
    async def run():
        store = SqlStore(tmp_path / "mind.db", tmp_path / "views.db", threaded=False)
        await store.open()
        try:
            settings = Settings(store, SecretBox.for_data(tmp_path))
            await settings.open()
            own = settings.of(BastionSettings)
            table = Table[BastionRule](lines=(
                BastionRule(who=("personne:user_2",), level=KNOWS),
                BastionRule(who=("personne:user_2", "personne:user_3"), level=KNOWS),
                BastionRule(who=(EVERYONE,), level=KNOWS)), default=BastionRule())
            for machine in (1, 2):
                await own.save_bastion_table(machine_resource(machine), table)
            forgot = await wiring.TablesForgetting(_Machines(), own).forget("personne:user_2")
            again = await wiring.TablesForgetting(_Machines(), own).forget("personne:user_2")
            return forgot, again, own.bastion_tables()
        finally:
            await store.close()

    forgot, again, left = asyncio.run(run())
    assert forgot == 1 and again == 0
    assert set(left) == {machine_resource(1)}
    assert [line.who for line in left[machine_resource(1)].lines] == [("personne:user_3",), (EVERYONE,)]


def test_the_tables_are_forgotten_by_a_port_the_wiring_gives():
    """Le port d'oubli des tableaux est bien posé par le câblage du domaine (lu par l'AST : ``wire`` range un
    ``TablesForgetting`` sous ``TABLES``)."""
    tree = ast.parse(Path(wiring.__file__).read_text(encoding="utf-8"))
    wire = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "wire")
    given = [n for n in ast.walk(wire) if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Name) and t.slice.id == "TABLES"
                     for t in n.targets)
             and isinstance(n.value, ast.Call) and getattr(n.value.func, "id", "") == "TablesForgetting"]
    assert len(given) == 1 and wiring.TABLES > wiring.NAME  # oublié après la base (l'ordre des noms)
