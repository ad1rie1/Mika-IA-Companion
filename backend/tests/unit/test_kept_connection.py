"""Une connexion gardée longtemps (``adapters.database.Kept``) : elle se referme même coupée par le serveur, ne sert
qu'un fil à la fois, et se remet d'une erreur.

Le 2026-10-14, sur le portable : après une nuit sans un mot, MariaDB avait coupé la connexion de lecture du magasin
(``wait_timeout``, 8 h) ; à l'arrêt, son ``rollback`` levait « MySQL server has gone away » et interrompait tout
l'arrêt. Une connexion coupée n'a plus rien à annuler.

Le 2026-12-06, au redémarrage du portable : la boucle et un fil à part lisaient en même temps sur la connexion de
lecture (« Packet sequence number wrong ») ; la transaction restée invalide faisait ensuite lever chaque lecture
(``PendingRollbackError``), santé comprise, jusqu'au redémarrage suivant.
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from mika.adapters.database import Kept


class Gone:
    """Une connexion que le serveur a coupée : la refermer lève, comme PyMySQL sur un tuyau rompu."""

    closed = False

    def close(self) -> None:
        self.closed = True
        raise OperationalError("ROLLBACK", None, BrokenPipeError(32, "Broken pipe"))


class Alive:
    closed = False

    def close(self) -> None:
        self.closed = True


def test_a_connection_cut_by_the_server_closes_without_failing_the_shutdown():
    gone = Gone()
    Kept(gone).close()  # ne lève pas
    assert gone.closed
    alive = Alive()
    Kept(alive).close()
    assert alive.closed


def test_anything_else_than_a_database_error_still_raises():
    class Broken:
        def close(self) -> None:
            raise RuntimeError("un vrai défaut")

    with pytest.raises(RuntimeError):
        Kept(Broken()).close()


class Shared:
    """Une connexion qui compte ceux qui s'en servent en même temps (SQLite : ``get`` ne la vérifie pas)."""

    dialect = SimpleNamespace(name="sqlite")

    def __init__(self) -> None:
        self.inside = 0
        self.most = 0
        self.rollbacks = 0
        self._count = threading.Lock()

    def use(self) -> str:
        with self._count:
            self.inside += 1
            self.most = max(self.most, self.inside)
        time.sleep(0.002)
        with self._count:
            self.inside -= 1
        return "lu"

    def rollback(self) -> None:
        self.rollbacks += 1


def test_a_kept_connection_serves_one_thread_at_a_time():
    conn = Shared()
    kept = Kept(conn)
    threads = [threading.Thread(target=lambda: [kept.run(lambda c: c.use()) for _ in range(10)]) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert conn.most == 1


def test_a_reader_inside_a_reader_does_not_wait_for_itself():
    kept = Kept(Shared())
    assert kept.run(lambda c: kept.run(lambda inner: inner.use())) == "lu"  # le même fil y rentre deux fois


def test_a_failed_read_rolls_back_and_the_next_one_reads():
    conn = Shared()
    kept = Kept(conn)

    def broken(_c):
        raise OperationalError("SELECT", None, RuntimeError("Packet sequence number wrong"))

    with pytest.raises(OperationalError):
        kept.run(broken)
    assert conn.rollbacks == 1  # la transaction invalide est annulée : la suivante ne lève plus PendingRollbackError
    assert kept.run(lambda c: c.use()) == "lu"


def test_a_failure_outside_the_database_rolls_nothing_back():
    conn = Shared()
    with pytest.raises(KeyError):
        Kept(conn).run(lambda c: {}["absent"])
    assert conn.rollbacks == 0
