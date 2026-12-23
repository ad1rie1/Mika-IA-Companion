/* Serveurs — proposé le 2026-12-02, pas encore validé (output/bastion/CONCEPTION.md). Le monde fictif commun aux
   maquettes du bastion (output/bastion/MONDE.md) : cinq machines, leurs comptes, leurs procédures et leurs sessions. Tout est inventé : aucune vraie adresse (203.0.113.0/24, exemple.net), aucune valeur de secret, des
   empreintes de clé fausses. L'écran se passe le mercredi 2 décembre 2026 à 14:20.

   Le texte d'un terminal s'écrit avec de petites marques de couleur : «g:vert» «b:bleu» «y:jaune» «r:rouge» «c:cyan»
   «m:rose» «d:atténué» «B:gras». Un enregistrement est une suite d'événements datés en secondes depuis le début :
   ['c', t, invite, commande] une commande tapée · ['o', t, texte] une ligne de sortie · ['i', t, entrée] une injection
   (le nom de l'entrée du coffre, jamais sa valeur) · ['k', t, commande] une commande de Mika · ['f', t, 'lu'|'écrit', chemin]
   un fichier lu ou écrit par SFTP · ['s', t, texte] une ligne du bastion (connexion, carte, fin). */
(function () {
  const P = (user, host, path) => `«g:${user}@${host}»:«b:${path || '~'}»$ `;

  /* Ce que Mika peut faire d'une machine : [clé, libellé, icône, ce que ça veut dire]. */
  const LEVELS = [
    ['invisible', 'Invisible', 'eye-off', 'Elle ignore que cette machine existe : ni son nom, ni ses procédures, ni ses sessions. Elle ne s\'y connecte jamais.'],
    ['connait', 'La connaît', 'eye', 'Le nom, à quoi elle sert, ses procédures, l\'historique des sessions. Elle t\'en parle ; elle ne s\'y connecte pas.'],
    ['accord', 'Sur ton accord', 'shield', 'Chaque commande qu\'elle voudrait lancer passe par une carte, dans le chat ou dans ton terminal ; tu peux lui accorder 30 min d\'un coup.'],
    ['seule', 'Seule', 'bolt', 'Elle lance ses commandes et tes procédures validées sans demander. Les commandes sensibles passent toujours par ta carte, et elle ne confirme jamais une clé d\'hôte.'],
  ];

  /* Les commandes sensibles par défaut (Paramètres › Serveurs) : toujours sur accord, même au niveau « Seule ». */
  const SENSITIVE = [
    ['rm -rf', 'efface sans retour'], ['mkfs', 'formate un disque'], ['dd of=/dev/…', 'écrit sur un disque brut'],
    ['shutdown', 'éteint la machine'], ['reboot', 'redémarre la machine'], ['poweroff', 'éteint la machine'],
    ['iptables -F', 'vide le pare-feu'], ['nft flush ruleset', 'vide le pare-feu'], ['DROP DATABASE', 'supprime une base'],
    ['git push --force', 'réécrit l\'histoire d\'un dépôt'],
  ];

  /* Les clés SSH d'Adrien, rangées dans son coffre (catégorie « Serveurs »). */
  const KEYS = [
    { id: 'nas-mika', nom: 'NAS · mika', type: 'Ed25519', fp: 'SHA256:9Zp3Xc7Lq1Vm5Kt8Rb2Nw6Hd4Jf0Gs3Ya7Ue1Io5Ty', origine: 'générée par le bastion le 12 nov.', pub: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIK7vQm2Xc9Lr4Tn8Wz1Bp6Hs3Jd5Fg0Ye7Up2Io9EtQa mika@nas', sert: [['nas', 'mika']] },
    { id: 'nas-adrien', nom: 'NAS · adrien', type: 'Ed25519', fp: 'SHA256:Tq6Lm1Zx9Kc4Vn7Bw2Hs5Jd8Fg3Ye0Up6Io1Et4Ra2', origine: 'importée le 12 nov.', pub: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIM3Hs8Kq1Vn6Bw4Jd9Fg2Ye5Up0Io7Et3Ra8Tq1Lm6Zx adrien@portable', sert: [['nas', 'adrien']] },
    { id: 'nas-lea', nom: 'NAS · lea', type: 'Ed25519', fp: 'SHA256:Bn3Hs7Jd2Fg6Ye9Up1Io4Et8Ra5Tq2Lm6Zx0Kc9Vw', origine: 'générée par le bastion le 14 nov.', pub: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIP2Wc6Vn9Bw3Hs1Jd5Fg8Ye4Up7Io0Et6Ra2Tq9Lm3Zx lea@nas', sert: [['nas', 'lea']] },
    { id: 'vps-deploy', nom: 'VPS · deploy', type: 'Ed25519', fp: 'SHA256:Hx4Kc8Vn2Bw6Hs9Jd1Fg5Ye3Up7Io0Et2Ra6Tq9Lm3', origine: 'importée le 14 nov.', pub: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIB9Ra4Tq7Lm2Zx5Kc8Vn1Bw6Hs3Jd0Fg9Ye2Up5Io8Et deploy@vps', sert: [['vps', 'deploy'], ['build', 'deploy (le rebond)']] },
    { id: 'build-ci', nom: 'Build · ci', type: 'Ed25519', fp: 'SHA256:Wc1Vn5Bw9Hs2Jd6Fg8Ye4Up0Io3Et7Ra1Tq5Lm8Zx6', origine: 'générée par le bastion le 20 nov.', pub: 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIE6Io1Et4Ra7Tq0Lm3Zx6Kc9Vn2Bw5Hs8Jd1Fg4Ye7Up ci@build', sert: [['build', 'ci']] },
  ];

  const MACHINES = [
    {
      cle: 'nas', nom: 'NAS de la maison', hote: '192.168.1.20', ip: '', port: 22, os: 'Debian 12', proprio: 'adrien', mika: 'seule',
      tags: ['maison'], routes: [['serveur']], declaree: '12 nov.', prive: true,
      sert: 'Le NAS : les photos de famille, les sauvegardes des PC, Jellyfin. Ne jamais toucher à /srv/photos.',
      comptes: [
        { id: 'adrien', sorte: 'ssh', secret: 'NAS · adrien', coffre: 'nas-adrien', note: 'ta clé', usage: 'hier 20:12' },
        { id: 'mika', sorte: 'ssh', secret: 'NAS · mika', coffre: 'nas-mika', note: 'générée par le bastion le 12 nov. · sudo limité aux services', usage: 'aujourd\'hui 03:00', pourMika: true },
        { id: 'root', sorte: 'mdp', secret: 'NAS · root', coffre: 'nas-root', reserve: true, note: '', usage: '19 nov.' },
        { id: 'lea', sorte: 'ssh', secret: 'NAS · lea', coffre: 'nas-lea', note: 'pour le partage à Léa', usage: 'en cours (Léa)' },
      ],
      hostkey: { algo: 'ED25519', fp: 'SHA256:p4Lq0vYc2nX8eTJm1ZsRk7Wd3HbUaE9oFgI6tN5yQxM', confirmee: 'le 12 nov. par toi' },
      partages: [['lea', 'connecter', 'avec le compte lea']],
      sensibles: { plus: [['/srv/photos', 'tout ce qui touche aux photos de famille']], moins: [] },
      procedures: [
        { id: 'maj', nom: 'Mises à jour', etat: 'validee', par: 'toi', le: 'le 12 nov.', quand: 'Mika la lance seule chaque nuit à 03:00',
          etapes: [['apt update', true], ['apt -y upgrade', true], ['needrestart -r l', true]], compte: 'mika',
          histo: [['Aujourd\'hui 03:00', 'mika', '12 paquets, rien à redémarrer', 'ok', 'nas-0300'], ['Hier 03:00', 'mika', '3 paquets, rien à redémarrer', 'ok', 'nas-hier-0300'], ['30 nov. 03:00', 'mika', 'rien à mettre à jour', 'ok', ''], ['29 nov. 03:00', 'mika', '7 paquets, rien à redémarrer', 'ok', '']] },
      ],
    },
    {
      cle: 'vps', nom: 'VPS du site et des jeux', hote: 'vps.exemple.net', ip: '203.0.113.10', port: 22, os: 'Ubuntu 24.04', proprio: 'adrien', mika: 'accord',
      tags: ['prod'], routes: [['serveur']], declaree: '14 nov.',
      sert: 'Héberge le site, Forgejo et les serveurs de jeux, en conteneurs Podman derrière Caddy.',
      comptes: [
        { id: 'deploy', sorte: 'ssh', secret: 'VPS · deploy', coffre: 'vps-deploy', sudo: 'VPS · sudo deploy', note: 'sudo par « VPS · sudo deploy »', usage: 'en cours (toi)', pourMika: true },
        { id: 'root', sorte: 'mdp', secret: 'VPS · root', coffre: 'vps-root', reserve: true, note: '', usage: '14 nov.' },
      ],
      hostkey: { algo: 'ED25519', fp: 'SHA256:Vb7Kx2mQ9rT4nWcE1aZp8sLdH3fGj6uY0oRkN5iBtXw', confirmee: 'le 14 nov. par toi' },
      partages: [],
      sensibles: { plus: [['podman system reset', 'efface tous les conteneurs et leurs volumes']], moins: [] },
      procedures: [
        { id: 'forgejo', nom: 'Redémarrer Forgejo', etat: 'validee', par: 'toi', le: 'le 14 nov.', quand: 'Mika la lance sur un seul accord',
          etapes: [['sudo systemctl restart forgejo', false, 'VPS · sudo deploy'], ['systemctl is-active forgejo', false]], compte: 'deploy',
          histo: [['21 nov. 09:12', 'mika', 'après ton accord · active', 'ok', '']] },
        { id: 'purger', nom: 'Purger les vieilles images Podman', etat: 'proposee', par: 'Mika', le: 'aujourd\'hui à 13:07', quand: 'une fois validée : sur un seul accord',
          etapes: [['podman image prune -a --filter until=720h', false]], compte: 'deploy', gain: 'libérerait environ 6,8 Go (34 images de plus de 30 jours, aucune en service)',
          pourquoi: 'Tu lui as demandé de regarder le VPS : le disque / est à 92 %, surtout de vieilles images Podman (41 images, 7 en service, 6,8 Go récupérables).', histo: [] },
      ],
    },
    {
      cle: 'build', nom: 'Serveur de compilation', hote: '10.20.0.5', ip: '', port: 22, os: 'Fedora 43', proprio: 'adrien', mika: 'accord',
      tags: ['ci'], routes: [['rebond', 'vps', 'WireGuard']], declaree: '20 nov.', prive: true,
      sert: 'Compile les builds Android la nuit. Joignable seulement depuis le VPS, par WireGuard.',
      comptes: [{ id: 'ci', sorte: 'ssh', secret: 'Build · ci', coffre: 'build-ci', note: '', usage: 'hier 18:20 (Mika)', pourMika: true }],
      hostkey: { algo: 'ED25519', fp: 'SHA256:3Fh8Qm1Zr6Tn0Wx4Ka9Lp2Vd7Bs5Ec3Gy8Uj1Io6Nq', confirmee: 'le 20 nov. par toi' },
      partages: [], sensibles: { plus: [], moins: [] },
      procedures: [],
    },
    {
      cle: 'pi', nom: 'Raspberry de la domotique', hote: '192.168.1.42', ip: '', port: 22, os: 'Raspberry Pi OS', proprio: 'adrien', mika: 'connait',
      tags: ['maison'], routes: [['serveur']], declaree: 'hier', prive: true, jamais: true,
      sert: 'Home Assistant et Zigbee2MQTT.',
      comptes: [{ id: 'pi', sorte: 'mdp', secret: 'Pi · pi', coffre: 'pi-pi', note: '', usage: 'jamais' }],
      hostkey: null, hostkeyVue: { algo: 'ED25519', fp: 'SHA256:Ra9Tq4Lm7Zx2Kc8Vn1Bw5Hs3Jd6Fg0Ye4Up9Io2Et7' },
      partages: [], sensibles: { plus: [], moins: [] },
      procedures: [],
    },
    {
      cle: 'nuc-lea', nom: 'Le NUC de Léa (Plex)', hote: '192.168.1.31', ip: '', port: 22, os: 'Ubuntu 24.04', proprio: 'lea', mika: 'connait', droit: 'administrer',
      tags: ['maison'], routes: [['serveur']], declaree: '18 nov.', prive: true,
      sert: 'Plex et les films de Léa.',
      comptes: [{ id: 'lea', sorte: 'ssh', secret: 'clé SSH de Léa', coffre: '', chezLea: true, note: 'dans le coffre de Léa : tu t\'en sers sans la voir', usage: '25 nov. (toi)' }],
      hostkey: { algo: 'ED25519', fp: 'SHA256:Mk2Wq9Zt5Lx8Rc1Vb6Na3Hs7Jd0Fg4Ye2Up5Io9Et3', confirmee: 'le 18 nov. par Léa' },
      partages: [['adrien', 'administrer', 'avec le compte lea']], sensibles: { plus: [], moins: [] },
      procedures: [],
    },
  ];

  /* Les relais d'Adrien (ADR 0392), proposé le 2026-12-23 : un opérateur les crée et les règle dans la console ; ici on
     ne fait que les choisir comme route. `?relais=1` ajoute une machine jointe par l'un d'eux. */
  const RELAIS = [
    { cle: 'bureau', nom: 'Le bureau', branche: true, reseau: '10.4.0.0/22' },
    { cle: 'vps-relais', nom: 'VPS loué', branche: false, vu: 'hier 22:40' },
  ];
  if (new URLSearchParams(location.search).get('relais') === '1') MACHINES.push({
    cle: 'labo', nom: 'Serveur de test du bureau', hote: '10.4.0.12', ip: '', port: 22, os: 'Debian 13', proprio: 'adrien', mika: 'accord',
    tags: ['bureau'], routes: [['relais', 'bureau']], declaree: '21 déc.', prive: true,
    sert: 'Les essais avant la mise en production. Joignable seulement depuis le bureau.',
    comptes: [{ id: 'adrien', sorte: 'ssh', secret: 'NAS · adrien', coffre: 'nas-adrien', note: '', usage: 'hier 17:10 (toi)' }],
    hostkey: { algo: 'ED25519', fp: 'SHA256:Lp7Vd2Bs9Ec4Gy1Uj6Io3Nq8Fh5Qm0Zr2Tn7Wx9Ka4', confirmee: 'le 21 déc. par toi' },
    partages: [], sensibles: { plus: [], moins: [] },
    procedures: [],
  });

  /* ── Les enregistrements ─────────────────────────────────────────── */
  const VPS = P('deploy', 'vps'), VPSF = P('deploy', 'vps', '/srv/forgejo');

  // Adrien, terminal web sur vps en deploy, depuis 14:02 : ce qu'affiche son écran en ce moment.
  const ecranVps = [
    ['o', 0, 'Welcome to Ubuntu 24.04.1 LTS (GNU/Linux 6.8.0-49-generic x86_64)'],
    ['o', 0, ''],
    ['o', 0, '  System load:  0.41               Processes:             162'],
    ['o', 0, '  Usage of /:   «r:92.0% of 78.62GB»   Users logged in:       1'],
    ['o', 0, '  Memory usage: 61%                IPv4 address for eth0: 203.0.113.10'],
    ['o', 0, ''],
    ['o', 0, 'Last login: Tue Dec  1 22:41:07 2026 from 203.0.113.5'],
    ['c', 21, VPS, 'df -h /'],
    ['o', 21, 'Filesystem      Size  Used Avail Use% Mounted on'],
    ['o', 21, '/dev/vda1        79G   72G  6.4G  «r:92%» /'],
    ['c', 62, VPS, 'sudo journalctl --disk-usage'],
    ['o', 62, '[sudo] password for deploy: '],
    ['i', 66, 'VPS · sudo deploy'],
    ['o', 67, 'Archived and active journals take up 1.1G in the file system.'],
    ['c', 128, VPS, 'du -sh ~/.local/share/containers/storage/{overlay,volumes}'],
    ['o', 131, '15G\t/home/deploy/.local/share/containers/storage/overlay'],
    ['o', 131, '22G\t/home/deploy/.local/share/containers/storage/volumes'],
    ['c', 302, VPS, 'podman ps --format "{{.Names}}\\t{{.Status}}"'],
    ['o', 303, 'caddy        Up 9 days'],
    ['o', 303, 'forgejo      Up 22 hours'],
    ['o', 303, 'site         Up 9 days'],
    ['o', 303, 'umami        Up 9 days'],
    ['o', 303, 'mc-survie    Up 3 days'],
    ['o', 303, 'mc-creatif   Up 3 days'],
    ['o', 303, 'valheim      Up 9 days'],
  ];

  // Ce que Mika a fait sur son canal, à côté du shell d'Adrien (rebond, depuis 14:11).
  const canalMika = [
    { t: '14:11', cmd: 'df -h /', code: 0, d: '0,2 s', out: ['Filesystem      Size  Used Avail Use% Mounted on', '/dev/vda1        79G   72G  6.4G  «r:92%» /'] },
    { t: '14:11', cmd: 'podman system df', code: 0, d: '1,4 s', out: ['TYPE           TOTAL   ACTIVE   SIZE     RECLAIMABLE', 'Images         41      7        14.2GB   «y:6.8GB (48%)»', 'Containers     7       7        1.1GB    0B (0%)', 'Local Volumes  12      9        21.6GB   1.9GB (9%)'] },
  ];
  const attente = { t: '14:12', cmd: 'podman image prune -a --filter until=720h', pourquoi: 'supprime les images qui ne servent à aucun conteneur et qui ont plus de 30 jours', gain: '34 images · environ 6,8 Go', expire: 'expire dans 1 h 52' };
  const apresAccord = [
    { t: '14:20', cmd: 'podman image prune -a --filter until=720h', code: 0, d: '38 s', out: ['Deleted Images', '«d:3f1c9e0b2a77 7d24e11c0f98 a90b3e5d1c42 2e8f7a06b1d3 …»', '«d:(34 images)»'] },
    { t: '14:21', cmd: 'df -h /', code: 0, d: '0,2 s', out: ['Filesystem      Size  Used Avail Use% Mounted on', '/dev/vda1        79G   66G   13G  «g:83%» /'], trente: true },
  ];

  // Hier 22:41, Adrien sur vps en deploy, 9 min : le lecteur rejoue cet écran.
  const ecranForgejo = [
    ['s', 0, 'Connexion à vps.exemple.net:22 par le serveur · clé d\'hôte vérifiée · compte deploy'],
    ['o', 0.6, 'Welcome to Ubuntu 24.04.1 LTS (GNU/Linux 6.8.0-49-generic x86_64)'],
    ['o', 0.6, ''],
    ['o', 0.6, 'Last login: Sat Nov 28 21:10:44 2026 from 203.0.113.5'],
    ['c', 6.2, VPS, 'cd /srv/forgejo'],
    ['c', 11.8, VPSF, 'git pull'],
    ['o', 13.1, 'remote: Enumerating objects: 9, done.'],
    ['o', 13.3, 'remote: Counting objects: 100% (9/9), done.'],
    ['o', 13.6, 'Unpacking objects: 100% (5/5), 1.02 KiB | 1.02 MiB/s, done.'],
    ['o', 13.9, 'From forge.exemple.net:adrien/infra'],
    ['o', 13.9, '   4e1a9c2..b7d03f1  main       -> origin/main'],
    ['o', 14.0, 'Updating 4e1a9c2..b7d03f1'],
    ['o', 14.0, 'Fast-forward'],
    ['o', 14.0, ' custom/conf/app.ini | 4 «g:++»«r:--»'],
    ['o', 14.0, ' 1 file changed, 2 insertions(+), 2 deletions(-)'],
    ['c', 48.4, VPSF, 'sudo systemctl restart forgejo'],
    ['o', 48.6, '[sudo] password for deploy: '],
    ['i', 52.6, 'VPS · sudo deploy'],
    ['c', 63.9, VPSF, 'systemctl is-active forgejo'],
    ['o', 64.0, '«g:active»'],
    ['c', 71.3, VPSF, 'journalctl -u forgejo -n 50'],
    ['o', 71.6, 'Dec 01 22:42:48 vps systemd[1]: Stopping forgejo.service - Forgejo...'],
    ['o', 71.6, 'Dec 01 22:42:49 vps systemd[1]: forgejo.service: Deactivated successfully.'],
    ['o', 71.6, 'Dec 01 22:42:49 vps systemd[1]: Started forgejo.service - Forgejo.'],
    ['o', 71.6, 'Dec 01 22:42:50 vps forgejo[48211]: 2026/12/01 22:42:50 cmd/web.go:242:runWeb() [I] Starting Forgejo on PID: 48211'],
    ['o', 71.6, 'Dec 01 22:42:50 vps forgejo[48211]: 2026/12/01 22:42:50 cmd/web.go:304:runWeb() [I] Global init'],
    ['o', 71.6, 'Dec 01 22:42:51 vps forgejo[48211]: 2026/12/01 22:42:51 modules/setting/setting.go:107:LoadCommonSettings() [I] AppPath: /usr/local/bin/forgejo'],
    ['o', 71.6, 'Dec 01 22:42:51 vps forgejo[48211]: 2026/12/01 22:42:51 «y:...dules/setting/mailer.go:261 [W] Mailer: SMTP port 25 is deprecated, use 587»'],
    ['o', 71.6, 'Dec 01 22:42:52 vps forgejo[48211]: 2026/12/01 22:42:52 routers/init.go:121:InitWebInstalled() [I] Git version: 2.43.0'],
    ['o', 71.6, 'Dec 01 22:42:53 vps forgejo[48211]: 2026/12/01 22:42:53 cmd/web.go:315:listen() [I] Listen: http://127.0.0.1:3000'],
    ['o', 71.6, 'Dec 01 22:42:53 vps forgejo[48211]: 2026/12/01 22:42:53 cmd/web.go:319:listen() [I] AppURL(ROOT_URL): https://forge.exemple.net/'],
    ['c', 548.7, VPSF, 'exit'],
    ['o', 548.8, 'logout'],
    ['s', 549.0, 'Session fermée par Adrien · 9 min 9 s · code 0'],
  ];

  // Les commandes de Mika, telles qu'elle les a écrites (sortie masquée par le bastion).
  const M_VPS = `«m:● Mika» ${VPS}`;
  const chatVps = [
    ['s', 0, 'Depuis le chat, à la demande d\'Adrien · par le serveur · compte deploy'],
    ['k', 0.4, M_VPS, 'df -h /'],
    ['s', 0.5, 'Carte d\'accord envoyée à Adrien'],
    ['s', 14.0, 'Accordée par Adrien à 13:05'],
    ['o', 14.3, 'Filesystem      Size  Used Avail Use% Mounted on'],
    ['o', 14.3, '/dev/vda1        79G   72G  6.4G  «r:92%» /'],
    ['k', 17.1, M_VPS, 'podman system df'],
    ['s', 17.2, 'Carte d\'accord envoyée à Adrien'],
    ['s', 63.0, 'Accordée par Adrien à 13:06'],
    ['o', 64.4, 'TYPE           TOTAL   ACTIVE   SIZE     RECLAIMABLE'], ['o', 64.4, 'Images         41      7        14.2GB   «y:6.8GB (48%)»'],
    ['o', 64.4, 'Containers     7       7        1.1GB    0B (0%)'], ['o', 64.4, 'Local Volumes  12      9        21.6GB   1.9GB (9%)'],
    ['s', 64.8, 'Fini · 2 commandes, chacune accordée sur sa carte · toutes à 0 · Mika a répondu dans le chat à 13:07'],
  ];

  const M_NAS = `«m:● Mika» ${P('mika', 'nas')}`;
  const majNas = [
    ['s', 0, 'Procédure « Mises à jour » sur nas · validée le 12 nov. · compte mika, par sudo'],
    ['k', 0.4, M_NAS, 'sudo apt update'],
    ['o', 1.6, 'Hit:1 http://deb.debian.org/debian bookworm InRelease'],
    ['o', 1.9, 'Get:2 http://deb.debian.org/debian bookworm-updates InRelease [55.4 kB]'],
    ['o', 2.2, 'Get:3 http://security.debian.org/debian-security bookworm-security InRelease [48.0 kB]'],
    ['o', 3.1, 'Fetched 412 kB in 2s (231 kB/s)'],
    ['o', 3.4, '12 packages can be upgraded. Run \'apt list --upgradable\' to see them.'],
    ['k', 3.8, M_NAS, 'sudo apt -y upgrade'],
    ['o', 5.0, 'The following packages will be upgraded:'],
    ['o', 5.0, '  bind9-host bind9-libs curl libcurl4 libexpat1 libssl3 openssl'],
    ['o', 5.0, '  python3-urllib3 rsync tzdata vim-common vim-tiny'],
    ['o', 5.1, '12 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.'],
    ['o', 41.2, 'Processing triggers for libc-bin (2.36-9+deb12u9) ...'],
    ['k', 41.6, M_NAS, 'sudo needrestart -r l'],
    ['o', 44.0, 'Scanning processes...'],
    ['o', 44.8, 'Scanning linux images...'],
    ['o', 45.5, '«g:No services need to be restarted.»'],
    ['o', 45.5, 'No containers need to be restarted.'],
    ['o', 45.5, 'No user sessions are running outdated binaries.'],
    ['s', 45.8, 'Procédure finie · 3 commandes · toutes à 0 · 12 paquets, rien à redémarrer'],
  ];

  const M_BUILD = `«m:● Mika» ${P('ci', 'build')}`;
  const buildPro = [
    ['s', 0, 'Connexion à build (10.20.0.5:22) par rebond via vps (compte deploy) · clé d\'hôte vérifiée · compte ci'],
    ['k', 1.1, M_BUILD, 'ls /var/lib/builds'],
    ['o', 1.3, 'android-2026-11-28  android-2026-11-29  android-2026-11-30  android-2026-12-01  «c:latest»'],
    ['f', 3.4, 'lu', '/etc/systemd/system/build.timer'],
    ['o', 3.5, '«d:[Unit]»'], ['o', 3.5, '«d:Description=Compilation de nuit des builds Android»'], ['o', 3.5, '«d:[Timer]»'],
    ['o', 3.5, '«d:OnCalendar=*-*-* 02:00:00»'], ['o', 3.5, '«d:Persistent=true»'],
    ['f', 9.0, 'écrit', '/etc/systemd/system/build.timer'],
    ['o', 9.1, '«r:-OnCalendar=*-*-* 02:00:00»'],
    ['o', 9.1, '«g:+OnCalendar=*-*-* 03:30:00»'],
    ['o', 9.2, '«d:copie de l\'ancien fichier gardée : build.timer.2026-12-01T18-20-09»'],
    ['k', 10.2, M_BUILD, 'systemctl daemon-reload'],
    ['s', 10.6, 'Fini · 2 commandes, 1 lecture, 1 écriture · toutes à 0 · à la demande d\'Adrien, en mode pro'],
  ];

  const refusVps = [
    ['s', 0, 'Depuis le chat · par le serveur · compte deploy'],
    ['k', 0.2, M_VPS, 'rm -rf /var/lib/containers/storage/overlay/l'],
    ['s', 0.3, '«r:Commande sensible (rm -rf)» : carte d\'accord envoyée à Adrien'],
    ['s', 118, 'Refusée par Adrien à 17:04 · rien n\'est parti'],
  ];

  const aptVps = [
    ['s', 0, 'Connexion à vps.exemple.net:22 par le serveur · compte deploy'],
    ['o', 0.5, 'Welcome to Ubuntu 24.04.1 LTS (GNU/Linux 6.8.0-49-generic x86_64)'],
    ['c', 8.3, VPS, 'sudo apt update && sudo apt upgrade'],
    ['o', 8.5, '[sudo] password for deploy: '],
    ['i', 12.1, 'VPS · sudo deploy'],
    ['o', 14.0, 'Hit:1 http://archive.ubuntu.com/ubuntu noble InRelease'],
    ['o', 16.2, '9 packages can be upgraded. Run \'apt list --upgradable\' to see them.'],
    ['o', 18.0, 'Do you want to continue? [Y/n] y'],
    ['o', 64.0, '9 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.'],
    ['c', 351.0, VPS, 'exit'],
    ['s', 351.4, 'Session fermée par Adrien · 5 min 51 s · code 0'],
  ];

  const plexLea = [
    ['s', 0, 'Connexion à 192.168.1.31:22 par le serveur · compte lea (le secret reste à Léa)'],
    ['c', 7.0, P('lea', 'nuc-lea'), 'systemctl status plexmediaserver --no-pager'],
    ['o', 7.3, '● plexmediaserver.service - Plex Media Server'],
    ['o', 7.3, '     Loaded: loaded (/usr/lib/systemd/system/plexmediaserver.service; enabled)'],
    ['o', 7.3, '     Active: «g:active (running)» since Tue 2026-11-24 19:02:11 CET; 1 day ago'],
    ['c', 96.0, P('lea', 'nuc-lea'), 'exit'],
    ['s', 96.3, 'Session fermée par Adrien · 1 min 36 s · code 0'],
  ];

  /* Les sessions : les plus récentes d'abord. qui : une personne ou 'mika' ; d'où : terminal, procedure, pro, chat ;
     route : 'serveur' ou 'rebond:<machine>' ; rebond : Mika sur la session ouverte d'une personne. */
  const SESSIONS = [
    { id: 'vps-1402', m: 'vps', qui: 'adrien', compte: 'deploy', route: 'serveur', dou: 'terminal', jour: 'Aujourd\'hui', debut: '14:02', fin: '', duree: '18 min', live: true, ev: ecranVps,
      rebond: { depuis: '14:11', cmds: 2, attente: 1 }, resume: 'df, journalctl, du, podman ps' },
    { id: 'nas-1350', m: 'nas', qui: 'lea', compte: 'lea', route: 'serveur', dou: 'terminal', jour: 'Aujourd\'hui', debut: '13:50', fin: '', duree: '30 min', live: true, ev: null, resume: 'terminal web de Léa' },
    { id: 'vps-1305', m: 'vps', qui: 'mika', compte: 'deploy', route: 'serveur', dou: 'chat', jour: 'Aujourd\'hui', debut: '13:05', fin: '13:06', duree: '1 min', ev: chatVps, resume: 'à ta demande : df -h / (92 %), podman system df' },
    { id: 'nas-0300', m: 'nas', qui: 'mika', compte: 'mika', route: 'serveur', dou: 'procedure', proc: 'Mises à jour', jour: 'Aujourd\'hui', debut: '03:00', fin: '03:00', duree: '46 s', ev: majNas, resume: '« Mises à jour » : 12 paquets, rien à redémarrer' },
    { id: 'vps-hier-2241', m: 'vps', qui: 'adrien', compte: 'deploy', route: 'serveur', dou: 'terminal', jour: 'Hier', debut: '22:41', fin: '22:50', duree: '9 min', ev: ecranForgejo, resume: 'git pull, redémarrage de Forgejo, son journal' },
    { id: 'build-hier-1820', m: 'build', qui: 'mika', compte: 'ci', route: 'rebond:vps', dou: 'pro', jour: 'Hier', debut: '18:20', fin: '18:20', duree: '11 s', ev: buildPro, resume: 'l\'heure de build.timer passée de 02:00 à 03:30' },
    { id: 'vps-hier-1702', m: 'vps', qui: 'mika', compte: 'deploy', route: 'serveur', dou: 'chat', jour: 'Hier', debut: '17:02', fin: '17:04', duree: '2 min', ev: refusVps, resume: 'commande sensible refusée par toi', refusee: true },
    { id: 'nas-hier-0300', m: 'nas', qui: 'mika', compte: 'mika', route: 'serveur', dou: 'procedure', proc: 'Mises à jour', jour: 'Hier', debut: '03:00', fin: '03:00', duree: '31 s', ev: majNas, resume: '« Mises à jour » : 3 paquets, rien à redémarrer' },
    { id: 'vps-2811-2110', m: 'vps', qui: 'adrien', compte: 'deploy', route: 'serveur', dou: 'terminal', jour: '28 nov.', debut: '21:10', fin: '21:16', duree: '6 min', ev: aptVps, resume: 'apt update && apt upgrade' },
    { id: 'nuc-2511-2031', m: 'nuc-lea', qui: 'adrien', compte: 'lea', route: 'serveur', dou: 'terminal', jour: '25 nov.', debut: '20:31', fin: '20:33', duree: '2 min', ev: plexLea, resume: 'l\'état de Plex' },
  ];

  /* Ce qui s'est passé sur chaque machine, commande par commande (l'Aperçu de sa fiche). [quand, qui, d'où, commande,
     ce qui en est sorti, issue ('ok' | 'accorde' | 'attente' | 'refuse' | 'inj' | ''), session] */
  const ACTIVITE = {
    vps: [
      ['14:12', 'mika', 'rebond sur ta session', 'podman image prune -a --filter until=720h', 'carte d\'accord : dans ton terminal et dans le chat', 'attente', 'vps-1402'],
      ['14:11', 'mika', 'rebond sur ta session', 'podman system df', 'Images 41 · 7 actives · 6.8GB récupérables', 'ok', 'vps-1402'],
      ['14:11', 'mika', 'rebond sur ta session', 'df -h /', '/dev/vda1 79G 72G 6.4G 92% /', 'ok', 'vps-1402'],
      ['14:07', 'adrien', 'terminal web', 'podman ps --format "{{.Names}}\\t{{.Status}}"', '7 conteneurs, tous « Up »', '', 'vps-1402'],
      ['14:04', 'adrien', 'terminal web', 'du -sh ~/.local/share/containers/storage/{overlay,volumes}', '15G overlay · 22G volumes', '', 'vps-1402'],
      ['14:03', 'adrien', 'terminal web', 'sudo journalctl --disk-usage', 'injection de « VPS · sudo deploy » · 1.1G de journaux', 'inj', 'vps-1402'],
      ['14:02', 'adrien', 'terminal web', 'df -h /', '92%', '', 'vps-1402'],
      ['13:07', 'mika', 'chat', 'a proposé « Purger les vieilles images Podman »', 'libérerait environ 6,8 Go · à valider', '', ''],
      ['13:06', 'mika', 'chat, à ta demande', 'podman system df', 'Images 41 · 7 actives · 6.8GB récupérables', 'accorde', 'vps-1305'],
      ['13:05', 'mika', 'chat, à ta demande', 'df -h /', '/dev/vda1 79G 72G 6.4G 92% /', 'accorde', 'vps-1305'],
      ['Hier 22:42', 'adrien', 'terminal web', 'journalctl -u forgejo -n 50', '50 lignes · 1 avertissement (SMTP)', '', 'vps-hier-2241'],
      ['Hier 22:41', 'adrien', 'terminal web', 'sudo systemctl restart forgejo', 'injection de « VPS · sudo deploy » · active', 'inj', 'vps-hier-2241'],
      ['Hier 22:41', 'adrien', 'terminal web', 'git pull', 'custom/conf/app.ini modifié', '', 'vps-hier-2241'],
      ['Hier 17:02', 'mika', 'chat', 'rm -rf /var/lib/containers/storage/overlay/l', 'commande sensible · refusée par toi à 17:04', 'refuse', 'vps-hier-1702'],
    ],
    nas: [
      ['13:50', 'lea', 'terminal web', 'session ouverte par Léa, compte lea', 'en cours · tu la reliras une fois fermée', '', 'nas-1350'],
      ['03:00', 'mika', 'procédure « Mises à jour »', 'sudo apt -y upgrade', '12 paquets mis à jour', 'ok', 'nas-0300'],
      ['03:00', 'mika', 'procédure « Mises à jour »', 'sudo needrestart -r l', 'rien à redémarrer', 'ok', 'nas-0300'],
      ['Hier 03:00', 'mika', 'procédure « Mises à jour »', 'sudo apt -y upgrade', '3 paquets mis à jour', 'ok', 'nas-hier-0300'],
    ],
    build: [
      ['Hier 18:20', 'mika', 'mode pro, à ta demande', 'systemctl daemon-reload', 'code 0', 'ok', 'build-hier-1820'],
      ['Hier 18:20', 'mika', 'mode pro, à ta demande', 'écriture de /etc/systemd/system/build.timer', '02:00 → 03:30 · copie de l\'ancien gardée', 'ok', 'build-hier-1820'],
      ['Hier 18:20', 'mika', 'mode pro, à ta demande', 'lecture de /etc/systemd/system/build.timer', 'SFTP', 'ok', 'build-hier-1820'],
      ['Hier 18:20', 'mika', 'mode pro, à ta demande', 'ls /var/lib/builds', '4 builds et « latest »', 'ok', 'build-hier-1820'],
    ],
    pi: [],
    'nuc-lea': [
      ['25 nov. 20:31', 'adrien', 'terminal web', 'systemctl status plexmediaserver --no-pager', 'active (running)', '', 'nuc-2511-2031'],
    ],
  };

  window.SERVEURS = { LEVELS, SENSITIVE, KEYS, MACHINES, RELAIS, SESSIONS, ACTIVITE, canalMika, attente, apresAccord, P };
})();
