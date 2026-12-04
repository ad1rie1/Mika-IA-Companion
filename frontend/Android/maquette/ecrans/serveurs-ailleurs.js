/* Serveurs ailleurs (proposé le 2026-12-02, pas encore validé) : serveurs-ailleurs.js du web sur le téléphone, posé
   par-dessus les écrans validés (et par-dessus le Coffre, proposé) sans les retoucher.
   - Le chat (#chat/serveurs[/accorde|trente|refuse|coupee]) : ta question de 13:04 (« le site rame »), ses deux commandes
     sur le VPS, accordées chacune sur sa carte, sa réponse de 13:07 et la procédure qu'elle propose ; son rebond de 14:11
     sur ta session, et au-dessus du champ la carte d'accord de 14:12 (la même que dans le terminal).
     #chat/serveurs/sensible : la scène d'hier à 17:02, la carte d'une commande sensible, qui n'offre que Refuser ou
     Accorder (ADR 0333 ; le web montrait la carte ordinaire, corrigé ici).
   - Le Coffre : la catégorie « Serveurs » (créée d'office, Mika « Sur ton accord », les entrées root Invisibles) et la
     sorte « Clé SSH » : la clé publique et son empreinte, la clé privée scellée, générer ou importer (ADR 0332).
   - Paramètres › Serveurs (#parametres/serveurs[/sensibles]) : les clés SSH, les commandes sensibles par défaut, ce que
     le bastion garde (ADR 0334). */
(function () {
  const { h, ico } = A;
  const S = window.SERVEURS, UI = A.serveurs, K = A.coffre;
  const C0 = A.vue && A.vue('chat'), CF0 = A.vue && A.vue('coffre'), P0 = A.vue && A.vue('parametres');
  if (!S || !UI || !C0 || !P0) return;
  const { ST, machine } = UI;
  const S2 = { sensible: null };

  // ── Le chat ───────────────────────────────────────────────────────────
  const moi = (t, txt) => `<div class="msg me"><div class="bubble">${h(txt)}</div><div class="meta">${h(t)} ${ico('checks')}</div></div>`;
  const elle = (t, bulles, extra) => {
    const e = extra || {};
    return `<div class="msg her">${e.note || ''}${bulles.map((b) => `<div class="bubble">${h(b)}</div>`).join('')}${e.carte || ''}<div class="row"><span class="meta">${h(t)}</span></div></div>`;
  };
  const note = (go, icone, txt) => `<button class="msg-note" type="button" data-go="${go}">${ico(icone)}${h(txt)}</button>`;
  const lienM = (go, icone, titre, sous) => `<button class="msg-link" type="button" data-go="${go}">${ico(icone)}<span class="grow"><b>${h(titre)}</b><small>${h(sous)}</small></span>${ico('chev-right', 'sm')}</button>`;
  const fait = (icone, txt, go) => `<button class="cfc-fait sv-fait${icone === 'x' ? ' non' : ''}" type="button" data-go="${go}">${ico(icone, 'xs')}<span>${txt}</span></button>`;
  const RM = 'rm -rf /var/lib/containers/storage/overlay/l';

  function hier(sensible) {
    const debut = `<div class="day">Hier · mardi 1er décembre</div>
      ${moi('16:58', 'y a un dossier overlay qui grossit sur le vps, tu peux faire le ménage ?')}
      ${elle('17:02', ['je regarde. c\'est un dossier de liens de podman, je peux le vider'], { note: note('#serveurs/session/vps-hier-1702', 'server', 'Mika a voulu lancer une commande sur vps') })}`;
    if (sensible && !S2.sensible) return debut;
    if (sensible && S2.sensible === 'accorde') return `${debut}${fait('check', `Accordé à 17:03 : <code>${h(RM)}</code> est parti sur vps, une fois`, '#serveurs/machine/vps')}`;
    return `${debut}${fait('x', `Refusé à 17:04 : <code>${h(RM)}</code> n'est pas parti (commande sensible)`, '#serveurs/session/vps-hier-1702')}
      ${elle('17:04', ['d\'accord, je n\'y touche pas. à la main, c\'est risqué : podman a ses propres commandes pour ça'])}`;
  }
  function fil() {
    const a = ST.accord;
    return `${hier(false)}
      <div class="day">Aujourd'hui · mercredi 2 décembre</div>
      ${moi('13:04', 'Le site rame, tu peux regarder le VPS ?')}
      ${fait('check', 'Accordé à 13:05 : <code>df -h /</code> est parti sur vps, par le serveur, compte deploy', '#serveurs/session/vps-1305')}
      ${fait('check', 'Accordé à 13:06 : <code>podman system df</code> est parti sur vps, par le serveur, compte deploy', '#serveurs/session/vps-1305')}
      ${elle('13:07', ['Le disque du VPS est à 92 %. Ce sont surtout de vieilles images Podman : je peux les purger, ça libérerait environ 6,8 Go. Tu veux que je le fasse ?'], {
        note: note('#serveurs/session/vps-1305', 'server', 'Mika a regardé vps · df -h /, podman system df'),
        carte: lienM('#serveurs/machine/vps/procedures/purger', 'list-check', 'Procédure proposée · Purger les vieilles images Podman', 'vps · à valider · environ 6,8 Go') })}
      ${moi('14:09', 'vas-y. j\'ai un terminal ouvert dessus, passe par là')}
      ${elle('14:11', ['je suis passée par ton terminal, sur mon canal à moi : je ne tape rien dans le tien', 'toujours 92 %. 41 images, 7 servent : les 34 autres ont plus de 30 jours, ça fait 6,8 Go. la carte est en bas, et dans ton terminal'], {
        note: note('#serveurs/terminal/vps/mika', 'terminal', 'Mika a rebondi sur ta session sur vps · df -h /, podman system df') })}
      ${ST.coupee ? elle('14:20', ['tu m\'as coupée de ta session, j\'ai retiré ma commande. dis-moi si tu veux que je repasse'])
        : a === 'accorde' ? elle('14:21', ['c\'est fait : 34 images en moins, environ 6,8 Go de libérés', 'dis-moi si le site rame encore'], { carte: lienM('#serveurs/terminal/vps/mika', 'terminal', 'vps · son canal sur ta session', 'podman image prune · code 0 · 38 s') })
          : a === 'trente' ? elle('14:21', ['c\'est fait : 34 images en moins, le disque est à 83 %', 'j\'ai encore la main sur vps jusqu\'à 14:50, je ne m\'en sers que si tu me demandes autre chose'], { carte: lienM('#serveurs/terminal/vps/mika', 'terminal', 'vps · son canal sur ta session', 'podman image prune, df -h / · code 0') })
            : a === 'refuse' ? elle('14:20', ['d\'accord, je laisse comme ça. il reste 6,4 Go de libre : redis-moi si le site rame']) : ''}`;
  }
  /* La carte d'une commande sensible : Accorder ou Refuser, rien d'autre. */
  function carteSensible() {
    if (S2.sensible) {
      return `<button class="tray-fold" type="button" data-go="#serveurs/session/vps-hier-1702">${ico(S2.sensible === 'refuse' ? 'x' : 'check', 'sm')}<span class="grow ellipsis">${S2.sensible === 'refuse' ? '<b>Refusé à 17:04</b> · rien n\'est parti' : '<b>Accordé à 17:03</b> · cette commande seule'}</span>${ico('chev-right', 'sm')}</button>`;
    }
    return `<div class="approval sv-ap sens" data-foldroot>
      <div class="ap-h">${ico('alert')}<span class="grow"><b>Mika voudrait lancer, sur vps</b><small>depuis le chat · par le serveur · compte deploy · <span class="sv-exp">expire dans 1 h 58</span></small></span></div>
      <pre class="sv-ap-cmd">${h(RM)}</pre>
      <p class="sv-sens-why">${ico('shield', 'xs')}<span><b>Commande sensible</b> (<code>rm -rf</code>) : elle passe toujours par toi, une à une. Pas de « 30 min » pour elle, même quand Mika est « Seule » sur la machine.</span></p>
      <button class="sv-ap-plus" type="button" data-fold=".sv-ap-raw"><svg class="ico xs"><use class="fold-ico" href="#i-chev-down"/></svg>Ce que ça fait · elle en gardera : un résumé</button>
      <div class="sv-ap-raw" hidden><p>Elle effacerait le dossier des liens courts de Podman (<code>overlay/l</code>), sans retour. Seuls ces boutons décident : un « oui » tapé dans la conversation ne vaut pas accord.</p></div>
      <div class="sv-ap-btns deux"><button class="btn text sm" type="button" data-svs="refuse">Refuser</button><button class="btn filled sm" type="button" data-svs="accorde">${ico('check')}Accorder</button></div></div>`;
  }
  function plateau(sensible) {
    if (sensible) return `<div class="tray sv-tray">${carteSensible()}</div>`;
    const issue = UI.issueAccord();
    if (issue) return `<div class="tray sv-tray"><button class="tray-fold" type="button" data-go="#serveurs/terminal/vps/mika">${ico(issue[0], 'sm')}<span class="grow ellipsis">${issue[1]}</span>${ico('chev-right', 'sm')}</button></div>`;
    return `<div class="tray sv-tray">${UI.carteAccord('chat')}</div>`;
  }
  function poser(root, sensible) {
    const thread = root.querySelector('.thread'), tray = root.querySelector('.tray');
    if (!thread) return;
    root.classList.add('cf-chat', 'sv-chat');
    thread.innerHTML = `<div class="spacer"></div>${sensible ? hier(true) : fil()}`;
    if (tray) tray.outerHTML = plateau(sensible);
    else thread.insertAdjacentHTML('afterend', plateau(sensible));
    thread.scrollTop = thread.scrollHeight;
  }

  A.ecran('chat', (args) => {
    if (args[0] !== 'serveurs') return C0(args);
    UI.lireEtats(args);
    const sensible = args[1] === 'sensible';
    const v = C0([]);
    const after0 = v.after;
    return { ...v,
      after(root) { if (after0) after0(root); poser(root, sensible); },
      notes: sensible ? {
        titre: 'Chat · Serveurs, une commande sensible (proposé)',
        reprend: [
          'Hier à 17:02 : Mika voudrait vider un dossier de Podman avec <code>rm -rf</code>. C\'est une commande sensible : sa carte n\'offre que <b>Refuser</b> ou <b>Accorder</b>, pour cette commande seule, et le dit (ADR 0333). Pas de « Accorder 30 min ».',
          'Une ligne ambre dit pourquoi ; « Ce que ça fait » déplie le détail. Dans le monde commun, tu as refusé à 17:04 : Refuser rejoue la suite.',
          'Le web montrait ici la carte ordinaire, avec « Accorder 30 min » : corrigé, les ADR font foi.'],
        trancher: ['Une carte sensible à part (icône d\'alerte, ligne ambre, deux boutons), ou la carte ordinaire sans son bouton du milieu ?'],
      } : {
        titre: `Chat · Serveurs${ST.coupee ? ', Mika coupée' : ST.accord !== 'attente' ? `, ${{ accorde: 'accordé', trente: 'accordé 30 min', refuse: 'refusé' }[ST.accord]}` : ''} (proposé)`,
        reprend: [
          '13:04, tu lui demandes de regarder le VPS ; ses deux commandes partent chacune sur sa carte (accordées à 13:05 et 13:06, repliées en une ligne qui mène à la session) ; 13:07, sa réponse, et la procédure qu\'elle propose (le lien mène à sa page).',
          '14:09, « passe par là » : à 14:11 elle a rebondi sur ton terminal, sur son canal à elle. Sa note rose mène au terminal, panneau « Mika » ouvert.',
          'Au-dessus du champ, la <b>carte d\'accord de 14:12</b>, la même que dans le terminal : y répondre à un endroit suffit. Refuser · Accorder 30 min · <b>Accorder</b> ; trois boutons ne tiennent pas sur une ligne, le geste principal passe dessous (comme le Coffre). « Accorder 30 min » ne couvre jamais une commande sensible, et la carte le dit.',
          'Une fois décidée, la carte se replie en une ligne, et Mika répond (états <code>/accorde</code>, <code>/trente</code>, <code>/refuse</code>, <code>/coupee</code>). Le web lui faisait dire « 83 % » après un simple accord : sans les 30 min, elle n\'a pas relancé <code>df</code>, elle ne le sait donc pas ; corrigé.',
          'Hier, la commande sensible refusée à 17:04 (<code>#chat/serveurs/sensible</code> : sa carte).'],
        trancher: ['La carte dépliée au-dessus du champ (ici, elle expire dans 1 h 52), ou repliée sur une ligne comme les autres accords du chat ?'],
      } };
  });
  document.addEventListener('click', (e) => {
    const x = e.target.closest('[data-svs]');
    if (!x) return;
    S2.sensible = x.dataset.svs;
    A.render();
    A.snack(S2.sensible === 'refuse' ? 'Refusé : rien n\'est parti' : 'Maquette : accordé, pour cette commande seule (dans le monde commun, tu as refusé)');
  });

  // ── Le Coffre : la catégorie « Serveurs » et la sorte « Clé SSH » ─────
  if (K && CF0) {
    if (!K.CATS.some((c) => c.id === 'serveurs')) K.CATS.push({ id: 'serveurs', nom: 'Serveurs', ico: 'server', couleur: 'ardoise', mika: 'accord' });
    const sert = (paires) => paires.map(([mk, compte]) => {
      const m = machine(mk);
      return ['serveur', `${m.nom} · ${m.cle}`, `compte ${compte}${m.routes[0][0] === 'rebond' ? ` · par rebond via ${m.routes[0][1]}` : ' · par le serveur'}`];
    });
    const HISTO = {
      'nas-mika': [['Aujourd\'hui 03:00', 'mika', 'usage', 'Connexion à nas : procédure « Mises à jour »', 'par le serveur · compte mika', 'ok'], ['12 nov. 10:31', 'moi', 'changement', 'Générée par le bastion (Ed25519)', 'Serveurs › Générer une clé SSH', '']],
      'nas-adrien': [['Hier 20:12', 'moi', 'usage', 'Connexion à nas', 'terminal · compte adrien', 'ok'], ['12 nov. 10:24', 'moi', 'changement', 'Importée', 'Serveurs › Importer une clé SSH', '']],
      'nas-lea': [['Aujourd\'hui 13:50', 'lea', 'usage', 'Connexion à nas par Léa (partage)', 'terminal · compte lea', 'ok'], ['14 nov. 19:02', 'moi', 'changement', 'Générée par le bastion (Ed25519)', 'pour le partage à Léa', '']],
      'vps-deploy': [['Aujourd\'hui 14:11', 'mika', 'usage', 'Rebond sur ta session sur vps', 'son canal · compte deploy', 'ok'], ['Aujourd\'hui 14:02', 'moi', 'usage', 'Connexion à vps', 'terminal · compte deploy', 'ok'], ['Aujourd\'hui 13:05', 'mika', 'usage', 'Connexion à vps, depuis le chat', 'par le serveur · à ta demande', 'ok'], ['Hier 18:20', 'mika', 'usage', 'Rebond vers build', 'mode pro, à ta demande', 'ok']],
      'build-ci': [['Hier 18:20', 'mika', 'usage', 'Connexion à build', 'mode pro · par rebond via vps', 'ok'], ['20 nov. 21:40', 'moi', 'changement', 'Générée par le bastion (Ed25519)', 'Serveurs › Générer une clé SSH', '']],
      'vps-sudo': [['Aujourd\'hui 14:03', 'moi', 'usage', 'Injectée dans ta session sur vps', 'terminal · sudo journalctl', 'ok'], ['Hier 22:42', 'moi', 'usage', 'Injectée dans ta session sur vps', 'terminal · sudo systemctl restart forgejo', 'ok'], ['28 nov. 21:10', 'moi', 'usage', 'Injectée dans ta session sur vps', 'terminal · sudo apt update', 'ok']],
    };
    const ajout = [
      ...S.KEYS.map((k) => ({ id: k.id, sorte: 'ssh', nom: k.nom, cat: 'serveurs', login: `${k.type} · ${k.pub.split(' ').pop()}`, mdp: 'scellee-' + k.id, force: 'forte', sites: [],
        mika: k.id === 'nas-mika' ? 'seule' : 'accord', ssh: k, sert: sert(k.sert), histo: HISTO[k.id] || [], change: k.origine, cree: k.origine.replace(/^.* le /, ''), modifie: k.origine.replace(/^.* le /, '') })),
      { id: 'vps-sudo', sorte: 'login', nom: 'VPS · sudo deploy', cat: 'serveurs', login: 'deploy', mdp: 'Hv7#qL2r!Wd9xK4m', force: 'forte', change: 'le 14 nov.', sites: [], mika: 'accord',
        sert: [['serveur', 'VPS du site et des jeux · vps', 'sudo du compte deploy · injecté par toi, ou par une référence de Mika sur accord']], histo: HISTO['vps-sudo'], cree: '14 nov. 2026', modifie: '14 nov. 2026' },
      { id: 'nas-root', sorte: 'login', nom: 'NAS · root', cat: 'serveurs', login: 'root', mdp: 'Tz4!pQ8w#Rn2vL6c', force: 'forte', change: 'le 12 nov.', sites: [], mika: 'invisible',
        sert: [['serveur', 'NAS de la maison · nas', 'compte root · réservé aux personnes']], histo: [], cree: '12 nov. 2026', modifie: '12 nov. 2026' },
      { id: 'vps-root', sorte: 'login', nom: 'VPS · root', cat: 'serveurs', login: 'root', mdp: 'Gc3#kW9t!Hy5bN1z', force: 'forte', change: 'le 14 nov.', sites: [], mika: 'invisible',
        sert: [['serveur', 'VPS du site et des jeux · vps', 'compte root · réservé aux personnes']], histo: [], cree: '14 nov. 2026', modifie: '14 nov. 2026' },
      { id: 'pi-pi', sorte: 'login', nom: 'Pi · pi', cat: 'serveurs', login: 'pi', mdp: 'Domo!2026-zigbee', force: 'moyenne', change: 'hier', sites: [], mika: 'connait',
        sert: [['serveur', 'Raspberry de la domotique · pi', 'compte pi · jamais servi (clé d\'hôte à confirmer)']], histo: [], cree: '1er déc. 2026', modifie: '1er déc. 2026' },
    ];
    ajout.forEach((x) => { if (!K.E.some((y) => y.id === x.id)) K.E.push(x); });
    const estSsh = (id) => (K.trouver(id) || {}).sorte === 'ssh';

    const rangee = (lab, val, act, cls) => `<div class="cf-r${cls ? ' ' + cls : ''}"><span class="cf-r-t"><small>${h(lab)}</small>${val}</span>${act ? `<span class="cf-r-a">${act}</span>` : ''}</div>`;
    const copier = (quoi) => A.act('copy', `Copier ${quoi}`, `data-snack="Copié : ${h(quoi)}"`);
    const machinesDe = (x) => `<span class="cf-sites">${x.sert.map(([, nom]) => { const k = nom.split(' · ').pop(); return `<button class="cf-site" type="button" data-go="#serveurs/machine/${h(k)}">${ico('server', 'xxs')}${h(nom)}</button>`; }).join('')}</span>`;
    /* Les lignes de la liste : une clé SSH porte un terminal, pas des initiales. */
    function lignes(root) {
      root.querySelectorAll('.cf-li[data-go]').forEach((li) => {
        const id = li.dataset.go.split('/').pop();
        if (!estSsh(id)) return;
        const a = li.querySelector('.cf-av');
        if (a) a.innerHTML = ico('terminal', 'sm');
      });
    }
    // Pour une entrée de Serveurs, le niveau du coffre ne règle que les références qu'elle écrit dans une commande (ADR 0332).
    const REF = {
      invisible: 'Elle ignore que cette entrée existe : une référence à elle dans une commande serait refusée.',
      connait: 'Elle voit le nom et l\'identifiant, sans pouvoir faire injecter le secret dans une commande.',
      accord: 'Elle peut faire injecter le secret dans une commande, après ton accord, à chaque fois.',
      seule: 'Elle peut faire injecter le secret dans une commande sans demander.',
    };
    function fiche(root, x, onglet) {
      const sub = root.querySelector('.top .t-title small');
      if (sub) sub.textContent = `Serveurs · ${x.sorte === 'ssh' ? 'Clé SSH' : 'Identifiant'}`;
      const head = root.querySelector('.top .cf-av');
      if (head && x.sorte === 'ssh') head.innerHTML = ico('terminal', 'sm');
      if (onglet === 'partages') {
        const t = [...root.querySelectorAll('.set-h')].find((n) => n.textContent.startsWith('Apps et services'));
        if (t) t.textContent = 'Machines qui s\'en servent';
        return;
      }
      if (onglet === 'historique') return;
      const rows = root.querySelector('.cf-rows');
      if (!rows) return;
      if (x.sorte === 'ssh') {
        const k = x.ssh;
        rows.innerHTML = rangee('Clé publique', `<code class="sv-pub-l">${h(k.pub)}</code>`, copier('la clé publique'), 'haut')
          + rangee('Empreinte', `<span class="cf-v mono sv-fp-v">${h(k.fp)}</span>`, copier('l\'empreinte'), 'haut')
          + rangee('Clé privée', `<span class="sv-scelle">${ico('lock', 'xxs')}scellée · ne sort jamais du serveur, ni vers ce téléphone ni vers Mika</span>`)
          + rangee('Phrase de passe', '<span class="cf-v muted">aucune : la clé ne quitte pas le serveur</span>')
          + rangee('Origine', `<span class="cf-v">${h(k.origine)}</span>`)
          + rangee('Machines', machinesDe(x));
      } else {
        [...rows.querySelectorAll('.cf-r')].forEach((r) => { if ((r.querySelector('.cf-r-t > small') || {}).textContent === 'Sites où il peut partir') r.remove(); });
        rows.insertAdjacentHTML('beforeend', rangee('Machines', machinesDe(x)));
      }
      const mika = root.querySelector('.cf-mika');
      const ex = mika && mika.querySelector('.cf-explique');
      if (ex && REF[x.mika]) ex.textContent = REF[x.mika];
      if (mika) mika.insertAdjacentHTML('beforeend', `<p class="muted">${x.mika === 'invisible' && x.login === 'root' ? 'Un compte root reste Invisible pour Mika : il est « réservé aux personnes » sur sa machine. ' : ''}Le bastion s'en sert pour se connecter, selon le niveau de Mika sur chaque machine (Serveurs › une machine › Accès). Ce réglage-ci ne vaut que pour une référence ⟦coffre:…⟧ qu'elle écrirait dans une commande (ADR 0332).</p>`);
    }
    A.ecran('coffre', (args) => {
      const v = CF0(args);
      if (!v || ['nouvelle', 'modifier', 'categorie', 'importer', 'generer'].includes(args[0])) return v;
      const after0 = v.after;
      const x = args[1] && K.trouver(args[1]);
      if (x && x.cat === 'serveurs') {
        const onglet = ['partages', 'historique'].includes(args[2]) ? args[2] : 'fiche';
        return { ...v, after(root) { if (after0) after0(root); fiche(root, x, onglet); },
          notes: { titre: `Coffre · Serveurs · ${h(x.nom)} (proposé le 2026-12-02)`,
            reprend: x.sorte === 'ssh' ? [
              'La sorte <b>Clé SSH</b> (ADR 0332) : la clé publique en entier et son empreinte, chacune avec Copier ; la clé privée scellée, qui ne sort jamais du serveur ; sa phrase de passe ; d\'où elle vient (générée par le bastion, ou importée) ; les machines qui s\'en servent, qui s\'ouvrent.',
              'Ni Révéler ni Copier sur la clé privée : personne ne la voit, pas même toi. Une clé ne se tape pas : elle se génère ou s\'importe.',
              '« Pour Mika » ne règle que les références ⟦coffre:…⟧ qu\'elle écrirait dans une commande ; la connexion suit son niveau sur la machine. Partages : les machines et leurs comptes. Historique : chaque connexion, chaque rebond.']
              : ['Un mot de passe de la catégorie « Serveurs » : sudo, root, un compte sans clé. Ses sites deviennent les machines qui s\'en servent.',
                x.login === 'root' ? 'Un compte root est Invisible pour Mika d\'office (ADR 0332) : il est réservé aux personnes.' : 'L\'historique dit chaque injection, par toi dans un terminal ou par une référence de Mika sur accord : le nom de l\'entrée, jamais sa valeur.'],
            trancher: x.sorte === 'ssh' ? ['La clé publique en entier sur trois lignes (ici), ou coupée en « ssh-ed25519 AAAA…EtQa mika@nas » avec Copier ?'] : [] } };
      }
      return { ...v, after(root) {
        if (after0) after0(root);
        lignes(root);
        if (args[0] === 'cat-serveurs') {
          const strip = root.querySelector('.cf-strip');
          if (strip && !root.querySelector('.sv-cf-cle')) {
            strip.insertAdjacentHTML('afterend', `<div class="sv-cf-cle"><button class="btn tonal sm" type="button" data-sheet="sv-generer">${ico('key')}Générer une clé SSH</button><button class="btn text sm" type="button" data-sheet="sv-importer">${ico('upload')}Importer</button></div>
              <p class="note sv-cf-note">Créée d'office avec Serveurs : Mika « Sur ton accord » par défaut, les comptes root Invisibles pour elle.</p>`);
          }
        }
      }, notes: args[0] === 'cat-serveurs' ? { titre: 'Coffre · Serveurs (proposé le 2026-12-02)',
        reprend: ['La catégorie « Serveurs », créée d\'office avec la rubrique (ADR 0332) : Mika « Sur ton accord », les entrées root Invisibles pour elle (l\'œil barré au bout de leur ligne).',
          'Les clés SSH portent un terminal ; les mots de passe (sudo, root, le pi) leurs initiales. Sous le bandeau : <b>Générer une clé SSH</b> et Importer, puisqu\'une clé ne se tape pas.',
          'Une machine renvoie à ces entrées ; qui a un partage de la machine s\'y connecte sans les voir.'],
        trancher: ['Générer et Importer sous le bandeau de la catégorie (ici), ou seulement dans ⋮ du Coffre et dans Serveurs ?'] } : v.notes };
    });
    document.addEventListener('input', (e) => { if (e.target.matches('[data-cf-q]')) { const r = document.querySelector('#app .scr'); if (r) lignes(r); } });
    const M0 = A.menus['cf-liste'];
    if (M0) A.menus['cf-liste'] = (b) => [...M0(b), '-', { ico: 'terminal', l: 'Générer une clé SSH', sheet: 'sv-generer' }, { ico: 'upload', l: 'Importer une clé SSH', sheet: 'sv-importer' }];
  }

  // ── Paramètres › Serveurs ─────────────────────────────────────────────
  const row = (b, s, val) => `<div class="set-row"><span class="txt"><b>${b}</b>${s ? `<small>${s}</small>` : ''}</span>${val || ''}</div>`;
  function pageServeurs() {
    const cles = S.KEYS.map((k) => `<div class="li sv-key"><button class="sv-key-go" type="button" data-go="#coffre/cat-serveurs/${k.id}"><span class="cf-av" style="--c:var(--cf-ardoise)">${ico('terminal', 'sm')}</span>
        <span class="txt"><b>${h(k.nom)}${k.id === 'nas-mika' ? ' <span class="tag mk">le compte de Mika</span>' : ''}</b><small class="mono sv-key-fp">${h(k.fp)}</small><small>${k.sert.map(([m, c]) => `${m} · ${c}`).join(' ; ')}</small></span></button>
        ${A.act('copy', 'Copier la clé publique', `data-snack="Copié : la clé publique de « ${h(k.nom)} »"`)}</div>`).join('');
    const nSens = S.MACHINES.reduce((n, m) => n + m.sensibles.plus.length, 0);
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'parametres', back: '#parametres',
      html: `${A.top({ title: 'Serveurs', sub: 'pour toutes tes machines', small: true, back: true, face: false, actions: [A.act('server', 'Les machines', 'data-go="#serveurs"')] })}
        <div class="body" style="padding-bottom:28px">
          <p class="note" style="padding:4px 28px 0">Chaque machine se règle dans sa fiche (Serveurs › une machine › Accès) : ses comptes, ses routes, ses partages, ce que Mika peut y faire.</p>
          <div class="set-h sv-set-h">Clés SSH<span class="sv-lh-n">${S.KEYS.length}</span></div>
          <div class="set-group">${cles}</div>
          <div class="sv-cf-cle"><button class="btn tonal sm" type="button" data-sheet="sv-generer">${ico('key')}Générer une clé SSH</button><button class="btn text sm" type="button" data-sheet="sv-importer">${ico('upload')}Importer</button></div>
          <p class="note" style="padding:4px 28px 0">${ico('lock', 'xxs')} La clé privée est générée sur le serveur et scellée dans ton coffre ; elle n'en sort jamais.</p>
          <div class="set-h">Commandes sensibles</div>
          <div class="set-group"><button class="li" type="button" data-go="#parametres/serveurs/sensibles"><span class="lead">${ico('shield')}</span><span class="txt"><b>Toujours sur ton accord</b><small>${S.SENSITIVE.length} par défaut · ${nSens} ajoutées par machine</small></span>${ico('chev-right', 'sm')}</button></div>
          <div class="set-h">Ce que le bastion garde</div>
          <div class="set-group">${row('Sessions et commandes', 'qui, quelle machine, quel compte, par où, d\'où, quand ; chaque commande, son code, sa sortie masquée', '<span class="tag">1 an</span>')}
            ${row('Écrans enregistrés', 'ce qu\'a affiché un terminal, pour le relire', '<span class="tag">90 jours</span>')}
            ${row('Aujourd\'hui', '214 sessions · 38 écrans · 41 Mo, sauvegardés avec le reste')}</div>
          <div class="note box sv-jamais">${ico('eye-off', 'sm')}<div><b>Ce qui ne s'enregistre jamais</b><p>Tes frappes : un mot de passe tapé à la main n'y est pas. La valeur d'une injection : seulement le nom de l'entrée. Un secret dans une sortie : le masque le remplace par ⟦masqué⟧.</p></div></div>
          <p class="note" style="padding:4px 28px 0">Plus tard : « Mika relaie », une app installée sur un poste pour ouvrir son réseau au serveur.</p>
        </div>`,
      notes: { titre: 'Paramètres · Serveurs (proposé)',
        reprend: ['L\'onglet « Serveurs » des Paramètres du web, en page : tes clés SSH (empreinte, machines, Copier la clé publique ; chacune s\'ouvre dans le Coffre), Générer et Importer.',
          'Les commandes sensibles par défaut, dans leur page. Ce que le bastion garde : sessions et commandes un an, écrans 90 jours (ADR 0334), en lecture ; et ce qui ne s\'enregistre jamais.',
          'Une ligne « Serveurs » s\'ajoute à la racine des Paramètres, sous Services MCP.'],
        trancher: ['Les durées de garde en lecture seule (ici : l\'ADR 0334 les fixe), ou réglables par chacun comme le montrait le web ?'] },
    };
  }
  function pageSensibles() {
    const plus = S.MACHINES.filter((m) => m.proprio === 'adrien' && m.sensibles.plus.length);
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'parametres', back: '#parametres/serveurs',
      html: `${A.top({ title: 'Commandes sensibles', sub: 'toujours sur ton accord', small: true, back: true, face: false })}
        <div class="body" style="padding-bottom:28px">
          <div class="note box sv-sens-lede">${ico('shield', 'sm')}<span>Une commande qui en contient une passe par ta carte, Accorder ou Refuser, même quand Mika est « Seule » sur la machine, et même pendant 30 min accordées. C'est un filet, pas une garantie : la vraie limite est le compte que tu lui donnes.</span></div>
          <div class="set-h sv-set-h">Par défaut<span class="sv-lh-n">${S.SENSITIVE.length}</span></div>
          <div class="set-group">${S.SENSITIVE.map(([c, d]) => `<div class="li sv-sens-li"><span class="txt"><b><code>${h(c)}</code></b><small>${h(d)}</small></span>${A.act('x', 'Retirer', 'data-snack="Maquette : retirée de la liste par défaut ; une machine peut la garder"')}</div>`).join('')}</div>
          <div class="sv-sens-add">${'<label class="tf cf-tf"><span>Un motif de plus</span><input class="mono" placeholder="chown -R, DROP TABLE…" autocapitalize="none"></label>'}<button class="btn tonal sm" type="button" data-snack="Maquette : un motif de plus, pour toutes tes machines">${ico('plus')}Ajouter</button></div>
          <div class="set-h">Ajoutées par machine</div>
          <div class="set-group">${plus.map((m) => `<button class="li" type="button" data-go="#serveurs/machine/${m.cle}/acces"><span class="lead">${UI.icone(m)}</span><span class="txt"><b>${h(m.nom)}</b>${m.sensibles.plus.map(([c, d]) => `<small><code>${h(c)}</code> · ${h(d)}</small>`).join('')}</span>${ico('chev-right', 'sm')}</button>`).join('')}</div>
          <p class="note" style="padding:6px 28px 0">Une machine en ajoute ou en retire dans sa fiche › Accès.</p>
        </div>`,
      notes: { titre: 'Paramètres · Serveurs · Commandes sensibles (proposé)',
        reprend: ['La liste par défaut du web, une ligne par motif et ce qu\'il fait ; ✕ la retire pour toutes tes machines, « Ajouter » en pose un de plus.', 'Celles qu\'une machine ajoute (vps : <code>podman system reset</code> ; nas : <code>/srv/photos</code>), qui mènent à sa fiche.'],
        trancher: [] },
    };
  }
  A.ecran('parametres', (args) => {
    if (args[0] === 'serveurs') return args[1] === 'sensibles' ? pageSensibles() : pageServeurs();
    const v = P0(args);
    if (!args[0]) {
      const after0 = v.after;
      return { ...v, after(root) {
        if (after0) after0(root);
        const mcp = root.querySelector('.li[data-go="#parametres/mcp"]');
        if (mcp && !root.querySelector('.li[data-go="#parametres/serveurs"]')) {
          mcp.insertAdjacentHTML('afterend', `<button class="li" type="button" data-go="#parametres/serveurs"><span class="lead">${ico('server')}</span><span class="txt"><b>Serveurs</b><small>${S.KEYS.length} clés SSH · commandes sensibles · garde</small></span></button>`);
        }
      } };
    }
    return v;
  });

  A.index('Serveurs · ailleurs (proposé)', [['Le chat', '#chat/serveurs'], ['Le chat · accordé', '#chat/serveurs/accorde'], ['Le chat · 30 min', '#chat/serveurs/trente'],
    ['Le chat · refusé', '#chat/serveurs/refuse'], ['Le chat · Mika coupée', '#chat/serveurs/coupee'], ['Le chat · commande sensible', '#chat/serveurs/sensible'],
    ['Coffre · Serveurs', '#coffre/cat-serveurs'], ['Coffre · NAS · mika (clé)', '#coffre/cat-serveurs/nas-mika'], ['Coffre · la clé, Partages', '#coffre/cat-serveurs/vps-deploy/partages'],
    ['Coffre · VPS · sudo', '#coffre/cat-serveurs/vps-sudo'], ['Coffre · VPS · root', '#coffre/cat-serveurs/vps-root'], ['Paramètres', '#parametres'],
    ['Paramètres › Serveurs', '#parametres/serveurs'], ['Commandes sensibles', '#parametres/serveurs/sensibles']]);
})();
