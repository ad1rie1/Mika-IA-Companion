"""Le magasin se lit depuis la boucle et depuis des fils à part (``asyncio.to_thread``, l'observateur du courrier)
en même temps, sans que sa connexion de lecture se désaccorde.

Le 2026-12-06, au redémarrage du portable (MariaDB) : deux lectures croisées sur la même connexion PyMySQL
(« Packet sequence number wrong »), puis chaque lecture levait jusqu'au redémarrage suivant. Sous SQLite, la
connexion de lecture refusait un autre fil que le sien ; avec ``--mariadb``, ce test garde le cas du portable.
"""

from __future__ import annotations

import threading

from tests.conftest import make_mind
from tests.fixtures.toys import BUMPED, COUNTER


async def test_reads_from_many_threads_at_once_all_succeed(tmp_db):
    mind = make_mind(tmp_db, [COUNTER], threaded=True)
    await mind.boot()
    await mind.append([BUMPED.draft(by=1)], emitter="counter", correlation="t")
    store = mind.store
    errors: list[BaseException] = []
    start = threading.Barrier(6)

    def reader() -> None:
        start.wait()
        try:
            for _ in range(40):
                assert store.latest_snapshot() is None or store.latest_snapshot().seq >= 0
                store.query_mind("SELECT 1")
                store.pending_outbox()
                store.subjects("")
        except BaseException as exc:  # noqa: BLE001 — chaque erreur d'un fil remonte au test
            errors.append(exc)

    threads = [threading.Thread(target=reader) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert store.query_mind("SELECT 1") == [(1,)]  # et la connexion reste saine après
    await mind.close()
