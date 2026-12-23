# Mika relaie

Un petit programme à lancer sur une machine d'un autre réseau (la maison, un bureau, un serveur loué). Il se branche de
lui-même au serveur de Mika et lui prête ce réseau :

- **SSH** : tes machines de ce réseau se joignent depuis Serveurs, comme si le serveur de Mika y était ;
- **ping** et **scan** : quels appareils répondent, quels ports sont ouverts, ce que dit chaque service.

Il se branche en sortie, par l'adresse habituelle de Mika : rien à ouvrir sur la box, rien n'écoute sur la machine. Il
n'exécute aucune commande et ne lit aucun fichier, sauf sa configuration. Chaque geste qu'on lui demande s'écrit à
l'écran. Il atteint tout ce que sa machine atteint : ne le lance que là où tu acceptes que Mika passe.

## S'en servir

1. **Déclare un relais.** Serveur arrêté, depuis `backend/` :

   ```bash
   .venv/bin/python -m mika --data data/v2 relais creer <ton compte> "La maison"
   ```

   Sa clé (`mkr_…`) ne s'affiche qu'une fois. Serveur en marche, c'est `POST /api/moi/serveurs/relais/creer`
   (`backend/docs/protocole-moi/serveurs/relais.md`).

2. **Lance le programme** sur la machine de l'autre réseau :

   ```bash
   ./mika-relaie https://mika.exemple.fr mkr_…
   ```

   Admis, il garde l'adresse et la clé : les fois suivantes, `./mika-relaie` suffit. Sans argument la première fois
   (un double-clic sous Windows), il les demande.

3. **Mets-le sur une machine** déjà déclarée dans Serveurs :

   ```bash
   .venv/bin/python -m mika --data data/v2 relais attacher <numéro du relais> <clé de la machine>
   ```

Mika le voit alors. Elle pinge et scanne sur ton accord, sauf si tu règles autrement le niveau du relais ; elle se
connecte aux machines selon le niveau de chacune.

| | |
|---|---|
| `mika-relaie oublier` | efface l'adresse et la clé gardées |
| `-config FICHIER` | où les garder (sinon : le dossier de configuration du compte, lisible de lui seul) |
| `-silence` | n'écrire que les branchements et les erreurs |
| `-version` | la version |
| `MIKA_RELAIE_SERVEUR`, `MIKA_RELAIE_CLE` | l'adresse et la clé par l'environnement ; rien n'est alors gardé |

Il réessaie seul après une coupure. Il s'arrête quand un nouvel essai ne changerait rien : 1, sa configuration ; 2, la
clé est refusée (retirée, changée) ; 3, la même clé vient d'être branchée sur une autre machine. Une clé par machine.
Le http n'est accepté que sur la machine même ou le réseau local.

## Le garder allumé (Linux)

Une unité systemd de ton compte, `~/.config/systemd/user/mika-relaie.service`, une fois le programme lancé à la main
(la clé est alors gardée) :

```ini
[Unit]
Description=Mika relaie
After=network-online.target

[Service]
ExecStart=%h/.local/bin/mika-relaie -silence
Restart=on-failure
RestartPreventExitStatus=1 2 3

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now mika-relaie
loginctl enable-linger   # qu'il tourne sans session ouverte
```

## Le construire

Il faut Go 1.26 ou plus récent.

```bash
./construire.sh                     # dist/ : Linux (amd64, arm64, arm), Windows, macOS, et leurs empreintes
go vet ./... && go test -race ./...
```

Un fichier par système, sans rien à installer à côté. Le ping passe par l'écho ICMP quand le système le permet à un
compte ordinaire ; sinon il frappe à quelques ports TCP (`method` le dit). Le nom matériel d'un appareil (son adresse
MAC) n'est lu que sous Linux.

| Fichier | Ce qu'il tient |
|---|---|
| `main.go` | les arguments, la configuration, les nouveaux essais |
| `link.go` | le fil avec Mika et les connexions qu'il porte |
| `probe.go`, `echo_*.go`, `neighbour_*.go` | pinger, scanner |
| `words.go` | ses phrases, en français et en anglais |

Le protocole, à changer des deux côtés à la fois : `backend/docs/moteur/relais.md`. `tests/contract/test_mika_relaie.py`
construit le programme et le branche à la vraie porte.
