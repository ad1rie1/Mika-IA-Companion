"""L'enregistreur d'écran du bastion (ADR 0334, ``adapters/ssh/recorder.py``) : asciicast v2, compressé.

- **ce qui s'écrit** : l'en-tête, ce que la machine affiche (daté), les changements de taille, les repères (une
  commande repérée, une injection : le nom de l'entrée) ;
- **rien de secret n'entre** : les valeurs données au départ, celles qu'une injection ajoute, sous toutes leurs formes,
  et un bloc de clé privée — le fichier décompressé ne les porte nulle part, même coupées entre deux morceaux ;
- **relisible en cours** de session, jusqu'au dernier événement complet ; fini, il le dit.
"""

from __future__ import annotations

import base64
import gzip

from mika.adapters.ssh.recorder import MARKER, OUTPUT, RESIZE, Recorder, read_cast, screen_text
from mika.contracts.bastion import MASK

PASSWORD = "mot-de-passe-du-compte-91"
INJECTED = "valeur-injectee-du-coffre-42"


class Ticks:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def test_a_session_is_written_as_asciicast_and_read_back(tmp_path):
    ticks = Ticks()
    path = tmp_path / "bastion" / "2026" / "12" / "7.cast.gz"
    rec = Recorder(path, cols=80, rows=24, started=1_795_000_000, title="nas", hide=[PASSWORD], monotonic=ticks)
    rec.output(b"$ ")
    ticks.t += 0.5
    rec.output("é".encode()[:1])  # un caractère coupé entre deux morceaux
    rec.output("é".encode()[1:] + b"\r\n")
    rec.resize(120, 40)
    ticks.t += 1.25
    rec.command("uptime")
    rec.output(b"up 3 days\r\n$ ")
    rec.close()
    cast = read_cast(path)
    assert cast.complete and cast.header["version"] == 2 and cast.header["width"] == 80
    assert cast.header["height"] == 24 and cast.header["timestamp"] == 1_795_000_000 and cast.header["title"] == "nas"
    kinds = [kind for _t, kind, _d in cast.events]
    assert RESIZE in kinds and MARKER in kinds and kinds[0] == OUTPUT
    assert screen_text(cast) == "$ é\r\nup 3 days\r\n$ "
    assert ("r", "120x40") in [(k, d) for _t, k, d in cast.events]
    assert [d for _t, k, d in cast.events if k == MARKER] == ["commande repérée : uptime"]
    times = [t for t, _k, _d in cast.events]
    assert times == sorted(times) and times[-1] == 1.75


def test_nothing_secret_enters_the_file(tmp_path):
    path = tmp_path / "s.cast.gz"
    rec = Recorder(path, cols=80, rows=24, started=0, hide=[PASSWORD])
    rec.output(f"[sudo] mot de passe : {PASSWORD[:7]}".encode())
    rec.output(f"{PASSWORD[7:]}\r\n".encode())
    rec.output(f"base64 {base64.b64encode(PASSWORD.encode()).decode()}\r\n".encode())
    rec.injected("Mot de passe MariaDB", [INJECTED])
    rec.output(f"echo {INJECTED}\r\n".encode())
    rec.command(f"mysql -p{INJECTED} -e 'select 1'")
    rec.output(b"-----BEGIN OPENSSH PRIVATE KEY-----\r\nb3BlbnNzaC1rZXktdjEAAAAA\r\n")
    rec.output(b"-----END OPENSSH PRIVATE KEY-----\r\n$ ")
    rec.close()
    raw = gzip.decompress(path.read_bytes()).decode()
    for secret in (PASSWORD, INJECTED, base64.b64encode(PASSWORD.encode()).decode(), "b3BlbnNzaC1rZXktdjEAAAAA",
                   PASSWORD[:7] + PASSWORD[7:]):
        assert secret not in raw
    cast = read_cast(path)
    markers = [d for _t, k, d in cast.events if k == MARKER]
    assert markers == ["injection de Mot de passe MariaDB", f"commande repérée : mysql -p{MASK} -e 'select 1'"]
    assert screen_text(cast).count(MASK) == 4


def test_a_session_still_open_reads_up_to_its_last_event(tmp_path):
    path = tmp_path / "ouverte.cast.gz"
    rec = Recorder(path, cols=80, rows=24, started=0)
    rec.output(b"ligne une\r\n")
    rec.pause()  # le flux se tait : ce qui attendait part, et le fichier se vide jusqu'ici
    cast = read_cast(path)
    assert not cast.complete and screen_text(cast) == "ligne une\r\n"
    rec.marker("commande repérée : ls")
    assert [d for _t, k, d in read_cast(path).events if k == MARKER] == ["commande repérée : ls"]
    rec.close()
    rec.output(b"apres la fin")  # rien ne s'écrit plus
    assert read_cast(path).complete and "apres" not in screen_text(read_cast(path))


def test_a_marker_is_one_masked_line(tmp_path):
    path = tmp_path / "m.cast.gz"
    with Recorder(path, cols=80, rows=24, started=0, hide=[PASSWORD]) as rec:
        rec.marker(f"commande repérée : echo {PASSWORD}\nreboot")
    markers = [d for _t, k, d in read_cast(path).events if k == MARKER]
    assert markers == [f"commande repérée : echo {MASK} reboot"]


def test_a_quiet_moment_does_not_let_half_a_secret_out(tmp_path):
    """Le terminal se tait 30 ms au milieu d'une valeur (un lien lent) : ``settle`` écrit l'invite, garde le début
    possible de la valeur, et la suite la masque entière (relecture F, M2 des surfaces)."""
    path = tmp_path / "bastion" / "1.cast.gz"
    rec = Recorder(path, cols=80, rows=24, started=1_795_000_000, hide=[PASSWORD], monotonic=Ticks())
    rec.output(f"$ cat .env\r\nmdp={PASSWORD[:7]}".encode())
    rec.settle()
    assert rec.holding
    rec.output(f"{PASSWORD[7:]}\r\n$ ".encode())
    rec.settle()
    rec.close()
    shown = "".join(data for _t, kind, data in read_cast(path).events if kind == OUTPUT)
    assert PASSWORD not in shown and PASSWORD[:7] not in shown and f"mdp={MASK}" in shown and shown.endswith("$ ")
