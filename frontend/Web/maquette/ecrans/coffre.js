/* Le Coffre — proposé le 2026-12-01, pas encore validé (output/coffre/CONCEPTION.md). Tes mots de passe, tes clés d'API
   et tes notes sécurisées, rangés par catégorie, en trois zones comme KeePass : les catégories, la liste, la fiche (Fiche ·
   Partages · Historique). Pour chaque entrée, ce que Mika en fait (Invisible · Le connaît · Sur ton accord · S'en sert
   seule) : elle s'en sert sans jamais en voir la valeur, par une référence que le serveur remplace au dernier moment.
   Routes : #coffre/<filtre>/<entrée>/<onglet> — filtre : tout, favoris, cat-<catégorie>, recus, partages, sante. */
(function () {
  const { h, ico, av } = M;
  const { NIVEAUX, CATS, E, SANTE } = window.COFFRE;
  const NIV = Object.fromEntries(NIVEAUX.map((n) => [n[0], n]));
  const cat = (id) => CATS.find((c) => c.id === id);
  const trouver = (id) => E.find((x) => x.id === id);
  const etat = { q: '', tri: 'nom', revele: {}, histo: 'tout', lire: false };
  const MOTS = ['falaise', 'ortie', 'cobalt', 'houle', 'mardi', 'brindille', 'opale', 'tisane', 'givre', 'lanterne', 'cerise', 'boussole'];

  /* ── Ce qu'une entrée est ────────────────────────────────────────── */
  const niveauDe = (x) => (x.de ? x.mikaDe : x.mika || cat(x.cat).mika);
  const partagesDe = (x) => [
    ...((x.cat && cat(x.cat).partage) || []).map(([q, n]) => ({ qui: q, niveau: n, via: cat(x.cat) })),
    ...(x.partages || []).map(([q, n]) => ({ qui: q, niveau: n })),
  ];
  const partagee = (x) => !x.de && (partagesDe(x).length > 0 || (x.cartes || []).length > 0);
  const santeDe = (x) => x.sante || [];
  const SORTES = { login: 'Identifiant', cle: 'Clé d\'API', note: 'Note sécurisée' };
  const sousTitre = (x) => (x.sorte === 'note' ? 'Note sécurisée' : x.sorte === 'cle' ? `Clé d'API · ${x.sites[0] || ''}` : x.login);

  /* Validé le 2026-12-02 (ADR 0330) : l'icône qu'on choisit pour une entrée, prise dans ce jeu fermé (celui du cadre et du kit
     des apps, rien de dessiné en plus). Elle prend la couleur de la catégorie ; sans icône, ses initiales (ou la sorte). */
  const ICONES_ENTREE = [
    ['Comptes et web', [['globe', 'Site web'], ['at', 'Adresse'], ['mail', 'Courrier'], ['chat', 'Messagerie'], ['user', 'Compte'], ['users', 'Compte partagé'], ['key', 'Clé'], ['lock', 'Cadenas'], ['shield', 'Bouclier'], ['link', 'Lien'], ['cloud', 'Nuage'], ['wifi', 'Wi-Fi']]],
    ['Argent et achats', [['wallet', 'Banque'], ['card', 'Carte bancaire'], ['euro', 'Argent'], ['receipt', 'Facture'], ['chart-line', 'Placements'], ['cart', 'Boutique'], ['bag', 'Achats'], ['basket', 'Courses'], ['package', 'Colis'], ['gift', 'Cadeau'], ['tag', 'Étiquette']]],
    ['Travail et papiers', [['briefcase', 'Travail'], ['building', 'Administration'], ['teams', 'Équipe'], ['grad-cap', 'Études'], ['book', 'Livre'], ['calendar', 'Agenda'], ['file', 'Document'], ['newspaper', 'Presse'], ['phone', 'Téléphone'], ['video', 'Visio']]],
    ['Maison et santé', [['home', 'Maison'], ['heart', 'Famille'], ['paw', 'Animaux'], ['tree', 'Jardin'], ['bulb', 'Énergie'], ['bolt', 'Électricité'], ['heart-pulse', 'Santé'], ['pill', 'Pharmacie'], ['bed', 'Hôtel'], ['utensils', 'Restaurant'], ['coffee', 'Café']]],
    ['Sorties et voyages', [['plane', 'Avion'], ['car', 'Voiture'], ['bike', 'Vélo'], ['compass', 'Voyage'], ['pin', 'Lieu'], ['film', 'Films'], ['tv', 'Télévision'], ['music', 'Musique'], ['gamepad', 'Jeux'], ['camera', 'Photo'], ['trophy', 'Sport'], ['dumbbell', 'Salle de sport']]],
    ['Technique', [['code', 'Code'], ['terminal', 'Terminal'], ['server', 'Serveur'], ['monitor', 'Ordinateur'], ['plug', 'Service'], ['wrench', 'Outil'], ['puzzle', 'Extension'], ['qr', 'QR code'], ['rss', 'Flux'], ['mic', 'Micro'], ['star', 'Étoile'], ['sparkle', 'Autre']]],
  ];
  const NOM_ICONE = Object.fromEntries(ICONES_ENTREE.flatMap(([, l]) => l));

  function avatar(x, taille) {
    const c = x.de ? 'ardoise' : cat(x.cat).couleur;
    const dedans = x.ico ? ico(x.ico, 'sm') : x.sorte === 'note' ? ico('file', 'sm') : x.sorte === 'cle' ? ico('key', 'sm') : h(M.initiales(x.nom.replace(/[·.]/g, ' ')).slice(0, 2));
    return `<span class="cf-av${taille ? ' ' + taille : ''}" style="--c:var(--cf-${c})">${dedans}</span>`;
  }

  /* Le choix de l'icône : « Aucune » (ses initiales), puis le jeu par thème, dans la couleur de sa catégorie. */
  function choixIcones(x, couleur) {
    const sans = { ...x, ico: '' };
    return `<div class="cf-icones" style="--c:var(--cf-${couleur})">
      <button type="button" class="cf-ico-sans${x.ico ? '' : ' on'}" data-pick-ico="" title="Aucune : ses initiales">${avatar(sans)}<span>Aucune</span></button>
      ${ICONES_ENTREE.map(([g, l]) => `<div class="cf-ico-g"><span class="cf-ico-gl">${h(g)}</span><div class="cf-ico-grille">${l.map(([i, lib]) =>
        `<button type="button" class="${i === x.ico ? 'on' : ''}" data-pick-ico="${i}" title="${h(lib)}" aria-label="${h(lib)}">${ico(i, 'sm')}</button>`).join('')}</div></div>`).join('')}</div>`;
  }
  const marqueMika = (n) => `<span class="cf-niv n-${n}" title="Mika : ${h(NIV[n][1])}">${ico(NIV[n][2], 'xs')}</span>`;

  /* ── Les filtres et la route ─────────────────────────────────────── */
  const FILTRES = {
    tout: ['Tout', 'key', (x) => !x.de],
    favoris: ['Favoris', 'star', (x) => x.fav],
    recus: ['Partagées avec moi', 'users', (x) => x.de],
    partages: ['Que tu partages', 'user-plus', partagee],
    sante: ['Santé', 'shield-check', (x) => santeDe(x).length > 0],
  };
  const garde = (f) => (f.startsWith('cat-') ? (x) => x.cat === f.slice(4) : (FILTRES[f] || FILTRES.tout)[2]);
  function lire(ctx) {
    const [f, e, o] = (ctx.item || '').split('/');
    return { f: f && (FILTRES[f] || cat(f.slice(4))) ? f : 'tout', e: e || null, o: ['partages', 'historique'].includes(o) ? o : 'fiche' };
  }
  const lien = (f, e, o) => '#coffre/' + [f, e, o && o !== 'fiche' ? o : null].filter(Boolean).join('/');

  function liste(f) {
    const q = M.norm(etat.q);
    const l = E.filter(garde(f)).filter((x) => !q || M.norm([x.nom, x.login, x.cle, (x.sites || []).join(' ')].join(' ')).includes(q));
    const tri = { nom: (a, b) => a.nom.localeCompare(b.nom, 'fr'), change: (a, b) => (a.versions || 0) - (b.versions || 0) };
    return l.sort(tri[etat.tri] || tri.nom);
  }

  /* ── La colonne des catégories ───────────────────────────────────── */
  function colonne(r) {
    const n = (f) => E.filter(garde(f)).length;
    // data-cf-cible : où l'on peut déposer une entrée (une catégorie, « Hors catégorie », les favoris) ; data-cf-cat :
    // une catégorie qu'on glisse pour la ranger
    const item = (f, lib, icone, extra, attr) => `<a href="${lien(f)}"${r.f === f ? ' aria-current="page"' : ''}${attr || ''}>${icone}<span class="ellipsis">${h(lib)}</span>${extra || ''}<span class="cnt">${n(f)}</span></a>`;
    return `<aside class="pane cf-nav"><div class="pane-scroll"><nav class="nav-list" aria-label="Catégories">
        ${item('tout', 'Tout', ico('key'))}${item('favoris', 'Favoris', ico('star'), '', ' data-cf-cible="favoris"')}</nav>
      <div class="group-label">Catégories<button class="btn xs icon ghost" type="button" data-cf-cat-nouvelle title="Nouvelle catégorie">${ico('plus', 'xs')}</button></div>
      <nav class="nav-list" data-cf-cats>${CATS.map((c) => item('cat-' + c.id, c.nom, `<span class="cf-dot" style="--c:var(--cf-${c.couleur})">${ico(c.ico, 'xs')}</span>`,
        `${c.partage ? `<span class="cf-shared" title="Partagée avec ${h(c.partage.map(([q]) => M.who(q).court).join(', '))}">${ico('users', 'xs')}</span>` : ''}${marqueMika(c.mika)}`,
        ` data-cf-cible="${c.id}" data-cf-cat="${c.id}" draggable="true"`)).join('')}
        <a class="cf-hors" data-cf-cible="" href="#coffre/tout"><span class="cf-dot" style="--c:var(--cf-ardoise)">${ico('folder', 'xs')}</span><span class="ellipsis">Hors catégorie</span>${marqueMika('invisible')}<span class="cnt"></span></a></nav>
      <div class="group-label">Partage</div>
      <nav class="nav-list">${item('recus', 'Partagées avec moi', ico('users'))}${item('partages', 'Que tu partages', ico('user-plus'))}</nav>
      <div class="group-label">Santé</div>
      <nav class="nav-list">${item('sante', 'À revoir', ico('shield-check'))}</nav></div>
      <div class="pane-foot cf-foot">${ico('lock', 'sm')}<span>Chiffré par la clé du serveur. Mika n'en voit jamais une valeur.</span></div>
      <div class="pane-foot cf-depot" data-cf-depot></div></aside>`;
  }

  /* ── La liste ────────────────────────────────────────────────────── */
  function ligne(x, r) {
    const n = niveauDe(x), s = santeDe(x);
    return `<a class="li cf-li" href="${lien(r.f, x.id, r.o)}" aria-selected="${x.id === r.e}"${x.de ? ' draggable="false"' : ` draggable="true" data-cf-glisser="${x.id}"`}>${avatar(x)}
      <span class="li-main"><span class="li-top"><span class="li-title">${h(x.nom)}</span>${x.fav ? `<span class="cf-fav">${ico('star', 'xs')}</span>` : ''}</span>
      <span class="li-snip">${r.f === 'sante' ? h(s.map((k) => SANTE[k][0]).join(' · ')) : h(sousTitre(x)) + (x.de ? ` · de ${h(M.who(x.de).court)}` : '')}</span></span>
      <span class="cf-marks">${s.length ? `<span class="cf-warn" title="${h(s.map((k) => SANTE[k][0]).join(', '))}">${ico('alert', 'xs')}</span>` : ''}
        ${x.totp ? `<span title="Code 2FA">${ico('shield-check', 'xs')}</span>` : ''}${partagee(x) ? `<span title="Partagée">${ico('users', 'xs')}</span>` : ''}${n !== 'connait' ? marqueMika(n) : ''}</span></a>`;
  }
  function bandeau(r) {
    if (!r.f.startsWith('cat-')) return '';
    const c = cat(r.f.slice(4));
    return `<div class="cf-strip"><span class="cf-dot lg" style="--c:var(--cf-${c.couleur})">${ico(c.ico, 'sm')}</span>
      <div class="grow"><b>${h(c.nom)}</b><span class="small muted">Mika : <span class="cf-niv-txt n-${c.mika}">${h(NIV[c.mika][1])}</span>${c.partage ? ` · partagée avec ${h(c.partage.map(([q]) => M.who(q).court).join(', '))}` : ''}</span></div>
      <button class="btn xs" type="button" data-cf-cat-regler="${c.id}">${ico('settings', 'xs')}Régler</button></div>`;
  }
  function milieu(r) {
    const l = liste(r.f);
    let corps;
    if (r.f === 'sante') {
      const premier = (x) => Object.keys(SANTE).find((k) => santeDe(x).includes(k));
      corps = Object.keys(SANTE).map((k) => {
        const g = l.filter((x) => premier(x) === k);
        return g.length ? `<div class="group-label">${h(SANTE[k][0])}<span class="cnt">${g.length}</span></div>${g.map((x) => ligne(x, r)).join('')}` : '';
      }).join('');
      corps = `<p class="cf-sante-lede small">${ico('info', 'sm')}<span>Calculé sur le serveur, sans rien envoyer dehors. ${E.filter((x) => santeDe(x).length).length} entrées à revoir.</span></p>${corps}`;
    } else {
      corps = l.length ? l.map((x) => ligne(x, r)).join('') : `<div class="empty">${ico('search')}<b>Rien ici</b><p>${etat.q ? `Aucune entrée ne correspond à « ${h(etat.q)} ».` : 'Cette vue est vide.'}</p></div>`;
    }
    const titre = r.f.startsWith('cat-') ? cat(r.f.slice(4)).nom : FILTRES[r.f][0];
    return `<section class="pane cf-list"><div class="pane-head">
        <button class="btn sm cf-filtres" type="button" data-cf-filtres>${ico('menu', 'sm')}<span>${h(titre)}</span>${ico('chev-down', 'xs')}</button>
        <label class="search grow">${ico('search', 'sm')}<input type="search" placeholder="Un nom, un site, un identifiant…" data-cf-q value="${h(etat.q)}"></label>
        <button class="btn icon ghost sm" type="button" data-cf-tri title="Trier">${ico('sort', 'sm')}</button></div>
      ${bandeau(r)}<div class="pane-scroll">${corps}</div></section>`;
  }

  /* ── La fiche ────────────────────────────────────────────────────── */
  const rangee = (lab, val, act, cls) => `<div class="cf-row${cls ? ' ' + cls : ''}"><span class="cf-lab">${h(lab)}</span><span class="cf-val">${val}</span><span class="cf-act">${act || ''}</span></div>`;
  const copier = (quoi, lib) => `<button class="btn xs icon ghost" type="button" data-cf-copier="${h(quoi)}" title="Copier ${h(lib || '')}">${ico('copy', 'xs')}</button>`;
  const colorer = (s) => [...s].map((ch) => (/\d/.test(ch) ? `<i class="d">${h(ch)}</i>` : /[^\p{L}\d]/u.test(ch) ? `<i class="s">${h(ch)}</i>` : h(ch))).join('');
  const FORCE = { forte: ['Fort', 'ok', 100], moyenne: ['Moyen', 'warn', 55], faible: ['Faible', 'danger', 20] };

  function code2fa(x) { // un code d'exemple qui change toutes les 30 s
    const w = Math.floor(Date.now() / 30000);
    let v = 0;
    for (const ch of x.id + w) v = (v * 31 + ch.charCodeAt(0)) % 1000000;
    const s = String(v).padStart(6, '0');
    return s.slice(0, 3) + ' ' + s.slice(3);
  }
  const resteTotp = () => 30 - Math.floor((Date.now() / 1000) % 30);
  const totp = (x) => `<span class="cf-totp" data-totp="${x.id}">${code2fa(x)}</span><span class="cf-ring" data-ring style="--p:${resteTotp() / 30}"><b>${resteTotp()}</b></span>`;

  function alertes(x) {
    const s = santeDe(x), mdp = s.filter((k) => k !== '2fa');
    const dire = (k) => {
      const autre = k === 'reutilise' ? E.filter((y) => y !== x && y.mdp === x.mdp).map((y) => `« ${h(y.nom)} »`).join(', ') : '';
      return `<span><b>${h(SANTE[k][0])}.</b> ${h(SANTE[k][2])}${autre ? ` Aussi : ${autre}.` : ''}</span>`;
    };
    return (mdp.length ? `<div class="cf-alerte ${mdp.includes('faible') ? 'danger' : 'warn'}">${ico('alert', 'sm')}<span class="grow cf-alerte-l">${mdp.map(dire).join('')}</span>
        <button class="btn xs" type="button" data-cf-modifier="${x.id}" data-cf-generer-dans>Changer le mot de passe</button></div>` : '')
      + (s.includes('2fa') ? `<div class="cf-alerte info">${ico('shield-check', 'sm')}<span class="grow">${dire('2fa')}</span>
        <button class="btn xs" type="button" data-cf-modifier="${x.id}">Ajouter le code 2FA</button></div>` : '');
  }

  function pourMika(x) {
    const n = niveauDe(x);
    if (x.de) {
      return `<section class="cf-mika"><h4 class="cf-h4">${ico('sparkle', 'sm')}Pour Mika</h4>
        <p class="small">Réglé par ${h(M.who(x.de).court)} : <span class="cf-niv-txt n-${n}">${ico(NIV[n][2], 'xs')}${h(NIV[n][1])}</span>. ${h(NIV[n][3])}</p>
        <p class="small muted">C'est ${h(M.who(x.de).court)} qui décide ce que Mika fait de ses entrées, même pour toi.</p></section>`;
    }
    return `<section class="cf-mika"><h4 class="cf-h4">${ico('sparkle', 'sm')}Pour Mika</h4>
      <div class="seg mika cf-seg" data-seg="cf-mika" role="group" aria-label="Ce que Mika en fait">${NIVEAUX.map(([k, lib, i]) =>
        `<button type="button" data-v="${k}" aria-pressed="${k === n}">${ico(i, 'xs')}${h(lib)}</button>`).join('')}</div>
      <p class="small cf-explique">${h(NIV[n][3])}</p></section>`;
  }

  function fiche(x, r) {
    const rev = !!etat.revele[x.id], f = FORCE[x.force];
    const c = x.cat && cat(x.cat);
    const tags = [
      x.de ? `<span class="tag accent">${ico('users', 'xs')}de ${h(M.who(x.de).court)} · ${x.niveau === 'modifier' ? 'Modifier' : 'Utiliser'}</span>` : '',
      partagee(x) ? `<a class="tag accent" href="${lien(r.f, x.id, 'partages')}">${ico('users', 'xs')}Partagée avec ${h([...partagesDe(x).map((p) => M.who(p.qui).court), ...(x.cartes || []).map(([q]) => M.who(q).court + ' (24 h)')].join(', '))}</a>` : '',
      x.totp ? `<span class="tag">${ico('shield-check', 'xs')}2FA</span>` : '',
      ...santeDe(x).map((k) => `<span class="tag ${SANTE[k][1]}">${h(SANTE[k][0])}</span>`),
    ].join('');
    const valeur = x.sorte === 'note' ? '' : rangee(x.sorte === 'cle' ? 'Clé' : 'Mot de passe',
      `<span class="mono cf-secret${rev ? ' on' : ''}">${rev ? colorer(x.mdp) : '•'.repeat(Math.min(16, Math.max(10, x.mdp.length)))}</span>`,
      `<button class="btn xs icon ghost" type="button" data-cf-reveler="${x.id}" title="${rev ? 'Masquer' : 'Révéler (30 s)'}">${ico(rev ? 'eye-off' : 'eye', 'xs')}</button>${copier('secret', 'le mot de passe')}`)
      + `<div class="cf-force"><span class="cf-bar ${f[1]}"><i style="width:${f[2]}%"></i></span><span class="small muted">${h(f[0])} · changé ${h(x.change)}${x.versions ? ` · <button class="lienbtn" type="button" data-cf-versions="${x.id}">${x.versions} version${x.versions > 1 ? 's' : ''} précédente${x.versions > 1 ? 's' : ''}</button>` : ''}</span></div>`;
    return `<div class="cf-fiche">
      <div class="cf-head">${!x.de || x.niveau === 'modifier'
        ? `<button class="cf-av-btn" type="button" data-cf-icone="${x.id}" title="Changer l'icône">${avatar(x, 'xl')}<span class="cf-av-pen">${ico('pen', 'xs')}</span></button>`
        : avatar(x, 'xl')}<div class="grow"><h2>${h(x.nom)}<button class="btn xs icon ghost cf-star${x.fav ? ' on' : ''}" type="button" data-cf-fav="${x.id}" title="${x.fav ? 'Retirer des favoris' : 'Mettre en favori'}">${ico('star', 'sm')}</button></h2>
        <p class="text-2 small">${c ? `<a href="${lien('cat-' + c.id)}"><span class="cf-dot sm" style="--c:var(--cf-${c.couleur})"></span>${h(c.nom)}</a> · ` : ''}${h(SORTES[x.sorte])}</p>
        ${tags ? `<div class="row wrap cf-tags">${tags}</div>` : ''}</div>
        <div class="cf-head-act">${!x.de || x.niveau === 'modifier' ? `<button class="btn sm" type="button" data-cf-modifier="${x.id}">${ico('pen', 'sm')}Modifier</button>` : ''}
          <button class="btn sm icon" type="button" data-cf-plus="${x.id}" title="Plus">${ico('more', 'sm')}</button></div></div>
      ${alertes(x)}
      <div class="cf-rows">
        ${x.sorte === 'login' ? rangee(x.loginLib || 'Identifiant', `<span class="cf-login">${h(x.login)}</span>`, copier('login', 'l\'identifiant')) : ''}
        ${valeur}
        ${x.totp ? rangee('Code 2FA', totp(x), copier('2fa', 'le code')) : ''}
        ${x.sorte !== 'note' ? rangee('Sites', x.sites.length ? x.sites.map((s) => `<a class="cf-site" href="#" data-cf-site>${ico('globe', 'xs')}${h(s)}</a>`).join('') : '<span class="muted small">aucun : elle ne peut l\'envoyer nulle part</span>') : ''}
        ${(x.champs || []).map(([l, v, sc]) => rangee(l, sc && !rev ? '<span class="mono cf-secret">••••</span>' : `<span class="mono">${h(v)}</span>`, `${sc ? `<button class="btn xs icon ghost" type="button" data-cf-reveler="${x.id}" title="Révéler">${ico(rev ? 'eye-off' : 'eye', 'xs')}</button>` : ''}${copier('champ', l)}`)).join('')}
        ${x.sorte === 'note' ? rangee('Note', rev ? `<span class="cf-note">${h(x.note)}</span>` : '<span class="mono cf-secret">•••• •••• ••••</span>', `<button class="btn xs icon ghost" type="button" data-cf-reveler="${x.id}" title="${rev ? 'Masquer' : 'Révéler (30 s)'}">${ico(rev ? 'eye-off' : 'eye', 'xs')}</button>${copier('note', 'la note')}`, 'haut')
          : x.notes ? rangee('Notes', rev ? `<span class="cf-note">${h(x.notes)}</span>` : '<span class="muted small">scellées · Révéler pour les lire</span>', '', 'haut') : ''}
      </div>
      ${pourMika(x)}
      <p class="small muted cf-meta">${x.de ? `Modifiée par ${h(M.who(x.de).court)} le ${h(x.modifie)}` : `Créée le ${h(x.cree)} · modifiée le ${h(x.modifie)}`}</p></div>`;
  }

  function vuePartages(x) {
    if (x.de) {
      const p = M.who(x.de);
      return `<div class="cf-fiche"><h4 class="cf-h4">Partagée avec toi</h4><ul class="cf-people"><li>${av(x.de, 'sm')}<span class="grow"><b>${h(p.nom)}</b><small>propriétaire · te la partage</small></span>
        <span class="tag accent">${x.niveau === 'modifier' ? 'Modifier' : 'Utiliser'}</span></li></ul>
        <p class="small text-2">Tu peux ${x.niveau === 'modifier' ? 'la révéler, la copier, et changer sa valeur' : 'la révéler et la copier'}. ${h(p.court)} voit dans son historique quand tu t'en sers.</p>
        <div class="row"><button class="btn sm ghost danger" type="button" data-cf-quitter>${ico('x', 'sm')}Ne plus la recevoir</button></div></div>`;
    }
    const ps = partagesDe(x), cartes = x.cartes || [];
    return `<div class="cf-fiche"><div class="row"><h4 class="cf-h4 grow">Partagée avec</h4><button class="btn sm" type="button" data-cf-partager="${x.id}">${ico('user-plus', 'sm')}Partager</button></div>
      ${ps.length ? `<ul class="cf-people">${ps.map((p) => `<li>${av(p.qui, 'sm')}<span class="grow"><b>${h(M.who(p.qui).nom)}</b><small>${p.via ? `par la catégorie « ${h(p.via.nom)} »` : 'directement'}</small></span>
          ${p.via ? `<span class="tag accent">${p.niveau === 'modifier' ? 'Modifier' : 'Utiliser'}</span><button class="btn xs" type="button" data-cf-cat-regler="${p.via.id}">Régler la catégorie</button>`
            : `<select class="sm-select"><option${p.niveau === 'utiliser' ? ' selected' : ''}>Utiliser</option><option${p.niveau === 'modifier' ? ' selected' : ''}>Modifier</option></select><button class="btn xs ghost danger" type="button" data-cf-retirer-p>Retirer</button>`}</li>`).join('')}</ul>`
        : '<p class="small muted">Personne d\'autre que toi.</p>'}
      <h4 class="cf-h4">Cartes à usage limité</h4>
      ${cartes.length ? `<ul class="cf-people">${cartes.map(([q, quand, reste]) => `<li>${av(q, 'sm')}<span class="grow"><b>${h(M.who(q).nom)}</b><small>${h(quand)}</small></span>
          <span class="tag warn">${ico('clock', 'xs')}${h(reste)}</span><button class="btn xs ghost danger" type="button" data-cf-retirer-p>Retirer</button></li>`).join('')}</ul>`
        : '<p class="small muted">Aucune en cours.</p>'}
      ${(x.sert || []).length ? `<h4 class="cf-h4">Apps et services qui s'en servent</h4><ul class="cf-people">${x.sert.map(([so, nom, d]) => `<li><span class="cf-qui-srv">${ico(so === 'app' ? 'apps' : 'server', 'sm')}</span>
          <span class="grow"><b>${h(nom)}</b><small>${h(d)}</small></span><button class="btn xs ghost danger" type="button" data-cf-retirer-app="${h(nom)}">Retirer</button></li>`).join('')}</ul>` : ''}
      <div class="cf-aide small text-2"><p><b>Utiliser</b> : la révéler, la copier, et plus tard la remplir depuis l'extension. <b>Modifier</b> : en plus, changer sa valeur.</p>
        <p>Une <b>carte à usage limité</b> donne l'entrée à quelqu'un pendant 24 h, sans partage durable : c'est ce que Mika propose quand tu lui demandes de « faire passer » un mot de passe.</p>
        <p>Pour une personne qui l'a en partage, Mika s'en sert au niveau que tu as réglé dans « Pour Mika ».</p></div></div>`;
  }

  const QUI = (q) => (q === 'mika' ? av('mika', 'sm') : q === 'moi' ? av('adrien', 'sm') : q.startsWith('mcp:') ? `<span class="cf-qui-srv">${ico('server', 'sm')}</span>` : av(q, 'sm'));
  const NOMQUI = (q) => (q === 'mika' ? 'Mika' : q === 'moi' ? 'Toi' : q.startsWith('mcp:') ? 'Service MCP' : M.who(q).court);
  const ISSUE = { ok: ['ok', 'fait'], refuse: ['danger', 'refusé'], attente: ['warn', 'accord demandé'] };
  function vueHistorique(x) {
    const garder = { tout: () => true, mika: (l) => l[1] === 'mika' || l[1].startsWith('mcp:'), personnes: (l) => l[2] === 'personne', changements: (l) => l[2] === 'changement' }[etat.histo];
    const l = (x.histo || []).filter(garder);
    return `<div class="cf-fiche"><div class="cf-h-tools"><div class="seg" data-seg="cf-histo" role="group">${[['tout', 'Tout'], ['mika', 'Mika et les services'], ['personnes', 'Personnes'], ['changements', 'Changements']].map(([k, lib]) =>
        `<button type="button" data-v="${k}" aria-pressed="${etat.histo === k}">${h(lib)}</button>`).join('')}</div><span class="small muted">gardé un an</span></div>
      ${l.length ? `<ol class="cf-histo">${l.map(([t, q, s, txt, ou, is]) => `<li class="${q === 'mika' ? 'her' : ''}"><span class="cf-h-t">${h(t)}</span>${QUI(q)}
          <span class="grow"><b>${h(txt)}</b><small>${h(NOMQUI(q))} · ${h(ou)}</small></span>${is ? `<span class="tag ${ISSUE[is][0]}">${h(ISSUE[is][1])}</span>` : ''}</li>`).join('')}</ol>`
        : `<div class="empty">${ico('history')}<b>Rien pour l'instant</b><p>Chaque usage s'inscrit ici : qui, par où, vers quel site, et ce qui s'est passé.</p></div>`}</div>`;
  }

  function droite(r) {
    const l = liste(r.f), x = (r.e && trouver(r.e)) || l[0];
    if (!x) return `<section class="pane cf-pane"><div class="empty">${ico('key')}<b>Choisis une entrée</b></div></section>`;
    const n = { partages: partagesDe(x).length + (x.cartes || []).length + (x.sert || []).length + (x.de ? 1 : 0), historique: (x.histo || []).length };
    const onglet = (o, lib) => `<a href="${lien(r.f, x.id, o)}"${r.o === o ? ' aria-current="page"' : ''}>${h(lib)}${n[o] ? `<span class="cnt">${n[o]}</span>` : ''}</a>`;
    const corps = r.o === 'partages' ? vuePartages(x) : r.o === 'historique' ? vueHistorique(x) : fiche(x, r);
    return `<section class="pane cf-pane"><div class="cf-tabs"><a class="btn sm ghost mobile-back" href="${lien(r.f)}" data-cf-retour>${ico('chev-left', 'sm')}Liste</a>
        <nav class="subtabs">${onglet('fiche', 'Fiche')}${onglet('partages', 'Partages')}${onglet('historique', 'Historique')}</nav></div>
      <div class="pane-scroll">${corps}</div></section>`;
  }

  /* ── Les fenêtres ────────────────────────────────────────────────── */
  function motDePasse(o) {
    if (o.mode === 'phrase') {
      const m = Array.from({ length: o.mots }, () => MOTS[(Math.random() * MOTS.length) | 0]).map((w, i) => (i === 1 ? w[0].toUpperCase() + w.slice(1) : w));
      return m.join('-') + '-' + (((Math.random() * 90) | 0) + 10);
    }
    const jeu = 'abcdefghijkmnpqrstuvwxyz' + (o.maj ? 'ABCDEFGHJKLMNPQRSTUVWXYZ' : '') + (o.chiffres ? '23456789' : '') + (o.symboles ? '!#$%&*+?@' : '');
    return Array.from({ length: o.long }, () => jeu[(Math.random() * jeu.length) | 0]).join('');
  }
  function generateur(cible) {
    const o = { mode: 'car', long: 20, maj: true, chiffres: true, symboles: true, mots: 5 };
    const sw = (k, lib) => `<label class="row cf-sw"><span class="switch"><input type="checkbox" data-g="${k}"${o[k] ? ' checked' : ''}><i></i></span>${h(lib)}</label>`;
    const el = M.modal({ titre: 'Générer un mot de passe', taille: 'narrow',
      corps: `<div class="cf-gen"><div class="seg" data-seg="cf-gen-mode" role="group"><button type="button" data-v="car" aria-pressed="true">Caractères</button><button type="button" data-v="phrase" aria-pressed="false">Phrase de passe</button></div>
        <div class="cf-gen-out mono" data-gen-out></div><div class="cf-force"><span class="cf-bar ok"><i style="width:100%"></i></span><span class="small muted" data-gen-force></span></div>
        <div data-gen-car><label class="field"><span>Longueur · <b data-gen-long>${o.long}</b></span><input type="range" min="8" max="64" value="${o.long}" data-g="long"></label>
          <div class="cf-gen-sw">${sw('maj', 'Majuscules')}${sw('chiffres', 'Chiffres')}${sw('symboles', 'Symboles')}</div></div>
        <div data-gen-phrase hidden><label class="field"><span>Mots · <b data-gen-mots>${o.mots}</b></span><input type="range" min="3" max="10" value="${o.mots}" data-g="mots"></label></div>
        <p class="small muted">Généré sur le serveur quand Mika le demande : elle ne le voit pas.</p></div>`,
      pied: `<button class="btn" type="button" data-g-encore>${ico('refresh', 'sm')}Un autre</button><span class="grow"></span><button class="btn" type="button" data-g-copier>${ico('copy', 'sm')}Copier</button>${cible ? `<button class="btn primary" type="button" data-g-utiliser>Utiliser</button>` : ''}` });
    const scrim = el.parentElement;
    const tirer = () => {
      const v = motDePasse(o);
      el.querySelector('[data-gen-out]').innerHTML = colorer(v);
      el.querySelector('[data-gen-force]').textContent = o.mode === 'phrase' ? `Fort · ${o.mots} mots` : `${o.long < 12 ? 'Moyen' : 'Fort'} · ${o.long} caractères`;
      el._v = v;
    };
    el.addEventListener('input', (e) => {
      const k = e.target.dataset.g; if (!k) return;
      o[k] = e.target.type === 'checkbox' ? e.target.checked : +e.target.value;
      el.querySelector('[data-gen-long]').textContent = o.long; el.querySelector('[data-gen-mots]').textContent = o.mots;
      tirer();
    });
    el.addEventListener('mika:seg', (e) => { o.mode = e.detail.valeur; el.querySelector('[data-gen-car]').hidden = o.mode !== 'car'; el.querySelector('[data-gen-phrase]').hidden = o.mode === 'car'; tirer(); });
    M.on(scrim, '[data-g-encore]', 'click', tirer);
    M.on(scrim, '[data-g-copier]', 'click', () => M.toast('Copié · le presse-papier se vide dans 30 s', { ico: 'copy' }));
    M.on(scrim, '[data-g-utiliser]', 'click', () => { M.fermerModal(); if (cible) cible(el._v); });
    tirer();
  }

  function formEntree(x, genererTout, icones) {
    const e = x ? { ...x } : { sorte: 'login', nom: '', cat: 'perso', login: '', mdp: '', sites: [], cle: '', ico: '' };
    const sel = (cle, liste, val) => `<select data-f="${cle}">${liste.map(([k, l]) => `<option value="${h(k)}"${k === val ? ' selected' : ''}>${h(l)}</option>`).join('')}</select>`;
    const n = e.mika || 'cat';
    const el = M.modal({ titre: x ? `Modifier « ${x.nom} »` : 'Nouvelle entrée', taille: 'wide',
      corps: `<div class="cf-form">
        <div class="seg" data-seg="cf-sorte" role="group">${Object.entries(SORTES).map(([k, l]) => `<button type="button" data-v="${k}" aria-pressed="${k === e.sorte}">${ico(k === 'note' ? 'file' : k === 'cle' ? 'key' : 'user', 'xs')}${h(l)}</button>`).join('')}</div>
        <div class="cf-form-grid">
          <div class="field"><span>Nom</span><span class="cf-nom-ico"><button type="button" class="cf-av-btn" data-f-ico title="Choisir son icône" aria-expanded="${!!icones}">${avatar(e)}<span class="cf-av-pen">${ico('chev-down', 'xs')}</span></button>
            <input class="grow" value="${h(e.nom)}" placeholder="EDF, le Wi-Fi de la maison…" data-f-nom></span></div>
          <label class="field"><span>Catégorie</span>${sel('cat', CATS.map((c) => [c.id, c.nom]), e.cat)}</label>
          <div class="field span2" data-f-icones${icones ? '' : ' hidden'}><span>Icône <small class="muted">· dans la couleur de sa catégorie</small></span>${choixIcones(e, cat(e.cat).couleur)}</div>
          <label class="field" data-pour="login"><span>${h(e.loginLib || 'Identifiant')}</span><input value="${h(e.login || '')}" placeholder="adresse e-mail, nom d'utilisateur…"></label>
          <label class="field" data-pour="login cle"><span>${e.sorte === 'cle' ? 'Clé' : 'Mot de passe'}</span><span class="unit"><input type="password" class="mono" value="${h(e.mdp || '')}" data-f-mdp>
            <button class="btn xs icon ghost" type="button" data-f-voir title="Voir">${ico('eye', 'xs')}</button><button class="btn xs ghost" type="button" data-f-generer>${ico('refresh', 'xs')}Générer</button></span></label>
          <label class="field span2" data-pour="login cle"><span>Sites où il peut partir</span><input class="mono" value="${h((e.sites || []).join(', '))}" placeholder="edf.fr, *.edf.fr"><small class="muted">Une app ne l'envoie que là. L'extension ne le remplira que là.</small></label>
          <label class="field span2" data-pour="login"><span>Code 2FA</span><span class="row"><input class="mono grow" placeholder="la clé secrète, ou l'adresse otpauth://…" value="${e.totp ? '••••••••••••••••' : ''}"><button class="btn sm" type="button" data-f-qr>${ico('qr', 'sm')}Lire un QR code</button></span></label>
          <label class="field span2" data-pour="note"><span>Note</span><textarea rows="5" placeholder="Scellée, comme un mot de passe.">${e.sorte === 'note' ? '••••' : ''}</textarea></label>
          <label class="field span2" data-pour="login cle"><span>Notes</span><textarea rows="2" placeholder="Scellées.">${e.notes ? '••••' : ''}</textarea></label>
        </div>
        <div class="cf-champs" data-pour="login cle"><div class="row"><b class="small grow">Champs en plus</b><button class="btn xs" type="button" data-f-champ>${ico('plus', 'xs')}Ajouter un champ</button></div>
          ${(e.champs || []).map(([l, v, sc]) => `<div class="cf-champ"><input value="${h(l)}"><input class="mono" type="${sc ? 'password' : 'text'}" value="${h(v)}"><label class="row small"><span class="switch"><input type="checkbox"${sc ? ' checked' : ''}><i></i></span>scellé</label><button class="btn xs icon ghost" type="button" title="Retirer">${ico('x', 'xs')}</button></div>`).join('') || '<p class="small muted">Un code PIN, un numéro de client, une question secrète…</p>'}</div>
        <div class="cf-form-mika"><b class="small">${ico('sparkle', 'xs')}Pour Mika</b>
          <div class="seg mika" data-seg="cf-f-mika" role="group"><button type="button" data-v="cat" aria-pressed="${n === 'cat'}">Comme la catégorie</button>${NIVEAUX.map(([k, lib, i]) => `<button type="button" data-v="${k}" aria-pressed="${k === n}">${ico(i, 'xs')}${h(lib)}</button>`).join('')}</div>
          <label class="field"><span>Sa clé dans le code</span><span class="row"><code class="cf-code-pre">api.password("</code><input class="mono cf-cle" value="${h(e.cle || '')}" placeholder="edf"><code class="cf-code-pre">")</code></span></label></div>
      </div>`,
      pied: `<span class="small muted grow">${x && x.versions != null ? 'L\'ancienne valeur reste dans ses versions.' : 'Tout est scellé dès l\'enregistrement.'}</span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-f-ok>Enregistrer</button>` });
    const scrim = el.parentElement;
    const sorte = (s) => el.querySelectorAll('[data-pour]').forEach((n) => { n.hidden = !n.dataset.pour.split(' ').includes(s); });
    sorte(e.sorte);
    el.addEventListener('mika:seg', (ev) => { if (ev.detail.nom === 'cf-sorte') sorte(ev.detail.valeur); });
    // l'icône : le rond à gauche du nom ouvre le jeu ; le choix, le nom et la catégorie le redessinent
    const apercu = () => {
      e.nom = el.querySelector('[data-f-nom]').value || 'Nouvelle';
      e.cat = el.querySelector('[data-f="cat"]').value;
      const b = el.querySelector('[data-f-ico]');
      b.querySelector('.cf-av').outerHTML = avatar(e);
      el.querySelector('.cf-icones').style.setProperty('--c', `var(--cf-${cat(e.cat).couleur})`);
      el.querySelector('.cf-ico-sans .cf-av').outerHTML = avatar({ ...e, ico: '' });
    };
    M.on(scrim, '[data-f-ico]', 'click', (ev, b) => { const p = el.querySelector('[data-f-icones]'); p.hidden = !p.hidden; b.setAttribute('aria-expanded', String(!p.hidden)); });
    M.on(scrim, '[data-pick-ico]', 'click', (ev, b) => {
      e.ico = b.dataset.pickIco;
      el.querySelectorAll('[data-pick-ico]').forEach((y) => y.classList.toggle('on', y === b));
      apercu();
    });
    el.addEventListener('input', (ev) => { if (ev.target.matches('[data-f-nom]')) apercu(); });
    el.addEventListener('change', (ev) => { if (ev.target.matches('[data-f="cat"]')) apercu(); });
    const mdp = el.querySelector('[data-f-mdp]');
    M.on(scrim, '[data-f-voir]', 'click', () => { mdp.type = mdp.type === 'password' ? 'text' : 'password'; });
    M.on(scrim, '[data-f-generer]', 'click', () => { mdp.value = motDePasse({ long: 20, maj: true, chiffres: true, symboles: true }); mdp.type = 'text'; M.toast('Un mot de passe neuf : enregistre pour le garder', { ico: 'refresh' }); });
    M.on(scrim, '[data-f-qr]', 'click', () => M.toast('Maquette : choisir une capture du QR code ; le serveur en lit la clé.', { ico: 'qr' }));
    M.on(scrim, '[data-f-champ]', 'click', () => M.toast('Maquette : une ligne de plus (nom, valeur, scellé).', { ico: 'plus' }));
    M.on(scrim, '[data-f-ok]', 'click', () => { if (x) x.ico = e.ico; M.fermerModal(); M.toast(x ? `« ${x.nom} » enregistrée` : 'Entrée créée'); M.rafraichir(); });
    if (genererTout) { mdp.value = motDePasse({ long: 20, maj: true, chiffres: true, symboles: true }); mdp.type = 'text'; }
  }

  const COULEURS = ['indigo', 'bleu', 'sarcelle', 'vert', 'ambre', 'orange', 'violet', 'ardoise'];
  const ICONES = ['user', 'heart', 'teams', 'shield', 'tag', 'at', 'code', 'wifi', 'globe', 'server', 'book', 'star'];
  function regCategorie(id) {
    const c = cat(id) || { nom: '', ico: 'folder', couleur: 'indigo', mika: 'connait' };
    const el = M.modal({ titre: id ? `Catégorie « ${c.nom} »` : 'Nouvelle catégorie',
      corps: `<div class="cf-form"><label class="field"><span>Nom</span><input value="${h(c.nom)}" placeholder="Maison, Jeux…"></label>
        <div class="field"><span>Icône</span><div class="cf-pick">${ICONES.map((i) => `<button type="button" class="${i === c.ico ? 'on' : ''}" data-pick>${ico(i, 'sm')}</button>`).join('')}</div></div>
        <div class="field"><span>Couleur</span><div class="cf-pick">${COULEURS.map((k) => `<button type="button" class="cf-swatch${k === c.couleur ? ' on' : ''}" style="--c:var(--cf-${k})" data-pick title="${k}"></button>`).join('')}</div></div>
        <div class="field"><span>${ico('sparkle', 'xs')}Pour Mika, par défaut</span><div class="seg mika" data-seg="cf-c-mika" role="group">${NIVEAUX.map(([k, lib, i]) => `<button type="button" data-v="${k}" aria-pressed="${k === c.mika}">${ico(i, 'xs')}${h(lib)}</button>`).join('')}</div>
          <small class="muted">Les entrées qui ont leur propre niveau le gardent.</small></div>
        <div class="field"><span>Partager toute la catégorie</span>
          ${(c.partage || []).map(([q, nv]) => `<div class="row cf-cat-p">${av(q, 'xs')}<span class="grow">${h(M.who(q).nom)}</span><select class="sm-select"><option${nv === 'utiliser' ? ' selected' : ''}>Utiliser</option><option>Modifier</option></select><button class="btn xs ghost danger" type="button">Retirer</button></div>`).join('')}
          <div><button class="btn xs" type="button" data-c-partager>${ico('user-plus', 'xs')}Partager avec quelqu'un</button></div>
          <small class="muted">Ce que tu y ranges ensuite leur est partagé aussi.</small></div></div>`,
      pied: `${id ? '<button class="btn ghost danger" type="button" data-c-suppr>Supprimer</button>' : ''}<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-close>Enregistrer</button>` });
    const scrim = el.parentElement;
    M.on(scrim, '[data-pick]', 'click', (e, b) => { b.parentElement.querySelectorAll('button').forEach((x) => x.classList.toggle('on', x === b)); });
    M.on(scrim, '[data-c-partager]', 'click', () => M.toast('Maquette : choisir une personne qui a un compte (Léa, Julien).', { ico: 'user-plus' }));
    M.on(scrim, '[data-c-suppr]', 'click', () => M.toast('Maquette : ses entrées iraient dans « Personnel ».', { ico: 'info' }));
  }

  function partager(x) {
    const gens = Object.entries(M.D.personnes).filter(([, p]) => p.compte);
    M.modal({ titre: `Partager « ${x.nom} »`, taille: 'narrow',
      corps: `<div class="cf-form"><div class="field"><span>Avec</span><div class="cf-qui-choix">${gens.map(([k, p]) => `<label class="row"><input type="radio" name="cfq"${k === 'julien' ? ' checked' : ''}>${av(k, 'xs')}${h(p.nom)}</label>`).join('')}</div>
          <small class="muted">Seulement les personnes qui ont un compte.</small></div>
        <div class="field"><span>Comment</span><div class="seg" data-seg="cf-p-comment" role="group"><button type="button" data-v="carte" aria-pressed="true">${ico('clock', 'xs')}Carte 24 h</button><button type="button" data-v="utiliser" aria-pressed="false">Utiliser</button><button type="button" data-v="modifier" aria-pressed="false">Modifier</button></div>
          <small class="muted">Une carte à usage limité arrive dans son chat et s'éteint au bout de 24 h. Un partage dure jusqu'à ce que tu le retires.</small></div></div>`,
      pied: '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-close>Partager</button>' });
  }

  function versions(x) {
    const v = Array.from({ length: x.versions }, (_, i) => [i === 0 ? x.modifie : ['2 oct. 2026', '14 mai 2026', '9 janv. 2026'][i - 1] || '14 mars 2025', i === 0 ? 'toi · web' : 'toi · Android']);
    M.modal({ titre: `Versions précédentes · ${x.nom}`, taille: 'narrow',
      corps: `<ul class="cf-people">${v.map(([d, q], i) => `<li><span class="cf-qui-srv">${ico('history', 'sm')}</span><span class="grow"><b>Version ${x.versions - i}</b><small>remplacée le ${h(d)} · ${h(q)}</small></span>
        <button class="btn xs icon ghost" type="button" title="Révéler">${ico('eye', 'xs')}</button><button class="btn xs" type="button" data-close>Restaurer</button></li>`).join('')}</ul>
        <p class="small muted">Les dix dernières valeurs restent scellées. Restaurer en fait la valeur courante ; celle d'aujourd'hui devient une version.</p>`,
      pied: '<span class="grow"></span><button class="btn" type="button" data-close>Fermer</button>' });
  }

  function importer() {
    const el = M.modal({ titre: 'Importer des mots de passe', taille: 'wide',
      corps: `<div class="cf-import" data-imp-1><div class="cf-sources">${[
          ['kdbx', 'KeePass', '.kdbx, avec son mot de passe'], ['bitwarden', 'Bitwarden', 'export .json non chiffré'],
          ['nav', 'Un navigateur', '.csv de Chrome, Firefox ou Edge'], ['csv', 'Un autre gestionnaire', '.csv de 1Password, KeePassXC…'],
        ].map(([k, t, d], i) => `<label class="cf-source"><input type="radio" name="cfsrc"${i === 0 ? ' checked' : ''}><b>${h(t)}</b><small>${h(d)}</small></label>`).join('')}</div>
        <div class="cf-drop">${ico('upload')}<b>Dépose le fichier ici</b><span class="small muted">ou <button class="lienbtn" type="button">choisis-le</button> · Coffre-perso.kdbx</span></div>
        <label class="field"><span>Mot de passe du fichier KeePass</span><input type="password" value="••••••••••"></label>
        <p class="small muted">Le fichier est lu sur le serveur, puis effacé : il n'est pas gardé.</p></div>
      <div class="cf-import" data-imp-2 hidden>
        <div class="facts"><span><b>143</b>&nbsp;entrées</span><span><b>9</b>&nbsp;groupes</span><span><b>12</b>&nbsp;avec un code 2FA</span><span class="cf-warn-txt"><b>6</b>&nbsp;déjà dans ton coffre</span></div>
        <h4 class="cf-h4">Les groupes deviennent des catégories</h4>
        <table class="tbl"><thead><tr><th>Groupe dans KeePass</th><th class="num">Entrées</th><th>Va dans</th></tr></thead><tbody>
          ${[['Internet', 41, 'perso'], ['Banque', 9, 'banque'], ['Boulot', 22, 'travail'], ['Achats en ligne', 30, 'achats'], ['Réseaux', 14, 'social'], ['Dev', 18, 'dev'], ['Jeux', 6, '+Jeux'], ['Maison', 2, 'famille'], ['Corbeille', 1, '-']].map(([g, n, c]) =>
            `<tr><td>${h(g)}</td><td class="num">${n}</td><td><select class="sm-select">${CATS.map((k) => `<option${k.id === c ? ' selected' : ''}>${h(k.nom)}</option>`).join('')}<option${c === '+Jeux' ? ' selected' : ''}>Nouvelle : « Jeux »</option><option${c === '-' ? ' selected' : ''}>Ne pas importer</option></select></td></tr>`).join('')}</tbody></table>
        <div class="cf-imp-row"><b class="small">Les 6 déjà dans ton coffre</b><div class="seg" data-seg="cf-doublons" role="group"><button type="button" data-v="montrer" aria-pressed="true">Les montrer après</button><button type="button" data-v="ignorer" aria-pressed="false">Les ignorer</button><button type="button" data-v="garder" aria-pressed="false">Garder les deux</button></div></div>
        <div class="cf-imp-row"><b class="small">${ico('sparkle', 'xs')}Pour Mika, ce qui arrive est</b><div class="seg mika" data-seg="cf-imp-mika" role="group">${NIVEAUX.map(([k, lib, i]) => `<button type="button" data-v="${k}" aria-pressed="${k === 'invisible'}">${ico(i, 'xs')}${h(lib)}</button>`).join('')}</div></div>
        <p class="small muted">Invisible par défaut : tu ouvres ensuite à Mika ce que tu veux, catégorie par catégorie.</p></div>`,
      pied: '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn primary" type="button" data-imp-suite>Lire le fichier</button>' });
    const scrim = el.parentElement;
    M.on(scrim, '[data-imp-suite]', 'click', (e, b) => {
      if (!el.querySelector('[data-imp-2]').hidden) { M.fermerModal(); M.toast('137 entrées importées, en Invisible pour Mika'); return; }
      el.querySelector('[data-imp-1]').hidden = true; el.querySelector('[data-imp-2]').hidden = false; b.textContent = 'Importer 137 entrées';
    });
  }

  /* ── L'icône depuis la fiche (validé le 2026-12-02) ─────────────── */
  function fermerPop() { document.querySelectorAll('.cf-pop').forEach((p) => p.remove()); }
  function popIcone(b, x) {
    fermerPop();
    const couleur = x.de ? 'ardoise' : cat(x.cat).couleur;
    const pop = document.createElement('div');
    pop.className = 'cf-pop';
    pop.setAttribute('role', 'dialog');
    pop.innerHTML = `<div class="cf-pop-h"><b>Icône de « ${h(x.nom)} »</b><span class="small muted">${x.de ? 'à son propriétaire : il la voit aussi' : `dans la couleur de « ${h(cat(x.cat).nom)} »`}</span></div>${choixIcones(x, couleur)}`;
    document.body.appendChild(pop);
    const r = b.getBoundingClientRect();
    pop.style.left = Math.min(r.left, innerWidth - pop.offsetWidth - 12) + 'px';
    pop.style.top = (r.bottom + 6) + 'px';
    M.on(pop, '[data-pick-ico]', 'click', (e, y) => {
      x.ico = y.dataset.pickIco;
      fermerPop();
      M.toast(x.ico ? `« ${x.nom} » : icône « ${NOM_ICONE[x.ico]} »` : `« ${x.nom} » : ses initiales`, { ico: x.ico || 'check' });
      M.rafraichir();
    });
  }
  addEventListener('mousedown', (e) => { if (!e.target.closest('.cf-pop, [data-cf-icone]')) fermerPop(); });
  addEventListener('keydown', (e) => { if (e.key === 'Escape') fermerPop(); });
  addEventListener('hashchange', fermerPop);

  /* ── Glisser-déposer (validé le 2026-12-02) ───────────────────────
     Une entrée à toi se glisse de la liste sur une catégorie (la ranger), sur « Hors catégorie », ou sur Favoris. Pendant
     le geste, la colonne montre où elle peut aller, et son pied dit ce que ça change : qui la verra, ce que Mika en fera.
     Une catégorie se glisse entre les autres pour les ranger. Sur un téléphone, rien ne glisse : « Déplacer vers… ». */
  const glisse = { entree: null, cat: null };
  const nomCible = (c) => (c === 'favoris' ? 'Favoris' : c ? cat(c).nom : 'Hors catégorie');
  function consequences(x, cible) {
    if (cible === 'favoris') return x.fav ? `<b>Déjà dans tes favoris.</b>` : `<b>Mettre « ${h(x.nom)} » en favori</b><span>Sa catégorie ne change pas.</span>`;
    if ((cible || null) === (x.cat || null)) return `<b>Elle y est déjà.</b>`;
    const avant = x.cat ? cat(x.cat) : null, apres = cible ? cat(cible) : null;
    const qui = (c) => (c && c.partage ? c.partage.map(([q, nv]) => [q, nv]) : []);
    const gagnent = qui(apres).filter(([q]) => !qui(avant).some(([p]) => p === q));
    const perdent = qui(avant).filter(([q]) => !qui(apres).some(([p]) => p === q));
    const nAvant = x.mika || (avant ? avant.mika : 'invisible'), nApres = x.mika || (apres ? apres.mika : 'invisible');
    const lignes = [
      x.mika ? `<span>${ico('sparkle', 'xs')}<span>Mika : garde son niveau à elle, <b class="cf-niv-txt n-${x.mika}">${h(NIV[x.mika][1])}</b></span></span>`
        : nAvant === nApres ? `<span>${ico('sparkle', 'xs')}<span>Mika : toujours <b class="cf-niv-txt n-${nApres}">${h(NIV[nApres][1])}</b></span></span>`
          : `<span class="cf-dep-mika">${ico('sparkle', 'xs')}<span>Mika : <s>${h(NIV[nAvant][1])}</s> → <b class="cf-niv-txt n-${nApres}">${h(NIV[nApres][1])}</b></span></span>`,
      ...gagnent.map(([q, nv]) => `<span class="cf-dep-plus">${ico('user-plus', 'xs')}<span>${h(M.who(q).court)} la verra (${nv === 'modifier' ? 'Modifier' : 'Utiliser'})</span></span>`),
      ...perdent.map(([q]) => `<span class="cf-dep-moins">${ico('x', 'xs')}<span>${h(M.who(q).court)} ne la verra plus</span></span>`),
    ];
    return `<b>Ranger « ${h(x.nom)} » dans « ${h(nomCible(cible))} »</b>${lignes.join('')}`;
  }
  function montrerCible(sec, cible) {
    const x = trouver(glisse.entree);
    sec.querySelectorAll('[data-cf-cible]').forEach((a) => a.classList.toggle('sur', cible !== undefined && a.dataset.cfCible === cible));
    const d = sec.querySelector('[data-cf-depot]');
    if (d) d.innerHTML = cible === undefined ? `<b>Dépose-la sur une catégorie</b><span><span>Ou sur Favoris. Échap pour annuler.</span></span>` : consequences(x, cible);
  }
  function commencer(sec, id) {
    glisse.entree = id;
    const x = trouver(id);
    const split = sec.querySelector('.cf-split');
    split.classList.add('cf-glisse');
    sec.querySelectorAll('[data-cf-cible]').forEach((a) => a.classList.toggle('ici', a.dataset.cfCible === (x.cat || '') || (a.dataset.cfCible === 'favoris' && !!x.fav)));
    sec.querySelector(`[data-cf-glisser="${id}"]`)?.classList.add('cf-leve');
    montrerCible(sec);
  }
  function finir(sec) {
    glisse.entree = null; glisse.cat = null;
    sec.querySelector('.cf-split')?.classList.remove('cf-glisse', 'cf-range');
    sec.querySelectorAll('.cf-leve, .sur, .ici, .avant, .apres').forEach((n) => n.classList.remove('cf-leve', 'sur', 'ici', 'avant', 'apres'));
  }
  function deposer(x, cible) {
    if (cible === 'favoris') {
      if (x.fav) return;
      x.fav = true; M.rafraichir();
      M.toast(`« ${x.nom} » est dans tes favoris`, { ico: 'star' });
      return;
    }
    if ((cible || null) === (x.cat || null)) return;
    const avant = x.cat;
    x.cat = cible || null;
    M.rafraichir();
    M.toast(`« ${h(x.nom)} » rangée dans « ${h(nomCible(cible))} » <button class="toast-act" type="button" data-cf-annuler="${x.id}|${avant || ''}">Annuler</button>`, { ico: 'folder', html: true, duree: 6000 });
  }
  function brancherGlisser(sec) {
    sec.addEventListener('dragstart', (e) => {
      const row = e.target.closest && e.target.closest('[data-cf-glisser]');
      const c = e.target.closest && e.target.closest('[data-cf-cat]');
      if (row) {
        const x = trouver(row.dataset.cfGlisser);
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('application/x-mika-entree', x.id);
        const f = document.createElement('div');
        f.className = 'cf-fantome';
        f.innerHTML = `${avatar(x)}<b>${h(x.nom)}</b>`;
        document.body.appendChild(f);
        e.dataTransfer.setDragImage(f, 18, 18);
        setTimeout(() => f.remove(), 0);
        setTimeout(() => commencer(sec, x.id), 0);
      } else if (c) {
        glisse.cat = c.dataset.cfCat;
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('application/x-mika-categorie', glisse.cat);
        setTimeout(() => { sec.querySelector('.cf-split').classList.add('cf-range'); c.classList.add('cf-leve'); }, 0);
      }
    });
    sec.addEventListener('dragover', (e) => {
      if (glisse.entree) {
        const t = e.target.closest('[data-cf-cible]');
        if (!t) { montrerCible(sec); return; }
        e.preventDefault();
        e.dataTransfer.dropEffect = 'move';
        if (!t.classList.contains('sur')) montrerCible(sec, t.dataset.cfCible);
      } else if (glisse.cat) {
        const t = e.target.closest('[data-cf-cat]');
        sec.querySelectorAll('.avant, .apres').forEach((n) => n.classList.remove('avant', 'apres'));
        if (!t || t.dataset.cfCat === glisse.cat) return;
        e.preventDefault();
        const r = t.getBoundingClientRect();
        t.classList.add(e.clientY < r.top + r.height / 2 ? 'avant' : 'apres');
      }
    });
    sec.addEventListener('drop', (e) => {
      e.preventDefault();
      if (glisse.entree) {
        const t = e.target.closest('[data-cf-cible]');
        const x = trouver(glisse.entree);
        finir(sec);
        if (t) deposer(x, t.dataset.cfCible);
      } else if (glisse.cat) {
        const t = e.target.closest('[data-cf-cat]');
        const avantT = t && t.classList.contains('avant');
        const qui = glisse.cat;
        finir(sec);
        if (!t || t.dataset.cfCat === qui) return;
        const c = CATS.splice(CATS.findIndex((y) => y.id === qui), 1)[0];
        CATS.splice(CATS.findIndex((y) => y.id === t.dataset.cfCat) + (avantT ? 0 : 1), 0, c);
        M.rafraichir();
        M.toast(`« ${c.nom} » rangée`, { ico: 'sort' });
      }
    });
    sec.addEventListener('dragend', () => finir(sec));
    addEventListener('keydown', (e) => { if (e.key === 'Escape' && (glisse.entree || glisse.cat)) finir(sec); });
  }
  // Annuler un dépôt, depuis son toast (posé hors de l'écran)
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-cf-annuler]');
    if (!b) return;
    const [id, c] = b.dataset.cfAnnuler.split('|');
    trouver(id).cat = c || null;
    b.closest('.toast')?.remove();
    M.rafraichir();
    M.toast('Remise à sa place', { ico: 'refresh' });
  });

  /* Les états figés, pour les captures : ?glisser=<entrée>><cible> (une entrée au-dessus d'une catégorie ; cible vide :
     Hors catégorie), ?ranger=<catégorie>><avant celle-ci>, ?icones=<entrée> (le formulaire, le jeu ouvert),
     ?choix=<entrée> (le choix depuis la fiche). */
  const Q = new URLSearchParams(location.search);
  function figer(sec) {
    const g = Q.get('glisser');
    if (g) {
      const [id, cible] = g.split('>');
      commencer(sec, id);
      montrerCible(sec, cible);
      sec.querySelectorAll('[data-cf-cible]').forEach((a) => a.classList.toggle('sur', a.dataset.cfCible === cible));
      glisse.entree = null;
    }
    const rg = Q.get('ranger');
    if (rg) {
      const [c, avant] = rg.split('>');
      sec.querySelector('.cf-split').classList.add('cf-range');
      sec.querySelector(`[data-cf-cat="${c}"]`)?.classList.add('cf-leve');
      sec.querySelector(`[data-cf-cat="${avant}"]`)?.classList.add('avant');
    }
  }
  let ouvert = false;
  function ouvrirDemande() {
    if (ouvert) return;
    ouvert = true;
    const i = Q.get('icones'), c = Q.get('choix');
    if (i && trouver(i)) formEntree(trouver(i), false, true);
    if (c && trouver(c)) setTimeout(() => { const b = document.querySelector(`[data-cf-icone="${c}"]`); if (b) popIcone(b, trouver(c)); }, 50);
  }

  /* ── L'écran ─────────────────────────────────────────────────────── */
  function vue(body, ctx) {
    const r = lire(ctx);
    if (!r.e) { const p = liste(r.f)[0]; if (p) r.e = p.id; }
    body.innerHTML = `<div class="split cf-split${etat.lire ? ' lire' : ''}">${colonne(r)}${milieu(r)}${droite(r)}</div>`;
    figer(body);
    setTimeout(ouvrirDemande, 0);
  }

  // Révéler 30 s, puis masquer de nouveau.
  function reveler(id) {
    etat.revele[id] = !etat.revele[id];
    if (etat.revele[id]) {
      M.toast('Révélé · masqué de nouveau dans 30 s · inscrit à l\'historique', { ico: 'eye' });
      clearTimeout(reveler['t' + id]);
      reveler['t' + id] = setTimeout(() => { etat.revele[id] = false; if (M.ctx && M.ctx.screen === 'coffre') M.rafraichir(); }, 30000);
    }
    M.rafraichir();
  }

  // Le code 2FA et son anneau, à la seconde.
  setInterval(() => {
    document.querySelectorAll('[data-totp]').forEach((el) => { const x = trouver(el.dataset.totp); if (x) el.textContent = code2fa(x); });
    document.querySelectorAll('[data-ring]').forEach((el) => { el.style.setProperty('--p', resteTotp() / 30); el.querySelector('b').textContent = resteTotp(); });
  }, 1000);

  M.register('coffre', {
    titre: 'Coffre',
    sousTitre: () => `${E.filter((x) => !x.de).length} entrées`,
    actions: () => `<button class="btn" type="button" data-cf-generer>${ico('refresh', 'sm')}<span class="lbl">Générer</span></button>
      <button class="btn" type="button" data-cf-importer>${ico('upload', 'sm')}<span class="lbl">Importer</span></button>
      <button class="btn primary" type="button" data-cf-nouvelle>${ico('plus', 'sm')}<span class="lbl">Nouvelle entrée</span></button>`,
    monte(sec) {
      brancherGlisser(sec);
      M.on(sec, '[data-cf-icone]', 'click', (e, b) => popIcone(b, trouver(b.dataset.cfIcone)));
      M.on(sec, '.cf-li', 'click', () => { etat.lire = true; });
      M.on(sec, '[data-cf-retour]', 'click', () => { etat.lire = false; });
      M.on(sec, '[data-cf-reveler]', 'click', (e, b) => reveler(b.dataset.cfReveler));
      M.on(sec, '[data-cf-copier]', 'click', (e, b) => M.toast(b.dataset.cfCopier.startsWith('api.') ? `Copié : ${b.dataset.cfCopier}` : 'Copié · le presse-papier se vide dans 30 s · inscrit à l\'historique', { ico: 'copy' }));
      M.on(sec, '[data-cf-fav]', 'click', (e, b) => { const x = trouver(b.dataset.cfFav); x.fav = !x.fav; M.rafraichir(); });
      M.on(sec, '[data-cf-generer]', 'click', () => generateur());
      M.on(sec, '[data-cf-importer]', 'click', importer);
      M.on(sec, '[data-cf-nouvelle]', 'click', () => formEntree(null));
      M.on(sec, '[data-cf-modifier]', 'click', (e, b) => formEntree(trouver(b.dataset.cfModifier), b.hasAttribute('data-cf-generer-dans')));
      M.on(sec, '[data-cf-partager]', 'click', (e, b) => partager(trouver(b.dataset.cfPartager)));
      M.on(sec, '[data-cf-versions]', 'click', (e, b) => versions(trouver(b.dataset.cfVersions)));
      M.on(sec, '[data-cf-cat-regler]', 'click', (e, b) => regCategorie(b.dataset.cfCatRegler));
      M.on(sec, '[data-cf-cat-nouvelle]', 'click', () => regCategorie(null));
      M.on(sec, '[data-cf-retirer-app]', 'click', (e, b) => M.toast(`« ${b.dataset.cfRetirerApp} » ne peut plus s'en servir ; sa prochaine demande repassera par une carte.`, { ico: 'x' }));
      M.on(sec, '[data-cf-retirer-p]', 'click', () => M.toast('Partage retiré · inscrit à l\'historique', { ico: 'x' }));
      M.on(sec, '[data-cf-quitter]', 'click', () => M.toast('Tu ne la recevras plus ; Léa le verra dans son historique.', { ico: 'x' }));
      M.on(sec, '[data-cf-site]', 'click', (e) => { e.preventDefault(); M.toast('Maquette : ouvre le site dans un onglet.', { ico: 'external' }); });
      M.on(sec, '[data-cf-tri]', 'click', (e, b) => M.menu(b, [{ entete: 'Trier' }, { label: 'Par nom', coche: etat.tri === 'nom', action: () => { etat.tri = 'nom'; M.rafraichir(); } }, { label: 'Par date de changement', coche: etat.tri === 'change', action: () => { etat.tri = 'change'; M.rafraichir(); } }]));
      M.on(sec, '[data-cf-filtres]', 'click', (e, b) => M.menu(b, [
        { label: 'Tout', ico: 'key', action: () => M.go(lien('tout')) }, { label: 'Favoris', ico: 'star', action: () => M.go(lien('favoris')) }, 'sep', { entete: 'Catégories' },
        ...CATS.map((c) => ({ label: c.nom, ico: c.ico, action: () => M.go(lien('cat-' + c.id)) })), 'sep',
        { label: 'Partagées avec moi', ico: 'users', action: () => M.go(lien('recus')) }, { label: 'Que tu partages', ico: 'user-plus', action: () => M.go(lien('partages')) }, { label: 'À revoir', ico: 'shield-check', action: () => M.go(lien('sante')) },
      ], { align: 'left' }));
      M.on(sec, '[data-cf-plus]', 'click', (e, b) => {
        const x = trouver(b.dataset.cfPlus);
        M.menu(b, [
          { label: 'Faire passer à quelqu\'un', ico: 'send', action: () => partager(x) },
          { label: 'Dupliquer', ico: 'copy', action: () => M.toast('Copie créée : « ' + x.nom + ' (copie) »') },
          { label: 'Déplacer vers…', ico: 'folder', action: () => M.toast('Maquette : choisir une catégorie.', { ico: 'folder' }) },
          ...(x.versions ? [{ label: 'Versions précédentes', ico: 'history', action: () => versions(x) }] : []),
          'sep', { label: 'Supprimer', ico: 'trash', danger: true, action: () => M.toast('Maquette : supprimée avec ses versions et son historique ; les apps qui s\'en servaient reçoivent « introuvable ».', { ico: 'trash', duree: 4200 }) },
        ]);
      });
      sec.addEventListener('input', (e) => {
        if (!e.target.matches('[data-cf-q]')) return;
        etat.q = e.target.value; const pos = e.target.selectionStart;
        M.rafraichir();
        const q = sec.querySelector('[data-cf-q]'); q.focus(); q.setSelectionRange(pos, pos);
      });
      sec.addEventListener('mika:seg', (e) => {
        const r = lire(M.ctx), x = trouver(r.e) || liste(r.f)[0];
        if (e.detail.nom === 'cf-histo') { etat.histo = e.detail.valeur; M.rafraichir(); }
        if (e.detail.nom === 'cf-mika' && x) {
          x.mika = e.detail.valeur;
          M.toast(`Mika : « ${NIV[x.mika][1]} » pour « ${x.nom} »`, { mika: true });
          M.rafraichir();
        }
      });
    },
    rendu: vue,
    recherche: () => E.map((x) => ({ groupe: 'Coffre', titre: x.nom, sous: sousTitre(x), ico: x.sorte === 'note' ? 'file' : 'key', route: lien(x.de ? 'recus' : 'tout', x.id) })),
    notes: (ctx) => [
      { groupe: 'Le Coffre (proposé le 2026-12-01)', statut: 'decide', titre: 'Clé du serveur', texte: 'scellé par la clé du serveur, comme les secrets des réglages ; pas de mot de passe maître ; révéler et copier demandent ta session', src: 'app/settings.py (Fernet) · output/coffre/CONCEPTION.md' },
      { statut: 'decide', titre: 'Quatre niveaux pour Mika', texte: 'par catégorie, changeables entrée par entrée ; la ligne par défaut d\'un tableau de droits de la sorte « coffre » (ADR 0316), les règles fines dans Outils › Droits' },
      { statut: 'decide', titre: 'Elle s\'en sert sans le voir', texte: 'api.password("edf") rend une référence ; l\'hôte de la Forge la remplace en envoyant, seulement vers les sites de l\'entrée, et masque la valeur dans ce qui revient', src: 'adapters/forge/http.py' },
      { statut: 'existe', titre: 'Le scellé et la règle des secrets', texte: 'Settings.seal / _sealed ; un secret ne quitte son adaptateur que par une référence (ADR 0311)', src: 'app/settings.py · tests/architecture/test_secrets_stay_out_of_the_journal.py' },
      { statut: 'existe', titre: 'Les réglages secrets des apps', texte: 'type: secret, lus en clair par une app validée ; ils restent possibles', src: 'adapters/forge/manifest.py' },
      { statut: 'manque', titre: 'Tout le reste', texte: 'la base « vault », le port, le plugin, l\'API /api/moi/coffre, le TOTP, le générateur, la santé, l\'import' },
      { groupe: 'À trancher', statut: 'À trancher', titre: 'L\'historique', texte: 'proposé : gardé un an ; supprimer une entrée efface ses versions et son historique' },
      { statut: 'À trancher', titre: 'La place dans la barre', texte: 'proposé : après Contacts ; sous « Plus » sur un téléphone' },
      { statut: 'À trancher', titre: 'Le coffre de Mika', texte: 'ses comptes à elle, pour ses propres apps : proposé pour plus tard' },
      { statut: 'À trancher', titre: '« 2FA possible »', texte: 'demande une liste des sites qui proposent un code 2FA (2fa.directory, livrée avec le serveur) ; sinon, on retire ce signal' },
      { statut: 'À trancher', titre: 'L\'import', texte: 'proposé : ce qui arrive est Invisible pour Mika ; les doublons sont montrés, pas fusionnés' },
    ],
  });

  /* Sur un téléphone, le Coffre est sous « Plus » avec Apps, Carte, Outils et Réglages (le menu d'Apps, repris : écouté
     sur window, avant celui de document, pour ne pas le retoucher). */
  const PLUS = [['apps', 'Apps', 'apps'], ['coffre', 'Coffre', 'key'], ['carte', 'Carte', 'map'], ['outils', 'Outils', 'tools'], ['parametres', 'Réglages', 'settings']];
  window.addEventListener('click', (e) => {
    const b = e.target.closest('[data-tab-plus]');
    if (!b) return;
    e.stopImmediatePropagation();
    M.menu(b, PLUS.map(([k, l, i]) => ({ label: l, ico: i, coche: M.route().screen === k ? true : null, action: () => M.go('#' + k) })));
  }, true);
  const majPlus = () => { const b = document.querySelector('[data-tab-plus]'); if (b && M.route().screen === 'coffre') b.classList.add('on'); };
  addEventListener('hashchange', () => setTimeout(majPlus, 0));
  addEventListener('load', () => setTimeout(majPlus, 0));

  M.coffre = { E, CATS, NIV, trouver, code2fa, resteTotp, colorer, avatar, ICONES_ENTREE };
})();
