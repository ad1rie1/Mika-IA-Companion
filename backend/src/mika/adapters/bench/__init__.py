"""L'établi réel (ADR 0335) : un dossier par personne dans la cage de l'atelier, sans git.

- **La cage est celle de l'atelier** (``BwrapWorkshop``, ``adapters/cage.py``) : le système en lecture seule, un
  ``/tmp`` éphémère, le dossier seul inscriptible, un environnement reconstruit, tout borné ; sans bubblewrap, rien
  ne se lance. Aucun réseau, sauf une commande approuvée, dans le réseau à part (``pasta``), Internet seulement.
- **Un dossier par personne** (``etabli-<n>``, ``n`` tiré de sa clé : ``ports.bench.bench_number``), sans dépôt : sa
  taille est bornée (``BENCH_BYTES``), et ses programmes sont ceux de l'atelier, plus de quoi lire un format inconnu
  (``file``, ``xxd``, ``unzip``…) — seulement ceux que la machine a.
- **Rien de l'établi ne s'exécute** (``locked`` : le verrou Landlock de ``cage.exec_lock``) : un binaire reçu, un
  script avec son ``#!``, même rendus exécutables, ne se lancent pas ; seuls les programmes du système le font, et un
  interpréteur du système lit encore un script (``python3 lire.py``). Sans Landlock, rien ne se lance.
- **Une commande à la fois** : tant qu'une commande tourne dans un établi (ou qu'il se vide), le serveur n'y lit ni n'y
  écrit (``BenchBusy``) : un programme ne peut pas changer un chemin sous ses pieds pendant qu'il le suit.
- **À part, hors de tout établi** : le dernier usage de chacun (``.usage.json``, à l'instant que le moteur donne) et
  les sujets des pièces qu'on y a posées (``.pieces.json``). ``sweep`` vide entier ce qui dort depuis trop longtemps
  (un établi sans date en reçoit une au premier passage, plutôt que de partir) ; ``forget`` vide aussi chaque établi
  où une pièce venue de la personne oubliée a été posée — ce qu'on en a tiré (une archive dépliée, une conversion)
  part avec. Les deux fichiers ne s'écrivent que sous un même verrou, par un fichier temporaire à soi.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import shutil
import stat
import tempfile
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path

from mika.adapters import cage
from mika.adapters.workshop import ALLOWED as WORKSHOP_ALLOWED
from mika.adapters.workshop import BwrapWorkshop, Limits
from mika.ports.bench import (
    BENCH_BYTES,
    HEAD_BYTES,
    RECEIVED_DIR,
    RUNNERS,
    BenchBusy,
    bench_number,
    executable_kind,
    placed_name,
)
from mika.ports.workshop import RunResult
from mika.vocab.access import PERSON

log = logging.getLogger("mika.bench")

PREFIX = "etabli-"
#: ce qu'un établi peut lancer : ce que l'atelier lance, et de quoi regarder un fichier qu'on ne sait pas lire
ALLOWED = (*WORKSHOP_ALLOWED, "file", "xxd", "od", "hexdump", "strings", "stat", "du", "sha256sum", "base64", "jq",
           "unzip", "zip", "tar", "gzip", "gunzip", "xz", "bzip2", "zstd", "7z", "7za", "awk", "sed", "cut", "tr",
           "uniq", "touch", "ffprobe", "ffmpeg", "identify", "convert", "magick", "pdfinfo", "pdftotext",
           "blender", "assimp")
#: là où se rangent, à la racine et hors de tout établi, le dernier usage de chacun, les sujets de ses pièces et les
#: exécutables qu'on y a posés
USAGE, PIECES, EXECUTABLES = ".usage.json", ".pieces.json", ".executables.json"
INDEXES = (USAGE, PIECES, EXECUTABLES)
LIMITS = replace(Limits(), workshop_bytes=BENCH_BYTES)
#: ce qu'on dit d'un établi occupé (l'outil le dit avec ses mots)
BUSY = "une commande travaille dans l'établi : attends qu'elle ait fini"


class BwrapBench:
    """``ports.bench.BenchPort`` : un établi par personne, dans la cage de l'atelier."""

    def __init__(self, root: Path, *, timeout_s: float = 120.0, bwrap: str | None = None,
                 which: Callable[[str], str | None] = shutil.which, pasta: str | None = None,
                 ip: str | None = None) -> None:
        self.cage = BwrapWorkshop(root, allowed=ALLOWED, timeout_s=timeout_s, bwrap=bwrap, which=which,
                                  limits=LIMITS, pasta=pasta, ip=ip, prefix=PREFIX, git=False, place="l'établi",
                                  tools="bench_", locked=True)
        self.root = self.cage.root
        self._lock = threading.Lock()  # les deux fichiers à part, et ce qui occupe chaque établi
        self._running: set[int] = set()  # une commande y tourne, ou il se vide : à elle seule
        self._using: dict[int, int] = {}  # le serveur y lit ou y écrit (plusieurs à la fois)

    # ── une chose à la fois ──
    def busy(self, person: str) -> bool:
        n = bench_number(person)
        with self._lock:
            return n in self._running or bool(self._using.get(n))

    @contextlib.contextmanager
    def _host(self, n: int) -> Iterator[None]:
        """Le serveur lit ou écrit dans l'établi : jamais pendant qu'une commande y tourne."""
        with self._lock:
            if n in self._running:
                raise BenchBusy(BUSY)
            self._using[n] = self._using.get(n, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                left = self._using.get(n, 1) - 1
                if left > 0:
                    self._using[n] = left
                else:
                    self._using.pop(n, None)

    @contextlib.contextmanager
    def _alone(self, n: int, *, force: bool = False) -> Iterator[None]:
        """Une commande, ou le vidage : seule dans l'établi (``force`` : l'oubli, qui n'attend personne)."""
        with self._lock:
            if not force and (n in self._running or self._using.get(n)):
                raise BenchBusy(BUSY)
            self._running.add(n)
        try:
            yield
        finally:
            with self._lock:
                self._running.discard(n)

    # ── le dossier ──
    def exists(self, person: str) -> bool:
        return self.cage.exists(bench_number(person))

    async def tree(self, person: str, path: str = ".") -> list[str]:
        n = bench_number(person)
        with self._host(n):
            return await self.cage.tree(n, path)

    async def read(self, person: str, path: str) -> str:
        n = bench_number(person)
        with self._host(n):
            return await self.cage.read(n, path)

    async def write(self, person: str, path: str, content: str) -> str:
        n = bench_number(person)
        with self._host(n):
            return await self.cage.write(n, path, content)

    async def put(self, person: str, name: str, data: bytes, *, subjects: Sequence[str] = ()) -> str:
        n = bench_number(person)
        with self._host(n):
            return await self._put(n, name, data, subjects)

    async def _put(self, n: int, name: str, data: bytes, subjects: Sequence[str]) -> str:
        clean = placed_name(name)
        stem, dot, ext = clean.rpartition(".")
        if not dot or not stem:
            stem, dot, ext = clean, "", ""
        rel, i = f"{RECEIVED_DIR}/{clean}", 1
        while (self.cage.folder(n) / rel).exists() or (self.cage.folder(n) / rel).is_symlink():
            i += 1
            rel = f"{RECEIVED_DIR}/{stem} ({i}){dot}{ext}"
        wanted = sorted({str(s).strip() for s in subjects if str(s).strip()})
        if wanted:  # d'abord qui l'a envoyée : une pièce posée sans ses sujets échapperait à l'oubli
            self._remember(PIECES, n, wanted)
        if executable_kind(clean, bytes(data[:HEAD_BYTES])):  # un exécutable : aucun interpréteur ne le recevra
            self._remember(EXECUTABLES, n, [rel])
        return await self.cage.write_bytes(n, rel, data)

    def _remember(self, index: str, n: int, values: Sequence[str]) -> None:
        with self._lock:
            kept = self._read(index)
            kept[str(n)] = sorted({*kept.get(str(n), []), *values})
            self._write(index, kept)

    def _received_executable(self, n: int, argv: Sequence[str]) -> str:
        """L'argument d'un interpréteur (``RUNNERS``) qui désigne un exécutable posé, ou ``""``."""
        if not argv or Path(str(argv[0])).name not in RUNNERS:
            return ""
        with self._lock:
            marked = set(self._read(EXECUTABLES).get(str(n), []))
        if not marked:
            return ""
        base = self.cage.folder(n).resolve()
        for arg in (str(a) for a in argv[1:]):
            for candidate in {arg, arg.split("=", 1)[-1]}:
                try:
                    rel = (base / candidate).resolve().relative_to(base).as_posix()
                except (OSError, RuntimeError, ValueError):
                    continue
                if rel in marked:
                    return arg
        return ""

    async def run(self, person: str, argv: Sequence[str], *, timeout_s: float | None = None,
                  network: bool = False) -> RunResult:
        n = bench_number(person)
        if named := self._received_executable(n, argv):
            return RunResult(tuple(str(a) for a in argv), None, refused=(
                f"« {named} » est un exécutable reçu : il ne se lance jamais, pas même par {Path(str(argv[0])).name} ; "
                f"regarde-le seulement (file, strings, xxd, sha256sum)"))
        with self._alone(n):
            return await self.cage.run(n, argv, timeout_s=timeout_s, network=network)

    async def fingerprint(self, person: str) -> str:
        n = bench_number(person)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._fingerprint, self.cage.folder(n))

    @staticmethod
    def _fingerprint(top: Path) -> str:
        h = hashlib.sha256()
        if top.is_symlink() or not top.is_dir():
            return ""
        stack = [""]
        while stack:
            rel = stack.pop()
            try:
                with os.scandir(top / rel if rel else top) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError:
                h.update(f"?{rel}\n".encode("utf-8", "surrogateescape"))
                continue
            for e in entries:
                path = f"{rel}/{e.name}" if rel else e.name
                try:
                    st = e.stat(follow_symlinks=False)
                    if stat.S_ISLNK(st.st_mode):
                        line = f"l {path} {os.readlink(e.path)}"
                    elif stat.S_ISDIR(st.st_mode):
                        line = f"d {path} {st.st_mode & 0o7777:o}"
                        stack.append(path)
                    else:
                        line = f"f {path} {st.st_size} {st.st_mtime_ns} {st.st_mode & 0o7777:o}"
                except OSError:
                    line = f"? {path}"
                h.update((line + "\n").encode("utf-8", "surrogateescape"))
        return h.hexdigest()[:32]

    # ── ce qui est rangé à part ──
    def _read(self, name: str) -> dict:
        try:
            data = json.loads((self.root / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, name: str, data: dict) -> None:
        cage.private_root(self.root)
        fd, partial = tempfile.mkstemp(dir=self.root, prefix=f"{name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, sort_keys=True)
            os.replace(partial, self.root / name)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(partial)
            raise

    def _usage(self) -> dict[str, int]:
        return {str(k): int(v) for k, v in self._read(USAGE).items() if isinstance(v, int)}

    def touch(self, person: str, now: int) -> None:
        with self._lock:
            usage = self._usage()
            usage[str(bench_number(person))] = int(now)
            self._write(USAGE, usage)

    def _numbers(self) -> list[int]:
        if not self.root.is_dir():
            return []
        out = []
        for d in self.root.iterdir():
            tail = d.name.removeprefix(PREFIX)
            if d.name.startswith(PREFIX) and tail.isdecimal() and d.is_dir() and not d.is_symlink():
                out.append(int(tail))
        return out

    def _dozing(self, n: int, now: int, idle_us: int) -> bool:
        with self._lock:
            last = self._usage().get(str(n))
        return last is not None and now - last >= idle_us

    def _empty(self, n: int, *, idle: tuple[int, int] | None = None) -> bool:
        """Vide l'établi ``n`` (et ce qu'on gardait de lui à part). ``idle`` (le ménage) : seulement s'il n'est pas
        occupé et qu'il dort encore depuis ``idle_us`` à ``now`` — relu l'établi tenu, juste avant d'effacer : un
        ``touch`` d'il y a un instant le sauve. Sans ``idle`` (l'oubli) : quoi qu'il fasse."""
        try:
            with self._alone(n, force=idle is None):
                if idle is not None and not self._dozing(n, *idle):
                    return False
                gone = self.cage.remove(n)
        except BenchBusy:
            return False
        if self.cage.exists(n):  # ce qui a résisté reste, et se retentera au prochain passage
            log.warning("un établi n'a pas pu être vidé entier : %s%d", PREFIX, n)
            return False
        with self._lock:
            for name in INDEXES:
                kept = self._read(name)
                if kept.pop(str(n), None) is not None:
                    self._write(name, kept)
        return gone

    async def sweep(self, now: int, idle_us: int) -> int:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._sweep, now, idle_us)

    def _sweep(self, now: int, idle_us: int) -> int:
        alive = set(self._numbers())
        with self._lock:  # un établi sans date : l'horloge part d'ici ; ce qu'on gardait d'un établi parti s'efface
            usage = self._usage()
            kept = {k: v for k, v in usage.items() if k.isdecimal() and int(k) in alive}
            kept.update({str(n): int(now) for n in alive if str(n) not in kept})
            if kept != usage:
                self._write(USAGE, kept)
            for name in (PIECES, EXECUTABLES):
                kept_here = self._read(name)
                if (left := {k: v for k, v in kept_here.items() if k.isdecimal() and int(k) in alive}) != kept_here:
                    self._write(name, left)
        idle = (now, idle_us)
        emptied = sum(1 for n in sorted(alive) if self._dozing(n, *idle) and self._empty(n, idle=idle))
        if emptied:
            log.info("établis vidés après %d jours sans usage : %d", idle_us // 86_400_000_000, emptied)
        return emptied

    async def forget(self, subject: str) -> int:
        key = (subject or "").strip()
        if not key:
            return 0
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._forget, key)

    def _forget(self, key: str) -> int:
        doomed = {bench_number(person) for person in (key, key.removeprefix(PERSON))}
        with self._lock:
            doomed |= {int(n) for n, subjects in self._read(PIECES).items()
                       if n.isdecimal() and isinstance(subjects, list) and key in subjects}
        # l'oubli n'attend pas : une commande en cours garde un dossier effacé, et rien n'en revient
        return sum(1 for n in sorted(doomed) if self._empty(n))


__all__ = ["BwrapBench"]
