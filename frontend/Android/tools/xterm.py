#!/usr/bin/env python3
"""L'émulateur du terminal de Serveurs (ADR 0333) : xterm.js (licence MIT), le même que le client web, copié de ses
dépendances (`frontend/Web/node_modules/@xterm/…`) dans les assets de l'app (`app/src/main/assets/terminal/`), avec sa
licence. La page qui le montre (`terminal.html`, `terminal.js`) est écrite à la main, à côté : ce script n'y touche pas.

Une seule source : on met xterm à jour dans le client web (`npm install`), puis on relance

    python3 frontend/Android/tools/xterm.py           # copie les fichiers
    python3 frontend/Android/tools/xterm.py --check   # échoue si une copie a vieilli
"""

from __future__ import annotations

import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
WEB = ICI.parent.parent / "Web" / "node_modules" / "@xterm"
SORTIE = ICI.parent / "app" / "src" / "main" / "assets" / "terminal"

#: ce qui se copie : la source dans `node_modules/@xterm`, le nom dans les assets
FICHIERS = [
    ("xterm/lib/xterm.js", "xterm.js"),
    ("xterm/css/xterm.css", "xterm.css"),
    ("xterm/LICENSE", "LICENSE-xterm"),
    ("addon-fit/lib/addon-fit.js", "addon-fit.js"),
    ("addon-fit/LICENSE", "LICENSE-addon-fit"),
]


def main() -> int:
    check = "--check" in sys.argv[1:]
    manque = [src for src, _ in FICHIERS if not (WEB / src).is_file()]
    if manque:
        print(f"introuvable dans {WEB} : {', '.join(manque)} (lancer `npm install` dans frontend/Web)", file=sys.stderr)
        return 2
    vieux = []
    for src, nom in FICHIERS:
        data = (WEB / src).read_bytes()
        dest = SORTIE / nom
        if dest.is_file() and dest.read_bytes() == data:
            continue
        if check:
            vieux.append(nom)
            continue
        SORTIE.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"écrit {dest.relative_to(ICI.parent)}")
    if vieux:
        print(f"à recopier (python3 frontend/Android/tools/xterm.py) : {', '.join(vieux)}", file=sys.stderr)
        return 1
    if check:
        print(f"{len(FICHIERS)} fichiers d'xterm à jour")
    return 0


if __name__ == "__main__":
    sys.exit(main())
