"""Les routes du bastion (ADR 0331) : d'où part le flux d'octets d'une connexion SSH.

- **serveur** (``ServerRoute``) : le TCP direct, depuis le serveur de Mika. Le nom se résout **une fois** ; toutes ses
  adresses sont jugées, puis on se connecte à l'une d'elles, jamais à une seconde résolution. Une adresse publique suit
  la règle commune (``adapters/addresses.py``, ADR 0228) ; une adresse privée ou locale (le serveur lui-même compris)
  n'est permise que si l'appelant le dit (``local_ok`` : un opérateur, ou une machine qu'un opérateur a ouverte pour
  son propriétaire — c'est à lui d'en juger, la route ne fait que suivre) ; ``"prive"`` (le réseau local ouvert à
  tous les comptes) laisse les adresses privées, jamais le serveur lui-même (sa boucle locale, ses adresses). Le port
  où Mika écoute reste refusé.
- **rebond** (``JumpRoute``) : un canal ``direct-tcpip`` d'une connexion déjà ouverte, comme ``ssh -J``
  (``AsyncSshConnection.through``). L'adresse est jointe depuis la machine de rebond : la règle des adresses de ce
  serveur-ci ne la regarde pas.

Une route n'a que la forme d'asyncio (``create_connection(fabrique, hôte, port)``) : le client SSH lui donne la
fabrique de son protocole, et la route le branche sur son flux.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Collection
from typing import Any

from mika.adapters import addresses
from mika.ports.ssh import ROUTE_SERVER, RouteRefused, Unreachable

IP = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[list[IP]]]

#: les mots d'un refus, sans l'adresse résolue
_SAID = {addresses.PORT: "le port {port} est celui du serveur lui-même : refusé",
         addresses.PRIVATE: "« {host} » est une adresse du réseau local : permise à un opérateur seulement, ou sur "
                            "son ouverture",
         addresses.MACHINE: "« {host} » est le serveur lui-même : permis à un opérateur seulement, ou sur son "
                            "ouverture"}


async def resolve(host: str, port: int) -> list[IP]:
    """Les adresses d'un nom, une seule fois (une adresse écrite se rend telle quelle). ``Unreachable`` s'il ne se
    résout pas."""
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise Unreachable(f"« {host} » ne se résout pas") from exc
    return list(dict.fromkeys(ipaddress.ip_address(str(info[4][0]).split("%", 1)[0]) for info in infos))


class ServerRoute:
    """La route ``serveur`` : le TCP direct, sous la règle des adresses (ADR 0228), le réseau local permis sur
    ``local_ok`` (ADR 0331). ``local`` et ``server_ports`` : les adresses de la machine et les ports où Mika écoute
    (par défaut, ceux de ``adapters/addresses.py``) ; ``resolver`` : la résolution (les tests en donnent une)."""

    def __init__(self, *, local_ok: bool | str = False, resolver: Resolver = resolve,
                 local: Collection[IP] | None = None, server_ports: Collection[int] | None = None) -> None:
        # ``local_ok`` : vrai (ou ``"tout"``), le réseau local et le serveur lui-même ; ``"prive"``, les adresses
        # privées sans le serveur lui-même (``contracts/bastion.py::local_reach``) ; faux ou vide, rien
        self._local_ok = local_ok is True or local_ok == "tout"
        self._private_ok = self._local_ok or local_ok == "prive"
        self._resolve = resolver
        self._local = local
        self._server_ports = server_ports

    @property
    def name(self) -> str:
        return ROUTE_SERVER

    async def addresses(self, host: str, port: int) -> list[IP]:
        """Les adresses où se connecter, jugées : ``RouteRefused`` (``why`` : ``port``, ``private``, ``machine``) si
        la règle les refuse."""
        ips = await self._resolve(host, int(port))
        why = addresses.refusal(ips, int(port), local=self._local, server_ports=self._server_ports)
        if why == addresses.PRIVATE and self._private_ok and not self._local_ok and self._is_server(ips):
            why = addresses.MACHINE  # une adresse privée peut être le serveur lui-même : il reste aux opérateurs
        if why is None or (ips and (self._local_ok and why != addresses.PORT
                                    or self._private_ok and why == addresses.PRIVATE)):
            return ips
        raise RouteRefused(_SAID[why].format(host=host[:80], port=int(port)), why)

    def _is_server(self, ips: Collection[IP]) -> bool:
        """L'une de ces adresses mène au serveur lui-même : la boucle locale, l'adresse vide, ou l'une des siennes."""
        mine = addresses.LOCAL.get() if self._local is None else frozenset(self._local)
        for ip in ips:
            plain = (ip.ipv4_mapped or ip) if isinstance(ip, ipaddress.IPv6Address) else ip
            if plain.is_loopback or plain.is_unspecified or ip in mine or plain in mine:
                return True
        return False

    async def create_connection(self, protocol_factory: Callable[[], Any], host: str,
                                port: int) -> tuple[Any, Any]:
        loop = asyncio.get_running_loop()
        last: OSError | None = None
        for ip in await self.addresses(host, port):
            try:
                return await loop.create_connection(protocol_factory, str(ip), int(port))
            except OSError as exc:  # la suivante, s'il y en a une
                last = exc
        raise Unreachable(f"« {host[:80]} » ne répond pas sur le port {int(port)}") from last


class JumpRoute:
    """La route ``rebond:<machine>`` : un canal ``direct-tcpip`` d'une connexion ouverte (``conn`` : celle
    d'asyncssh), vers une machine que celle-ci joint. Elle tombe quand cette connexion se ferme."""

    def __init__(self, name: str, conn: Any, channel_error: type[Exception]) -> None:
        self._name = name
        self._conn = conn
        self._channel_error = channel_error

    @property
    def name(self) -> str:
        return self._name

    async def create_connection(self, protocol_factory: Callable[[], Any], host: str,
                                port: int) -> tuple[Any, Any]:
        try:
            return await self._conn.create_connection(protocol_factory, host, int(port))
        except (self._channel_error, OSError) as exc:
            raise Unreachable(f"le rebond n'ouvre pas de canal vers « {host[:80]} » sur le port {int(port)}") from exc


__all__ = ["IP", "JumpRoute", "Resolver", "ServerRoute", "resolve"]
