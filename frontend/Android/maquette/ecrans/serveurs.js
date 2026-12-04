/* Serveurs (proposé le 2026-12-02, pas encore validé ; output/bastion/CONCEPTION.md, monde commun : output/bastion/MONDE.md,
   décisions : ADR 0331 à 0334) : le bastion SSH sur un téléphone. Ce sont les écrans du web
   (frontend/Web/maquette/ecrans/serveurs.js, proposés le même jour), sur les mêmes données (serveurs-donnees.js du web) :
   la liste des machines, puis la fiche en page, en onglets Aperçu · Sessions · Procédures · Accès. Les fenêtres du web
   deviennent des pages (déclarer, modifier une machine, une procédure) ou des feuilles (générer, importer une clé,
   partager). Le terminal et le lecteur : serveurs-terminal.js ; le chat, le Coffre et Paramètres : serveurs-ailleurs.js.

   Les écrans validés ne se retouchent pas : ce fichier ajoute l'écran `serveurs` et se pose sur le tiroir (« Serveurs »
   après le Coffre) et sur Plus (variante barre).
   Routes : #serveurs[/vide|tiroir] · #serveurs/sessions[/cherche/<texte>] · #serveurs/machine/<machine>[/sessions|
   procedures[/<procédure>]|acces[/partager]] · #serveurs/declarer · #serveurs/modifier/<machine> · #serveurs/cle/generer|
   generee|importer · #serveurs/terminal/… et #serveurs/session/… (serveurs-terminal.js). États dans la route : accorde,
   trente, refuse, coupee (la carte de 14:12), confirmee (la clé d'hôte du pi). */
(function () {
  const { h, ico, av } = A;
  const S = window.SERVEURS, UI = A.serveurs;
  if (!S || !UI) return;
  const { machine, LV, ST } = UI;
  const etat = { filtre: 'toutes', qui: 'tous', q: '' };
  const norm = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const aMoi = (m) => m.proprio === 'adrien';
  const ouvertes = (k) => S.SESSIONS.filter((s) => s.m === k && s.live);
  const derniere = (k) => S.SESSIONS.find((s) => s.m === k && !s.live);
  const sessionsDe = (k) => S.SESSIONS.filter((s) => s.m === k);
  const aValider = (m) => m.procedures.filter((p) => p.etat === 'proposee');
  const lien = (k, onglet, x) => '#serveurs/' + ['machine', k, onglet && onglet !== 'apercu' ? onglet : null, x].filter(Boolean).join('/');
  const quiNom = UI.quiNom;
  const quiAv = (q, t) => (q === 'mika' ? A.face(t === 'sm' ? 32 : t === 'xs' ? 24 : 40) : av(q, t));
  const niveau = (k) => `<span class="sv-lvl n-${k}">${ico(LV[k][2], 'xxs')}${h(LV[k][1])}</span>`;
  const jourDit = (s) => (s.jour === 'Aujourd\'hui' ? 'aujourd\'hui' : s.jour === 'Hier' ? 'hier' : s.jour);
  const douDit = (s) => (s.dou === 'procedure' ? `procédure « ${s.proc} »` : s.dou === 'pro' ? 'mode pro' : UI.DOU[s.dou]);
  const routeS = (s) => (s.route === 'serveur' ? 'par le serveur' : `rebond via ${s.route.split(':')[1]}`);
  const routeM = (m) => (m.routes[0][0] === 'rebond' ? `rebond par ${m.routes[0][1]} (${m.routes[0][2]})` : 'par le serveur');
  const nav = () => (A.v.nav === 'barre' ? 'plus' : 'serveurs');
  const tf = (lib, champ, cls) => `<label class="tf cf-tf${cls ? ' ' + cls : ''}"><span>${lib}</span>${champ}</label>`;
  const rebondVivant = () => !ST.coupee;
  const attend = () => ST.accord === 'attente' && !ST.coupee;
  Object.assign(UI, { aMoi, ouvertes, lien, niveau, quiAv, norm });

  /** L'icône d'une machine : un serveur, une pastille verte si une session y est ouverte ; l'empreinte si sa clé d'hôte attend. */
  function icone(m, taille) {
    const attendCle = !m.hostkey && !ST.confirmee;
    return `<span class="sv-mico${taille ? ' ' + taille : ''}${attendCle ? ' warn' : ''}">${ico(attendCle ? 'fingerprint' : 'server', taille === 'lg' ? '' : 'sm')}${ouvertes(m.cle).length ? '<i class="sv-mdot"></i>' : ''}</span>`;
  }
  UI.icone = icone;

  // ── La liste des machines ─────────────────────────────────────────────
  function aVoir() {
    const l = [];
    if (attend()) {
      l.push(`<button class="li" type="button" data-go="#serveurs/terminal/vps/mika"><span class="lead sv-lead mk">${ico('shield')}</span><span class="txt"><b>Mika attend ton accord</b>
        <small class="two"><code>podman image prune -a --filter until=720h</code> sur vps · par ta session · 14:12</small></span>${ico('chev-right', 'sm')}</button>`);
    }
    l.push(`<button class="li" type="button" data-go="${lien('vps', 'procedures', 'purger')}"><span class="lead sv-lead mk">${ico('sparkle')}</span><span class="txt"><b>Mika propose une procédure</b>
      <small class="two">« Purger les vieilles images Podman » sur vps · environ 6,8 Go · à valider</small></span>${ico('chev-right', 'sm')}</button>`);
    if (!ST.confirmee) {
      l.push(`<button class="li" type="button" data-go="#serveurs/terminal/pi"><span class="lead sv-lead warn">${ico('fingerprint')}</span><span class="txt"><b>Clé d'hôte à confirmer</b>
        <small class="two">Raspberry de la domotique · déclarée hier, jamais jointe</small></span>${ico('chev-right', 'sm')}</button>`);
    }
    return `<div class="list-head">À voir<span class="sv-lh-n">${l.length}</span></div><div class="set-group sv-avoir">${l.join('')}</div>`;
  }
  function enLigne(m) {
    if (!m.hostkey && !ST.confirmee) return `<small class="sv-ml warn">${ico('fingerprint', 'xxs')}clé d'hôte à confirmer · jamais jointe</small>`;
    const o = ouvertes(m.cle);
    if (o.length) {
      const qui = o.map((s) => `${s.qui === 'adrien' ? 'toi' : quiNom(s.qui)} depuis ${s.debut}`).join(' · ');
      return `<small class="sv-ml on"><i class="sv-dot"></i><span class="ellipsis">${h(qui[0].toUpperCase() + qui.slice(1))}${o.some((s) => s.rebond) && rebondVivant() ? ' · <span class="sv-mk-txt">Mika y rebondit</span>' : ''}</span></small>`;
    }
    const d = derniere(m.cle);
    return d ? `<small class="sv-ml">dernière : ${h(jourDit(d))} ${h(d.debut)} · ${h(d.qui === 'adrien' ? 'toi' : quiNom(d.qui))}</small>` : '';
  }
  function ligneMachine(m) {
    const k = m.mika;
    return `<button class="li sv-mli" type="button" data-go="${lien(m.cle)}"><span class="lead">${icone(m)}</span>
      <span class="txt"><b>${h(m.nom)}</b><small><code class="sv-cle">${h(m.cle)}</code> ${h(m.hote)} · ${h(m.os)}</small>${enLigne(m)}</span>
      <span class="trail sv-mtrail">${aValider(m).length ? `<span class="sv-niv n-seule" title="Une procédure à valider">${ico('sparkle', 'xs')}</span>` : ''}${aMoi(m) ? '' : av(m.proprio, 'xs')}
        <span class="sv-niv n-${k}" title="Mika : ${h(LV[k][1])}">${ico(LV[k][2], 'xs')}</span></span></button>`;
  }
  const FILTRES = { toutes: ['Toutes', () => true], miennes: ['À toi', aMoi], partagees: ['Partagées', (m) => !aMoi(m)] };
  const ONGLETS_L = (cur) => `<nav class="tabs sv-ltabs">${[['#serveurs', 'Machines'], ['#serveurs/sessions', 'Sessions', ouvertes('vps').length + ouvertes('nas').length]].map(([r, l, n]) =>
    `<button type="button" data-sv-remplace="${r}" class="${r === cur ? 'on' : ''}">${h(l)}${n ? `<span class="cnt">${n}</span>` : ''}</button>`).join('')}</nav>`;
  function topListe() {
    const n = S.SESSIONS.filter((s) => s.live).length;
    return A.top({ racine: true, back: A.v.nav === 'barre', title: 'Serveurs', sub: `${S.MACHINES.length} machines · ${n} sessions ouvertes`, small: true,
      actions: [A.act('more', 'Plus', 'data-menu="sv-liste"')] });
  }

  function vueListe(quoi) {
    if (quoi === 'vide') return vueVide();
    const l = S.MACHINES.filter(FILTRES[etat.filtre][1]);
    const chips = `<div class="chips sv-chips">${Object.entries(FILTRES).map(([k, [lib, f]]) => `<button type="button" class="chip${etat.filtre === k ? ' on' : ''}" data-sv-filtre="${k}">${etat.filtre === k ? ico('check', 'xs') : ''}${h(lib)}<span class="n">${S.MACHINES.filter(f).length}</span></button>`).join('')}</div>`;
    return {
      nav: nav(), racine: true, back: '#plus',
      html: `${topListe()}${ONGLETS_L('#serveurs')}${chips}
        <div class="body" style="padding-bottom:88px">${etat.filtre === 'toutes' ? aVoir() : ''}
          <div class="list-head">${etat.filtre === 'partagees' ? 'Partagées avec toi' : etat.filtre === 'miennes' ? 'À toi' : 'Tes machines'}<span class="sv-lh-n">${l.length}</span></div>
          ${l.map(ligneMachine).join('')}
          <p class="note cf-pied">${ico('lock', 'xs')}<span>Les secrets restent dans ton coffre : ni ce téléphone ni Mika ne les voient. Le serveur de Mika se connecte pour toi, et tout ce qui s'y passe s'enregistre.</span></p></div>
        <button class="fab" type="button" data-go="#serveurs/declarer">${ico('plus')}Déclarer</button>`,
      notes: {
        titre: 'Serveurs · les machines (proposé)',
        reprend: [
          'La liste du web sur un téléphone : une ligne par machine, son nom, sa clé pour le code, son adresse et son système ; dessous, qui y est connecté en ce moment (une pastille verte sur l\'icône) ou la dernière session ; au bout, ce que Mika peut y faire (rose quand elle y travaille), et la propriétaire quand ce n\'est pas toi.',
          '<b>À voir</b> en tête : l\'accord que Mika attend dans ton terminal (14:12), la procédure qu\'elle propose (13:07), la clé d\'hôte du pi à confirmer. Chacun mène là où il se décide. Pas de veille ni d\'alerte : rien d\'autre ne remonte ici (ADR 0333).',
          'Deux onglets : Machines · Sessions (toutes, et la recherche dans les commandes). Les puces Toutes · À toi · Partagées (le NUC de Léa, que tu administres).',
          '⋮ : générer ou importer une clé SSH, les réglages (Paramètres › Serveurs). Le bouton flottant : Déclarer une machine. <code>#serveurs/vide</code> : la première fois.',
          'Dans le tiroir, « Serveurs » vient après le Coffre ; sous « Plus » dans la variante barre. Sa pastille rose : la procédure que Mika propose (seul Serveurs la valide) ; l\'accord, lui, est aussi dans le chat.',
        ],
        trancher: [
          'Les colonnes du web (sessions, procédures, accès) tiennent ici en une ligne d\'état : assez, ou une deuxième ligne pour les procédures ?',
          'Pas de recherche dans la liste des machines (cinq machines) : d\'accord, ou la même loupe que le Coffre ?',
          'La pastille du tiroir : la procédure à valider seulement (ici), ou rien du tout, comme le Coffre ?',
        ],
      },
      after(root) {
        if (quoi === 'tiroir') { const b = root.querySelector('[data-drawer]'); if (b) b.click(); }
        if (quoi === 'generer') A.sheets['sv-generer']();
        if (quoi === 'generee') A.sheets['sv-generee']();
        if (quoi === 'importer') A.sheets['sv-importer']();
      },
    };
  }

  function vueVide() {
    return {
      nav: nav(), racine: true, back: '#plus',
      html: `${A.top({ racine: true, back: A.v.nav === 'barre', title: 'Serveurs', sub: 'aucune machine', small: true, actions: [A.act('more', 'Plus', 'data-menu="sv-liste"')] })}
        <div class="body sv-vide">
          <span class="sv-vide-ico">${ico('server')}</span>
          <b>Aucune machine pour l'instant</b>
          <p>Déclare une machine : son adresse, ses comptes (le secret est pris dans ton coffre), et ce que Mika peut y faire. Tu t'y connectes ensuite depuis ce téléphone sans jamais taper son mot de passe : le serveur de Mika s'y connecte pour toi, et tout ce qui s'y passe s'enregistre.</p>
          <ol class="sv-etapes"><li><i>1</i><span>Une clé SSH, générée ici et rangée dans ton coffre ; tu copies sa clé publique sur la machine.</span></li>
            <li><i>2</i><span>La machine : son adresse, son compte, « à quoi elle sert » pour Mika.</span></li>
            <li><i>3</i><span>La première connexion : tu confirmes l'empreinte de sa clé d'hôte.</span></li></ol>
          <div class="sv-vide-b"><button class="btn filled block" type="button" data-go="#serveurs/declarer">${ico('plus')}Déclarer une machine</button>
            <button class="btn tonal block" type="button" data-sheet="sv-generer">${ico('key')}Générer une clé SSH</button></div>
          <p class="note">Une machine qu'une personne te partage apparaîtra ici aussi.</p></div>`,
      notes: { titre: 'Serveurs · la première fois (proposé)',
        reprend: ['L\'état vide du web : ce que fait la rubrique, les trois étapes (une clé, la machine, la première connexion), et les deux boutons.'],
        trancher: ['Commencer par la clé (ici, comme le web), ou par la machine, la clé se générant dans son formulaire ?'] },
    };
  }

  // ── Les sessions (toutes, ou celles d'une machine) ───────────────────
  function trouver(q, cle) {
    const mots = norm(q).split(/\s+/).filter(Boolean);
    const out = [];
    S.SESSIONS.filter((s) => (!cle || s.m === cle) && s.ev).forEach((s) => s.ev.forEach((e) => {
      if (!['c', 'k', 'f'].includes(e[0])) return;
      const txt = e[0] === 'f' ? `${e[2]} ${e[3]}` : e[3];
      if (mots.every((w) => norm(txt).includes(w))) out.push({ s, e, txt });
    }));
    return out;
  }
  function surligner(txt, q) {
    let out = h(txt);
    norm(q).split(/\s+/).filter(Boolean).forEach((w) => { out = out.replace(new RegExp(`(${w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi'), '<mark>$1</mark>'); });
    return out;
  }
  function ligneSession(s, avecMachine) {
    const m = machine(s.m);
    const go = s.live && s.qui === 'adrien' ? `#serveurs/terminal/${s.m}` : `#serveurs/session/${s.id}`;
    const issue = s.live ? '<span class="tag ok"><i class="sv-dot"></i>en cours</span>' : s.refusee ? `<span class="tag danger">${ico('x')}refusée</span>` : `<span>${h(s.duree)}</span>`;
    const quand = s.live ? `depuis ${s.debut}` : `${s.debut}${s.fin && s.fin !== s.debut ? '–' + s.fin : ''}`;
    const rebond = s.rebond && rebondVivant() ? `<small class="sv-mk-txt">${ico('sparkle', 'xxs')}Mika y rebondit${attend() ? ' · 1 accord en attente' : ''}</small>` : '';
    const autre = s.live && s.qui !== 'adrien' ? `<small class="sv-resume">tu la relis jusqu'à ${h(s.jusqua || '14:19')}, sa dernière minute enregistrée</small>` : '';
    return `<button class="li sv-sli${s.qui === 'mika' ? ' her' : ''}" type="button" data-go="${go}"><span class="lead">${quiAv(s.qui)}</span>
      <span class="txt"><b>${h(quiNom(s.qui))} · ${h(avecMachine ? m.cle : s.compte)}</b><small>${h(douDit(s))} · ${avecMachine ? `${h(s.compte)} · ` : ''}${h(routeS(s))}</small>
        <small class="two sv-resume">${h(s.resume)}</small>${rebond}${autre}</span>
      <span class="trail"><span class="num">${h(quand)}</span>${issue}</span></button>`;
  }
  function listeSessions(cle) {
    const qui = { tous: () => true, adrien: (s) => s.qui === 'adrien', lea: (s) => s.qui === 'lea', mika: (s) => s.qui === 'mika' }[etat.qui];
    if (etat.q.trim()) {
      const r = trouver(etat.q, cle).filter((x) => qui(x.s));
      return `<p class="note sv-trouve">${r.length ? `<b>${r.length} commande${r.length > 1 ? 's' : ''}</b> pour « ${h(etat.q.trim())} »` : `Personne n'a lancé « ${h(etat.q.trim())} »${cle ? ' sur cette machine' : ''}.`} Dans les commandes gardées un an ; le texte des écrans n'est pas cherché.</p>
        ${r.map(({ s, e, txt }) => {
          const m = machine(s.m);
          const [hh, mm] = s.debut.split(':').map(Number), x = hh * 60 + mm + Math.floor(e[1] / 60);
          const quand = `${jourDit(s)} ${String(Math.floor(x / 60) % 24).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`;
          const inj = s.ev.find((y) => y[0] === 'i' && y[1] > e[1] && y[1] - e[1] < 8);
          return `<button class="li sv-fli${s.qui === 'mika' ? ' her' : ''}" type="button" data-go="#serveurs/session/${s.id}/${Math.max(0, Math.floor(e[1] - 1))}"><span class="lead">${quiAv(s.qui, 'sm')}</span>
            <span class="txt"><small>${h(quand)} · ${h(quiNom(s.qui))} · ${h(m.cle)} · ${h(s.compte)}</small><b class="sv-cmd">${surligner(txt, etat.q)}</b>${inj ? `<small class="sv-inj-txt">${ico('key', 'xxs')}injection de « ${h(inj[2])} »</small>` : ''}</span>
            <span class="sv-rejouer" title="Rejouer à ce moment">${ico('play', 'sm')}</span></button>`;
        }).join('')}`;
    }
    const l = S.SESSIONS.filter((s) => (!cle || s.m === cle) && qui(s));
    const groupes = [];
    const live = l.filter((s) => s.live);
    if (live.length) groupes.push(['Ouvertes en ce moment', live]);
    ['Aujourd\'hui', 'Hier', '28 nov.', '25 nov.'].forEach((j) => { const g = l.filter((s) => !s.live && s.jour === j); if (g.length) groupes.push([j, g]); });
    return groupes.map(([j, g]) => `<div class="list-head">${h(j)}<span class="sv-lh-n">${g.length}</span></div>${g.map((s) => ligneSession(s, !cle)).join('')}`).join('')
      || `<div class="cx-empty">${ico('history')}<b>Aucune session</b><p>${cle && machine(cle).jamais && !ST.confirmee ? 'Personne ne s\'y est encore connecté.' : 'Rien pour ce filtre.'}</p></div>`;
  }
  function outilsSessions(cle) {
    const m = cle && machine(cle);
    const pers = m && !aMoi(m) ? [['tous', 'Toutes'], ['adrien', 'Toi']] : [['tous', 'Tout le monde'], ['adrien', 'Toi'], ['lea', 'Léa'], ['mika', 'Mika']];
    return `<div class="cx-search"><label class="field">${ico('search', 'sm')}<input type="text" data-sv-q="${cle || ''}" value="${h(etat.q)}" placeholder="Qui a lancé… ? apt upgrade, rm -rf" aria-label="Chercher une commande" autocomplete="off" autocapitalize="none"></label></div>
      <div class="chips sv-chips">${pers.map(([k, l]) => `<button type="button" class="chip${etat.qui === k ? ' on' : ''}${k === 'mika' ? ' mk' : ''}" data-sv-qui="${k}">${etat.qui === k ? ico('check', 'xs') : ''}${h(l)}</button>`).join('')}</div>`;
  }
  const essais = () => `<p class="note sv-essais">Essaie : ${['apt upgrade', 'restart forgejo', 'rm -rf', 'build.timer'].map((x) => `<button class="cf-lien" type="button" data-sv-essai="${h(x)}">${h(x)}</button>`).join(' · ')}</p>`;

  function vueSessions(q) {
    if (q != null) etat.q = q;
    return {
      nav: nav(), racine: true, back: '#plus',
      html: `${topListe()}${ONGLETS_L('#serveurs/sessions')}${outilsSessions(null)}
        <div class="body" style="padding-bottom:24px"><div data-sv-slist="">${etat.q.trim() ? '' : essais()}${listeSessions(null)}</div>
          <p class="note cf-pied">${ico('info', 'xs')}<span>Tu vois tes sessions, et toutes celles qui ont eu lieu sur tes machines : les tiennes, celles de Mika, celles des personnes à qui tu les partages. Sessions et commandes gardées un an, écrans 90 jours.</span></p></div>`,
      notes: { titre: `Serveurs · Sessions${etat.q.trim() ? ` · « ${h(etat.q.trim())} »` : ''} (proposé)`,
        reprend: [
          'Les sessions du web : celles ouvertes en ce moment, puis par jour. Une ligne : qui (son visage pour Mika), quelle machine, d\'où (terminal, chat, procédure, mode pro), le compte, la route ; ce qui s\'y est fait ; l\'heure et la durée.',
          'Toucher une session la rejoue dans le lecteur ; la tienne, encore ouverte, rouvre ton terminal. Celle de Léa, encore ouverte sur nas, se relit jusqu\'à sa dernière minute enregistrée (14:19), jamais en direct (ADR 0334).',
          'La recherche trouve une commande dans les enregistrements (« Qui a lancé rm -rf ? ») : chaque résultat dit qui, où, quand, l\'injection qui a suivi, et ▶ rejoue à ce moment. Les puces : Tout le monde · Toi · Léa · Mika.',
        ],
        trancher: ['Les sessions en onglet de la rubrique (ici), ou seulement dans la fiche de chaque machine, la recherche passant par la loupe ?'] },
    };
  }

  // ── La fiche d'une machine ────────────────────────────────────────────
  const ISSUE = { ok: ['ok', 'check', 'fait'], accorde: ['ok', 'check', 'accordée'], attente: ['warn', 'shield', 'en attente'], refuse: ['danger', 'x', 'refusée'], inj: ['pc', 'key', 'injection'] };
  function activite(m) {
    const l = (S.ACTIVITE[m.cle] || []).map((r) => {
      if (r[5] !== 'attente') return r;
      if (ST.coupee) return [...r.slice(0, 4), 'retirée : tu as coupé Mika de ta session à 14:20', '', r[6]];
      if (ST.accord === 'accorde' || ST.accord === 'trente') return [...r.slice(0, 4), `accordée par toi à 14:20${ST.accord === 'trente' ? ' (30 min)' : ''} · 34 images · 38 s`, 'accorde', r[6]];
      if (ST.accord === 'refuse') return [...r.slice(0, 4), 'refusée par toi à 14:20 · rien n\'est parti', 'refuse', r[6]];
      return r;
    });
    if (!l.length) return `<div class="cx-empty sv-cx-sm">${ico('history')}<b>Rien encore</b><p>${m.jamais && !ST.confirmee ? 'Personne ne s\'y est encore connecté.' : 'Chaque commande lancée sur cette machine s\'inscrira ici.'}</p></div>`;
    return l.map(([t, q, dou, cmd, sort, is, sid]) => {
      const texte = /^(a proposé|session|lecture|écriture)/.test(cmd);
      const go = sid ? (sid === 'vps-1402' ? '#serveurs/terminal/vps' : `#serveurs/session/${sid}`) : q === 'mika' ? lien(m.cle, 'procedures', 'purger') : '';
      return `<button class="li sv-ali${q === 'mika' ? ' her' : ''}" type="button"${go ? ` data-go="${go}"` : ''}><span class="lead">${quiAv(q, 'sm')}</span>
        <span class="txt"><small class="sv-a-t">${h(t)} · ${h(quiNom(q))} · ${h(dou)}</small><b class="${texte ? 'sv-a-txt' : 'sv-cmd'}">${h(cmd)}</b>${sort ? `<small class="two">${h(sort)}</small>` : ''}</span>
        ${is ? `<span class="tag ${ISSUE[is][0]} sv-a-is">${ico(ISSUE[is][1])}${h(ISSUE[is][2])}</span>` : ''}</button>`;
    }).join('');
  }
  const ligneR = (lab, val) => `<div class="sv-r"><small>${h(lab)}</small><span>${val}</span></div>`;
  function apercu(m) {
    const prop = aValider(m).map((p) => `<div class="sv-alerte mk">${ico('sparkle', 'sm')}<div class="grow"><b>Mika propose une procédure</b>
        <p>« ${h(p.nom)} », ${h(p.le)}, après avoir regardé la machine à ta demande. Elle ${h(p.gain.split(' (')[0])} ; rien ne part avant ta validation.</p>
        <div class="btns end"><button class="btn text sm mk" type="button" data-go="#chat/serveurs">${ico('chat')}Son message</button><button class="btn tonal sm mk" type="button" data-go="${lien(m.cle, 'procedures', p.id)}">Voir</button></div></div></div>`).join('');
    const cle = !m.hostkey && !ST.confirmee ? `<div class="sv-alerte warn">${ico('fingerprint', 'sm')}<div class="grow"><b>Clé d'hôte à confirmer</b>
        <p>Déclarée hier, jamais jointe. À la première connexion, tu vérifies l'empreinte de sa clé d'hôte ; Mika ne le fait jamais à ta place, et ne peut pas la joindre avant.</p>
        <div class="btns end"><button class="btn tonal sm" type="button" data-go="#serveurs/terminal/${m.cle}">${ico('terminal')}Se connecter</button></div></div></div>` : '';
    const o = ouvertes(m.cle), der = derniere(m.cle);
    const ouverte = (s) => `<div class="li sv-open"><span class="lead">${quiAv(s.qui)}</span><span class="txt"><b>${h(s.qui === 'adrien' ? 'Toi' : A.who(s.qui).court)} · ${h(s.compte)} · depuis ${h(s.debut)}</b><small class="sv-wrap">terminal web · ${h(routeS(s))}</small>
        ${s.rebond ? (rebondVivant() ? `<small class="sv-mk-txt sv-wrap">${ico('sparkle', 'xxs')}Mika y rebondit depuis ${h(s.rebond.depuis)}${attend() ? ' · 1 accord en attente' : ''}</small>` : `<small>${ico('scissors', 'xxs')} Mika coupée à 14:20</small>`)
          : `<small class="sv-wrap">tu la relis jusqu'à ${h(s.jusqua || '14:19')}, sa dernière minute enregistrée</small>`}</span>
        ${s.qui === 'adrien' ? `<button class="btn tonal sm" type="button" data-go="#serveurs/terminal/${m.cle}">Ouvrir</button>` : `<button class="btn text sm" type="button" data-go="#serveurs/session/${s.id}">Relire</button>${A.act('more', 'Sa session', 'data-menu="sv-autre"')}`}</div>`;
    const fermee = (s) => `<button class="li sv-sli${s.qui === 'mika' ? ' her' : ''}" type="button" data-go="#serveurs/session/${s.id}"><span class="lead">${quiAv(s.qui)}</span>
        <span class="txt"><b>${h(quiNom(s.qui))} · ${h(douDit(s))}</b><small>${h(jourDit(s))} ${h(s.debut)}${s.fin && s.fin !== s.debut ? `–${h(s.fin)}` : ''} · ${h(s.compte)} · ${h(routeS(s))}</small><small class="two sv-resume">${h(s.resume)}</small></span>
        <span class="sv-rejouer" title="Rejouer">${ico('play', 'sm')}</span></button>`;
    const proprio = aMoi(m) ? `à toi${m.partages.length ? ` · partagée à ${m.partages.map(([q, d]) => `${A.who(q).court} (${d === 'administrer' ? 'Administrer' : 'Se connecter'})`).join(', ')}` : ''}` : `à ${A.who(m.proprio).court} · tu l'administres`;
    return `${prop}${cle}
      <section class="sv-sert"><div class="sv-sert-h">${ico('sparkle', 'xs')}<span class="grow">À quoi elle sert <small>· ce que Mika en lit</small></span>${aMoi(m) || m.droit === 'administrer' ? A.act('pen', 'Modifier', `data-go="#serveurs/modifier/${m.cle}"`) : ''}</div><p>${h(m.sert)}</p></section>
      <div class="set-group sv-id">${ligneR('Adresse', `<span class="mono">${h(m.hote)}${m.ip ? ` (${h(m.ip)})` : ''}:${m.port}</span>`)}${ligneR('Système', h(m.os))}${ligneR('Route', h(routeM(m)))}
        ${ligneR('Accès', h(proprio))}${ligneR('Mika', `${niveau(m.mika)}${aMoi(m) ? '' : ` <small class="muted">réglé par ${h(A.who(m.proprio).court)}</small>`}`)}</div>
      ${o.length || der ? `<div class="list-head">Sessions${o.length ? `<span class="tag ok sv-lh-tag"><i class="sv-dot"></i>${o.length} ouverte${o.length > 1 ? 's' : ''}</span>` : ''}<span class="grow"></span><button class="btn text sm" type="button" data-sv-remplace="${lien(m.cle, 'sessions')}">Toutes</button></div>
        ${o.map(ouverte).join('')}${der ? fermee(der) : ''}` : ''}
      <div class="list-head">Ce qui s'y passe</div>${activite(m)}`;
  }

  function ongletSessions(m) {
    const note = !aMoi(m) ? `<p class="note">${ico('info', 'xs')} Tu vois tes sessions sur cette machine ; ${h(A.who(m.proprio).court)}, sa propriétaire, voit toutes celles qui y ont eu lieu.</p>` : '';
    return `${outilsSessions(m.cle)}${note}<div data-sv-slist="${m.cle}">${listeSessions(m.cle)}</div>`;
  }

  function ongletProcedures(m) {
    if (!m.procedures.length) {
      return `<div class="cx-empty">${ico('list-check')}<b>Aucune procédure</b><p>Une procédure est une suite de commandes nommée (« Mettre à jour », « Redémarrer nginx »), écrite par toi ou proposée par Mika, puis validée. Elle se lance à la demande, ou à l'heure que tu lui donnes.</p>
        ${m.jamais && !ST.confirmee ? '' : `<button class="btn tonal sm" type="button" data-snack="Maquette : une procédure neuve, son nom et ses commandes">${ico('plus')}Nouvelle procédure</button>`}</div>`;
    }
    const l = [...aValider(m), ...m.procedures.filter((p) => p.etat !== 'proposee')];
    return `<div class="list-head">Ses procédures<button class="btn text sm" type="button" data-snack="Maquette : une procédure neuve, son nom et ses commandes">${ico('plus')}Nouvelle</button></div>
      ${l.map((p) => `<button class="li sv-pli${p.etat === 'proposee' ? ' her' : ''}" type="button" data-go="${lien(m.cle, 'procedures', p.id)}"><span class="lead sv-lead${p.etat === 'proposee' ? ' mk' : ''}">${ico(p.etat === 'proposee' ? 'sparkle' : 'list-check')}</span>
        <span class="txt"><b>${h(p.nom)}</b><small class="two">${p.etat === 'proposee' ? `proposée par Mika ${h(p.le)} · ${h(p.gain.split(' (')[0])}` : h(p.quand)}</small></span>
        <span class="trail">${p.etat === 'proposee' ? '<span class="tag mk">à valider</span>' : '<span class="tag ok">validée</span>'}<span>${p.etapes.length} étape${p.etapes.length > 1 ? 's' : ''}</span></span></button>`).join('')}
      <p class="note cf-pied">${ico('info', 'xs')}<span>Une procédure validée part comme un tout : tu ne valides pas chaque commande. Une commande changée se revalide. Pas de veille : Mika ne lance rien pour surveiller la machine.</span></p>`;
  }

  /* Accès : les comptes, les routes, la clé d'hôte, ce que Mika peut y faire et les commandes sensibles, les partages. */
  function ongletAcces(m) {
    const moi = aMoi(m), admin = moi || m.droit === 'administrer';
    const n = m.mika;
    const sens = [...S.SENSITIVE.map(([c, d]) => [c, d, '']), ...m.sensibles.plus.map(([c, d]) => [c, d, 'ici'])];
    const comptes = m.comptes.map((c) => {
      const tags = `${c.reserve ? `<span class="tag warn">${ico('user')}réservé aux personnes</span>` : ''}${c.pourMika ? `<span class="tag mk">${c.id === 'mika' ? 'son compte' : 'Mika s\'en sert'}</span>` : ''}`;
      const sec = c.chezLea ? `${ico('lock', 'xxs')} ${h(c.secret)} · tu t'en sers sans la voir` : `${c.sorte === 'ssh' ? 'clé SSH' : 'mot de passe'} « ${h(c.secret)} »${c.sudo ? ` · sudo : « ${h(c.sudo)} »` : ''}`;
      return `<button class="li sv-cpt" type="button"${c.coffre ? ` data-go="#coffre/cat-serveurs/${h(c.coffre)}"` : ''}><span class="lead box">${ico(c.sorte === 'ssh' ? 'terminal' : 'lock')}</span>
        <span class="txt"><b class="sv-cpt-id"><code>${h(c.id)}</code>${tags}</b><small class="two">${sec}</small><small>${h(c.note ? c.note + ' · ' : '')}dernier usage : ${h(c.usage)}</small></span>${c.coffre ? ico('chev-right', 'sm') : ''}</button>`;
    }).join('');
    const routes = m.routes[0][0] === 'rebond'
      ? `<div class="set-row"><span class="lead-i">${ico('link')}</span><span class="txt"><b>Rebond par ${h(m.routes[0][1])}</b><small>à travers la connexion à « ${h(machine(m.routes[0][1]).nom)} » (${h(m.routes[0][2])}), comme <code>ssh -J</code></small></span>${A.sw(true, admin ? '' : 'disabled')}</div>
        <div class="set-row"><span class="lead-i">${ico('server')}</span><span class="txt"><b>Par le serveur</b><small>${h(m.hote)} n'en est pas joignable</small></span>${A.sw(false, admin ? '' : 'disabled')}</div>`
      : `<div class="set-row"><span class="lead-i">${ico('server')}</span><span class="txt"><b>Par le serveur</b><small>une connexion directe depuis le serveur de Mika${m.prive ? ` · ${h(m.hote)} est une adresse locale : permis parce que tu es opérateur` : ''}</small></span>${A.sw(true, admin ? '' : 'disabled')}</div>`;
    const hk = m.hostkey || (ST.confirmee && m.hostkeyVue ? { ...m.hostkeyVue, confirmee: 'aujourd\'hui à 14:20 par toi' } : null);
    const cleHote = hk ? `<div class="set-group"><div class="sv-fp-row"><span class="tag">${h(hk.algo)}</span><code>${h(hk.fp)}</code>${A.act('copy', 'Copier l\'empreinte', 'data-snack="Empreinte copiée"')}</div></div>
        <p class="note">${ico('shield-check', 'xxs')} Confirmée ${h(hk.confirmee)}. Si elle change, la connexion est refusée et ${moi ? 'tu es prévenu' : `${h(A.who(m.proprio).court)} est prévenue`} ; Mika ne la confirme jamais.${admin ? ' <button class="cf-lien sv-danger" type="button" data-snack="Maquette : la clé repasserait « à confirmer » à la prochaine connexion">Oublier cette clé</button>' : ''}</p>`
      : `<div class="sv-alerte warn">${ico('fingerprint', 'sm')}<div class="grow"><b>Pas encore confirmée</b><p>Elle le sera à ta première connexion.</p><div class="btns end"><button class="btn tonal sm" type="button" data-go="#serveurs/terminal/${m.cle}">Se connecter</button></div></div></div>`;
    const mika = moi
      ? `<div class="cf-niveaux" role="radiogroup" aria-label="Ce que Mika peut y faire">${S.LEVELS.map(([k, lib, i]) => `<button type="button" class="cf-nv${k === n ? ' on' : ''}" data-sv-niv="${k}" role="radio" aria-checked="${k === n}">${ico(i, 'sm')}<span>${h(lib)}</span></button>`).join('')}</div>
        <p class="cf-explique" data-sv-explique>${h(LV[n][3])}</p>`
      : `<p>Réglé par ${h(A.who(m.proprio).court)} : ${niveau(n)}. ${h(LV[n][3])}</p><p class="muted">C'est la propriétaire qui décide ce que Mika fait de sa machine, même quand tu l'administres.</p>`;
    const partages = m.partages.length
      ? `<div class="set-group">${m.partages.map(([q, d, c]) => `<div class="li sv-part">${av(q)}<span class="txt"><b>${h(q === 'adrien' ? 'Toi' : A.who(q).nom)}</b><small>${h(c)}</small></span>
          ${moi ? `<button class="btn text sm" type="button" data-menu="sv-droit">${d === 'administrer' ? 'Administrer' : 'Se connecter'}${ico('chev-down')}</button>` : `<span class="tag pc">${d === 'administrer' ? 'Administrer' : 'Se connecter'}</span>`}</div>`).join('')}</div>`
      : '<p class="note" style="padding:4px 28px 0">Personne d\'autre que toi.</p>';
    return `<div class="set-h sv-set-h">Comptes<span class="sv-lh-n">${m.comptes.length}</span>${admin ? `<button class="btn text sm" type="button" data-go="#serveurs/modifier/${m.cle}">${ico('plus')}Ajouter</button>` : ''}</div>
      <div class="set-group">${comptes}</div>
      <p class="note">${ico('lock', 'xxs')} Le secret vient du coffre${m.proprio === 'lea' ? ' de Léa' : ''} : le bastion s'authentifie, personne ne le tape${m.proprio === 'lea' ? ', et tu ne le vois jamais' : ''}.</p>
      <div class="set-h">Routes</div><div class="set-group">${routes}</div>
      <p class="note">D'elle-même, Mika ne part que par ces routes, ou par une session que tu as ouverte, tant qu'elle reste ouverte.</p>
      <div class="set-h">Clé d'hôte</div>${cleHote}
      <div class="cf-mika sv-acc-mika"><div class="cf-mika-h">${ico('sparkle', 'sm')}Ce que Mika peut y faire</div>${mika}
        <div class="sv-sens"><div class="sv-sens-h"><b>Commandes sensibles</b><small>toujours sur ${moi ? 'ton accord' : `l'accord de ${h(A.who(m.proprio).court)}`}, sur une carte qui n'offre que Accorder ou Refuser</small></div>
          <div class="sv-sens-l">${sens.map(([c, d, o]) => `<span class="sv-sens-c${o ? ' ici' : ''}" title="${h(d)}"><code>${h(c)}</code>${o ? '<small>ici</small>' : ''}</span>`).join('')}${moi ? `<button class="sv-sens-c plus" type="button" data-snack="Maquette : un motif de plus, pour cette machine">${ico('plus', 'xxs')}Ajouter</button>` : ''}</div>
          <p class="muted">Même au niveau « Seule », et même pendant 30 min accordées. C'est un filet, pas une garantie : la vraie limite est le compte que ${moi ? 'tu lui donnes' : `${h(A.who(m.proprio).court)} lui donne`}${m.comptes.some((c) => c.id === 'mika') ? ' (ici, <code>mika</code>, sudo limité aux services)' : ''}. La liste par défaut : <button class="cf-lien" type="button" data-go="#parametres/serveurs/sensibles">Paramètres › Serveurs</button>.</p></div></div>
      <div class="set-h sv-set-h">Partages<span class="sv-lh-n">${m.partages.length}</span>${moi ? `<button class="btn text sm" type="button" data-sheet="sv-partager">${ico('user-plus')}Partager</button>` : ''}</div>${partages}
      <p class="note">Se connecter : ouvrir un terminal sur le compte partagé, sans jamais voir son secret. Administrer : en plus, régler les comptes et les procédures. Ni l'un ni l'autre ne donne les sessions des autres, ni la décision sur un accord de Mika.</p>`;
  }

  const ONGLETS = [['apercu', 'Aperçu'], ['sessions', 'Sessions'], ['procedures', 'Procédures'], ['acces', 'Accès']];
  function vueMachine(k, onglet, feuille) {
    const m = machine(k);
    if (!m) return vueListe();
    const n = { procedures: aValider(m).length };
    const tabs = `<nav class="tabs sv-ftabs">${ONGLETS.map(([o, lib]) => `<button type="button" data-sv-remplace="${lien(k, o)}" class="${o === onglet ? 'on' : ''}">${h(lib)}${n[o] ? `<span class="cnt mk" title="${n[o]} à valider">${n[o]}</span>` : ''}</button>`).join('')}</nav>`;
    const corps = { apercu, sessions: ongletSessions, procedures: ongletProcedures, acces: ongletAcces }[onglet](m);
    const lienTerm = ouvertes(k).some((s) => s.qui === 'adrien');
    const attendCle = !m.hostkey && !ST.confirmee;
    const fab = ['apercu', 'sessions'].includes(onglet) ? `<button class="fab" type="button" data-go="#serveurs/terminal/${k}">${ico(attendCle ? 'fingerprint' : 'terminal')}${lienTerm ? 'Ouvrir le terminal' : 'Se connecter'}</button>` : '';
    const actions = [];
    if (aMoi(m) || m.droit === 'administrer') actions.push(A.act('pen', 'Modifier', `data-go="#serveurs/modifier/${k}"`));
    actions.push(A.act('more', 'Plus', 'data-menu="sv-fiche"'));
    return {
      nav: nav(), back: '#serveurs', cls: 'sv-fiche',
      html: `${A.top({ back: true, title: h(m.nom), sub: `${h(k)} · ${h(m.os)}${attendCle ? ' · clé d\'hôte à confirmer' : ''}`, small: true, face: false, actions })}${tabs}
        <div class="body" data-sv-machine="${k}" style="padding-bottom:${fab ? 88 : 24}px">${corps}</div>${fab}`,
      notes: notesMachine(m, onglet),
      after() { if (feuille === 'partager') A.sheets['sv-partager'](); },
    };
  }
  function notesMachine(m, onglet) {
    const titre = `Serveurs · ${h(m.nom)} · ${{ apercu: 'Aperçu', sessions: 'Sessions', procedures: 'Procédures', acces: 'Accès' }[onglet]} (proposé)`;
    if (onglet === 'sessions') return { titre, reprend: ['Les sessions de cette machine, la recherche dans ses commandes, les puces par personne.', !aMoi(m) ? 'Une machine de Léa que tu administres : tu n\'y vois que tes sessions ; Administrer ne donne pas celles des autres (ADR 0331).' : 'Ses sessions à toi, celles de Mika et celles de Léa, à qui tu la partages.'], trancher: [] };
    if (onglet === 'procedures') {
      return { titre, reprend: ['Ses procédures : celle que Mika propose d\'abord (rose, « à valider »), puis les validées et quand elles partent. Une procédure s\'ouvre en page.', 'Pas de veille : une procédure ne surveille rien ; elle se lance à la demande ou à l\'heure que tu lui donnes (ADR 0333).'],
        trancher: ['Écrire une procédure sur le téléphone (ici, « Nouvelle »), ou seulement la valider, la lancer et la relire, l\'écriture restant au web ?'] };
    }
    if (onglet === 'acces') {
      return { titre, reprend: [
        'Les comptes : l\'identifiant, l\'entrée du coffre qui porte le secret (elle s\'y ouvre), « réservé aux personnes » (Mika ne s\'en sert jamais), le dernier usage. Le secret ne vient jamais au téléphone.',
        'Les routes : par le serveur, ou par rebond (build, par vps). Une adresse locale par le serveur est permise parce que tu es opérateur (ADR 0331).',
        'La clé d\'hôte et son empreinte ; « Oublier cette clé » la remet à confirmer. Mika ne la confirme jamais.',
        '<b>Ce que Mika peut y faire</b> : les quatre niveaux en tuiles 2 × 2 (celles du Coffre), et les commandes sensibles, toujours sur ta carte, même « Seule », même pendant 30 min accordées ; celles ajoutées pour cette machine sont marquées « ici ».',
        'Les partages : Se connecter ou Administrer, entre personnes qui ont un compte. « Partager » ouvre une feuille.'],
      trancher: ['Les quatre niveaux de Mika en tuiles (ici, comme le Coffre), ou en liste de quatre lignes qui disent chacune leur phrase ?'] };
    }
    return { titre, reprend: [
      'L\'Aperçu du web : ce que Mika propose (la procédure de 13:07), à quoi sert la machine (ce que Mika en lit), son adresse, sa route, son accès, le niveau de Mika.',
      'Ses sessions : celles ouvertes (la tienne, où Mika rebondit ; celle de Léa sur nas, à relire jusqu\'à sa dernière minute, ou à fermer par ⋮), puis la dernière, à rejouer.',
      '<b>Ce qui s\'y passe</b>, commande par commande : qui, d\'où, la commande, ce qui en est sorti, et l\'issue (accordée, en attente, refusée, injection). Toucher une ligne rejoue sa session.',
      'Le bouton flottant ouvre le terminal (« Ouvrir le terminal » quand le tien est déjà ouvert sur le serveur, « Se connecter » sinon). ✎ : modifier la machine ; ⋮ : partager, les clés, oublier la clé d\'hôte.'],
    trancher: ['« Ce qui s\'y passe » sous l\'Aperçu (ici, comme le web), ou dans l\'onglet Sessions, l\'Aperçu restant court ?'] };
  }

  // ── Une procédure, en page ────────────────────────────────────────────
  function vueProcedure(k, id) {
    const m = machine(k), p = m && m.procedures.find((y) => y.id === id);
    if (!p) return vueMachine(k, 'procedures');
    const prop = p.etat === 'proposee';
    const pied = prop
      ? `<div class="bottom-actions"><button class="btn text danger fit" type="button" data-sv-proc="refusee">Refuser</button><button class="btn tonal" type="button" data-sv-proc="validee">Valider</button><button class="btn filled" type="button" data-sv-proc="lancee">${ico('play')}Valider et lancer</button></div>`
      : `<div class="bottom-actions"><button class="btn outlined" type="button" data-snack="Maquette : la procédure en modification ; une commande changée se revalide">${ico('pen')}Modifier</button><button class="btn filled" type="button" data-sv-proc="lancee">${ico('play')}Lancer</button></div>`;
    const histo = p.histo.length ? p.histo.map(([t, q, txt, is, sid]) => `<button class="li sv-sli${q === 'mika' ? ' her' : ''}" type="button"${sid ? ` data-go="#serveurs/session/${sid}"` : ''}><span class="lead">${quiAv(q, 'sm')}</span><span class="txt"><b>${h(t)}</b><small>${h(txt)}</small></span>
        <span class="trail"><span class="tag ${is === 'ok' ? 'ok' : 'danger'}">${is === 'ok' ? 'code 0' : 'échec'}</span>${sid ? ico('play', 'sm') : ''}</span></button>`).join('') : '<p class="note" style="padding:4px 16px">Jamais lancée.</p>';
    return {
      nav: nav(), back: lien(k, 'procedures'), cls: 'sv-proc',
      html: `${A.top({ back: true, title: h(p.nom), sub: `${h(k)} · ${prop ? 'proposée par Mika · à valider' : 'validée'}`, small: true, face: false, actions: [A.act('more', 'Plus', 'data-menu="sv-proc"')] })}
        <div class="body" style="padding-bottom:16px">
          ${prop ? `<div class="cf-mika sv-pourquoi"><div class="cf-mika-h">${A.face(28)}<span>Pourquoi elle la propose</span></div><p>${h(p.pourquoi)} Elle ${h(p.gain)}.</p><p class="muted">Proposée ${h(p.le)}, dans le chat : <button class="cf-lien" type="button" data-go="#chat/serveurs">son message</button>.</p></div>` : ''}
          <div class="list-head">Les étapes<span class="sv-lh-sub">compte <code>${h(p.compte)}</code></span></div>
          <ol class="sv-steps">${p.etapes.map(([c, sudo, inj], i) => `<li><i>${i + 1}</i><div class="grow"><pre class="sv-code"><span class="st-d">$ </span>${h(c)}</pre>
            ${sudo || inj ? `<div class="sv-step-t">${sudo ? '<span class="tag">par sudo</span>' : ''}${inj ? `<span class="tag pc">${ico('key')}injecte « ${h(inj)} »</span>` : ''}</div>` : ''}</div></li>`).join('')}</ol>
          <p class="note">${prop ? 'Une fois validée, elle se lance sur un seul accord (Mika est « Sur ton accord » ici). Si tu la modifies, c\'est ta version qu\'on valide.' : `${h(p.quand)}. Une procédure validée part comme un tout : tu ne valides pas chaque commande.`}</p>
          <div class="list-head">Historique</div>${histo}
        </div>${pied}`,
      notes: { titre: `Serveurs · Procédure « ${h(p.nom)} » (proposé)`,
        reprend: prop ? [
          'La procédure que Mika propose, en page : pourquoi (le disque à 92 %, 34 images de plus de 30 jours), ce qu\'elle gagnerait, ses étapes telles qu\'elles partiront, le compte.',
          'En bas : Refuser · Valider · <b>Valider et lancer</b>. ✎ (dans ⋮) : la modifier ; c\'est alors ta version qu\'on valide.',
          'Une procédure n\'est pas une veille : elle part à la demande, ou à l\'heure que tu lui donnes.']
          : ['Une procédure validée : ses étapes (par sudo, sur le compte de Mika), quand elle part (seule chaque nuit à 03:00), son historique ; chaque lancement se rejoue.', 'En bas : Modifier · Lancer.'],
        trancher: prop ? ['Trois boutons en bas (ici), ou « Valider » seul, le lancement se proposant ensuite dans une feuille ?'] : [] },
    };
  }

  // ── Déclarer, modifier une machine (en page) ──────────────────────────
  const SECRETS = ['NAS · adrien', 'NAS · mika', 'NAS · root', 'NAS · lea', 'VPS · deploy', 'VPS · sudo deploy', 'VPS · root', 'Build · ci', 'Pi · pi'];
  let formMika = null;
  function vueForm(k) {
    const m = k ? machine(k) : null;
    const e = m || { nom: '', cle: '', hote: '', port: 22, sert: '', tags: [], comptes: [{ id: '', sorte: 'ssh', secret: '' }], routes: [['serveur']], mika: 'connait' };
    if (!formMika || formMika.k !== (k || '')) formMika = { k: k || '', v: e.mika };
    const compte = (c, i) => `<div class="sv-f-cpt">${tf('Identifiant', `<input class="mono" value="${h(c.id)}" placeholder="deploy, pi…" autocapitalize="none">`)}
      <button type="button" class="tf cf-tf cf-tf-btn" data-sheet="sv-f-secret" data-sv-i="${i}"><span>Son secret, dans ton coffre</span><span class="row">${ico(c.sorte === 'ssh' ? 'terminal' : 'lock', 'sm')}<b data-sv-secret="${i}">${h(c.secret || 'Choisir une entrée')}</b><span class="grow"></span>${ico('chev-down', 'sm')}</span></button>
      <label class="row sv-f-res">${A.sw(c.reserve)}<span class="grow">Réservé aux personnes<small>Mika ne s'en sert jamais</small></span>${A.act('x', 'Retirer ce compte', 'data-snack="Maquette : le compte serait retiré"')}</label></div>`;
    return {
      nav: nav(), back: m ? lien(k) : '#serveurs', cls: 'cf-formscr',
      html: `<header class="top cf-ftop"><button class="ibtn" type="button" data-back aria-label="Fermer sans enregistrer">${ico('x')}</button><div class="t-title sm"><b class="ellipsis">${m ? `Modifier « ${h(m.nom)} »` : 'Déclarer une machine'}</b></div>
          <button class="btn filled sm cf-save" type="button" data-sv-f-ok="${m ? `« ${h(m.nom)} » enregistrée` : 'Machine déclarée : connecte-toi pour confirmer sa clé d\'hôte'}">${m ? 'Enregistrer' : 'Déclarer'}</button></header>
        <div class="body cf-form sv-form">
          ${tf('Nom', `<input value="${h(e.nom)}" placeholder="Le NAS, le VPS du site…">`)}
          <div>${tf('Clé pour le code', `<input class="mono" value="${h(e.cle)}" placeholder="prod, nas" autocapitalize="none">`)}<p class="note cf-aide-champ">Courte, sans espace : Mika et les apps la nomment ainsi.</p></div>
          <div class="sv-f-adr">${tf('Adresse', `<input class="mono" value="${h(e.hote)}" placeholder="vps.exemple.net" autocapitalize="none">`)}${tf('Port', `<input class="mono" value="${e.port}" inputmode="numeric">`)}</div>
          ${m ? '' : `<p class="note cf-aide-champ">${ico('info', 'xxs')} Une adresse locale (192.168…, 10…) par le serveur est réservée aux opérateurs : tu l'es.</p>`}
          <div>${tf('À quoi elle sert', `<textarea rows="3" placeholder="Héberge le site ; ne jamais toucher à /srv/photos…">${h(e.sert)}</textarea>`, 'cf-tf-mk')}<p class="note cf-aide-champ">Ce que Mika en lit, 300 caractères au plus.</p></div>
          <div class="sv-f-tags"><span class="sv-f-lab">Étiquettes</span><div class="chips">${e.tags.map((t) => `<span class="chip on">${h(t)}${ico('x', 'xs')}</span>`).join('')}<button type="button" class="chip" data-snack="Maquette : une étiquette de plus">${ico('plus', 'xs')}Ajouter</button></div></div>
          <div class="list-head cf-fh">Comptes<button class="btn text sm" type="button" data-snack="Maquette : un compte de plus (identifiant, entrée du coffre)">${ico('plus')}Un compte</button></div>
          ${e.comptes.map(compte).join('')}
          <button class="btn tonal sm sv-f-gen" type="button" data-sheet="sv-generer">${ico('key')}Générer une clé SSH</button>
          <div class="list-head cf-fh">Routes permises</div>
          <div class="set-group sv-f-routes"><div class="set-row"><span class="txt"><b>Par le serveur de Mika</b></span>${A.sw(e.routes[0][0] === 'serveur')}</div>
            <div class="set-row"><span class="txt"><b>Rebond par une machine</b><small>${e.routes[0][0] === 'rebond' ? `par ${h(e.routes[0][1])}` : 'vps, nas…'}</small></span>${A.sw(e.routes[0][0] === 'rebond')}</div></div>
          <div class="cf-mika"><div class="cf-mika-h">${ico('sparkle', 'sm')}Ce que Mika peut y faire</div>
            <div class="cf-niveaux" role="radiogroup">${S.LEVELS.map(([lk, lib, i]) => `<button type="button" class="cf-nv${lk === formMika.v ? ' on' : ''}" data-sv-fniv="${lk}" role="radio" aria-checked="${lk === formMika.v}">${ico(i, 'sm')}<span>${h(lib)}</span></button>`).join('')}</div>
            <p class="cf-explique" data-sv-explique>${h(LV[formMika.v][3])}</p></div>
          <p class="note cf-pied">${ico('lock', 'xs')}<span>${m ? 'Changer un compte ou une route vaut pour les prochaines connexions.' : 'La clé d\'hôte se confirme à la première connexion, par toi.'}</span></p>
        </div>`,
      notes: { titre: `Serveurs · ${m ? 'Modifier une machine' : 'Déclarer une machine'} (proposé)`,
        reprend: ['La fenêtre du web en plein écran, comme le formulaire du Coffre : ✕ ferme sans rien garder, le bouton en haut à droite enregistre.',
          'Le nom, la clé pour le code, l\'adresse et le port, « À quoi elle sert » (en rose : c\'est ce que Mika en lit), les étiquettes.',
          'Les comptes : un identifiant et une entrée du coffre, choisie dans une feuille (jamais un secret tapé ici), « Réservé aux personnes ». « Générer une clé SSH » ouvre sa feuille.',
          'Les routes, puis ce que Mika peut y faire : les quatre niveaux.'],
        trancher: ['Déclarer une machine depuis le téléphone (ici), ou seulement depuis le web, le téléphone servant à s\'y connecter ?'] },
    };
  }

  // ── L'écran et ses routes ─────────────────────────────────────────────
  A.ecran('serveurs', (args) => {
    UI.lireEtats(args);
    const [a, b, c, d] = args;
    if (a === 'terminal') return UI.vueTerminal(args);
    if (a === 'session') return UI.vueLecteur(args) || vueSessions();
    if (a === 'sessions') return vueSessions(b === 'cherche' ? (c || '') : null);
    if (a === 'machine' && b) {
      if (c === 'procedures' && d) return vueProcedure(b, d);
      const onglet = ['sessions', 'procedures', 'acces'].includes(c) ? c : 'apercu';
      return vueMachine(b, onglet, args.includes('partager') ? 'partager' : null);
    }
    if (a === 'declarer') return vueForm(null);
    if (a === 'modifier' && b && machine(b)) return vueForm(b);
    if (a === 'cle') return vueListe(b === 'importer' ? 'importer' : b === 'generee' ? 'generee' : 'generer');
    return vueListe(['vide', 'tiroir'].includes(a) ? a : null);
  });

  // ── Les feuilles, menus et fenêtres ───────────────────────────────────
  const courante = () => machine((document.querySelector('[data-sv-machine]') || {}).dataset?.svMachine) || machine((decodeURIComponent(location.hash).match(/^#serveurs\/(?:machine|modifier)\/([^/]+)/) || [])[1]);
  A.menus['sv-liste'] = () => [{ ico: 'key', l: 'Générer une clé SSH', sheet: 'sv-generer' }, { ico: 'upload', l: 'Importer une clé SSH', sheet: 'sv-importer' },
    { ico: 'settings', l: 'Paramètres › Serveurs', go: '#parametres/serveurs' }];
  A.menus['sv-fiche'] = () => {
    const m = courante() || machine('vps');
    const l = [{ ico: 'terminal', l: 'Ouvrir un terminal', go: `#serveurs/terminal/${m.cle}` }];
    if (aMoi(m)) l.push({ ico: 'user-plus', l: 'Partager', sheet: 'sv-partager' });
    l.push({ ico: 'key', l: 'Générer une clé SSH', sheet: 'sv-generer' });
    if (m.hostkey && (aMoi(m) || m.droit === 'administrer')) l.push('-', { ico: 'fingerprint', l: 'Oublier la clé d\'hôte', snack: 'Maquette : la clé repasserait « à confirmer » à la prochaine connexion', cls: 'danger' });
    if (aMoi(m)) {
      if (!m.hostkey) l.push('-');
      l.push({ ico: 'trash', l: 'Retirer la machine', snack: 'Maquette : après confirmation, ses comptes, partages, procédures, sessions et écrans s\'effaceraient ; les entrées du coffre restent', cls: 'danger' });
    }
    return l;
  };
  A.menus['sv-autre'] = () => [{ ico: 'history', l: 'Relire jusqu\'à 14:19', go: '#serveurs/session/nas-1350' }, '-', { ico: 'x', l: 'Fermer sa session', dialog: 'sv-fermer-lea', cls: 'danger' }];
  A.menus['sv-droit'] = () => [{ ico: 'terminal', l: 'Se connecter', snack: 'Elle peut se connecter, sans voir le secret' }, { ico: 'settings', l: 'Administrer', snack: 'Elle peut aussi régler les comptes et les procédures' }, '-', { ico: 'x', l: 'Retirer le partage', snack: 'Maquette : Léa ne pourrait plus s\'y connecter ; ses sessions restent', cls: 'danger' }];
  A.menus['sv-proc'] = () => [{ ico: 'pen', l: 'Modifier', snack: 'Maquette : la procédure en modification ; une commande changée se revalide' }, { ico: 'clock', l: 'Lui donner une heure', snack: 'Maquette : chaque jour à…, chaque semaine le…' }, '-', { ico: 'trash', l: 'Supprimer', snack: 'Maquette : la procédure serait supprimée ; son historique reste', cls: 'danger' }];

  A.sheets['sv-partager'] = () => {
    const m = courante() || machine('nas');
    const gens = Object.entries(A.D.personnes).filter(([q, p]) => p.compte && q !== 'adrien');
    const deja = (q) => m.partages.find(([x]) => x === q);
    A.sheet(`Partager « ${h(m.nom)} »`, `<div class="list-head">Avec</div>
      ${gens.length ? gens.map(([q, p]) => `<label class="li${deja(q) ? ' sv-off' : ''}">${av(q)}<span class="txt"><b>${h(p.nom)}</b><small>${deja(q) ? `déjà · ${h(deja(q)[2])}` : h(p.lien || '')}</small></span><input type="radio" name="sv-qui"${deja(q) ? ' disabled' : ''}></label>`).join('') : ''}
      <p class="note" style="padding:2px 24px 8px">Seulement les personnes qui ont un compte.</p>
      <div class="sv-sh-form">${tf('Sur le compte', `<span class="row"><b class="mono grow">${h((m.comptes.find((c) => !c.reserve && c.id !== 'mika' && !m.partages.some(([, , t]) => t.endsWith(' ' + c.id))) || m.comptes[0]).id)}</b>${ico('chev-down', 'sm')}</span>`, 'cf-tf-btn')}
        <p class="note cf-aide-champ">Le plus sûr : un compte à elle sur la machine, déclaré d'abord dans Comptes.</p>
        <div class="seg" data-seg role="group" aria-label="Ce qu'elle peut"><button type="button" aria-pressed="true">Se connecter</button><button type="button" aria-pressed="false">Administrer</button></div>
        <p class="note cf-aide-champ">Elle se connecte sans jamais voir le secret du compte. Ses sessions s'enregistrent ; tu peux les relire, la machine est à toi.</p>
        <button class="btn filled block" type="button" data-close data-snack="Maquette : partagée ; elle la verra dans ses Serveurs">${ico('user-plus')}Partager</button></div>`);
  };
  A.sheets['sv-f-secret'] = (b) => {
    const i = b && b.dataset ? b.dataset.svI : '0';
    const cur = (document.querySelector(`[data-sv-secret="${i}"]`) || {}).textContent;
    A.sheet('Une entrée de ton coffre', `<p class="note" style="padding:0 24px 6px">Catégorie « Serveurs » d'abord. Le secret reste dans le coffre : la machine renvoie à l'entrée.</p>
      ${SECRETS.map((s) => `<button class="li${s === cur ? ' sel' : ''}" type="button" data-sv-secretset="${i}:${h(s)}"><span class="lead"><span class="cf-av sm" style="--c:var(--cf-ardoise)">${ico(/root|sudo|Pi/.test(s) ? 'lock' : 'terminal', 'sm')}</span></span><span class="txt"><b>${h(s)}</b><small>${/root|sudo|Pi/.test(s) ? 'mot de passe' : 'clé SSH'}</small></span>${s === cur ? ico('check') : ''}</button>`).join('')}
      <div style="padding:8px 24px 0"><button class="btn tonal block" type="button" data-sheet="sv-generer">${ico('key')}Générer une clé SSH</button></div>`);
  };
  A.sheets['sv-generer'] = () => A.sheet('Générer une clé SSH', `<div class="sv-sh-form">
      ${tf('Son nom dans le coffre', '<input value="Pi · pi" placeholder="NAS · mika">')}
      <div class="seg" data-seg role="group" aria-label="Sorte"><button type="button" aria-pressed="true">Ed25519</button><button type="button" aria-pressed="false">RSA 4096</button></div>
      <p class="note cf-aide-champ">Ed25519, sauf pour une très vieille machine.</p>
      <label class="set-row sv-sh-sw"><span class="txt"><b>Une phrase de passe en plus</b><small>Rarement utile : la clé ne quitte jamais le serveur. Elle serait gardée avec elle, dans le coffre.</small></span>${A.sw(false)}</label>
      <p class="note cf-aide-champ">${ico('lock', 'xxs')} Générée sur le serveur et rangée dans ton coffre (catégorie « Serveurs »). La clé privée n'en sort jamais : ni ce téléphone ni Mika ne la voient.</p>
      <button class="btn filled block" type="button" data-sheet="sv-generee">${ico('key')}Générer</button></div>`);
  A.sheets['sv-generee'] = () => A.sheet('', `<div class="sv-sh-form">
      <div class="sv-gen-ok">${ico('check-circle')}<div><b>« Pi · pi » est dans ton coffre</b><small class="mono">Ed25519 · SHA256:Lq8Vn3Bw7Hs1Jd5Fg9Ye2Up6Io0Et4Ra8Tq2Lm5Zx1</small></div></div>
      <div class="sv-f-lab">Sa clé publique, à poser sur la machine</div>
      <pre class="sv-code sv-pub">ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIH5Up9Io2Et6Ra0Tq3Lm7Zx1Kc4Vn8Bw2Hs6Jd9Fg3Ye pi@pi (bastion de Mika)</pre>
      <button class="btn tonal block" type="button" data-snack="Clé publique copiée">${ico('copy')}Copier la clé publique</button>
      <div class="sv-f-lab">Pour la poser, sur la machine, avec le compte voulu</div>
      <pre class="sv-code"><span class="st-d">$ </span>echo 'ssh-ed25519 AAAAC3Nz…Fg3Ye pi@pi (bastion de Mika)' &gt;&gt; ~/.ssh/authorized_keys</pre>
      <div class="btns"><button class="btn text sm" type="button" data-snack="Commande copiée">${ico('copy')}Copier la commande</button><button class="btn text sm" type="button" data-snack="Maquette : la partager vers une autre app (Android)">${ico('share')}Envoyer</button></div>
      <div class="btns end"><button class="btn text" type="button" data-close data-go="#coffre/cat-serveurs">${ico('key')}Dans le coffre</button><button class="btn filled" type="button" data-close>Fini</button></div></div>`);
  A.sheets['sv-importer'] = () => A.sheet('Importer une clé SSH', `<div class="sv-sh-form">
      ${tf('Son nom dans le coffre', '<input value="" placeholder="VPS · deploy">')}
      <button class="btn tonal block" type="button" data-snack="Maquette : le sélecteur de fichiers d'Android (id_ed25519)">${ico('upload')}Choisir le fichier de la clé privée</button>
      ${tf('ou la coller ici', '<textarea rows="3" class="mono" placeholder="-----BEGIN OPENSSH PRIVATE KEY-----"></textarea>')}
      <label class="set-row sv-sh-sw"><span class="txt"><b>Elle a une phrase de passe</b><small>Gardée avec la clé, scellée.</small></span>${A.sw(false)}</label>
      <p class="note cf-aide-champ">${ico('lock', 'xxs')} Rangée dans ton coffre (« Serveurs »), puis effacée de ce téléphone. Le serveur en tire la clé publique et l'empreinte.</p>
      <button class="btn filled block" type="button" data-close data-snack="Maquette : la clé est dans ton coffre, scellée">Importer</button></div>`);

  // ── Les gestes ────────────────────────────────────────────────────────
  function majListe(root, cle) {
    const l = (root || document).querySelector(`[data-sv-slist="${cle || ''}"]`);
    if (l) l.innerHTML = `${!cle && !etat.q.trim() ? essais() : ''}${listeSessions(cle || null)}`;
  }
  document.addEventListener('click', (e) => {
    const t = e.target;
    let x;
    if ((x = t.closest('[data-sv-filtre]'))) { etat.filtre = x.dataset.svFiltre; A.render(); return; }
    if ((x = t.closest('[data-sv-qui]'))) {
      etat.qui = x.dataset.svQui;
      const l = document.querySelector('#app [data-sv-slist]');
      x.parentNode.querySelectorAll('[data-sv-qui]').forEach((c) => { const on = c === x; c.classList.toggle('on', on); const i = c.querySelector('.ico'); if (i) i.remove(); if (on) c.insertAdjacentHTML('afterbegin', ico('check', 'xs')); });
      if (l) majListe(document, l.dataset.svSlist);
      return;
    }
    if ((x = t.closest('[data-sv-essai]'))) {
      etat.q = x.dataset.svEssai;
      const i = document.querySelector('#app [data-sv-q]');
      if (i) i.value = etat.q;
      majListe(document, i ? i.dataset.svQ : '');
      return;
    }
    if ((x = t.closest('[data-sv-niv]'))) {
      const m = courante();
      if (!m) return;
      m.mika = x.dataset.svNiv;
      x.parentNode.querySelectorAll('.cf-nv').forEach((b) => { b.classList.toggle('on', b === x); b.setAttribute('aria-checked', String(b === x)); });
      const ex = document.querySelector('[data-sv-explique]');
      if (ex) ex.textContent = LV[m.mika][3];
      A.snack(`Mika sur ${m.cle} : « ${LV[m.mika][1]} »`);
      return;
    }
    if ((x = t.closest('[data-sv-fniv]'))) {
      formMika.v = x.dataset.svFniv;
      x.parentNode.querySelectorAll('.cf-nv').forEach((b) => { b.classList.toggle('on', b === x); b.setAttribute('aria-checked', String(b === x)); });
      const ex = document.querySelector('[data-sv-explique]');
      if (ex) ex.textContent = LV[formMika.v][3];
      return;
    }
    if ((x = t.closest('[data-sv-secretset]'))) {
      const [i, s] = x.dataset.svSecretset.split(/:(.*)/s);
      const b = document.querySelector(`[data-sv-secret="${i}"]`);
      if (b) b.textContent = s;
      A.closeAll();
      return;
    }
    if ((x = t.closest('[data-sv-f-ok]'))) { A.snack(x.dataset.svFOk); formMika = null; A.back(); return; }
    if ((x = t.closest('[data-sv-proc]'))) {
      const v = x.dataset.svProc;
      A.snack({ validee: 'Validée : elle se lancera sur un seul accord', lancee: 'Lancée : elle part par le serveur et s\'enregistre comme une session', refusee: 'Refusée : Mika le saura dans le chat' }[v]);
      if (v !== 'lancee') A.back();
    }
  });
  document.addEventListener('input', (e) => {
    const i = e.target;
    if (!i.matches('[data-sv-q]')) return;
    etat.q = i.value;
    majListe(document, i.dataset.svQ);
  });
  // Les états de la scène se remettent à zéro quand on choisit un écran dans le panneau de la maquette.
  document.addEventListener('click', (e) => { if (e.target.closest('#pn-index a')) Object.assign(ST, { accord: 'attente', coupee: false, confirmee: false }); }, true);

  // ── Le tiroir et Plus : la rubrique Serveurs, après le Coffre ─────────
  function poseTiroir() {
    const d = document.querySelector('#overlay .drawer:not(.apps-drawer)');
    if (!d || d.querySelector('[data-go="#serveurs"]')) return;
    const apres = d.querySelector('.dr-item[data-go="#coffre"]') || d.querySelector('.dr-item[data-go="#contacts"]') || d.querySelector('.dr-item[data-go="#telephone"]');
    if (apres) apres.insertAdjacentHTML('afterend', `<button class="dr-item${A.state.nav === 'serveurs' ? ' on' : ''}" type="button" data-go="#serveurs">${ico('server')}Serveurs<span class="cnt-pill mk">1</span></button>`);
  }
  function posePlus() {
    const scr = document.querySelector('#app .scr[data-screen="plus"]');
    if (!scr || scr.querySelector('.li[data-go="#serveurs"]')) return;
    const apres = scr.querySelector('.li[data-go="#coffre"]') || scr.querySelector('.li[data-go="#contacts"]') || scr.querySelector('.li[data-go="#telephone"]');
    if (apres) apres.insertAdjacentHTML('afterend', `<button class="li" type="button" data-go="#serveurs"><span class="lead box">${ico('server')}</span><span class="txt"><b>Serveurs</b><small>tes machines, leurs terminaux, leurs sessions</small></span><span class="cnt-pill mk">1</span></button>`);
  }
  // Après le Coffre : ses observateurs naissent au chargement du document, les nôtres juste après eux.
  addEventListener('DOMContentLoaded', () => {
    new MutationObserver(poseTiroir).observe(document.getElementById('overlay'), { childList: true });
    new MutationObserver(posePlus).observe(document.getElementById('app'), { childList: true });
    poseTiroir();
    posePlus();
  });

  A.index('Serveurs (proposé)', [['Machines', '#serveurs'], ['Tiroir', '#serveurs/tiroir'], ['La première fois', '#serveurs/vide'], ['Sessions', '#serveurs/sessions'],
    ['Qui a lancé rm -rf ?', '#serveurs/sessions/cherche/rm -rf'], ['VPS · Aperçu', '#serveurs/machine/vps'], ['VPS · Sessions', '#serveurs/machine/vps/sessions'],
    ['VPS · Procédures', '#serveurs/machine/vps/procedures'], ['Procédure proposée', '#serveurs/machine/vps/procedures/purger'], ['Procédure validée', '#serveurs/machine/nas/procedures/maj'],
    ['VPS · Accès', '#serveurs/machine/vps/acces'], ['NAS · Aperçu (Léa connectée)', '#serveurs/machine/nas'], ['NAS · Accès', '#serveurs/machine/nas/acces'],
    ['Partager le NAS', '#serveurs/machine/nas/acces/partager'], ['build · par rebond', '#serveurs/machine/build/acces'], ['pi · clé d\'hôte', '#serveurs/machine/pi'],
    ['NUC de Léa (partagé)', '#serveurs/machine/nuc-lea/acces'], ['Déclarer', '#serveurs/declarer'], ['Modifier le VPS', '#serveurs/modifier/vps'],
    ['Générer une clé', '#serveurs/cle/generer'], ['Clé générée', '#serveurs/cle/generee'], ['Importer une clé', '#serveurs/cle/importer']]);
  A.index('Serveurs · terminal et lecteur (proposé)', [['Terminal vps', '#serveurs/terminal/vps'], ['Le panneau Mika', '#serveurs/terminal/vps/mika'],
    ['Accordé', '#serveurs/terminal/vps/mika/accorde'], ['Accordé 30 min', '#serveurs/terminal/vps/mika/trente'], ['Refusé', '#serveurs/terminal/vps/mika/refuse'],
    ['Couper Mika ?', '#serveurs/terminal/vps/mika/couper'], ['Mika coupée', '#serveurs/terminal/vps/mika/coupee'], ['Injecter', '#serveurs/terminal/vps/injecter'],
    ['Tes terminaux', '#serveurs/terminal/vps/terminaux'], ['Le clavier', '#serveurs/terminal/vps/clavier'], ['Fermer la session', '#serveurs/terminal/vps/fermer'],
    ['Paysage', '#serveurs/terminal/vps/paysage'], ['Paysage · Mika', '#serveurs/terminal/vps/paysage/mika'], ['pi · première connexion', '#serveurs/terminal/pi'],
    ['pi · connecté', '#serveurs/terminal/pi/confirmee'], ['nas · Mika Seule', '#serveurs/terminal/nas/mika'], ['Lecteur · hier 22:41', '#serveurs/session/vps-hier-2241'],
    ['Lecteur · l\'injection', '#serveurs/session/vps-hier-2241/53'], ['Les repères', '#serveurs/session/vps-hier-2241/53/repere'], ['La session (infos)', '#serveurs/session/vps-hier-2241/infos'],
    ['Vitesse', '#serveurs/session/vps-hier-2241/lecture'], ['Léa, encore ouverte', '#serveurs/session/nas-1350'], ['Fermer sa session', '#serveurs/session/nas-1350/fermer'],
    ['Mika · procédure', '#serveurs/session/nas-0300'], ['Mika · mode pro, SFTP', '#serveurs/session/build-hier-1820'], ['Mika · refusée', '#serveurs/session/vps-hier-1702']]);
})();
