# § 6. Outils : la matrice de tes droits

Ce que Mika fait de chacun de ses outils **pour toi**, par chaque canal et à chaque moment, et seule quand elle
travaille. Chaque case est la décision même de la porte d'offre ; pour un service ou une app de la Forge, la ligne de
leurs accès. Le code fait foi dans `app/me/rights.py` ; ce que le moteur en fait : `docs/moteur/api-moi.md` et
`docs/moteur/droits.md`.

| Route | Ce qu'elle fait |
|---|---|
| `GET /api/moi/rights` | la matrice : tes outils, tes comptes, les services et les apps qui te sont ouverts |

## Les règles à ne pas casser (ADR 0209)

- Rien n'y montre les lignes d'une famille, ni les droits d'une autre personne : le pourquoi d'une case ne dit que la
  part de la ligne qui te concerne.
- Le numéro de la ligne (`line`) et la page de la console (`href`) vont à une opératrice seulement (vides sinon).

## `GET /api/moi/rights`

```json
{"canals": [{"key": "web", "label": "Chat web"}, {"key": "salon", "label": "Un salon"},
            {"key": "mobile", "label": "App Android"}, {"key": "teams", "label": "Teams"},
            {"key": "courrier", "label": "Courrier"}, {"key": "seule", "label": "Elle seule"}],
 "moments": [{"key": "reply", "label": "quand elle te répond"},
             {"key": "initiative", "label": "quand elle te parle d'elle-même"},
             {"key": "work", "label": "quand elle travaille seule"}],
 "groups": [
   {"key": "families", "title": "Ses propres outils", "resources": [
     {"key": "famille:email", "title": "Courrier", "description": "…", "href": "", "tools": [
       {"name": "email_read", "label": "Ouvrir un de tes mails", "description": "…", "acts": false,
        "cells": {"web/reply": {"level": "seule", "keep": "public", "why": "toi, toujours", "line": "",
                                "reason": "", "owned": false},
                  "seule/work": {"…": "…"}}}]}]},
   {"key": "accounts", "title": "Tes comptes", "resources": [
     {"key": "courrier:pro", "kind": "mail", "title": "Atelier", "address": "…", "family": "famille:email",
      "rules": {"canal": "courrier:pro", "set": false, "common": false, "default": {"…": "…"},
                "lines": [{"who": "tout le monde", "when": "toujours", "prepare": false, "reply": "accord",
                           "reply_words": "ton accord"}]}}]},
   {"key": "services", "title": "Services", "resources": [{"key": "mcp:meteo", "title": "Service « meteo »",
                                                           "description": "La météo d'une ville.", "href": "",
                                                           "tools": ["…"]}]},
   {"key": "apps", "title": "Apps de la Forge", "resources": []}]}
```

### Les cases

- Une case est `<canal>/<moment>` : `reply` et `initiative` pour chaque canal qui parle, `work` pour `seule`. Une case
  absente (`null`) : l'outil ne sert pas à ce moment.
- Un outil : `label`, ce qu'il fait, dit à la personne (« Te promettre un rappel », ADR 0208), vide pour un outil venu
  d'ailleurs (un service, une app), que `description` nomme alors ; `description`, sa consigne au modèle (où « tu »,
  c'est elle) ; `acts`, un outil qui agit.
- `level` : `seule` (elle s'en sert), `carte` (elle te demande, une carte dans ton chat), `toi` (ton accord), `non`.
  `keep` : ce qu'elle garde de ce qu'il rend (`public` un savoir, `perso` un souvenir, `prive` une confidence,
  `rien`).
- `why` : pourquoi, dit à la personne — qui la ligne désigne (toi, ses proches, tout le monde ; elle seule au travail)
  et quand, ou « par défaut : personne » ; puis « ce canal le restreint », ou la raison du plafond, s'ils ont serré.
  Une case d'un service redit la ligne de son service ; celle d'une app, la ligne de son app ou de son projet
  (ADR 0219), sinon « les accès de cette app te l'ouvrent » (ou ne te l'ouvrent pas).
- `reason` : ce qui le ferme avant ses lignes — `when` (la condition qu'il déclare sur qui est en face : `why` la
  dit), `needs` (son service n'est pas configuré), `fits` (les accès de sa ressource).
- `owned` : ouvert parce qu'une ressource de l'outil est à toi (une boîte à ton nom, ADR 0185) ou qu'on te la
  partage, au niveau de ce partage : `lire` n'ouvre que les outils qui lisent, `preparer` aussi celui qui prépare une
  réponse, `servir` aussi celui qui range.
- `line` : la ligne même, telle que la console la dit (« ligne 2 — serré par le canal … ») ; `href` d'une famille,
  d'un service ou d'une app : la page de la console où se lit son tableau (`/admin/reglages/droits?detail=…`).

### Les groupes

- `families` : ses propres outils, famille par famille.
- `accounts` : chaque boîte et chaque compte Teams à toi (pas ceux qu'on te partage : leur règle est l'affaire de leur
  propriétaire). `kind` (`mail`, `teams`), `title`, `address` (une boîte), `family` (ses outils, les mêmes pour tous
  tes comptes de cette sorte, et leurs cases sont dans `families`).
- `rules` d'un compte : la règle qui vaut pour son canal, telle que le courrier et Teams la lisent. `canal` ; `set` :
  la sienne ; sinon `common` : celle de tout son canal, réglée dans la console ; ni l'une ni l'autre : son minimum
  vital. `lines` et `default` : `who`, `when`, `prepare` (préparer d'elle-même), `reply` (`seule`, `accord`,
  `brouillon`, `non`), `reply_words`. Elle en règle `prepare` et `reply` dans Paramètres (§ 7, ADR 0207).
- `services`, `apps` : seulement ceux qu'au moins une case t'ouvre ; une app dit son titre. Un service qu'une personne
  a branché (ADR 0192) dit son but (`description`, le `purpose` qu'elle lui a donné). Un service du système (`web`) a
  un titre et un but écrits pour la personne (`app/domains/tools/system.py`, ADR 0219). Un service de l'opératrice,
  sans propriétaire, n'en dit rien (`description` vide).
- Les services qu'on te partage sans qu'aucune case ne t'en ouvre encore se lisent dans `GET …/mcp/services`
  (`received`, § 8).
