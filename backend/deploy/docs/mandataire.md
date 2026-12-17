# Derrière un mandataire TLS

**Pour le chat sur Internet**, utilise [le site web en fin de page](#servir-le-client-web-de-tous-les-jours).
Les deux exemples intermédiaires relaient aussi la console. Réserve-les à une adresse privée protégée par
un VPN ou une règle de pare-feu. Crée le premier compte avant d’ouvrir un accès distant.

## Configurer le moteur

Le moteur reste sur la boucle locale. Ces trois options de `serve` règlent l’accès via le mandataire.

- `--origin https://mika.example` (répétable) : l'origine du frontend servi en
  HTTPS. Elle **remplace** les origines de développement (`localhost:3000`…) :
  sans elle, le navigateur se voit refuser CORS, CSRF et la WebSocket.
- `--behind-proxy` : l'adresse du client est lue dans `X-Forwarded-For` (envoyé
  par un mandataire **local** seulement — 127.0.0.1, ::1) ; l'étranglement des
  connexions vise alors la vraie adresse. Implique `--cookie-secure`. Sans elle,
  derrière un mandataire, l'étranglement verrait tous les clients en 127.0.0.1
  et les cookies partiraient sans `Secure` : la première requête qui porte un
  en-tête de mandataire (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `Via`) est
  signalée au journal (« mandataire non déclaré : lance avec --behind-proxy »).
- `--cookie-secure` : cookies de session et CSRF marqués `Secure`.

**Le coffre** (ADR 0329) ne rend ni ne reçoit une valeur en http hors de la boucle locale et du réseau local (403
`insecure_transport`, `docs/protocole-moi/coffre.md`). Derrière `--behind-proxy`, il croit le schéma que le mandataire
transmet (`X-Forwarded-Proto`, que Caddy pose de lui-même ; Avec nginx, adapte les emplacements du site HTTPS privé. la ligne ci-dessous) : un mandataire qui ne le
transmet pas fait refuser le coffre aux clients venus d'Internet, même en https.

Pose-les par une surcharge, qu'une nouvelle copie de `mika.service` n'écrasera
pas : `sudo systemctl edit mika`, puis

```ini
[Service]
ExecStart=
ExecStart=/opt/mika/backend/.venv/bin/python -m mika --data /var/lib/mika serve --host 127.0.0.1 --port 8001 \
    --origin https://mika.example --behind-proxy
```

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
mika.example {
    @mcp {
        path /mcp /mcp/*
        not path /mcp/console /mcp/console/*
    }
    respond @mcp 404
    reverse_proxy 127.0.0.1:8001
}
```

Avec nginx, adapte les emplacements du site HTTPS privé.

```nginx
location /mcp/console/ {                              # la console MCP, si on l'ouvre au réseau
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
location /mcp/ { return 404; }
location / {
    proxy_pass http://127.0.0.1:8001;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;          # la WebSocket (/ws)
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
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
messages lui arrivent par Firebase (ADR 0077, plus bas).

Les journaux du mandataire sont indépendants de ceux de Mika. Évite de journaliser les paramètres
des URL, en particulier le code et l’état du retour OAuth de Google. Ne partage jamais une URL complète
de connexion dans un ticket.

## Servir le client web de tous les jours

L’exemple ci-dessous réserve un nom de domaine au chat. Remplace `mika.example.org` par ton domaine.
Utilise la même origine HTTPS dans `--origin` et dans le navigateur. Active aussi `--behind-proxy`.
Pour [Google Agenda](google.md), déclare chez Google l’URI
`https://mika.example.org/api/moi/agenda/google/retour`, port inclus si tu en utilises un autre que 443.

### Construire le site

Installe Node.js et npm sur la machine de construction. Depuis la copie de déploiement, lance les commandes
suivantes avec un compte qui peut écrire dans le dossier du client.

```bash
cd /opt/mika/frontend/Web
npm ci
VITE_BACKEND_ORIGIN= VITE_MIKA_VRM_URL=/ext/models/mika-libre.vrm npm run build
```

La valeur vide de `VITE_BACKEND_ORIGIN` fait utiliser l’adresse de la page. Si tu reprends la copie appartenant
à root du [guide d’installation](../README.md), utilise un dossier de construction accessible à ton compte
puis installe le contenu de `dist/` dans le dossier indiqué à Caddy. Reconstruis le site à chaque mise à jour.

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

Pour valider la configuration avant de la charger, lance
`caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`. Une fois le site ouvert, vérifie les
résultats suivants sur le domaine du chat.

| Vérification | Résultat attendu |
|---|---|
| Ouvrir le site, se connecter et envoyer un message | La conversation se met à jour sans recharger la page |
| Charger `/ext/models/mika-libre.vrm` et `/ext/animations/manifest.json` | HTTP 200 pour les deux fichiers |
| Demander `/ext/models/default.vrm`, `/ext/animations/idle/idle_sad.fbx`, `/admin/` et `/mcp/` | HTTP 404 pour chacun |
| Connecter un agenda Google avec un client Web | Le retour se fait sur ce domaine et la première synchronisation démarre |

Voir la documentation Caddy sur les [blocs de routage](https://caddyserver.com/docs/caddyfile/directives/handle)
et le [service des fichiers statiques](https://caddyserver.com/docs/caddyfile/directives/file_server).
