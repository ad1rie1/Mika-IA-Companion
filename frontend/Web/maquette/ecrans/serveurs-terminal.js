/* Serveurs — proposé le 2026-12-02, pas encore validé. Le terminal et le lecteur.

   Le terminal (#serveurs/terminal/<machine>) : plusieurs sessions en onglets ; en haut la machine, le compte, la route
   (« par le serveur », à la place du futur sélecteur de route), Injecter et la présence de Mika ; l'écran (le vrai sera
   xterm.js : ici un rendu fidèle) ; à droite, le panneau « Mika » qui se replie : ses commandes et leurs sorties sur son
   propre canal, la carte d'accord en attente, « Couper Mika ». Le `pi` ouvre sur sa première connexion : l'empreinte de
   la clé d'hôte à confirmer.

   Le lecteur (#serveurs/sessions/<id>[/<seconde>]) : l'écran rejoué, lecture et pause, la vitesse, sauter les silences,
   une frise avec les commandes repérées et les injections ; qui, quand, par où, d'où.

   États figés pour les captures : ?panneau=0 (replié) · ?coupee=1 · ?accord=accorde|trente|refuse · ?injecter=1 (le menu
   ouvert) · ?plein=1 (le terminal seul, sans les barres) · ?confirmee=1 (le pi après confirmation). */
(function () {
  const { h, ico, av } = M;
  const S = window.SERVEURS;
  const Q = new URLSearchParams(location.search);
  const machine = (k) => S.MACHINES.find((m) => m.cle === k);
  const UI = (M.serveurs = M.serveurs || {});

  /* ── Le texte d'un terminal ──────────────────────────────────────── */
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
      if (k === 'i' && L.length) L[L.length - 1].inj = e[2];
      if (k === 's') L.push({ html: ansi(e[2]), cls: 'sys' });
      if (k === 'f') L.push({ html: `<span class="st-m">● Mika</span> <span class="st-sftp">SFTP · ${h(e[2])}</span> ${h(e[3])}`, cls: 'mika' });
    }
    return L;
  }
  const ligneHtml = (l) => `<div class="sv-l${l.cls ? ' ' + l.cls : ''}">${l.html}${l.tape ? '<i class="sv-cur"></i>' : ''}${l.inj
    ? `<span class="sv-inj" title="Le serveur a tapé la valeur ; ni ton navigateur ni l'enregistrement ne l'ont">${ico('key', 'xs')}injection de « ${h(l.inj)} »</span>` : ''}</div>`;
  UI.ansi = ansi;
  UI.lignes = lignes;
  UI.ligneHtml = ligneHtml;

  /* ── Le terminal ─────────────────────────────────────────────────── */
  const T = {
    onglets: ['vps', 'pi'],          // ce qu'Adrien a ouvert : sa session sur vps, et le pi qu'il vient de demander
    comptes: { vps: 'deploy', pi: 'pi' },
    panneau: Q.get('panneau') !== '0',
    coupee: Q.get('coupee') === '1',
    accord: Q.get('accord') || 'attente',      // attente | accorde | trente | refuse
    confirmee: Q.get('confirmee') === '1',
    plein: Q.get('plein') === '1',
    tapees: {},                                 // ce que la maquette a « tapé » dans une session neuve
  };
  UI.term = T;
  let injecterOuvert = Q.get('injecter') === '1';

  function ouvrir(cle, compte) {
    if (!T.onglets.includes(cle)) T.onglets.push(cle);
    if (compte) T.comptes[cle] = compte;
    if (!T.comptes[cle]) { const m = machine(cle); T.comptes[cle] = (m.comptes.find((c) => !c.pourMika || c.id !== 'mika') || m.comptes[0]).id; }
    M.go('#serveurs/terminal/' + cle);
  }
  UI.ouvrir = ouvrir;

  const routeDite = (m) => (m.routes[0][0] === 'rebond' ? `par rebond via ${m.routes[0][1]}` : m.routes[0][0] === 'relais' ? `par le relais « ${S.RELAIS.find((r) => r.cle === m.routes[0][1]).nom} »` : 'par le serveur');

  function onglets(actif) {
    return `<div class="sv-ttabs" role="tablist">${T.onglets.map((k) => {
      const m = machine(k), on = k === actif;
      const etat = k === 'pi' && !T.confirmee ? `<span class="sv-tt-dot warn" title="Clé d'hôte à confirmer"></span>` : k === 'vps' && !T.coupee ? `<span class="sv-tt-dot mika" title="Mika rebondit sur cette session"></span>` : '<span class="sv-tt-dot ok"></span>';
      return `<a class="sv-ttab${on ? ' on' : ''}" role="tab" aria-selected="${on}" href="#serveurs/terminal/${k}">${etat}<b>${h(k)}</b><span class="sv-tt-acct">${h(T.comptes[k] || '')}</span>
        <button class="sv-tt-x" type="button" data-sv-fermer="${k}" title="Fermer ce terminal">${ico('x', 'xs')}</button></a>`;
    }).join('')}<button class="sv-ttab-new" type="button" data-sv-nouveau title="Ouvrir un terminal">${ico('plus', 'sm')}</button>
      <span class="sv-ttabs-note">${ico('history', 'xs')}Enregistré : l'écran et les commandes, pas tes frappes</span></div>`;
  }

  function presence(m) {
    if (m.cle === 'vps') {
      if (T.coupee) return `<button class="sv-th-mika off" type="button" data-sv-panneau title="Mika n'a plus cette session">${av('mika', 'xs')}<span>Mika coupée</span></button>`;
      const n = T.accord === 'attente' ? '<b class="badge mika">1</b>' : '';
      return `<button class="sv-th-mika" type="button" data-sv-panneau aria-pressed="${T.panneau}" title="Le panneau de Mika">${av('mika', 'xs', 'on')}<span>Mika · son canal${T.accord === 'trente' ? ' · accordé jusqu\'à 14:50' : ''}</span>${n}</button>`;
    }
    const lv = S.LEVELS.find((l) => l[0] === m.mika);
    return `<button class="sv-th-mika off" type="button" data-sv-panneau title="Le panneau de Mika">${av('mika', 'xs')}<span>Mika · ${h(lv[1])}</span></button>`;
  }

  function tete(m) {
    const compte = T.comptes[m.cle];
    return `<div class="sv-thead">
      <a class="sv-th-machine" href="#serveurs/machines/${m.cle}" title="La fiche de la machine">${ico('server', 'sm')}<b class="ellipsis">${h(m.nom)}</b><code>${h(m.cle)}</code></a>
      <button class="sv-th-chip" type="button" data-sv-compte="${m.cle}" title="Le compte de cette session">${ico('user', 'xs')}<span>${h(compte)}</span>${ico('chev-down', 'xs')}</button>
      <span class="sv-th-chip route" title="La route de cette session. Le choix viendra ici avec « Mika relaie ».">${ico({ rebond: 'link', relais: 'sv-relais' }[m.routes[0][0]] || 'server', 'xs')}<span>${h(routeDite(m))}</span></span>
      <span class="grow"></span>
      <button class="btn sm" type="button" data-sv-injecter="${m.cle}"${m.cle === 'pi' && !T.confirmee ? ' disabled' : ''} title="Le serveur tape une entrée de ton coffre dans la session ; ton navigateur ne la reçoit jamais">${ico('key', 'sm')}<span class="lbl">Injecter</span>${ico('chev-down', 'xs')}</button>
      ${presence(m)}
      <button class="btn sm icon ghost" type="button" data-sv-plein title="${T.plein ? 'Revenir (Échap)' : 'Plein écran'}">${ico(T.plein ? 'shrink' : 'expand', 'sm')}</button></div>`;
  }

  /* L'écran de la session. */
  function ecran(m) {
    if (m.cle === 'vps') {
      const L = lignes(S.SESSIONS.find((s) => s.id === 'vps-1402').ev, Infinity);
      return `<div class="sv-screen" data-sv-ecran>${L.map(ligneHtml).join('')}<div class="sv-l">${ansi(S.P('deploy', 'vps'))}${h(T.tapees.vps || '')}<i class="sv-cur on"></i></div></div>`;
    }
    if (m.cle === 'pi' && !T.confirmee) {
      const k = m.hostkeyVue;
      return `<div class="sv-screen">
        <div class="sv-l sys">Connexion à ${h(m.hote)}:${m.port} par le serveur · compte pi</div>
        <div class="sv-l">La clé d'hôte de cette machine est inconnue du bastion : c'est la première connexion.</div>
        <div class="sv-l">${h(k.algo)} key fingerprint is <span class="st-y">${h(k.fp)}</span>.</div>
        <div class="sv-l sys">En attente de ta confirmation…<i class="sv-cur"></i></div></div>`;
    }
    if (m.cle === 'pi') {
      return `<div class="sv-screen">
        <div class="sv-l sys">Clé d'hôte ED25519 confirmée par toi à 14:20 · gardée pour les prochaines connexions</div>
        <div class="sv-l">Linux pi 6.6.51+rpt-rpi-v8 #1 SMP PREEMPT Debian 1:6.6.51-1+rpt3 (2024-10-08) aarch64</div><div class="sv-l">&#8203;</div>
        <div class="sv-l">The programs included with the Debian GNU/Linux system are free software.</div>
        <div class="sv-l">Last login: Sun Nov 22 18:03:12 2026 from 192.168.1.14</div>
        <div class="sv-l"><span class="st-g">pi@pi</span>:<span class="st-b">~</span> $ ${h(T.tapees.pi || '')}<i class="sv-cur on"></i></div></div>`;
    }
    // une session neuve, ouverte depuis la maquette
    const compte = T.comptes[m.cle];
    return `<div class="sv-screen">
      <div class="sv-l sys">Connexion à ${h(m.hote)}:${m.port} ${h(routeDite(m))} · clé d'hôte vérifiée · compte ${h(compte)}</div>
      <div class="sv-l">${h(m.os.startsWith('Debian') ? 'Linux nas 6.1.0-28-amd64 #1 SMP PREEMPT_DYNAMIC Debian 6.1.119-1 (2024-11-22) x86_64' : m.os.startsWith('Fedora') ? 'Fedora Linux 43 (Server Edition)' : 'Welcome to Ubuntu 24.04.1 LTS (GNU/Linux 6.8.0-49-generic x86_64)')}</div><div class="sv-l">&#8203;</div>
      <div class="sv-l">Last login: ${h(m.cle === 'nas' ? 'Tue Dec  1 20:12:40 2026' : 'Tue Dec  1 18:20:03 2026')} from 203.0.113.5</div>
      <div class="sv-l">${ansi(S.P(compte, m.cle))}${h(T.tapees[m.cle] || '')}<i class="sv-cur on"></i></div></div>`;
  }

  /* Le bandeau de la première connexion : l'empreinte à confirmer, par une personne seulement. */
  function premiereConnexion(m) {
    const k = m.hostkeyVue;
    return `<div class="sv-hostkey">
      <span class="sv-hk-ico">${ico('sv-empreinte', 'lg')}</span>
      <div class="sv-hk-main"><b>Première connexion à « ${h(m.nom)} »</b>
        <p>Le bastion ne connaît pas encore cette machine. Vérifie que c'est bien sa clé d'hôte avant de continuer : sur le pi lui-même, <code>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</code> doit afficher la même empreinte.</p>
        <div class="sv-fp"><span class="tag">${h(k.algo)}</span><code>${h(k.fp)}</code><button class="btn xs icon ghost" type="button" data-sv-copier="l'empreinte" title="Copier">${ico('copy', 'xs')}</button></div>
        <p class="sv-hk-mika">${ico('sparkle', 'xs')}Mika ne confirme jamais une clé d'hôte. Tant que tu ne l'as pas fait, elle ne peut pas joindre cette machine ; si la clé change un jour, la connexion est refusée et tu es prévenu.</p></div>
      <div class="sv-hk-act"><button class="btn" type="button" data-sv-fermer="pi">Annuler</button><button class="btn primary" type="button" data-sv-confirmer>${ico('check', 'sm')}C'est la bonne, se connecter</button></div></div>`;
  }

  /* Le panneau de Mika : son canal à elle, à côté du shell. */
  function sortie(c) {
    return `<div class="sv-mc"><div class="sv-mc-h"><time>${h(c.t)}</time><code class="ellipsis">${h(c.cmd)}</code>${c.trente ? '<span class="tag mika" title="Pendant les 30 min accordées">30 min</span>' : ''}<span class="tag ${c.code ? 'danger' : 'ok'}">${c.code}</span><span class="sv-mc-d">${h(c.d)}</span></div>
      <pre class="sv-mc-out">${c.out.map(ansi).join('\n')}</pre></div>`;
  }
  function carteAccord() {
    const a = S.attente;
    if (T.accord === 'refuse') return `<div class="approval done">${ico('x')}<span>Refusé à 14:20 : rien n'est parti. Elle le dit dans le chat.</span></div>`;
    if (T.accord !== 'attente') return '';
    return `<div class="approval sv-ap"><div class="ap-line">${ico('shield')}<div class="ap-main"><b>Mika voudrait lancer</b><code class="sv-ap-cmd">${h(a.cmd)}</code>
        <span class="ap-meta">sur vps · ton compte deploy · ${h(a.gain)} · <span class="ap-exp">${h(a.expire)}</span></span></div></div>
      <div class="sv-ap-btns"><button class="btn sm" type="button" data-sv-accord="refuse">Refuser</button><button class="btn sm" type="button" data-sv-accord="trente">${ico('clock', 'sm')}Accorder 30 min</button><button class="btn sm primary" type="button" data-sv-accord="accorde">${ico('check', 'sm')}Accorder</button></div>
      <details class="ap-more"><summary>${ico('chev-right', 'xs')}Ce que ça fait <span class="muted">· elle en gardera : un résumé</span></summary>
        <p class="ap-help">Elle ${h(a.pourquoi)}. La commande part sur son canal, à côté de ton shell : elle ne tape pas dans ton terminal. « Accorder 30 min » laisse passer ses commandes sur vps jusqu'à 14:50, sauf les commandes sensibles. La même carte est dans le chat : y répondre suffit.</p></details></div>`;
  }
  function panneau(m) {
    if (!T.panneau) {
      const n = m.cle === 'vps' && !T.coupee && T.accord === 'attente';
      return `<aside class="sv-mpanel replie"><button class="sv-mp-rail" type="button" data-sv-panneau title="Ouvrir le panneau de Mika">${av('mika', 'sm', m.cle === 'vps' && !T.coupee ? 'on' : null)}${n ? '<b class="badge mika">1</b>' : ''}<span>Mika</span>${ico('chev-left', 'xs')}</button></aside>`;
    }
    const lv = S.LEVELS.find((l) => l[0] === m.mika);
    let corps;
    if (m.cle !== 'vps') {
      corps = m.mika === 'connait' || m.mika === 'invisible'
        ? `<div class="sv-mp-vide">${ico('eye')}<b>Elle ne travaille pas sur cette machine</b><p>Son niveau ici est « ${h(lv[1])} ». ${h(lv[3])}</p><a class="btn sm" href="#serveurs/machines/${m.cle}/acces">Régler son niveau</a></div>`
        : `<div class="sv-mp-vide">${ico('terminal')}<b>Rien pour l'instant</b><p>Son niveau ici est « ${h(lv[1])} ». Si elle travaille sur ${h(m.cle)} pendant que ce terminal est ouvert, elle passera par ta session, sur son propre canal : ses commandes et leurs sorties s'afficheront ici.</p></div>`;
    } else if (T.coupee) {
      corps = `${S.canalMika.map(sortie).join('')}<div class="sv-mp-coupee">${ico('sv-ciseaux')}<div><b>Coupée à 14:20</b><p>Elle n'a plus ta session. Sa commande en attente est retirée ; elle le saura dans le chat.</p></div><button class="btn sm" type="button" data-sv-rendre>Lui rendre ta session</button></div>`;
    } else {
      const apres = T.accord === 'accorde' ? S.apresAccord.slice(0, 1) : T.accord === 'trente' ? S.apresAccord : [];
      corps = `${S.canalMika.map(sortie).join('')}${apres.map(sortie).join('')}${carteAccord()}`;
    }
    return `<aside class="sv-mpanel"><div class="sv-mp-head">${av('mika', 'sm', m.cle === 'vps' && !T.coupee ? 'on' : null)}<div class="grow"><b>Mika</b>
        <small>${m.cle === 'vps' ? (T.coupee ? 'coupée de ta session' : 'rebond sur ta session depuis 14:11 · son canal, à côté de ton shell') : `sur ${h(m.cle)} : ${h(lv[1])}`}</small></div>
        <button class="btn icon ghost sm" type="button" data-sv-panneau title="Replier">${ico('chev-right', 'sm')}</button></div>
      <div class="sv-mp-scroll" data-sv-mp-scroll>${m.cle === 'vps' ? `<p class="sv-mp-niv">Niveau sur vps : <span class="sv-lvl n-accord">${ico('shield', 'xs')}Sur ton accord</span> · <a href="#serveurs/machines/vps/acces">Régler</a></p>` : ''}${corps}</div>
      ${m.cle === 'vps' && !T.coupee ? `<div class="sv-mp-foot"><button class="btn sm danger" type="button" data-sv-couper>${ico('sv-ciseaux', 'sm')}Couper Mika</button><span class="small muted">Elle perd ta session tout de suite ; son rebond tombe aussi quand tu fermes ce terminal.</span></div>` : ''}</aside>`;
  }

  function statut(m) {
    if (m.cle === 'pi' && !T.confirmee) return `<div class="sv-tstatus"><span>${ico('sv-empreinte', 'xs')}clé d'hôte à confirmer</span><span>rien n'est encore enregistré</span></div>`;
    const hk = m.hostkey || m.hostkeyVue;
    return `<div class="sv-tstatus"><span>${h(m.hote)}:${m.port}</span><span>${ico('shield-check', 'xs')}clé d'hôte ${h(hk.algo)} vérifiée</span><span>132 × 34</span>
      <span>${m.cle === 'vps' ? 'session depuis 14:02' : 'session depuis 14:20'}</span><span>${ico('history', 'xs')}écran gardé 90 jours, commandes un an</span></div>`;
  }

  function vueTerminal(body, ctx) {
    const voulu = (ctx.item || '').split('/')[0];
    if (voulu && machine(voulu) && !T.onglets.includes(voulu)) { T.onglets.push(voulu); if (!T.comptes[voulu]) T.comptes[voulu] = machine(voulu).comptes[0].id; }
    if (!T.onglets.length) {
      body.innerHTML = `<div class="empty">${ico('terminal')}<b>Aucun terminal ouvert</b><p>Ouvre une machine et « Se connecter » : le serveur de Mika s'y connecte pour toi, tu n'as aucun mot de passe à taper.</p><a class="btn primary" href="#serveurs/machines">Les machines</a></div>`;
      return;
    }
    const actif = T.onglets.includes(voulu) ? voulu : T.onglets[0];
    const m = machine(actif);
    document.body.classList.toggle('sv-plein', T.plein);
    body.innerHTML = `<div class="sv-term">${onglets(actif)}${tete(m)}
      <div class="sv-tbody${T.panneau ? '' : ' replie'}"><div class="sv-tmain">${m.cle === 'pi' && !T.confirmee ? premiereConnexion(m) : ''}${ecran(m)}${statut(m)}</div>${panneau(m)}</div></div>`;
    const sc = body.querySelector('.sv-screen');
    if (sc) sc.scrollTop = sc.scrollHeight;
    if (injecterOuvert) { injecterOuvert = false; setTimeout(() => { const b = body.querySelector('[data-sv-injecter]'); if (b) menuInjecter(b, m); }, 60); }
  }
  UI.vueTerminal = vueTerminal;

  /* Injecter : les entrées du coffre qu'on peut taper dans cette session. La valeur ne passe jamais par le navigateur. */
  function menuInjecter(b, m) {
    const pres = m.comptes.flatMap((c) => [c.sudo ? [c.sudo, 'mot de passe sudo de ' + c.id] : null, c.sorte === 'mdp' && c.secret ? [c.secret, 'mot de passe de ' + c.id + (c.reserve ? ' · réservé aux personnes' : '')] : null]).filter(Boolean);
    const ailleurs = [['GitHub', 'qwartz · développement'], ['OVH · clé d\'API', 'développement'], ['Lumen · Microsoft 365', 'travail']];
    const it = (n, s) => ({ html: `<button class="mi sv-inj-mi" type="button" data-inj="${h(n)}">${ico('key')}<span class="sv-inj-n"><b>${h(n)}</b><small>${h(s)}</small></span></button>` });
    const menu = M.menu(b, [
      { html: '<p class="sv-inj-aide">Le serveur tape la valeur dans la session. Ton navigateur ne la reçoit pas ; l\'enregistrement note seulement le nom de l\'entrée.</p>' },
      { entete: `Pour ${m.cle}` }, ...pres.map(([n, s]) => it(n, s)),
      { entete: 'Ailleurs dans ton coffre' }, ...ailleurs.map(([n, s]) => it(n, s)),
      'sep', { html: `<label class="search sv-inj-q">${ico('search', 'sm')}<input type="search" placeholder="Chercher une entrée…"></label>` },
    ]);
    M.on(menu, '[data-inj]', 'click', (e, x) => {
      M.fermerMenu();
      M.toast(`Injecté : « ${x.dataset.inj} » · l'enregistrement note le nom, jamais la valeur`, { ico: 'key', duree: 3600 });
    });
  }

  function menuNouveau(b) {
    M.menu(b, [{ entete: 'Ouvrir un terminal' }, ...S.MACHINES.map((m) => ({ label: `${m.nom} · ${m.cle}`, ico: m.cle === 'pi' ? 'alert' : 'server', action: () => ouvrir(m.cle) }))], { align: 'left' });
  }
  function menuCompte(b, m) {
    M.menu(b, [{ entete: 'Ouvrir avec le compte' }, ...m.comptes.map((c) => ({
      label: `${c.id}${c.reserve ? ' · réservé aux personnes' : ''}${c.id === 'mika' ? ' · celui de Mika' : ''}`, ico: c.sorte === 'ssh' ? 'key' : 'lock', coche: T.comptes[m.cle] === c.id ? true : null,
      action: () => { if (T.comptes[m.cle] !== c.id) M.toast(`Une autre session s'ouvrirait, en ${c.id} ; celle-ci reste ouverte.`, { ico: 'user' }); },
    }))]);
  }

  function brancher(sec) {
    M.on(sec, '[data-sv-panneau]', 'click', () => { T.panneau = !T.panneau; M.rafraichir(); });
    M.on(sec, '[data-sv-accord]', 'click', (e, b) => {
      T.accord = b.dataset.svAccord;
      M.rafraichir();
      M.toast({ accorde: 'Accordé : la commande part sur son canal', trente: 'Accordé pour 30 min sur vps, jusqu\'à 14:50 (sauf les commandes sensibles)', refuse: 'Refusé : rien n\'est parti' }[T.accord], { ico: T.accord === 'refuse' ? 'x' : 'check', mika: T.accord !== 'refuse' });
    });
    M.on(sec, '[data-sv-couper]', 'click', () => {
      const el = M.modal({ titre: 'Couper Mika', taille: 'narrow', corps: '<p>Elle perd ta session sur vps tout de suite : sa commande en attente est retirée, et elle ne pourra plus y rebondir tant que ce terminal est ouvert. Ce qu\'elle a déjà fait reste dans l\'enregistrement.</p>',
        pied: '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn danger" type="button" data-ok>Couper Mika</button>' });
      el.querySelector('[data-ok]').addEventListener('click', () => { M.fermerModal(); T.coupee = true; M.rafraichir(); M.toast('Mika coupée de ta session', { ico: 'x' }); });
    });
    M.on(sec, '[data-sv-rendre]', 'click', () => { T.coupee = false; T.accord = 'attente'; M.rafraichir(); M.toast('Elle peut de nouveau passer par ta session', { mika: true }); });
    M.on(sec, '[data-sv-confirmer]', 'click', () => { T.confirmee = true; M.rafraichir(); M.toast('Clé d\'hôte confirmée et gardée : les prochaines connexions la vérifient', { ico: 'shield-check', duree: 3600 }); });
    M.on(sec, '[data-sv-fermer]', 'click', (e, b) => {
      e.preventDefault(); e.stopPropagation();
      const k = b.dataset.svFermer;
      const fermer = () => { T.onglets = T.onglets.filter((x) => x !== k); M.go('#serveurs/terminal' + (T.onglets[0] ? '/' + T.onglets[0] : '')); };
      if (k === 'vps') {
        const el = M.modal({ titre: 'Fermer la session sur vps', taille: 'narrow', corps: '<p>La session se ferme et son enregistrement s\'arrête. Mika, qui y rebondit, perd son canal avec elle : sa commande en attente est retirée.</p>',
          pied: '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn danger" type="button" data-ok>Fermer</button>' });
        el.querySelector('[data-ok]').addEventListener('click', () => { M.fermerModal(); fermer(); M.toast('Session fermée · 18 min · enregistrée', { ico: 'history' }); });
      } else fermer();
    });
    M.on(sec, '[data-sv-nouveau]', 'click', (e, b) => menuNouveau(b));
    M.on(sec, '[data-sv-compte]', 'click', (e, b) => menuCompte(b, machine(b.dataset.svCompte)));
    M.on(sec, '[data-sv-injecter]', 'click', (e, b) => menuInjecter(b, machine(b.dataset.svInjecter)));
    M.on(sec, '[data-sv-plein]', 'click', () => { T.plein = !T.plein; M.rafraichir(); });
    M.on(sec, '[data-sv-ecran]', 'click', () => M.toast('Maquette : le vrai terminal (xterm.js) prend tes frappes ici.', { ico: 'terminal' }));
  }
  UI.brancherTerminal = brancher;
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && T.plein && M.route().screen === 'serveurs') { T.plein = false; M.rafraichir(); } });
  addEventListener('hashchange', () => { if (M.route().onglet !== 'terminal' || M.route().screen !== 'serveurs') document.body.classList.remove('sv-plein'); });

  /* ── Le lecteur ──────────────────────────────────────────────────── */
  const L = { id: null, t: 0, lecture: false, vitesse: 1, silences: true, timer: null };
  const duree = (s) => s.ev[s.ev.length - 1][1];
  const mmss = (t) => `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  const horloge = (s, t) => {
    const [hh, mm] = s.debut.split(':').map(Number), x = hh * 3600 + mm * 60 + Math.floor(t);
    return `${String(Math.floor(x / 3600) % 24).padStart(2, '0')}:${String(Math.floor(x / 60) % 60).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;
  };
  const DOU = { terminal: 'terminal web', procedure: 'procédure', pro: 'mode pro', chat: 'chat' };
  UI.DOU = DOU;

  /* Ce que la frise repère : les commandes (les tiennes en indigo, les siennes en rose), les fichiers, les injections. */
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
    return `<div class="sv-frise" data-sv-frise title="Cliquer pour aller à ce moment">
      <div class="sv-fr-track"><i class="sv-fr-fait" style="width:${(L.t / d) * 100}%"></i></div>
      ${reperes(s).map((r) => `<button class="sv-fr-m k-${r.k}${s.qui === 'mika' && r.k !== 'i' ? ' her' : ''}" type="button" style="left:${(r.t / d) * 100}%" data-sv-aller="${r.t}" title="${h(horloge(s, r.t))} · ${h(r.quoi)}">${r.k === 'i' ? ico('key', 'xs') : ''}</button>`).join('')}
      <i class="sv-fr-tete" style="left:${(L.t / d) * 100}%"></i></div>`;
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
    root.querySelector('[data-sv-play]').innerHTML = ico(L.lecture ? 'pause' : 'play', 'sm');
    const passes = reperes(s).filter((r) => r.t <= L.t + 0.01).length;
    root.querySelectorAll('[data-sv-rep]').forEach((li, i) => { li.classList.toggle('passe', i < passes); li.classList.toggle('ici', i === passes - 1); });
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

  function meta(s) {
    const m = machine(s.m);
    const qui = s.qui === 'mika' ? 'Mika' : s.qui === 'adrien' ? 'Toi' : M.who(s.qui).nom;
    const route = s.route === 'serveur' ? 'par le serveur' : `par rebond via ${s.route.split(':')[1]}`;
    const dou = s.dou === 'procedure' ? `procédure « ${s.proc} »` : s.dou === 'pro' ? 'mode pro, à ta demande' : DOU[s.dou];
    const ecranVrai = s.dou === 'terminal';
    const garde = s.jour === 'Hier' ? '1er mars 2027' : s.jour === '28 nov.' ? '26 févr. 2027' : s.jour === '25 nov.' ? '23 févr. 2027' : '2 mars 2027';
    return `<div class="sv-pl-meta">
      <div class="sv-pl-qui">${s.qui === 'mika' ? av('mika', 'lg') : av(s.qui, 'lg')}<div><b>${h(qui)}</b><small>${h(dou)}</small></div></div>
      <dl class="sv-pl-kv"><div><dt>Machine</dt><dd><a href="#serveurs/machines/${m.cle}">${h(m.nom)}</a> <code>${h(m.cle)}</code></dd></div>
        <div><dt>Compte</dt><dd><code>${h(s.compte)}</code></dd></div><div><dt>Par où</dt><dd>${h(route)}</dd></div>
        <div><dt>Quand</dt><dd>${h(s.jour)} · ${h(s.debut)} → ${h(s.fin)} · ${h(s.duree)}</dd></div>
        <div><dt>Gardé</dt><dd>${ecranVrai ? `l'écran jusqu'au ${garde} · les commandes un an` : 'ses commandes, leur code et leur sortie masquée : un an'}</dd></div></dl>
      <div class="sv-pl-act"><button class="btn sm" type="button" data-sv-cast>${ico('download', 'sm')}<span class="lbl">${ecranVrai ? 'Télécharger (.cast)' : 'Télécharger'}</span></button></div></div>`;
  }

  function vueLecteur(body, s, t0) {
    if (L.id !== s.id) { clearInterval(L.timer); Object.assign(L, { id: s.id, t: duree(s), lecture: false }); }
    if (t0 != null) L.t = Math.min(duree(s), t0);
    const rep = reperes(s);
    body.innerHTML = `<div class="sv-player">
      <div class="sv-pl-top"><a class="btn sm ghost" href="#serveurs/sessions">${ico('chev-left', 'sm')}Sessions</a>${meta(s)}</div>
      <div class="sv-pl-main">
        <div class="sv-pl-screen"><div class="sv-pl-cap">${ico(s.dou === 'terminal' ? 'monitor' : 'terminal', 'xs')}${s.dou === 'terminal' ? 'L\'écran, rejoué' : 'Ses commandes et leurs sorties, masquées'} · <span data-sv-horloge>${horloge(s, L.t)}</span></div>
          <div class="sv-screen" data-sv-rejeu>${ecranRejoue(s)}</div></div>
        <aside class="sv-pl-side"><div class="sv-pl-side-h"><b>Repéré</b><span class="cnt">${rep.length}</span></div>
          <ol class="sv-pl-reps">${rep.map((r, i) => `<li data-sv-rep="${i}"><button type="button" data-sv-aller="${r.t}" class="k-${r.k}${s.qui === 'mika' && r.k !== 'i' ? ' her' : ''}">
            <time>${h(horloge(s, r.t))}</time><span class="sv-rep-ico">${ico(r.k === 'i' ? 'key' : r.k === 'f' ? 'file' : 'terminal', 'xs')}</span><span class="sv-rep-q">${r.k === 'i' ? h(r.quoi) : `<code>${h(r.quoi)}</code>`}</span></button></li>`).join('')}</ol>
          <p class="sv-pl-note small muted">${s.dou === 'terminal' ? 'Les commandes sont repérées dans l\'écran, que le shell renvoie. Tes frappes ne sont pas enregistrées : un mot de passe tapé à la main n\'y est pas.' : 'Ce qu\'elle a écrit, tel quel : une référence au coffre reste une référence, jamais la valeur.'}</p></aside>
      </div>
      <div class="sv-pl-bar"><button class="btn sm icon" type="button" data-sv-debut title="Au début">${ico('sv-debut', 'sm')}</button>
        <button class="btn icon primary sv-pl-play" type="button" data-sv-play title="Lecture / pause (espace)">${ico(L.lecture ? 'pause' : 'play', 'sm')}</button>
        <span class="sv-pl-temps num" data-sv-temps>${mmss(L.t)} / ${mmss(duree(s))}</span>
        ${frise(s)}
        <div class="seg" data-seg="sv-vitesse" role="group" aria-label="Vitesse">${[0.5, 1, 2, 4].map((v) => `<button type="button" data-v="${v}" aria-pressed="${L.vitesse === v}">${String(v).replace('.', ',')}×</button>`).join('')}</div>
        <label class="row small sv-pl-sil"><span class="switch"><input type="checkbox" data-sv-silences${L.silences ? ' checked' : ''}><i></i></span>Sauter les silences</label></div>
    </div>`;
    const root = body.querySelector('.sv-player');
    majLecteur(root, s);
    jouer(root, s);
  }
  UI.vueLecteur = vueLecteur;

  function brancherLecteur(sec) {
    const s = () => S.SESSIONS.find((x) => x.id === L.id);
    const root = () => sec.querySelector('.sv-player');
    M.on(sec, '[data-sv-play]', 'click', () => {
      const x = s(); if (!x) return;
      if (L.t >= duree(x)) L.t = 0;
      L.lecture = !L.lecture; majLecteur(root(), x); jouer(root(), x);
    });
    M.on(sec, '[data-sv-debut]', 'click', () => { const x = s(); L.t = 0; majLecteur(root(), x); });
    M.on(sec, '[data-sv-aller]', 'click', (e, b) => { const x = s(); L.t = +b.dataset.svAller + 0.05; majLecteur(root(), x); });
    M.on(sec, '.sv-fr-track', 'click', (e, b) => { const x = s(); const r = b.getBoundingClientRect(); L.t = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * duree(x); majLecteur(root(), x); });
    M.on(sec, '[data-sv-cast]', 'click', () => M.toast('Maquette : l\'enregistrement au format asciicast, sans aucune valeur injectée.', { ico: 'download' }));
    sec.addEventListener('change', (e) => { if (e.target.matches('[data-sv-silences]')) L.silences = e.target.checked; });
    sec.addEventListener('mika:seg', (e) => { if (e.detail.nom === 'sv-vitesse') L.vitesse = +e.detail.valeur; });
    addEventListener('keydown', (e) => {
      if (e.key !== ' ' || !root() || e.target.closest('input, textarea, button')) return;
      e.preventDefault(); sec.querySelector('[data-sv-play]').click();
    });
  }
  UI.brancherLecteur = brancherLecteur;
})();
