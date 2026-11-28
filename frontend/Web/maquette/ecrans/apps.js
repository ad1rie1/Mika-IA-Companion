/* Apps (validé le 2026-11-28) — les apps de la Forge qui ont une interface pour toi.

   Une rubrique de plus, entre Projets et Outils. `#apps` : toutes les apps que tu peux ouvrir (les tiennes, puis celles
   qu'on te partage). `#apps/<app>/<écran>[/<paramètres>]` : l'app, sur toute la largeur — son nom et ses écrans dans la
   barre de titre, ses gestes à droite, puis ce que l'app rend, dessiné par le kit (apps-kit.js) : aucune ligne de cet
   écran n'est propre à une app. Les données sont dans apps-donnees.js.

   `?json=1` déplie le JSON de chaque exemple de la vitrine ; `?vide=1` montre la rubrique sans aucune app ;
   le paramètre `_geste=<action>` d'une route ouvre d'emblée le formulaire de cette action. */
(function () {
  const { h, ico } = M;
  const K = window.MikaKit, DA = window.MIKA_APPS;
  const Q = new URLSearchParams(location.search);
  const APPS = Q.get('vide') === '1' ? [] : DA.apps;
  const trouver = (id) => APPS.find((a) => a.id === id);
  const personne = (cle) => (M.D.personnes[cle] || { nom: DA.personnes[cle] || cle, court: DA.personnes[cle] || cle });

  /* ── La route : #apps/<app>/<écran>/<a=1&b=2> ── */
  function lire() {
    const [, app, ecran, q] = decodeURIComponent(location.hash.slice(1)).split('/');
    const params = {};
    new URLSearchParams(q || '').forEach((v, k) => { params[k] = v; });
    return { app, ecran, params };
  }
  function route(app, ecran, params) {
    const q = new URLSearchParams(Object.entries(params || {}).filter(([, v]) => v !== '' && v != null && v !== false)).toString();
    return `#apps/${app}${ecran ? '/' + ecran : ''}${q ? '/' + q : ''}`;
  }

  /* ── L'accueil : toutes les apps ── */
  function tuile(a) {
    const partagee = a.proprietaire !== 'toi';
    const etat = a.etat === 'panne' ? `<span class="tag danger">${ico('alert')}En panne</span><span class="by-mika">${ico('sparkle')}Mika la répare</span>`
      : `<span class="muted">${ico('clock', 'xs')} ${h(a.maj)}</span>`;
    const qui = partagee ? `<span class="at-qui">${M.av(a.proprietaire, 'xs')}de ${h(personne(a.proprietaire).court)} · ${a.peutAgir ? 'tu peux t\'en servir' : 'lecture seule'}</span>`
      : (a.partages || []).length ? `<span class="at-qui">${a.partages.map((p) => M.av(p, 'xs')).join('')}partagée avec ${h(a.partages.map((p) => personne(p).court).join(', '))}</span>` : '';
    return `<a class="app-tile k-app" data-color="${h(a.color)}" href="${route(a.id)}">
      <div class="at-top"><span class="k-tile xl solid">${ico(a.icon)}</span><div class="grow"><b>${h(a.titre)}</b>
        <span class="at-ecrans">${a.ecrans.filter((e) => !e.parent && e.nav !== false).map((e) => h(e.label)).join(' · ')}</span></div></div>
      <p>${h(a.description)}</p>
      <div class="at-foot">${a.projet ? `<span class="tag">${ico('flag')}${h(a.projet.titre)}</span>` : `<span class="tag">${ico('package')}Livrée avec la Forge</span>`}${qui}<span class="grow"></span>${etat}</div></a>`;
  }
  function accueil(body) {
    const miennes = APPS.filter((a) => a.proprietaire === 'toi'), autres = APPS.filter((a) => a.proprietaire !== 'toi');
    const groupe = (titre, sous, l) => l.length ? `<section class="apps-groupe"><h2 class="section-title">${h(titre)}<span class="cnt">${l.length}</span></h2><p class="lede">${h(sous)}</p><div class="apps-grille">${l.map(tuile).join('')}</div></section>` : '';
    const demander = `<button class="btn mika" type="button" data-apps-demander>${ico('sparkle')}<span class="lbl">Demander une app à Mika</span></button>`;
    body.innerHTML = `<div class="apps-shell"><header class="page-head"><div class="ph-title"><h1>Apps</h1><span class="cnt">${APPS.length || ''}</span></div>
        <div class="ph-actions"><label class="search apps-q">${ico('search', 'sm')}<input type="search" placeholder="Chercher une app" aria-label="Chercher une app"></label>${demander}</div></header>
      <div class="page-body scroll"><div class="page-pad apps-home">${APPS.length
        ? groupe('Tes apps', 'Ce que Mika a fabriqué pour toi dans tes projets. Chacune a ses écrans ; tu t\'en sers ici, et elle s\'en sert aussi quand tu lui parles.', miennes)
          + groupe('Partagées avec toi', 'Les apps d\'une autre personne, au niveau qu\'elle t\'a ouvert dans son projet.', autres)
        : `<div class="empty apps-vide">${ico('apps')}<b>Pas encore d'app</b><p>Une app est un petit outil que Mika fabrique pour toi : une liste, un suivi, une veille. Dis-lui ce dont tu as besoin, elle l'écrit, l'essaie, et elle apparaît ici.</p>${demander}</div>`}</div></div></div>`;
    const q = body.querySelector('.apps-q input');
    if (q) q.addEventListener('input', () => {
      const t = M.norm(q.value);
      body.querySelectorAll('.app-tile').forEach((el) => { el.hidden = !!t && !M.norm(el.textContent).includes(t); });
    });
  }

  /* ── Une app ── */
  let panneau = null;                         // le formulaire ouvert à droite : { cle, def, args }
  let sousMenu = [], choisirSousMenu = () => {};   // les gestes de l'écran qui ne tiennent pas dans la barre de titre
  let allumeCourant = '';                          // l'onglet allumé, pour le menu des écrans
  const extra = {
    /* Propres à la maquette : un exemple de la vitrine (le bloc et son JSON), et la planche des icônes. */
    _exemple: (b, ctx) => {
      const json = JSON.stringify(b.bloc, (k, v) => typeof v === 'string' && v.startsWith('data:image') ? 'https://exemple.org/photo.jpg' : v, 2);
      const ouvert = Q.get('json') === '1';
      return `<section class="vx"><header><code>${h(b.titre)}</code>${b.texte ? `<p>${K.md(b.texte).replace(/^<p>|<\/p>$/g, '')}</p>` : ''}
        ${b.sansJson ? '' : `<button class="btn xs ghost" type="button" data-vx>${ico('code')}JSON</button>`}</header>
        <div class="vx-demo">${K.bloc(b.bloc, ctx)}</div>${b.sansJson ? '' : `<pre class="vx-json"${ouvert ? '' : ' hidden'}>${h(json)}</pre>`}</section>`;
    },
    _icones: () => `<div class="vx-icones">${window.MIKA_KIT_ICONES.toutes.map((n) => `<span title="${h(n)}">${ico(n)}<small>${h(n)}</small></span>`).join('')}</div>`,
  };

  function boutonTitre(b, ctx) {
    if (b.action && !ctx.peutAgir) return '';
    const cls = `btn${b.style === 'primary' ? ' primary' : ''}${b.label ? '' : ' icon'}`;
    const dedans = `${b.icon ? ico(b.icon) : ''}${b.label ? `<span class="lbl">${h(b.label)}</span>` : ''}`;
    if (b.href) return `<a class="${cls}" href="#" data-k-go="${h(JSON.stringify(b.href))}">${dedans}</a>`;
    return `<button class="${cls}" type="button" data-k-act="${h(b.action)}" data-k-args="${h(JSON.stringify(b.args || {}))}"${b.form ? ' data-k-form' : ''}>${dedans}</button>`;
  }

  function ouvrir(body, a, r) {
    const visibles = a.ecrans.filter((e) => !e.parent && e.nav !== false);
    const ecran = a.ecrans.find((e) => e.key === r.ecran) || visibles[0];
    const geste = r.params._geste; delete r.params._geste;
    const page = a.etat === 'panne' ? null : ecran.page(a, r.params);
    const ctx = { app: a, actions: ecran.actions || {}, peutAgir: !!a.peutAgir, compact: M.mobile(), extra };
    if (geste && ctx.actions[geste] && ctx.peutAgir) panneau = { cle: geste, def: ctx.actions[geste], args: {} };
    // Le retour d'un écran de détail : celui que dit la page (avec ses paramètres), sinon son parent. L'onglet allumé est
    // l'ancêtre qui est dans la navigation.
    const dos = page && page.back ? page.back : ecran.parent ? { screen: ecran.parent } : null;
    const retour = dos ? a.ecrans.find((e) => e.key === dos.screen) : null;
    let racine = retour || ecran;
    while (racine.parent) racine = a.ecrans.find((e) => e.key === racine.parent) || visibles[0];
    const allume = allumeCourant = racine.key;
    // Plus de trois gestes dans la barre de titre : les deux premiers restent, les autres vont sous ⋯.
    const gestes = page ? (page.actions || []).filter((b) => !b.action || ctx.peutAgir) : [];
    const enBarre = gestes.length > 3 ? gestes.slice(0, 2) : gestes;
    sousMenu = K.entrees(gestes.slice(enBarre.length), ctx);
    const partagee = a.proprietaire !== 'toi';
    const droit = partagee ? `<span class="tag ${a.peutAgir ? 'accent' : ''} apps-droit" title="${a.peutAgir ? 'Tu peux t\'en servir' : 'Tu la lis, sans rien y changer'}">${ico(a.peutAgir ? 'users' : 'eye')}<span class="lbl">${a.peutAgir ? 'Partagée' : 'Lecture seule'} · ${h(personne(a.proprietaire).court)}</span></span>` : '';
    const tabs = visibles.map((e) => `<a href="${route(a.id, e.key)}"${e.key === allume ? ' aria-current="page"' : ''}>${e.icon ? ico(e.icon, 'sm') : ''}${h(e.label)}</a>`).join('');
    const corps = !page
      ? `<div class="apps-panne k-app" data-color="${h(a.color)}"><div class="k-empty"><span class="k-empty-ico" data-t="danger">${ico('alert')}</span><b>« ${h(a.titre)} » est en panne</b><p>${h(a.panne)}</p>
          <div class="k-buttons center"><a class="btn" href="#projets/projets">${ico('flag')}Voir son projet</a><button class="btn mika" type="button" data-apps-chat="Où en est la réparation de l'app « ${h(a.titre)} » ?">${ico('sparkle')}Demander à Mika</button></div></div></div>`
      : `${retour ? `<a class="apps-retour" href="${route(a.id, retour.key, dos.params)}">${ico('chev-left', 'sm')}${h(dos.label || retour.label)}</a>` : ''}
        ${K.filtres(ecran.params && !retour ? ecran.params : null, r.params, { compact: ctx.compact })}${K.rendre(page, ctx)}`;

    const garde = body.querySelector('.apps-corps');
    const haut = garde && body.dataset.appRoute === `${a.id}/${ecran.key}` ? garde.scrollTop : 0;
    body.dataset.appRoute = `${a.id}/${ecran.key}`;
    body.innerHTML = `<div class="apps-shell k-app${panneau ? ' avec-panneau' : ''}" data-color="${h(a.color)}">
      <header class="page-head apps-head">
        <a class="btn icon ghost sm apps-toutes" href="#apps" title="Toutes les apps" aria-label="Toutes les apps">${ico('apps')}</a>
        <button class="apps-nom" type="button" data-apps-changer title="Les écrans de l'app, et les autres apps"><span class="k-tile sm solid">${ico(a.icon)}</span><h1>${h(a.titre)}</h1>${ico('chev-down', 'sm')}</button>
        ${page && page.subtitle ? `<span class="cnt apps-sous">${h(page.subtitle)}</span>` : ''}
        ${visibles.length > 1 ? `<nav class="subtabs" aria-label="Écrans de l'app">${tabs}</nav>` : ''}
        <div class="ph-actions">${droit}${enBarre.map((b) => boutonTitre(b, ctx)).join('')}
          <button class="btn icon ghost" type="button" data-apps-menu title="Plus" aria-label="Plus">${ico('more')}</button></div></header>
      <div class="page-body scroll apps-corps k-body"><div class="page-pad">${corps}</div></div>
      ${panneau ? `<aside class="k-panel" role="dialog" aria-label="${h(panneau.def.label)}"><header><b>${h(panneau.def.label)}</b><button class="btn icon ghost sm" type="button" data-k-fermer title="Fermer">${ico('x')}</button></header>
        <div class="k-panel-body">${panneau.def.description ? `<p class="muted">${h(panneau.def.description)}</p>` : ''}${K.formulaire(panneau.cle, panneau.def, panneau.args, { annuler: true })}</div></aside>` : ''}</div>`;
    body.querySelector('.apps-corps').scrollTop = haut;
    const premier = panneau && body.querySelector('.k-panel input:not([type=checkbox]), .k-panel textarea');
    if (premier) setTimeout(() => premier.focus(), 30);

    // Un formulaire ouvert par la route (« _geste ») se ferme en quittant cette route.
    const redessiner = () => { if (geste) M.go(route(a.id, ecran.key, r.params)); else ouvrir(body, a, lire()); };
    const faire = (cle, args, on) => {
      const msg = a.gestes && a.gestes[cle] ? a.gestes[cle](args, on) : 'C\'est fait.';
      if (msg) M.toast(msg);
      panneau = null;
      redessiner();
    };
    const gestesKit = {
      menu(ancre, items, choisir) { M.menu(ancre, items.map((it) => ({ label: it.label, ico: it.icon, danger: it.danger, action: () => choisir(it) }))); },
      aller(href) {
        if (href.chat) { M.toast(`Maquette : le chat s'ouvre, « ${href.chat} » dans son champ, rien n'est envoyé.`, { mika: true, duree: 4200 }); return; }
        panneau = null;
        M.go(route(a.id, href.screen || ecran.key, href.garde ? Object.assign({}, r.params, href.params) : href.params));
      },
      agir(cle, args, form) {
        const def = ctx.actions[cle];
        if (!def) { M.toast('Maquette : ce bouton montre seulement sa forme.', { ico: 'info' }); return; }
        const manque = (def.fields || []).some((f) => f.required && (args[f.key] == null || args[f.key] === ''));
        if (form || manque || def.confirm) { panneau = { cle, def, args }; redessiner(); } else faire(cle, args);
      },
      cocher: (cle, args, on) => faire(cle, args, on),
      envoyer: (cle, data) => faire(cle, data),
      fermer() { panneau = null; redessiner(); },
      filtrer(v) { M.go(route(a.id, ecran.key, v)); },
    };
    K.brancher(body.firstElementChild, gestesKit);
    choisirSousMenu = (it) => { if (it.href) gestesKit.aller(it.href); else gestesKit.agir(it.action, it.args || {}, it.form); };
  }

  /* ── Les menus de la barre de titre ── */
  function menuApp(ancre, a) {
    M.menu(ancre, [
      ...(sousMenu.length ? [{ entete: 'Cet écran' }, ...sousMenu.map((it) => ({ label: it.label, ico: it.icon, danger: it.danger, action: () => choisirSousMenu(it) })), 'sep'] : []),
      { label: 'Actualiser', ico: 'refresh', action: () => { M.rafraichir(); M.toast('À jour.'); } },
      'sep',
      ...(a.proprietaire === 'toi' ? [{ label: 'Qui peut l\'ouvrir', ico: 'users', action: () => M.toast('Maquette : ouvre les accès de son projet (Projets › Réglages › Accords).', { ico: 'info' }) }] : []),
      ...(a.projet ? [{ label: `Son projet · ${a.projet.titre}`, ico: 'flag', action: () => M.go('#projets/projets') }] : []),
      { label: 'Demander à Mika de la modifier', ico: 'sparkle', action: () => M.toast(`Maquette : le chat s'ouvre, « Dans l'app ${a.titre}, j'aimerais… » dans son champ.`, { mika: true, duree: 4200 }) },
      'sep',
      { label: 'À propos de cette app', ico: 'info', action: () => M.modal({ titre: a.titre, taille: 'narrow',
        corps: `<p class="lede">${h(a.description)}</p><dl class="kv" style="margin-top:14px">
          <dt>Écrite par</dt><dd>Mika${a.parMika ? ` <span class="muted">· ${h(a.parMika)}</span>` : ''}</dd>
          <dt>Projet</dt><dd>${a.projet ? h(a.projet.titre) : 'aucun'}</dd>
          <dt>À</dt><dd>${a.proprietaire === 'toi' ? 'toi' : h(personne(a.proprietaire).nom)}</dd>
          <dt>Tu peux</dt><dd>${a.peutAgir ? 'la lire et t\'en servir' : 'la lire'}</dd>
          <dt>Ses données</dt><dd>dans sa base à elle, sur ce serveur</dd></dl>` }) },
    ]);
  }
  document.addEventListener('click', (e) => {
    const r = lire(), a = trouver(r.app);
    let x;
    if ((x = e.target.closest('[data-apps-menu]')) && a) { e.stopPropagation(); menuApp(x, a); return; }
    if ((x = e.target.closest('[data-apps-changer]'))) {
      e.stopPropagation();
      const ecrans = a ? a.ecrans.filter((e) => !e.parent && e.nav !== false) : [];
      // Ses écrans, par groupes quand l'app en déclare (« group ») : le même menu que son tiroir sur un téléphone.
      const groupes = [...new Set(ecrans.map((e) => e.group || ''))].sort((p, q) => (p === '' ? -1 : q === '' ? 1 : 0));
      const parGroupe = groupes.flatMap((g) => [{ entete: g || 'Les écrans de l\'app' }, ...ecrans.filter((e) => (e.group || '') === g)
        .map((e) => ({ label: e.label, ico: e.icon || a.icon, coche: e.key === allumeCourant ? true : null, action: () => { panneau = null; M.go(route(a.id, e.key)); } }))]);
      M.menu(x, [...(ecrans.length > 1 ? [...parGroupe, 'sep', { entete: 'Changer d\'app' }] : []),
        ...APPS.map((o) => ({ label: o.titre, ico: o.icon, coche: a && o.id === a.id ? true : null, action: () => { panneau = null; M.go(route(o.id)); } })), 'sep',
        { label: 'Toutes les apps', ico: 'apps', action: () => M.go('#apps') }], { align: 'left' });
      return;
    }
    if ((x = e.target.closest('[data-apps-demander]'))) { M.toast('Maquette : le chat s\'ouvre, « J\'aimerais une app qui… » dans son champ.', { mika: true, duree: 4200 }); return; }
    if ((x = e.target.closest('[data-apps-chat]'))) { M.toast(`Maquette : le chat s'ouvre, « ${x.dataset.appsChat} » dans son champ.`, { mika: true, duree: 4200 }); return; }
    if ((x = e.target.closest('[data-vx]'))) { const p = x.closest('.vx').querySelector('.vx-json'); p.hidden = !p.hidden; }
  });

  /* Sur un téléphone, la rubrique est sous « Plus », avec Carte, Outils et Réglages (le menu de l'Agenda, repris). */
  const PLUS = [['apps', 'Apps', 'apps'], ['carte', 'Carte', 'map'], ['outils', 'Outils', 'tools'], ['parametres', 'Réglages', 'settings']];
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-tab-plus]');
    if (!b) return;
    e.stopImmediatePropagation();
    M.menu(b, PLUS.map(([k, l, i]) => ({ label: l, ico: i, coche: M.route().screen === k ? true : null, action: () => M.go('#' + k) })));
  }, true);
  const majPlus = () => { const b = document.querySelector('[data-tab-plus]'); if (b && lire().app !== undefined && M.route().screen === 'apps') b.classList.add('on'); };
  addEventListener('hashchange', () => setTimeout(majPlus, 0));
  addEventListener('load', () => setTimeout(majPlus, 0));

  M.register('apps', {
    titre: 'Apps',
    sansTete: true,
    rendu(body) {
      const r = lire(), a = trouver(r.app);
      if (!a) { panneau = null; delete body.dataset.appRoute; accueil(body); return; }
      if (panneau && body.dataset.appRoute && !body.dataset.appRoute.startsWith(a.id + '/')) panneau = null;
      ouvrir(body, a, r);
    },
    recherche: () => APPS.flatMap((a) => [{ groupe: 'Apps', titre: a.titre, sous: a.description, ico: a.icon, route: route(a.id) },
      ...a.ecrans.filter((e) => !e.parent && e.nav !== false).map((e) => ({ groupe: 'Apps', titre: `${a.titre} · ${e.label}`, sous: 'Un écran de l\'app', ico: e.icon || a.icon, route: route(a.id, e.key) }))]),
    notes: () => [
      { groupe: 'Ce que le moteur sait déjà', statut: 'existe', titre: 'Une app de la Forge', texte: 'écrite par Mika dans un projet, hors de son processus : sa base, ses réglages, son rythme, ses outils, ses signaux.', src: 'backend/src/mika/plugins/forge/ · adapters/forge/' },
      { statut: 'existe', titre: 'Ses vues d\'opérateur', texte: 'des pages de la console, rendues d\'une enveloppe JSON de blocs vérifiée champ par champ, avec leurs paramètres et leurs actions.', src: 'plugins/forge/views.py · envelope.py' },
      { statut: 'existe', titre: 'Qui peut quoi', texte: 'une app suit les lignes d\'accès de son projet : « lecture » pour lire, « action » pour agir ; une app qui a des secrets ne sert que promue.', src: 'plugins/forge/access.py · ADR 0133' },
      { groupe: 'Ce qui est à construire', statut: 'manque', titre: 'Les écrans d\'une app', texte: '« interface » au manifeste (icône, couleur, écrans, leurs paramètres et leurs actions) ; screen_<clé>(api, params) rend le JSON du kit ; api.user dit qui regarde.', src: 'adapters/forge/manifest.py · ports/forge.py' },
      { statut: 'manque', titre: 'Le kit, vérifié par le serveur', texte: 'le vocabulaire fermé de cette maquette (23 blocs, 12 couleurs, les icônes), décodé comme l\'enveloppe des vues : un champ inconnu refuse l\'écran et dit où.', src: 'plugins/forge/ (un décodeur de plus)' },
      { statut: 'manque', titre: 'L\'API par personne', texte: 'GET /api/moi/apps, GET …/apps/<app>/<écran>, POST …/apps/<app>/<écran>/<action>, et les images servies par le serveur ; le sujet « apps » de la trame changed.', src: 'app/domains/forge/api.py · docs/protocole-moi/' },
      { statut: 'manque', titre: 'L\'écran du client web et celui de l\'app Android', texte: 'un seul moteur de rendu par client, aucune ligne propre à une app.', src: 'frontend/Web/src/screens/apps/ · frontend/Android' },
      { statut: 'manque', titre: 'Le mode d\'emploi pour Mika', texte: 'forge_help interface et forge_help composants, un exemple complet (la vitrine), et la fiche du plugin.', src: 'plugins/forge/guide.py · docs/moteur/plugins/forge.md' },
      { groupe: 'À trancher', statut: 'decide', titre: 'La place de la rubrique', texte: 'entre Projets et Outils ; sur un téléphone, sous « Plus ». Sans app, la rubrique reste, avec son invitation.' },
      { statut: 'decide', titre: 'L\'indigo reste à tes gestes', texte: 'le bouton principal d\'une app est indigo comme partout ; la couleur de l\'app habille le reste (en-tête, icônes, courbes, boutons secondaires).' },
      { statut: 'decide', titre: 'Qui ouvre une app', texte: 'ce que la ligne d\'accès de son projet te donne : la lire, ou t\'en servir. Un geste qui demanderait l\'accord du propriétaire n\'est pas offert ici.' },
      { statut: 'decide', titre: 'Ce que l\'app sait de toi', texte: 'ta clé (user_1) et ton nom, rien d\'autre : ni ton courrier, ni tes messages, ni ce que tu dis à Mika.' },
      { statut: 'decide', titre: 'Les images', texte: 'une adresse http(s) que le serveur va chercher, vérifie et sert ; le client ne joint jamais un tiers.' },
    ],
  });
})();
