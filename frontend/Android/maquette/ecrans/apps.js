/* Apps (validé le 2026-11-28) : les apps de la Forge qui ont une interface, dans l'app Android.

   L'écran Apps de la maquette web (frontend/Web/maquette/ecrans/apps.js) avec les codes d'un téléphone, sur les mêmes
   données (apps-donnees.js) et le même kit (apps-kit.js, apps-kit.css, apps-icones.js), lus là où ils sont : une app rend
   le même JSON aux deux clients, chacun le dessine à sa façon — ici, en Material. Il se pose par-dessus sans retoucher
   les écrans validés :

   - une rubrique « Apps » dans le tiroir, après Chat (là où est Projets dans l'app) ; sous « Plus » dans la variante barre ;
   - la liste des apps : les tiennes, puis celles qu'on te partage ; le bouton rose « Demander à Mika » ;
   - une app en page : son nom et son icône en haut (le toucher montre tous ses écrans), ses écrans en onglets qui défilent,
     le geste principal de l'écran en bouton flottant, les autres sous ⋮ ; un formulaire s'ouvre en feuille.

   La navigation d'une app, sur un téléphone, est celle qu'elle déclare (« nav », au manifeste) :
   - « tabs » (le défaut) : ses écrans en onglets qui défilent, sous la barre du haut ;
   - « bar » : une barre du bas, cinq destinations au plus (au-delà, quatre et « Plus ») ;
   - « menu » : un tiroir à elle — ses écrans groupés (« group ») —, ouvert par une ligne « ☰ <l'écran ouvert> » posée
     sous la barre du haut, là où seraient les onglets. Pour une app de plus de cinq écrans.

   Sortir de l'app : la barre du haut est à Mika, jamais à l'app. Sa flèche sort de l'app (ou remonte d'un écran de
   détail), le visage de Mika y reste ; le tiroir de l'app finit par « Toutes les apps » et « Retour au chat ».

   Routes : #apps, #apps/tiroir, #apps/<app>/<écran>[/<paramètres>] ; « _geste=<action> » ouvre son formulaire, et
   « _geste=_plus », « _ecrans », « _menu » ou « _ligne » ouvrent le menu ⋮, la feuille des écrans, le tiroir de l'app ou
   le menu de la première ligne ; « _nav=tabs|bar|menu » force la navigation, pour comparer la même app dans les trois. */
(function () {
  const { h, ico } = A;
  const K = window.MikaKit, DA = window.MIKA_APPS;
  const APPS = DA.apps;
  const trouver = (id) => APPS.find((a) => a.id === id);
  const court = (cle) => (A.D.personnes[cle] || {}).court || DA.personnes[cle] || cle;
  let force = null;                           // la navigation forcée par la route (« _nav ») : { app, mode }
  const route = (app, ecran, params) => {
    const p = force && force.app === app ? Object.assign({}, params, { _nav: force.mode }) : params;
    const q = new URLSearchParams(Object.entries(p || {}).filter(([, v]) => v !== '' && v != null && v !== false)).toString();
    return `#apps/${app}${ecran ? '/' + ecran : ''}${q ? '/' + q : ''}`;
  };
  const nav = () => (A.v.nav === 'barre' ? 'plus' : 'apps');

  /* ── La liste des apps ── */
  function carte(a) {
    const partagee = a.proprietaire !== 'toi';
    const pied = a.etat === 'panne' ? `<span class="ac-etat panne">${ico('alert', 'xxs')}En panne</span><span class="ac-etat mk">${ico('sparkle', 'xxs')}Mika la répare</span>`
      : partagee ? `<span class="ac-etat">${ico(a.peutAgir ? 'users' : 'eye', 'xxs')}de ${h(court(a.proprietaire))} · ${a.peutAgir ? 'tu peux t\'en servir' : 'lecture seule'}</span>`
        : `${a.projet ? `<span class="ac-etat">${ico('flag', 'xxs')}${h(a.projet.titre)}</span>` : ''}${(a.partages || []).length ? `<span class="ac-etat">${ico('users', 'xxs')}avec ${h(a.partages.map(court).join(', '))}</span>` : ''}`;
    return `<button class="app-carte k-app" type="button" data-color="${h(a.color)}" data-go="${route(a.id)}">
      <span class="k-tile xl solid">${ico(a.icon)}</span>
      <span class="ac-main"><b>${h(a.titre)}</b><small>${h(a.description)}</small><span class="ac-pied">${pied}</span></span></button>`;
  }
  function vueAccueil(tiroir) {
    const miennes = APPS.filter((a) => a.proprietaire === 'toi'), autres = APPS.filter((a) => a.proprietaire !== 'toi');
    return {
      nav: nav(), racine: true, back: '#plus',
      html: `${A.top({ racine: true, back: A.v.nav === 'barre', title: 'Apps', small: true, actions: [A.act('search', 'Chercher une app', 'data-snack="Maquette : chercher une app par son nom"')] })}
        <div class="body apps-liste"><div class="list-head">Tes apps</div>${miennes.map(carte).join('')}
          ${autres.length ? `<div class="list-head">Partagées avec toi</div>${autres.map(carte).join('')}` : ''}<div style="height:88px"></div></div>
        <button class="fab mk" type="button" data-snack="Maquette : le chat s'ouvre, « J'aimerais une app qui… » dans son champ.">${ico('sparkle')}<span>Demander à Mika</span></button>`,
      notes: {
        titre: 'Apps',
        reprend: ['L\'accueil des apps du web, en liste : l\'icône et la couleur que l\'app a choisies, ce qu\'elle fait, son projet, avec qui elle est partagée.',
          'Une app en panne le dit, et que Mika la répare ; une app d\'une autre personne dit à qui elle est et ce que tu peux y faire.',
          'Le bouton rose ouvre le chat, le champ prérempli : c\'est Mika qui fabrique une app.'],
        trancher: ['Dans le tiroir, « Apps » vient après Projets (ici après Chat : la maquette n\'a pas l\'écran Projets).', 'Une liste, ou une grille d\'icônes comme l\'écran d\'accueil d\'un téléphone ?'],
      },
      after(root) { if (tiroir) { const b = root.querySelector('[data-drawer]'); if (b) { b.click(); poseTiroir(); } } },
    };
  }

  /* ── Une app ── */
  const extra = {
    _exemple: (b, ctx) => `<section class="vx"><header><code>${h(b.titre)}</code>${b.texte ? `<p>${K.md(b.texte).replace(/^<p>|<\/p>$/g, '')}</p>` : ''}</header>${K.bloc(b.bloc, ctx)}</section>`,
    _icones: () => `<div class="vx-icones">${window.MIKA_KIT_ICONES.toutes.map((n) => `<span>${ico(n)}<small>${h(n)}</small></span>`).join('')}</div>`,
  };
  let courante = null;                        // l'app et l'écran affichés, pour les feuilles

  /* Un menu dont chaque entrée appelle une fonction (le menu du moteur ne sait que des routes et des messages). */
  function menu(ancre, items) {
    A.menu(ancre, items.map((it) => (it === '-' ? '-' : { l: it.l, ico: it.ico, cls: it.danger ? 'danger' : '' })));
    const el = document.querySelector('#overlay .menu');
    const actifs = items.filter((it) => it !== '-');
    el.addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      const it = actifs[[...el.querySelectorAll('button')].indexOf(b)];
      setTimeout(() => { if (it && it.fait) it.fait(); }, 0);       // après que le moteur a refermé le menu
    });
  }

  function feuille(a, ecran, cle, args) {
    const def = (ecran.actions || {})[cle];
    A.sheet(h(def.label), `<div class="k-app apps-feuille" data-color="${h(a.color)}">${def.description ? `<p class="muted">${h(def.description)}</p>` : ''}${K.formulaire(cle, def, args, { annuler: true })}</div>`);
    const s = document.querySelector('#overlay .sheet');
    K.brancher(s, { aller() {}, agir() {}, cocher() {}, fermer: () => A.closeAll(), envoyer: (c, data) => faire(a, c, data) });
  }
  function faire(a, cle, args, on) {
    const msg = a.gestes && a.gestes[cle] ? a.gestes[cle](args, on) : 'C\'est fait.';
    const corps = document.querySelector('#app .apps-body');
    const haut = corps ? corps.scrollTop : 0;
    A.closeAll();
    A.render();
    const apres = document.querySelector('#app .apps-body');
    if (apres) apres.scrollTop = haut;
    if (msg) A.snack(msg);
  }
  /* Tous les écrans de l'app, en feuille : on y arrive en touchant son nom. Les onglets défilent, la feuille les montre tous. */
  function feuilleEcrans(a, visibles, allume) {
    A.sheet(h(a.titre), `<div class="apps-ecrans k-app" data-color="${h(a.color)}">${visibles.map((e) => `<button type="button" class="ae${e.key === allume ? ' on' : ''}" data-close data-go="${route(a.id, e.key)}">
      <span class="k-tile${e.key === allume ? ' solid' : ''}">${ico(e.icon || a.icon)}</span><span>${h(e.label)}</span></button>`).join('')}</div>`);
  }

  /* Le tiroir d'une app (« nav: menu ») : son icône, son nom, ses écrans par groupes, puis comment en sortir. Il s'ouvre
     par la ligne ☰ de l'app, pas par la barre du haut : celui de Mika reste où il est, sur ses écrans à elle. */
  function tiroirApp(a, visibles, allume) {
    // Les écrans sans groupe d'abord, puis chaque groupe dans l'ordre où il paraît au manifeste.
    const groupes = [...new Set(visibles.map((e) => e.group || ''))].sort((x, y) => (x === '' ? -1 : y === '' ? 1 : 0));
    const entrees = groupes.map((g) => `${g ? `<div class="dr-h">${h(g)}</div>` : ''}${visibles.filter((e) => (e.group || '') === g).map((e) =>
      `<button class="dr-item${e.key === allume ? ' on' : ''}" type="button" data-go="${route(a.id, e.key)}">${ico(e.icon || a.icon)}<span>${h(e.label)}</span></button>`).join('')}`).join('');
    const qui = a.proprietaire !== 'toi' ? `l'app de ${court(a.proprietaire)}` : a.projet ? a.projet.titre : 'livrée avec la Forge';
    document.querySelector('#overlay').innerHTML = `<div class="scrim" data-close></div><aside class="drawer apps-drawer k-app" data-color="${h(a.color)}" aria-label="Le menu de l'app">
      <div class="ad-tete"><span class="k-tile xl solid">${ico(a.icon)}</span><span><b>${h(a.titre)}</b><small>${h(qui)}</small></span></div>
      ${entrees}<div class="divider" style="margin:10px 16px 0"></div><div class="dr-h">Sortir de l'app</div>
      <button class="dr-item" type="button" data-go="#apps">${ico('apps')}<span>Toutes les apps</span></button>
      <button class="dr-item" type="button" data-go="#chat">${A.face(26)}<span>Retour au chat avec Mika</span></button></aside>`;
  }

  function vueApp(a, cleEcran, params) {
    force = params._nav ? { app: a.id, mode: params._nav } : null;
    delete params._nav;
    const mode = (force && force.mode) || a.nav || 'tabs';
    const visibles = a.ecrans.filter((e) => !e.parent && e.nav !== false);
    const ecran = a.ecrans.find((e) => e.key === cleEcran) || visibles[0];
    const geste = params._geste; delete params._geste;
    const page = a.etat === 'panne' ? null : ecran.page(a, params);
    const ctx = { app: a, actions: ecran.actions || {}, peutAgir: !!a.peutAgir, compact: true, extra };
    // Le retour d'un écran de détail : celui que dit la page (avec ses paramètres), sinon son parent.
    const dos = page && page.back ? page.back : ecran.parent ? { screen: ecran.parent } : null;
    const retour = dos ? a.ecrans.find((e) => e.key === dos.screen) : null;
    let racine = retour || ecran;
    while (racine.parent) racine = a.ecrans.find((e) => e.key === racine.parent) || visibles[0];
    const partagee = a.proprietaire !== 'toi';
    courante = { a, ecran };

    // Les gestes de l'écran : le principal en bouton flottant, tous les autres sous ⋮, en tête du menu. Aucun en icône
    // dans la barre : avec le retour, le nom de l'app, ⋮ et le visage de Mika, il n'y a pas la place (« Rando C… »).
    const gestes = page ? (page.actions || []).filter((b) => !b.action || ctx.peutAgir) : [];
    const flottant = gestes.find((b) => b.style === 'primary' && b.action);
    const sous = K.entrees(gestes.filter((b) => b !== flottant), ctx);
    const barre = [];
    const detail = !!retour;
    // L'icône de l'app à gauche, puis sur deux lignes son nom et le sous-titre de l'écran (d'où l'on vient, pour un détail) :
    // le sous-titre s'aligne sous le nom, tient sur une ligne, et se coupe par des points de suspension, jamais au milieu d'un mot.
    // Sans onglets (un tiroir, ou une barre qui en cache), le sous-titre dit d'abord dans quel écran on est.
    const plusieurs = !detail && visibles.length > 1;
    const enMenu = plusieurs && mode === 'menu', enBarre = plusieurs && mode === 'bar', enOnglets = plusieurs && !enMenu && !enBarre;
    const destinations = visibles.length > 5 ? visibles.slice(0, 4) : visibles;
    const ditEcran = enBarre && !destinations.includes(racine);
    // « nav: menu » : la ligne de l'app, sous la barre du haut, dit l'écran ouvert et ouvre son tiroir.
    const ligneMenu = enMenu ? `<button class="apps-menu" type="button" data-apps-tiroir aria-label="Le menu de l'app">${ico('menu')}<span class="am-t"><b>${h(racine.label)}</b>${racine.group ? `<small>${h(racine.group)}</small>` : ''}</span>${ico('chev-down', 'sm')}</button>` : '';
    const sousTitre = detail ? (dos.label || retour.label) : [ditEcran ? racine.label : '', (page && page.subtitle) || ''].filter(Boolean).join(' · ');
    const titre = `<span class="apps-t"><span class="k-tile solid">${ico(a.icon)}</span><span class="apps-tx"><span class="apps-t1"><span class="ellipsis">${h(detail && page.title ? page.title : a.titre)}</span>${enOnglets ? ico('chev-down', 'xs') : ''}</span>
      ${sousTitre ? `<small class="apps-t2">${h(sousTitre)}</small>` : ''}</span></span>`;
    const barreDuBas = enBarre ? `<nav class="apps-bar" aria-label="Les écrans de l'app">${destinations.map((e) => `<a href="${route(a.id, e.key)}" data-go="${route(a.id, e.key)}" class="${e.key === racine.key ? 'on' : ''}"><span class="ind">${ico(e.icon || a.icon)}</span><span class="ellipsis">${h(e.label)}</span></a>`).join('')}
      ${visibles.length > 5 ? `<a href="#" data-apps-tous class="${destinations.includes(racine) ? '' : 'on'}"><span class="ind">${ico('more')}</span><span>Plus</span></a>` : ''}</nav>` : '';
    const tabs = enOnglets ? `<nav class="tabs apps-tabs">${visibles.map((e) => `<a href="${route(a.id, e.key)}" data-go="${route(a.id, e.key)}" class="${e.key === racine.key ? 'on' : ''}">${e.icon ? ico(e.icon, 'sm') : ''}${h(e.label)}</a>`).join('')}</nav>` : '';
    const lecture = partagee ? `<div class="apps-lecture">${ico(a.peutAgir ? 'users' : 'eye', 'xs')}${a.peutAgir ? 'Partagée par' : 'Lecture seule · l\'app de'} ${h(court(a.proprietaire))}</div>` : '';
    const corps = !page
      ? `<div class="k-empty apps-panne"><span class="k-empty-ico" data-t="danger">${ico('alert')}</span><b>« ${h(a.titre)} » est en panne</b><p>${h(a.panne)}</p>
          <button class="btn mk tonal" type="button" data-snack="Maquette : le chat s'ouvre, « Où en est la réparation de l'app ${h(a.titre)} ? » dans son champ.">${ico('sparkle')}Demander à Mika</button></div>`
      : `${K.filtres(ecran.params && !detail ? ecran.params : null, params, { compact: true })}${K.rendre(page, ctx)}`;

    return {
      nav: nav(), back: detail ? route(a.id, retour.key, dos.params) : '#apps', cls: 'apps',
      html: `<div class="apps-scr k-app${enBarre ? ' avec-barre' : ''}" data-color="${h(a.color)}">
        ${A.top({ back: true, title: titre, small: true, titleAttrs: enOnglets ? 'data-apps-ecrans aria-label="Tous les écrans de l\'app"' : '', actions: [...barre, A.act('more', 'Plus', 'data-apps-plus')] })}
        ${detail ? '' : tabs + ligneMenu}${lecture}
        <div class="body k-body apps-body"><div class="apps-pad">${corps}</div>${flottant ? '<div style="height:80px"></div>' : ''}</div>
        ${barreDuBas}
        ${flottant ? `<button class="fab" type="button" data-k-act="${h(flottant.action)}" data-k-args="${h(JSON.stringify(flottant.args || {}))}"${flottant.form ? ' data-k-form' : ''}>${ico(flottant.icon || 'plus')}<span>${h(flottant.label)}</span></button>` : ''}</div>`,
      notes: {
        titre: `Apps · ${a.titre}`,
        reprend: ['Ce que l\'app rend est le même JSON que sur le web : un seul moteur de rendu dans l\'app (Compose), aucune ligne propre à une app.',
          'La barre du haut est à Mika, jamais à l\'app : la flèche sort de l\'app (ou remonte d\'un écran de détail), le visage de Mika y reste. Tout ce qui est dessous est à l\'app.',
          'La navigation est celle que l\'app déclare (« nav ») : des onglets qui défilent (le défaut ; toucher son nom les montre tous en feuille), une barre du bas (cinq destinations au plus, sinon quatre et « Plus »), ou un tiroir à elle, ouvert par la ligne « ☰ <l\'écran ouvert> » sous la barre du haut, avec ses écrans groupés et, en bas, « Toutes les apps » et « Retour au chat avec Mika ».',
          'Un écran de détail s\'ouvre en page, avec sa flèche retour et, sous son titre, d\'où l\'on vient.',
          'Le geste principal de l\'écran est le bouton flottant ; tous les autres sont sous ⋮, en tête du menu (la barre n\'a pas la place d\'une icône de plus).',
          'Quand la place manque, c\'est l\'app Android qui s\'arrange, pas l\'app de la Forge : les gestes d\'une ligne passent sous ⋯ dès qu\'il y en a deux, une table de plus de quatre colonnes devient une fiche par ligne, les filtres deviennent des puces sur une rangée qui défile.',
          'Un formulaire s\'ouvre en feuille, avec ses groupes et les champs du téléphone ; un long formulaire défile dans la feuille.',
          ...(partagee && !a.peutAgir ? ['En lecture seule, aucun geste n\'est offert : ni bouton, ni case à cocher.'] : [])],
        trancher: ['Trois navigations au choix de l\'app (onglets, barre du bas, tiroir) : les trois, ou seulement deux ?', 'La flèche sort vers la liste des apps (ou d\'où l\'on venait) : faut-il aussi une sortie directe vers le chat ailleurs que dans le tiroir de l\'app ?',
          'Le défaut quand l\'app ne dit rien : toujours des onglets, ou le tiroir au-delà de cinq écrans ?',
          'L\'indigo reste à tes gestes (bouton flottant, bouton principal) ; la couleur de l\'app habille le reste.'],
      },
      after(root) {
        const gestesKit = {
          menu(ancre, items, choisir) { menu(ancre, items.map((it) => ({ l: it.label, ico: it.icon, danger: it.danger, fait: () => choisir(it) }))); },
          aller(href) {
            if (href.chat) { A.snack(`Maquette : le chat s'ouvre, « ${href.chat} » dans son champ.`); return; }
            const r = route(a.id, href.screen || ecran.key, href.garde ? Object.assign({}, params, href.params) : href.params);
            if (href.screen && href.screen !== ecran.key) A.go(r); else location.replace(r);
          },
          agir(cle, args, form) {
            const def = ctx.actions[cle];
            if (!def) { A.snack('Maquette : ce bouton montre seulement sa forme.'); return; }
            const manque = (def.fields || []).some((f) => f.required && (args[f.key] == null || args[f.key] === ''));
            if (form || manque || def.confirm) feuille(a, ecran, cle, args); else faire(a, cle, args);
          },
          cocher: (cle, args, on) => faire(a, cle, args, on),
          envoyer: (cle, data) => faire(a, cle, data),
          filtrer(v) { location.replace(route(a.id, ecran.key, v)); },
        };
        K.brancher(root, gestesKit);
        root.addEventListener('click', (e) => {
          let x;
          if ((x = e.target.closest('[data-apps-ecrans], [data-apps-tous]'))) { e.preventDefault(); feuilleEcrans(a, visibles, racine.key); return; }
          if ((x = e.target.closest('[data-apps-tiroir]'))) { e.preventDefault(); tiroirApp(a, visibles, racine.key); return; }
          if ((x = e.target.closest('[data-apps-plus]'))) {
            e.preventDefault();
            menu(x, [...sous.map((it) => ({ l: it.label, ico: it.icon, danger: it.danger, fait: () => (it.href ? gestesKit.aller(it.href) : gestesKit.agir(it.action, it.args || {}, it.form)) })), ...(sous.length ? ['-'] : []),
              { l: 'Actualiser', ico: 'refresh', fait: () => A.snack('À jour.') },
              ...(visibles.length > 1 ? [{ l: 'Tous les écrans', ico: 'apps', fait: () => (enMenu ? tiroirApp(a, visibles, racine.key) : feuilleEcrans(a, visibles, racine.key)) }] : []),
              ...(a.proprietaire === 'toi' ? [{ l: 'Qui peut l\'ouvrir', ico: 'users', fait: () => A.snack('Maquette : les accès de son projet (Projets › Réglages › Accords).') }] : []),
              { l: 'Demander à Mika de la modifier', ico: 'sparkle', fait: () => A.snack(`Maquette : le chat s'ouvre, « Dans l'app ${a.titre}, j'aimerais… » dans son champ.`) }, '-',
              { l: 'À propos de cette app', ico: 'info', fait: () => A.sheets.appApropos() }]);
          }
        });
        if (geste === '_plus') { const b = root.querySelector('[data-apps-plus]'); if (b) b.click(); }
        else if (geste === '_ecrans') feuilleEcrans(a, visibles, racine.key);
        else if (geste === '_menu') tiroirApp(a, visibles, racine.key);
        else if (geste === '_ligne') { const b = root.querySelector('[data-k-menu]'); if (b) b.click(); }
        else if (geste && ctx.actions[geste]) feuille(a, ecran, geste, {});
      },
    };
  }

  A.sheets.appApropos = () => {
    const a = courante.a;
    const li = (l, v) => `<div class="apropos-l"><span class="muted">${l}</span><span>${v}</span></div>`;
    A.sheet(h(a.titre), `<div class="apps-feuille"><p>${h(a.description)}</p>${li('Écrite par', 'Mika' + (a.parMika ? ` · ${h(a.parMika)}` : ''))}${li('Projet', a.projet ? h(a.projet.titre) : 'aucun')}
      ${li('À', a.proprietaire === 'toi' ? 'toi' : h(court(a.proprietaire)))}${li('Tu peux', a.peutAgir ? 'la lire et t\'en servir' : 'la lire')}${li('Ses données', 'dans sa base à elle, sur le serveur')}</div>`);
  };

  A.ecran('apps', (args) => {
    const [app, ecran, q] = args;
    const a = trouver(app);
    if (!a) return vueAccueil(app === 'tiroir');
    const params = {};
    new URLSearchParams(q || '').forEach((v, k) => { params[k] = v; });
    return vueApp(a, ecran, params);
  });

  /* ── Le tiroir et Plus : la rubrique Apps ── */
  function poseTiroir() {
    const d = document.querySelector('#overlay .drawer:not(.apps-drawer)');
    if (!d || d.querySelector('[data-go="#apps"]')) return;
    const chat = d.querySelector('.dr-item[data-go="#chat"]');
    if (chat) chat.insertAdjacentHTML('afterend', `<button class="dr-item${A.state.nav === 'apps' ? ' on' : ''}" type="button" data-go="#apps">${ico('apps')}Apps</button>`);
  }
  function posePlus() {
    const scr = document.querySelector('#app .scr[data-screen="plus"]');
    const tel = scr && scr.querySelector('.li[data-go="#telephone"]');
    if (!tel || scr.querySelector('.li[data-go="#apps"]')) return;
    tel.insertAdjacentHTML('beforebegin', `<button class="li" type="button" data-go="#apps"><span class="lead box">${ico('apps')}</span><span class="txt"><b>Apps</b><small>ce que Mika a fabriqué pour toi</small></span></button>`);
  }
  // Ce fichier est chargé en fin de page : le téléphone est déjà là.
  new MutationObserver(poseTiroir).observe(document.querySelector('#overlay'), { childList: true });
  new MutationObserver(posePlus).observe(document.querySelector('#app'), { childList: true });

  A.index('Apps', [['Les apps', '#apps'], ['Le tiroir', '#apps/tiroir'], ['Courses · Liste', '#apps/courses/liste'], ['Courses · ajouter', '#apps/courses/liste/_geste=ajouter'],
    ['Courses · Recettes', '#apps/courses/recettes'], ['Une recette', '#apps/courses/recette/id=ratatouille'], ['Courses · Dépenses', '#apps/courses/depenses'],
    ['Course à pied (nav: bar)', '#apps/course/bord'], ['Course à pied · en onglets', '#apps/course/bord/_nav=tabs'], ['Noter une sortie', '#apps/course/bord/_geste=noter'], ['Sorties', '#apps/course/sorties'], ['Objectifs', '#apps/course/objectifs'],
    ['Rando · Accueil', '#apps/rando/accueil'], ['Rando · Sorties (6 filtres)', '#apps/rando/sorties'], ['Rando · son tiroir (nav: menu)', '#apps/rando/sorties/_geste=_menu'],
    ['Rando · en barre du bas', '#apps/rando/sorties/_nav=bar'], ['Rando · en onglets', '#apps/rando/sorties/_nav=tabs'], ['Rando · en onglets, tous les écrans', '#apps/rando/sorties/_nav=tabs&_geste=_ecrans'],
    ['Rando · gestes sous ⋮', '#apps/rando/sorties/_geste=_plus'], ['Rando · proposer (15 champs)', '#apps/rando/sorties/_geste=proposer'], ['Rando · une sortie', '#apps/rando/sortie/id=monts'],
    ['Rando · menu d\'une ligne', '#apps/rando/cotisations/_geste=_ligne'], ['Rando · Adhérents (8 colonnes)', '#apps/rando/adherents'], ['Rando · un adhérent, depuis une sortie', '#apps/rando/adherent/id=4&de=monts'],
    ['Rando · Cotisations', '#apps/rando/cotisations'], ['Rando · Matériel', '#apps/rando/materiel'], ['Rando · Covoiturage', '#apps/rando/covoiturage'], ['Rando · Comptes rendus', '#apps/rando/comptes'],
    ['Rando · un compte rendu', '#apps/rando/compte/id=audomarois'], ['Rando · Réglages', '#apps/rando/reglages'],
    ['Veille HN', '#apps/veille/une'], ['Veille · Sujets', '#apps/veille/sujets'], ['Veille · À lire', '#apps/veille/gardees'], ['Budget (lecture seule)', '#apps/budget/mois'], ['Météo (en panne)', '#apps/meteo'],
    ['Vitrine · Mise en page', '#apps/vitrine/page'], ['Vitrine · Listes', '#apps/vitrine/listes'], ['Vitrine · Chiffres', '#apps/vitrine/chiffres'],
    ['Vitrine · Textes', '#apps/vitrine/textes'], ['Vitrine · Gestes', '#apps/vitrine/gestes'], ['Vitrine · Couleurs', '#apps/vitrine/couleurs']]);
})();
