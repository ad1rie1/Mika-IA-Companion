/* Coffre (proposé le 2026-12-01, pas encore validé ; output/coffre/CONCEPTION.md) : tes mots de passe, tes clés d'API
   et tes notes sécurisées. C'est l'écran Coffre du web (`frontend/Web/maquette/ecrans/coffre.js`, validé le 2026-12-01)
   sur un téléphone, sur les mêmes données (`frontend/Web/maquette/ecrans/coffre-donnees.js`, lu là où il est) : la liste,
   puis la fiche en page, en onglets Fiche · Partages · Historique. La colonne des catégories du web devient une feuille
   (toucher le titre) et des puces ; ses fenêtres deviennent des pages en plein écran (créer et modifier une entrée,
   régler une catégorie, importer) ou des feuilles (générer, partager, les versions, déplacer, trier).

   Les écrans validés ne se retouchent pas : ce fichier ajoute l'écran `coffre` et se pose sur le tiroir (« Coffre » après
   Contacts) et sur Plus (variante barre). Le chat et Paramètres › Services MCP : `coffre-ailleurs.js`.
   Routes : #coffre[/<vue>[/<entrée>[/partages|historique][/<feuille>]]] — vue : tout, favoris, cat-<catégorie>, recus,
   partages, sante ; feuille : versions, partager, deplacer, supprimer. Et #coffre/tiroir, /vues, /generer, /nouvelle,
   /modifier/<entrée>[/generer], /categorie/<catégorie>|nouvelle, /importer[/apercu]. */
(function () {
  const { h, ico, av } = A;
  if (!window.COFFRE) return;
  const { NIVEAUX, CATS, E, SANTE } = window.COFFRE;
  const NIV = Object.fromEntries(NIVEAUX.map((n) => [n[0], n]));
  const cat = (id) => CATS.find((c) => c.id === id);
  const etat = { q: '', tri: 'nom', revele: {}, histo: 'tout', supprimees: new Set() };
  const vivantes = () => E.filter((x) => !etat.supprimees.has(x.id));
  const trouver = (id) => vivantes().find((x) => x.id === id);
  const MOTS = ['falaise', 'ortie', 'cobalt', 'houle', 'mardi', 'brindille', 'opale', 'tisane', 'givre', 'lanterne', 'cerise', 'boussole'];
  const norm = (s) => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const pluriel = (n, un, plus) => `${n} ${n > 1 ? plus : un}`;

  // ── Ce qu'une entrée est (les mêmes règles que le web) ────────────────
  const niveauDe = (x) => (x.de ? x.mikaDe : x.mika || cat(x.cat).mika);
  const partagesDe = (x) => [
    ...((x.cat && cat(x.cat).partage) || []).map(([q, n]) => ({ qui: q, niveau: n, via: cat(x.cat) })),
    ...(x.partages || []).map(([q, n]) => ({ qui: q, niveau: n })),
  ];
  const partagee = (x) => !x.de && (partagesDe(x).length > 0 || (x.cartes || []).length > 0);
  const santeDe = (x) => x.sante || [];
  const SORTES = { login: 'Identifiant', cle: 'Clé d\'API', note: 'Note sécurisée' };
  const sousTitre = (x) => (x.sorte === 'note' ? 'Note sécurisée' : x.sorte === 'cle' ? `Clé d'API · ${x.sites[0] || ''}` : x.login);
  const nomCourt = (k) => A.who(k).court;

  function avatar(x, taille) {
    const c = x.de ? 'ardoise' : cat(x.cat).couleur;
    const dedans = x.sorte === 'note' ? ico('file', 'sm') : x.sorte === 'cle' ? ico('key', 'sm') : h(A.initiales(x.nom.replace(/[·.]/g, ' ')).slice(0, 2));
    return `<span class="cf-av${taille ? ' ' + taille : ''}" style="--c:var(--cf-${c})">${dedans}</span>`;
  }
  const tuileCat = (c, taille) => `<span class="cf-tile${taille ? ' ' + taille : ''}" style="--c:var(--cf-${c.couleur})">${ico(c.ico, 'sm')}</span>`;
  const marqueMika = (n) => `<span class="cf-niv n-${n}" title="Mika : ${h(NIV[n][1])}">${ico(NIV[n][2], 'xs')}</span>`;
  const qui = (k, taille) => (k === 'mika' ? A.face(taille === 'sm' ? 32 : 40) : k === 'moi' ? av('adrien', taille) : k.startsWith('mcp:') ? `<span class="cf-srv">${ico('server', 'sm')}</span>` : av(k, taille));

  /* Les quatre niveaux de Mika, en tuiles deux par deux (les quatre libellés ne tiennent pas sur une rangée de
     352 dp). `attr` : l'attribut qui porte la valeur ; `cat` : une tuile « Comme la catégorie » en tête (le formulaire). */
  function tuiles(cur, attr, comme) {
    const t = (k, lib, i) => `<button type="button" class="cf-nv${k === cur ? ' on' : ''}" ${attr}="${k}" role="radio" aria-checked="${k === cur}">${ico(i, 'sm')}<span>${h(lib)}</span></button>`;
    return `<div class="cf-niveaux" role="radiogroup" aria-label="Ce que Mika en fait">${comme ? `<button type="button" class="cf-nv large${cur === 'cat' ? ' on' : ''}" ${attr}="cat" role="radio" aria-checked="${cur === 'cat'}">${ico('folder', 'sm')}<span>Comme la catégorie · ${h(NIV[comme][1])}</span></button>` : ''}
      ${NIVEAUX.map(([k, lib, i]) => t(k, lib, i)).join('')}</div>`;
  }

  // ── Les vues et la route ──────────────────────────────────────────────
  const FILTRES = {
    tout: ['Tout', 'key', (x) => !x.de],
    favoris: ['Favoris', 'star', (x) => x.fav],
    recus: ['Partagées avec moi', 'users', (x) => x.de],
    partages: ['Que tu partages', 'user-plus', partagee],
    sante: ['À revoir', 'shield-check', (x) => santeDe(x).length > 0],
  };
  const PAGES = ['recus', 'partages', 'sante'];   // des pages à part, avec leur flèche ; les autres vues sont des puces
  const garde = (f) => (f.startsWith('cat-') ? (x) => x.cat === f.slice(4) : (FILTRES[f] || FILTRES.tout)[2]);
  const titreDe = (f) => (f.startsWith('cat-') ? cat(f.slice(4)).nom : FILTRES[f][0]);
  const lien = (f, e, o) => '#coffre/' + [f, e, o && o !== 'fiche' ? o : null].filter(Boolean).join('/');
  const FEUILLES = ['versions', 'partager', 'deplacer', 'supprimer'];
  function lire(args) {
    const [f0, e0, a2, a3] = args;
    const f = f0 && (FILTRES[f0] || (f0.startsWith('cat-') && cat(f0.slice(4)))) ? f0 : 'tout';
    const x = e0 ? trouver(e0) : null;
    const o = ['partages', 'historique'].includes(a2) ? a2 : 'fiche';
    const s = o === 'fiche' ? a2 : a3;
    return { f, x, o, feuille: FEUILLES.includes(s) ? s : null };
  }
  function liste(f) {
    const q = norm(etat.q.trim());
    const l = vivantes().filter(garde(f)).filter((x) => !q || norm([x.nom, x.login, x.cle, (x.sites || []).join(' ')].join(' ')).includes(q));
    const tri = { nom: (a, b) => a.nom.localeCompare(b.nom, 'fr'), change: (a, b) => (a.versions || 0) - (b.versions || 0) };
    return l.sort(tri[etat.tri] || tri.nom);
  }
  const compte = (f) => vivantes().filter(garde(f)).length;

  // ── La liste ──────────────────────────────────────────────────────────
  function ligne(x, f) {
    const n = niveauDe(x), s = santeDe(x);
    const sous = f === 'sante' ? s.map((k) => SANTE[k][0]).join(' · ') : sousTitre(x) + (x.de ? ` · de ${nomCourt(x.de)}` : '');
    return `<button class="li cf-li" type="button" data-go="${lien(f, x.id)}"><span class="lead">${avatar(x)}</span>
      <span class="txt"><b>${h(x.nom)}${x.fav ? `<span class="cf-fav">${ico('star-fill', 'xxs')}</span>` : ''}</b><small>${h(sous)}</small></span>
      <span class="cf-marks">${s.length ? `<span class="cf-warn" title="${h(s.map((k) => SANTE[k][0]).join(', '))}">${ico('alert', 'xs')}</span>` : ''}${x.totp ? `<span title="Code 2FA">${ico('shield-check', 'xs')}</span>` : ''}${partagee(x) ? `<span title="Partagée">${ico('users', 'xs')}</span>` : ''}${n !== 'connait' ? marqueMika(n) : ''}</span></button>`;
  }
  // Les puces : Tout, Favoris, puis chaque catégorie à sa couleur.
  function puces(f) {
    const p = (k, lib, lead) => `<button type="button" class="chip${f === k ? ' on' : ''}" data-cf-vue="${k}" aria-pressed="${f === k}">${f === k ? ico('check', 'xs') : lead}${h(lib)}<span class="n">${compte(k)}</span></button>`;
    return `<div class="chips cf-chips" data-cf-puces>${p('tout', 'Tout', '')}${p('favoris', 'Favoris', ico('star', 'xs'))}
      ${CATS.map((c) => p('cat-' + c.id, c.nom, `<i class="cf-dot" style="--c:var(--cf-${c.couleur})"></i>`)).join('')}</div>`;
  }
  // En tête de « Tout » : À revoir (comme le bilan de Google Gestionnaire de mots de passe) et ce qu'on te partage.
  function raccourcis() {
    const s = vivantes().filter((x) => santeDe(x).length);
    const par = (k) => s.filter((x) => santeDe(x).includes(k)).length;
    const detail = ['faible', 'reutilise', 'ancien'].map((k) => [par(k), SANTE[k][0].toLowerCase()]).filter(([n]) => n).map(([n, l]) => `${n} ${l}${n > 1 && !l.endsWith('s') ? 's' : ''}`).join(', ');
    const recus = vivantes().filter((x) => x.de);
    return `<div class="set-group cf-raccourcis">
      <button class="li" type="button" data-go="#coffre/sante"><span class="lead cf-lead warn">${ico('shield-check')}</span><span class="txt"><b>À revoir</b><small class="two">${pluriel(s.length, 'entrée', 'entrées')} · ${h(detail)}</small></span>${ico('chev-right', 'sm')}</button>
      <button class="li" type="button" data-go="#coffre/recus"><span class="lead cf-lead">${ico('users')}</span><span class="txt"><b>Partagées avec moi</b><small>${pluriel(recus.length, 'entrée', 'entrées')} · de ${h([...new Set(recus.map((x) => nomCourt(x.de)))].join(' et '))}</small></span>${ico('chev-right', 'sm')}</button></div>`;
  }
  function bandeau(f) {
    const c = cat(f.slice(4));
    const partage = c.partage ? ` · partagée avec ${h(c.partage.map(([q]) => nomCourt(q)).join(', '))}` : '';
    return `<div class="cf-strip">${tuileCat(c, 'lg')}<span class="grow"><b>${h(c.nom)}</b><small>Mika : <span class="cf-niv-txt n-${c.mika}">${ico(NIV[c.mika][2], 'xxs')}${h(NIV[c.mika][1])}</span>${partage}</small></span>
      <button class="btn tonal sm" type="button" data-go="#coffre/categorie/${c.id}">${ico('settings')}Régler</button></div>`;
  }
  function corpsListe(f) {
    const l = liste(f);
    let corps;
    if (f === 'sante') {
      const premier = (x) => Object.keys(SANTE).find((k) => santeDe(x).includes(k));
      corps = `<p class="note box cf-lede">${ico('info', 'sm')}<span>Calculé sur le serveur, sans rien envoyer dehors. ${pluriel(l.length, 'entrée', 'entrées')} à revoir.</span></p>`
        + Object.keys(SANTE).map((k) => {
          const g = l.filter((x) => premier(x) === k);
          return g.length ? `<div class="list-head cf-lh-${SANTE[k][1]}">${h(SANTE[k][0])}<span class="cf-lh-n">${g.length}</span></div><p class="note cf-lh-p">${h(SANTE[k][2])}</p>${g.map((x) => ligne(x, f)).join('')}` : '';
        }).join('');
    } else {
      corps = l.length ? l.map((x) => ligne(x, f)).join('')
        : `<div class="cx-empty">${ico(etat.q ? 'search' : FILTRES[f] ? FILTRES[f][1] : 'key')}<b>Rien ici</b><p>${etat.q ? `Aucune entrée ne correspond à « ${h(etat.q.trim())} ».` : 'Cette vue est vide.'}</p></div>`;
    }
    const tete = f === 'tout' && !etat.q.trim() ? raccourcis() : f.startsWith('cat-') ? bandeau(f) : '';
    const sousTete = f === 'tout' && !etat.q.trim() ? `<div class="list-head">${etat.tri === 'nom' ? 'De A à Z' : 'Par date de changement'}<span class="cf-lh-n">${l.length}</span></div>` : '';
    return `${tete}${sousTete}${corps}<p class="note cf-pied">${ico('lock', 'xs')}<span>Chiffré par la clé du serveur. Mika n'en voit jamais une valeur : elle s'en sert par une référence que le serveur remplace au dernier moment.</span></p>`;
  }

  const NOTES_LISTE = {
    reprend: [
      'Le Coffre du web, validé le 1er décembre, sur un téléphone : la liste, puis la fiche en page. Les mêmes données, lues dans <code>coffre-donnees.js</code> du web.',
      'Toucher le titre ouvre la feuille de tout le coffre : la colonne du web (Tout, Favoris, chaque catégorie avec ce que Mika peut en faire et avec qui elle est partagée, Partagées avec moi, Que tu partages, À revoir), et « + Catégorie ».',
      'Sous la recherche, Tout, Favoris et chaque catégorie en puces, à sa couleur, pour passer de l\'une à l\'autre au pouce. Une catégorie ouverte montre son bandeau : ce que Mika en fait par défaut, avec qui elle est partagée, « Régler ».',
      'En tête de « Tout » : À revoir (comme le bilan de Google Gestionnaire de mots de passe) et Partagées avec moi, chacune sa page.',
      'Une ligne : la pastille de la catégorie (initiales, une clé pour une clé d\'API, une feuille pour une note), le nom, l\'identifiant ; au bout : à revoir, code 2FA, partagée, et ce que Mika en fait quand ce n\'est pas « Le connaît » (rose quand elle s\'en sert).',
      '⋮ : Générer un mot de passe, Importer, Nouvelle catégorie, Trier. Le bouton flottant : Nouvelle entrée.',
      'Dans le tiroir, « Coffre » vient après Contacts, comme sur le web ; sous « Plus » dans la variante barre. Sans pastille : ce qui attend ta décision (ses demandes d\'accord) est dans le chat.',
      '<b>Plus tard, pas dessiné</b> : le service de saisie automatique d\'Android (remplir tes mots de passe dans les autres apps). Il viendra avec l\'extension, sur la même route (<code>/api/moi/coffre/remplir</code>).',
    ],
    trancher: [
      'Les catégories deux fois, dans la feuille du titre et en puces : garder les deux, ou seulement la feuille (la liste gagne une ligne) ?',
      '« Coffre » dans le tiroir après Contacts (ici, l\'ordre du web), ou plus bas, juste avant Paramètres ?',
      'Bloquer les captures d\'écran sur le Coffre (FLAG_SECURE, qui masque aussi son aperçu dans les apps récentes), ou les laisser ?',
    ],
  };

  function vueListe(f, quoi) {
    const page = PAGES.includes(f);
    const l = liste(f);
    const sub = `${h(titreDe(f))} · ${pluriel(l.length, 'entrée', 'entrées')}`;
    const top = page
      ? A.top({ back: true, title: h(titreDe(f)), sub: pluriel(l.length, 'entrée', 'entrées'), small: true })
      : A.top({ racine: true, back: A.v.nav === 'barre', title: 'Coffre', sub: `${sub} ${ico('chev-down', 'xxs')}`, titleAttrs: 'data-sheet="cf-vues" aria-label="Toutes les vues du coffre"', small: true,
        actions: [A.act('more', 'Plus', 'data-menu="cf-liste"')] });
    const notes = f === 'sante' ? { titre: 'Coffre · À revoir (proposé)',
      reprend: ['« Santé » du web, en page : les mots de passe faibles, réutilisés, anciens (plus d\'un an), et les entrées dont le site propose un code 2FA. Rangés par leur premier souci, chaque groupe dit pourquoi.',
        'Tout est calculé sur le serveur ; rien ne sort (pas de Have I Been Pwned, ton choix).', 'Une entrée ouvre sa fiche : l\'alerte en tête, et son bouton (« Changer le mot de passe », qui en génère un neuf ; « Ajouter le code 2FA »).'],
      trancher: ['« 2FA possible » demande une liste des sites qui proposent un code 2FA (2fa.directory, livrée avec le serveur) ; sinon, on retire ce signal. (La même question que le web.)'] }
      : f === 'recus' ? { titre: 'Coffre · Partagées avec moi (proposé)',
        reprend: ['Les entrées qu\'une autre personne te partage, avec son nom. Sa fiche dit à quel niveau (Utiliser ou Modifier) ; ce que Mika en fait, c\'est elle qui le règle.'], trancher: [] }
        : f === 'partages' ? { titre: 'Coffre · Que tu partages (proposé)', reprend: ['Les entrées partagées, par leur catégorie ou seules, et celles qui ont une carte à usage limité en cours.'], trancher: [] }
          : { titre: `Coffre${f === 'tout' ? '' : ' · ' + h(titreDe(f))} (proposé)`, ...NOTES_LISTE };
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'coffre', racine: !page, back: page ? '#coffre' : '#plus',
      html: `${top}
        <div class="cx-search"><label class="field">${ico('search', 'sm')}<input type="text" data-cf-q value="${h(etat.q)}" placeholder="Un nom, un site, un identifiant…" aria-label="Chercher dans le coffre" autocomplete="off"></label></div>
        ${page ? '' : puces(f)}
        <div class="body" style="padding-bottom:${page ? 24 : 88}px" data-cf-liste="${f}">${corpsListe(f)}</div>
        ${page ? '' : `<button class="fab" type="button" data-go="#coffre/nouvelle">${ico('plus')}Nouvelle entrée</button>`}`,
      notes,
      after(root) {
        const on = root.querySelector('[data-cf-puces] .chip.on');
        if (on) on.parentNode.scrollLeft = on.offsetLeft - 16;
        if (quoi === 'tiroir') { const b = root.querySelector('[data-drawer]'); if (b) b.click(); }
        if (quoi === 'vues') A.sheets['cf-vues']();
        if (quoi === 'generer') generateur(false);
      },
    };
  }

  // ── La fiche ──────────────────────────────────────────────────────────
  const rangee = (lab, val, act, cls) => `<div class="cf-r${cls ? ' ' + cls : ''}"><span class="cf-r-t"><small>${h(lab)}</small>${val}</span>${act ? `<span class="cf-r-a">${act}</span>` : ''}</div>`;
  const copier = (quoi, lib) => A.act('copy', `Copier ${lib}`, `data-cf-copier="${h(quoi)}"`);
  const oeil = (id, rev) => A.act(rev ? 'eye-off' : 'eye', rev ? 'Masquer' : 'Révéler (30 s)', `data-cf-reveler="${id}"`);
  const colorer = (s) => [...s].map((ch) => (/\d/.test(ch) ? `<i class="d">${h(ch)}</i>` : /[^\p{L}\d]/u.test(ch) ? `<i class="s">${h(ch)}</i>` : h(ch))).join('');
  const FORCE = { forte: ['Fort', 'ok', 100], moyenne: ['Moyen', 'warn', 55], faible: ['Faible', 'danger', 20] };
  function code2fa(x) { // un code d'exemple qui change toutes les 30 s, sans rien calculer
    const w = Math.floor(Date.now() / 30000);
    let v = 0;
    for (const ch of x.id + w) v = (v * 31 + ch.charCodeAt(0)) % 1000000;
    const s = String(v).padStart(6, '0');
    return s.slice(0, 3) + ' ' + s.slice(3);
  }
  const resteTotp = () => 30 - Math.floor((Date.now() / 1000) % 30);
  const anneau = () => `<span class="cf-ring" data-ring style="--p:${resteTotp() / 30}"><b>${resteTotp()}</b></span>`;

  function alertes(x) {
    const s = santeDe(x), mdp = s.filter((k) => k !== '2fa');
    const dire = (k) => {
      const autre = k === 'reutilise' ? vivantes().filter((y) => y !== x && y.mdp === x.mdp).map((y) => `« ${h(y.nom)} »`).join(', ') : '';
      return `<span><b>${h(SANTE[k][0])}.</b> ${h(SANTE[k][2])}${autre ? ` Aussi : ${autre}.` : ''}</span>`;
    };
    return (mdp.length ? `<div class="cf-alerte ${mdp.includes('faible') ? 'danger' : 'warn'}">${ico('alert', 'sm')}<div class="grow"><div class="cf-alerte-l">${mdp.map(dire).join('')}</div>
        <button class="btn text sm" type="button" data-go="#coffre/modifier/${x.id}/generer">${ico('refresh')}Changer le mot de passe</button></div></div>` : '')
      + (s.includes('2fa') ? `<div class="cf-alerte info">${ico('shield-check', 'sm')}<div class="grow"><div class="cf-alerte-l">${dire('2fa')}</div>
        <button class="btn text sm" type="button" data-go="#coffre/modifier/${x.id}">${ico('plus')}Ajouter le code 2FA</button></div></div>` : '');
  }

  /* Pour Mika : les quatre niveaux et ce que celui choisi veut dire. Rien d'autre (sa décision sur le web : ni la clé pour
     le code, ni « Qui s'en sert », ni l'extension, ni les règles fines ; les apps qui s'en servent sont dans Partages). */
  function pourMika(x) {
    const n = niveauDe(x);
    if (x.de) {
      return `<div class="cf-mika"><div class="cf-mika-h">${ico('sparkle', 'sm')}Pour Mika</div>
        <p>Réglé par ${h(nomCourt(x.de))} : <span class="cf-niv-txt n-${n}">${ico(NIV[n][2], 'xxs')}${h(NIV[n][1])}</span>. ${h(NIV[n][3])}</p>
        <p class="muted">C'est ${h(nomCourt(x.de))} qui décide ce que Mika fait de ses entrées, même pour toi.</p></div>`;
    }
    return `<div class="cf-mika"><div class="cf-mika-h">${ico('sparkle', 'sm')}Pour Mika</div>${tuiles(n, 'data-cf-niv')}<p class="cf-explique">${h(NIV[n][3])}</p></div>`;
  }

  function corpsFiche(x, f) {
    const rev = !!etat.revele[x.id], fo = FORCE[x.force];
    const avec = [...partagesDe(x).map((p) => nomCourt(p.qui)), ...(x.cartes || []).map(([q]) => nomCourt(q) + ' (24 h)')];
    const tags = [
      x.de ? `<span class="tag pc">${ico('users')}de ${h(nomCourt(x.de))} · ${x.niveau === 'modifier' ? 'Modifier' : 'Utiliser'}</span>` : '',
      partagee(x) ? `<button class="tag pc" type="button" data-cf-onglet="${lien(f, x.id, 'partages')}">${ico('users')}Partagée avec ${h(avec.join(', '))}</button>` : '',
      x.totp ? `<span class="tag">${ico('shield-check')}2FA</span>` : '',
      ...santeDe(x).map((k) => `<span class="tag ${SANTE[k][1] === 'info' ? '' : SANTE[k][1]}">${h(SANTE[k][0])}</span>`),
    ].filter(Boolean).join('');
    const points = (n) => '•'.repeat(n);
    const valeur = x.sorte === 'note' ? '' : rangee(x.sorte === 'cle' ? 'Clé' : 'Mot de passe',
      `<span class="cf-v mono cf-secret${rev ? ' on' : ''}">${rev ? colorer(x.mdp) : points(Math.min(16, Math.max(10, x.mdp.length)))}</span>
       <span class="cf-force"><span class="cf-bar ${fo[1]}"><i style="width:${fo[2]}%"></i></span><span>${h(fo[0])} · changé ${h(x.change)}${x.versions ? ` · <button class="cf-lien" type="button" data-sheet="cf-versions">${pluriel(x.versions, 'version précédente', 'versions précédentes')}</button>` : ''}</span></span>`,
      `${oeil(x.id, rev)}${copier('secret', x.sorte === 'cle' ? 'la clé' : 'le mot de passe')}`);
    const rows = [
      x.sorte === 'login' ? rangee(x.loginLib || 'Identifiant', `<span class="cf-v">${h(x.login)}</span>`, copier('login', 'l\'identifiant')) : '',
      valeur,
      x.totp ? rangee('Code 2FA', `<span class="cf-totp" data-totp="${x.id}">${code2fa(x)}</span>`, `${anneau()}${copier('2fa', 'le code')}`, 'cf-r-2fa') : '',
      x.sorte !== 'note' ? rangee('Sites où il peut partir', x.sites.length ? `<span class="cf-sites">${x.sites.map((s) => `<button class="cf-site" type="button" data-snack="Maquette : ouvrirait ${h(s.replace('*.', ''))} dans le navigateur">${ico('globe', 'xxs')}${h(s)}</button>`).join('')}</span>`
        : '<span class="cf-v muted">aucun : elle ne peut l\'envoyer nulle part</span>') : '',
      ...(x.champs || []).map(([l, v, sc]) => rangee(l, sc && !rev ? `<span class="cf-v mono cf-secret">${points(4)}</span>` : `<span class="cf-v mono">${h(v)}</span>`, `${sc ? oeil(x.id, rev) : ''}${copier('champ', l)}`)),
      x.sorte === 'note' ? rangee('Note', rev ? `<span class="cf-v cf-note">${h(x.note)}</span>` : `<span class="cf-v mono cf-secret">${points(4)} ${points(4)} ${points(4)}</span>`, `${oeil(x.id, rev)}${copier('note', 'la note')}`, 'haut')
        : x.notes ? rangee('Notes', rev ? `<span class="cf-v cf-note">${h(x.notes)}</span>` : '<span class="cf-v muted">scellées · Révéler pour les lire</span>', oeil(x.id, rev), 'haut') : '',
    ].join('');
    return `${tags ? `<div class="cf-tags">${tags}</div>` : ''}${alertes(x)}
      <div class="set-group cf-rows">${rows}</div>
      ${pourMika(x)}
      <p class="note cf-meta">${x.de ? `Modifiée par ${h(nomCourt(x.de))} le ${h(x.modifie)}` : `Créée le ${h(x.cree)} · modifiée le ${h(x.modifie)}`}</p>`;
  }

  function corpsPartages(x) {
    if (x.de) {
      const p = A.who(x.de);
      return `<div class="set-h">Partagée avec toi</div><div class="set-group"><div class="li">${av(x.de)}<span class="txt"><b>${h(p.nom)}</b><small>propriétaire · te la partage</small></span><span class="tag pc">${x.niveau === 'modifier' ? 'Modifier' : 'Utiliser'}</span></div></div>
        <p class="note" style="padding:8px 28px 0">Tu peux ${x.niveau === 'modifier' ? 'la révéler, la copier, et changer sa valeur' : 'la révéler et la copier'}. ${h(p.court)} voit dans son historique quand tu t'en sers.</p>
        <div style="padding:20px 16px 28px"><button class="btn danger outlined block" type="button" data-cf-quitter="${h(p.court)}">${ico('x')}Ne plus la recevoir</button></div>`;
    }
    const ps = partagesDe(x), cartes = x.cartes || [], sert = x.sert || [];
    const niv = (n) => (n === 'modifier' ? 'Modifier' : 'Utiliser');
    return `<div class="set-h">Partagée avec</div>
      ${ps.length ? `<div class="set-group">${ps.map((p) => `<div class="li">${av(p.qui)}<span class="txt"><b>${h(A.who(p.qui).nom)}</b><small class="cf-wrap">${p.via ? `${niv(p.niveau)} · par la catégorie « ${h(p.via.nom)} »` : `${niv(p.niveau)} · directement`}</small></span>
          ${p.via ? `<button class="btn text sm" type="button" data-go="#coffre/categorie/${p.via.id}">Régler</button>` : `<button class="btn text sm" type="button" data-menu="cf-part">${niv(p.niveau)}${ico('chev-down')}</button>`}</div>`).join('')}</div>`
        : '<p class="note" style="padding:4px 28px 0">Personne d\'autre que toi.</p>'}
      <div class="set-h">Cartes à usage limité</div>
      ${cartes.length ? `<div class="set-group">${cartes.map(([q, quand, reste]) => `<div class="li">${av(q)}<span class="txt"><b>${h(A.who(q).nom)}</b><small class="cf-wrap">${h(quand)} · <span class="cf-warn-txt">${ico('clock', 'xxs')} ${h(reste)}</span></small></span>
          <button class="btn danger text sm" type="button" data-cf-retirer="Carte retirée : Julien ne peut plus l'ouvrir">Retirer</button></div>`).join('')}</div>`
        : '<p class="note" style="padding:4px 28px 0">Aucune en cours.</p>'}
      ${sert.length ? `<div class="set-h">Apps et services qui s'en servent</div><div class="set-group">${sert.map(([so, nom, d]) => `<div class="li"><span class="lead box">${ico(so === 'app' ? 'apps' : 'server')}</span>
          <span class="txt"><b>${h(nom)}</b><small class="cf-wrap">${h(d)}</small></span><button class="btn danger text sm" type="button" data-cf-retirer="« ${h(nom)} » ne peut plus s'en servir ; sa prochaine demande repassera par une carte">Retirer</button></div>`).join('')}</div>` : ''}
      <div class="note box cf-aide">${ico('info', 'sm')}<div><p><b>Utiliser</b> : la révéler, la copier, et plus tard la remplir depuis l'extension. <b>Modifier</b> : en plus, changer sa valeur.</p>
        <p>Une <b>carte à usage limité</b> donne l'entrée à quelqu'un pendant 24 h, sans partage durable : c'est ce que Mika propose quand tu lui demandes de « faire passer » un mot de passe.</p>
        <p>Pour une personne qui l'a en partage, Mika s'en sert au niveau que tu as réglé dans « Pour Mika ».</p></div></div>`;
  }

  const NOMQUI = (q) => (q === 'mika' ? 'Mika' : q === 'moi' ? 'Toi' : q.startsWith('mcp:') ? 'Service MCP' : nomCourt(q));
  const ISSUE = { ok: ['ok', 'fait'], refuse: ['danger', 'refusé'], attente: ['warn', 'accord demandé'] };
  function corpsHistorique(x) {
    const garder = { tout: () => true, mika: (l) => l[1] === 'mika' || l[1].startsWith('mcp:'), personnes: (l) => l[2] === 'personne', changements: (l) => l[2] === 'changement' }[etat.histo];
    const l = (x.histo || []).filter(garder);
    const filtres = [['tout', 'Tout'], ['mika', 'Mika et les services'], ['personnes', 'Personnes'], ['changements', 'Changements']];
    return `<div class="chips cf-hchips">${filtres.map(([k, lib]) => `<button type="button" class="chip${etat.histo === k ? ' on' : ''}${k === 'mika' ? ' mk' : ''}" data-cf-histo="${k}">${etat.histo === k ? ico('check', 'xs') : ''}${h(lib)}</button>`).join('')}</div>
      ${l.length ? `<div class="cf-histo">${l.map(([t, q, s, txt, ou, is]) => `<div class="li cf-h${q === 'mika' ? ' her' : ''}"><span class="lead">${qui(q, 'sm')}</span>
          <span class="txt"><small class="cf-h-t">${h(t)}</small><b>${h(txt)}</b><small class="two">${h(NOMQUI(q))} · ${h(ou)}</small></span>${is ? `<span class="tag ${ISSUE[is][0]}">${h(ISSUE[is][1])}</span>` : ''}</div>`).join('')}</div>`
        : `<div class="cx-empty">${ico('history')}<b>Rien pour l'instant</b><p>Chaque usage s'inscrit ici : qui, par où, vers quel site, et ce qui s'est passé.</p></div>`}
      <p class="note cf-pied">${ico('clock', 'xs')}<span>Gardé un an. Supprimer l'entrée efface aussi ses versions et son historique.</span></p>`;
  }

  const NOTES_FICHE = {
    edf: 'EDF : « S\'en sert seule » ; l\'app Relevés EDF s\'en sert chaque matin (Partages), et un envoi vers un autre site a été refusé (Historique). Deux champs en plus, dont un scellé.',
    wifi: 'Le Wi-Fi : partagé avec Léa par la catégorie « Famille », et une carte de 24 h passée à Julien par Mika (Partages).',
    github: 'GitHub : le code 2FA et son anneau des 30 s ; Copier copie le code, sans l\'espace.',
    leboncoin: 'leboncoin : faible et ancien ; « Changer le mot de passe » ouvre le formulaire, un mot de passe neuf déjà généré.',
    amazon: 'Amazon : réutilisé (la même valeur que Fnac), et le site propose un code 2FA.',
    portail: 'Une note sécurisée : un texte scellé, sans identifiant ni sites.',
    disney: 'Disney+ : à Léa, qui te la partage (Utiliser). Ni ✎ ni « Pour Mika » à régler : c\'est Léa qui décide.',
    helloasso: 'HelloAsso : à Julien, qui te la partage en « Modifier » : ✎ est là ; Mika y est Invisible, par son réglage à lui.',
    ovh: 'OVH : une clé d\'API, « Sur ton accord » (sa catégorie) : chaque usage de l\'app Factures OVH est passé par une carte du chat.',
    factures: 'Le jeton du service MCP Factures : le service le lit à chaque connexion, quel que soit le réglage de Mika (Partages, Historique).',
  };
  function notesFiche(x, o) {
    const titre = `Coffre · ${h(x.nom)} · ${o === 'fiche' ? 'Fiche' : o === 'partages' ? 'Partages' : 'Historique'} (proposé)`;
    if (o === 'partages') {
      return { titre, reprend: ['L\'onglet Partages du web : avec qui (par la catégorie, ou seule ; Utiliser ou Modifier), les cartes à usage limité en cours, et les apps et services qui s\'en servent, chacun avec « Retirer ».',
        '« Partager » en bouton flottant : une feuille (avec qui, et comment : carte de 24 h, Utiliser, Modifier).', NOTES_FICHE[x.id]].filter(Boolean),
      trancher: ['Les apps qui s\'en servent ici, sous Partages (comme le web) : d\'accord, ou un onglet à elles ?'] };
    }
    if (o === 'historique') {
      return { titre, reprend: ['Chaque usage : qui (toi, une personne, Mika par une app, un service MCP), ce qui s\'est passé, par où ou vers quel site, et l\'issue (fait, refusé, accord demandé).',
        'Les filtres du web en puces : Tout · Mika et les services · Personnes · Changements. Son visage pour ce qu\'elle a fait.'],
      trancher: ['Le plus récent d\'abord, sans regrouper par jour (ici), ou des intertitres « Aujourd\'hui », « Hier », « Novembre » ?'] };
    }
    return { titre,
      reprend: [
        'Une page par entrée : son nom en haut, ☆, ✎ Modifier (si tu peux la modifier), ⋮ (Faire passer à quelqu\'un, Dupliquer, Déplacer, Versions précédentes, Supprimer). Puis les trois onglets du web : Fiche · Partages · Historique.',
        'La fiche : ce qui la marque (partagée, 2FA, à revoir) et l\'alerte de santé avec son bouton ; l\'identifiant ; le mot de passe (Révéler 30 s, Copier ; sa force, quand il a changé, ses versions) ; le code 2FA et son anneau ; les sites ; les champs en plus ; les notes. Le libellé au-dessus de la valeur, les gestes au bout, comme Google.',
        '<b>Pour Mika</b> : les quatre niveaux et ce que celui choisi veut dire, rien d\'autre (ta décision sur le web). En tuiles deux par deux, en rose : les quatre libellés ne tiennent pas sur une rangée de 352 dp. Ni la clé pour le code (elle reste dans « Modifier »), ni « Qui s\'en sert » (dans Partages).',
        'Copier : le presse-papier se vide après 30 s, et la copie est marquée sensible (Android 13 et plus : l\'aperçu du système ne montre pas la valeur).',
        NOTES_FICHE[x.id],
      ].filter(Boolean),
      trancher: [
        'Révéler et copier : ta session suffit (le choix n° 9 du web), ou l\'empreinte ou le code du téléphone en plus, comme Google et Bitwarden ?',
        'Les quatre niveaux en tuiles 2 × 2 (ici), ou en liste de quatre lignes à cocher (plus haut, mais chaque niveau dit sa phrase) ?',
        'Le web montre la clé pour le code (<code>edf</code>) dans la ligne du bas de sa fiche ; ici elle n\'y est pas, puisque tu l\'as retirée de la fiche. Faut-il l\'ôter aussi du web ?',
      ] };
  }

  function vueFiche(r) {
    const { x, f, o } = r;
    const c = x.cat && cat(x.cat);
    const peutModifier = !x.de || x.niveau === 'modifier';
    const n = { partages: partagesDe(x).length + (x.cartes || []).length + (x.sert || []).length + (x.de ? 1 : 0), historique: (x.histo || []).length };
    const onglet = (k, lib) => `<button type="button" data-cf-onglet="${lien(f, x.id, k)}" class="${o === k ? 'on' : ''}">${h(lib)}${n[k] ? `<span class="cnt">${n[k]}</span>` : ''}</button>`;
    const actions = [A.act(x.fav ? 'star-fill' : 'star', x.fav ? 'Retirer des favoris' : 'Mettre en favori', `data-cf-fav="${x.id}"`, `cf-star${x.fav ? ' on' : ''}`)];
    if (peutModifier) actions.push(A.act('pen', 'Modifier', `data-go="#coffre/modifier/${x.id}"`));
    actions.push(A.act('more', 'Plus', 'data-menu="cf-fiche"'));
    const corps = o === 'partages' ? corpsPartages(x) : o === 'historique' ? corpsHistorique(x) : corpsFiche(x, f);
    const fab = o === 'partages' && !x.de ? `<button class="fab" type="button" data-sheet="cf-partager">${ico('user-plus')}Partager</button>` : '';
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'coffre', back: lien(f),
      html: `${A.top({ back: true, title: h(x.nom), sub: `${h(c ? c.nom : 'de ' + nomCourt(x.de))} · ${h(SORTES[x.sorte])}`, small: true, face: false, actions })}
        <nav class="tabs cf-tabs">${onglet('fiche', 'Fiche')}${onglet('partages', 'Partages')}${onglet('historique', 'Historique')}</nav>
        <div class="body cf-body" data-cf-fiche="${x.id}" style="padding-bottom:${fab ? 88 : 24}px">${corps}</div>${fab}`,
      notes: notesFiche(x, o),
      after() {
        if (r.feuille === 'versions' && x.versions) A.sheets['cf-versions']();
        if (r.feuille === 'partager') A.sheets['cf-partager']();
        if (r.feuille === 'deplacer') A.sheets['cf-deplacer']();
        if (r.feuille === 'supprimer') A.dialogs['cf-supprimer']();
      },
    };
  }

  // ── Les feuilles ──────────────────────────────────────────────────────
  const courante = () => trouver((document.querySelector('[data-cf-fiche]') || {}).dataset?.cfFiche);
  const vueCourante = () => {
    const f = (decodeURIComponent(location.hash).match(/^#coffre\/([^/]+)/) || [])[1];
    return f && (FILTRES[f] || (f.startsWith('cat-') && cat(f.slice(4)))) ? f : 'tout';
  };

  // La colonne du web en feuille : chaque vue, chaque catégorie avec ce que Mika peut en faire.
  A.sheets['cf-vues'] = () => {
    const cur = vueCourante();
    const l = (k, lib, lead, sous, extra) => `<button class="li${cur === k ? ' sel' : ''}" type="button" data-go="${lien(k)}"><span class="lead">${lead}</span><span class="txt"><b>${h(lib)}</b>${sous ? `<small>${sous}</small>` : ''}</span>${extra || ''}<span class="cf-n">${compte(k)}</span></button>`;
    A.sheet('Le coffre', `${l('tout', 'Tout', ico('key'))}${l('favoris', 'Favoris', ico('star'))}
      <div class="list-head" style="padding-left:24px">Catégories</div>
      ${CATS.map((c) => l('cat-' + c.id, c.nom, tuileCat(c), `Mika : <span class="cf-niv-txt n-${c.mika}">${h(NIV[c.mika][1])}</span>${c.partage ? ` · partagée avec ${h(c.partage.map(([q]) => nomCourt(q)).join(', '))}` : ''}`)).join('')}
      <div class="list-head" style="padding-left:24px">Partage</div>
      ${l('recus', 'Partagées avec moi', ico('users'))}${l('partages', 'Que tu partages', ico('user-plus'))}
      <div class="list-head" style="padding-left:24px">Santé</div>
      ${l('sante', 'À revoir', `<span class="cf-warn">${ico('shield-check')}</span>`)}
      <p class="note cf-pied" style="padding:12px 24px 4px">${ico('lock', 'xs')}<span>Chiffré par la clé du serveur. Mika n'en voit jamais une valeur.</span></p>`,
    `<button class="btn text sm" type="button" data-go="#coffre/categorie/nouvelle">${ico('plus')}Catégorie</button>`);
  };
  A.sheets['cf-tri'] = () => A.sheet('Trier', [['nom', 'Par nom', 'de A à Z'], ['change', 'Par date de changement', 'les plus anciens d\'abord']].map(([k, l, s]) =>
    `<button class="li${etat.tri === k ? ' sel' : ''}" type="button" data-cf-tri="${k}"><span class="lead">${ico('sort')}</span><span class="txt"><b>${l}</b><small>${s}</small></span>${etat.tri === k ? ico('check') : ''}</button>`).join(''));
  A.sheets['cf-versions'] = () => {
    const x = courante();
    if (!x || !x.versions) return;
    const v = Array.from({ length: x.versions }, (_, i) => [i === 0 ? x.modifie : ['2 oct. 2026', '14 mai 2026', '9 janv. 2026'][i - 1] || '14 mars 2025', i === 0 ? 'toi · web' : 'toi · Android']);
    A.sheet('Versions précédentes', `<p class="note" style="padding:0 24px 6px">${h(x.nom)} · les dix dernières valeurs restent scellées.</p>
      ${v.map(([d, q], i) => `<div class="li"><span class="lead box">${ico('history')}</span><span class="txt"><b>Version ${x.versions - i}</b><small class="cf-wrap">remplacée le ${h(d)} · ${h(q)}</small></span>
        ${A.act('eye', 'Révéler', 'data-snack="Révélée · masquée de nouveau dans 30 s · inscrit à l\'historique"')}<button class="btn text sm" type="button" data-close data-snack="Version ${x.versions - i} restaurée ; celle d'aujourd'hui devient une version">Restaurer</button></div>`).join('')}
      <p class="note" style="padding:8px 24px 4px">Restaurer en fait la valeur courante ; celle d'aujourd'hui devient une version.</p>`);
  };
  A.sheets['cf-partager'] = (b) => {
    const x = courante();
    if (!x) return;
    const passer = b && b.dataset && b.dataset.passer;
    const gens = Object.entries(A.D.personnes).filter(([, p]) => p.compte);
    A.sheet(passer ? `Faire passer « ${h(x.nom)} »` : `Partager « ${h(x.nom)} »`, `<div class="list-head" style="padding-left:24px">Avec</div>
      ${gens.map(([k, p]) => `<label class="li cf-radio"><span class="lead">${av(k)}</span><span class="txt"><b>${h(p.nom)}</b><small>a un compte</small></span><input type="radio" name="cf-pq"${k === 'julien' ? ' checked' : ''}></label>`).join('')}
      <p class="note" style="padding:0 24px 4px">Seulement les personnes qui ont un compte.</p>
      <div class="list-head" style="padding-left:24px">Comment</div>
      ${[['carte', 'clock', 'Une carte de 24 h', 'arrive dans son chat, s\'éteint au bout de 24 h'], ['utiliser', 'users', 'Utiliser', 'la révéler, la copier, jusqu\'à ce que tu le retires'], ['modifier', 'pen', 'Modifier', 'en plus, changer sa valeur']].map(([k, i, l, s], n) =>
        `<label class="li cf-radio"><span class="lead">${ico(i)}</span><span class="txt"><b>${l}</b><small class="cf-wrap">${s}</small></span><input type="radio" name="cf-pc"${(passer ? n === 0 : n === 1) ? ' checked' : ''}></label>`).join('')}
      <div class="cx-sheet-btns"><button class="btn text" type="button" data-close>Annuler</button><button class="btn filled" type="button" data-close data-snack="${passer ? 'Carte partie : Julien l\'a dans son chat pour 24 h' : 'Partagé · inscrit à l\'historique'}">${passer ? 'Faire passer' : 'Partager'}</button></div>`);
  };
  A.sheets['cf-deplacer'] = () => {
    const x = courante();
    if (!x || x.de) return;
    A.sheet('Déplacer vers…', CATS.map((c) => `<button class="li${c.id === x.cat ? ' sel' : ''}" type="button" data-cf-deplacer="${c.id}"><span class="lead">${tuileCat(c)}</span><span class="txt"><b>${h(c.nom)}</b><small>Mika : ${h(NIV[c.mika][1])}${x.mika ? ' · l\'entrée garde son propre niveau' : ''}</small></span>${c.id === x.cat ? ico('check') : ''}</button>`).join(''));
  };
  A.dialogs['cf-supprimer'] = () => {
    const x = courante();
    if (!x) return;
    A.dialog(`Supprimer « ${h(x.nom)} » ?`, `<p>Ses versions et son historique sont effacés aussi.${(x.sert || []).length ? ' Les apps et services qui s\'en servaient reçoivent « introuvable ».' : ''}</p>`,
      `<button class="btn text" type="button" data-close>Annuler</button><button class="btn text" type="button" data-cf-supprime="${x.id}" style="color:var(--danger)">Supprimer</button>`);
  };
  A.menus['cf-liste'] = () => [{ ico: 'refresh', l: 'Générer un mot de passe', sheet: 'cf-generer' }, { ico: 'upload', l: 'Importer', go: '#coffre/importer' },
    { ico: 'folder', l: 'Nouvelle catégorie', go: '#coffre/categorie/nouvelle' }, '-', { ico: 'sort', l: `Trier : ${etat.tri === 'nom' ? 'par nom' : 'par date'}`, sheet: 'cf-tri' }];
  A.menus['cf-fiche'] = () => {
    const x = courante();
    if (!x) return [];
    if (x.de) return [{ ico: 'copy', l: 'Dupliquer dans ton coffre', snack: `Copie créée : « ${x.nom} », à toi` }, '-', { ico: 'x', l: 'Ne plus la recevoir', snack: `Tu ne la recevras plus ; ${nomCourt(x.de)} le verra dans son historique`, cls: 'danger' }];
    return [{ ico: 'send', l: 'Faire passer à quelqu\'un', sheet: 'cf-passer' }, { ico: 'copy', l: 'Dupliquer', snack: `Copie créée : « ${x.nom} (copie) »` },
      { ico: 'folder', l: 'Déplacer vers…', sheet: 'cf-deplacer' }, ...(x.versions ? [{ ico: 'history', l: 'Versions précédentes', sheet: 'cf-versions' }] : []), '-',
      { ico: 'trash', l: 'Supprimer', dialog: 'cf-supprimer', cls: 'danger' }];
  };
  A.sheets['cf-passer'] = () => A.sheets['cf-partager']({ dataset: { passer: '1' } });
  A.menus['cf-part'] = () => [{ ico: 'users', l: 'Utiliser', snack: 'Utiliser · inscrit à l\'historique' }, { ico: 'pen', l: 'Modifier', snack: 'Modifier · inscrit à l\'historique' }, '-', { ico: 'x', l: 'Retirer', snack: 'Partage retiré · inscrit à l\'historique', cls: 'danger' }];

  // ── Générer (une feuille) ─────────────────────────────────────────────
  const gen = { mode: 'car', long: 20, maj: true, chiffres: true, symboles: true, mots: 5, v: '', cible: false };
  function motDePasse(o) {
    if (o.mode === 'phrase') {
      const m = Array.from({ length: o.mots }, () => MOTS[(Math.random() * MOTS.length) | 0]).map((w, i) => (i === 1 ? w[0].toUpperCase() + w.slice(1) : w));
      return m.join('-') + '-' + (((Math.random() * 90) | 0) + 10);
    }
    const jeu = 'abcdefghijkmnpqrstuvwxyz' + (o.maj ? 'ABCDEFGHJKLMNPQRSTUVWXYZ' : '') + (o.chiffres ? '23456789' : '') + (o.symboles ? '!#$%&*+?@' : '');
    return Array.from({ length: o.long }, () => jeu[(Math.random() * jeu.length) | 0]).join('');
  }
  function tirer() {
    gen.v = motDePasse(gen);
    const out = document.querySelector('[data-gen-out]');
    if (!out) return;
    out.innerHTML = colorer(gen.v);
    document.querySelector('[data-gen-force]').textContent = gen.mode === 'phrase' ? `Fort · ${gen.mots} mots` : `${gen.long < 12 ? 'Moyen' : 'Fort'} · ${gen.long} caractères`;
    document.querySelector('[data-gen-bar]').className = `cf-bar ${gen.mode === 'car' && gen.long < 12 ? 'warn' : 'ok'}`;
  }
  function generateur(cible) {
    gen.cible = !!cible;
    const sw = (k, lib) => `<label class="set-row cf-gsw"><span class="txt"><b>${h(lib)}</b></span>${A.sw(gen[k], `data-g="${k}"`)}</label>`;
    A.sheet('Générer un mot de passe', `<div class="cf-gen">
      <div class="seg" data-seg role="group"><button type="button" data-cf-gmode="car" aria-pressed="${gen.mode === 'car'}">Caractères</button><button type="button" data-cf-gmode="phrase" aria-pressed="${gen.mode === 'phrase'}">Phrase de passe</button></div>
      <div class="cf-gen-out mono" data-gen-out></div>
      <div class="cf-force cf-gen-f"><span class="cf-bar ok" data-gen-bar><i style="width:100%"></i></span><span data-gen-force></span></div>
      <div data-gen-car${gen.mode === 'car' ? '' : ' hidden'}><label class="cf-range"><span>Longueur · <b data-gen-long>${gen.long}</b></span><input type="range" min="8" max="64" value="${gen.long}" data-g="long"></label>
        <div class="set-group cf-gsws">${sw('maj', 'Majuscules')}${sw('chiffres', 'Chiffres')}${sw('symboles', 'Symboles')}</div></div>
      <div data-gen-phrase${gen.mode === 'phrase' ? '' : ' hidden'}><label class="cf-range"><span>Mots · <b data-gen-mots>${gen.mots}</b></span><input type="range" min="3" max="10" value="${gen.mots}" data-g="mots"></label></div>
      <p class="note" style="padding:0 4px">Quand Mika en range un pour toi (« génère-moi un mot de passe pour le Wi-Fi »), il est tiré sur le serveur : elle ne le voit pas.</p></div>
      <div class="cx-sheet-btns"><button class="btn text" type="button" data-g-encore>${ico('refresh')}Un autre</button><span class="grow"></span>
        <button class="btn ${cible ? 'text' : 'tonal'}" type="button" data-g-copier>${ico('copy')}Copier</button>${cible ? '<button class="btn filled" type="button" data-g-utiliser>Utiliser</button>' : ''}</div>`);
    tirer();
  }
  A.sheets['cf-generer'] = () => generateur(false);
  A.sheets['cf-fgenerer'] = () => generateur(true);

  // ── Créer et modifier une entrée (en plein écran) ─────────────────────
  let form = null;
  const tf = (lib, champ, cls) => `<label class="tf cf-tf${cls ? ' ' + cls : ''}"><span>${lib}</span>${champ}</label>`;
  function formEntree(id, generer) {
    const x = id ? trouver(id) : null;
    if (id && !x) return null;
    const e = x || { sorte: 'login', nom: '', cat: 'perso', login: '', mdp: '', sites: [], cle: '' };
    if (!form || form.id !== (id || '')) form = { id: id || '', sorte: e.sorte, cat: e.cat || 'perso', mika: e.mika || 'cat' };
    const valeur = generer ? motDePasse({ long: 20, maj: true, chiffres: true, symboles: true }) : e.mdp || '';
    const pour = (s) => `data-pour="${s}"${s.split(' ').includes(form.sorte) ? '' : ' hidden'}`;
    const c = cat(form.cat);
    const titre = x ? `Modifier « ${h(x.nom)} »` : 'Nouvelle entrée';
    const champs = (e.champs || []).map(([l, v, sc]) => `<div class="cf-champ">${tf('Nom', `<input value="${h(l)}">`)}${tf('Valeur', `<input class="mono" type="${sc ? 'password' : 'text'}" value="${h(v)}">`)}
      <label class="row cf-champ-sc">${A.sw(sc)}<span>Scellé</span></label>${A.act('x', 'Retirer ce champ', 'data-snack="Maquette : le champ serait retiré"')}</div>`).join('');
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'coffre', back: x ? lien('tout', x.id) : '#coffre', cls: 'cf-formscr',
      html: `<header class="top cf-ftop"><button class="ibtn" type="button" data-back aria-label="Fermer sans enregistrer">${ico('x')}</button><div class="t-title sm"><b class="ellipsis">${titre}</b></div>
          <button class="btn filled sm cf-save" type="button" data-cf-save="${x ? `« ${h(x.nom)} » enregistrée` : 'Entrée créée, scellée'}">Enregistrer</button></header>
        <div class="body cf-form" data-cf-form>
          <div class="seg cf-sorte" data-seg role="group" aria-label="Sorte">${Object.entries(SORTES).map(([k, l]) => `<button type="button" data-cf-sorte="${k}" aria-pressed="${k === form.sorte}">${h(k === 'note' ? 'Note' : l)}</button>`).join('')}</div>
          ${tf('Nom', `<input value="${h(e.nom)}" placeholder="EDF, le Wi-Fi de la maison…">`)}
          <button type="button" class="tf cf-tf cf-tf-btn" data-sheet="cf-fcat"><span>Catégorie</span><span class="row">${tuileCat(c, 'sm')}<b data-cf-fcat>${h(c.nom)}</b><span class="grow"></span>${ico('chev-down', 'sm')}</span></button>
          <div ${pour('login')}>${tf(h(e.loginLib || 'Identifiant'), `<input value="${h(e.login || '')}" placeholder="adresse e-mail, nom d'utilisateur…" autocomplete="off">`)}</div>
          <div ${pour('login cle')}>${tf(form.sorte === 'cle' ? 'Clé' : 'Mot de passe', `<span class="row"><input class="mono grow" type="${generer ? 'text' : 'password'}" value="${h(valeur)}" data-cf-mdp autocomplete="off">
              ${A.act(generer ? 'eye-off' : 'eye', 'Voir', 'data-cf-voir')}${A.act('refresh', 'Générer', 'data-sheet="cf-fgenerer"')}</span>`, 'cf-tf-act')}
            ${generer ? '<p class="note cf-aide-champ">Un mot de passe neuf, déjà généré : enregistre pour le garder. L\'ancien reste dans ses versions.</p>' : ''}</div>
          <div ${pour('login cle')}>${tf('Sites où il peut partir', `<input class="mono" value="${h((e.sites || []).join(', '))}" placeholder="edf.fr, *.edf.fr" autocapitalize="none">`)}
            <p class="note cf-aide-champ">Une app ne l'envoie que là. L'extension ne le remplira que là.</p></div>
          <div ${pour('login')}>${tf('Code 2FA', `<input class="mono" placeholder="sa clé secrète, ou otpauth://…" value="${e.totp ? '••••••••••••••••' : ''}">`)}
            <div class="btns cf-qr"><button class="btn tonal sm" type="button" data-snack="Maquette : l'appareil photo s'ouvre ; le serveur lit la clé du QR code">${ico('qr')}Scanner le QR code</button>
              <button class="btn text sm" type="button" data-snack="Maquette : choisir une capture d'écran du QR code">${ico('image')}Une capture</button></div></div>
          <div ${pour('note')}>${tf('Note', `<textarea rows="5" placeholder="Scellée, comme un mot de passe.">${e.sorte === 'note' ? '••••' : ''}</textarea>`)}</div>
          <div ${pour('login cle')}>${tf('Notes', `<textarea rows="2" placeholder="Scellées.">${e.notes ? '••••' : ''}</textarea>`)}</div>
          <div ${pour('login cle')}><div class="list-head cf-fh">Champs en plus<button class="btn text sm" type="button" data-snack="Maquette : une ligne de plus (nom, valeur, scellé)">${ico('plus')}Ajouter</button></div>
            ${champs || '<p class="note" style="padding:0 4px">Un code PIN, un numéro de client, une question secrète…</p>'}</div>
          <div class="cf-mika cf-fmika"><div class="cf-mika-h">${ico('sparkle', 'sm')}Pour Mika</div>${tuiles(form.mika, 'data-cf-fniv', c.mika)}
            <p class="cf-explique" data-cf-explique>${h(form.mika === 'cat' ? `Comme la catégorie « ${c.nom} » : ${NIV[c.mika][3]}` : NIV[form.mika][3])}</p>
            ${tf('Sa clé dans le code', `<span class="row cf-cle"><code>api.password("</code><input class="mono" value="${h(e.cle || '')}" placeholder="edf" autocapitalize="none"><code>")</code></span>`, 'cf-tf-mk')}
            <p class="note cf-aide-champ">Unique dans ton coffre : les apps de la Forge la demandent par ce nom, et reçoivent une référence, jamais la valeur.</p></div>
          <p class="note cf-pied">${ico('lock', 'xs')}<span>${x && x.versions != null ? 'L\'ancienne valeur reste dans ses versions.' : 'Tout est scellé dès l\'enregistrement.'}</span></p>
        </div>`,
      notes: { titre: `Coffre · ${x ? 'Modifier' : 'Nouvelle entrée'} (proposé)`,
        reprend: ['La fenêtre du web en plein écran, comme le formulaire de l\'Agenda : ✕ ferme sans rien garder, « Enregistrer » en haut à droite.',
          'Identifiant · Clé d\'API · Note en tête : chaque sorte montre ses champs. La catégorie dans une feuille.',
          'Le mot de passe : 👁 pour le voir, ↻ ouvre le générateur (« Utiliser » le pose ici).',
          'Le code 2FA : la clé collée, ou <b>Scanner le QR code</b> avec l\'appareil photo (sur un téléphone, le geste attendu ; le web lit une capture).',
          'Les champs en plus, chacun scellé ou non. Puis, en rose, « Pour Mika » : comme la catégorie, ou un des quatre niveaux ; et <b>sa clé dans le code</b>, qui ne vit que dans ce formulaire.',
          generer ? 'Arrivé par « Changer le mot de passe » (À revoir) : un mot de passe neuf est déjà là, visible.' : ''].filter(Boolean),
        trancher: ['« Sa clé dans le code » dans ce formulaire seulement (ici, comme le web), ou repliée sous « Pour les apps de la Forge » pour qui n\'en a pas ?',
          'Le QR code : l\'appareil photo de l\'app (ici), ou le scanner de Google (Code Scanner, sans permission de caméra) ?'] },
    };
  }
  A.sheets['cf-fcat'] = () => A.sheet('Catégorie', CATS.map((c) => `<button class="li${form && c.id === form.cat ? ' sel' : ''}" type="button" data-cf-fcatset="${c.id}"><span class="lead">${tuileCat(c)}</span><span class="txt"><b>${h(c.nom)}</b><small>Mika : ${h(NIV[c.mika][1])}</small></span>${form && c.id === form.cat ? ico('check') : ''}</button>`).join(''));

  // ── Une catégorie (en plein écran) ────────────────────────────────────
  const COULEURS = ['indigo', 'bleu', 'sarcelle', 'vert', 'ambre', 'orange', 'violet', 'ardoise'];
  const ICONES = ['user', 'heart', 'teams', 'shield', 'tag', 'at', 'code', 'wifi', 'globe', 'server', 'book', 'star'];
  function formCategorie(id) {
    const c = (id && id !== 'nouvelle' && cat(id)) || { nom: '', ico: 'folder', couleur: 'indigo', mika: 'connait' };
    const neuve = !cat(id);
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'coffre', back: neuve ? '#coffre' : lien('cat-' + c.id), cls: 'cf-formscr',
      html: `<header class="top cf-ftop"><button class="ibtn" type="button" data-back aria-label="Fermer sans enregistrer">${ico('x')}</button><div class="t-title sm"><b class="ellipsis">${neuve ? 'Nouvelle catégorie' : `Catégorie « ${h(c.nom)} »`}</b></div>
          <button class="btn filled sm cf-save" type="button" data-cf-save="${neuve ? 'Catégorie créée' : 'Catégorie enregistrée'}">Enregistrer</button></header>
        <div class="body cf-form">
          ${tf('Nom', `<input value="${h(c.nom)}" placeholder="Maison, Jeux…">`)}
          <div class="cf-fh2">Icône</div><div class="cf-pick">${ICONES.map((i) => `<button type="button" class="${i === c.ico ? 'on' : ''}" data-cf-pick aria-label="${i}">${ico(i, 'sm')}</button>`).join('')}</div>
          <div class="cf-fh2">Couleur</div><div class="cf-pick">${COULEURS.map((k) => `<button type="button" class="cf-swatch${k === c.couleur ? ' on' : ''}" style="--c:var(--cf-${k})" data-cf-pick aria-label="${k}"></button>`).join('')}</div>
          <div class="cf-mika"><div class="cf-mika-h">${ico('sparkle', 'sm')}Pour Mika, par défaut</div>${tuiles(c.mika, 'data-cf-fniv')}
            <p class="cf-explique" data-cf-explique>${h(NIV[c.mika][3])}</p><p class="note" style="padding:0">Les entrées qui ont leur propre niveau le gardent.</p></div>
          <div class="cf-fh2">Partager toute la catégorie</div>
          <div class="set-group cf-fgroup">${(c.partage || []).map(([q, nv]) => `<div class="li">${av(q, 'sm')}<span class="txt"><b>${h(A.who(q).nom)}</b><small>${nv === 'modifier' ? 'Modifier' : 'Utiliser'}</small></span>
              <button class="btn text sm" type="button" data-menu="cf-part">${nv === 'modifier' ? 'Modifier' : 'Utiliser'}${ico('chev-down')}</button></div>`).join('')}
            <button class="li" type="button" data-snack="Maquette : choisir une personne qui a un compte (Léa, Julien)"><span class="lead">${ico('user-plus')}</span><span class="txt"><b>Partager avec quelqu'un</b><small class="cf-wrap">seulement les personnes qui ont un compte</small></span></button></div>
          <p class="note" style="padding:6px 4px 0">Ce que tu y ranges ensuite leur est partagé aussi.</p>
          ${neuve ? '' : `<div style="padding:24px 0 8px"><button class="btn danger outlined block" type="button" data-snack="Maquette : ses entrées iraient dans « Personnel »">${ico('trash')}Supprimer la catégorie</button></div>`}
        </div>`,
      notes: { titre: `Coffre · ${neuve ? 'Nouvelle catégorie' : 'Catégorie « ' + h(c.nom) + ' »'} (proposé)`,
        reprend: ['La fenêtre du web en plein écran : le nom, l\'icône, la couleur, ce que Mika fait de ses entrées par défaut (rose), et le partage de toute la catégorie.',
          'Une catégorie neuve part à « Le connaît » (recommandation n° 8). Supprimer la catégorie range ses entrées dans « Personnel ».'],
        trancher: ['Les douze icônes et huit couleurs du web suffisent, ou faut-il pouvoir chercher une icône ?'] },
    };
  }

  // ── Importer (en plein écran, deux étapes) ────────────────────────────
  const GROUPES = [['Internet', 41, 'perso'], ['Banque', 9, 'banque'], ['Boulot', 22, 'travail'], ['Achats en ligne', 30, 'achats'], ['Réseaux', 14, 'social'], ['Dev', 18, 'dev'], ['Jeux', 6, '+Jeux'], ['Maison', 2, 'famille'], ['Corbeille', 1, '-']];
  const versDit = (v) => (v === '+Jeux' ? 'Nouvelle : « Jeux »' : v === '-' ? 'Ne pas importer' : cat(v).nom);
  function importer(etape) {
    const apercu = etape === 'apercu';
    const sources = [['kdbx', 'KeePass', '.kdbx, avec son mot de passe'], ['bitwarden', 'Bitwarden', 'export .json non chiffré'], ['nav', 'Un navigateur', '.csv de Chrome, Firefox ou Edge'], ['csv', 'Un autre gestionnaire', '.csv de 1Password, KeePassXC…']];
    const un = `<div class="list-head cf-fh">D'où viennent-ils ?</div>
      <div class="set-group cf-fgroup">${sources.map(([k, t, d], i) => `<label class="li cf-radio"><span class="lead">${ico(k === 'nav' ? 'globe' : k === 'csv' ? 'file' : 'key')}</span><span class="txt"><b>${h(t)}</b><small>${h(d)}</small></span><input type="radio" name="cf-src"${i === 0 ? ' checked' : ''}></label>`).join('')}</div>
      <div class="cf-fichier">${ico('file')}<span class="grow"><b>Coffre-perso.kdbx</b><small>84 Ko · Téléchargements</small></span><button class="btn text sm" type="button" data-snack="Maquette : le sélecteur de fichiers d'Android s'ouvre">Changer</button></div>
      ${tf('Mot de passe du fichier KeePass', '<input type="password" value="••••••••••">')}
      <p class="note cf-pied">${ico('lock', 'xs')}<span>Le fichier est lu sur le serveur, puis effacé : il n'est pas gardé.</span></p>`;
    const deux = `<div class="cf-facts"><span><b>143</b> entrées</span><span><b>9</b> groupes</span><span><b>12</b> avec un code 2FA</span><span class="cf-warn-txt"><b>6</b> déjà dans ton coffre</span></div>
      <div class="list-head cf-fh">Les groupes deviennent des catégories</div>
      <div class="set-group cf-fgroup">${GROUPES.map(([g, n, v], i) => `<div class="li cf-grp"><span class="txt"><b>${h(g)}</b><small>${pluriel(n, 'entrée', 'entrées')}</small></span>
        <button class="btn text sm cf-vers" type="button" data-sheet="cf-imp-vers" data-cf-grp="${i}">${ico('arrow-right')}<span data-cf-vers="${i}">${h(versDit(v))}</span>${ico('chev-down')}</button></div>`).join('')}</div>
      <div class="list-head cf-fh">Les 6 déjà dans ton coffre</div>
      <div class="set-group cf-fgroup">${[['montrer', 'Les montrer après', 'tu choisis, une à une'], ['ignorer', 'Les ignorer', 'ce qui est déjà là ne bouge pas'], ['garder', 'Garder les deux', 'deux entrées du même nom']].map(([k, l, s], i) =>
        `<label class="li cf-radio"><span class="txt"><b>${l}</b><small>${s}</small></span><input type="radio" name="cf-dbl"${i === 0 ? ' checked' : ''}></label>`).join('')}</div>
      <div class="cf-mika" style="margin-top:16px"><div class="cf-mika-h">${ico('sparkle', 'sm')}Pour Mika, ce qui arrive est</div>${tuiles('invisible', 'data-cf-fniv')}
        <p class="cf-explique" data-cf-explique>${h(NIV.invisible[3])}</p><p class="note" style="padding:0">Invisible par défaut : tu ouvres ensuite à Mika ce que tu veux, catégorie par catégorie.</p></div>`;
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'coffre', back: apercu ? '#coffre/importer' : '#coffre', cls: 'cf-formscr',
      html: `<header class="top cf-ftop"><button class="ibtn" type="button" data-back aria-label="${apercu ? 'Revenir au fichier' : 'Fermer'}">${ico(apercu ? 'back' : 'x')}</button><div class="t-title sm"><b class="ellipsis">${apercu ? 'Aperçu' : 'Importer'}</b><small>${apercu ? 'Coffre-perso.kdbx' : 'étape 1 sur 2'}</small></div>
          ${apercu ? '<button class="btn filled sm cf-save" type="button" data-cf-importe>Importer 137</button>' : '<button class="btn filled sm cf-save" type="button" data-go="#coffre/importer/apercu">Lire le fichier</button>'}</header>
        <div class="body cf-form">${apercu ? deux : un}</div>`,
      notes: { titre: `Coffre · Importer${apercu ? ', l\'aperçu' : ''} (proposé)`,
        reprend: apercu ? ['Ce que contient le fichier ; chaque groupe devient une catégorie (une feuille pour choisir), une catégorie neuve, ou rien.', 'Les doublons sont montrés, pas fusionnés d\'office (recommandation n° 7).', 'Pour Mika, ce qui arrive est Invisible par défaut.']
          : ['La fenêtre du web en deux pages : d\'où viennent les mots de passe (KeePass, Bitwarden, un navigateur, un autre gestionnaire), le fichier, choisi par le sélecteur de fichiers d\'Android, et le mot de passe d\'un fichier KeePass.', 'Le fichier est lu sur le serveur, puis effacé.'],
        trancher: apercu ? ['Importer depuis le téléphone : utile (un export Bitwarden reçu par mail), ou à laisser au web ?'] : [] },
    };
  }
  A.sheets['cf-imp-vers'] = (b) => {
    const i = b && b.dataset ? b.dataset.cfGrp : '0';
    const [g, , v0] = GROUPES[+i];
    const cur = (document.querySelector(`[data-cf-vers="${i}"]`) || {}).textContent || versDit(v0);
    const opts = [...CATS.map((c) => [c.id, c.nom, tuileCat(c)]), ['+Jeux', 'Nouvelle : « Jeux »', `<span class="cf-tile" style="--c:var(--cf-ardoise)">${ico('plus', 'sm')}</span>`], ['-', 'Ne pas importer', `<span class="lead-x">${ico('x')}</span>`]];
    A.sheet(`« ${h(g)} » va dans`, opts.map(([k, l, lead]) => `<button class="li${l === cur ? ' sel' : ''}" type="button" data-cf-versset="${i}:${h(l)}"><span class="lead">${lead}</span><span class="txt"><b>${h(l)}</b></span>${l === cur ? ico('check') : ''}</button>`).join(''));
  };

  // ── L'écran ───────────────────────────────────────────────────────────
  A.ecran('coffre', (args) => {
    const [a, b, c] = args;
    if (a === 'nouvelle') return formEntree(null, false);
    if (a === 'modifier' && b) return formEntree(b, c === 'generer') || vueListe('tout');
    if (a === 'categorie') return formCategorie(b);
    if (a === 'importer') return importer(b);
    if (['tiroir', 'vues', 'generer'].includes(a)) return vueListe('tout', a);
    const r = lire(args);
    if (args[1] && r.x) return vueFiche(r);
    return vueListe(r.f);
  });

  // Révéler 30 s, puis masquer de nouveau.
  function rafraichir() {
    const b = document.querySelector('#app .body');
    const y = b ? b.scrollTop : 0;
    A.render();
    const b2 = document.querySelector('#app .body');
    if (b2) b2.scrollTop = y;
  }
  function reveler(id) {
    etat.revele[id] = !etat.revele[id];
    if (etat.revele[id]) {
      A.snack('Révélé · masqué de nouveau dans 30 s · inscrit à l\'historique');
      clearTimeout(reveler['t' + id]);
      reveler['t' + id] = setTimeout(() => { etat.revele[id] = false; if (A.state.route.startsWith('#coffre/')) rafraichir(); }, 30000);
    }
    rafraichir();
  }
  // Le code 2FA et son anneau, à la seconde (ici et dans le chat).
  setInterval(() => {
    document.querySelectorAll('[data-totp]').forEach((el) => { const x = E.find((y) => y.id === el.dataset.totp); if (x) el.textContent = code2fa(x); });
    document.querySelectorAll('[data-ring]').forEach((el) => { el.style.setProperty('--p', resteTotp() / 30); el.querySelector('b').textContent = resteTotp(); });
  }, 1000);

  // ── Les gestes ────────────────────────────────────────────────────────
  // Une feuille ouverte par sa route : la fermer ramène la route à ce qui est dessous, sinon un rendu la rouvrirait.
  const FEUILLE = /^(#coffre(?:\/[^/]+){0,3})\/(versions|partager|deplacer|supprimer)$|^#coffre\/(tiroir|vues|generer)$/;
  function sansFeuille() {
    const m = decodeURIComponent(location.hash).match(FEUILLE);
    if (m) history.replaceState(null, '', m[1] || '#coffre');
  }
  // (à la capture : le moteur vide la couche des feuilles avant que le clic ne remonte jusqu'ici)
  document.addEventListener('click', (e) => { if (e.target.closest('#overlay [data-close]')) sansFeuille(); }, true);
  document.addEventListener('click', (e) => {
    const t = e.target;
    let x;
    if ((x = t.closest('[data-cf-vue]'))) { location.replace(lien(x.dataset.cfVue)); return; }
    if ((x = t.closest('[data-cf-onglet]'))) { history.replaceState(null, '', x.dataset.cfOnglet); A.render(); return; }
    if ((x = t.closest('[data-cf-reveler]'))) { reveler(x.dataset.cfReveler); return; }
    if ((x = t.closest('[data-cf-copier]'))) { A.snack(x.dataset.cfCopier === '2fa' ? 'Code copié · le presse-papier se vide dans 30 s' : 'Copié · le presse-papier se vide dans 30 s · inscrit à l\'historique'); return; }
    if ((x = t.closest('[data-cf-fav]'))) { const y = trouver(x.dataset.cfFav); y.fav = !y.fav; rafraichir(); A.snack(y.fav ? 'Mise en favori' : 'Retirée des favoris'); return; }
    if ((x = t.closest('[data-cf-niv]'))) {
      const y = courante();
      if (!y) return;
      y.mika = x.dataset.cfNiv;
      rafraichir();
      A.snack(`Mika : « ${NIV[y.mika][1]} » pour « ${y.nom} »`);
      return;
    }
    if ((x = t.closest('[data-cf-fniv]'))) {
      const box = x.closest('.cf-niveaux');
      box.querySelectorAll('.cf-nv').forEach((b) => { b.classList.toggle('on', b === x); b.setAttribute('aria-checked', String(b === x)); });
      const k = x.dataset.cfFniv;
      if (form && x.closest('[data-cf-form]')) form.mika = k;
      const ex = box.parentNode.querySelector('[data-cf-explique]');
      if (ex) ex.textContent = k === 'cat' ? `Comme la catégorie « ${cat(form.cat).nom} » : ${NIV[cat(form.cat).mika][3]}` : NIV[k][3];
      return;
    }
    if ((x = t.closest('[data-cf-histo]'))) { etat.histo = x.dataset.cfHisto; rafraichir(); return; }
    if ((x = t.closest('[data-cf-tri]'))) { etat.tri = x.dataset.cfTri; A.closeAll(); rafraichir(); A.snack(etat.tri === 'nom' ? 'Trié par nom' : 'Trié par date de changement'); return; }
    if ((x = t.closest('[data-cf-deplacer]'))) { const y = courante(); y.cat = x.dataset.cfDeplacer; A.closeAll(); sansFeuille(); rafraichir(); A.snack(`Déplacée vers « ${cat(y.cat).nom} »`); return; }
    if ((x = t.closest('[data-cf-supprime]'))) {
      const y = trouver(x.dataset.cfSupprime);
      etat.supprimees.add(x.dataset.cfSupprime);
      A.closeAll();
      if (A.state.depth > 0) A.back(); else location.replace('#coffre');
      A.snack(`« ${y ? y.nom : 'L\'entrée'} » supprimée, avec ses versions et son historique`);
      return;
    }
    if ((x = t.closest('[data-cf-retirer]'))) { A.snack(x.dataset.cfRetirer); return; }
    if ((x = t.closest('[data-cf-quitter]'))) { A.snack(`Tu ne la recevras plus ; ${x.dataset.cfQuitter} le verra dans son historique`); return; }
    if ((x = t.closest('[data-cf-save]'))) { A.snack(x.dataset.cfSave); form = null; A.back(); return; }
    if ((x = t.closest('[data-cf-importe]'))) { A.snack('137 entrées importées, en Invisible pour Mika'); location.replace('#coffre'); return; }
    if ((x = t.closest('[data-cf-sorte]'))) {
      form.sorte = x.dataset.cfSorte;
      document.querySelectorAll('[data-pour]').forEach((n) => { n.hidden = !n.dataset.pour.split(' ').includes(form.sorte); });
      const lib = document.querySelector('[data-cf-mdp]');
      if (lib) lib.closest('.tf').querySelector(':scope > span').textContent = form.sorte === 'cle' ? 'Clé' : 'Mot de passe';
      return;
    }
    if ((x = t.closest('[data-cf-fcatset]'))) {
      form.cat = x.dataset.cfFcatset;
      const c = cat(form.cat);
      const b = document.querySelector('[data-cf-fcat]');
      if (b) { b.textContent = c.nom; b.parentNode.querySelector('.cf-tile').outerHTML = tuileCat(c, 'sm'); }
      const nc = document.querySelector('[data-cf-fniv="cat"] span');
      if (nc) nc.textContent = `Comme la catégorie · ${NIV[c.mika][1]}`;
      if (form.mika === 'cat') { const ex = document.querySelector('[data-cf-form] [data-cf-explique]'); if (ex) ex.textContent = `Comme la catégorie « ${c.nom} » : ${NIV[c.mika][3]}`; }
      A.closeAll();
      return;
    }
    if ((x = t.closest('[data-cf-versset]'))) {
      const [i, l] = x.dataset.cfVersset.split(/:(.*)/s);
      const s = document.querySelector(`[data-cf-vers="${i}"]`);
      if (s) s.textContent = l;
      A.closeAll();
      return;
    }
    if ((x = t.closest('[data-cf-pick]'))) { x.parentNode.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b === x)); return; }
    if ((x = t.closest('[data-cf-voir]'))) {
      const i = document.querySelector('[data-cf-mdp]');
      i.type = i.type === 'password' ? 'text' : 'password';
      x.querySelector('use').setAttribute('href', i.type === 'text' ? '#i-eye-off' : '#i-eye');
      return;
    }
    // le générateur
    if ((x = t.closest('[data-cf-gmode]'))) {
      gen.mode = x.dataset.cfGmode;
      document.querySelector('[data-gen-car]').hidden = gen.mode !== 'car';
      document.querySelector('[data-gen-phrase]').hidden = gen.mode === 'car';
      tirer();
      return;
    }
    if (t.closest('[data-g-encore]')) { tirer(); return; }
    if (t.closest('[data-g-copier]')) { A.snack('Copié · le presse-papier se vide dans 30 s'); return; }
    if (t.closest('[data-g-utiliser]')) {
      const i = document.querySelector('[data-cf-mdp]');
      if (i) { i.value = gen.v; i.type = 'text'; }
      A.closeAll();
      A.snack('Un mot de passe neuf : enregistre pour le garder');
    }
  });
  document.addEventListener('input', (e) => {
    const t = e.target;
    if (t.matches('[data-cf-q]')) {
      etat.q = t.value;
      const l = document.querySelector('[data-cf-liste]');
      if (l) { l.innerHTML = corpsListe(l.dataset.cfListe); l.scrollTop = 0; }
      return;
    }
    if (t.matches('[data-g]')) {
      const k = t.dataset.g;
      gen[k] = t.type === 'checkbox' ? t.checked : +t.value;
      const a = document.querySelector('[data-gen-long]'), b = document.querySelector('[data-gen-mots]');
      if (a) a.textContent = gen.long;
      if (b) b.textContent = gen.mots;
      tirer();
    }
  });

  // ── Le tiroir et Plus : la rubrique Coffre, après Contacts ────────────
  function poseTiroir() {
    const d = document.querySelector('#overlay .drawer:not(.apps-drawer)');
    if (!d || d.querySelector('[data-go="#coffre"]')) return;
    const apres = d.querySelector('.dr-item[data-go="#contacts"]') || d.querySelector('.dr-item[data-go="#telephone"]');
    if (apres) apres.insertAdjacentHTML('afterend', `<button class="dr-item${A.state.nav === 'coffre' ? ' on' : ''}" type="button" data-go="#coffre">${ico('key')}Coffre</button>`);
  }
  function posePlus() {
    const scr = document.querySelector('#app .scr[data-screen="plus"]');
    if (!scr || scr.querySelector('.li[data-go="#coffre"]')) return;
    const apres = scr.querySelector('.li[data-go="#contacts"]') || scr.querySelector('.li[data-go="#telephone"]');
    if (apres) apres.insertAdjacentHTML('afterend', `<button class="li" type="button" data-go="#coffre"><span class="lead box">${ico('key')}</span><span class="txt"><b>Coffre</b><small>tes mots de passe, tes clés d'API</small></span></button>`);
  }
  // Après Contacts : ses observateurs naissent au chargement du document, les nôtres juste après eux.
  addEventListener('DOMContentLoaded', () => {
    new MutationObserver(poseTiroir).observe(document.getElementById('overlay'), { childList: true });
    new MutationObserver(posePlus).observe(document.getElementById('app'), { childList: true });
    poseTiroir();
    posePlus();
  });

  A.coffre = { E, CATS, NIV, trouver: (id) => E.find((x) => x.id === id), code2fa, resteTotp, colorer, avatar, tuileCat };

  A.index('Coffre (proposé)', [['Tout', '#coffre'], ['Tiroir', '#coffre/tiroir'], ['Le coffre (feuille)', '#coffre/vues'], ['Favoris', '#coffre/favoris'], ['Famille', '#coffre/cat-famille'],
    ['Développement', '#coffre/cat-dev'], ['À revoir', '#coffre/sante'], ['Partagées avec moi', '#coffre/recus'], ['Que tu partages', '#coffre/partages'],
    ['EDF', '#coffre/tout/edf'], ['EDF · Partages', '#coffre/tout/edf/partages'], ['EDF · Historique', '#coffre/tout/edf/historique'], ['EDF · versions', '#coffre/tout/edf/versions'],
    ['GitHub · 2FA', '#coffre/cat-dev/github'], ['OVH · clé d\'API', '#coffre/cat-dev/ovh'], ['Wi-Fi · Partages', '#coffre/cat-famille/wifi/partages'], ['Partager le Wi-Fi', '#coffre/cat-famille/wifi/partages/partager'],
    ['Portail · note', '#coffre/cat-famille/portail'], ['leboncoin · faible', '#coffre/sante/leboncoin'], ['Amazon · réutilisé', '#coffre/sante/amazon'],
    ['Disney+ · reçue', '#coffre/recus/disney'], ['HelloAsso · reçue', '#coffre/recus/helloasso'], ['Supprimer', '#coffre/tout/free/supprimer'], ['Déplacer', '#coffre/tout/free/deplacer'],
    ['Nouvelle entrée', '#coffre/nouvelle'], ['Modifier EDF', '#coffre/modifier/edf'], ['Changer leboncoin', '#coffre/modifier/leboncoin/generer'], ['Générer', '#coffre/generer'],
    ['Catégorie Famille', '#coffre/categorie/famille'], ['Nouvelle catégorie', '#coffre/categorie/nouvelle'], ['Importer', '#coffre/importer'], ['Importer · aperçu', '#coffre/importer/apercu']]);
})();
