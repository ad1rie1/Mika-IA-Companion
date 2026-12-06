# Derrière un mandataire TLS

Trois options de `serve` :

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
transmet (`X-Forwarded-Proto`, que Caddy pose de lui-même ; nginx : la ligne ci-dessous) : un mandataire qui ne le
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

Caddy transmet l'adresse de lui-même :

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

nginx :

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

Les journaux ne portent aucun secret : un jeton passé en paramètre d'URL et un
`Bearer` sont masqués ; `httpx` ne parle qu'en avertissement.

## Servir le client web de tous les jours

`frontend/Web` (ADR 0187, son `README.md`) se construit en fichiers statiques, que le
mandataire sert à côté du serveur, sur la même adresse. Construit avec
`VITE_BACKEND_ORIGIN` vide, il parle à l'adresse de sa page. Il faut Node.js et
npm (`sudo dnf install nodejs npm`, ou `apt`) ; le dépôt est à root, comme à
l'installation :

```bash
cd /opt/mika/frontend/Web
sudo npm ci
sudo env VITE_BACKEND_ORIGIN= npm run build         # → frontend/Web/dist/ ; à refaire à chaque mise à jour (plus bas)
```

`sudo env` pose la variable vide après `sudo`, qui vide l'environnement : posée
devant `sudo`, elle se perdrait, et le client parlerait à `localhost:8001`.

`vite build` n'embarque ni ses polices, ni ses portraits, ni sa VRM, ni ses mouvements :
le mandataire sert ces chemins à côté de `dist/`, depuis le dépôt (`frontend/Web/README.md`,
« Ce qui est lu ailleurs ») — `/ext/fonts/`, `/ext/avatar/`, `/ext/models/`, `/ext/motions/`
et `/ext/animations/` (les mouvements de l'atelier et leur manifeste, versionnés). Les
portraits et la VRM sont sous licence, hors du dépôt : copie-les dans
`frontend/Android/app/src/main/assets/avatar/` et `frontend/Assets/models/`
(sans eux, ses ronds restent à leur couleur et son portrait remplace sa VRM). Le
reste va au serveur. Avec Caddy, un site à lui (ici un second port de la même
machine ; un autre nom marche aussi) :

```
mika.example:8443 {
    handle_path /ext/fonts/* {
        root * /opt/mika/backend/src/mika/inspector/static/fonts
        file_server
    }
    handle_path /ext/avatar/* {
        root * /opt/mika/frontend/Android/app/src/main/assets/avatar
        file_server
    }
    handle_path /ext/models/* {
        root * /opt/mika/frontend/Assets/models
        file_server
    }
    handle_path /ext/motions/* {
        root * /opt/mika/frontend/Assets/atelier/motions
        file_server
    }
    handle_path /ext/animations/* {
        root * /opt/mika/frontend/Assets/animations
        file_server
    }
    @server path /api/* /auth/* /ws /ws/* /files/* /admin /admin/* /inspecteur /inspecteur/* /health
    handle @server {
        reverse_proxy 127.0.0.1:8001
    }
    handle {
        root * /opt/mika/frontend/Web/dist
        file_server
    }
}
```

Seuls les chemins de `@server` vont au serveur : `/mcp/` n'y passe pas, et
`/admin/` y est relayé pour une opératrice, que le client mène à la console
(« Pourquoi a-t-elle dit ça ? »). Son adresse s'ajoute aux origines admises :
`--origin https://mika.example:8443`, à côté des autres (l'option se répète).
