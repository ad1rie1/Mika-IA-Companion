# Derrière un mandataire TLS

**Pour le chat sur Internet**, utilise [le site web en fin de page](#servir-le-client-web-de-tous-les-jours).
Les deux exemples intermédiaires relaient aussi la console. Réserve-les à une adresse privée protégée par
un VPN ou une règle de pare-feu. Crée le premier compte avant d’ouvrir un accès distant.

## Configurer le moteur

Le moteur reste sur la boucle locale. Ces trois options de `serve` règlent l’accès via le mandataire.

- `--origin https://mika.example.org` déclare l'origine du chat Web. Répète l’option pour chaque
  autre origine autorisée. Cette liste remplace les origines de développement.
- `--behind-proxy` : l'adresse du client est lue dans `X-Forwarded-For` (envoyé
  par un mandataire **local** seulement — 127.0.0.1, ::1) ; l'étranglement des
  connexions vise alors la vraie adresse. Implique `--cookie-secure`. Sans elle,
  derrière un mandataire, l'étranglement verrait tous les clients en 127.0.0.1
  et les cookies partiraient sans `Secure` : la première requête qui porte un
  en-tête de mandataire (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `Via`) est
  signalée au journal (« mandataire non déclaré : lance avec --behind-proxy »).
- `--cookie-secure` : cookies de session et CSRF marqués `Secure`.

**Le coffre** (ADR 0329) ne rend ni ne reçoit une valeur en http hors de la boucle locale et du réseau local (403
`insecure_transport`, `docs/protocole-moi/coffre.md`). Avec `--behind-proxy`, le moteur lit le schéma
dans `X-Forwarded-Proto`. Caddy le transmet automatiquement. Avec nginx, garde la directive
`proxy_set_header X-Forwarded-Proto $scheme;` pour que le coffre reconnaisse les connexions HTTPS.

Remplace les deux domaines par les tiens. Si tu n’exposes pas la console derrière un mandataire privé,
retire son option `--origin`. Conserve dans chaque origine le port affiché par le navigateur s’il diffère de 443.
Lance `sudo systemctl edit mika` et ajoute cette surcharge.

```ini
[Service]
ExecStart=
ExecStart=/opt/mika/backend/.venv/bin/python -m mika --data /var/lib/mika serve --host 127.0.0.1 --port 8001 \
    --origin https://mika.example.org --origin https://console.example.org --behind-proxy
```

Redémarre le moteur avec `sudo systemctl restart mika`. La déclaration d’une origine ne crée aucune route.
Seul le mandataire privé doit relayer la console. L’atelier 3D vérifie que l’origine de la page correspond à
l’hôte de la requête, port compris. Si Mika reçoit la requête en HTTP après la terminaison TLS, elle accepte
l’origine HTTPS correspondante uniquement si elle figure dans les origines déclarées.

Le mandataire **doit** transmettre l'adresse du client (`X-Forwarded-For`) et ne
relayer de `/mcp/` que la console MCP (`/mcp/console/`). Le relais de Claude Code
et les outils prêtés (`/mcp/pret/<nom>`) ne servent que la machine elle-même et
refusent toute requête qui porte un en-tête de mandataire : fermer leur chemin
chez le mandataire est la seconde porte. La console MCP les refuse aussi, tant
qu'une opératrice ne l'ouvre pas au réseau (Outils › Prêter à un agent, ADR 0126) ;
ouverte, elle répond au travers du mandataire, jeton toujours exigé. Sans TLS, ce
jeton passe en clair : ne l'ouvre ainsi que sur un réseau local.

Ce qui le dimensionne, c'est la console, pas les pings des clients (toutes les
20 s) : un corps de requête d'au moins 5 Mo plus la marge du formulaire (un
dépôt de fichier, `kernel/forms.py::UPLOAD_MAX`), et un délai de lecture
au-dessus de son plus long appel synchrone, « Rejouer avec… » un autre
fournisseur, borné à 300 s
(`adapters/llm/gateway.py::DEFAULT_DEADLINES["background"]`). Une de ces bornes
qui change fait changer ces réglages.

## Relayer le moteur et la console sur un réseau privé

Caddy transmet lui-même l’adresse du client.

```
console.example.org {
    @mcp {
        path /mcp /mcp/*
        not path /mcp/console /mcp/console/*
    }
    respond @mcp 404
    reverse_proxy 127.0.0.1:8001
}
```

Avec nginx, ajoute ces emplacements au bloc `server` du site HTTPS privé. La variable `$http_host`
préserve un éventuel port dans `Host`, par exemple `console.example.org:8443`.

```nginx
location /mcp/console/ {                              # la console MCP, si on l'ouvre au réseau
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
location /mcp/ { return 404; }
location / {
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;          # la WebSocket (/ws)
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $http_host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 52m;                         # un dépôt de fichier, un mail et ses pièces (50 Mo, ADR 0214)
    proxy_read_timeout 330s;                          # « Rejouer avec… », 300 s au plus
}
```

L'application Android (ADR 0062) est un client natif : elle n'a pas d'origine à
déclarer (`--origin` ne la concerne pas), et passe `Authorization: Bearer …` et
`X-Mika-Presence` à la mise à niveau de `/ws` ; Caddy et nginx les transmettent
tels quels (ne les retire pas). Les fichiers qu'elle télécharge (`/files/…`)
passent par le même mandataire. Fermée, elle ne garde rien d'ouvert : ses
messages lui arrivent par [Firebase](telephone.md) (ADR 0077).

Les journaux du mandataire sont indépendants de ceux de Mika. Évite de journaliser les paramètres
des URL, en particulier le code et l’état du retour OAuth de Google. Ne partage jamais une URL complète
de connexion dans un ticket.

## Servir le client web de tous les jours

L’exemple ci-dessous réserve un nom de domaine au chat. Remplace `mika.example.org` par ton domaine.
Utilise la même origine HTTPS dans `--origin` et dans le navigateur. Active aussi `--behind-proxy`.
Pour [Google Agenda](google.md), déclare chez Google l’URI
`https://mika.example.org/api/moi/agenda/google/retour`, port inclus si tu en utilises un autre que 443.

### Construire le site

Installe Node.js (par exemple la version 24), npm et rsync. La construction écrit à deux endroits.

| Contenu | Destination sur le serveur |
|---|---|
| Client du chat servi par Caddy | `/opt/mika/frontend/Web/dist/` |
| Atelier 3D servi par le moteur | `/opt/mika/backend/src/mika/inspector/static/dist/appearance/` |

Si le dépôt de [l’installation](../README.md) appartient à root, lance ce bloc dans Bash avec ton compte
habituel sur le serveur. Il extrait les sources du commit installé dans un dossier temporaire et lance npm
sans privilèges. Pour installer **seulement l’atelier**, remplace `chat=1` par `chat=0`.

```bash
(
  set -euo pipefail
  chat=1
  build=$(mktemp -d "$HOME/mika-build.XXXXXXXX")
  trap 'rm -rf -- "$build"' EXIT
  sudo git -C /opt/mika archive HEAD frontend/Web frontend/Assets | tar -x -C "$build"
  cd "$build/frontend/Web"
  npm ci --include=dev
  if [ "$chat" = 1 ]; then
    VITE_BACKEND_ORIGIN= VITE_MIKA_VRM_URL=/ext/models/mika-libre.vrm npm run build
    sudo install -d -m 755 /opt/mika/frontend/Web/dist
    sudo rsync -rtp --chmod=D755,F644 dist/ /opt/mika/frontend/Web/dist/
  else
    npm run atelier
  fi
  atelier=backend/src/mika/inspector/static/dist/appearance
  test -s "$build/$atelier/editor.mjs"
  sudo install -d -m 755 "/opt/mika/$atelier"
  sudo rsync -rtp --chmod=D755,F644 "$build/$atelier/" "/opt/mika/$atelier/"
)
```

La valeur vide de `VITE_BACKEND_ORIGIN` fait utiliser l’adresse de la page. Si tu construis sur une autre
machine, exécute les commandes npm dans `frontend/Web/` à la même révision Git que le serveur, puis transfère
les deux dossiers du tableau. À chaque mise à jour du chat, actualise aussi les ressources ci-dessous.

### Limiter les fichiers servis

Le navigateur télécharge directement les fichiers sous `/ext/`. Utilise un dossier public distinct du dépôt.
Depuis la racine du dépôt, ces commandes préparent les fichiers nécessaires dans un dossier initialement vide.
Garde les portraits privés, le modèle acheté `default.vrm` et les sources FBX hors de ce dossier.
L’absence des portraits n’empêche pas l’affichage du modèle libre.

```bash
cd /opt/mika
public=/var/www/mika/ext
sudo install -d -m 755 "$public/fonts" "$public/models" "$public/animations" "$public/motions"
sudo install -m 644 backend/src/mika/inspector/static/fonts/*.woff2 backend/src/mika/inspector/static/fonts/OFL.txt "$public/fonts/"
sudo install -m 644 frontend/Assets/models/mika-libre.vrm "$public/models/"
sudo install -m 644 frontend/Assets/animations/manifest.json "$public/animations/"
sudo install -m 644 frontend/Assets/atelier/motions/*.json.gz "$public/motions/"
```

Les mouvements sont facultatifs. Si tu ne disposes pas des droits nécessaires pour les diffuser, omets la
dernière commande et laisse le dossier des mouvements vide. Le modèle garde ses expressions et une pose
d’attente. Lors des mises à jour, vérifie aussi les anciens fichiers du dossier public.

### Configurer Caddy

Utilise ce bloc pour le domaine du chat. Les routes de la console, de l’inspecteur et du relais MCP restent
sur le réseau privé. Les liens qui ouvrent la console demandent donc une connexion à son adresse privée.

```caddyfile
mika.example.org {
    @private path /admin /admin/* /inspecteur /inspecteur/* /mcp /mcp/*
    handle @private {
        respond 404
    }
    handle_path /ext/* {
        root * /var/www/mika/ext
        file_server
    }
    @server path /api/* /auth/* /ws /ws/* /files/*
    handle @server {
        reverse_proxy 127.0.0.1:8001
    }
    handle {
        root * /opt/mika/frontend/Web/dist
        file_server
    }
}
```

Avec Caddy installé comme service, vérifie la configuration avant de la recharger.

```bash
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile &&
  sudo systemctl reload caddy
```

Le bloc public ne relaie pas `/health`. Depuis le serveur, vérifie le moteur avec
`curl -fsS http://127.0.0.1:8001/health`. Depuis la console privée, ouvre **Réglages › Personnage › Apparence**
et vérifie que l’aperçu se charge. Sur le domaine du chat, contrôle les points suivants.

| Vérification | Résultat attendu |
|---|---|
| Ouvrir le site, se connecter et envoyer un message | La conversation se met à jour sans recharger la page |
| Charger `/ext/models/mika-libre.vrm` et `/ext/animations/manifest.json` | HTTP 200 pour les deux fichiers |
| Demander `/ext/models/default.vrm`, `/ext/animations/idle/idle_sad.fbx`, `/admin/` et `/mcp/` | HTTP 404 pour chacun |
| Connecter un agenda Google avec un client Web | Le retour se fait sur ce domaine et la première synchronisation démarre |

Voir la documentation Caddy sur les [blocs de routage](https://caddyserver.com/docs/caddyfile/directives/handle)
et le [service des fichiers statiques](https://caddyserver.com/docs/caddyfile/directives/file_server).
