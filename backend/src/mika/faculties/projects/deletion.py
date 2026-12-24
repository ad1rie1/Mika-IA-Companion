"""Supprimer un projet archivé (ADR 0341) : ce qui la refuse, ce qu'elle efface, et ce qui s'efface après son commit.

L'événement (``faculty.DELETED``) et son réducteur sont ceux du projet lui-même, dans ``faculty.py`` : le projet sort de
l'état, et les autres s'en détachent (``faculty.detached``). Ses pages de documentation et son registre sortent de leurs
projections en lisant le même événement (``docs.py``, ``tracker.py``). L'action ``projects.supprimer``
(``actions.py``, avec ce qui la refuse : ``deletion_refusal``) dit au noyau ce qu'efface son ajout (``erasure`` : les
contenus de ses événements, dans la transaction même de l'ajout ; les traces de ses épisodes, juste après —
``Done.erase``). Elle ne touche au magasin qu'en lecture.
Sur disque, après le commit (``_erased``) : son atelier entier et les images de sa documentation.

Ce qui reste, et pourquoi, est dans la décision : ce qu'elle en a dit en conversation, ses souvenirs, les fichiers déjà
remis à une personne, les tickets qu'il a ouverts chez un autre projet.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from mika.contracts import projects as c
from mika.contracts import runtime as rt
from mika.contracts import wakeup as wakeup_c
from mika.faculties.projects import docs
from mika.faculties.projects.atelier import tidy_views
from mika.faculties.projects.faculty import DELETED, PROJECTS
from mika.kernel.faculty import CAPABILITY_LANE, WORKS
from mika.kernel.operate import Erasure
from mika.ports.shares import valid_id
from mika.vocab.episodes import project_target

#: les événements relus du journal par page
PAGE = 1000
#: les épisodes nommés par requête
CHUNK = 500

def _all(store: Any, types: Collection[str], *, where: tuple[str, Any] | None = None,
         correlations: Collection[str] | None = None) -> list[Any]:
    """Tous les événements de ces types (tels qu'écrits), par pages."""
    out: list[Any] = []
    before: int | None = None
    while True:
        got = store.latest(types, PAGE, where=where, before=before, correlations=correlations)
        out.extend(got)
        if len(got) < PAGE:
            return out
        before = got[-1].seq


def _texts() -> list[str]:
    """Les événements qui gardent un texte d'un projet et le nomment (``project``) : les siens, ceux de son contrat, et
    les réveils qui lui sont adressés. ``projects.created`` ne le nomme pas : c'est lui (son numéro)."""
    kinds = (*PROJECTS.events.values(), c.OBJECTIVE_CLOSED, c.RUN_REPORTED, wakeup_c.CALLED)
    return sorted({t.name for t in kinds if t.content_fields} - {c.PROJECT_CREATED.name})


def erasure(store: Any, project: int) -> Erasure:
    """Ce qui s'efface d'un projet supprimé, lu dans le journal : les contenus de sa création et de chacun de ses
    événements, de ses propositions et de leurs décisions, de ce que ses épisodes ont dit (leurs énoncés, les comptes
    rendus des réveils qu'ils traitaient) — et les traces de ces épisodes."""
    target = project_target(project)
    seqs = {project}
    seqs.update(e.seq for e in _all(store, _texts(), where=("project", project)))
    seqs.update(e.seq for e in _all(store, [rt.EFFECT_PROPOSED.name, rt.EFFECT_RESOLVED.name],
                                    where=("context", target)))
    episodes = sorted({e.correlation for e in _all(store, [rt.EPISODE_STARTED.name], where=("target", target))})
    for i in range(0, len(episodes), CHUNK):
        seqs.update(e.seq for e in _all(store, [rt.UTTERANCE.name, wakeup_c.REPORTED.name],
                                        correlations=episodes[i:i + CHUNK]))
    return Erasure(tuple(sorted(seqs)), tuple(episodes))


def _files(events: Iterable[Any]) -> list[str]:
    """Les octets des images qu'une documentation a reçues (``doc_image_added``), lus dans leurs enveloppes."""
    out = set()
    for e in events:
        file = str(json.loads(e.data).get("file") or "")
        if valid_id(file):
            out.add(file)
    return sorted(out)


@PROJECTS.effect(DELETED, lane=CAPABILITY_LANE, slots=WORKS, deadline_s=300.0)
async def _erased(ev: Any, ports: Mapping[str, Any]) -> None:
    """Après le commit : son atelier entier (son dossier, ses vues des autres, sa copie de relecture) et les octets
    des images de sa documentation s'effacent ; les projets qui le lisaient ne gardent aucune vue de lui (le ménage
    des vues, ``atelier.tidy_views``). Idempotent, rejouable."""
    project = ev.data.project
    workshop = ports.get("workshop")
    if workshop is not None:
        await workshop.erase(project)
        await tidy_views(ev, ports)
    images, store = ports.get(docs.PORT), ports.get("store")
    if images is not None and store is not None:
        files = _files(_all(store, [docs.DOC_IMAGE_ADDED.name], where=("project", project)))
        if files:
            await images.delete(tuple(files))
