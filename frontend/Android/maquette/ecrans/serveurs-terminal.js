/* Serveurs (proposé le 2026-12-02, pas encore validé ; output/bastion/CONCEPTION.md, monde commun : output/bastion/MONDE.md,
   décisions : ADR 0331 à 0334) — le terminal et le lecteur sur un téléphone. Ce sont ceux du web
   (frontend/Web/maquette/ecrans/serveurs-terminal.js), sur les mêmes données (serveurs-donnees.js du web, lu là où il est).

   Le terminal (#serveurs/terminal/<machine>[/<état>…]) est une page à lui : la barre du haut ne porte que le retour, la
   session (toucher le titre : tes terminaux), Injecter et ⋮ ; elle ne défile jamais en largeur. Dessous, l'écran (le vrai
   sera xterm.js : ici un rendu fidèle, à la largeur du téléphone, les lignes longues repliées comme le fait un terminal),
   la ligne de Mika (son canal, ce qui attend ton accord) et la barre de touches. Le panneau « Mika » se déplie en bas de
   l'écran, à côté du shell et pas dedans : ses commandes, leurs sorties, sa carte d'accord, « Couper Mika ».
   États, dans la route, dans n'importe quel ordre : mika (le panneau ouvert) · clavier (le clavier du téléphone) ·
   paysage · injecter · terminaux · compte · couper · fermer (les feuilles et fenêtres) · accorde | trente | refuse ·
   coupee · confirmee (le pi après sa clé d'hôte).

   Le lecteur (#serveurs/session/<session>[/<seconde>][/<état>]) : l'écran rejoué, la frise des commandes repérées et des
   injections, lecture, vitesse, sauter les silences. États : repere · infos · lecture (les feuilles) · fermer (la session
   ouverte de Léa).

   Deux écarts du web corrigés ici, puisque les ADR font foi : une session ouverte d'une autre personne se relit jusqu'à
   sa dernière minute enregistrée (ADR 0334 : celle de Léa sur nas) ; « Accorder 30 min » ne couvre jamais une commande
   sensible, dont la carte n'offre que Accorder ou Refuser (ADR 0333, la carte est dans serveurs-ailleurs.js). */
(function () {
  const { h, ico, av } = A;
  const S = window.SERVEURS;
  if (!S) return;
  const UI = (A.serveurs = A.serveurs || {});
  const machine = (k) => S.MACHINES.find((m) => m.cle === k);
  const LV = Object.fromEntries(S.LEVELS.map((l) => [l[0], l]));
  Object.assign(UI, { machine, LV });

  // ── La session ouverte de Léa : elle se relit jusqu'à sa dernière minute enregistrée (ADR 0334) ──
  // Léa copie les films de son NUC vers le Jellyfin du NAS ; à 14:20, l'enregistrement va jusqu'à 14:19.
  // ['r', t, texte] remplace la dernière ligne (une barre de progression qui se réécrit, comme dans un vrai terminal).
  const LEA = S.P('lea', 'nas'), LEAF = S.P('lea', 'nas', '/srv/jellyfin/films');
  const ecranLea = [
    ['s', 0, 'Connexion à 192.168.1.20:22 par le serveur · clé d\'hôte vérifiée · compte lea'],
    ['o', 0.5, 'Linux nas 6.1.0-28-amd64 #1 SMP PREEMPT_DYNAMIC Debian 6.1.119-1 (2024-11-22) x86_64'],
    ['o', 0.5, ''],
    ['o', 0.5, 'Last login: Sun Nov 29 19:44:02 2026 from 192.168.1.10'],
    ['c', 14.2, LEA, 'cd /srv/jellyfin/films'],
    ['c', 19.6, LEAF, 'ls'],
    ['o', 19.7, 'Animation  Documentaires  Policiers  Science-fiction'],
    ['c', 47.3, LEAF, 'rsync -a --info=progress2 lea@192.168.1.31:/srv/films/2026/ ./2026/'],
    ['o', 52.0, '        312,45M   1%   35,02MB/s    0:14:51'],
    ['r', 600, '     10,12G  33%   34,87MB/s    0:09:58 (xfr#14, to-chk=33/48)'],
    ['r', 1200, '     20,64G  68%   34,95MB/s    0:04:47 (xfr#29, to-chk=18/48)'],
    ['r', 1758, '     29,87G  97%   34,81MB/s    0:00:51 (xfr#46, to-chk=2/48)'],
  ];
  const lea = S.SESSIONS.find((s) => s.id === 'nas-1350');
  if (lea) Object.assign(lea, { ev: ecranLea, jusqua: '14:19', resume: 'rsync des films de son NUC vers Jellyfin, en cours' });
  const actNas = S.ACTIVITE.nas || [];
  const i0 = actNas.findIndex((r) => r[6] === 'nas-1350');
  if (i0 >= 0) {
    actNas.splice(i0, 1,
      ['13:50', 'lea', 'terminal web', 'rsync -a --info=progress2 lea@192.168.1.31:/srv/films/2026/ ./2026/', 'en cours · tu la relis jusqu\'à 14:19, sa dernière minute enregistrée', '', 'nas-1350'],
      ['13:50', 'lea', 'terminal web', 'cd /srv/jellyfin/films', '', '', 'nas-1350']);
  }

  // ── L'état commun de la scène : la carte de 14:12, Mika coupée, la clé du pi ──
  const ST = (UI.ST = { accord: 'attente', coupee: false, confirmee: false });
  const ETATS = { accorde: ['accord', 'accorde'], trente: ['accord', 'trente'], refuse: ['accord', 'refuse'], coupee: ['coupee', true], confirmee: ['confirmee', true] };
  UI.lireEtats = (flags) => flags.forEach((f) => { if (ETATS[f]) ST[ETATS[f][0]] = ETATS[f][1]; });
  /* Une route sans certains de ses segments : les états (une fois qu'on a agi) ou une feuille (une fois fermée). */
  function sans(noms) {
    const parts = decodeURIComponent(location.hash).split('/');
    const k = parts.filter((p, i) => i < 2 || !noms.includes(p));
    if (k.length !== parts.length) history.replaceState(null, '', k.join('/'));
  }
  UI.sansEtats = () => sans(Object.keys(ETATS));
  const FEUILLES = ['injecter', 'terminaux', 'compte', 'couper', 'fermer', 'repere', 'infos', 'lecture', 'partager', 'cle'];
  UI.sansFeuille = () => {
    const r = decodeURIComponent(location.hash);
    if (/^#serveurs\/(cle\/[^/]+|tiroir)$/.test(r)) { history.replaceState(null, '', '#serveurs'); return; }
    if (/^#(serveurs|chat\/serveurs|parametres\/serveurs)/.test(r)) sans(FEUILLES);
  };
  document.addEventListener('click', (e) => { if (e.target.closest('#overlay [data-close]')) UI.sansFeuille(); }, true);
  /** La même route, un segment d'état en plus ou en moins (sans empiler l'historique). */
  UI.bascule = (nom, on) => {
    const parts = decodeURIComponent(location.hash).split('/').filter((p) => p !== nom);
    if (on) parts.push(nom);
    history.replaceState(null, '', parts.join('/'));
    A.render();
  };

  // ── Le texte d'un terminal ──
  function ansi(s) {
    const re = /«([gbyrcmdB]):([^»]*)»/g;
    let out = '', last = 0, m;
    while ((m = re.exec(s))) { out += h(s.slice(last, m.index)) + `<span class="st-${m[1]}">${h(m[2])}</span>`; last = re.lastIndex; }
    return out + h(s.slice(last));
  }
  /* Les lignes d'un enregistrement jusqu'à la seconde T (une commande se tape lettre à lettre juste avant son Entrée). */
  function lignes(ev, T) {
    const L = [];
    for (const e of ev) {
      const [k, t] = e;
      if (k === 'c' || k === 'k') {
        const cmd = e[3], debut = t - Math.min(1.4, cmd.length * 0.045);
        if (T < debut) break;
        const vu = T >= t ? cmd : cmd.slice(0, Math.max(0, Math.floor(((T - debut) / (t - debut)) * cmd.length)));
        L.push({ html: ansi(e[2]) + `<span class="st-cmd">${h(vu)}</span>`, cls: k === 'k' ? 'mika' : '', tape: T < t });
        continue;
      }
      if (t > T) break;
      if (k === 'o') L.push({ html: ansi(e[2]) || '&#8203;' });
      if (k === 'r' && L.length) L[L.length - 1] = { html: ansi(e[2]) };
      if (k === 'i' && L.length) L[L.length - 1].inj = e[2];
      if (k === 's') L.push({ html: ansi(e[2]), cls: 'sys' });
      if (k === 'f') L.push({ html: `<span class="st-m">● Mika</span> <span class="st-c">SFTP · ${h(e[2])}</span> ${h(e[3])}`, cls: 'mika' });
    }
    return L;
  }
  const ligneHtml = (l) => `<div class="sv-l${l.cls ? ' ' + l.cls : ''}">${l.html}${l.tape ? '<i class="sv-cur"></i>' : ''}${l.inj
    ? ` <span class="sv-inj">${ico('key', 'xxs')}injection de « ${h(l.inj)} »</span>` : ''}</div>`;
  Object.assign(UI, { ansi, lignes, ligneHtml });

  // ── La carte d'accord de 14:12 (la même dans le terminal et dans le chat) ──
  function carteAccord(ou) {
    const x = S.attente;
    return `<div class="approval sv-ap" data-foldroot>
      <div class="ap-h">${ico('shield')}<span class="grow"><b>Mika voudrait lancer, sur vps</b><small>par ta session ouverte (rebond) · compte deploy · <span class="sv-exp">${h(x.expire)}</span></small></span></div>
      <pre class="sv-ap-cmd">${h(x.cmd)}</pre>
      <button class="sv-ap-plus" type="button" data-fold=".sv-ap-raw"><svg class="ico xs"><use class="fold-ico" href="#i-chev-down"/></svg>Ce que ça fait · elle en gardera : un résumé</button>
      <div class="sv-ap-raw" hidden><p>Elle ${h(x.pourquoi)} : ${h(x.gain)}. La commande part sur son canal, à côté de ton shell : elle ne tape rien dans ton terminal.</p>
        <p>« Accorder 30 min » laisse passer ses commandes sur vps jusqu'à 14:50, <b>jamais une commande sensible</b>. La même carte est ${ou === 'chat' ? 'dans ton terminal' : 'dans le chat'} : y répondre à un endroit suffit. Seuls ces boutons décident.</p></div>
      <div class="sv-ap-btns"><button class="btn text sm" type="button" data-sv-accord="refuse">Refuser</button><button class="btn text sm" type="button" data-sv-accord="trente">${ico('clock')}Accorder 30 min</button>
        <button class="btn filled sm" type="button" data-sv-accord="accorde">${ico('check')}Accorder</button></div></div>`;
  }
  /* Ce qu'est devenue la carte : une ligne qui se replie (le chat) ou une note dans le panneau. */
  function issueAccord() {
    if (ST.coupee) return ['x', '<b>Retirée à 14:20</b> · tu as coupé Mika de ta session sur vps'];
    if (ST.accord === 'accorde') return ['check', '<b>Accordé à 14:20</b> · <code>podman image prune</code> est parti sur son canal · code 0 · 38 s'];
    if (ST.accord === 'trente') return ['check', '<b>Accordé pour 30 min sur vps</b> · jusqu\'à 14:50, sauf les commandes sensibles'];
    if (ST.accord === 'refuse') return ['x', '<b>Refusé à 14:20</b> · rien n\'est parti'];
    return null;
  }
  Object.assign(UI, { carteAccord, issueAccord });

  // ── Le terminal ──
  const T = { onglets: ['vps', 'pi'], comptes: { vps: 'deploy', pi: 'pi' }, ctrl: false };
  UI.T = T;
  const compteDe = (m) => T.comptes[m.cle] || (m.comptes.find((c) => c.id !== 'mika' && !c.reserve) || m.comptes[0]).id;
  const routeDite = (m) => (m.routes[0][0] === 'rebond' ? `par rebond via ${m.routes[0][1]}` : 'par le serveur');
  const peutRebondir = (m) => ['accord', 'seule'].includes(m.mika);
  UI.routeDite = routeDite;

  function ecran(m, attendCle) {
    if (m.cle === 'vps') {
      const L = lignes(S.SESSIONS.find((s) => s.id === 'vps-1402').ev, Infinity);
      return `${L.map(ligneHtml).join('')}<div class="sv-l">${ansi(S.P('deploy', 'vps'))}<i class="sv-cur on"></i></div>`;
    }
    if (attendCle) {
      return `<div class="sv-l sys">Connexion à ${h(m.hote)}:${m.port} par le serveur · compte pi</div>
        <div class="sv-l">La clé d'hôte de cette machine est inconnue du bastion : c'est la première connexion.</div>
        <div class="sv-l">${h(m.hostkeyVue.algo)} key fingerprint is <span class="st-y">${h(m.hostkeyVue.fp)}</span>.</div>
        <div class="sv-l sys">En attente de ta confirmation…<i class="sv-cur"></i></div>`;
    }
    if (m.cle === 'pi') {
      return `<div class="sv-l sys">Clé d'hôte ED25519 confirmée par toi à 14:20 · gardée pour les prochaines connexions</div>
        <div class="sv-l">Linux pi 6.6.51+rpt-rpi-v8 #1 SMP PREEMPT Debian 1:6.6.51-1+rpt3 (2024-10-08) aarch64</div><div class="sv-l">&#8203;</div>
        <div class="sv-l">The programs included with the Debian GNU/Linux system are free software.</div>
        <div class="sv-l">Last login: Sun Nov 22 18:03:12 2026 from 192.168.1.14</div>
        <div class="sv-l"><span class="st-g">pi@pi</span>:<span class="st-b">~</span> $ <i class="sv-cur on"></i></div>`;
    }
    const compte = compteDe(m);
    return `<div class="sv-l sys">Connexion à ${h(m.hote)}:${m.port} ${h(routeDite(m))} · clé d'hôte vérifiée · compte ${h(compte)}</div>
      <div class="sv-l">${h(m.os.startsWith('Debian') ? 'Linux nas 6.1.0-28-amd64 #1 SMP PREEMPT_DYNAMIC Debian 6.1.119-1 (2024-11-22) x86_64' : m.os.startsWith('Fedora') ? 'Fedora Linux 43 (Server Edition)' : 'Welcome to Ubuntu 24.04.1 LTS (GNU/Linux 6.8.0-49-generic x86_64)')}</div><div class="sv-l">&#8203;</div>
      <div class="sv-l">Last login: Tue Dec  1 20:12:40 2026 from 192.168.1.10</div>
      <div class="sv-l">${ansi(S.P(compte, m.cle))}<i class="sv-cur on"></i></div>`;
  }

  /* La première connexion du pi : l'empreinte à confirmer, par une personne seulement (ADR 0331). */
  function premiereConnexion(m) {
    const k = m.hostkeyVue;
    return `<section class="sv-hk"><div class="sv-hk-h">${ico('fingerprint')}<b>Première connexion à « ${h(m.nom)} »</b></div>
      <p>Le bastion ne connaît pas encore cette machine. Vérifie que c'est bien sa clé d'hôte : sur le pi lui-même, <code>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code> doit afficher la même empreinte.</p>
      <div class="sv-fp"><span class="tag">${h(k.algo)}</span><code>${h(k.fp)}</code>${A.act('copy', 'Copier l\'empreinte', 'data-snack="Empreinte copiée"')}</div>
      <p class="sv-hk-mika">${ico('sparkle', 'xs')}<span>Mika ne confirme jamais une clé d'hôte. Tant que tu ne l'as pas fait, elle ne peut pas joindre cette machine ; si la clé change un jour, la connexion est refusée et tu es prévenu.</span></p>
      <div class="sv-hk-b"><button class="btn text sm" type="button" data-sv-fermer-t="pi">Annuler</button><button class="btn filled sm" type="button" data-sv-confirmer>${ico('check')}C'est la bonne, se connecter</button></div></section>`;
  }

  /* La barre de touches (celles que le clavier du téléphone n'a pas). Deux rangées en portrait, une en paysage. */
  const TOUCHES = [['Échap', 'esc'], ['Tab', 'tab'], ['Ctrl', 'mod'], ['Alt', 'mod'], ['~', ''], ['↑', 'fl up'], ['', 'kbd'],
    ['|', ''], ['/', ''], ['-', ''], [':', ''], ['←', 'fl left'], ['↓', 'fl down'], ['→', 'fl right']];
  function touches(clavier, off) {
    return `<div class="sv-keys${off ? ' off' : ''}" role="toolbar" aria-label="Touches du terminal">${TOUCHES.map(([l, c]) => c === 'kbd'
      ? `<button type="button" class="sv-k kbd${clavier ? ' on' : ''}" data-sv-clavier title="${clavier ? 'Fermer le clavier' : 'Ouvrir le clavier'}" aria-label="Clavier">${ico('keyboard', 'sm')}</button>`
      : `<button type="button" class="sv-k ${c}${c === 'mod' && T.ctrl && l === 'Ctrl' ? ' on' : ''}" data-sv-k="${h(l)}">${h(l)}</button>`).join('')}</div>`;
  }
  /* Le clavier du téléphone, dessiné pour juger la place qui reste (Gboard, AZERTY). */
  function clavierDessine() {
    const r = (keys, cls) => `<div class="sv-kb-r${cls ? ' ' + cls : ''}">${keys.map((k) => `<span class="sv-kb-k${k.length > 1 ? ' w' : ''}">${h(k)}</span>`).join('')}</div>`;
    return `<div class="sv-kbd" aria-hidden="true">${r('azertyuiop'.split(''))}${r('qsdfghjklm'.split(''))}${r(['⇧', ...'wxcvbn'.split(''), '\'', '⌫'])}${r(['?123', ',', 'espace', '.', '⏎'], 'bas')}</div>`;
  }

  /* La ligne de Mika, sous l'écran : son canal sur cette session, ce qui attend ton accord. */
  function ligneMika(m, paysage) {
    if (!peutRebondir(m)) return '';
    const rebond = m.cle === 'vps';
    const route = `#serveurs/terminal/${m.cle}${paysage ? '/paysage' : ''}/mika`;
    if (rebond && ST.coupee) return `<button class="sv-strip off" type="button" data-sv-remplace="${route}">${A.face(24)}<span class="grow ellipsis"><b>Mika coupée</b> · elle n'a plus ta session</span>${ico('chev-up', 'sm')}</button>`;
    if (!rebond) return `<button class="sv-strip off" type="button" data-sv-remplace="${route}">${A.face(24)}<span class="grow ellipsis"><b>Mika</b> · ${h(LV[m.mika][1])} · rien sur ta session</span>${ico('chev-up', 'sm')}</button>`;
    const n = ST.accord === 'attente' ? 1 : 0;
    const sous = ST.accord === 'trente' ? 'accordé jusqu\'à 14:50' : ST.accord === 'accorde' ? '3 commandes · la purge est faite' : ST.accord === 'refuse' ? '2 commandes · la purge refusée' : '2 commandes · 1 accord en attente';
    return `<button class="sv-strip" type="button" data-sv-remplace="${route}">${A.faceDot(24)}<span class="grow ellipsis"><b>Mika</b> · ${h(sous)}</span>${n ? `<span class="cnt-pill mk">${n}</span>` : ''}${ico('chev-up', 'sm')}</button>`;
  }

  /* Le panneau de Mika : son canal à elle, à côté du shell. */
  function sortie(c) {
    return `<div class="sv-mc"><div class="sv-mc-h"><time>${h(c.t)}</time><code class="ellipsis">${h(c.cmd)}</code>${c.trente ? '<span class="tag mk">30 min</span>' : ''}<span class="tag ${c.code ? 'danger' : 'ok'}">${c.code}</span><span class="sv-mc-d">${h(c.d)}</span></div>
      <pre class="sv-mc-out">${c.out.map(ansi).join('\n')}</pre></div>`;
  }
  function panneau(m, paysage) {
    const lv = LV[m.mika];
    const rebond = m.cle === 'vps';
    const fermer = `#serveurs/terminal/${m.cle}${paysage ? '/paysage' : ''}`;
    let corps, pied = '';
    if (!rebond) {
      corps = peutRebondir(m)
        ? `<div class="sv-mp-vide">${ico('terminal')}<b>Rien pour l'instant</b><p>Son niveau ici est « ${h(lv[1])} ». Si elle travaille sur ${h(m.cle)} pendant que ce terminal est ouvert, elle passera par ta session, sur son propre canal : ses commandes et leurs sorties s'afficheront ici.</p></div>`
        : `<div class="sv-mp-vide">${ico('eye')}<b>Elle ne travaille pas sur cette machine</b><p>Son niveau ici est « ${h(lv[1])} ». ${h(lv[3])}</p><button class="btn tonal sm" type="button" data-go="#serveurs/machine/${m.cle}/acces">Régler son niveau</button></div>`;
    } else if (ST.coupee) {
      corps = `${S.canalMika.map(sortie).join('')}<div class="sv-mp-coupee">${ico('scissors')}<div class="grow"><b>Coupée à 14:20</b><p>Elle n'a plus ta session. Sa commande en attente est retirée ; elle le saura dans le chat.</p></div></div>
        <div class="sv-mp-rendre"><button class="btn tonal sm" type="button" data-sv-rendre>Lui rendre ta session</button></div>`;
    } else {
      const apres = ST.accord === 'accorde' ? S.apresAccord.slice(0, 1) : ST.accord === 'trente' ? S.apresAccord : [];
      const issue = ST.accord === 'refuse' ? `<div class="sv-mp-issue">${ico('x', 'sm')}<span><b>Refusé à 14:20</b> · rien n'est parti. Elle le dit dans le chat.</span></div>`
        : ST.accord === 'trente' ? `<div class="sv-mp-issue ok">${ico('clock', 'sm')}<span><b>Accordé pour 30 min</b> · ses commandes sur vps passent sans carte jusqu'à 14:50, sauf les commandes sensibles. Elle a vérifié le disque après la purge.</span></div>` : '';
      corps = `${S.canalMika.map(sortie).join('')}${apres.map(sortie).join('')}${ST.accord === 'attente' ? carteAccord('terminal') : issue}`;
      pied = `<div class="sv-mp-f"><button class="btn danger outlined sm" type="button" data-dialog="sv-couper">${ico('scissors')}Couper Mika</button><small>Elle perd ta session tout de suite ; son rebond tombe aussi quand tu fermes ce terminal.</small></div>`;
    }
    const sous = rebond ? (ST.coupee ? 'coupée de ta session' : 'son canal sur ta session, depuis 14:11') : `sur ${h(m.cle)} : ${h(lv[1])}`;
    return `<section class="sv-mpane" aria-label="Le panneau de Mika">
      <div class="sv-mp-h">${rebond && !ST.coupee ? A.faceDot(32) : A.face(32)}<span class="grow"><b>Mika</b><small>${sous}</small></span>
        <button class="ibtn" type="button" data-sv-remplace="${fermer}" aria-label="Replier le panneau" title="Replier">${ico(paysage ? 'chev-right' : 'chev-down')}</button></div>
      <div class="sv-mp-s" data-bottom>${rebond ? `<p class="sv-mp-niv">Niveau sur vps : <span class="sv-lvl n-accord">${ico('shield', 'xxs')}Sur ton accord</span> · <button class="cf-lien" type="button" data-go="#serveurs/machine/vps/acces">Régler</button></p>` : ''}${corps}</div>${pied}</section>`;
  }

  function vueTerminal(args) {
    const k = machine(args[1]) ? args[1] : 'vps';
    const flags = args.slice(2);
    UI.lireEtats(flags);
    if (!T.onglets.includes(k)) T.onglets.push(k);
    const m = machine(k);
    T.comptes[k] = compteDe(m);
    const paysage = flags.includes('paysage');
    orientation();
    const attendCle = k === 'pi' && !ST.confirmee;
    const ouvert = flags.includes('mika') || (paysage && flags.includes('mika'));
    const clavier = flags.includes('clavier') && !paysage && !ouvert;
    const lv = LV[m.mika];
    const statut = attendCle ? `<span>${ico('fingerprint', 'xxs')}clé d'hôte à confirmer</span><span>rien n'est encore enregistré</span>`
      : `<span class="sv-ts-adr">${h(m.ip || m.hote)}:${m.port}</span><span title="Clé d'hôte vérifiée">${ico('shield-check', 'xxs')}${h((m.hostkey || m.hostkeyVue).algo)}</span><span data-sv-taille></span><span title="L'écran s'enregistre, pas les frappes">${ico('history', 'xxs')}enregistré</span>`;
    const injecter = `<button class="btn tonal sm sv-inj-b" type="button" data-sheet="sv-injecter"${attendCle ? ' disabled' : ''} title="Le serveur tape une entrée de ton coffre dans la session">${ico('key')}Injecter</button>`;
    const html = `${A.top({ back: true, small: true, face: false, cls: 'sv-ttop', title: `${h(k)} · ${h(T.comptes[k])} ${ico('chev-down', 'xxs')}`,
      sub: `${h(m.nom)} · ${h(routeDite(m))}`, titleAttrs: 'data-sheet="sv-terminaux" aria-label="Tes terminaux"',
      actions: [injecter, A.act('more', 'Plus', 'data-menu="sv-terminal"')] })}
      <div class="sv-tbody">
        <div class="sv-tmain">${attendCle ? premiereConnexion(m) : ''}
          <div class="sv-screen" data-bottom data-sv-ecran>${ecran(m, attendCle)}</div>
          <div class="sv-tstat">${statut}</div>
          ${ouvert && !paysage ? '' : ligneMika(m, paysage)}
          ${ouvert && !paysage ? '' : touches(clavier, attendCle)}
          ${clavier ? clavierDessine() : ''}
        </div>${ouvert ? panneau(m, paysage) : ''}</div>`;
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'serveurs', back: `#serveurs/machine/${k}`,
      cls: `sv-tscr${paysage ? ' paysage' : ''}${ouvert ? ' ouvert' : ''}${clavier ? ' clavier' : ''}`,
      html,
      notes: notesTerminal(m, { paysage, ouvert, clavier, attendCle, lv }),
      after(root) {
        // La taille de l'écran, en colonnes et en lignes, comme le vrai terminal la donnerait au shell.
        const sc = root.querySelector('[data-sv-ecran]'), t = root.querySelector('[data-sv-taille]');
        if (sc && t) {
          const m0 = document.createElement('span');
          m0.textContent = '0'.repeat(20);
          m0.style.cssText = 'position:absolute;visibility:hidden;white-space:pre';
          sc.appendChild(m0);
          const cw = m0.getBoundingClientRect().width / 20;
          m0.remove();
          const cs = getComputedStyle(sc);
          const w = sc.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
          const hh = sc.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
          if (cw > 0) t.textContent = `${Math.floor(w / cw)} × ${Math.floor(hh / (parseFloat(cs.lineHeight) || 16))}`;
        }
        const ouvrir = { injecter: 'sv-injecter', terminaux: 'sv-terminaux', compte: 'sv-compte' };
        flags.forEach((f) => { if (ouvrir[f]) A.sheets[ouvrir[f]](); });
        if (flags.includes('couper')) A.dialogs['sv-couper']();
        if (flags.includes('fermer')) A.dialogs['sv-fermer']();
      },
    };
  }
  UI.vueTerminal = vueTerminal;

  function notesTerminal(m, o) {
    const titre = `Serveurs · Terminal · ${h(m.cle)}${o.attendCle ? ', la première connexion' : ''}${o.paysage ? ', en paysage' : ''} (proposé)`;
    if (o.attendCle) {
      return { titre, reprend: [
        'La première connexion du pi (déclaré hier, jamais joint) : avant tout, l\'empreinte de sa clé d\'hôte, avec la commande qui l\'affiche sur la machine pour la comparer, et « Copier ».',
        'Mika ne confirme jamais une clé (ADR 0331) : la phrase rose le dit. Tant que ce n\'est pas fait, Injecter et la barre de touches sont éteints, et rien ne s\'enregistre.',
        '« C\'est la bonne, se connecter » ouvre la session (<code>#serveurs/terminal/pi/confirmee</code>) ; « Annuler » ferme ce terminal.'],
      trancher: ['L\'empreinte en entier sur deux lignes (ici), ou ses huit derniers caractères en grand, comme on compare d\'un œil ?'] };
    }
    return { titre, reprend: [
      'Une page à lui, sans la barre du bas : en haut le retour, la session (toucher « vps · deploy ▾ » ouvre tes terminaux et en ouvre un autre), <b>Injecter</b> et ⋮ (le compte, la fiche, le paysage, fermer). La barre ne défile jamais en largeur : le nom de la machine et la route se coupent en « … ».',
      'L\'écran (xterm.js dans l\'app, une WebView) à la largeur du téléphone : 51 colonnes sur 37 lignes (17 panneau ouvert), les lignes longues repliées comme le fait un vrai terminal. En bas, l\'adresse, la clé d\'hôte vérifiée, la taille et « enregistré » (l\'écran et les commandes, pas les frappes).',
      'La ligne rose de Mika, sous l\'écran : son canal sur ta session et ce qui attend ton accord. Touchée, elle déplie le <b>panneau « Mika »</b> en bas (<code>/mika</code>) : ses commandes et leurs sorties, la carte d\'accord (Refuser · Accorder 30 min · <b>Accorder</b>), <b>Couper Mika</b>. L\'écran reste visible au-dessus.',
      'La barre de touches, comme Termux : Échap, Tab, Ctrl et Alt (qui restent appuyés pour la touche suivante), ~, |, /, -, :, les flèches en croix, et le clavier. Un appui long sur une flèche donne Début, Fin, Page préc. et Page suiv. (<code>/clavier</code> : le clavier ouvert, l\'écran garde 24 lignes).',
      'Injecter (<code>/injecter</code>) : tes entrées du coffre, celles de la machine d\'abord. Le serveur tape la valeur ; le téléphone ne la reçoit jamais.',
      'En paysage (<code>/paysage</code>) : 106 colonnes sur 13 lignes (64 colonnes panneau ouvert), une seule rangée de touches, le panneau de Mika à droite comme sur le web.'],
    trancher: [
      'Le panneau de Mika déplié en bas de l\'écran (ici), ou en feuille par-dessus le terminal ?',
      'La carte d\'accord seulement dans le panneau (ici, la ligne rose dit « 1 accord en attente »), ou posée d\'office au-dessus des touches ?',
      'Les deux rangées de touches de Termux (ici), ou une seule qui défile, pour garder deux lignes d\'écran de plus ?',
      'Un terminal ouvert sur le web se reprend sur le téléphone (le serveur tient la session, ici « vps » ouvert à 14:02), ou chaque appareil ouvre la sienne ?'] };
  }

  // ── Les feuilles, menus et fenêtres du terminal ──
  const courant = () => machine((decodeURIComponent(location.hash).match(/^#serveurs\/terminal\/([^/]+)/) || [])[1]) || machine('vps');
  A.sheets['sv-injecter'] = () => {
    const m = courant();
    const pres = m.comptes.flatMap((c) => [c.sudo ? [c.sudo, 'mot de passe sudo de ' + c.id] : null, c.sorte === 'mdp' && c.secret ? [c.secret, 'mot de passe de ' + c.id + (c.reserve ? ' · réservé aux personnes' : '')] : null]).filter(Boolean);
    const ailleurs = [['GitHub', 'qwartz · Développement'], ['OVH · clé d\'API', 'Développement'], ['Lumen · Microsoft 365', 'Travail']];
    const it = (n, s) => `<button class="li" type="button" data-sv-inj="${h(n)}"><span class="lead box">${ico('key')}</span><span class="txt"><b>${h(n)}</b><small>${h(s)}</small></span></button>`;
    A.sheet(`Injecter dans ${h(m.cle)}`, `<p class="note sv-sh-note">${ico('lock', 'xs')}<span>Le serveur tape la valeur dans la session. Ton téléphone ne la reçoit pas ; l'enregistrement note seulement le nom de l'entrée.</span></p>
      <div class="sv-sh-q"><label class="field">${ico('search', 'sm')}<input type="text" placeholder="Chercher une entrée…" aria-label="Chercher une entrée"></label></div>
      ${pres.length ? `<div class="list-head">Pour ${h(m.cle)}</div>${pres.map(([n, s]) => it(n, s)).join('')}` : ''}
      <div class="list-head">Ailleurs dans ton coffre</div>${ailleurs.map(([n, s]) => it(n, s)).join('')}`);
  };
  A.sheets['sv-terminaux'] = () => {
    const m0 = courant();
    const ligne = (k) => {
      const m = machine(k);
      const sous = k === 'pi' && !ST.confirmee ? 'clé d\'hôte à confirmer' : k === 'vps' ? (ST.coupee ? `${T.comptes.vps} · depuis 14:02 · Mika coupée` : `${T.comptes.vps} · depuis 14:02 · Mika y rebondit`) : `${T.comptes[k]} · depuis 14:20`;
      return `<button class="li${k === m0.cle ? ' sel' : ''}" type="button" data-go="#serveurs/terminal/${k}"><span class="lead box">${ico(k === 'pi' && !ST.confirmee ? 'fingerprint' : 'terminal')}</span>
        <span class="txt"><b>${h(m.nom)}</b><small>${h(k)} · ${h(sous)}</small></span>${k === m0.cle ? ico('check') : ''}</button>`;
    };
    A.sheet('Tes terminaux', `${T.onglets.map(ligne).join('')}<div class="list-head">Ouvrir un terminal</div>
      ${S.MACHINES.filter((m) => !T.onglets.includes(m.cle)).map((m) => `<button class="li" type="button" data-go="#serveurs/terminal/${m.cle}"><span class="lead box">${ico('server')}</span><span class="txt"><b>${h(m.nom)}</b><small>${h(m.cle)} · ${h(UI.routeDite(m))}</small></span></button>`).join('')}
      <p class="note" style="padding:8px 24px 0">Chacun garde sa session ouverte sur le serveur tant que tu ne la fermes pas.</p>`);
  };
  A.sheets['sv-compte'] = () => {
    const m = courant();
    A.sheet('Ouvrir avec le compte', m.comptes.map((c) => `<button class="li${T.comptes[m.cle] === c.id ? ' sel' : ''}" type="button" data-close data-snack="${T.comptes[m.cle] === c.id ? 'C\'est le compte de cette session' : `Une autre session s'ouvrirait, en ${h(c.id)} ; celle-ci reste ouverte`}">
      <span class="lead box">${ico(c.sorte === 'ssh' ? 'key' : 'lock')}</span><span class="txt"><b class="mono">${h(c.id)}</b><small>${h(c.secret)}${c.reserve ? ' · réservé aux personnes' : ''}${c.id === 'mika' ? ' · celui de Mika' : ''}</small></span>${T.comptes[m.cle] === c.id ? ico('check') : ''}</button>`).join(''));
  };
  A.menus['sv-terminal'] = () => {
    const m = courant();
    const paysage = /\/paysage/.test(location.hash);
    return [{ ico: 'user', l: `Compte : ${T.comptes[m.cle]}`, sheet: 'sv-compte' }, { ico: 'server', l: 'La fiche de la machine', go: `#serveurs/machine/${m.cle}` },
      { ico: 'rotate', l: paysage ? 'Revenir en portrait' : 'Passer en paysage', go: paysage ? `#serveurs/terminal/${m.cle}` : `#serveurs/terminal/${m.cle}/paysage` },
      { ico: 'history', l: 'Les sessions de cette machine', go: `#serveurs/machine/${m.cle}/sessions` }, '-',
      { ico: 'x', l: 'Fermer la session', dialog: 'sv-fermer', cls: 'danger' }];
  };
  A.dialogs['sv-couper'] = () => A.dialog('Couper Mika ?', '<p>Elle perd ta session sur vps tout de suite : sa commande en attente est retirée, et elle ne pourra plus y rebondir tant que ce terminal est ouvert. Ce qu\'elle a déjà fait reste dans l\'enregistrement.</p>',
    '<button class="btn text" type="button" data-close>Annuler</button><button class="btn text sv-danger" type="button" data-sv-couper>Couper Mika</button>');
  A.dialogs['sv-fermer'] = () => {
    const m = courant();
    A.dialog(`Fermer la session sur ${h(m.cle)} ?`, m.cle === 'vps'
      ? '<p>La session se ferme et son enregistrement s\'arrête. Mika, qui y rebondit, perd son canal avec elle : sa commande en attente est retirée.</p>'
      : '<p>La session se ferme et son enregistrement s\'arrête.</p>',
    `<button class="btn text" type="button" data-close>Annuler</button><button class="btn text sv-danger" type="button" data-sv-fermer-t="${m.cle}">Fermer</button>`);
  };

  // ── Le lecteur ──
  const L = { id: null, t: 0, lecture: false, vitesse: 1, silences: true, timer: null };
  const duree = (s) => s.ev[s.ev.length - 1][1];
  const mmss = (t) => `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  const horloge = (s, t) => {
    const [hh, mm] = s.debut.split(':').map(Number), x = hh * 3600 + mm * 60 + Math.floor(t);
    return `${String(Math.floor(x / 3600) % 24).padStart(2, '0')}:${String(Math.floor(x / 60) % 60).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;
  };
  const DOU = { terminal: 'terminal web', procedure: 'procédure', pro: 'mode pro', chat: 'chat' };
  UI.DOU = DOU;
  const quiNom = (q) => (q === 'mika' ? 'Mika' : q === 'adrien' ? 'Toi' : A.who(q).court);
  UI.quiNom = quiNom;

  function reperes(s) {
    return s.ev.filter((e) => ['c', 'k', 'i', 'f'].includes(e[0]) && !(e[0] === 'c' && e[3] === 'exit')).map((e) => ({
      t: e[1], k: e[0], quoi: e[0] === 'i' ? `injection de « ${e[2]} »` : e[0] === 'f' ? `${e[2] === 'lu' ? 'lecture' : 'écriture'} de ${e[3]}` : e[3],
    }));
  }
  function ecranRejoue(s) {
    const lg = lignes(s.ev, L.t);
    return `${lg.map(ligneHtml).join('')}${!lg.length || !lg[lg.length - 1].tape ? `<div class="sv-l"><i class="sv-cur${L.lecture ? ' on' : ''}"></i></div>` : ''}`;
  }
  function frise(s) {
    const d = duree(s);
    return `<div class="sv-frise" data-sv-frise><div class="sv-fr-track"><i class="sv-fr-fait" style="width:${(L.t / d) * 100}%"></i></div>
      ${reperes(s).map((r) => `<button class="sv-fr-m k-${r.k}${s.qui === 'mika' && r.k !== 'i' ? ' her' : ''}" type="button" style="left:${(r.t / d) * 100}%" data-sv-aller="${r.t}" aria-label="${h(horloge(s, r.t))} · ${h(r.quoi)}"></button>`).join('')}
      <i class="sv-fr-tete" style="left:${(L.t / d) * 100}%"></i></div>`;
  }
  /* Le repère où l'on est (le dernier passé), sous l'écran : toucher ouvre la liste. */
  function repereIci(s) {
    const rep = reperes(s), passes = rep.filter((r) => r.t <= L.t + 0.01);
    const r = passes[passes.length - 1] || rep[0];
    if (!r) return '';
    return `<button class="sv-ici" type="button" data-sheet="sv-reperes"><span class="sv-ici-ico k-${r.k}${s.qui === 'mika' && r.k !== 'i' ? ' her' : ''}">${ico(r.k === 'i' ? 'key' : r.k === 'f' ? 'file' : 'terminal', 'xs')}</span>
      <span class="grow ellipsis"><time>${h(horloge(s, r.t))}</time> ${r.k === 'i' ? h(r.quoi) : `<code>${h(r.quoi)}</code>`}</span><span class="sv-ici-n">${rep.length} repères</span>${ico('chev-up', 'sm')}</button>`;
  }
  function majLecteur(root, s) {
    const sc = root.querySelector('[data-sv-rejeu]');
    if (!sc) return;
    sc.innerHTML = ecranRejoue(s);
    sc.scrollTop = sc.scrollHeight;
    const d = duree(s), p = (L.t / d) * 100;
    root.querySelector('.sv-fr-fait').style.width = p + '%';
    root.querySelector('.sv-fr-tete').style.left = p + '%';
    root.querySelector('[data-sv-temps]').textContent = `${mmss(L.t)} / ${mmss(d)}`;
    root.querySelector('[data-sv-horloge]').textContent = horloge(s, L.t);
    root.querySelector('[data-sv-play]').innerHTML = ico(L.lecture ? 'pause' : 'play');
    const ici = root.querySelector('.sv-ici');
    if (ici) ici.outerHTML = repereIci(s);
  }
  function jouer(root, s) {
    clearInterval(L.timer);
    if (!L.lecture) return;
    L.timer = setInterval(() => {
      if (!document.contains(root)) { clearInterval(L.timer); L.lecture = false; return; }
      const d = duree(s);
      L.t += 0.1 * L.vitesse;
      if (L.silences) {
        const suite = s.ev.find((e) => e[1] > L.t + 0.01);
        if (suite && suite[1] - L.t > 2) L.t = suite[1] - 1.5;
      }
      if (L.t >= d) { L.t = d; L.lecture = false; clearInterval(L.timer); }
      majLecteur(root, s);
    }, 100);
  }
  const sessionCourante = () => S.SESSIONS.find((x) => x.id === L.id);

  function vueLecteur(args) {
    const s = S.SESSIONS.find((x) => x.id === args[1] && x.ev);
    if (!s) return null;
    const m = machine(s.m);
    const rest = args.slice(2);
    const t0 = rest.length && /^\d+(\.\d+)?$/.test(rest[0]) ? +rest.shift() : null;
    if (L.id !== s.id) { clearInterval(L.timer); Object.assign(L, { id: s.id, t: duree(s), lecture: false }); }
    if (t0 != null) L.t = Math.min(duree(s), t0);
    const autre = s.live && s.qui !== 'adrien';
    const dou = s.dou === 'procedure' ? `procédure « ${s.proc} »` : s.dou === 'pro' ? 'mode pro' : DOU[s.dou];
    const quand = autre ? `depuis ${s.debut}` : `${s.jour === 'Aujourd\'hui' ? 'aujourd\'hui' : s.jour === 'Hier' ? 'hier' : s.jour} ${s.debut}`;
    const bandeau = autre ? `<div class="sv-live-b">${ico('history', 'sm')}<div class="grow"><b>Encore ouverte : tu la relis jusqu'à ${h(s.jusqua)}</b><small>sa dernière minute enregistrée. Une session d'une autre personne ne se suit pas en direct ; la machine est à toi, tu peux la fermer.</small>
        <div class="row"><button class="btn text sm" type="button" data-snack="Rien de neuf : la prochaine minute s'enregistre à 14:20">${ico('refresh')}Actualiser</button><button class="btn text sm sv-danger" type="button" data-dialog="sv-fermer-lea">Fermer sa session</button></div></div></div>` : '';
    const html = `${A.top({ back: true, small: true, face: false, title: `${h(quiNom(s.qui))} · ${h(m.cle)} · ${h(quand)}`,
      sub: `${h(dou)} · ${h(s.compte)} · ${autre ? 'en cours' : h(s.duree)}`, actions: [A.act('info', 'La session', 'data-sheet="sv-infos"'), A.act('more', 'Plus', 'data-menu="sv-lecteur"')] })}
      ${bandeau}
      <div class="sv-pl">
        <div class="sv-pl-cap">${ico(s.dou === 'terminal' ? 'monitor' : 'terminal', 'xxs')}<span class="grow">${s.dou === 'terminal' ? 'L\'écran, rejoué' : 'Ses commandes et leurs sorties, masquées'}</span><span data-sv-horloge>${horloge(s, L.t)}</span></div>
        <div class="sv-screen sv-rejeu" data-sv-rejeu>${ecranRejoue(s)}</div>
        ${repereIci(s)}
        <div class="sv-pl-bar">${frise(s)}
          <div class="sv-pl-ctl"><button class="ibtn" type="button" data-sv-debut aria-label="Au début">${ico('skip-back')}</button>
            <button class="ibtn filled sv-play" type="button" data-sv-play aria-label="Lecture ou pause">${ico(L.lecture ? 'pause' : 'play')}</button>
            <span class="sv-pl-t num" data-sv-temps>${mmss(L.t)} / ${mmss(duree(s))}</span>${autre ? '<span class="tag ok sv-pl-live"><i class="sv-dot"></i>en cours</span>' : ''}
            <span class="grow"></span><button class="chip sv-vit" type="button" data-sheet="sv-lecture" title="Vitesse et silences">${String(L.vitesse).replace('.', ',')}×${ico('chev-down', 'xs')}</button></div></div>
      </div>`;
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'serveurs', back: `#serveurs/machine/${m.cle}/sessions`, cls: 'sv-plscr',
      html,
      notes: { titre: `Serveurs · Lecteur · ${h(m.cle)} · ${h(quand)} (proposé)`,
        reprend: [
          'Le lecteur du web en page : en haut qui, quelle machine, quand, d\'où, le compte ; ⓘ ouvre la fiche de la session (machine, compte, par où, d\'où, quand, ce qui est gardé et jusqu\'à quand, « Télécharger (.cast) »).',
          'L\'écran rejoué, à la largeur du téléphone. Dessous, le repère où l\'on est (la dernière commande, injection ou lecture de fichier passée) ; touché, il ouvre la liste des repères, et chacun y saute.',
          'La frise : les commandes (les tiennes en indigo, les siennes en rose), les injections (une clé, ambre), les fichiers ; toucher la frise va à ce moment. Puis ⏮, lecture, le temps, et la vitesse avec « Sauter les silences » dans une feuille.',
          autre ? '<b>Une session encore ouverte d\'une autre personne</b> (Léa sur nas, depuis 13:50) : elle se relit jusqu\'à sa dernière minute enregistrée (14:19), jamais en direct ; « Actualiser » va jusqu\'à la minute suivante, « Fermer sa session » est au propriétaire (ADR 0334). Le web disait « une fois fermée » : corrigé ici.'
            : s.dou === 'terminal' ? 'Une injection se voit dans l\'écran (« injection de « VPS · sudo deploy » ») et sur la frise : le nom de l\'entrée, jamais sa valeur. Les frappes ne sont pas enregistrées.'
              : 'Une session de Mika (chat, mode pro, procédure) : ses commandes telles qu\'elle les a écrites et leurs sorties masquées, les lignes du bastion (carte, accord, refus) ; une lecture ou une écriture de fichier par SFTP, avec sa différence.',
        ],
        trancher: ['Le repère courant sous l\'écran et la liste en feuille (ici), ou la liste des repères sous la frise, qui pousse l\'écran ?',
          'La vitesse et les silences dans une feuille (ici), ou une puce qui passe de 1× à 2× à 4× à chaque toucher ?'] },
      after(root) {
        majLecteur(root, s);
        jouer(root, s);
        if (rest.includes('repere')) A.sheets['sv-reperes']();
        if (rest.includes('infos')) A.sheets['sv-infos']();
        if (rest.includes('lecture')) A.sheets['sv-lecture']();
        if (rest.includes('fermer')) A.dialogs['sv-fermer-lea']();
      },
    };
  }
  UI.vueLecteur = vueLecteur;

  A.sheets['sv-reperes'] = () => {
    const s = sessionCourante();
    if (!s) return;
    const rep = reperes(s), passes = rep.filter((r) => r.t <= L.t + 0.01).length;
    A.sheet(`Repéré · ${rep.length}`, `<ol class="sv-reps">${rep.map((r, i) => `<li><button type="button" class="li${i === passes - 1 ? ' sel' : ''}" data-sv-aller="${r.t}" data-close>
      <span class="lead sv-rep-ico k-${r.k}${s.qui === 'mika' && r.k !== 'i' ? ' her' : ''}">${ico(r.k === 'i' ? 'key' : r.k === 'f' ? 'file' : 'terminal', 'sm')}</span>
      <span class="txt"><small class="num">${h(horloge(s, r.t))}</small>${r.k === 'i' ? `<b>${h(r.quoi)}</b>` : `<b class="mono sv-rep-cmd">${h(r.quoi)}</b>`}</span></button></li>`).join('')}</ol>
      <p class="note" style="padding:8px 24px 0">${s.dou === 'terminal' ? 'Les commandes sont repérées dans l\'écran, que le shell renvoie. Tes frappes ne sont pas enregistrées : un mot de passe tapé à la main n\'y est pas.' : 'Ce qu\'elle a écrit, tel quel : une référence au coffre reste une référence, jamais la valeur.'}</p>`);
  };
  A.sheets['sv-infos'] = () => {
    const s = sessionCourante();
    if (!s) return;
    const m = machine(s.m);
    const qui = s.qui === 'mika' ? 'Mika' : s.qui === 'adrien' ? 'Toi' : A.who(s.qui).nom;
    const dou = s.dou === 'procedure' ? `procédure « ${s.proc} »` : s.dou === 'pro' ? 'mode pro, à ta demande' : s.dou === 'chat' ? 'le chat' : DOU[s.dou];
    const ecranVrai = s.dou === 'terminal';
    const garde = s.jour === 'Hier' ? '1er mars 2027' : s.jour === '28 nov.' ? '26 févr. 2027' : s.jour === '25 nov.' ? '23 févr. 2027' : '2 mars 2027';
    const r = (l, v) => `<div class="set-row"><span class="txt"><small>${h(l)}</small><b>${v}</b></span></div>`;
    A.sheet('La session', `<div class="sv-sh-qui">${s.qui === 'mika' ? A.face(48) : av(s.qui, 'lg')}<span><b>${h(qui)}</b><small>${h(dou)}</small></span></div>
      <div class="set-group sv-kv">${r('Machine', `${h(m.nom)} <code>${h(m.cle)}</code>`)}${r('Compte', `<code>${h(s.compte)}</code>`)}${r('Par où', h(s.route === 'serveur' ? 'par le serveur' : `par rebond via ${s.route.split(':')[1]}`))}
        ${r('Quand', s.live ? `aujourd'hui depuis ${h(s.debut)} · relue jusqu'à ${h(s.jusqua)}` : `${h(s.jour)} · ${h(s.debut)} → ${h(s.fin)} · ${h(s.duree)}`)}
        ${r('Gardé', ecranVrai ? `l'écran jusqu'au ${garde} · les commandes un an` : 'ses commandes, leur code et leur sortie masquée : un an')}</div>
      <div style="padding:16px 24px 4px"><button class="btn tonal block" type="button" data-close data-snack="Maquette : l'enregistrement au format asciicast, sans aucune valeur injectée">${ico('download')}${ecranVrai ? 'Télécharger (.cast)' : 'Télécharger'}</button></div>`);
  };
  A.sheets['sv-lecture'] = () => {
    A.sheet('Lecture', `<div class="set-row" style="display:block"><b style="font-weight:400;font-size:16px">Vitesse</b>
        <div class="seg" data-seg style="margin-top:10px">${[0.5, 1, 2, 4].map((v) => `<button type="button" data-sv-vitesse="${v}" aria-pressed="${L.vitesse === v}">${String(v).replace('.', ',')}×</button>`).join('')}</div></div>
      <div class="set-row"><span class="txt"><b>Sauter les silences</b><small>Plus de deux secondes sans rien : on passe au moment suivant.</small></span>${A.sw(L.silences, 'data-sv-silences')}</div>`);
  };
  A.menus['sv-lecteur'] = () => {
    const s = sessionCourante();
    const m = s && machine(s.m);
    return [{ ico: 'download', l: 'Télécharger (.cast)', snack: 'Maquette : l\'enregistrement au format asciicast, sans aucune valeur injectée' },
      { ico: 'server', l: 'La fiche de la machine', go: `#serveurs/machine/${m ? m.cle : 'vps'}` }, { ico: 'history', l: 'Toutes les sessions', go: '#serveurs/sessions' }];
  };
  A.dialogs['sv-fermer-lea'] = () => A.dialog('Fermer la session de Léa ?', '<p>Sa session sur nas se ferme tout de suite et son enregistrement s\'arrête. Léa le verra : sa copie en cours s\'interrompt. Tu pourras relire sa session jusqu\'au bout.</p>',
    '<button class="btn text" type="button" data-close>Annuler</button><button class="btn text sv-danger" type="button" data-close data-snack="Maquette : la session de Léa se fermerait ; elle le verrait">Fermer sa session</button>');

  // ── Les gestes ──
  function decider(v) {
    ST.accord = v;
    UI.sansEtats();
    A.render();
    A.snack({ accorde: 'Accordé : la commande part sur son canal', trente: 'Accordé pour 30 min sur vps, jusqu\'à 14:50 (sauf les commandes sensibles)', refuse: 'Refusé : rien n\'est parti' }[v]);
  }
  UI.decider = decider;
  document.addEventListener('click', (e) => {
    const t = e.target;
    let x;
    if ((x = t.closest('[data-sv-accord]'))) { decider(x.dataset.svAccord); return; }
    if ((x = t.closest('[data-sv-remplace]'))) { history.replaceState(null, '', x.dataset.svRemplace); A.render(); return; }
    if ((x = t.closest('[data-sv-clavier]'))) { UI.bascule('clavier', !/\/clavier/.test(location.hash)); return; }
    if ((x = t.closest('[data-sv-k]'))) {
      const k = x.dataset.svK;
      if (k === 'Ctrl') { T.ctrl = !T.ctrl; x.classList.toggle('on', T.ctrl); if (T.ctrl) A.snack('Ctrl reste appuyé pour la touche suivante : Ctrl + C, Ctrl + D…'); return; }
      if (T.ctrl) { T.ctrl = false; document.querySelectorAll('.sv-k.mod').forEach((b) => b.classList.remove('on')); }
      return;
    }
    if ((x = t.closest('[data-sv-inj]'))) { A.closeAll(); UI.sansFeuille(); A.snack(`Injecté : « ${x.dataset.svInj} » · l'enregistrement note le nom, jamais la valeur`); return; }
    if (t.closest('[data-sv-couper]')) { A.closeAll(); UI.sansFeuille(); ST.coupee = true; UI.sansEtats(); A.render(); A.snack('Mika coupée de ta session'); return; }
    if (t.closest('[data-sv-rendre]')) { ST.coupee = false; ST.accord = 'attente'; UI.sansEtats(); A.render(); A.snack('Elle peut de nouveau passer par ta session'); return; }
    if (t.closest('[data-sv-confirmer]')) { ST.confirmee = true; UI.sansEtats(); A.render(); A.snack('Clé d\'hôte confirmée et gardée : les prochaines connexions la vérifient'); return; }
    if ((x = t.closest('[data-sv-fermer-t]'))) {
      const k = x.dataset.svFermerT;
      A.closeAll();
      T.onglets = T.onglets.filter((y) => y !== k);
      location.replace(T.onglets.length ? `#serveurs/terminal/${T.onglets[0]}` : `#serveurs/machine/${k}`);
      A.snack(k === 'vps' ? 'Session fermée · 18 min · enregistrée' : 'Terminal fermé');
      return;
    }
    if (t.closest('[data-sv-ecran]')) { A.snack('Maquette : le vrai terminal (xterm.js) prend tes frappes ici'); return; }
    // le lecteur
    const root = document.querySelector('#app .sv-plscr');
    const s = sessionCourante();
    if (!root || !s) return;
    if ((x = t.closest('[data-sv-play]'))) { if (L.t >= duree(s)) L.t = 0; L.lecture = !L.lecture; majLecteur(root, s); jouer(root, s); return; }
    if (t.closest('[data-sv-debut]')) { L.t = 0; majLecteur(root, s); return; }
    if ((x = t.closest('[data-sv-aller]'))) { L.t = +x.dataset.svAller + 0.05; majLecteur(root, s); return; }
    if ((x = t.closest('.sv-fr-track'))) { const r = x.getBoundingClientRect(); L.t = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * duree(s); majLecteur(root, s); return; }
  });
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-sv-vitesse]');
    if (!b) return;
    L.vitesse = +b.dataset.svVitesse;
    const c = document.querySelector('#app .sv-vit');
    if (c) c.innerHTML = `${String(L.vitesse).replace('.', ',')}×${ico('chev-down', 'xs')}`;
  });
  document.addEventListener('change', (e) => {
    if (!e.target.matches('[data-sv-silences]')) return;
    L.silences = e.target.checked;
  });

  /* Le paysage : le téléphone de la maquette tourne (832 × 384 dp), puis revient à chaque autre route. */
  function orientation() {
    const p = /^#serveurs\/terminal\/[^/]+\/(?:.*\/)?paysage(\/|$)/.test(decodeURIComponent(location.hash));
    const ph = document.getElementById('phone');
    if (!ph) return;
    ph.classList.toggle('sv-paysage', p);
    const cap = document.querySelector('.device-cap');
    if (cap) {
      if (!cap.dataset.sv0) cap.dataset.sv0 = cap.textContent;
      cap.textContent = p ? 'Samsung S25 · en paysage · 832 × 384 dp' : cap.dataset.sv0;
    }
  }
  addEventListener('hashchange', orientation);
  addEventListener('DOMContentLoaded', orientation);
})();
