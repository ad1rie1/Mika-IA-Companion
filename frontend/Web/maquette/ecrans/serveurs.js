/* Serveurs — proposé le 2026-12-02, pas encore validé (output/bastion/CONCEPTION.md, monde : output/bastion/MONDE.md).
   Le bastion SSH : tes machines, leurs sessions et leurs procédures, ce que Mika peut y faire. La v1 passe seulement par
   le serveur de Mika (routes « serveur » et « rebond »). Mika ne mesure rien d'elle-même : l'état d'une machine, elle le
   regarde quand on le lui demande.

   Routes : #serveurs/machines (la liste) · #serveurs/machines/<machine>/<onglet>[/<objet>] — onglet : apercu, sessions,
   procedures (/<procédure>), acces ; un onglet inconnu retombe sur l'Aperçu · #serveurs/sessions (toutes, et la
   recherche « qui a lancé… ? ») · #serveurs/sessions/<session>[/<seconde>] (le lecteur) · #serveurs/terminal/<machine>.
   États : ?vide=1 (aucune machine) · ?declarer=1 · ?modifier=<machine> · ?generer=1|2 · ?cherche=<texte> ; ceux du
   terminal et du lecteur sont dans serveurs-terminal.js. */
(function () {
  const { h, ico, av } = M;
  const S = window.SERVEURS, UI = M.serveurs;
  const Q = new URLSearchParams(location.search);
  const vide = Q.get('vide') === '1';
  const machines = () => (vide ? [] : S.MACHINES);
  const machine = (k) => S.MACHINES.find((m) => m.cle === k);
  const LV = Object.fromEntries(S.LEVELS.map((l) => [l[0], l]));
  const etat = { q: Q.get('cherche') || '', qui: 'tous', mq: '', filtre: 'toutes' };

  /* Les icônes du bastion, posées dans la page au chargement (comme le jeu du kit des apps). */
  const ICONES = {
    'sv-debut': '<path d="M6 5.5v13"/><path d="M18 5.5 9.5 12l8.5 6.5Z"/>',
    'sv-ciseaux': '<circle cx="6.5" cy="7" r="2.6"/><circle cx="6.5" cy="17" r="2.6"/><path d="M8.7 8.4 20 17.5M8.7 15.6 20 6.5"/>',
    'sv-relais': '<circle cx="12" cy="12" r="2.2"/><path d="M7.8 16.2a6 6 0 0 1 0-8.4M16.2 7.8a6 6 0 0 1 0 8.4M5 19a10 10 0 0 1 0-14M19 5a10 10 0 0 1 0 14"/>',
    'sv-empreinte': '<path d="M7 18.5c1.2-1.8 1.8-3.9 1.8-6.5a3.2 3.2 0 0 1 6.4 0c0 1.3-.1 2.5-.4 3.7"/><path d="M4.5 15.5c.6-1.3.9-2.4.9-3.5a6.6 6.6 0 0 1 11.5-4.4"/><path d="M12 12c0 3.4-.9 6.2-2.6 8.6M14.4 19.8c.4-.9.7-1.8.9-2.8M19 15.8c.3-1.2.5-2.5.5-3.8 0-.7-.1-1.4-.3-2"/>',
  };
  (function poser() {
    if (!document.body) { document.addEventListener('DOMContentLoaded', poser); return; }
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'sprite'); svg.setAttribute('aria-hidden', 'true');
    svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
    svg.innerHTML = Object.entries(ICONES).map(([n, d]) => `<symbol id="i-${n}" viewBox="0 0 24 24" fill="none">${d}</symbol>`).join('');
    document.body.insertBefore(svg, document.body.firstChild);
  })();

  /* ── Petits morceaux ─────────────────────────────────────────────── */
  const quiNom = (q) => (q === 'mika' ? 'Mika' : q === 'adrien' ? 'Toi' : M.who(q).court);
  const quiAv = (q, t) => (q === 'mika' ? av('mika', t || 'xs') : av(q, t || 'xs'));
  const niveau = (k, cls) => `<span class="sv-lvl n-${k}${cls ? ' ' + cls : ''}">${ico(LV[k][2], 'xs')}${h(LV[k][1])}</span>`;
  const icone = (m, t) => `<span class="sv-mico${m.hostkey ? '' : ' cle'}${t ? ' ' + t : ''}">${ico('server', t === 'xl' ? 'lg' : 'sm')}</span>`;
  const sessionsDe = (k) => S.SESSIONS.filter((s) => s.m === k);
  const ouvertes = (k) => sessionsDe(k).filter((s) => s.live);
  const derniere = (k) => sessionsDe(k).find((s) => !s.live);
  const jourDit = (s) => (s.jour === 'Aujourd\'hui' || s.jour === 'Hier' ? s.jour.toLowerCase() : s.jour);
  const douDit = (s) => (s.dou === 'procedure' ? `procédure « ${s.proc} »` : s.dou === 'pro' ? 'mode pro' : UI.DOU[s.dou]);
  const aValider = (m) => m.procedures.filter((p) => p.etat === 'proposee');
  const aMoi = (m) => m.proprio === 'adrien';
  const lien = (k, o, x) => '#serveurs/machines/' + [k, o && o !== 'apercu' ? o : null, x].filter(Boolean).join('/');

  /* La colonne « Sessions » : qui est connecté en ce moment, puis la dernière session fermée. */
  function enCours(m) {
    if (!m.hostkey) return `<span class="sv-chip warn">${ico('sv-empreinte', 'xs')}Clé d'hôte à confirmer</span><span class="small muted">déclarée ${h(m.declaree)}, jamais jointe</span>`;
    const o = ouvertes(m.cle), der = derniere(m.cle);
    return (o.length ? o.map((s) => `<span class="sv-live">${quiAv(s.qui)}<span><b>${h(quiNom(s.qui))}</b> · ${h(s.compte)} · depuis ${h(s.debut)}</span></span>${s.rebond ? `<span class="sv-live her">${av('mika', 'xs')}<span>Mika y rebondit · <b>1 accord en attente</b></span></span>` : ''}`).join('')
      : '<span class="small muted">aucune ouverte</span>')
      + (der ? `<a class="sv-der small" href="#serveurs/sessions/${der.id}" title="${h(douDit(der))} : ${h(der.resume)} · rejouer cette session">dernière : ${h(jourDit(der))} ${h(der.debut)} · ${h(der.qui === 'adrien' ? 'toi' : quiNom(der.qui))}</a>` : '');
  }
  /* La colonne « Procédures » : celles à valider d'abord, puis les validées. */
  function procs(m) {
    if (!m.procedures.length) return '<span class="small muted">aucune</span>';
    return [...aValider(m), ...m.procedures.filter((p) => p.etat !== 'proposee')].map((p) => (p.etat === 'proposee'
      ? `<a class="sv-proc her" href="${lien(m.cle, 'procedures', p.id)}" title="Proposée par Mika ${h(p.le)}">${ico('sparkle', 'xs')}<span><b>À valider</b> · ${h(p.nom)}</span></a>`
      : `<a class="sv-proc" href="${lien(m.cle, 'procedures', p.id)}" title="${h(p.quand)}">${ico('list-check', 'xs')}<span>${h(p.nom)}</span></a>`)).join('');
  }
  function acces(m) {
    if (!aMoi(m)) return `<span class="sv-acc">${av(m.proprio, 'xs')}<span>de ${h(M.who(m.proprio).court)} · <b>${m.droit === 'administrer' ? 'tu l\'administres' : 'tu t\'y connectes'}</b></span></span>`;
    return `<span class="sv-acc"><span>à toi${m.partages.length ? ` · partagée à ${m.partages.map(([q, d]) => `${h(M.who(q).court)} (${d === 'administrer' ? 'Administrer' : 'Se connecter'})`).join(', ')}` : ''}</span></span>`;
  }
  function boutonConnecter(m, cls) {
    if (ouvertes(m.cle).some((s) => s.qui === 'adrien')) return `<a class="btn sm ${cls || ''}" href="#serveurs/terminal/${m.cle}">${ico('terminal', 'sm')}<span class="lbl">Ouvrir le terminal</span></a>`;
    return `<button class="btn sm ${cls || ''}" type="button" data-sv-connecter="${m.cle}">${ico('terminal', 'sm')}<span class="lbl">Se connecter</span></button>`;
  }

  /* ── La liste des machines ───────────────────────────────────────── */
  function aVoir() {
    return `<section class="sv-todo"><div class="sv-todo-h">${ico('bell', 'sm')}<b>À voir</b><span class="cnt">3</span></div>
      <div class="sv-todo-row">${ico('shield', 'sm')}<span class="grow"><b>Mika attend ton accord</b> pour <code>podman image prune -a --filter until=720h</code> sur <a href="${lien('vps')}">VPS du site et des jeux</a><small>par ta session ouverte (rebond) · 14:12 · la même carte est dans le chat</small></span>
        <a class="btn sm" href="#serveurs/terminal/vps">${ico('terminal', 'sm')}<span class="lbl">Ouvrir le terminal</span></a></div>
      <div class="sv-todo-row her">${ico('sparkle', 'sm')}<span class="grow"><b>Mika propose une procédure</b> « Purger les vieilles images Podman » sur <a href="${lien('vps')}">VPS du site et des jeux</a><small>13:07, après avoir regardé le disque à ta demande · libérerait environ 6,8 Go · à valider</small></span>
        <a class="btn sm" href="${lien('vps', 'procedures', 'purger')}">Voir</a></div>
      <div class="sv-todo-row">${ico('sv-empreinte', 'sm')}<span class="grow"><b>Clé d'hôte à confirmer</b> sur <a href="${lien('pi')}">Raspberry de la domotique</a><small>déclarée hier, jamais jointe · Mika ne peut pas la joindre avant</small></span>
        <button class="btn sm" type="button" data-sv-connecter="pi">${ico('terminal', 'sm')}<span class="lbl">Se connecter</span></button></div></section>`;
  }
  function rangee(m) {
    return `<div class="sv-mrow" role="link" tabindex="0" data-sv-lien="${lien(m.cle)}">
      <div class="sv-c-id">${icone(m)}<div class="sv-id-txt"><div class="row"><b class="ellipsis">${h(m.nom)}</b><code class="sv-key">${h(m.cle)}</code></div>
        <span class="sv-adr">${h(m.hote)}${m.ip ? ` (${h(m.ip)})` : ''}:${m.port} · ${h(m.os)}</span>
        <span class="sv-tags">${m.tags.map((t) => `<span class="tag">${ico('tag', 'xs')}${h(t)}</span>`).join('')}${m.routes[0][0] === 'rebond' ? `<span class="tag">${ico('link', 'xs')}rebond par ${h(m.routes[0][1])}</span>` : ''}${relaisDe(m) ? `<span class="tag">${ico('sv-relais', 'xs')}relais : ${h(relaisDe(m).nom)}</span>` : ''}</span></div></div>
      <div class="sv-c-sert" title="${h(m.sert)}">${h(m.sert)}</div>
      <div class="sv-c-live">${enCours(m)}</div>
      <div class="sv-c-proc">${procs(m)}</div>
      <div class="sv-c-mika">${niveau(m.mika)}${!aMoi(m) ? `<small class="muted">réglé par ${h(M.who(m.proprio).court)}</small>` : ''}</div>
      <div class="sv-c-acc">${acces(m)}</div>
      <div class="sv-c-act">${boutonConnecter(m)}</div></div>`;
  }
  function vueMachines(body) {
    const toutes = machines();
    if (!toutes.length) {
      body.innerHTML = `<div class="sv-vide"><span class="sv-vide-ico">${ico('server', 'lg')}</span><div class="sv-vide-txt"><h2>Aucune machine pour l'instant</h2>
        <p>Déclare une machine : son adresse, ses comptes (le secret est pris dans ton coffre), et ce que Mika peut y faire. Tu t'y connectes ensuite depuis ce navigateur, sans jamais taper son mot de passe : c'est le serveur de Mika qui s'y connecte pour toi, et tout ce qui s'y passe s'enregistre.</p>
        <p class="muted">Une machine qu'une personne te partage apparaîtra ici aussi.</p>
        <div class="row"><button class="btn primary" type="button" data-sv-declarer>${ico('plus', 'sm')}Déclarer une machine</button><button class="btn" type="button" data-sv-generer>${ico('key', 'sm')}Générer une clé SSH</button></div></div>
        <ol class="sv-vide-etapes"><li><b>1</b><span>Une clé SSH, générée ici et rangée dans ton coffre ; tu copies sa clé publique sur la machine.</span></li>
          <li><b>2</b><span>La machine : son adresse, son compte, « à quoi elle sert » pour Mika.</span></li>
          <li><b>3</b><span>La première connexion : tu confirmes l'empreinte de sa clé d'hôte.</span></li></ol></div>`;
      return;
    }
    const q = M.norm(etat.mq);
    const filtre = { toutes: () => true, miennes: aMoi, partagees: (m) => !aMoi(m) }[etat.filtre];
    const l = toutes.filter(filtre).filter((m) => !q || M.norm([m.nom, m.cle, m.hote, m.os, m.tags.join(' ')].join(' ')).includes(q));
    body.innerHTML = `<section class="pane sv-home"><div class="pane-head sv-toolbar">
        <label class="search sv-q">${ico('search', 'sm')}<input type="search" placeholder="Un nom, une adresse, une étiquette…" data-sv-mq value="${h(etat.mq)}"></label>
        <div class="seg" data-seg="sv-filtre" role="group">${[['toutes', 'Toutes', toutes.length], ['miennes', 'À toi', toutes.filter(aMoi).length], ['partagees', 'Partagées avec toi', toutes.filter((m) => !aMoi(m)).length]].map(([k, lib, n]) =>
          `<button type="button" data-v="${k}" aria-pressed="${etat.filtre === k}">${h(lib)} <span class="cnt">${n}</span></button>`).join('')}</div>
        <span class="grow"></span><span class="small muted sv-home-note">${ico('lock', 'xs')}Les secrets restent dans ton coffre : ni ton navigateur ni Mika ne les voient.</span></div>
      <div class="pane-scroll">${aVoir()}
        <div class="sv-mlist"><div class="sv-mhead"><span>Machine</span><span>À quoi elle sert</span><span>Sessions</span><span>Procédures</span><span>Mika</span><span>Accès</span><span></span></div>
          ${l.length ? l.map(rangee).join('') : `<div class="empty">${ico('search')}<b>Rien ici</b><p>Aucune machine ne correspond.</p></div>`}</div></div></section>`;
  }

  /* ── La fiche d'une machine ──────────────────────────────────────── */
  const ONGLETS = [['apercu', 'Aperçu'], ['sessions', 'Sessions'], ['procedures', 'Procédures'], ['acces', 'Accès']];
  function colonne(m) {
    return `<aside class="pane sv-side"><div class="pane-head"><h2>Machines</h2><span class="cnt">${machines().length}</span></div><div class="pane-scroll">
      ${machines().map((x) => `<a class="li sv-side-li" href="${lien(x.cle)}" aria-selected="${x.cle === m.cle}">${icone(x)}<span class="li-main"><span class="li-top"><span class="li-title">${h(x.nom)}</span></span>
        <span class="li-snip">${x.hostkey ? `<code>${h(x.cle)}</code> · ${h(x.os)}` : 'clé d\'hôte à confirmer'}</span></span>
        ${ouvertes(x.cle).length ? `<span class="sv-side-live" title="${ouvertes(x.cle).length} session ouverte">${ouvertes(x.cle).map((s) => quiAv(s.qui)).join('')}</span>` : ''}</a>`).join('')}</div></aside>`;
  }
  function tete(m, onglet) {
    const n = { sessions: sessionsDe(m.cle).length, procedures: m.procedures.length };
    return `<div class="sv-fhead"><a class="btn sm ghost mobile-back" href="#serveurs/machines">${ico('chev-left', 'sm')}Machines</a>
      ${icone(m, 'xl')}<div class="grow sv-fh-txt"><h2>${h(m.nom)}<code class="sv-key">${h(m.cle)}</code>${m.hostkey ? '' : '<span class="tag warn">Clé d\'hôte à confirmer</span>'}</h2>
        <div class="facts"><span class="mono">${h(m.hote)}${m.ip ? ` (${h(m.ip)})` : ''}:${m.port}</span><span>${h(m.os)}</span><span>${m.routes[0][0] === 'rebond' ? `rebond par ${h(m.routes[0][1])} (${h(m.routes[0][2])})` : relaisDe(m) ? `par le relais « ${h(relaisDe(m).nom)} »` : 'par le serveur'}</span>
          <span>${aMoi(m) ? 'à toi' : `${av(m.proprio, 'xs')} de ${h(M.who(m.proprio).court)} · tu l'administres`}</span><span>Mika : ${niveau(m.mika)}</span></div></div>
      <div class="sv-fh-act">${boutonConnecter(m, 'primary')}<button class="btn sm" type="button" data-sv-modifier="${m.cle}">${ico('pen', 'sm')}<span class="lbl">Modifier</span></button>
        <button class="btn sm icon" type="button" data-sv-plus="${m.cle}" title="Plus">${ico('more', 'sm')}</button></div></div>
      <nav class="subtabs sv-ftabs">${ONGLETS.map(([k, lib]) => `<a href="${lien(m.cle, k)}"${k === onglet ? ' aria-current="page"' : ''}>${h(lib)}${n[k] ? `<span class="cnt">${n[k]}</span>` : ''}</a>`).join('')}</nav>`;
  }

  /* Aperçu : la procédure à valider, à quoi elle sert, les sessions (ouvertes, la dernière), puis ce qui s'est passé,
     commande par commande. */
  const ISSUE = { ok: ['ok', 'check', 'fait'], accorde: ['ok', 'check', 'accordée'], attente: ['warn', 'shield', 'attend ton accord'], refuse: ['danger', 'x', 'refusée'], inj: ['accent', 'key', 'injection'] };
  function activite(m, n) {
    const l = (S.ACTIVITE[m.cle] || []).slice(0, n || 99);
    if (!l.length) return `<div class="empty sv-empty-sm">${ico('history')}<b>Rien encore</b><p>${m.jamais ? 'Personne ne s\'y est encore connecté.' : 'Chaque commande lancée sur cette machine s\'inscrira ici.'}</p></div>`;
    return `<div class="sv-act">${l.map(([t, q, dou, cmd, sort, is, sid]) => `<div class="sv-act-row${q === 'mika' ? ' her' : ''}">
        <time>${h(t)}</time><span class="sv-act-qui">${quiAv(q)}<span><b>${h(quiNom(q))}</b><small>${h(dou)}</small></span></span>
        <span class="sv-act-cmd">${/^(\d|a proposé|session|lecture|écriture)/.test(cmd) ? `<span class="sv-act-txt">${h(cmd)}</span>` : `<code>${h(cmd)}</code>`}<small>${h(sort)}</small></span>
        <span class="sv-act-is">${is ? `<span class="tag ${ISSUE[is][0]}">${ico(ISSUE[is][1], 'xs')}${h(ISSUE[is][2])}</span>` : ''}</span>
        <span class="sv-act-go">${sid && sid !== 'nas-1350' ? `<a class="btn xs ghost" href="${sid === 'vps-1402' ? '#serveurs/terminal/vps' : '#serveurs/sessions/' + sid}">${ico(sid === 'vps-1402' ? 'terminal' : 'play', 'xs')}${sid === 'vps-1402' ? 'Terminal' : 'Rejouer'}</a>` : ''}</span></div>`).join('')}</div>`;
  }
  function apercu(m) {
    const prop = aValider(m).map((p) => `<div class="sv-alert her">${ico('sparkle', 'sm')}<div class="grow"><b>Mika propose une procédure : « ${h(p.nom)} »</b>
        <span class="small">Proposée ${h(p.le)}, après avoir regardé la machine à ta demande. Elle ${h(p.gain.split(' (')[0])} ; rien ne part avant ta validation.</span></div>
        <a class="btn sm" href="${lien(m.cle, 'procedures', p.id)}">Voir la procédure</a><a class="btn sm" href="#chat/serveurs">${ico('chat', 'sm')}Son message</a></div>`).join('');
    const cle = !m.hostkey ? `<div class="sv-alert warn">${ico('sv-empreinte', 'sm')}<div class="grow"><b>Clé d'hôte à confirmer</b><span class="small">Déclarée hier, jamais jointe. À la première connexion, tu vérifies l'empreinte de sa clé d'hôte ; Mika ne le fait jamais à ta place.</span></div>
        <button class="btn sm primary" type="button" data-sv-connecter="${m.cle}">${ico('terminal', 'sm')}Se connecter</button></div>` : '';
    const o = ouvertes(m.cle), der = derniere(m.cle);
    const ouverte = (s) => `<div class="sv-open-row">${quiAv(s.qui, 'sm')}<span class="grow"><b>${h(s.qui === 'adrien' ? 'Toi' : M.who(s.qui).nom)}</b> · terminal web · compte <code>${h(s.compte)}</code> · par le serveur · depuis ${h(s.debut)}
          ${s.rebond ? `<small class="sv-her-txt">${ico('sparkle', 'xs')}Mika y rebondit depuis ${h(s.rebond.depuis)} sur son propre canal : 2 commandes, 1 accord en attente</small>` : `<small class="muted">Tu la reliras une fois qu'elle l'aura fermée : la machine est à toi.</small>`}</span>
          <span class="tag ok"><i class="dot ok"></i>en cours</span>
          ${s.qui === 'adrien' ? `<a class="btn sm" href="#serveurs/terminal/${m.cle}">${ico('terminal', 'sm')}Ouvrir</a>` : `<button class="btn sm ghost danger" type="button" data-sv-fermer-autre="${h(M.who(s.qui).court)}">Fermer sa session</button>`}</div>`;
    const fermee = (s) => `<div class="sv-open-row${s.qui === 'mika' ? ' her' : ''}">${quiAv(s.qui, 'sm')}<span class="grow"><b>${h(quiNom(s.qui))}</b> · ${h(douDit(s))} · compte <code>${h(s.compte)}</code> · ${h(routeDite(s))} · ${h(jourDit(s))} ${h(s.debut)}${s.fin && s.fin !== s.debut ? `–${h(s.fin)}` : ''}
          <small class="muted">${h(s.resume)}</small></span>
          <span class="tag">dernière</span><a class="btn sm" href="#serveurs/sessions/${s.id}">${ico('play', 'sm')}Rejouer</a></div>`;
    return `<div class="sv-body">${prop}${cle}
      <section class="sv-sert"><span class="sv-sert-l">${ico('sparkle', 'xs')}À quoi elle sert <small>· ce que Mika en lit</small></span><p>${h(m.sert)}</p>${aMoi(m) || m.droit === 'administrer' ? `<button class="btn xs ghost" type="button" data-sv-modifier="${m.cle}">${ico('pen', 'xs')}Modifier</button>` : ''}</section>
      ${o.length || der ? `<section><h3 class="sv-h3">Sessions${o.length ? ` <span class="cnt">${o.length} ouverte${o.length > 1 ? 's' : ''}</span>` : ''}<a class="sv-h3-a" href="${lien(m.cle, 'sessions')}">Toutes</a></h3>
        <div class="sv-open">${o.map(ouverte).join('')}${der ? fermee(der) : ''}</div></section>` : ''}
      <section><h3 class="sv-h3">Ce qui s'y passe${o.length || der ? '' : `<a class="sv-h3-a" href="${lien(m.cle, 'sessions')}">Les sessions</a>`}</h3>${activite(m)}</section></div>`;
  }

  /* Sessions : celles d'une machine, ou toutes. La recherche trouve une commande dans les enregistrements. */
  function trouver(q, cle) {
    const mots = M.norm(q).split(/\s+/).filter(Boolean);
    const out = [];
    S.SESSIONS.filter((s) => (!cle || s.m === cle) && s.ev).forEach((s) => s.ev.forEach((e) => {
      if (!['c', 'k', 'f'].includes(e[0])) return;
      const txt = e[0] === 'f' ? `${e[2]} ${e[3]}` : e[3];
      if (mots.every((w) => M.norm(txt).includes(w))) out.push({ s, e, txt });
    }));
    return out;
  }
  const routeDite = (s) => (s.route === 'serveur' ? 'par le serveur' : `rebond via ${s.route.split(':')[1]}`);
  function ligneSession(s, avecMachine) {
    const m = machine(s.m);
    const dou = s.dou === 'procedure' ? 'procédure' : s.dou === 'pro' ? 'mode pro' : UI.DOU[s.dou];
    const issue = s.live ? `<span class="tag ok"><i class="dot ok"></i>en cours</span>` : s.refusee ? `<span class="tag danger">${ico('x', 'xs')}refusée</span>` : `<span class="tag">${ico('check', 'xs')}code 0</span>`;
    const go = s.live ? (s.qui === 'adrien' ? `<a class="btn xs" href="#serveurs/terminal/${s.m}">${ico('terminal', 'xs')}Terminal</a>` : '<span class="small muted">se relira fermée</span>')
      : `<a class="btn xs" href="#serveurs/sessions/${s.id}">${ico('play', 'xs')}Rejouer</a>`;
    return `<div class="sv-srow${s.qui === 'mika' ? ' her' : ''}${s.live ? ' live' : ''}">
      <time>${h(s.debut)}${s.fin && s.fin !== s.debut ? `–${h(s.fin)}` : ''}</time>
      <span class="sv-act-qui">${quiAv(s.qui)}<span><b>${h(quiNom(s.qui))}</b><small>${h(dou)}</small></span></span>
      ${avecMachine ? `<a class="sv-s-m" href="${lien(m.cle)}">${icone(m)}<span><b class="ellipsis">${h(m.nom)}</b><small><code>${h(m.cle)}</code> · ${h(s.compte)}</small></span></a>` : `<span class="sv-s-c"><code>${h(s.compte)}</code></span>`}
      <span class="sv-s-r small">${h(routeDite(s))}</span>
      <span class="sv-s-txt">${h(s.resume)}${s.rebond ? `<small class="sv-her-txt">${ico('sparkle', 'xs')}Mika y rebondit depuis ${h(s.rebond.depuis)} · 1 accord en attente</small>` : ''}</span>
      <span class="sv-s-d small muted num">${h(s.duree)}</span><span class="sv-s-is">${issue}</span><span class="sv-s-go">${go}</span></div>`;
  }
  function listeSessions(cle) {
    const qui = { tous: () => true, adrien: (s) => s.qui === 'adrien', lea: (s) => s.qui === 'lea', mika: (s) => s.qui === 'mika' }[etat.qui];
    const l = S.SESSIONS.filter((s) => (!cle || s.m === cle) && qui(s));
    if (etat.q.trim()) {
      const r = trouver(etat.q, cle).filter((x) => qui(x.s));
      return `<div class="sv-found-h">${r.length ? `<b>${r.length} commande${r.length > 1 ? 's' : ''}</b> trouvée${r.length > 1 ? 's' : ''} pour « ${h(etat.q)} »` : `Personne n'a lancé « ${h(etat.q)} »${cle ? ' sur cette machine' : ''}.`}<span class="small muted">dans les enregistrements gardés : les écrans 90 jours, les commandes un an</span></div>
        ${r.map(({ s, e, txt }) => {
          const m = machine(s.m);
          const [hh, mm] = s.debut.split(':').map(Number), x = hh * 60 + mm + Math.floor(e[1] / 60);
          const quand = `${s.jour} ${String(Math.floor(x / 60) % 24).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;
          const inj = s.ev.find((y) => y[0] === 'i' && y[1] > e[1] && y[1] - e[1] < 8);
          return `<div class="sv-frow${s.qui === 'mika' ? ' her' : ''}"><time>${h(quand)}</time><span class="sv-act-qui">${quiAv(s.qui)}<span><b>${h(quiNom(s.qui))}</b><small>${h(s.dou === 'procedure' ? `procédure « ${s.proc} »` : UI.DOU[s.dou])}</small></span></span>
            <a class="sv-s-m" href="${lien(m.cle)}">${icone(m)}<span><b class="ellipsis">${h(m.nom)}</b><small><code>${h(m.cle)}</code> · ${h(s.compte)}</small></span></a>
            <span class="sv-f-cmd"><code>${surligner(txt, etat.q)}</code>${inj ? `<small>${ico('key', 'xs')}injection de « ${h(inj[2])} »</small>` : ''}</span>
            <a class="btn xs" href="#serveurs/sessions/${s.id}/${Math.max(0, Math.floor(e[1] - 1))}">${ico('play', 'xs')}Rejouer à ce moment</a></div>`;
        }).join('')}`;
    }
    const groupes = [];
    const live = l.filter((s) => s.live);
    if (live.length) groupes.push(['Ouvertes en ce moment', live]);
    ['Aujourd\'hui', 'Hier', '28 nov.', '25 nov.'].forEach((j) => { const g = l.filter((s) => !s.live && s.jour === j); if (g.length) groupes.push([j, g]); });
    return groupes.map(([j, g]) => `<div class="group-label">${h(j)}<span class="cnt">${g.length}</span></div>${g.map((s) => ligneSession(s, !cle)).join('')}`).join('')
      || `<div class="empty sv-empty-sm">${ico('history')}<b>Aucune session</b><p>${cle && machine(cle).jamais ? 'Personne ne s\'y est encore connecté.' : 'Rien pour ce filtre.'}</p></div>`;
  }
  function surligner(txt, q) {
    let out = h(txt);
    M.norm(q).split(/\s+/).filter(Boolean).forEach((w) => { out = out.replace(new RegExp(`(${w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi'), '<mark>$1</mark>'); });
    return out;
  }
  function outilsSessions(cle) {
    const pers = cle && machine(cle).proprio !== 'adrien' ? [['tous', 'Toutes'], ['adrien', 'Toi']] : [['tous', 'Tout le monde'], ['adrien', 'Toi'], ['lea', 'Léa'], ['mika', 'Mika']];
    return `<div class="sv-stools"><label class="search sv-sq">${ico('search', 'sm')}<input type="search" placeholder="Qui a lancé… ? une commande : apt upgrade, restart forgejo, rm -rf" data-sv-q value="${h(etat.q)}"></label>
      <div class="seg" data-seg="sv-qui" role="group">${pers.map(([k, l]) => `<button type="button" data-v="${k}" aria-pressed="${etat.qui === k}">${h(l)}</button>`).join('')}</div>
      <div class="sv-suggest small muted">Essaie : ${['apt upgrade', 'restart forgejo', 'rm -rf', 'build.timer'].map((x) => `<button class="lienbtn" type="button" data-sv-essai="${h(x)}">${h(x)}</button>`).join(' · ')}</div></div>`;
  }
  function ongletSessions(m) {
    const note = !aMoi(m) ? `<p class="sv-p small muted">${ico('info', 'xs')}Tu vois tes sessions sur cette machine ; ${h(M.who(m.proprio).court)}, sa propriétaire, voit toutes celles qui y ont eu lieu.</p>` : '';
    return `<div class="sv-body">${outilsSessions(m.cle)}${note}<div class="sv-slist" data-sv-slist>${listeSessions(m.cle)}</div></div>`;
  }
  function vueSessions(body) {
    body.innerHTML = `<section class="pane sv-sessions"><div class="pane-head sv-toolbar">${outilsSessions(null)}</div>
      <div class="pane-scroll"><div class="sv-slist" data-sv-slist>${listeSessions(null)}</div>
      <p class="sv-p small muted sv-sessions-pied">${ico('info', 'xs')}Tu vois tes sessions, et toutes celles qui ont eu lieu sur tes machines : les tiennes, celles de Mika, celles des personnes à qui tu les partages. Sessions et commandes sont gardées un an, les écrans 90 jours.</p></div></section>`;
  }

  /* Procédures : des suites de commandes nommées, validées une fois. */
  function procDetail(m, p) {
    const prop = p.etat === 'proposee';
    return `<div class="sv-vd"><div class="sv-vd-h"><div class="grow"><h3>${h(p.nom)}</h3><p class="small muted">${prop ? `proposée par Mika ${h(p.le)}` : `écrite par ${h(p.par)}, validée ${h(p.le)}`} · compte <code>${h(p.compte)}</code></p></div>
        ${prop ? '<span class="tag mika">à valider</span>' : '<span class="tag ok">validée</span>'}</div>
      ${prop ? `<div class="mika-note">${av('mika', 'sm')}<div class="mn-body"><span class="mn-title">${ico('sparkle', 'xs')}Pourquoi elle la propose</span><span class="small">${h(p.pourquoi)} Elle ${h(p.gain)}.</span></div></div>` : ''}
      <ol class="sv-steps">${p.etapes.map(([c, sudo, inj], i) => `<li><span class="sv-step-n">${i + 1}</span><pre class="sv-code"><span class="st-d">$ </span>${h(c)}</pre>
        ${sudo ? '<span class="tag" title="Le bastion la lance avec sudo, sur le compte de la procédure">par sudo</span>' : ''}${inj ? `<span class="tag accent">${ico('key', 'xs')}injecte « ${h(inj)} »</span>` : ''}</li>`).join('')}</ol>
      <p class="small text-2">${prop ? 'Une fois validée, elle se lance sur un seul accord (Mika est « Sur ton accord » ici). Si tu la modifies, c\'est ta version qu\'on valide.' : `${h(p.quand)}. Une procédure validée part comme un tout : tu ne valides pas chaque commande.`}</p>
      <div class="row wrap">${prop ? `<button class="btn primary sm" type="button" data-sv-valider="proc">${ico('check', 'sm')}Valider</button><button class="btn sm" type="button" data-sv-valider-lancer>${ico('play', 'sm')}Valider et lancer</button><button class="btn sm" type="button" data-sv-mod-proc>${ico('pen', 'sm')}Modifier</button><button class="btn sm ghost danger" type="button" data-sv-refuser>Refuser</button>`
        : `<button class="btn primary sm" type="button" data-sv-lancer="${h(p.nom)}">${ico('play', 'sm')}Lancer</button><button class="btn sm" type="button" data-sv-mod-proc>${ico('pen', 'sm')}Modifier</button>`}</div>
      <div class="sv-mes"><b class="small">Historique</b>${p.histo.length ? `<ol>${p.histo.map(([t, q, txt, is, sid]) => `<li><time>${h(t)}</time>${quiAv(q)}<span class="grow">${h(txt)}</span><span class="tag ${is === 'ok' ? 'ok' : 'danger'}">${is === 'ok' ? 'code 0' : 'échec'}</span><span class="sv-mes-go">${sid ? `<a class="btn xs ghost" href="#serveurs/sessions/${sid}">${ico('play', 'xs')}Rejouer</a>` : ''}</span></li>`).join('')}</ol>` : '<p class="small muted">Jamais lancée.</p>'}</div></div>`;
  }
  function ongletProcedures(m, x) {
    if (!m.procedures.length) return `<div class="sv-body"><div class="empty sv-empty-sm">${ico('list-check')}<b>Aucune procédure</b><p>Une procédure est une suite de commandes nommée (« Mettre à jour », « Redémarrer nginx »), écrite par toi ou proposée par Mika, puis validée.</p>${m.jamais ? '' : `<button class="btn sm" type="button" data-sv-nouvelle-proc>${ico('plus', 'sm')}Nouvelle procédure</button>`}</div></div>`;
    const p = m.procedures.find((y) => y.id === x) || m.procedures.find((y) => y.etat === 'proposee') || m.procedures[0];
    return `<div class="sv-two${x ? ' choisi' : ''}"><div class="sv-two-l"><div class="sv-two-h"><b>Ses procédures</b><button class="btn xs" type="button" data-sv-nouvelle-proc>${ico('plus', 'xs')}Nouvelle</button></div>
        ${m.procedures.map((y) => `<a class="sv-vli ${y.etat}${y === p ? ' on' : ''}" href="${lien(m.cle, 'procedures', y.id)}"><span class="sv-vli-dot">${y.etat === 'proposee' ? ico('sparkle', 'xs') : ico('list-check', 'xs')}</span>
          <span class="grow"><b>${h(y.nom)}</b><small>${y.etat === 'proposee' ? `proposée par Mika ${h(y.le)}` : h(y.quand)}</small></span><span class="sv-vli-v small">${y.etapes.length} étape${y.etapes.length > 1 ? 's' : ''}</span></a>`).join('')}</div>
      <div class="sv-two-r"><a class="btn sm ghost sv-two-back" href="${lien(m.cle, 'procedures')}">${ico('chev-left', 'sm')}Ses procédures</a>${procDetail(m, p)}</div></div>`;
  }

  /* La route par un relais (ADR 0392) : on choisit lequel, rien d'autre ; il se règle dans la console. */
  const relaisDe = (m) => m.routes[0][0] === 'relais' && S.RELAIS.find((r) => r.cle === m.routes[0][1]);
  const relaisChoix = (pris) => `<select class="sm-select" aria-label="Le relais">${S.RELAIS.map((r) => `<option value="${r.cle}"${r === pris ? ' selected' : ''}>${h(r.nom)}${r.branche ? '' : ' (débranché)'}</option>`).join('')}</select>`;
  const relaisDit = (r) => (r.branche ? `branché, sur ${h(r.reseau)}` : `débranché, vu ${h(r.vu)} : rien ne passe par lui tant qu'il n'est pas revenu`);
  function parRelais(m) {
    const r = relaisDe(m) || S.RELAIS[0];
    return `<div class="sv-route"><input type="checkbox" id="sv-r-relais"${relaisDe(m) ? ' checked' : ''}><span>${ico('sv-relais', 'sm')}<span class="sv-route-l"><label for="sv-r-relais"><b>Par un relais</b></label>${relaisChoix(r)}</span><small data-sv-relais-dit>${relaisDit(r)}</small></span></div>`;
  }

  /* Accès : les comptes, les routes, la clé d'hôte, les partages, le niveau de Mika, les commandes sensibles. */
  function ongletAcces(m) {
    const moi = aMoi(m), admin = moi || m.droit === 'administrer';
    const n = m.mika;
    const sens = [...S.SENSITIVE.map(([c, d]) => [c, d, 'défaut']), ...m.sensibles.plus.map(([c, d]) => [c, d, 'ici'])];
    return `<div class="sv-body sv-acces"><div class="sv-acc-col">
      <section class="sv-acc-sec"><h3 class="sv-h3">Comptes <span class="cnt">${m.comptes.length}</span>${admin ? `<button class="btn xs sv-h3-b" type="button" data-sv-modifier="${m.cle}">${ico('plus', 'xs')}Ajouter</button>` : ''}</h3>
        <div class="sv-comptes">${m.comptes.map((c) => `<div class="sv-compte"><span class="sv-cpt-id"><code>${h(c.id)}</code>${c.reserve ? `<span class="tag warn" title="Mika ne s'en sert jamais">${ico('user', 'xs')}réservé aux personnes</span>` : ''}${c.pourMika ? `<span class="tag mika">${c.id === 'mika' ? 'son compte' : 'Mika s\'en sert'}</span>` : ''}</span>
          <span class="sv-cpt-sec">${c.chezLea ? `${ico('lock', 'xs')}<span class="muted">${h(c.secret)}</span>` : `<a href="#coffre/cat-serveurs/${h(c.coffre)}" title="Dans ton coffre">${ico(c.sorte === 'ssh' ? 'terminal' : 'key', 'xs')}${h(c.secret)}</a><span class="small muted">${c.sorte === 'ssh' ? 'clé SSH' : 'mot de passe'}</span>`}
            ${c.sudo ? `<a class="sv-sudo" href="#coffre/cat-serveurs/vps-sudo">${ico('key', 'xs')}sudo : ${h(c.sudo)}</a>` : ''}</span>
          <span class="small muted sv-cpt-note">${h(c.note || '')}${c.note ? ' · ' : ''}dernier usage : ${h(c.usage)}</span></div>`).join('')}</div>
        <p class="small muted">${ico('lock', 'xs')}Le secret vient du coffre${m.proprio === 'lea' ? ' de Léa' : ''} : le bastion s'authentifie, personne ne le tape${m.proprio === 'lea' ? ', et tu ne le vois jamais' : ''}.</p></section>

      <section class="sv-acc-sec"><h3 class="sv-h3">Routes</h3>
        <div class="sv-routes">${m.routes[0][0] === 'rebond' ? `<label class="sv-route"><input type="checkbox" checked${admin ? '' : ' disabled'}><span>${ico('link', 'sm')}<b>Rebond par ${h(m.routes[0][1])}</b><small>à travers la connexion à « ${h(machine(m.routes[0][1]).nom)} » (${h(m.routes[0][2])}) : comme <code>ssh -J</code></small></span></label>` : ''}
          <label class="sv-route"><input type="checkbox"${m.routes[0][0] === 'serveur' ? ' checked' : ''}${admin ? '' : ' disabled'}><span>${ico('server', 'sm')}<b>Par le serveur</b><small>une connexion directe depuis le serveur de Mika${m.routes[0][0] !== 'serveur' ? ` : ${h(m.hote)} n'en est pas joignable` : m.prive ? ` · ${h(m.hote)} est une adresse locale : permis parce que tu es opérateur` : ''}</small></span></label>
          ${moi && S.RELAIS.length ? parRelais(m) : ''}</div>
        <p class="small muted">D'elle-même, Mika ne part que par ces routes, ou par une session que tu as ouverte, tant qu'elle reste ouverte.</p></section>

      <section class="sv-acc-sec"><h3 class="sv-h3">Clé d'hôte</h3>
        ${m.hostkey ? `<div class="sv-fp"><span class="tag">${h(m.hostkey.algo)}</span><code>${h(m.hostkey.fp)}</code><button class="btn xs icon ghost" type="button" data-sv-copier="l'empreinte" title="Copier">${ico('copy', 'xs')}</button></div>
          <p class="small muted">${ico('shield-check', 'xs')}Confirmée ${h(m.hostkey.confirmee)}. Si elle change, la connexion est refusée et ${moi ? 'tu es prévenu' : `${h(M.who(m.proprio).court)} est prévenue`} ; Mika ne la confirme jamais.</p>${admin ? '<div><button class="btn xs ghost danger" type="button" data-sv-oublier>Oublier cette clé</button></div>' : ''}`
          : `<div class="sv-alert warn">${ico('sv-empreinte', 'sm')}<div class="grow"><b>Pas encore confirmée</b><span class="small">Elle le sera à ta première connexion.</span></div><button class="btn sm" type="button" data-sv-connecter="${m.cle}">Se connecter</button></div>`}</section></div>

      <div class="sv-acc-col"><section class="sv-acc-sec"><h3 class="sv-h3">${ico('sparkle', 'sm')}Ce que Mika peut y faire</h3>
        ${moi ? `<div class="seg mika sv-seg" data-seg="sv-mika" role="group" aria-label="Le niveau de Mika">${S.LEVELS.map(([k, lib, i]) => `<button type="button" data-v="${k}" aria-pressed="${k === n}">${ico(i, 'xs')}${h(lib)}</button>`).join('')}</div>
          <p class="sv-explique">${h(LV[n][3])}</p>` : `<p class="small">Réglé par ${h(M.who(m.proprio).court)} : ${niveau(n)}</p><p class="small">${h(LV[n][3])}</p><p class="small muted">C'est la propriétaire qui décide ce que Mika fait de sa machine, même quand tu l'administres.</p>`}
        <div class="sv-sens"><div class="row"><b class="small grow">Commandes sensibles · toujours sur ${moi ? 'ton accord' : `l'accord de ${h(M.who(m.proprio).court)}`}</b>${moi ? `<button class="btn xs" type="button" data-sv-sens-ajout>${ico('plus', 'xs')}Ajouter</button>` : ''}</div>
          <div class="sv-sens-l">${sens.map(([c, d, o]) => `<span class="sv-sens-c${o === 'ici' ? ' ici' : ''}" title="${h(d)}${o === 'ici' ? ' · ajoutée pour cette machine' : ' · par défaut'}"><code>${h(c)}</code>${o === 'ici' ? '<small>ici</small>' : ''}${moi ? `<button type="button" data-sv-sens-x title="Retirer pour cette machine">${ico('x', 'xs')}</button>` : ''}</span>`).join('')}</div>
          <p class="small muted">Même au niveau « Seule », et même pendant 30 min accordées. C'est un filet, pas une garantie : la vraie limite est le compte que ${moi ? 'tu lui donnes' : `${h(M.who(m.proprio).court)} lui donne`}${m.comptes.some((c) => c.id === 'mika') ? ' (ici, <code>mika</code>, sudo limité aux services)' : ''}. La liste par défaut est dans <a href="#parametres/serveurs">Paramètres › Serveurs</a>.</p></div></section>

      <section class="sv-acc-sec"><h3 class="sv-h3">Partages <span class="cnt">${m.partages.length}</span>${moi ? `<button class="btn xs sv-h3-b" type="button" data-sv-partager>${ico('user-plus', 'xs')}Partager</button>` : ''}</h3>
        ${m.partages.length ? `<ul class="cf-people">${m.partages.map(([q, d, c]) => `<li>${av(q, 'sm')}<span class="grow"><b>${h(q === 'adrien' ? 'Toi' : M.who(q).nom)}</b><small>${h(c)}</small></span>
          ${moi ? `<div class="seg" data-seg="sv-p-${q}" role="group"><button type="button" data-v="c" aria-pressed="${d === 'connecter'}">Se connecter</button><button type="button" data-v="a" aria-pressed="${d === 'administrer'}">Administrer</button></div><button class="btn xs ghost danger" type="button" data-sv-retirer>Retirer</button>` : `<span class="tag accent">${d === 'administrer' ? 'Administrer' : 'Se connecter'}</span>`}</li>`).join('')}</ul>`
          : '<p class="small muted">Personne d\'autre que toi.</p>'}
        <p class="small muted">Se connecter : ouvrir un terminal sur le compte partagé, sans jamais voir son secret. Administrer : en plus, régler les comptes et les procédures.</p></section></div></div>`;
  }

  function vueMachine(body, k, onglet, x) {
    const m = machine(k);
    const corps = { apercu, sessions: ongletSessions, procedures: ongletProcedures, acces: ongletAcces }[onglet](m, x);
    body.innerHTML = `<div class="split sv-split">${colonne(m)}<section class="pane sv-fiche">${tete(m, onglet)}<div class="pane-scroll" data-sv-fiche>${corps}</div></section></div>`;
  }

  /* ── Les fenêtres ────────────────────────────────────────────────── */
  function formMachine(m) {
    const e = m || { nom: '', cle: '', hote: '', port: 22, sert: '', tags: [], comptes: [{ id: '', sorte: 'ssh', secret: '' }], routes: [['serveur']], mika: 'connait' };
    const secrets = ['NAS · adrien', 'NAS · mika', 'NAS · root', 'NAS · lea', 'VPS · deploy', 'VPS · sudo deploy', 'VPS · root', 'Build · ci', 'Pi · pi'];
    const el = M.modal({ titre: m ? `Modifier « ${m.nom} »` : 'Déclarer une machine', taille: 'wide',
      corps: `<div class="cf-form sv-form"><div class="sv-form-grid">
        <div class="sv-form-col">
          <label class="field"><span>Nom</span><input value="${h(e.nom)}" placeholder="Le NAS, le VPS du site…"></label>
          <label class="field"><span>Clé pour le code <small class="muted">· courte, sans espace : Mika et les apps la nomment ainsi</small></span><input class="mono" value="${h(e.cle)}" placeholder="prod, nas"></label>
          <div class="sv-form-adr"><label class="field"><span>Adresse</span><input class="mono" value="${h(e.hote)}" placeholder="vps.exemple.net ou 192.168.1.20"></label><label class="field"><span>Port</span><input class="mono" value="${e.port}"></label></div>
          ${!m ? '<p class="small muted sv-form-note">' + ico('info', 'xs') + 'Une adresse locale (192.168…, 10…) par la route « serveur » est réservée aux opérateurs : tu l\'es.</p>' : ''}
          <label class="field"><span>À quoi elle sert <small class="muted">· ce que Mika en lit, 300 caractères</small></span><textarea rows="3" placeholder="Héberge le site ; ne jamais toucher à /srv/photos…">${h(e.sert)}</textarea></label>
          <div class="field"><span>Étiquettes</span><div class="sv-tags-in">${e.tags.map((t) => `<span class="chip">${h(t)}<button type="button" title="Retirer">${ico('x', 'xs')}</button></span>`).join('')}<input placeholder="prod, maison…"></div></div>
        </div>
        <div class="sv-form-col">
          <div class="field"><span>Comptes <small class="muted">· le secret est pris dans ton coffre</small></span>
            <div class="sv-f-comptes">${e.comptes.map((c) => `<div class="sv-f-cpt"><input class="mono" value="${h(c.id)}" placeholder="identifiant">
              <select>${['', ...secrets].map((s) => `<option${s === c.secret ? ' selected' : ''}>${s ? h(s) : '— une entrée du coffre —'}</option>`).join('')}</select>
              <label class="row small" title="Mika ne s'en sert jamais"><span class="switch"><input type="checkbox"${c.reserve ? ' checked' : ''}><i></i></span>réservé aux personnes</label>
              <button class="btn xs icon ghost" type="button" title="Retirer">${ico('x', 'xs')}</button></div>`).join('')}
            <div class="row"><button class="btn xs" type="button" data-sv-f-compte>${ico('plus', 'xs')}Un compte</button><button class="btn xs" type="button" data-sv-generer>${ico('key', 'xs')}Générer une clé SSH</button></div></div></div>
          <div class="field"><span>Routes permises</span>
            <label class="row small"><input type="checkbox"${e.routes[0][0] === 'serveur' ? ' checked' : ''}> Par le serveur de Mika</label>
            <label class="row small"><input type="checkbox"${e.routes[0][0] === 'rebond' ? ' checked' : ''}> Rebond par <select class="sm-select">${S.MACHINES.filter((x) => x.proprio === 'adrien' && x.cle !== e.cle).map((x) => `<option${e.routes[0][1] === x.cle ? ' selected' : ''}>${h(x.cle)}</option>`).join('')}</select></label>
            ${S.RELAIS.length ? `<label class="row small"><input type="checkbox"${relaisDe(e) ? ' checked' : ''}> Par le relais ${relaisChoix(relaisDe(e))}</label>` : ''}</div>
          <div class="cf-form-mika"><b class="small">${ico('sparkle', 'xs')}Ce que Mika peut y faire</b>
            <div class="seg mika" data-seg="sv-f-mika" role="group">${S.LEVELS.map(([k, lib, i]) => `<button type="button" data-v="${k}" aria-pressed="${k === e.mika}">${ico(i, 'xs')}${h(lib)}</button>`).join('')}</div>
            <p class="small" data-sv-f-explique>${h(LV[e.mika][3])}</p></div>
        </div></div></div>`,
      pied: `<span class="small muted grow">${m ? 'Changer un compte ou une route vaut pour les prochaines connexions.' : 'La clé d\'hôte se confirme à la première connexion.'}</span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-sv-f-ok>${m ? 'Enregistrer' : 'Déclarer'}</button>` });
    const scrim = el.parentElement;
    el.addEventListener('mika:seg', (ev) => { if (ev.detail.nom === 'sv-f-mika') el.querySelector('[data-sv-f-explique]').textContent = LV[ev.detail.valeur][3]; });
    M.on(scrim, '[data-sv-f-compte]', 'click', () => M.toast('Maquette : une ligne de plus (identifiant, entrée du coffre).', { ico: 'plus' }));
    M.on(scrim, '[data-sv-generer]', 'click', () => genererCle());
    M.on(scrim, '[data-sv-f-ok]', 'click', () => { M.fermerModal(); M.toast(m ? `« ${m.nom} » enregistrée` : 'Machine déclarée : connecte-toi pour confirmer sa clé d\'hôte', { ico: 'server' }); });
  }

  function genererCle(etape) {
    const k = S.KEYS[0];
    const un = `<div class="cf-form"><label class="field"><span>Son nom dans le coffre</span><input value="Pi · pi" placeholder="NAS · mika"></label>
        <div class="field"><span>Sorte</span><div class="seg" data-seg="sv-g-type" role="group"><button type="button" data-v="ed" aria-pressed="true">Ed25519</button><button type="button" data-v="rsa" aria-pressed="false">RSA 4096</button></div><small class="muted">Ed25519, sauf pour une très vieille machine.</small></div>
        <div class="field"><label class="row small"><span class="switch"><input type="checkbox"><i></i></span>Une phrase de passe en plus</label><small class="muted">Rarement utile : la clé ne quitte jamais le serveur. Elle serait gardée avec la clé, dans le coffre.</small></div>
        <p class="small muted">${ico('lock', 'xs')}Générée sur le serveur et rangée dans ton coffre (catégorie «&nbsp;Serveurs&nbsp;»). La clé privée n'en sort jamais : ni ton navigateur ni Mika ne la voient.</p></div>`;
    const deux = `<div class="cf-form"><div class="sv-gen-ok">${ico('check-circle', 'lg')}<div><b>« Pi · pi » est dans ton coffre</b><small>Ed25519 · ${h('SHA256:Lq8Vn3Bw7Hs1Jd5Fg9Ye2Up6Io0Et4Ra8Tq2Lm5Zx1')}</small></div></div>
        <div class="field"><span>Sa clé publique, à poser sur la machine</span><pre class="sv-code sv-pub">ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIH5Up9Io2Et6Ra0Tq3Lm7Zx1Kc4Vn8Bw2Hs6Jd9Fg3Ye pi@pi (bastion de Mika)</pre>
          <div class="row"><button class="btn sm" type="button" data-sv-copier="la clé publique">${ico('copy', 'sm')}Copier la clé publique</button></div></div>
        <div class="field"><span>Pour la poser, sur la machine, avec le compte voulu</span><pre class="sv-code"><span class="st-d">$ </span>echo 'ssh-ed25519 AAAAC3Nz…Fg3Ye pi@pi (bastion de Mika)' >> ~/.ssh/authorized_keys</pre>
          <div class="row"><button class="btn sm" type="button" data-sv-copier="la commande">${ico('copy', 'sm')}Copier la commande</button><span class="small muted">ou, si un terminal y est déjà ouvert ici : « Poser la clé » la pose pour toi.</span></div></div></div>`;
    const el = M.modal({ titre: 'Générer une clé SSH', taille: 'narrow', corps: etape === 2 ? deux : un,
      pied: etape === 2 ? `<a class="btn" href="#coffre/cat-serveurs/nas-mika" data-close>${ico('key', 'sm')}Dans le coffre</a><span class="grow"></span><button class="btn primary" type="button" data-close>Fini</button>`
        : '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-sv-g-ok>Générer</button>' });
    const scrim = el.parentElement;
    M.on(scrim, '[data-sv-g-ok]', 'click', () => genererCle(2));
    M.on(scrim, '[data-sv-copier]', 'click', (e, b) => M.toast(`Copié : ${b.dataset.svCopier}`, { ico: 'copy' }));
    void k;
  }
  UI.genererCle = genererCle;

  function partager(m) {
    const gens = Object.entries(M.D.personnes).filter(([, p]) => p.compte);
    M.modal({ titre: `Partager « ${m.nom} »`, taille: 'narrow',
      corps: `<div class="cf-form"><div class="field"><span>Avec</span><div class="cf-qui-choix">${gens.map(([k, p]) => { const deja = m.partages.find(([q]) => q === k); return `<label class="row${deja ? ' muted' : ''}"><input type="radio" name="svq"${k === 'julien' ? ' checked' : ''}${deja ? ' disabled' : ''}>${av(k, 'xs')}${h(p.nom)}${deja ? ` <small>· déjà, ${h(deja[2])}</small>` : ''}</label>`; }).join('')}</div><small class="muted">Seulement les personnes qui ont un compte.</small></div>
        <label class="field"><span>Sur le compte</span><select>${m.comptes.filter((c) => !c.reserve && c.id !== 'mika' && !m.partages.some(([, , t]) => t.endsWith(' ' + c.id))).map((c) => `<option>${h(c.id)}${c.id === M.D.moi.login ? ' (le tien)' : ''}</option>`).join('')}</select><small class="muted">Le plus sûr : un compte à elle sur la machine, déclaré d'abord dans Comptes.</small></label>
        <div class="field"><span>Ce qu'elle peut</span><div class="seg" data-seg="sv-p-new" role="group"><button type="button" data-v="c" aria-pressed="true">Se connecter</button><button type="button" data-v="a" aria-pressed="false">Administrer</button></div>
          <small class="muted">Elle se connecte sans jamais voir le secret du compte. Ses sessions s'enregistrent ; tu peux les relire, la machine est à toi.</small></div></div>`,
      pied: '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-close>Partager</button>' });
  }

  /* ── L'écran ─────────────────────────────────────────────────────── */
  function vue(body, ctx) {
    const parts = (ctx.item || '').split('/');
    document.body.classList.toggle('sv-plein', false);
    if (ctx.onglet === 'terminal') { UI.vueTerminal(body, ctx); return; }
    if (ctx.onglet === 'sessions') {
      const s = parts[0] && S.SESSIONS.find((x) => x.id === parts[0] && x.ev);
      if (s) { UI.vueLecteur(body, s, parts[1] != null && parts[1] !== '' ? +parts[1] : null); return; }
      vueSessions(body);
      return;
    }
    if (parts[0] && machine(parts[0]) && !vide) {
      const o = ONGLETS.some(([k]) => k === parts[1]) ? parts[1] : 'apercu';
      vueMachine(body, parts[0], o, parts[2]);
      return;
    }
    vueMachines(body);
  }

  let ouvert = false;
  function ouvrirDemande() {
    if (ouvert) return;
    ouvert = true;
    if (Q.get('declarer') === '1') formMachine(null);
    const mo = Q.get('modifier'); if (mo && machine(mo)) formMachine(machine(mo));
    const g = Q.get('generer'); if (g) genererCle(+g);
  }

  M.register('serveurs', {
    titre: 'Serveurs',
    onglets: [{ id: 'machines', titre: 'Machines' }, { id: 'sessions', titre: 'Sessions' }, { id: 'terminal', titre: 'Terminal' }],
    sousTitre: () => (vide ? 'aucune machine' : `${S.MACHINES.length} machines · 2 sessions ouvertes`),
    compte: () => (vide ? '' : 1),
    actions: (ctx) => (ctx.onglet === 'terminal' ? `<button class="btn" type="button" data-sv-nouveau-h>${ico('plus', 'sm')}<span class="lbl">Nouveau terminal</span></button>`
      : `<button class="btn" type="button" data-sv-generer>${ico('key', 'sm')}<span class="lbl">Générer une clé SSH</span></button>
      <button class="btn primary" type="button" data-sv-declarer>${ico('plus', 'sm')}<span class="lbl">Déclarer une machine</span></button>`),
    monte(sec) {
      UI.brancherTerminal(sec);
      UI.brancherLecteur(sec);
      M.on(sec, '[data-sv-lien]', 'click', (e, r) => { if (!e.target.closest('a, button')) M.go(r.dataset.svLien); });
      sec.addEventListener('keydown', (e) => { const r = e.target.closest('.sv-mrow'); if (r && e.key === 'Enter') M.go(r.dataset.svLien); });
      M.on(sec, '[data-sv-connecter]', 'click', (e, b) => UI.ouvrir(b.dataset.svConnecter));
      M.on(sec, '[data-sv-declarer]', 'click', () => formMachine(null));
      M.on(sec, '[data-sv-modifier]', 'click', (e, b) => formMachine(machine(b.dataset.svModifier)));
      M.on(sec, '[data-sv-generer]', 'click', () => genererCle());
      M.on(sec, '[data-sv-nouveau-h]', 'click', (e, b) => M.menu(b, [{ entete: 'Ouvrir un terminal' }, ...S.MACHINES.map((m) => ({ label: `${m.nom} · ${m.cle}`, ico: 'server', action: () => UI.ouvrir(m.cle) }))]));
      M.on(sec, '[data-sv-partager]', 'click', () => partager(machine(M.route().item.split('/')[0])));
      M.on(sec, '[data-sv-copier]', 'click', (e, b) => M.toast(`Copié : ${b.dataset.svCopier}`, { ico: 'copy' }));
      M.on(sec, '[data-sv-plus]', 'click', (e, b) => {
        const m = machine(b.dataset.svPlus);
        M.menu(b, [{ label: 'Partager', ico: 'user-plus', action: () => partager(m) }, { label: 'Les sessions', ico: 'history', action: () => M.go(lien(m.cle, 'sessions')) },
          { label: 'Dupliquer', ico: 'copy', action: () => M.toast(`Copie : « ${m.nom} (copie) », sans sa clé d'hôte`) }, 'sep',
          { label: 'Retirer cette machine', ico: 'trash', danger: true, action: () => M.toast('Maquette : ses procédures s\'effacent ; ses sessions restent lisibles un an.', { ico: 'trash', duree: 4200 }) }]);
      });
      M.on(sec, '[data-sv-valider]', 'click', () => M.toast('Procédure validée : elle se lance sur un seul accord', { ico: 'check', mika: true }));
      M.on(sec, '[data-sv-valider-lancer]', 'click', () => M.toast('Validée et lancée : 34 images supprimées, 6,8 Go libérés', { ico: 'check', mika: true, duree: 3600 }));
      M.on(sec, '[data-sv-lancer]', 'click', (e, b) => M.toast(`« ${b.dataset.svLancer} » lancée · son enregistrement s'ouvre dans Sessions`, { ico: 'play' }));
      M.on(sec, '[data-sv-refuser]', 'click', () => M.toast('Refusée : Mika le saura, sans insister', { ico: 'x' }));
      M.on(sec, '[data-sv-mod-proc], [data-sv-nouvelle-proc]', 'click', () => M.toast('Maquette : la commande dans un éditeur ; enregistrée, elle attend ta validation.', { ico: 'pen' }));
      M.on(sec, '.sv-route select', 'change', (e, b) => {
        sec.querySelector('#sv-r-relais').checked = true;
        sec.querySelector('[data-sv-relais-dit]').textContent = relaisDit(S.RELAIS.find((r) => r.cle === b.value));
      });
      M.on(sec, '[data-sv-oublier]', 'click', () => M.toast('Maquette : la prochaine connexion redemandera l\'empreinte.', { ico: 'sv-empreinte' }));
      M.on(sec, '[data-sv-sens-ajout]', 'click', () => M.toast('Maquette : un motif de plus, pour cette machine seulement.', { ico: 'plus' }));
      M.on(sec, '[data-sv-sens-x]', 'click', () => M.toast('Maquette : retirée pour cette machine ; elle reste dans la liste par défaut.', { ico: 'x' }));
      M.on(sec, '[data-sv-retirer]', 'click', () => M.toast('Partage retiré : ses sessions ouvertes se ferment', { ico: 'x' }));
      M.on(sec, '[data-sv-fermer-autre]', 'click', (e, b) => M.toast(`Maquette : la session de ${b.dataset.svFermerAutre} se fermerait ; elle le verrait.`, { ico: 'x' }));
      M.on(sec, '[data-sv-essai]', 'click', (e, b) => { etat.q = b.dataset.svEssai; M.rafraichir(); });
      sec.addEventListener('input', (e) => {
        const t = e.target;
        if (!t.matches('[data-sv-q], [data-sv-mq]')) return;
        if (t.matches('[data-sv-q]')) etat.q = t.value; else etat.mq = t.value;
        const pos = t.selectionStart, sel = t.matches('[data-sv-q]') ? '[data-sv-q]' : '[data-sv-mq]';
        M.rafraichir();
        const n = sec.querySelector(sel); if (n) { n.focus(); n.setSelectionRange(pos, pos); }
      });
      sec.addEventListener('mika:seg', (e) => {
        const d = e.detail;
        if (d.nom === 'sv-qui') { etat.qui = d.valeur; M.rafraichir(); }
        if (d.nom === 'sv-filtre') { etat.filtre = d.valeur; M.rafraichir(); }
        if (d.nom === 'sv-mika') {
          const m = machine(M.route().item.split('/')[0]);
          m.mika = d.valeur;
          M.toast(`Mika : « ${LV[d.valeur][1]} » sur ${m.cle}`, { mika: true });
          M.rafraichir();
        }
      });
    },
    rendu(body, ctx) { vue(body, ctx); setTimeout(ouvrirDemande, 0); },
    recherche: () => [
      ...S.MACHINES.map((m) => ({ groupe: 'Serveurs', titre: m.nom, sous: `${m.cle} · ${m.hote}`, ico: 'server', route: lien(m.cle) })),
      { groupe: 'Serveurs', titre: 'Terminal', sous: 'tes sessions ouvertes', ico: 'terminal', route: '#serveurs/terminal' },
      ...S.SESSIONS.filter((s) => s.ev && !s.live).map((s) => ({ groupe: 'Sessions', titre: `${machine(s.m).cle} · ${s.resume}`, sous: `${quiNom(s.qui)} · ${s.jour} ${s.debut}`, ico: 'history', route: '#serveurs/sessions/' + s.id })),
    ],
    notes: () => [
      { groupe: 'Serveurs (proposé le 2026-12-02)', statut: 'manque', titre: 'Une machine peut passer par un relais', texte: 'proposé le 2026-12-23 : on choisit seulement lequel de ses relais ; un opérateur les crée et les règle dans la console', src: 'backend/docs/decisions/0392.md' },
      { groupe: 'Serveurs (proposé le 2026-12-02)', statut: 'decide', titre: 'Le serveur de Mika parle SSH', texte: 'la v1 passe seulement par lui : routes « serveur » et « rebond » ; « Mika relaie » (la sortie par le poste) viendra plus tard, à la place de « par le serveur » dans l\'en-tête du terminal', src: 'output/bastion/CONCEPTION.md' },
      { statut: 'decide', titre: 'Les secrets dans le coffre', texte: 'une sorte « Clé SSH » ; le bastion s\'authentifie, l\'injection tape la valeur côté serveur, le masque la retire de ce qui revient au modèle' },
      { statut: 'decide', titre: 'Quatre niveaux par machine', texte: 'Invisible · La connaît · Sur ton accord · Seule ; comptes « réservés aux personnes » ; commandes sensibles toujours sur accord ; « Accorder 30 min »' },
      { statut: 'decide', titre: 'Le rebond', texte: 'sur son propre canal, à côté du shell, tant que la session est ouverte ; panneau « Mika » et « Couper Mika »' },
      { statut: 'decide', titre: 'L\'enregistrement', texte: 'l\'écran (asciicast), les commandes repérées, les injections (le nom) ; pas les frappes ; sessions un an, écrans 90 jours' },
      { statut: 'decide', titre: 'Elle regarde quand on le lui demande', texte: 'Mika ne mesure rien d\'elle-même et ne lève aucune alerte : aucun état mesuré à l\'écran ; l\'entretien passe par les procédures et par ce qu\'on lui demande, avec les commandes que son niveau lui permet' },
      { statut: 'existe', titre: 'Le coffre et ses niveaux', texte: 'les entrées, leurs scellés, leur historique d\'usage', src: 'ADR 0329 · ADR 0330' },
      { statut: 'existe', titre: 'Les cartes d\'accord, la trame tool du mode pro', texte: 'approvals / approval / approval_result ; la boucle du mode pro attend la carte', src: 'ADR 0064 · ADR 0165' },
      { statut: 'manque', titre: 'Tout le bastion', texte: 'asyncssh (extra ssh), le port ssh, la base bastion, le plugin, /api/moi/serveurs, le WebSocket du terminal, xterm.js côté web' },
      { groupe: 'Choisi pour la maquette, à valider', statut: 'À trancher', titre: 'Le terminal en onglet de la rubrique', texte: 'Machines · Sessions · Terminal ; « Plein écran » retire aussi la barre du haut (son visage reste dans le panneau)' },
      { statut: 'À trancher', titre: 'La session ouverte d\'une autre personne', texte: 'le propriétaire la voit en cours, la relit une fois fermée, peut la fermer ; pas de regard en direct' },
      { statut: 'À trancher', titre: 'Administrer', texte: 'régler comptes et procédures ; les sessions des autres restent au propriétaire' },
    ],
  });

  /* Sur un téléphone, Serveurs est sous « Plus », après le Coffre : le menu du Coffre, complété au vol (sans retoucher
     coffre.js), et sa marque « on » quand la rubrique est ouverte. */
  const menu0 = M.menu;
  M.menu = (ancre, items, opts) => {
    if (ancre && ancre.matches && ancre.matches('[data-tab-plus]') && !items.some((it) => it.label === 'Serveurs')) {
      const at = items.findIndex((it) => it.label === 'Coffre');
      items = [...items];
      items.splice(at + 1, 0, { label: 'Serveurs', ico: 'server', coche: M.route().screen === 'serveurs' ? true : null, action: () => M.go('#serveurs') });
    }
    return menu0(ancre, items, opts);
  };
  const majPlus = () => { const b = document.querySelector('[data-tab-plus]'); if (b && M.route().screen === 'serveurs') b.classList.add('on'); };
  addEventListener('hashchange', () => setTimeout(majPlus, 0));
  addEventListener('load', () => setTimeout(majPlus, 0));
})();
