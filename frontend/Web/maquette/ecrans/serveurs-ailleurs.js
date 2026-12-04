/* Serveurs ailleurs — proposé le 2026-12-02, pas encore validé. Posé par-dessus les écrans validés, sans les retoucher :
   - le chat (#chat/serveurs) : ta question de 13:04 (« le site rame »), ses deux commandes sur le VPS, accordées chacune
     sur sa carte, et sa réponse de 13:07 ; son rebond de 14:11 sur ta session, la carte d'accord d'une commande (la même
     que dans ton terminal), et hier la commande sensible refusée ; avec ?pro=1, le fil
     de travail d'hier 18:20 sur build, ses commandes en direct (server_list, server_run, server_read, server_write et sa
     différence) ; avec ?direct=1, le même fil figé en plein travail, la boucle qui attend ta carte ;
   - le Coffre : une catégorie « Serveurs », la sorte « Clé SSH » (clé publique, empreinte, clé privée scellée), et dans
     « Qui s'en sert », les machines ;
   - Paramètres › Serveurs : les clés SSH, les commandes sensibles par défaut, la durée de garde. */
(function () {
  const C = M.ecrans.chat, P = M.ecrans.parametres, K = M.coffre, S = window.SERVEURS, UI = M.serveurs;
  if (!S || !UI) return;
  const { h, ico, av } = M;
  const Q = new URLSearchParams(location.search);
  const machine = (k) => S.MACHINES.find((m) => m.cle === k);
  const T = UI.term;
  const etat = { fil: true, direct: Q.get('direct') === '1' };

  /* ── Le chat ─────────────────────────────────────────────────────── */
  const moi = (t, txt) => `<div class="msg me"><div class="bubble">${h(txt)}</div><div class="msg-meta">${h(t)} · ${ico('checks', 'xs')} lu</div></div>`;
  const elle = (t, bulles, extra) => {
    const e = extra || {};
    return `<div class="msg her">${av('mika', 'sm')}<div class="msg-col">${e.note || ''}${bulles.map((b) => `<div class="bubble">${h(b)}</div>`).join('')}${e.lien || ''}
      <div class="msg-meta">${h(t)}</div></div></div>`;
  };
  const note = (route, icone, txt) => `<a class="msg-note" href="${route}">${ico(icone, 'xs')}${h(txt)}</a>`;
  const lien = (route, icone, titre, sous) => `<a class="msg-link" href="${route}">${ico(icone)}<span><b>${h(titre)}</b><small>${h(sous)}</small></span>${ico('chev-right', 'sm')}</a>`;

  function fil() {
    const a = T.accord;
    return `<div class="day"><span>Hier · mardi 1er décembre</span></div>
      ${moi('16:58', 'y a un dossier overlay qui grossit sur le vps, tu peux faire le ménage ?')}
      ${elle('17:02', ['je regarde. c\'est un dossier de liens de podman, je peux le vider'], { note: note('#serveurs/machines/vps/sessions', 'server', 'Mika a voulu lancer une commande sur vps') })}
      <div class="approval done">${ico('x')}<span>Refusé à 17:04 : <code>rm -rf /var/lib/containers/storage/overlay/l</code> n'est pas parti (commande sensible). <a href="#serveurs/sessions/vps-hier-1702">La session</a></span></div>
      ${elle('17:04', ['d\'accord, je n\'y touche pas. à la main, c\'est risqué : podman a ses propres commandes pour ça'])}
      <div class="day"><span>Aujourd'hui · mercredi 2 décembre</span></div>
      ${moi('13:04', 'Le site rame, tu peux regarder le VPS ?')}
      <div class="approval done">${ico('check')}<span>Accordé à 13:05 : <code>df -h /</code> est parti sur vps, par le serveur, compte deploy. <a href="#serveurs/sessions/vps-1305">La session</a></span></div>
      <div class="approval done">${ico('check')}<span>Accordé à 13:06 : <code>podman system df</code> est parti sur vps, par le serveur, compte deploy.</span></div>
      ${elle('13:07', ['Le disque du VPS est à 92 %. Ce sont surtout de vieilles images Podman : je peux les purger, ça libérerait environ 6,8 Go. Tu veux que je le fasse ?'], {
        note: note('#serveurs/sessions/vps-1305', 'server', 'Mika a regardé vps · df -h /, podman system df'),
        lien: lien('#serveurs/machines/vps/procedures/purger', 'list-check', 'Procédure proposée · Purger les vieilles images Podman', 'vps · à valider · environ 6,8 Go') })}
      ${moi('14:09', 'vas-y. j\'ai un terminal ouvert dessus, passe par là')}
      ${elle('14:11', ['je suis passée par ton terminal, sur mon canal à moi : je ne tape rien dans le tien', 'toujours 92 %. 41 images, 7 servent : les 34 autres ont plus de 30 jours, ça fait 6,8 Go. la carte est en bas, et dans ton terminal'], {
        note: note('#serveurs/terminal/vps', 'terminal', 'Mika a rebondi sur ta session sur vps · df -h /, podman system df') })}
      ${a === 'accorde' || a === 'trente' ? elle('14:21', ['c\'est fait : 34 images en moins, le disque est à 83 %', a === 'trente' ? 'j\'ai encore la main jusqu\'à 14:50, je ne m\'en sers que si tu me demandes autre chose' : 'dis-moi si le site rame encore'], {
        lien: lien('#serveurs/terminal/vps', 'terminal', 'vps · son canal sur ta session', 'podman image prune · code 0 · 38 s') }) : ''}
      ${a === 'refuse' ? elle('14:20', ['d\'accord, je laisse comme ça. il reste 6,4 Go de libre : redis-moi si le site rame']) : ''}
      ${T.coupee ? elle('14:20', ['tu m\'as coupée de ta session, j\'ai retiré ma commande. dis-moi si tu veux que je repasse']) : ''}`;
  }
  function carteChat() {
    const a = T.accord, x = S.attente;
    if (T.coupee) return `<div class="approval done">${ico('x')}<span>Retirée à 14:20 : tu as coupé Mika de ta session sur vps.</span></div>`;
    if (a === 'accorde') return `<div class="approval done">${ico('check')}<span>Accordé à 14:20 : <code>${h(x.cmd)}</code> est parti sur son canal, sur vps. <a href="#serveurs/terminal/vps">Dans ton terminal</a></span></div>`;
    if (a === 'trente') return `<div class="approval done">${ico('check')}<span>Accordé pour 30 min sur vps, jusqu'à 14:50 : ses commandes passent sans carte, sauf les commandes sensibles.</span></div>`;
    if (a === 'refuse') return `<div class="approval done">${ico('x')}<span>Refusé à 14:20 : rien n'est parti.</span></div>`;
    return `<div class="approval sv-chat-ap"><div class="ap-line">${ico('shield')}<div class="ap-main"><b>Mika voudrait lancer <code>${h(x.cmd)}</code> sur vps</b>
        <span class="ap-meta">par ta session ouverte (rebond) · compte deploy · ${h(x.gain)} · <span class="ap-exp">${h(x.expire)}</span></span></div>
        <button class="btn sm" type="button" data-svc-accord="refuse">Refuser</button><button class="btn sm" type="button" data-svc-accord="trente">${ico('clock', 'sm')}Accorder 30 min</button>
        <button class="btn sm primary" type="button" data-svc-accord="accorde">${ico('check', 'sm')}Accorder</button></div>
      <details class="ap-more"><summary>${ico('chev-right', 'xs')}Voir exactement ce qui partira <span class="muted">· elle en gardera : un résumé</span></summary>
        <div class="ap-what">server_run · vps · rebond sur ta session de 14:02 · compte deploy</div><pre class="ap-raw">${h(x.cmd)}</pre>
        <p class="ap-help">Elle ${h(x.pourquoi)}. La même carte est dans ton terminal : y répondre suffit. « Accorder 30 min » laisse passer ses commandes sur vps jusqu'à 14:50, sauf les commandes sensibles. Seuls ces boutons décident : un « oui » tapé dans la conversation ne vaut pas accord.</p></details></div>`;
  }

  /* En mode pro : le fil d'hier sur build, ses commandes en direct. */
  const DIFF = '<span class="sv-diff del">-OnCalendar=*-*-* 02:00:00</span>\n<span class="sv-diff add">+OnCalendar=*-*-* 03:30:00</span>\n<span class="muted">copie de l\'ancien : build.timer.2026-12-01T18-20-09</span>';
  function outilsPro() {
    const l = [
      { nom: 'server_list', arg: 'les machines qu\'elle connaît', ok: true, d: '40 ms', out: '4 machines · build : Sur ton accord, par rebond via vps · aucune session ouverte' },
      { nom: 'server_run', arg: 'build · ls /var/lib/builds', ok: true, d: '0,6 s', out: 'android-2026-11-28  android-2026-11-29  android-2026-11-30  android-2026-12-01  latest' },
      { nom: 'server_read', arg: 'build · /etc/systemd/system/build.timer', ok: true, d: '0,3 s', out: '[Timer]\nOnCalendar=*-*-* 02:00:00\nPersistent=true' },
      { nom: 'server_write', arg: 'build · /etc/systemd/system/build.timer', ok: true, d: '0,4 s', html: DIFF },
      { nom: 'server_run', arg: 'build · systemctl daemon-reload', ok: true, d: '0,4 s', out: 'code 0' },
    ];
    const liste = etat.direct ? [...l.slice(0, 3), { nom: 'server_write', arg: 'build · /etc/systemd/system/build.timer', encours: true, d: 'attend ta carte', html: DIFF }] : l;
    const fini = !etat.direct;
    return `<details class="tools-card${fini ? '' : ' live'}"${fini ? '' : ' open'}><summary>${ico('terminal', 'sm')}<b>Son travail</b><span class="muted">${fini ? '5 outils · sur build, par rebond via vps · 11 s' : `Au travail… · ${liste.length} outils`}</span>${ico('chev-down', 'sm')}</summary>
      <ol>${liste.map((o) => `<li class="${o.encours ? 'run' : o.ok ? 'ok' : 'ko'}"><span class="st">${o.encours ? '<i class="spin"></i>' : ico(o.ok ? 'check' : 'x', 'xs')}</span>
        <code>${h(o.nom)}</code><span class="arg">${h(o.arg)}</span><span class="d">${h(o.d)}</span>${o.html ? `<pre>${o.html}</pre>` : o.out ? `<pre>${h(o.out)}</pre>` : ''}</li>`).join('')}</ol></details>`;
  }
  function filPro() {
    return `${moi('18:19', 'le build de nuit tombe en même temps que la sauvegarde du NAS. passe-le à 3h30')}
      ${outilsPro()}
      ${etat.direct ? '' : `<div class="approval done">${ico('check')}<span>Accordé à 18:20, une carte par commande : 3 sur build (Sur ton accord). La lecture de la liste des machines n'en demande pas.</span></div>
      <div class="msg pro">${av('mika', 'sm')}<div class="msg-col"><div class="bubble md"><p>C'est fait : <code>build.timer</code> part maintenant à <strong>03:30</strong> au lieu de 02:00, après la sauvegarde du NAS (finie vers 02:14).</p>
        <p>J'ai gardé l'ancien fichier (<code>build.timer.2026-12-01T18-20-09</code>) et rechargé systemd. La prochaine compilation partira cette nuit à 03:30.</p></div>
        ${lien('#serveurs/sessions/build-hier-1820', 'history', 'Session · build · hier 18:20', 'par rebond via vps · 2 commandes, 1 lecture, 1 écriture · la différence')}
        <div class="msg-meta">18:21 · mode pro</div></div></div>`}`;
  }
  function cartePro() {
    if (!etat.direct) return '';
    return `<div class="approval sv-chat-ap"><div class="ap-line">${ico('shield')}<div class="ap-main"><b>Mika voudrait écrire <code>/etc/systemd/system/build.timer</code> sur build</b>
        <span class="ap-meta">par rebond via vps · compte ci · l'ancien fichier est gardé · <span class="ap-exp">la boucle attend</span></span></div>
        <button class="btn sm" type="button" data-svc-pro="non">Refuser</button><button class="btn sm" type="button" data-svc-pro="trente">${ico('clock', 'sm')}Accorder 30 min</button>
        <button class="btn sm primary" type="button" data-svc-pro="ok">${ico('check', 'sm')}Accorder</button></div>
      <details class="ap-more" open><summary>${ico('chev-right', 'xs')}Voir exactement ce qui partira <span class="muted">· elle en gardera : un savoir</span></summary>
        <div class="ap-what">server_write · build · /etc/systemd/system/build.timer · la différence</div><pre class="ap-raw">${DIFF}</pre>
        <p class="ap-help">Le serveur garde une copie de l'ancien fichier et inscrit la différence à la session. En mode pro, la boucle attend ta réponse.</p></details></div>`;
  }

  function greffer(body) {
    const thread = body.querySelector('.chat-thread'), typing = thread && thread.querySelector('[data-typing]');
    if (!thread || !typing) return;
    [...thread.children].forEach((n) => { if (n !== typing) n.remove(); });
    typing.insertAdjacentHTML('beforebegin', fil());
    const dock = body.querySelector('.chat-dock');
    if (dock) { dock.querySelectorAll(':scope > .approval').forEach((n) => n.remove()); dock.insertAdjacentHTML('afterbegin', carteChat()); }
    const s = body.querySelector('[data-scroll]');
    if (s) s.scrollTop = s.scrollHeight;
  }
  function grefferPro(body) {
    const liste = body.querySelector('.fils-pane .pane-scroll'), pro = body.querySelector('.chat-pro');
    if (!liste || !pro) return;
    const on = etat.fil;
    liste.insertAdjacentHTML('afterbegin', `<button class="li${on ? ' on' : ''}" type="button" data-svc-fil><span class="li-main">
      <span class="li-top"><span class="li-title">Heure du build de nuit</span><time>${etat.direct ? '18:20' : 'hier'}</time></span>
      <span class="li-snip">Le build Android de nuit tombe pendant la sauvegarde du NAS.</span></span></button>`);
    const n = body.querySelector('.fils-pane .pane-head .cnt'); if (n) n.textContent = +n.textContent + 1;
    if (!on) return;
    liste.querySelectorAll('.li.on:not([data-svc-fil])').forEach((x) => x.classList.remove('on'));
    pro.querySelector('.strand-head h2').textContent = 'Heure du build de nuit';
    pro.querySelector('.strand-head p').textContent = 'Le build Android de nuit tombe pendant la sauvegarde du NAS. Sur build, par rebond via vps.';
    pro.querySelector('[data-scroll]').innerHTML = `<div class="chat-thread wide">${filPro()}</div>`;
    const dock = pro.querySelector('.chat-dock');
    if (dock) { dock.querySelectorAll(':scope > .approval').forEach((x) => x.remove()); dock.insertAdjacentHTML('afterbegin', cartePro()); }
    const s = pro.querySelector('[data-scroll]'); if (s) s.scrollTop = s.scrollHeight;
  }

  if (C) {
    const rendu0 = C.rendu, monte0 = C.monte, notes0 = C.notes;
    C.rendu = (body, ctx) => {
      rendu0(body, ctx);
      if (ctx.item !== 'serveurs') return;
      if (body.querySelector('.pro-split')) grefferPro(body); else greffer(body);
    };
    C.monte = (sec) => {
      // Avant les écouteurs du chat : choisir un autre fil quitte celui-ci.
      sec.addEventListener('click', (e) => { if (e.target.closest('[data-fil]')) etat.fil = false; }, true);
      monte0(sec);
      M.on(sec, '[data-svc-fil]', 'click', () => { etat.fil = true; M.rafraichir(); });
      M.on(sec, '[data-svc-accord]', 'click', (e, b) => {
        T.accord = b.dataset.svcAccord;
        M.rafraichir();
        M.toast({ accorde: 'Accordé : la commande part sur son canal, sur vps', trente: 'Accordé pour 30 min sur vps, jusqu\'à 14:50 (sauf les commandes sensibles)', refuse: 'Refusé : rien n\'est parti' }[T.accord], { ico: T.accord === 'refuse' ? 'x' : 'check', mika: T.accord !== 'refuse' });
      });
      M.on(sec, '[data-svc-pro]', 'click', (e, b) => {
        etat.direct = false;
        M.rafraichir();
        if (b.dataset.svcPro === 'non') M.toast('Refusé : la boucle reprend sans écrire le fichier', { ico: 'x' });
      });
    };
    C.notes = (ctx) => (ctx.item !== 'serveurs' ? notes0(ctx) : [
      { groupe: 'Serveurs dans le chat (proposé le 2026-12-02)', statut: 'decide', titre: 'Tu lui demandes, elle regarde', texte: 'elle ne mesure rien d\'elle-même : à ta demande, elle ouvre une session par le serveur, chaque commande passe par sa carte (Sur ton accord), puis elle répond et propose la procédure qui convient', src: 'output/bastion/CONCEPTION.md' },
      { statut: 'decide', titre: 'La carte d\'une commande', texte: 'la même dans le chat et dans le terminal : Refuser · Accorder 30 min · Accorder ; y répondre à un endroit suffit' },
      { statut: 'decide', titre: 'En mode pro', texte: 'server_list, server_run, server_read, server_write sur la trame tool ; la boucle attend la carte (?direct=1)' },
      { statut: 'existe', titre: 'Les cartes d\'accord et la trame tool', texte: 'approvals / approval / approval_result ; tools-card du mode pro', src: 'ADR 0064 · ADR 0165' },
      { statut: 'manque', titre: 'La famille d\'outils bastion', texte: 'server_list, server_run, server_read, server_write, server_history' },
      { groupe: 'Choisi pour la maquette, à valider', statut: 'À trancher', titre: '« Accorder 30 min » dans le chat', texte: 'il vaut pour la machine, pas seulement pour cette commande' },
    ]);
  }

  /* ── Le Coffre : la sorte « Clé SSH » ────────────────────────────── */
  if (K) {
    const CATS = K.CATS, E = K.E;
    if (!CATS.some((c) => c.id === 'serveurs')) CATS.push({ id: 'serveurs', nom: 'Serveurs', ico: 'server', couleur: 'ardoise', mika: 'accord' });
    const sert = (paires) => paires.map(([mk, compte]) => {
      const m = machine(mk);
      return ['serveur', `${m.nom} · ${m.cle}`, `compte ${compte}${m.routes[0][0] === 'rebond' ? ` · par rebond via ${m.routes[0][1]}` : ' · par le serveur'}`];
    });
    const HISTO = {
      'nas-mika': [['Aujourd\'hui 03:00', 'mika', 'usage', 'Connexion à nas : procédure « Mises à jour »', 'par le serveur · compte mika', 'ok'], ['12 nov. 10:31', 'moi', 'changement', 'Générée par le bastion (Ed25519)', 'Serveurs › Générer une clé SSH', '']],
      'nas-adrien': [['Hier 20:12', 'moi', 'usage', 'Connexion à nas', 'terminal web · compte adrien', 'ok'], ['12 nov. 10:24', 'moi', 'changement', 'Importée', 'Serveurs › Déclarer une machine', '']],
      'nas-lea': [['Aujourd\'hui 13:50', 'lea', 'usage', 'Connexion à nas par Léa (partage)', 'terminal web · compte lea', 'ok'], ['14 nov. 19:02', 'moi', 'changement', 'Générée par le bastion (Ed25519)', 'pour le partage à Léa', '']],
      'vps-deploy': [['Aujourd\'hui 14:11', 'mika', 'usage', 'Rebond sur ta session sur vps', 'son canal · compte deploy', 'ok'], ['Aujourd\'hui 14:02', 'moi', 'usage', 'Connexion à vps', 'terminal web · compte deploy', 'ok'], ['Aujourd\'hui 13:05', 'mika', 'usage', 'Connexion à vps, depuis le chat', 'par le serveur · à ta demande', 'ok'], ['Hier 18:20', 'mika', 'usage', 'Rebond vers build', 'mode pro, à ta demande', 'ok']],
      'build-ci': [['Hier 18:20', 'mika', 'usage', 'Connexion à build', 'mode pro · par rebond via vps', 'ok'], ['20 nov. 21:40', 'moi', 'changement', 'Générée par le bastion (Ed25519)', 'Serveurs › Générer une clé SSH', '']],
      'vps-sudo': [['Aujourd\'hui 14:03', 'moi', 'usage', 'Injectée dans ta session sur vps', 'terminal web · sudo journalctl', 'ok'], ['Hier 22:42', 'moi', 'usage', 'Injectée dans ta session sur vps', 'terminal web · sudo systemctl restart forgejo', 'ok'], ['28 nov. 21:10', 'moi', 'usage', 'Injectée dans ta session sur vps', 'terminal web · sudo apt update', 'ok']],
    };
    const ajout = [
      ...S.KEYS.map((k) => ({ id: k.id, sorte: 'ssh', ico: 'terminal', nom: k.nom, cat: 'serveurs', login: `${k.type} · ${k.pub.split(' ').pop()}`, mdp: 'scellee-' + k.id, force: 'forte', sites: [],
        mika: k.id === 'nas-mika' ? 'seule' : 'accord', ssh: k, sert: sert(k.sert.map(([m, c]) => [m, c])), histo: HISTO[k.id] || [], change: k.origine, cree: k.origine.replace(/^.* le /, ''), modifie: k.origine.replace(/^.* le /, '') })),
      { id: 'vps-sudo', sorte: 'login', ico: 'lock', nom: 'VPS · sudo deploy', cat: 'serveurs', login: 'deploy', mdp: 'Hv7#qL2r!Wd9xK4m', force: 'forte', change: 'le 14 nov.', sites: [], mika: 'accord',
        sert: [['serveur', 'VPS du site et des jeux · vps', 'sudo du compte deploy · injecté par toi, ou par une référence de Mika sur accord']], histo: HISTO['vps-sudo'], cree: '14 nov. 2026', modifie: '14 nov. 2026' },
      { id: 'nas-root', sorte: 'login', ico: 'lock', nom: 'NAS · root', cat: 'serveurs', login: 'root', mdp: 'Tz4!pQ8w#Rn2vL6c', force: 'forte', change: 'le 12 nov.', sites: [], mika: 'invisible',
        sert: [['serveur', 'NAS de la maison · nas', 'compte root · réservé aux personnes']], histo: [], cree: '12 nov. 2026', modifie: '12 nov. 2026' },
      { id: 'vps-root', sorte: 'login', ico: 'lock', nom: 'VPS · root', cat: 'serveurs', login: 'root', mdp: 'Gc3#kW9t!Hy5bN1z', force: 'forte', change: 'le 14 nov.', sites: [], mika: 'invisible',
        sert: [['serveur', 'VPS du site et des jeux · vps', 'compte root · réservé aux personnes']], histo: [], cree: '14 nov. 2026', modifie: '14 nov. 2026' },
      { id: 'pi-pi', sorte: 'login', ico: 'lock', nom: 'Pi · pi', cat: 'serveurs', login: 'pi', mdp: 'Domo!2026-zigbee', force: 'moyenne', change: 'hier', sites: [], mika: 'connait',
        sert: [['serveur', 'Raspberry de la domotique · pi', 'compte pi · jamais servi (clé d\'hôte à confirmer)']], histo: [], cree: '1er déc. 2026', modifie: '1er déc. 2026' },
    ];
    ajout.forEach((x) => { if (!E.some((y) => y.id === x.id)) E.push(x); });

    const CF = M.ecrans.coffre;
    if (CF) {
      const rendu0 = CF.rendu, notes0 = CF.notes;
      const rangee = (lab, val, act, cls) => `<div class="cf-row${cls ? ' ' + cls : ''}"><span class="cf-lab">${h(lab)}</span><span class="cf-val">${val}</span><span class="cf-act">${act || ''}</span></div>`;
      const copier = (quoi) => `<button class="btn xs icon ghost" type="button" data-svk-copier="${h(quoi)}" title="Copier ${h(quoi)}">${ico('copy', 'xs')}</button>`;
      const machinesDe = (x) => x.sert.map(([, nom]) => { const k = nom.split(' · ').pop(); return `<a class="cf-site" href="#serveurs/machines/${h(k)}">${ico('server', 'xs')}${h(nom)}</a>`; }).join('');
      CF.rendu = (body, ctx) => {
        rendu0(body, ctx);
        const sel = body.querySelector('.cf-li[aria-selected="true"]');
        const id = sel && decodeURIComponent(sel.getAttribute('href')).split('/')[2];
        const x = id && E.find((y) => y.id === id);
        if (!x || x.cat !== 'serveurs') return;
        const pane = body.querySelector('.cf-pane');
        const qui = [...pane.querySelectorAll('.cf-h4')].find((n) => n.textContent.startsWith('Apps et services'));
        if (qui) qui.textContent = 'Machines qui s\'en servent';
        if (x.sorte !== 'ssh') {
          const rows = pane.querySelector('.cf-rows');
          if (rows) rows.insertAdjacentHTML('beforeend', rangee('Machines', machinesDe(x)));
          const site = [...pane.querySelectorAll('.cf-row')].find((r) => (r.querySelector('.cf-lab') || {}).textContent === 'Sites');
          if (site) site.remove();
          return;
        }
        const k = x.ssh;
        const ligne = pane.querySelector('.cf-head p.text-2');
        if (ligne) ligne.insertAdjacentHTML('beforeend', `Clé SSH · ${h(k.type)}`);
        const rows = pane.querySelector('.cf-rows');
        if (rows) {
          rows.innerHTML = rangee('Clé publique', `<code class="sv-pub-inline">${h(k.pub)}</code>`, `<button class="btn xs" type="button" data-svk-copier="la clé publique">${ico('copy', 'xs')}Copier</button>`, 'haut')
            + rangee('Empreinte', `<span class="mono">${h(k.fp)}</span>`, copier('l\'empreinte'))
            + rangee('Clé privée', `<span class="sv-scelle">${ico('lock', 'xs')}scellée · ne sort jamais du serveur, ni vers ton navigateur ni vers Mika</span>`)
            + rangee('Phrase de passe', '<span class="muted small">aucune : la clé ne quitte pas le serveur</span>')
            + rangee('Origine', `<span class="small">${h(k.origine)}</span>`)
            + rangee('Machines', machinesDe(x));
        }
        const mika = pane.querySelector('.cf-mika');
        if (mika) mika.insertAdjacentHTML('beforeend', '<p class="small muted">Le bastion s\'en sert pour se connecter, selon le niveau de Mika sur chaque machine (Serveurs › une machine › Accès). Ce réglage-ci ne vaut que pour une référence ⟦coffre:…⟧ qu\'elle écrirait dans une commande.</p>');
      };
      const monte0 = CF.monte;
      CF.monte = (sec) => { monte0(sec); M.on(sec, '[data-svk-copier]', 'click', (e, b) => M.toast(`Copié : ${b.dataset.svkCopier}`, { ico: 'copy' })); };
      CF.notes = (ctx) => {
        const n = notes0 ? notes0(ctx) : [];
        return (ctx.item || '').includes('serveurs') || (ctx.item || '').split('/')[1] && E.find((y) => y.id === (ctx.item || '').split('/')[1] && y.cat === 'serveurs') ? [
          { groupe: 'Serveurs dans le Coffre (proposé le 2026-12-02)', statut: 'decide', titre: 'La sorte « Clé SSH »', texte: 'la clé privée et sa phrase de passe scellées, la clé publique et son empreinte lisibles ; générée par le bastion (Ed25519)', src: 'output/bastion/CONCEPTION.md' },
          { statut: 'decide', titre: 'Qui s\'en sert', texte: 'les machines et leurs comptes ; chaque connexion et chaque injection s\'inscrit à l\'historique de l\'entrée' },
          { groupe: 'Choisi pour la maquette, à valider', statut: 'À trancher', titre: 'Une catégorie « Serveurs »', texte: 'proposée d\'office, Mika « Sur ton accord » ; « réservé aux personnes » rend l\'entrée Invisible pour elle' },
          { statut: 'À trancher', titre: 'Nouvelle entrée', texte: 'la sorte « Clé SSH » ne se crée pas à la main ici : on la génère (Serveurs, Paramètres › Serveurs) ou on l\'importe' },
          ...n] : n;
      };
    }
  }

  /* ── Paramètres › Serveurs ───────────────────────────────────────── */
  if (P) {
    const at = P.onglets.findIndex((o) => o.id === 'mcp');
    if (!P.onglets.some((o) => o.id === 'serveurs')) P.onglets.splice(at + 1, 0, { id: 'serveurs', titre: 'Serveurs' });
    const sous = { actif: Q.get('sous') || 'cles' };
    const row = (nom, aide, valeur, cls) => `<div class="set-row${cls ? ' ' + cls : ''}"><div class="set-label"><b>${nom}</b>${aide ? `<p>${aide}</p>` : ''}</div><div class="set-value">${valeur}</div></div>`;
    const section = (titre, corps, id, aside) => `<section class="set-sec" data-svsous="${id}"><div class="set-sec-head"><h2>${titre}</h2>${aside ? `<div class="ph-actions">${aside}</div>` : ''}</div>${corps}</section>`;

    function cles() {
      return `<div class="sv-keys">${S.KEYS.map((k) => `<div class="sv-key-row"><span class="cf-av" style="--c:var(--cf-ardoise)">${ico('terminal', 'sm')}</span>
        <div class="sv-key-main"><div class="row wrap"><b>${h(k.nom)}</b><span class="tag">${h(k.type)}</span>${k.id === 'nas-mika' ? '<span class="tag mika">le compte de Mika</span>' : ''}</div>
          <span class="mono small text-2 sv-key-fp">${h(k.fp)}</span><small class="muted">${h(k.origine)}</small></div>
        <div class="sv-key-use">${k.sert.map(([m, c]) => `<a class="sv-key-m" href="#serveurs/machines/${m}/acces">${ico('server', 'xs')}<b>${h(m)}</b><span class="muted">${h(c)}</span></a>`).join('')}</div>
        <div class="sv-key-act"><button class="btn xs" type="button" data-svp-copier="la clé publique de « ${h(k.nom)} »">${ico('copy', 'xs')}Clé publique</button><a class="btn xs ghost" href="#coffre/cat-serveurs/${k.id}">${ico('key', 'xs')}Coffre</a></div></div>`).join('')}</div>
        <p class="small muted sv-p">${ico('lock', 'xs')}La clé privée est générée sur le serveur et scellée dans ton coffre ; elle n'en sort jamais. Une clé importée y est rangée de même, puis s'efface de ton navigateur.</p>`;
    }
    function sensibles() {
      const plus = S.MACHINES.filter((m) => m.proprio === 'adrien' && m.sensibles.plus.length);
      return `<div class="set-grid two">${row('Toujours sur ton accord', 'Une commande qui en contient un passe par ta carte, même quand Mika est « Seule » sur la machine, et même pendant 30 min accordées. C\'est un filet, pas une garantie : la vraie limite est le compte que tu lui donnes.',
        `<div class="sv-sens-l">${S.SENSITIVE.map(([c, d]) => `<span class="sv-sens-c" title="${h(d)}"><code>${h(c)}</code><small>${h(d)}</small><button type="button" data-svp-retirer title="Retirer">${ico('x', 'xs')}</button></span>`).join('')}</div>
        <div class="sv-sens-add"><input class="mono" placeholder="un motif : chown -R, :(){ :|:& };:, DROP TABLE…"><button class="btn sm" type="button" data-svp-ajouter>${ico('plus', 'sm')}Ajouter</button></div>`)}
        ${row('Ajoutées par machine', 'Elles s\'ajoutent à la liste pour une machine seulement, dans sa fiche › Accès.',
          `<div class="sv-sens-m">${plus.map((m) => `<div><a href="#serveurs/machines/${m.cle}/acces">${ico('server', 'xs')}${h(m.nom)}</a>${m.sensibles.plus.map(([c, d]) => `<span class="sv-sens-c ici" title="${h(d)}"><code>${h(c)}</code><small>${h(d)}</small></span>`).join('')}</div>`).join('')}</div>`)}</div>`;
    }
    function garde() {
      const sel = (opts, v) => `<select>${opts.map((o) => `<option${o === v ? ' selected' : ''}>${h(o)}</option>`).join('')}</select>`;
      return `<div class="set-grid two">${row('Sessions et commandes', 'Qui, quelle machine, quel compte, par où, d\'où, quand ; chaque commande, son code et sa sortie masquée.', sel(['3 mois', '6 mois', '1 an', '2 ans'], '1 an'))}
        ${row('Écrans enregistrés', 'Ce qu\'a affiché un terminal, pour le relire dans le lecteur. Le plus lourd : il se garde moins longtemps.', sel(['30 jours', '90 jours', '6 mois', '1 an'], '90 jours'))}
        ${row('Ce qui ne s\'enregistre jamais', '', '<ul class="sv-jamais"><li>tes frappes : un mot de passe tapé à la main n\'y est pas ;</li><li>la valeur d\'une injection : seulement le nom de l\'entrée ;</li><li>un secret dans une sortie : le masque le remplace par ⟦masqué⟧.</li></ul>')}
        ${row('Où c\'est gardé', 'Sur ce serveur, avec ses sauvegardes. Quand une personne est oubliée, ses machines et leurs sessions s\'effacent.', '<span class="small text-2">Aujourd\'hui : 214 sessions · 38 écrans · 41 Mo</span>')}</div>`;
    }
    function page() {
      const tab = (k, l) => `<button type="button" data-svsousv="${k}" aria-pressed="${k === sous.actif}">${h(l)}</button>`;
      return `<div class="set-page sv-set">
        <p class="lede">Ce qui vaut pour toutes tes machines. Chaque machine se règle dans sa fiche (Serveurs › une machine › Accès) : ses comptes, ses routes, ses partages, ce que Mika peut y faire.</p>
        <nav class="sub-seg" data-svsouspage>${tab('cles', `Clés SSH (${S.KEYS.length})`)}${tab('sensibles', 'Commandes sensibles')}${tab('garde', 'Garde')}</nav>
        ${section('Clés SSH', cles(), 'cles', `<button class="btn sm" type="button" data-svp-importer>${ico('upload', 'sm')}Importer</button><button class="btn sm primary" type="button" data-sv-generer>${ico('plus', 'sm')}Générer une clé SSH</button>`)}
        ${section('Commandes sensibles', sensibles(), 'sensibles')}
        ${section('Ce que le bastion garde', garde(), 'garde')}
        <p class="small muted sv-p">Plus tard : les relais (« Mika relaie »), une app installée sur un poste pour ouvrir un réseau au serveur.</p></div>`;
    }
    function montrer(root) {
      root.querySelectorAll('[data-svsous]').forEach((x) => { x.hidden = x.dataset.svsous !== sous.actif; });
      root.querySelectorAll('[data-svsousv]').forEach((x) => x.setAttribute('aria-pressed', x.dataset.svsousv === sous.actif));
    }

    const rendu0 = P.rendu, actions0 = P.actions, notes0 = P.notes, recherche0 = P.recherche, monte0 = P.monte;
    P.rendu = (body, ctx) => {
      if (ctx.onglet !== 'serveurs') { rendu0(body, ctx); return; }
      body.innerHTML = `<div class="fill-scroll"><div class="page-pad">${page()}</div></div>`;
      montrer(body);
    };
    P.actions = (ctx) => (ctx.onglet !== 'serveurs' ? actions0(ctx) : `<a class="btn" href="#serveurs/machines">${ico('server', 'sm')}<span class="lbl">Les machines</span></a>`);
    P.monte = (sec) => {
      monte0(sec);
      M.on(sec, '[data-svsousv]', 'click', (e, b) => { sous.actif = b.dataset.svsousv; montrer(sec); });
      M.on(sec, '[data-sv-generer]', 'click', () => UI.genererCle());
      M.on(sec, '[data-svp-copier]', 'click', (e, b) => M.toast(`Copié : ${b.dataset.svpCopier}`, { ico: 'copy' }));
      M.on(sec, '[data-svp-importer]', 'click', () => M.toast('Maquette : coller une clé privée, rangée dans ton coffre puis effacée de la page.', { ico: 'upload' }));
      M.on(sec, '[data-svp-retirer]', 'click', () => M.toast('Maquette : retirée de la liste par défaut ; une machine peut la garder.', { ico: 'x' }));
      M.on(sec, '[data-svp-ajouter]', 'click', () => M.toast('Maquette : un motif de plus, pour toutes tes machines.', { ico: 'plus' }));
    };
    P.recherche = () => [...recherche0(), { groupe: 'Paramètres', titre: 'Serveurs', sous: 'clés SSH, commandes sensibles, garde', ico: 'server', route: '#parametres/serveurs' }];
    P.notes = (ctx) => (ctx.onglet !== 'serveurs' ? notes0(ctx) : [
      { groupe: 'Paramètres › Serveurs (proposé le 2026-12-02)', statut: 'decide', titre: 'Les clés SSH', texte: 'générées par le bastion (Ed25519) et rangées dans le coffre ; la clé publique à copier', src: 'output/bastion/CONCEPTION.md' },
      { statut: 'decide', titre: 'Les commandes sensibles par défaut', texte: 'toujours sur accord, même « Seule » ; une machine en ajoute ou en retire' },
      { statut: 'decide', titre: 'La garde', texte: 'sessions et commandes un an, écrans 90 jours ; pas les frappes' },
      { statut: 'manque', titre: 'Tout', texte: 'la base bastion, son nettoyage, ses réglages par personne' },
      { groupe: 'Choisi pour la maquette, à valider', statut: 'À trancher', titre: 'La garde réglable par personne', texte: 'ou seulement par l\'opérateur, dans la console' },
    ]);
  }
})();
