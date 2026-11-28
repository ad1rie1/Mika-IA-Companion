/* Apps (proposé le 2026-11-28, pas encore validé) — les données d'exemple, inventées, lues par les deux maquettes.

   Chaque app est ce qu'une app de la Forge déclare (son manifeste : titre, icône, couleur, écrans, paramètres,
   actions) et ce que ses fonctions rendraient : `page(app, params)` joue `screen_<clé>(api, params)` et rend le JSON
   de l'écran, tel que le kit le dessine (apps-kit.js). Les gestes (`gestes`) jouent `action_<écran>_<clé>(api, data)`
   en mémoire et rendent le message de l'app. Rien ne parle au moteur.

   Les images sont dessinées ici (un dégradé et un émoji) : dans le vrai client, une app donne une adresse http(s) et
   c'est le serveur qui va chercher l'image, la vérifie et la sert. */
(function () {
  const T0 = new Date(2026, 10, 28, 10, 24).getTime();          // l'instant de la maquette : samedi 28 novembre 2026, 10:24
  const il = (min) => T0 - min * 60000;
  const J = 1440;
  const couv = (a, b, emoji) => 'data:image/svg+xml,' + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 400"><defs><radialGradient id="a" cx="18%" cy="12%" r="95%"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${a}" stop-opacity="0"/></radialGradient><radialGradient id="b" cx="88%" cy="92%" r="85%"><stop offset="0" stop-color="${b}"/><stop offset="1" stop-color="${b}" stop-opacity="0"/></radialGradient></defs><rect width="640" height="400" fill="#f3efe6"/><rect width="640" height="400" fill="url(#a)"/><rect width="640" height="400" fill="url(#b)"/>${emoji ? `<text x="320" y="262" font-size="170" text-anchor="middle">${emoji}</text>` : ''}</svg>`);

  const bandeau = (a, b, emoji) => 'data:image/svg+xml,' + encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 420"><defs><radialGradient id="a" cx="12%" cy="10%" r="80%"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${a}" stop-opacity="0"/></radialGradient><radialGradient id="b" cx="86%" cy="95%" r="70%"><stop offset="0" stop-color="${b}"/><stop offset="1" stop-color="${b}" stop-opacity="0"/></radialGradient></defs><rect width="1600" height="420" fill="#3a3344"/><rect width="1600" height="420" fill="url(#a)"/><rect width="1600" height="420" fill="url(#b)"/><text x="1290" y="300" font-size="250" text-anchor="middle">${emoji}</text></svg>`);

  /* ══ Courses ══ une liste partagée avec Léa : cocher, ajouter, les recettes de la semaine, les dépenses ══════ */
  const RAYONS = ['Fruits et légumes', 'Frais', 'Épicerie', 'Maison'];
  const courses = {
    articles: [
      { id: 1, nom: 'Tomates', q: '1 kg', rayon: 'Fruits et légumes', bio: true },
      { id: 2, nom: 'Courgettes', q: '4', rayon: 'Fruits et légumes' },
      { id: 3, nom: 'Aubergines', q: '2', rayon: 'Fruits et légumes', pris: true },
      { id: 4, nom: 'Citrons', q: '3', rayon: 'Fruits et légumes', qui: 'Léa' },
      { id: 5, nom: 'Basilic', q: '1 pot', rayon: 'Fruits et légumes', pris: true },
      { id: 6, nom: 'Yaourts nature', q: '× 8', rayon: 'Frais', qui: 'Léa' },
      { id: 7, nom: 'Comté 18 mois', q: '250 g', rayon: 'Frais' },
      { id: 8, nom: 'Œufs', q: '× 12', rayon: 'Frais', bio: true, pris: true },
      { id: 9, nom: 'Beurre demi-sel', q: '1', rayon: 'Frais' },
      { id: 10, nom: 'Riz basmati', q: '1 kg', rayon: 'Épicerie' },
      { id: 11, nom: 'Huile d\'olive', q: '75 cl', rayon: 'Épicerie', pris: true },
      { id: 12, nom: 'Pois chiches', q: '2 boîtes', rayon: 'Épicerie' },
      { id: 13, nom: 'Café en grains', q: '500 g', rayon: 'Épicerie', qui: 'Léa' },
      { id: 14, nom: 'Chocolat noir', q: '2 tablettes', rayon: 'Épicerie' },
      { id: 15, nom: 'Lessive', q: '1', rayon: 'Maison', pris: true },
      { id: 16, nom: 'Éponges', q: '× 3', rayon: 'Maison' },
      { id: 17, nom: 'Piles AA', q: '× 4', rayon: 'Maison' },
    ],
    suivant: 18,
    recettes: [
      { id: 'ratatouille', titre: 'Ratatouille au four', sous: '50 min · pour 4', badge: 'Végétarien', img: couv('#f2603c', '#f6c443', '🍆'), large: bandeau('#f2603c', '#f6c443', '🍆'),
        faits: [['Préparation', '20 min'], ['Cuisson', '30 min'], ['Pour', '4 personnes'], ['Difficulté', { kind: 'badge', text: 'Facile', tone: 'ok' }]],
        ingredients: [['Tomates', '1 kg', true], ['Courgettes', '4', true], ['Aubergines', '2', true], ['Poivrons', '2', false], ['Oignon', '1', false], ['Herbes de Provence', '1 c. à s.', false]],
        etapes: ['Couper les légumes en rondelles fines, de la même épaisseur.', 'Faire revenir l\'oignon et les poivrons, les étaler au fond du plat.', 'Ranger les rondelles en rosace, arroser d\'huile d\'olive, saler, parsemer d\'herbes.', 'Couvrir et enfourner 30 min à 190 °C ; découvrir les dix dernières minutes.'] },
      { id: 'curry', titre: 'Curry de pois chiches', sous: '25 min · pour 4', badge: 'Rapide', img: couv('#e9a11b', '#c7461f', '🍛') },
      { id: 'tarte', titre: 'Tarte au citron', sous: '1 h 10 · pour 6', badge: 'Dessert', img: couv('#f7d64a', '#f4a259', '🍋') },
      { id: 'omelette', titre: 'Omelette au comté', sous: '10 min · pour 2', badge: 'Rapide', img: couv('#f3c969', '#e98a3a', '🍳') },
      { id: 'salade', titre: 'Salade de riz d\'été', sous: '20 min · pour 4', badge: 'Végétarien', img: couv('#7cc36e', '#f0d35b', '🥗') },
      { id: 'soupe', titre: 'Velouté de courgettes', sous: '30 min · pour 4', badge: 'Végétarien', img: couv('#6fbf8f', '#d7e37c', '🥣') },
    ],
  };
  const articleLigne = (a) => ({ title: a.nom, subtitle: a.q, meta: a.qui ? `ajouté par ${a.qui}` : '', badges: a.bio ? [{ text: 'bio', tone: 'ok' }] : [],
    check: { action: 'cocher', args: { id: a.id }, on: !!a.pris }, actions: [{ icon: 'trash', hint: 'Retirer', style: 'plain', action: 'retirer', args: { id: a.id } }] });

  const appCourses = {
    id: 'courses', titre: 'Courses', description: 'La liste de la maison, partagée avec Léa : ce qu\'il faut prendre, les recettes de la semaine et ce que ça coûte.',
    icon: 'cart', color: 'green', projet: { id: 12, titre: 'Maison' }, proprietaire: 'toi', partages: ['lea'], peutAgir: true, maj: 'à l\'instant', parMika: 'Mika y a ajouté les recettes mardi',
    ecrans: [
      { key: 'liste', label: 'Liste', icon: 'list-check',
        actions: {
          ajouter: { label: 'Ajouter un article', icon: 'plus', submit: 'Ajouter', fields: [
            { key: 'nom', type: 'text', label: 'Article', required: true, max_length: 60, placeholder: 'Ajouter un article…' },
            { key: 'q', type: 'text', label: 'Quantité', max_length: 20 },
            { key: 'rayon', type: 'select', label: 'Rayon', choices: RAYONS, default: 'Épicerie' }] },
          cocher: { label: 'Cocher un article', fields: [{ key: 'id', type: 'int', label: 'Article', required: true }] },
          retirer: { label: 'Retirer un article', fields: [{ key: 'id', type: 'int', label: 'Article', required: true }] },
          vider: { label: 'Retirer les articles pris', icon: 'trash', danger: true, confirm: 'Retirer de la liste tout ce qui est coché ?', submit: 'Retirer' },
        },
        page() {
          const A = courses.articles, pris = A.filter((a) => a.pris).length, reste = A.length - pris;
          return { ui: 1, subtitle: `${reste} à prendre`,
            actions: [{ label: 'Ajouter', icon: 'plus', style: 'primary', action: 'ajouter', form: true }],
            blocks: [
              { type: 'hero', icon: 'cart', kicker: 'Semaine du 23 novembre', title: reste ? `${reste} article${reste > 1 ? 's' : ''} à prendre` : 'Tout est pris',
                text: 'Léa en a ajouté trois ce matin. Le marché de la place du Concert est ouvert jusqu\'à 13 h.',
                actions: [{ label: 'Retirer les pris', icon: 'trash', style: 'plain', action: 'vider', form: true }, { label: 'Voir les recettes', icon: 'utensils', href: { screen: 'recettes' } }],
                progress: { value: pris, max: A.length, text: `${pris}/${A.length}`, label: 'pris' } },
              { type: 'form', action: 'ajouter', layout: 'inline' },
              { type: 'split', side_width: 'md',
                main: [{ type: 'grid', columns: 2, items: RAYONS.map((r, i) => { const l = A.filter((a) => a.rayon === r), n = l.filter((a) => !a.pris).length;
                  return { type: 'card', title: r, subtitle: n ? `${n} à prendre` : 'tout est pris', icon: ['leaf', 'droplet', 'package', 'home'][i], badge: n ? { text: String(n), tone: 'accent' } : { text: 'fait', tone: 'ok', icon: 'check' },
                    items: [{ type: 'list', style: 'compact', items: l.map(articleLigne) }] }; }).filter((c) => c.items[0].items.length) }],
                side: [
                  { type: 'card', title: 'Souvent achetés', icon: 'repeat', items: [{ type: 'tags', items: ['Lait', 'Pain', 'Pâtes', 'Bananes', 'Crème', 'Farine', 'Sel'].map((n) => ({ text: n, icon: 'plus', action: 'ajouter', args: { nom: n } })) },
                    { type: 'text', style: 'caption', text: 'D\'après les quatre dernières semaines.' }] },
                  { type: 'card', title: 'Budget de la semaine', icon: 'wallet', items: [{ type: 'progress', value: 86, max: 120, label: 'Dépensé', text: '86 € sur 120 €', hint: 'Il reste 34 € jusqu\'à dimanche.' }],
                    actions: [{ label: 'Les dépenses', icon: 'receipt', href: { screen: 'depenses' } }] },
                  { type: 'note', tone: 'accent', icon: 'sparkle', title: 'Une idée de Mika', text: 'Avec les tomates, les courgettes et les aubergines, tu as presque tout pour la **ratatouille au four**.',
                    actions: [{ label: 'La recette', href: { screen: 'recette', params: { id: 'ratatouille' } } }] },
                ] },
            ] };
        } },
      { key: 'recettes', label: 'Recettes', icon: 'utensils',
        params: [{ key: 'q', label: 'Chercher une recette', kind: 'search' }, { key: 'genre', label: 'Genre', kind: 'select', choices: ['Végétarien', 'Rapide', 'Dessert'] }],
        page(app, p) {
          const q = (p.q || '').toLowerCase();
          const l = courses.recettes.filter((r) => (!p.genre || r.badge === p.genre) && (!q || r.titre.toLowerCase().includes(q)));
          return { ui: 1, subtitle: `${l.length} recette${l.length > 1 ? 's' : ''}`, blocks: [
            l.length ? { type: 'gallery', min: 'md', items: l.map((r) => ({ src: r.img, title: r.titre, subtitle: r.sous, badge: { text: r.badge }, href: { screen: 'recette', params: { id: r.id } } })) }
              : { type: 'empty', icon: 'utensils', title: 'Aucune recette ne correspond', text: 'Essaie un autre mot, ou demande à Mika d\'en chercher une.', action: { label: 'Demander à Mika', icon: 'sparkle', href: { chat: 'Trouve-moi une recette de ' + (p.q || 'saison') + ' pour l\'app Courses' } } },
          ] };
        } },
      { key: 'recette', label: 'Recette', parent: 'recettes', params: [{ key: 'id', label: 'Recette', kind: 'search' }],
        actions: { prendre: { label: 'Ajouter à la liste', fields: [{ key: 'nom', type: 'text', label: 'Article', required: true }, { key: 'q', type: 'text', label: 'Quantité' }] } },
        page(app, p) {
          const r = courses.recettes.find((x) => x.id === p.id) || courses.recettes[0];
          const ing = r.ingredients || [['Pois chiches', '2 boîtes', true], ['Lait de coco', '40 cl', false], ['Oignon', '1', false]];
          const manque = ing.filter((i) => !i[2]);
          return { ui: 1, title: r.titre, back: { screen: 'recettes' }, blocks: [
            { type: 'hero', style: 'cover', image: r.large || r.img, kicker: r.badge, title: r.titre, text: r.sous,
              actions: manque.length ? [{ label: `Ajouter les ${manque.length} qui manquent`, icon: 'cart', action: 'prendre', args: { nom: manque.map((i) => i[0]).join(', ') } }] : [] },
            { type: 'split', side_width: 'lg',
              main: [{ type: 'section', title: 'Préparation', items: [{ type: 'list', items: (r.etapes || ['Faire revenir l\'oignon.', 'Ajouter les épices, puis les pois chiches et le lait de coco.', 'Laisser mijoter 15 min ; servir avec du riz.']).map((e, i) => ({ title: e, lead: { number: i + 1 } })) }] }],
              side: [{ type: 'card', title: 'Ingrédients', subtitle: `${ing.length - manque.length} sur ${ing.length} déjà dans la liste`, icon: 'basket', items: [
                { type: 'list', style: 'compact', items: ing.map((i) => ({ title: i[0], subtitle: i[1], lead: { icon: i[2] ? 'check-circle' : 'circle', tone: i[2] ? 'ok' : 'muted' },
                  actions: i[2] ? [] : [{ icon: 'plus', hint: 'Ajouter à la liste', action: 'prendre', args: { nom: i[0], q: i[1] } }] })) }] },
              { type: 'facts', items: (r.faits || [['Temps', r.sous.split(' · ')[0]], ['Pour', r.sous.split(' · ')[1].replace('pour ', '') + ' personnes']]).map(([l, v]) => ({ label: l, value: v })) }] },
          ] };
        } },
      { key: 'depenses', label: 'Dépenses', icon: 'receipt',
        params: [{ key: 'mois', label: 'Mois', kind: 'select', choices: ['Septembre', 'Octobre', 'Novembre'], default: 'Novembre' }],
        page(app, p) {
          return { ui: 1, subtitle: p.mois || 'Novembre', blocks: [
            { type: 'stats', columns: 4, items: [
              { label: 'Ce mois', value: '412', unit: '€', icon: 'euro', delta: { text: '6 %', dir: 'down', tone: 'ok' }, sub: 'contre 438 € en octobre' },
              { label: 'Par semaine', value: '103', unit: '€', icon: 'calendar', spark: [118, 96, 124, 101, 92, 110, 86] },
              { label: 'Le panier moyen', value: '34,30', unit: '€', icon: 'bag', sub: '12 passages en caisse' },
              { label: 'Budget du mois', value: '86', unit: '%', icon: 'target', progress: 0.86, tone: 'amber' }] },
            { type: 'grid', columns: 3, items: [
              { type: 'chart', span: 2, kind: 'stack', title: 'Par semaine', unit: '€', x: ['27 oct.', '3 nov.', '10 nov.', '17 nov.', '24 nov.'], mark: 4,
                series: [{ label: 'Alimentation', values: [84, 92, 78, 96, 71] }, { label: 'Maison', values: [12, 26, 9, 14, 15], color: 'blue' }] },
              { type: 'chart', kind: 'donut', title: 'Par rayon', unit: '€', center_label: 'ce mois',
                series: [{ label: 'Fruits et légumes', values: [142] }, { label: 'Frais', values: [118], color: 'blue' }, { label: 'Épicerie', values: [97], color: 'amber' }, { label: 'Maison', values: [55], color: 'slate' }] }] },
            { type: 'table', title: 'Les tickets', columns: ['Date', 'Magasin', { key: 'q', label: 'Articles', align: 'num' }, { key: 'm', label: 'Montant', align: 'num' }, 'Payé par'],
              rows: [
                ['jeu. 26 nov.', 'Marché du Concert', 9, '27,40 €', { kind: 'avatar', text: 'Adrien Moreau' }],
                ['mar. 24 nov.', 'Biocoop Vauban', 14, '58,90 €', { kind: 'avatar', text: 'Léa Moreau' }],
                ['ven. 20 nov.', 'Marché du Concert', 7, '21,10 €', { kind: 'avatar', text: 'Adrien Moreau' }],
                ['jeu. 19 nov.', 'Monoprix', 22, '74,35 €', { kind: 'avatar', text: 'Adrien Moreau' }],
                ['lun. 16 nov.', 'Biocoop Vauban', 11, '46,20 €', { kind: 'avatar', text: 'Léa Moreau' }]],
              pagination: { page: 1, total: 12, per_page: 5 } },
          ] };
        } },
    ],
    gestes: {
      ajouter(d) { String(d.nom).split(',').map((n) => n.trim()).filter(Boolean).forEach((n) => courses.articles.push({ id: courses.suivant++, nom: n, q: d.q || '', rayon: d.rayon || 'Épicerie' })); return `« ${d.nom} » ajouté à la liste.`; },
      prendre(d) { String(d.nom).split(',').map((n) => n.trim()).filter(Boolean).forEach((n) => courses.articles.push({ id: courses.suivant++, nom: n, q: d.q || '', rayon: 'Fruits et légumes' })); return `Ajouté à la liste : ${d.nom}.`; },
      cocher(d, on) { const a = courses.articles.find((x) => x.id === +d.id); if (a) a.pris = on; return ''; },
      retirer(d) { const a = courses.articles.find((x) => x.id === +d.id); courses.articles = courses.articles.filter((x) => x !== a); return a ? `« ${a.nom} » retiré.` : ''; },
      vider() { const n = courses.articles.filter((a) => a.pris).length; courses.articles = courses.articles.filter((a) => !a.pris); return `${n} article${n > 1 ? 's' : ''} retiré${n > 1 ? 's' : ''} de la liste.`; },
    },
  };

  /* ══ Course à pied ══ un tableau de bord : chiffres, courbes, calendrier, objectifs, saisie ═══════════════════ */
  const SORTIES = [
    ['Sortie longue', 14.2, '1 h 21', '5\'43"', 1 * J - 120, 'Les berges de la Deûle, jusqu\'à Wambrechies.', 'record'],
    ['Footing', 6.1, '36 min', '5\'54"', 3 * J, 'Tranquille, après le travail.'],
    ['Fractionné', 7.4, '41 min', '5\'32"', 5 * J, '8 × 400 m à la Citadelle.'],
    ['Footing', 5.8, '34 min', '5\'51"', 7 * J, ''],
    ['Sortie longue', 12.6, '1 h 14', '5\'52"', 8 * J, 'Avec Julien.'],
    ['Fractionné', 6.9, '38 min', '5\'30"', 10 * J, '6 × 600 m.'],
    ['Footing', 6.3, '37 min', '5\'52"', 12 * J, ''],
    ['Sortie longue', 11.8, '1 h 10', '5\'56"', 15 * J, ''],
  ];
  const ICO_SORTIE = { 'Sortie longue': ['mountain', 'orange'], Footing: ['footprints', 'teal'], 'Fractionné': ['bolt', 'violet'] };
  const sortieLigne = (s) => ({ title: `${s[0]} · ${String(s[1]).replace('.', ',')} km`, subtitle: `${s[2]} · ${s[3]}/km${s[5] ? ' · ' + s[5] : ''}`,
    lead: { icon: ICO_SORTIE[s[0]][0], color: ICO_SORTIE[s[0]][1] }, meta: new Date(il(s[4])).toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' }),
    badges: s[6] ? [{ text: 'record', tone: 'amber', icon: 'trophy' }] : [] });
  const NOV = {}; [[1, 2, '6'], [3, 2, '7'], [5, 3, '7'], [8, 4, '12'], [10, 2, '6'], [12, 3, '8'], [13, 1, '4'], [15, 4, '13'], [17, 2, '6'], [18, 3, '7'], [20, 2, '6'], [21, 4, '13'], [23, 3, '7'], [25, 2, '6'], [27, 4, '14']]
    .forEach(([j, n, km]) => { NOV[`2026-11-${String(j).padStart(2, '0')}`] = { level: n, label: km, hint: `${km} km` }; });

  const appCourse = {
    id: 'course', titre: 'Course à pied', description: 'Tes sorties, ton allure et ton plan pour le semi de Lille : tu notes, elle trace.',
    icon: 'footprints', color: 'orange', nav: 'bar', projet: { id: 14, titre: 'Forme' }, proprietaire: 'toi', peutAgir: true, maj: 'hier, 19:42',
    ecrans: [
      { key: 'bord', label: 'Tableau de bord', icon: 'home',
        actions: { noter: { label: 'Noter une sortie', icon: 'plus', submit: 'Enregistrer', fields: [
          { key: 'jour', type: 'date', label: 'Jour', required: true, default: '2026-11-28' },
          { key: 'type', type: 'select', label: 'Type', choices: ['Footing', 'Fractionné', 'Sortie longue'], default: 'Footing' },
          { key: 'km', type: 'number', label: 'Distance', required: true, min: 0.5, max: 100, unit: 'km' },
          { key: 'duree', type: 'text', label: 'Durée', required: true, placeholder: '36 min' },
          { key: 'ressenti', type: 'select', label: 'Ressenti', choices: ['Facile', 'Bien', 'Dur'], default: 'Bien' },
          { key: 'note', type: 'textarea', label: 'Remarque', wide: true, max_length: 200 }] } },
        page() {
          return { ui: 1, subtitle: 'Semaine 48', actions: [{ label: 'Noter une sortie', icon: 'plus', style: 'primary', action: 'noter', form: true }], blocks: [
            { type: 'hero', icon: 'footprints', kicker: 'Semaine 48 · objectif 30 km', title: 'Encore 6 km et la semaine est faite',
              text: 'Trois sorties déjà, dont ta plus longue de l\'année dimanche dernier.',
              stats: [{ value: '24 km', label: 'cette semaine' }, { value: '5\'42"', label: 'allure moyenne' }, { value: '3', label: 'sorties' }],
              progress: { value: 24, max: 30, text: '80 %', label: 'de l\'objectif' } },
            { type: 'stats', items: [
              { label: 'Distance ce mois', value: '128', unit: 'km', icon: 'map', delta: { text: '12 %', dir: 'up' }, spark: [18, 22, 26, 24, 31, 28, 33, 30, 36, 34, 38, 41] },
              { label: 'Allure moyenne', value: '5\'42"', unit: '/km', icon: 'timer', delta: { text: '8 s', dir: 'down', tone: 'ok' }, spark: [362, 358, 357, 352, 350, 351, 347, 346, 344, 345, 343, 342], color: 'teal' },
              { label: 'Sorties', value: 15, icon: 'calendar', sub: '4 par semaine en moyenne', color: 'blue' },
              { label: 'Dénivelé', value: '840', unit: 'm', icon: 'mountain', delta: { text: 'stable', dir: 'flat' }, color: 'violet' }] },
            { type: 'grid', columns: 3, items: [
              { type: 'chart', span: 2, kind: 'area', title: 'Distance par semaine', unit: 'km', x: ['S37', 'S38', 'S39', 'S40', 'S41', 'S42', 'S43', 'S44', 'S45', 'S46', 'S47', 'S48'],
                series: [{ label: 'Couru', values: [18, 22, 26, 24, 31, 28, 33, 30, 36, 34, 38, 24] }, { label: 'Prévu par le plan', values: [20, 22, 24, 26, 28, 28, 30, 32, 34, 34, 36, 30], color: 'slate', dash: true }] },
              { type: 'calendar', month: '2026-11', today: '2026-11-28', days: NOV, legend: ['repos', 'longue'] }] },
            { type: 'split', side_width: 'lg',
              main: [{ type: 'section', title: 'Dernières sorties', actions: [{ label: 'Toutes', icon: 'arrow-right', style: 'plain', href: { screen: 'sorties' } }], items: [{ type: 'list', items: SORTIES.slice(0, 5).map(sortieLigne) }] }],
              side: [
                { type: 'card', style: 'tint', title: 'Semi de Lille', subtitle: 'dimanche 21 mars 2027 · dans 113 jours', icon: 'trophy', items: [
                  { type: 'progress', style: 'steps', value: 6, max: 12, label: 'Plan de 12 semaines', text: 'semaine 6' },
                  { type: 'facts', items: [{ label: 'Objectif', value: '1 h 55' }, { label: 'Allure visée', value: '5\'27"/km' }, { label: 'Prochaine séance', value: 'Fractionné, mardi' }] }],
                  actions: [{ label: 'Le plan', href: { screen: 'objectifs' } }] },
                { type: 'note', tone: 'ok', title: 'Bonne semaine', text: 'Ton allure baisse depuis cinq semaines sans que tes sorties raccourcissent.' }] },
          ] };
        } },
      { key: 'sorties', label: 'Sorties', icon: 'list',
        params: [{ key: 'q', label: 'Chercher dans les remarques', kind: 'search' }, { key: 'type', label: 'Type', kind: 'select', choices: ['Footing', 'Fractionné', 'Sortie longue'] },
          { key: 'longues', label: 'Plus de 10 km', kind: 'bool' }],
        page(app, p) {
          const q = (p.q || '').toLowerCase();
          const l = SORTIES.filter((s) => (!p.type || s[0] === p.type) && (!p.longues || s[1] > 10) && (!q || s[5].toLowerCase().includes(q)));
          return { ui: 1, subtitle: `${l.length} sortie${l.length > 1 ? 's' : ''}`, blocks: [
            { type: 'table', empty: 'Aucune sortie ne correspond', columns: ['Jour', 'Type', { key: 'km', label: 'Distance', align: 'num' }, { key: 'd', label: 'Durée', align: 'num' }, { key: 'a', label: 'Allure', align: 'num' }, 'Effort', 'Remarque'],
              rows: l.map((s) => [new Date(il(s[4])).toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' }), { kind: 'icon', icon: ICO_SORTIE[s[0]][0], color: ICO_SORTIE[s[0]][1], text: s[0] }, `${String(s[1]).replace('.', ',')} km`, s[2], s[3] + '/km',
                { kind: 'meter', ratio: Math.min(1, s[1] / 15), color: ICO_SORTIE[s[0]][1] }, s[6] ? { kind: 'badge', text: 'record', tone: 'amber', icon: 'trophy' } : { kind: 'muted', text: s[5] || '—' }]),
              pagination: { page: 1, total: 47, per_page: 8 } },
          ] };
        } },
      { key: 'objectifs', label: 'Objectifs', icon: 'target',
        page() {
          return { ui: 1, blocks: [
            { type: 'grid', columns: 3, items: [
              { type: 'card', style: 'tint', title: 'Semi de Lille', subtitle: '21 mars 2027', icon: 'trophy', badge: { text: 'en cours', tone: 'accent' }, items: [
                { type: 'progress', value: 6, max: 12, label: 'Plan', text: '6 semaines sur 12' }, { type: 'progress', value: 14.2, max: 21.1, label: 'Plus longue sortie', text: '14,2 / 21,1 km', color: 'teal' }] },
              { type: 'card', title: '1 000 km en 2026', subtitle: 'd\'ici le 31 décembre', icon: 'map', color: 'blue', items: [
                { type: 'progress', style: 'ring', value: 912, max: 1000, text: '91 %', label: '912 km courus', hint: 'Il en reste 88 : trois semaines à ton rythme.' }] },
              { type: 'card', title: 'Courir 4 fois par semaine', subtitle: 'une habitude', icon: 'flame', color: 'red', items: [
                { type: 'progress', style: 'steps', value: 3, max: 4, label: 'Cette semaine', text: '3 sur 4' }, { type: 'text', style: 'caption', text: 'Tenue 7 semaines d\'affilée.' }] }] },
            { type: 'section', title: 'Le plan, semaine par semaine', description: 'Mika l\'a bâti le 19 octobre à partir de tes six derniers mois.', items: [
              { type: 'timeline', items: [
                { at: il(-2 * J), title: 'Semaine 7 · 34 km', text: 'Fractionné 10 × 400 m, sortie longue de 16 km.', icon: 'flag', tone: 'muted' },
                { at: il(1 * J), title: 'Semaine 6 · 30 km', text: 'En cours : 24 km courus, il reste un footing.', icon: 'footprints' },
                { at: il(8 * J), title: 'Semaine 5 · 38 km', text: 'Tenue : 38 km, dont 12,6 km dimanche.', icon: 'check', tone: 'ok' },
                { at: il(15 * J), title: 'Semaine 4 · 34 km', text: 'Tenue.', icon: 'check', tone: 'ok' }] }] },
          ] };
        } },
    ],
    gestes: { noter(d) { return `Sortie du ${d.jour.split('-').reverse().slice(0, 2).join('/')} enregistrée : ${d.km} km en ${d.duree}.`; } },
  };

  /* ══ Veille HN ══ l'app d'exemple du dépôt (examples/forge/veille_hn), en lecteur de nouvelles ═══════════════
     Une pépite en tête, le fil du jour à lire (le score en tête de ligne, un résumé, les sujets en pastilles), et à côté
     ce qu'on regarde d'un coup d'œil : ses sujets, la semaine, ce qu'on a gardé, le dernier passage. */
  const SUJETS = {
    sandbox: ['Bacs à sable', 'indigo', 'shield', 'sandbox · isolation · wasm · seccomp'],
    rust: ['Rust', 'orange', 'code', 'rust · cargo · borrow checker'],
    llm: ['Petits modèles', 'fuchsia', 'sparkle', 'llm · quantization · on-device'],
    cache: ['Caches et performances', 'teal', 'bolt', 'cache · latency · cdn'],
  };
  const veille = {
    histoires: [
      { id: 1, t: 'Un bac à sable WebAssembly qui démarre en 3 ms', d: 'github.com', p: 412, c: 87, s: ['sandbox', 'rust'], il: 38, pepite: true,
        r: 'Un runtime minimal écrit en Rust : pas de système de fichiers, une mémoire bornée, un démarrage à froid en 3 ms. L\'auteur le compare à Firecracker et à gVisor, mesures à l\'appui.' },
      { id: 2, t: 'Faire tourner un petit modèle sur un Raspberry Pi 5', d: 'simonwillison.net', p: 356, c: 142, s: ['llm'], il: 95, pepite: true,
        r: 'Onze jetons par seconde avec un modèle de 3 milliards de paramètres quantifié sur 4 bits ; le billet détaille la mémoire, la chauffe et ce qui casse.' },
      { id: 3, t: 'Pourquoi notre cache a divisé la facture par quatre', d: 'fly.io', p: 287, c: 64, s: ['cache'], il: 160, garde: true,
        r: 'Un retour d\'expérience sur un cache en périphérie : ce qui a marché, et les trois pièges d\'invalidation qui ont coûté une nuit.' },
      { id: 4, t: 'SQLite gagne un type JSONB natif', d: 'sqlite.org', p: 251, c: 98, s: ['cache'], il: 340, r: 'Le format binaire évite de relire le texte à chaque requête : les lectures de champs sont deux à trois fois plus rapides.' },
      { id: 5, t: 'Rust 1.92 : les fermetures asynchrones stabilisées', d: 'blog.rust-lang.org', p: 198, c: 51, s: ['rust'], il: 520, garde: true, r: 'Les fermetures « async » sortent de nightly, avec les traits qui vont avec.' },
      { id: 6, t: 'Un pare-feu applicatif écrit en eBPF', d: 'lwn.net', p: 164, c: 33, s: ['sandbox'], il: 700, r: 'Les règles sont compilées, vérifiées par le noyau, et chargées sans redémarrage.' },
      { id: 7, t: 'Ce que seccomp ne vous protège pas de faire', d: 'blog.cloudflare.com', p: 143, c: 29, s: ['sandbox'], il: 1500, hier: true, lu: true, garde: true, r: 'Tour d\'horizon des appels système qu\'un filtre laisse passer par mégarde.' },
      { id: 8, t: 'Distiller un modèle de 70 milliards en un de 3', d: 'arxiv.org', p: 131, c: 40, s: ['llm'], il: 1700, hier: true, r: 'Une recette en trois étapes, et ce que le petit modèle perd vraiment.' },
      { id: 9, t: 'Le coût caché des caches chauds', d: 'brooker.co.za', p: 118, c: 22, s: ['cache'], il: 1900, hier: true, lu: true, garde: true, r: 'Quand tout dépend d\'un cache rempli, un redémarrage devient une panne.' },
    ],
  };
  const ilYa = (m) => (m < 60 ? `il y a ${m} min` : m < 1440 ? `il y a ${Math.round(m / 60)} h` : 'hier');
  const pastillesSujets = (x) => x.s.map((k) => ({ text: SUJETS[k][0], color: SUJETS[k][1] }));
  const histoireLigne = (x) => ({ title: x.t, subtitle: `${x.d} · ${x.c} commentaires · ${ilYa(x.il)}`, text: x.r, lead: { value: x.p, label: 'points' },
    badges: [...(x.pepite ? [{ text: 'pépite', icon: 'star', tone: 'amber' }] : []), ...pastillesSujets(x)],
    actions: [{ label: 'Lire', href: { url: 'https://news.ycombinator.com/' } }, { icon: 'bookmark', hint: x.garde ? 'Ne plus garder' : 'Garder pour plus tard', style: 'plain', action: 'garder', args: { id: x.id } },
      { icon: 'sparkle', hint: 'En parler à Mika', style: 'plain', href: { chat: `Résume-moi « ${x.t} » (veille HN)` } }] });

  const appVeille = {
    id: 'veille', titre: 'Veille Hacker News', description: 'Les histoires qui touchent tes sujets, triées par intérêt ; Mika ne te prévient que pour les pépites.',
    icon: 'rss', color: 'amber', projet: { id: 9, titre: 'Veille tech' }, proprietaire: 'toi', peutAgir: true, maj: 'il y a 12 min', parMika: 'Écrite par Mika le 3 novembre',
    ecrans: [
      { key: 'une', label: 'À la une', icon: 'newspaper',
        params: [{ key: 'q', label: 'Chercher un titre', kind: 'search' }, { key: 'sujet', label: 'Sujet', kind: 'select', choices: Object.keys(SUJETS).map((k) => [k, SUJETS[k][0]]) },
          { key: 'pepites', label: 'Pépites seulement', kind: 'bool' }],
        actions: { recolter: { label: 'Récolter maintenant', icon: 'refresh' }, garder: { label: 'Garder pour plus tard', fields: [{ key: 'id', type: 'int', label: 'Histoire', required: true }] },
          lu: { label: 'Marquer comme lu', fields: [{ key: 'id', type: 'int', label: 'Histoire', required: true }] } },
        page(app, p) {
          const q = (p.q || '').toLowerCase();
          const garde = (x) => (!p.sujet || x.s.includes(p.sujet)) && (!p.pepites || x.pepite) && (!q || x.t.toLowerCase().includes(q));
          const H = veille.histoires.filter(garde), filtre = !!(p.q || p.sujet || p.pepites);
          const une = filtre ? null : H[0], jour = H.filter((x) => !x.hier && x !== une), hier = H.filter((x) => x.hier);
          const gardees = veille.histoires.filter((x) => x.garde && !x.lu);
          return { ui: 1, subtitle: 'dernier passage il y a 12 min', actions: [{ label: 'Récolter', icon: 'refresh', action: 'recolter' }], blocks: [
            ...(une ? [{ type: 'hero', icon: 'star', kicker: `La pépite du jour · ${une.s.map((k) => SUJETS[k][0].toLowerCase()).join(', ')}`, title: une.t, text: une.r,
              stats: [{ value: String(une.p), label: 'points' }, { value: String(une.c), label: 'commentaires' }, { value: `${une.il} min`, label: 'sur Hacker News' }],
              actions: [{ label: `Lire sur ${une.d}`, icon: 'book', href: { url: 'https://news.ycombinator.com/' } }, { label: 'Garder', icon: 'bookmark', style: 'plain', action: 'garder', args: { id: une.id } },
                { label: 'En parler à Mika', icon: 'sparkle', style: 'plain', href: { chat: `Résume-moi « ${une.t} » (veille HN)` } }] }] : []),
            { type: 'split', side_width: 'lg',
              main: H.length ? [
                ...(jour.length ? [{ type: 'section', title: filtre ? 'Ce qui correspond' : 'Aujourd\'hui', count: jour.length, items: [{ type: 'list', style: 'feed', items: jour.map(histoireLigne) }] }] : []),
                ...(hier.length ? [{ type: 'section', title: 'Hier', count: hier.length, items: [{ type: 'list', style: 'feed', items: hier.map(histoireLigne) }] }] : [])]
                : [{ type: 'empty', icon: 'search', title: 'Aucune histoire ne correspond', text: 'Élargis la recherche, ou ajoute un sujet à suivre.', action: { label: 'Les sujets', icon: 'tag', href: { screen: 'sujets' } } }],
              side: [
                { type: 'card', title: 'Tes sujets', subtitle: 'cette semaine', icon: 'tag', actions: [{ label: 'Régler les sujets', href: { screen: 'sujets' } }], items: [
                  { type: 'list', style: 'compact', items: Object.keys(SUJETS).map((k, i) => ({ title: SUJETS[k][0], lead: { icon: SUJETS[k][2], color: SUJETS[k][1] }, meta: `${[12, 17, 14, 9][i]} histoires`,
                    href: { screen: 'une', params: { sujet: k } } })) }] },
                { type: 'card', title: 'La semaine', subtitle: '52 histoires gardées, 6 pépites', icon: 'chart-bar', items: [
                  { type: 'chart', kind: 'stack', height: 'sm', x: ['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.'], mark: 5,
                    series: [{ label: 'Gardées', values: [7, 9, 6, 11, 8, 5] }, { label: 'Pépites', values: [1, 0, 2, 1, 0, 2], color: 'indigo' }] }] },
                { type: 'card', title: 'À lire plus tard', icon: 'bookmark', badge: { text: String(gardees.length), tone: 'accent' }, actions: [{ label: 'Tout voir', href: { screen: 'gardees' } }], items: [
                  gardees.length ? { type: 'list', style: 'compact', items: gardees.map((x) => ({ title: x.t, check: { action: 'lu', args: { id: x.id }, on: false } })) }
                    : { type: 'text', style: 'caption', text: 'Rien de côté : tout est lu.' }] },
              ] },
          ] };
        } },
      { key: 'gardees', label: 'À lire', icon: 'bookmark',
        actions: { lu: { label: 'Marquer comme lu', fields: [{ key: 'id', type: 'int', label: 'Histoire', required: true }] }, garder: { label: 'Ne plus garder', fields: [{ key: 'id', type: 'int', label: 'Histoire', required: true }] },
          vider: { label: 'Retirer ce qui est lu', icon: 'trash', danger: true, confirm: 'Retirer de la liste toutes les histoires lues ?', submit: 'Retirer' } },
        page() {
          const G = veille.histoires.filter((x) => x.garde), aLire = G.filter((x) => !x.lu), lues = G.filter((x) => x.lu);
          const l = (x) => ({ title: x.t, subtitle: `${x.d} · ${x.p} points · ${ilYa(x.il)}`, text: x.r, badges: pastillesSujets(x), check: { action: 'lu', args: { id: x.id }, on: !!x.lu },
            actions: [{ label: 'Lire', href: { url: 'https://news.ycombinator.com/' } }, { icon: 'x', hint: 'Ne plus garder', style: 'plain', action: 'garder', args: { id: x.id } }] });
          return { ui: 1, subtitle: `${aLire.length} à lire`, actions: [{ label: 'Retirer ce qui est lu', icon: 'trash', action: 'vider', form: true }], blocks: [
            { type: 'tabs', style: 'pills', items: [
              { key: 'a', label: 'À lire', count: aLire.length, items: [aLire.length ? { type: 'list', style: 'feed', items: aLire.map(l) } : { type: 'empty', icon: 'check-circle', title: 'Tout est lu', text: 'Garde une histoire depuis « À la une » : elle t\'attendra ici.' }] },
              { key: 'l', label: 'Lues', count: lues.length, items: [{ type: 'list', style: 'feed', items: lues.map(l), empty: 'Rien de lu encore' }] }] },
          ] };
        } },
      { key: 'sujets', label: 'Sujets', icon: 'tag',
        actions: {
          suivre: { label: 'Suivre un sujet', icon: 'plus', submit: 'Suivre', fields: [{ key: 'nom', type: 'text', label: 'Nom', required: true, max_length: 40 },
            { key: 'mots', type: 'lines', label: 'Mots-clés', required: true, description: 'Un par ligne : un titre qui en contient un entre dans le sujet.' },
            { key: 'poids', type: 'number', label: 'Poids', min: 0.1, max: 3, default: 1, description: 'Au-dessus de 1, ses histoires montent dans le fil.' }, { key: 'prevenir', type: 'bool', label: 'Me signaler ses pépites', default: true }] },
          regler: { label: 'Régler ce sujet', icon: 'sliders', submit: 'Enregistrer', fields: [{ key: 'mots', type: 'lines', label: 'Mots-clés' }, { key: 'poids', type: 'number', label: 'Poids', min: 0.1, max: 3 },
            { key: 'prevenir', type: 'bool', label: 'Me signaler ses pépites' }] },
          suspendre: { label: 'Mettre en pause', icon: 'clock', fields: [{ key: 'sujet', type: 'text', label: 'Sujet', required: true }] },
        },
        page() {
          return { ui: 1, subtitle: '4 sujets suivis', actions: [{ label: 'Suivre un sujet', icon: 'plus', style: 'primary', action: 'suivre', form: true }], blocks: [
            { type: 'grid', columns: 2, items: Object.keys(SUJETS).map((k, i) => {
              const [nom, couleur, icone, mots] = SUJETS[k], n = [12, 17, 14, 9][i];
              const top = veille.histoires.filter((x) => x.s.includes(k)).slice(0, 2);
              return { type: 'card', color: couleur, icon: icone, title: nom, subtitle: mots, badge: i === 3 ? { text: 'en pause', tone: 'muted' } : { text: 'suivi', tone: 'ok' },
                actions: [{ label: 'Ses histoires', href: { screen: 'une', params: { sujet: k } } }, { label: 'Régler', icon: 'sliders', style: 'plain', action: 'regler', form: true, args: { mots: mots.split(' · '), poids: [1.5, 1, 1.2, 0.8][i], prevenir: i < 3 } },
                  { icon: 'clock', hint: 'Mettre en pause', style: 'plain', action: 'suspendre', args: { sujet: k } }],
                items: [
                  { type: 'stats', style: 'inline', items: [{ label: 'Cette semaine', value: n, delta: { text: ['3', '5', '2', '4'][i], dir: i === 3 ? 'down' : 'up' } }, { label: 'Pépites', value: [3, 1, 2, 0][i] }, { label: 'Poids', value: ['× 1,5', '× 1', '× 1,2', '× 0,8'][i] }] },
                  { type: 'chart', kind: 'spark', series: [{ label: nom, values: [[3, 5, 4, 7, 6, 9, 8, 12], [8, 6, 9, 7, 11, 9, 14, 17], [4, 6, 5, 8, 9, 8, 11, 14], [9, 8, 9, 7, 6, 7, 5, 4]][i] }] },
                  { type: 'list', style: 'compact', items: top.map((x) => ({ title: x.t, lead: { value: x.p, label: 'pts' }, href: { url: 'https://news.ycombinator.com/' } })) }] };
            }) },
          ] };
        } },
      { key: 'activite', label: 'Activité', icon: 'activity',
        page() {
          return { ui: 1, subtitle: 'un passage toutes les 30 min', blocks: [
            { type: 'stats', columns: 4, items: [
              { label: 'Passages aujourd\'hui', value: 21, icon: 'refresh', spark: [2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 2] },
              { label: 'Histoires lues ce mois', value: '1 284', icon: 'newspaper', color: 'blue', delta: { text: '8 %', dir: 'up' } },
              { label: 'Pépites ce mois', value: 23, icon: 'star', sub: 'une tous les 1,2 jour' },
              { label: 'Passages manqués', value: 1, icon: 'alert', tone: 'warn', sub: 'aujourd\'hui, à 08:42' }] },
            { type: 'grid', columns: 3, items: [
              { type: 'chart', span: 2, kind: 'stack', title: 'Histoires par jour', x: ['15', '16', '17', '18', '19', '20', '21', '22', '23', '24', '25', '26', '27', '28'], mark: 13,
                series: [{ label: 'Gardées', values: [8, 6, 9, 7, 5, 3, 4, 7, 9, 6, 11, 8, 5, 6] }, { label: 'Pépites', values: [1, 0, 2, 0, 1, 1, 0, 1, 0, 2, 1, 0, 2, 2], color: 'indigo' }] },
              { type: 'card', title: 'La source', subtitle: 'hn.algolia.com', icon: 'globe', badge: { text: 'répond', tone: 'ok' }, items: [
                { type: 'facts', items: [{ label: 'Dernier succès', value: { kind: 'when', at: il(12) } }, { label: 'Prochain passage', value: 'dans 18 min' }, { label: 'Temps de réponse', value: '412 ms' }, { label: 'Requêtes aujourd\'hui', value: 84 }] }] }] },
            { type: 'section', title: 'Les derniers passages', items: [{ type: 'timeline', items: [
              { at: il(12), title: '4 histoires nouvelles, 1 pépite', text: '« Un bac à sable WebAssembly qui démarre en 3 ms » — 412 points.', icon: 'star' },
              { at: il(42), title: '2 histoires nouvelles', icon: 'check', tone: 'ok' },
              { at: il(72), title: 'Rien de nouveau', tone: 'muted' },
              { at: il(102), title: 'Hacker News n\'a pas répondu', text: 'Délai dépassé après 20 s ; le passage suivant a repris.', icon: 'alert', tone: 'warn' },
              { at: il(132), title: '7 histoires nouvelles, 2 pépites', icon: 'star' }] }] },
          ] };
        } },
    ],
    gestes: {
      recolter: () => 'Passage fait : 3 histoires nouvelles, aucune pépite.',
      garder(d) { const x = veille.histoires.find((y) => y.id === +d.id); if (x) x.garde = !x.garde; return x && x.garde ? 'Gardée pour plus tard.' : 'Elle n\'est plus gardée.'; },
      lu(d, on) { const x = veille.histoires.find((y) => y.id === +d.id); if (x) x.lu = on !== false; return ''; },
      vider() { veille.histoires.forEach((x) => { if (x.lu) x.garde = false; }); return 'Les histoires lues sont retirées.'; },
      suivre: (d) => `Sujet « ${d.nom} » suivi.`, regler: () => 'Sujet réglé.', suspendre: (d) => `« ${SUJETS[d.sujet][0]} » est en pause.`,
    },
  };

  /* ══ Budget du foyer ══ l'app de Léa, partagée en lecture : aucun geste n'est offert ══════════════════════════ */
  const appBudget = {
    id: 'budget', titre: 'Budget du foyer', description: 'Les enveloppes du mois et où part l\'argent commun.',
    icon: 'wallet', color: 'violet', projet: { id: 21, titre: 'Comptes communs' }, proprietaire: 'lea', niveau: 'lecture', peutAgir: false, maj: 'ce matin, 08:10',
    ecrans: [
      { key: 'mois', label: 'Ce mois', icon: 'chart-pie',
        actions: { saisir: { label: 'Saisir une dépense', icon: 'plus', fields: [{ key: 'montant', type: 'number', label: 'Montant', required: true, unit: '€' }] } },
        page() {
          return { ui: 1, subtitle: 'Novembre 2026', actions: [{ label: 'Saisir une dépense', icon: 'plus', style: 'primary', action: 'saisir', form: true }], blocks: [
            { type: 'stats', columns: 4, items: [
              { label: 'Dépensé', value: '2 184', unit: '€', icon: 'card', sub: 'sur 2 600 € prévus', progress: 0.84 },
              { label: 'Reste à vivre', value: '416', unit: '€', icon: 'wallet', tone: 'ok', delta: { text: '2 jours', dir: 'flat' } },
              { label: 'Épargné', value: '350', unit: '€', icon: 'trend-up', color: 'teal', delta: { text: '50 €', dir: 'up' } },
              { label: 'Dépassements', value: 1, icon: 'alert', tone: 'warn', sub: 'Sorties : + 38 €' }] },
            { type: 'grid', columns: 2, items: [
              { type: 'chart', kind: 'donut', title: 'Où part l\'argent', unit: '€', center_label: 'dépensés',
                series: [{ label: 'Logement', values: [980] }, { label: 'Courses', values: [412], color: 'green' }, { label: 'Transports', values: [236], color: 'blue' }, { label: 'Sorties', values: [238], color: 'orange' }, { label: 'Abonnements', values: [318], color: 'slate' }] },
              { type: 'chart', kind: 'bars', title: 'Six derniers mois', unit: '€', x: ['juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.'], mark: 5,
                series: [{ label: 'Dépensé', values: [2410, 2680, 2950, 2390, 2520, 2184] }, { label: 'Prévu', values: [2600, 2600, 2800, 2600, 2600, 2600], color: 'slate' }] }] },
            { type: 'section', title: 'Les enveloppes', items: [{ type: 'list', items: [
              ['Logement', 'home', 980, 980, 'violet'], ['Courses', 'cart', 412, 480, 'green'], ['Transports', 'car', 236, 300, 'blue'], ['Sorties', 'music', 238, 200, 'red'], ['Abonnements', 'repeat', 318, 340, 'slate']]
              .map(([n, i, d, p, c]) => ({ title: n, subtitle: `${d} € sur ${p} €`, lead: { icon: i, color: c }, meter: { ratio: d / p, color: d > p ? 'red' : c, text: `${Math.round(d / p * 100)} %` },
                badges: d > p ? [{ text: 'dépassée', tone: 'danger' }] : [] })) }] },
          ] };
        } },
      { key: 'annee', label: 'L\'année', icon: 'chart-line',
        page() {
          return { ui: 1, subtitle: '2026', blocks: [
            { type: 'chart', kind: 'line', height: 'lg', title: 'Dépenses et revenus', unit: '€', x: ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.'], zero: false,
              series: [{ label: 'Dépenses', values: [2450, 2380, 2520, 2610, 2440, 2410, 2680, 2950, 2390, 2520, 2184] }, { label: 'Revenus', values: [3100, 3100, 3100, 3250, 3250, 3250, 3250, 3250, 3400, 3400, 3400], color: 'teal' }] },
            { type: 'facts', columns: 3, items: [{ label: 'Dépensé en 2026', value: '27 534 €' }, { label: 'Épargné', value: '3 650 €' }, { label: 'Mois le plus cher', value: 'Août', hint: 'les vacances' }] },
          ] };
        } },
    ],
  };

  /* ══ Météo du jardin ══ en panne : son écran ne se rend plus, Mika la répare ═════════════════════════════════ */
  const appMeteo = {
    id: 'meteo', titre: 'Météo du jardin', description: 'La pluie, le gel et quand arroser, d\'après la station du jardin.',
    icon: 'cloud-rain', color: 'cyan', projet: { id: 18, titre: 'Jardin' }, proprietaire: 'toi', peutAgir: true, maj: 'il y a 3 h', etat: 'panne',
    panne: 'La station ne répond plus depuis 07:12. Mika l\'a vu : la réparer est devenu un objectif de son projet « Jardin ».',
    ecrans: [{ key: 'jour', label: 'Aujourd\'hui', icon: 'sun', page: () => null }],
  };

  /* ══ Vitrine du kit ══ tous les blocs et leurs options, avec le JSON qui les donne ═══════════════════════════ */
  const ex = (titre, texte, bloc, o) => Object.assign({ type: '_exemple', titre, texte, bloc }, o || {});
  const actionsVitrine = {
    saluer: { label: 'Dire bonjour', icon: 'smile' },
    inscrire: { label: 'S\'inscrire', icon: 'pen', submit: 'Envoyer', fields: [
      { key: 'nom', type: 'text', label: 'Nom', required: true, max_length: 60 }, { key: 'email', type: 'email', label: 'E-mail', placeholder: 'toi@exemple.fr' },
      { key: 'quand', type: 'date', label: 'Date' }, { key: 'places', type: 'int', label: 'Places', min: 1, max: 8, default: 2 },
      { key: 'poids', type: 'number', label: 'Poids du colis', unit: 'kg' }, { key: 'formule', type: 'select', label: 'Formule', choices: ['Midi', 'Soir', 'Journée'], default: 'Soir' },
      { key: 'ville', type: 'select', label: 'Ville', choices: ['Lille', 'Roubaix', 'Tourcoing', 'Lens', 'Arras', 'Douai'] }, { key: 'rappel', type: 'bool', label: 'Me le rappeler la veille', default: true },
      { key: 'invites', type: 'lines', label: 'Invités', wide: true }, { key: 'note', type: 'textarea', label: 'Remarque', wide: true, max_length: 300, description: '300 caractères au plus.' }] },
    ajouter: { label: 'Ajouter', icon: 'plus', submit: 'Ajouter', fields: [{ key: 'quoi', type: 'text', label: 'Une idée…', required: true }, { key: 'ou', type: 'select', label: 'Où', choices: ['Maison', 'Travail'], default: 'Maison' }] },
    effacer: { label: 'Tout effacer', icon: 'trash', danger: true, confirm: 'Effacer toutes les lignes ? C\'est définitif.', submit: 'Effacer' },
    cocher: { label: 'Cocher', fields: [{ key: 'id', type: 'int', label: 'Ligne' }] },
  };
  const listeDemo = [
    { title: 'Arroser les tomates', subtitle: 'tous les deux jours', lead: { icon: 'droplet', color: 'cyan' }, meta: 'demain', badges: [{ text: 'jardin', tone: 'ok' }] },
    { title: 'Appeler le garage', subtitle: 'contrôle technique avant le 12', lead: { emoji: '🚗' }, meta: 'lundi', badges: [{ text: 'urgent', tone: 'danger' }], actions: [{ label: 'Fait', icon: 'check', action: 'saluer' }] },
    { title: 'Claire Dubois', subtitle: 'a répondu au sondage', lead: { avatar: 'Claire Dubois' }, meter: { ratio: 0.72, text: '72 %' }, href: { screen: 'listes' } },
    { title: 'Ratatouille au four', subtitle: '50 min · pour 4', lead: { image: couv('#f2603c', '#f6c443', '🍆') }, href: { screen: 'listes' } },
  ];
  const appVitrine = {
    id: 'vitrine', titre: 'Vitrine du kit', description: 'Tous les blocs qu\'une app peut montrer, leurs options, et le JSON qui les donne. C\'est aussi l\'exemple livré avec la Forge.',
    icon: 'palette', color: 'indigo', projet: null, proprietaire: 'toi', peutAgir: true, maj: 'livrée avec la Forge',
    ecrans: [
      { key: 'page', label: 'Mise en page', icon: 'layout', actions: actionsVitrine,
        page() {
          return { ui: 1, subtitle: 'hero · section · grid · split · tabs · card · divider', blocks: [
            ex('hero', 'L\'en-tête d\'un écran : une icône, un surtitre, un titre, un texte, des boutons, et à droite des chiffres ou un anneau. Trois styles : band, cover (sur une image), plain.',
              { type: 'hero', icon: 'leaf', kicker: 'Potager', title: 'Douze plants à arroser cette semaine', text: 'Le gel est annoncé jeudi : pense au voile d\'hivernage.', color: 'green',
                actions: [{ label: 'Arroser', icon: 'droplet', style: 'primary', action: 'saluer' }, { label: 'Le calendrier', icon: 'calendar', href: { screen: 'chiffres' } }],
                stats: [{ value: '12', label: 'plants' }, { value: '3', label: 'récoltes' }], progress: { value: 7, max: 12, text: '7/12', label: 'arrosés' } }),
            ex('hero · cover', 'Sur une image : le texte passe en blanc, les boutons en verre.',
              { type: 'hero', style: 'cover', image: bandeau('#3b7dd8', '#6fd3c0', '⛰️'), kicker: 'Voyage', title: 'Trois jours dans le Vercors', text: 'Du 12 au 14 juin · 2 nuits en refuge · 41 km',
                actions: [{ label: 'L\'itinéraire', icon: 'map', href: { screen: 'page' } }], stats: [{ value: '41 km', label: 'à pied' }, { value: '2 100 m', label: 'de dénivelé' }] }),
            ex('grid', 'Des colonnes : un nombre fixe (columns, de 1 à 4) ou une largeur minimale (min : sm, md, lg) ; un bloc peut en prendre plusieurs (span). Elles se replient d\'elles-mêmes sur un téléphone.',
              { type: 'grid', columns: 3, items: [
                { type: 'card', title: 'outline', subtitle: 'le style par défaut', icon: 'layout', items: [{ type: 'text', text: 'Un filet, un fond blanc.' }] },
                { type: 'card', style: 'tint', title: 'tint', subtitle: 'teintée', icon: 'droplet', color: 'teal', items: [{ type: 'text', text: 'Le fond prend la couleur, en clair.' }] },
                { type: 'card', style: 'fill', title: 'fill', subtitle: 'pleine', icon: 'flame', color: 'orange', items: [{ type: 'text', text: 'Pour une seule carte qui doit se voir.' }] }] }),
            ex('card', 'Une carte : icône, titre, sous-titre, pastille, une image en couverture, des blocs dedans, des boutons en pied ; entière, elle peut être un lien.',
              { type: 'grid', columns: 3, items: [
                { type: 'card', image: couv('#f2603c', '#f6c443', '🍆'), title: 'Ratatouille au four', subtitle: '50 min · pour 4', badge: { text: 'Végétarien', tone: 'ok' }, href: { screen: 'listes' }, items: [] },
                { type: 'card', title: 'Semi de Lille', subtitle: 'dans 113 jours', icon: 'trophy', color: 'orange', items: [{ type: 'progress', value: 6, max: 12, label: 'Plan', text: 'semaine 6' }],
                  actions: [{ label: 'Le plan', href: { screen: 'chiffres' } }, { label: 'Noter', icon: 'plus', action: 'saluer' }] },
                { type: 'card', title: 'Abonnements', subtitle: '318 € par mois', icon: 'repeat', color: 'slate', badge: { text: '6' }, items: [
                  { type: 'facts', items: [{ label: 'Le plus cher', value: 'Internet · 39 €' }, { label: 'Prochain', value: 'Musique, le 2' }] }] }] }),
            ex('split', 'Un contenu et une colonne de côté (side_width : sm, md, lg ; side_first la met à gauche). Sur un téléphone, la colonne passe dessous.',
              { type: 'split', side_width: 'sm', main: [{ type: 'note', tone: 'muted', title: 'main', text: 'Le contenu principal prend toute la place qui reste.' }], side: [{ type: 'note', tone: 'accent', title: 'side', text: 'La colonne de côté.' }] }),
            ex('tabs', 'Des onglets dans l\'écran, sans aller-retour : deux styles, line et pills ; chacun peut porter une icône et un compte.',
              { type: 'tabs', style: 'pills', items: [
                { key: 'a', label: 'À faire', icon: 'circle', count: 3, items: [{ type: 'list', style: 'compact', items: [{ title: 'Tailler la haie', lead: { icon: 'leaf', color: 'green' } }, { title: 'Rentrer les géraniums', lead: { icon: 'home', color: 'orange' } }, { title: 'Commander les graines', lead: { icon: 'bag', color: 'blue' } }] }] },
                { key: 'b', label: 'Fait', icon: 'check-circle', count: 12, items: [{ type: 'empty', compact: true, icon: 'check-circle', title: 'Douze tâches faites ce mois-ci' }] }] }),
            ex('section', 'Un titre, une description, des boutons à droite ; collapsible la rend repliable.',
              { type: 'section', title: 'Récoltes', description: 'Ce que le potager a donné cet automne.', icon: 'basket', count: 3, collapsible: true, actions: [{ label: 'Ajouter', icon: 'plus', action: 'ajouter', form: true }],
                items: [{ type: 'stats', style: 'inline', items: [{ label: 'Tomates', value: '14 kg' }, { label: 'Courgettes', value: '9 kg' }, { label: 'Potimarrons', value: '6' }] }] }),
            ex('divider', 'Un filet, avec ou sans mot.', { type: 'divider', label: 'la suite' }),
          ] };
        } },
      { key: 'listes', label: 'Listes et tableaux', icon: 'list', actions: actionsVitrine,
        page() {
          return { ui: 1, subtitle: 'list · table · timeline · tags · facts · empty', blocks: [
            ex('list · rows', 'Une ligne : en tête une icône, un émoji, un avatar, une image ou un rang ; un titre, un sous-titre, des pastilles ; à droite une jauge, un mot, des boutons. Elle peut être un lien.',
              { type: 'list', items: listeDemo }),
            ex('list · check', 'Une case à cocher est une action : cochée, elle part chez l\'app (ici « cocher », avec l\'identifiant de la ligne).',
              { type: 'list', items: [{ title: 'Tomates', subtitle: '1 kg', check: { action: 'cocher', args: { id: 1 }, on: false }, badges: [{ text: 'bio', tone: 'ok' }] }, { title: 'Aubergines', subtitle: '2', check: { action: 'cocher', args: { id: 2 }, on: true } }, { title: 'Basilic', subtitle: '1 pot', check: { action: 'cocher', args: { id: 3 }, on: true }, meta: 'ajouté par Léa' }] }),
            ex('list · cards', 'Les mêmes lignes en cartes (min : sm, md, lg) ; une image en tête devient la couverture.',
              { type: 'list', style: 'cards', min: 'md', items: listeDemo.map((x, i) => Object.assign({}, x, { text: ['Le matin, au pied, sans mouiller les feuilles.', 'Demander aussi un devis pour les pneus.', 'Elle vient avec deux personnes.', 'Tomates, courgettes, aubergines, herbes.'][i] })) }),
            ex('list · compact', 'Serrée, pour une colonne de côté.', { type: 'list', style: 'compact', items: listeDemo.slice(0, 3).map((x) => ({ title: x.title, lead: x.lead, meta: x.meta })) }),
            ex('table', 'Des colonnes (alignées à droite avec align: num) et des lignes ; une cellule est un texte, un nombre, ou un objet : badge, meter, when, link, icon, avatar. Avec sa pagination.',
              { type: 'table', columns: ['Plant', 'État', { key: 'eau', label: 'Arrosage', align: 'num' }, 'Santé', 'Vu', 'Par'],
                rows: [['Tomates cerises', { kind: 'badge', text: 'en fleurs', tone: 'ok' }, '2 j', { kind: 'meter', ratio: 0.9, tone: 'ok' }, { kind: 'when', at: il(180) }, { kind: 'avatar', text: 'Adrien Moreau' }],
                  ['Courgettes', { kind: 'badge', text: 'à récolter', tone: 'amber' }, '1 j', { kind: 'meter', ratio: 0.7 }, { kind: 'when', at: il(1500) }, { kind: 'avatar', text: 'Léa Moreau' }],
                  { cells: ['Basilic', { kind: 'badge', text: 'a soif', tone: 'danger' }, '0 j', { kind: 'meter', ratio: 0.25, tone: 'danger' }, { kind: 'when', at: il(4400) }, { kind: 'icon', icon: 'sparkle', text: 'Mika', tone: 'muted' }], tone: 'danger' }],
                pagination: { page: 2, total: 23, per_page: 3 } }),
            { type: 'grid', columns: 2, items: [
              ex('timeline', 'Des événements datés, du plus récent au plus ancien ; une icône et un ton par événement.',
                { type: 'timeline', items: [{ at: il(20), title: 'Arrosage fait', text: '12 litres, au goutte-à-goutte.', icon: 'droplet', tone: 'info' }, { at: il(300), title: 'Gel annoncé jeudi', icon: 'alert', tone: 'warn' }, { at: il(1500), title: 'Récolte : 2 kg de tomates', icon: 'check', tone: 'ok' }, { at: il(3000), title: 'Semis de mâche' }] }),
              ex('facts', 'Des paires libellé · valeur, sur une à trois colonnes.',
                { type: 'facts', title: 'La parcelle', items: [{ label: 'Surface', value: '24 m²', icon: 'layout' }, { label: 'Exposition', value: 'Sud-est', icon: 'sun' }, { label: 'Dernier arrosage', value: { kind: 'when', at: il(20) }, icon: 'droplet' }, { label: 'Santé', value: { kind: 'badge', text: 'bonne', tone: 'ok' } }, { label: 'Fiche', value: { kind: 'link', text: 'jardiner-malin.fr', url: 'https://example.org/' } }] })] },
            ex('tags', 'Des puces : un ton ou une couleur, une icône, un compte ; chacune peut être un lien (un filtre vers le même écran).',
              { type: 'tags', title: 'Sujets', items: [{ text: 'Tout', on: true }, { text: 'Potager', icon: 'leaf', color: 'green', count: 12 }, { text: 'Verger', color: 'orange', count: 4 }, { text: 'Serre', color: 'cyan', count: 7 }, { text: 'À faire', tone: 'danger', count: 3 }, { text: 'Archivés' }] }),
            ex('empty', 'Quand il n\'y a rien : une icône, un titre, un texte, un geste.',
              { type: 'empty', icon: 'leaf', title: 'Aucune récolte encore', text: 'Note ta première récolte, ou demande à Mika de relever celles que tu lui racontes.', action: { label: 'Noter une récolte', icon: 'plus', style: 'primary', action: 'ajouter', form: true } }),
          ] };
        } },
      { key: 'chiffres', label: 'Chiffres et courbes', icon: 'chart-bar',
        page() {
          const mois = ['juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.'];
          return { ui: 1, subtitle: 'stats · chart · progress · calendar', blocks: [
            ex('stats', 'Des tuiles : une icône, un libellé, une valeur et son unité, une variation, une ligne de plus, une petite courbe ou une barre. Chacune peut avoir sa couleur.',
              { type: 'stats', items: [
                { label: 'Récoltes', value: '31', unit: 'kg', icon: 'basket', delta: { text: '18 %', dir: 'up' }, spark: [2, 4, 3, 6, 5, 8, 7, 9] },
                { label: 'Eau', value: '412', unit: 'L', icon: 'droplet', color: 'cyan', delta: { text: '9 %', dir: 'down', tone: 'ok' }, sub: 'ce mois' },
                { label: 'Plants', value: 24, icon: 'leaf', color: 'green', progress: 0.75 },
                { label: 'Alertes', value: 2, icon: 'alert', tone: 'warn', sub: 'gel jeudi, basilic à sec' }] }),
            ex('stats · inline', 'La même chose sur une ligne, sans tuiles.',
              { type: 'stats', style: 'inline', items: [{ label: 'Semis', value: 14 }, { label: 'Levés', value: 11, tone: 'ok' }, { label: 'Perdus', value: 3, tone: 'danger' }, { label: 'Taux de levée', value: '79 %' }] }),
            { type: 'grid', columns: 2, items: [
              ex('chart · line', 'Une à six séries sur les mêmes abscisses (x) ; kind: area remplit sous la courbe ; dash trace une série en pointillé (une prévision, un objectif).',
                { type: 'chart', kind: 'line', title: 'Température', unit: '°C', x: mois, series: [{ label: 'Maximale', values: [24, 28, 29, 23, 17, 11], color: 'orange' }, { label: 'Minimale', values: [13, 16, 17, 12, 8, 3], color: 'blue' }, { label: 'Normale', values: [19, 22, 22, 18, 13, 8], color: 'slate', dash: true }] }),
              ex('chart · area', '', { type: 'chart', kind: 'area', title: 'Récoltes cumulées', unit: 'kg', x: mois, series: [{ label: 'Potager', values: [1, 5, 13, 22, 28, 31] }] }),
              ex('chart · bars', 'Des barres côte à côte ; mark distingue une colonne.',
                { type: 'chart', kind: 'bars', title: 'Pluie', unit: 'mm', x: mois, mark: 5, series: [{ label: '2026', values: [42, 18, 25, 61, 88, 74], color: 'cyan' }, { label: '2025', values: [55, 30, 12, 48, 70, 92], color: 'slate' }] }),
              ex('chart · stack', 'Les séries s\'empilent.',
                { type: 'chart', kind: 'stack', title: 'Récoltes par famille', unit: 'kg', x: mois, series: [{ label: 'Fruits', values: [0, 2, 5, 4, 2, 0], color: 'red' }, { label: 'Légumes', values: [1, 2, 3, 5, 4, 3], color: 'green' }] }),
              ex('chart · donut', 'Des parts : une valeur par série, un mot au centre.',
                { type: 'chart', kind: 'donut', title: 'La parcelle', unit: 'm²', center_label: 'cultivés', series: [{ label: 'Légumes', values: [11], color: 'green' }, { label: 'Aromatiques', values: [3], color: 'teal' }, { label: 'Fleurs', values: [4], color: 'fuchsia' }, { label: 'Allées', values: [6], color: 'slate' }] }),
              ex('calendar', 'Un mois : chaque jour a un niveau (0 à 4), un mot, un lien. Pour une habitude, une présence, un relevé.',
                { type: 'calendar', month: '2026-11', today: '2026-11-28', days: NOV, legend: ['peu', 'beaucoup'], color: 'green' })] },
            ex('progress', 'Une avancée : en barre, en anneau (ring) ou en étapes (steps).',
              { type: 'grid', columns: 3, items: [
                { type: 'card', items: [{ type: 'progress', value: 86, max: 120, label: 'Budget graines', text: '86 € sur 120 €', hint: 'Il reste 34 €.' }] },
                { type: 'card', items: [{ type: 'progress', style: 'ring', value: 7, max: 12, text: '7/12', label: 'Plants arrosés', hint: 'Les cinq autres ce soir.', color: 'cyan' }] },
                { type: 'card', items: [{ type: 'progress', style: 'steps', value: 3, max: 5, label: 'Du semis à la récolte', text: 'étape 3 sur 5', color: 'green' }] }] }),
          ] };
        } },
      { key: 'textes', label: 'Textes et images', icon: 'type',
        page() {
          return { ui: 1, subtitle: 'text · note · image · gallery', blocks: [
            { type: 'grid', columns: 2, items: [
              ex('text', 'Cinq styles : title, lead, body, caption, quote. Le texte accepte un Markdown réduit : **gras**, *italique*, `code`, [lien](https://…), listes à tirets.',
                { type: 'card', items: [{ type: 'text', style: 'title', text: 'Le potager en novembre', icon: 'leaf' }, { type: 'text', style: 'lead', text: 'Le mois où l\'on prépare plus qu\'on ne récolte.' },
                  { type: 'text', text: 'Il reste à **pailler** les fraisiers, à rentrer les *géraniums* et à semer la mâche :\n- avant le premier gel ;\n- sur un sol encore tiède.\nLe détail est sur [jardiner-malin.fr](https://example.org/).' },
                  { type: 'text', style: 'quote', text: 'À la Sainte-Catherine, tout bois prend racine.' }, { type: 'text', style: 'caption', text: 'Relevé par Mika le 25 novembre.' }] }),
              ex('note', 'Un encadré : six tons (info, ok, warn, danger, accent, muted), un titre, une icône, des boutons.',
                { type: 'card', items: [{ type: 'note', tone: 'info', title: 'À savoir', text: 'L\'arrosage automatique reprend au printemps.' }, { type: 'note', tone: 'ok', text: 'Tout est à jour.' },
                  { type: 'note', tone: 'warn', title: 'Gel annoncé jeudi', text: 'Jusqu\'à −3 °C dans la nuit.', actions: [{ label: 'Voir', href: { screen: 'chiffres' } }] },
                  { type: 'note', tone: 'danger', title: 'La station ne répond plus', text: 'Dernier relevé à 07:12.' }, { type: 'note', tone: 'accent', icon: 'sparkle', text: 'Une idée : pailler les fraisiers ce week-end.' }] })] },
            ex('gallery', 'Des images en grille (columns ou min ; ratio : wide, square, portrait), chacune avec un titre, un sous-titre, une pastille, un lien. Une app donne une adresse http(s) : c\'est le serveur qui va chercher l\'image, jamais le client.',
              { type: 'gallery', min: 'sm', ratio: 'square', items: [
                { src: couv('#f2603c', '#f6c443', '🍅'), title: 'Tomates cerises', subtitle: 'récoltées le 12', badge: { text: 'nouveau' }, href: { screen: 'textes' } }, { src: couv('#6fbf8f', '#d7e37c', '🥒'), title: 'Courgettes', subtitle: '9 kg cet été' },
                { src: couv('#f7d64a', '#f4a259', '🌻'), title: 'Tournesols', subtitle: 'en graines' }, { src: couv('#b56ad8', '#f2a6c8', '🍇'), title: 'La treille', subtitle: 'première grappe' },
                { src: couv('#f39a4d', '#f6d365', '🎃'), title: 'Potimarrons', subtitle: 'six cette année' }, { src: couv('#7cc36e', '#bfe3a0', '🌿'), title: 'Basilic', subtitle: 'à rentrer' }] }),
            ex('image', 'Une image seule, avec sa légende (ratio : wide, square, portrait, banner).',
              { type: 'image', src: bandeau('#3b7dd8', '#6fd3c0', '🌧️'), ratio: 'banner', alt: 'Le jardin sous la pluie', caption: 'Le jardin, vu de la station, le 27 novembre.' }),
          ] };
        } },
      { key: 'gestes', label: 'Boutons et formulaires', icon: 'cursor', actions: actionsVitrine,
        page() {
          return { ui: 1, subtitle: 'buttons · form · liens', actions: [{ label: 'S\'inscrire', icon: 'pen', style: 'primary', action: 'inscrire', form: true }], blocks: [
            ex('buttons', 'Quatre styles : primary (l\'indigo du client : ce que tu fais), soft (la couleur de l\'app), plain, danger ; deux tailles ; une icône seule. Un bouton est un lien, ou une action déclarée au manifeste.',
              { type: 'buttons', items: [{ label: 'Enregistrer', icon: 'check', style: 'primary', action: 'saluer' }, { label: 'Ajouter', icon: 'plus', action: 'ajouter', form: true }, { label: 'Annuler', style: 'plain', action: 'saluer' },
                { label: 'Tout effacer', icon: 'trash', action: 'effacer', form: true }, { label: 'Petit', size: 'sm', action: 'saluer' }, { icon: 'refresh', hint: 'Actualiser', style: 'plain', action: 'saluer' }] }),
            ex('liens', 'Trois destinations : un autre écran de l\'app (avec ses paramètres), une adresse du dehors (ouverte à part), ou le chat, dont le champ est prérempli sans rien envoyer.',
              { type: 'buttons', items: [{ label: 'Vers « Chiffres et courbes »', icon: 'chart-bar', href: { screen: 'chiffres' } }, { label: 'Ouvrir le site', icon: 'globe', style: 'plain', href: { url: 'https://example.org/' } },
                { label: 'En parler à Mika', icon: 'sparkle', style: 'plain', href: { chat: 'Dans l\'app Vitrine, j\'aimerais…' } }] }),
            ex('form · inline', 'Une action en une ligne : pour ajouter vite.', { type: 'form', action: 'ajouter', layout: 'inline' }),
            { type: 'grid', columns: 2, items: [
              ex('form', 'Le formulaire d\'une action, posé dans l\'écran. Ses champs sont ceux du manifeste : text, textarea, int, number (avec une unité), bool, select (en boutons jusqu\'à quatre choix, en liste au-delà), email, url, date, lines. Le serveur les vérifie avant d\'appeler l\'app.',
                { type: 'form', action: 'inscrire', title: 'S\'inscrire au repas' }),
              ex('form · danger', 'Une action dangereuse demande une confirmation avant de partir.', { type: 'form', action: 'effacer', title: 'Tout effacer' })] },
          ] };
        } },
      { key: 'couleurs', label: 'Couleurs et icônes', icon: 'palette',
        page() {
          const C = window.MikaKit.COULEURS, I = window.MIKA_KIT_ICONES;
          return { ui: 1, subtitle: `12 couleurs · 6 tons · ${I.toutes.length} icônes`, blocks: [
            ex('Les douze couleurs', 'Une app en choisit une pour elle (« color », au manifeste) ; un bloc peut en prendre une autre. Le rose de Mika n\'en fait pas partie : il reste à ce qu\'elle fait.',
              { type: 'grid', min: 'sm', items: C.map((c) => ({ type: 'card', style: 'tint', color: c, title: c, icon: 'palette', items: [{ type: 'progress', value: 62, max: 100, label: 'soft · plein', text: ' ' }, { type: 'buttons', items: [{ label: 'Bouton', size: 'sm', href: { screen: 'couleurs' } }] }] })) }, { sansJson: true }),
            ex('Les six tons', 'Pour dire un état, pas pour décorer : ils valent partout où un bloc prend une couleur.',
              { type: 'tags', items: [{ text: 'accent · la couleur de l\'app', tone: 'accent' }, { text: 'info', tone: 'info' }, { text: 'ok', tone: 'ok' }, { text: 'warn', tone: 'warn' }, { text: 'danger', tone: 'danger' }, { text: 'muted', tone: 'muted' }] }),
            ex('Les icônes', 'Un jeu fermé : une app nomme une icône, elle n\'en dessine pas. Les mêmes sur le web et dans l\'app Android.',
              { type: '_icones' }, { sansJson: true }),
          ] };
        } },
    ],
    gestes: { saluer: () => 'Bonjour ! (l\'app a répondu)', inscrire: (d) => `${d.nom} est inscrit pour ${d.places} place${d.places > 1 ? 's' : ''}.`, ajouter: (d) => `« ${d.quoi} » ajouté.`, effacer: () => 'Tout est effacé.', cocher: () => '' },
  };

  window.MIKA_APPS = {
    apps: [appCourses, appCourse, appVeille, appMeteo, appBudget, appVitrine],
    personnes: { toi: 'Adrien', lea: 'Léa', julien: 'Julien' },
    couv, bandeau,
  };
})();
