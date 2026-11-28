/* Apps (proposé le 2026-11-28, pas encore validé) — une app volontairement lourde, pour les cas limites.

   « Rando Cassel » gère une association de randonnée : huit écrans dans sa navigation (le plus long s'appelle
   « Réglages de l'association »), trois écrans de détail dont un qu'on atteint par deux chemins (la fiche d'un adhérent,
   depuis la liste ou depuis les inscrits d'une sortie), six filtres sur un écran, quatre gestes dans une barre de titre,
   un formulaire de quinze champs en quatre groupes, des onglets dans un écran à onglets, une table de huit colonnes,
   des lignes à trois gestes, une action dangereuse qui demande pourquoi. Tout est inventé ; lue par les deux maquettes.

   Ce qu'elle a fait apprendre au kit : sur un téléphone, les gestes d'une ligne passent sous un menu, une table large
   devient une fiche par ligne, les filtres deviennent des puces ; un écran de détail nomme son parent (« parent »). */
(function () {
  const DA = window.MIKA_APPS, { couv, bandeau } = DA;
  const T0 = new Date(2026, 10, 28, 10, 24).getTime(), J = 1440;
  const il = (min) => T0 - min * 60000;
  const jour = (min) => new Date(il(min)).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });

  const NIVEAUX = ['Facile', 'Moyen', 'Sportif'], TON_NIV = { Facile: 'ok', Moyen: 'amber', Sportif: 'red' };
  const VILLES = ['Lille', 'Cassel', 'Hazebrouck', 'Dunkerque', 'Armentières', 'Bailleul'];
  const MOIS = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'];
  const NOMS = ['Julien Roux', 'Claire Dubois', 'Léa Moreau', 'Marc Delmas', 'Sophie Laurent', 'Karim Haddad', 'Nadia Benali', 'Thomas Petit', 'Inès Garcia', 'Paul Lambert',
    'Camille Faure', 'Hugo Marchand', 'Élise Fontaine', 'Antoine Girard', 'Manon Chevalier', 'Louis Perrin', 'Jeanne Robin', 'Victor Masson', 'Agathe Colin', 'Rémi Barbier',
    'Zoé Lemaire', 'Bastien Noël', 'Lucie Royer', 'Olivier Brun'];
  const M = NOMS.map((nom, i) => ({ id: i + 1, nom, ville: VILLES[i % 6], niveau: NIVEAUX[i % 3], cotis: i % 7 === 3 ? 'en retard' : i % 11 === 5 ? 'exempté' : 'à jour',
    sorties: 3 + (i * 7) % 17, depuis: 2015 + (i * 5) % 11, derniere: (2 + (i * 3) % 40) * J, tel: `06 ${String(12 + i * 7 % 80).padStart(2, '0')} ${String(30 + i * 3 % 60).padStart(2, '0')} 18 ${String(10 + i * 11 % 85).padStart(2, '0')}` }));
  const TON_COTIS = { 'à jour': 'ok', 'en retard': 'danger', 'exempté': 'muted' };
  const S = [
    { id: 'monts', t: 'La boucle des Monts de Flandre', date: 'dimanche 29 novembre', court: 'dim. 29 nov.', lieu: 'Cassel', km: 18, d: 420, niv: 'Moyen', places: 20, inscrits: 14, statut: 'Ouverte', orga: 'Julien Roux', img: ['#4f8f5b', '#c9b458', '⛰️'],
      texte: 'Départ à **8 h 30** de la Grand-Place de Cassel. On monte au mont des Récollets, on redescend par Boeschepe, on revient par le mont des Cats.\n- prévoir **2 litres d\'eau** et un coupe-vent ;\n- le pique-nique se prend au sommet, vers 12 h 30\u202f;\n- retour aux voitures vers 16 h.' },
    { id: 'cap', t: 'Le cap Blanc-Nez par la plage', date: 'dimanche 6 décembre', court: 'dim. 6 déc.', lieu: 'Escalles', km: 14, d: 260, niv: 'Facile', places: 25, inscrits: 25, statut: 'Complète', orga: 'Claire Dubois', img: ['#3b7dd8', '#bfe3ee', '🌊'] },
    { id: 'noel', t: 'Marche de Noël aux flambeaux', date: 'samedi 19 décembre', court: 'sam. 19 déc.', lieu: 'Bailleul', km: 8, d: 90, niv: 'Facile', places: 40, inscrits: 22, statut: 'Ouverte', orga: 'Nadia Benali', img: ['#b0413e', '#f2c14e', '🕯️'] },
    { id: 'ardennes', t: 'Deux jours dans les Ardennes', date: '9 et 10 janvier', court: '9–10 janv.', lieu: 'Monthermé', km: 42, d: 1350, niv: 'Sportif', places: 12, inscrits: 9, statut: 'Ouverte', orga: 'Julien Roux', img: ['#2f5d50', '#8fb996', '🌲'] },
    { id: 'terrils', t: 'Les terrils jumeaux de Loos', date: 'dimanche 24 janvier', court: 'dim. 24 janv.', lieu: 'Loos-en-Gohelle', km: 12, d: 310, niv: 'Moyen', places: 20, inscrits: 3, statut: 'Ouverte', orga: 'Thomas Petit', img: ['#5b677a', '#c9a66b', '🏔️'] },
  ];
  const PASSEES = [['Les marais de l\'Audomarois', 'Saint-Omer', 16, 'Facile', 19, 15 * J], ['La forêt de Mormal', 'Locquignol', 22, 'Moyen', 12, 29 * J], ['Les dunes de Flandre', 'Zuydcoote', 15, 'Facile', 24, 43 * J],
    ['Le circuit des moulins', 'Steenvoorde', 19, 'Moyen', 16, 57 * J], ['Les caps et marais d\'Opale', 'Wissant', 26, 'Sportif', 8, 71 * J], ['La vallée de la Course', 'Montcavrel', 17, 'Moyen', 14, 85 * J]];
  const sortie = (id) => S.find((x) => x.id === id) || S[0];
  const TON_STATUT = { Ouverte: 'ok', 'Complète': 'amber', 'Annulée': 'danger', 'Passée': 'muted' };
  const imgCarte = (x) => couv(x.img[0], x.img[1], x.img[2]), imgLarge = (x) => bandeau(x.img[0], x.img[1], x.img[2]);

  /* Les actions partagées entre les écrans des sorties. */
  const inscrire = { label: 'S\'inscrire à la sortie', icon: 'check', submit: 'M\'inscrire', fields: [
    { key: 'id', type: 'select', label: 'Sortie', required: true, choices: S.map((x) => [x.id, x.t]) },
    { key: 'voiture', type: 'select', label: 'Covoiturage', choices: ['Je conduis', 'Je cherche une place', 'Par mes moyens'], default: 'Je cherche une place' },
    { key: 'invites', type: 'int', label: 'Invités', min: 0, max: 3, default: 0, description: 'Trois au plus ; ils paient 3 € d\'assurance.' },
    { key: 'note', type: 'textarea', label: 'Un mot pour l\'organisateur', wide: true, max_length: 300 }] };
  const proposer = { label: 'Proposer une sortie', icon: 'plus', submit: 'Proposer', description: 'Elle paraît dans le calendrier dès qu\'un membre du bureau l\'a relue.', fields: [
    { key: 'titre', type: 'text', label: 'Nom de la sortie', required: true, max_length: 80, wide: true, group: 'La sortie' },
    { key: 'date', type: 'date', label: 'Jour', required: true, group: 'La sortie' }, { key: 'heure', type: 'text', label: 'Heure du départ', placeholder: '8 h 30', group: 'La sortie' },
    { key: 'lieu', type: 'text', label: 'Lieu du rendez-vous', required: true, group: 'La sortie' }, { key: 'niveau', type: 'select', label: 'Niveau', choices: NIVEAUX, default: 'Moyen', group: 'La sortie' },
    { key: 'km', type: 'number', label: 'Distance', unit: 'km', min: 1, max: 80, group: 'Le parcours' }, { key: 'd', type: 'int', label: 'Dénivelé', unit: 'm', min: 0, max: 4000, group: 'Le parcours' },
    { key: 'duree', type: 'text', label: 'Durée prévue', placeholder: '5 h', group: 'Le parcours' }, { key: 'trace', type: 'url', label: 'Lien vers la trace', placeholder: 'https://…', group: 'Le parcours' },
    { key: 'places', type: 'int', label: 'Places', min: 2, max: 60, default: 20, group: 'Les inscriptions' },
    { key: 'ouverte', type: 'select', label: 'Ouverte à', choices: ['Adhérents', 'Adhérents et invités', 'Tout le monde'], default: 'Adhérents et invités', group: 'Les inscriptions' },
    { key: 'limite', type: 'date', label: 'Inscriptions jusqu\'au', group: 'Les inscriptions' }, { key: 'covoit', type: 'bool', label: 'Proposer le covoiturage', default: true, group: 'Les inscriptions' },
    { key: 'materiel', type: 'lines', label: 'À emporter', wide: true, group: 'Pour ceux qui viennent' }, { key: 'texte', type: 'textarea', label: 'Description', wide: true, max_length: 2000, group: 'Pour ceux qui viennent' }] };
  const annuler = { label: 'Annuler la sortie', icon: 'x-circle', danger: true, confirm: 'Annuler la sortie et prévenir tous les inscrits ?', submit: 'Annuler la sortie', fields: [
    { key: 'motif', type: 'textarea', label: 'Pourquoi', required: true, wide: true, description: 'Ce mot part dans le message aux inscrits.' }] };

  const ligneSortie = (x) => ({ title: x.t, subtitle: `${x.court} · ${x.lieu} · ${x.km} km · ${x.d} m`, lead: { image: imgCarte(x) }, href: { screen: 'sortie', params: { id: x.id } },
    badges: [{ text: x.niv, tone: TON_NIV[x.niv] }, { text: x.statut, tone: TON_STATUT[x.statut] }], meter: { ratio: x.inscrits / x.places, text: `${x.inscrits}/${x.places}`, tone: x.inscrits >= x.places ? 'amber' : '' } });

  const app = {
    id: 'rando', titre: 'Rando Cassel', description: 'L\'association de randonnée : les sorties, les adhérents, les cotisations, le matériel, le covoiturage et les comptes rendus.',
    icon: 'mountain', color: 'teal', nav: 'menu', projet: { id: 27, titre: 'Association Rando Cassel' }, proprietaire: 'toi', partages: ['julien'], peutAgir: true, maj: 'il y a 4 min',
    ecrans: [
      /* ── 1. Accueil ── */
      { key: 'accueil', label: 'Accueil', icon: 'home', group: 'Le club', actions: { inscrire, relancer: { label: 'Relancer les cotisations en retard', icon: 'megaphone', confirm: 'Envoyer un rappel aux 3 adhérents en retard ?', submit: 'Relancer' },
        fait: { label: 'Cocher une tâche', fields: [{ key: 'id', type: 'int', label: 'Tâche' }] } },
        page() {
          const x = S[0];
          return { ui: 1, subtitle: 'saison 2026–2027', actions: [{ label: 'S\'inscrire', icon: 'check', style: 'primary', action: 'inscrire', form: true, args: { id: x.id } }], blocks: [
            { type: 'note', tone: 'warn', title: '3 cotisations en retard', text: 'La relance part d\'elle-même lundi matin ; tu peux l\'envoyer tout de suite.',
              actions: [{ label: 'Les voir', href: { screen: 'cotisations' } }, { label: 'Relancer', icon: 'megaphone', action: 'relancer', form: true }] },
            { type: 'hero', style: 'cover', image: imgLarge(x), kicker: `Prochaine sortie · ${x.date}`, title: x.t, text: `Départ 8 h 30, Grand-Place de ${x.lieu} · ${x.km} km · ${x.d} m de dénivelé`,
              stats: [{ value: `${x.inscrits}/${x.places}`, label: 'inscrits' }, { value: '4', label: 'voitures' }, { value: x.niv, label: 'niveau' }],
              actions: [{ label: 'M\'inscrire', icon: 'check', style: 'primary', action: 'inscrire', form: true, args: { id: x.id } }, { label: 'Le détail', icon: 'arrow-right', href: { screen: 'sortie', params: { id: x.id } } },
                { label: 'Covoiturage', icon: 'car', href: { screen: 'covoiturage' } }] },
            { type: 'stats', columns: 6, items: [
              { label: 'Adhérents', value: 86, icon: 'users', delta: { text: '4', dir: 'up' }, href: { screen: 'adherents' } }, { label: 'Sorties cette saison', value: 23, icon: 'mountain', color: 'green' },
              { label: 'Kilomètres', value: '412', unit: 'km', icon: 'footprints', color: 'orange', spark: [12, 30, 48, 70, 96, 130, 180, 240, 300, 360, 412] },
              { label: 'Participation', value: '13,4', icon: 'chart-bar', color: 'blue', sub: 'par sortie, en moyenne' },
              { label: 'Cotisations', value: '82', unit: '%', icon: 'euro', color: 'violet', progress: 0.82, href: { screen: 'cotisations' } }, { label: 'Matériel prêté', value: 7, icon: 'package', color: 'slate', sub: 'sur 31 pièces' }] },
            { type: 'grid', columns: 3, items: [
              { type: 'chart', span: 2, kind: 'bars', title: 'Participation aux dix dernières sorties', x: ['sept.', '', 'oct.', '', '', 'nov.', '', '', '', ''], mark: 9,
                series: [{ label: 'Inscrits', values: [14, 8, 16, 24, 12, 19, 11, 17, 22, 14] }, { label: 'Places', values: [20, 12, 20, 25, 20, 25, 12, 20, 25, 20], color: 'slate' }] },
              { type: 'calendar', title: 'Décembre 2026', month: '2026-12', legend: ['libre', 'complet'], days: { '2026-12-06': { level: 4, label: 'cap', href: { screen: 'sortie', params: { id: 'cap' } } }, '2026-12-13': { level: 1, label: 'bureau' },
                '2026-12-19': { level: 3, label: 'Noël', href: { screen: 'sortie', params: { id: 'noel' } } }, '2026-12-27': { level: 2, label: 'libre' } } }] },
            { type: 'split', side_width: 'lg',
              main: [{ type: 'section', title: 'Les prochaines sorties', count: S.length, actions: [{ label: 'Toutes', icon: 'arrow-right', style: 'plain', href: { screen: 'sorties' } }], items: [{ type: 'list', items: S.slice(0, 4).map(ligneSortie) }] }],
              side: [{ type: 'card', title: 'À faire au bureau', icon: 'list-check', badge: { text: '3', tone: 'accent' }, items: [{ type: 'list', style: 'compact', items: [
                  ['Relire la sortie des terrils', false], ['Renouveler l\'assurance', false], ['Commander 10 gilets', false], ['Réserver le refuge des Ardennes', true]].map(([t, on], i) => ({ title: t, check: { action: 'fait', args: { id: i }, on } })) }] },
                { type: 'section', title: 'Derniers mouvements', items: [{ type: 'timeline', items: [
                  { at: il(4), title: 'Zoé Lemaire s\'est inscrite', text: 'La boucle des Monts de Flandre · cherche une place en voiture', icon: 'check', tone: 'ok' },
                  { at: il(95), title: 'Paul Lambert a payé sa cotisation', text: '35 € par virement', icon: 'euro' },
                  { at: il(300), title: 'Deux bâtons rendus', text: 'par Hugo Marchand', icon: 'package', tone: 'muted' },
                  { at: il(1500), title: 'Le cap Blanc-Nez est complet', icon: 'alert', tone: 'warn' }] }] }] },
          ] };
        } },

      /* ── 2. Sorties : six filtres, quatre gestes, des onglets dans l'écran ── */
      { key: 'sorties', label: 'Sorties', icon: 'mountain', group: 'Le club',
        params: [{ key: 'q', label: 'Chercher une sortie ou un lieu', kind: 'search' }, { key: 'niveau', label: 'Niveau', kind: 'select', choices: NIVEAUX },
          { key: 'mois', label: 'Mois', kind: 'select', choices: MOIS }, { key: 'statut', label: 'État', kind: 'select', choices: ['Ouverte', 'Complète', 'Annulée'] },
          { key: 'places', label: 'Avec des places', kind: 'bool' }, { key: 'km', label: 'km au plus', kind: 'int' }],
        actions: { inscrire, proposer, annuler,
          importer: { label: 'Importer un calendrier', icon: 'upload', submit: 'Importer', fields: [{ key: 'lignes', type: 'lines', label: 'Une sortie par ligne', required: true, wide: true, description: 'date ; nom ; lieu ; distance' }] },
          archiver: { label: 'Archiver les sorties passées', icon: 'archive', danger: true, confirm: 'Archiver les 18 sorties passées de la saison ?', submit: 'Archiver' } },
        page(a, p) {
          const q = (p.q || '').toLowerCase();
          const l = S.filter((x) => (!p.niveau || x.niv === p.niveau) && (!p.statut || x.statut === p.statut) && (!p.places || x.inscrits < x.places) && (!p.km || x.km <= +p.km)
            && (!p.mois || x.date.includes(p.mois.toLowerCase())) && (!q || (x.t + x.lieu).toLowerCase().includes(q)));
          return { ui: 1, subtitle: `${l.length} à venir · 18 passées`,
            actions: [{ label: 'Proposer une sortie', icon: 'plus', style: 'primary', action: 'proposer', form: true }, { label: 'Importer', icon: 'upload', action: 'importer', form: true },
              { label: 'Le calendrier public', icon: 'calendar', href: { url: 'https://example.org/rando-cassel' } }, { label: 'Archiver les passées', icon: 'archive', action: 'archiver', form: true }],
            blocks: [{ type: 'tabs', items: [
              { key: 'venir', label: 'À venir', icon: 'calendar', count: l.length, items: [l.length ? { type: 'list', style: 'cards', min: 'lg', items: l.map((x) => Object.assign(ligneSortie(x), {
                  text: `Organisée par ${x.orga}. ${x.places - x.inscrits > 0 ? `Il reste ${x.places - x.inscrits} places.` : 'Complète : une liste d\'attente est ouverte.'}`,
                  actions: [{ label: x.inscrits < x.places ? 'S\'inscrire' : 'Liste d\'attente', icon: 'check', action: 'inscrire', form: true, args: { id: x.id } },
                    { icon: 'car', hint: 'Covoiturage', style: 'plain', href: { screen: 'covoiturage' } }, { icon: 'x-circle', hint: 'Annuler la sortie', style: 'plain', action: 'annuler', form: true }] })) }
                : { type: 'empty', icon: 'mountain', title: 'Aucune sortie ne correspond', text: 'Retire un filtre, ou propose la sortie qui manque.', action: { label: 'Proposer une sortie', icon: 'plus', style: 'primary', action: 'proposer', form: true } }] },
              { key: 'passees', label: 'Passées', icon: 'clock', count: 18, items: [{ type: 'table', columns: ['Sortie', 'Lieu', { key: 'km', label: 'Distance', align: 'num' }, 'Niveau', { key: 'n', label: 'Présents', align: 'num' }, 'Quand'],
                rows: PASSEES.map(([t, lieu, km, niv, n, quand]) => [{ kind: 'link', text: t, screen: 'compte', params: { id: 'audomarois' } }, lieu, `${km} km`, { kind: 'badge', text: niv, tone: TON_NIV[niv] }, n, { kind: 'when', at: il(quand) }]),
                pagination: { page: 1, total: 18, per_page: 6 } }] },
              { key: 'annulees', label: 'Annulées', icon: 'x-circle', count: 0, items: [{ type: 'empty', compact: true, icon: 'sun', title: 'Aucune sortie annulée cette saison' }] }] }] };
        } },

      /* ── Détail d'une sortie : des onglets dans un écran de détail ── */
      { key: 'sortie', label: 'Sortie', parent: 'sorties', params: [{ key: 'id', label: 'Sortie', kind: 'search' }],
        actions: { inscrire, annuler, modifier: Object.assign({}, proposer, { label: 'Modifier la sortie', icon: 'pen', submit: 'Enregistrer', description: '' }),
          retirer: { label: 'Désinscrire quelqu\'un', danger: true, confirm: 'Le désinscrire et lui écrire ?', fields: [{ key: 'qui', type: 'int', label: 'Adhérent', required: true }] },
          monter: { label: 'Prendre une place', fields: [{ key: 'voiture', type: 'int', label: 'Voiture', required: true }] }, pret: { label: 'Cocher le matériel', fields: [{ key: 'id', type: 'int', label: 'Pièce' }] } },
        page(a, p) {
          const x = sortie(p.id), inscrits = M.slice(0, x.inscrits > M.length ? M.length : x.inscrits);
          return { ui: 1, title: x.t, back: { screen: 'sorties' },
            actions: [{ label: 'M\'inscrire', icon: 'check', style: 'primary', action: 'inscrire', form: true, args: { id: x.id } }, { label: 'Modifier', icon: 'pen', action: 'modifier', form: true, args: { titre: x.t, lieu: x.lieu, niveau: x.niv, km: x.km, d: x.d, places: x.places } },
              { label: 'Annuler la sortie', icon: 'x-circle', action: 'annuler', form: true }],
            blocks: [
              { type: 'hero', style: 'cover', image: imgLarge(x), kicker: `${x.date} · ${x.lieu}`, title: x.t, text: `Organisée par ${x.orga}`,
                stats: [{ value: `${x.km} km`, label: 'distance' }, { value: `${x.d} m`, label: 'dénivelé' }, { value: `${x.inscrits}/${x.places}`, label: 'inscrits' }] },
              { type: 'tabs', items: [
                { key: 'infos', label: 'Infos', icon: 'info', items: [{ type: 'split', side_width: 'lg',
                  main: [{ type: 'text', text: x.texte || 'Le détail du parcours arrive : l\'organisateur le complète une semaine avant le départ.' },
                    { type: 'note', tone: 'info', title: 'Météo prévue', text: '6 °C au départ, 9 °C l\'après-midi, vent d\'ouest 25 km/h, pas de pluie avant 17 h.' }],
                  side: [{ type: 'facts', title: 'En bref', items: [{ label: 'Niveau', value: { kind: 'badge', text: x.niv, tone: TON_NIV[x.niv] } }, { label: 'État', value: { kind: 'badge', text: x.statut, tone: TON_STATUT[x.statut] } },
                    { label: 'Départ', value: '8 h 30', icon: 'clock' }, { label: 'Durée', value: '5 h 30', icon: 'timer' }, { label: 'Inscriptions jusqu\'au', value: 'vendredi 27', icon: 'calendar' },
                    { label: 'La trace', value: { kind: 'link', text: 'ouvrir la carte', url: 'https://example.org/trace' }, icon: 'map' }] },
                  { type: 'progress', value: x.inscrits, max: x.places, label: 'Places prises', text: `${x.inscrits} sur ${x.places}` }] }] },
                { key: 'inscrits', label: 'Inscrits', icon: 'users', count: x.inscrits, items: [{ type: 'list', items: inscrits.map((m, i) => ({ title: m.nom, subtitle: `${m.ville} · ${m.niveau}`, lead: { avatar: m.nom },
                  badges: i % 4 === 0 ? [{ text: 'conduit', icon: 'car', tone: 'info' }] : i % 5 === 2 ? [{ text: '+ 1 invité' }] : [], meta: `inscrit le ${jour((i + 1) * 700)}`,
                  href: { screen: 'adherent', params: { id: m.id, de: x.id } },
                  actions: [{ icon: 'user', hint: 'Sa fiche', style: 'plain', href: { screen: 'adherent', params: { id: m.id, de: x.id } } }, { icon: 'chat', hint: 'Lui écrire par Mika', style: 'plain', href: { chat: `Écris à ${m.nom} au sujet de la sortie « ${x.t} »` } },
                    { icon: 'x', hint: 'Désinscrire', style: 'plain', action: 'retirer', form: true, args: { qui: m.id } }] })) }] },
                { key: 'voitures', label: 'Covoiturage', icon: 'car', count: 4, items: [{ type: 'list', style: 'cards', min: 'md', items: [['Julien Roux', 'Lille Centre', '7 h 45', 4, 3], ['Claire Dubois', 'Armentières', '7 h 55', 3, 3], ['Karim Haddad', 'Hazebrouck', '8 h 05', 4, 1], ['Thomas Petit', 'Dunkerque', '7 h 40', 2, 0]]
                  .map(([n, v, h, pl, pr], i) => ({ title: n, subtitle: `${v} · départ ${h}`, lead: { avatar: n }, meter: { ratio: pr / pl, text: `${pr}/${pl} places`, tone: pr >= pl ? 'amber' : '' },
                    badges: pr >= pl ? [{ text: 'complète', tone: 'amber' }] : [], actions: pr >= pl ? [] : [{ label: 'Monter', icon: 'plus', action: 'monter', args: { voiture: i } }] })) }] },
                { key: 'materiel', label: 'À emporter', icon: 'bag', items: [{ type: 'list', style: 'compact', items: ['Chaussures montantes', 'Deux litres d\'eau', 'Coupe-vent', 'Pique-nique', 'Bâtons (conseillés)', 'Lampe frontale']
                  .map((t, i) => ({ title: t, check: { action: 'pret', args: { id: i }, on: i < 2 } })) }] }] }] };
        } },

      /* ── 3. Adhérents : une table de huit colonnes ── */
      { key: 'adherents', label: 'Adhérents', icon: 'users', group: 'Le bureau',
        params: [{ key: 'q', label: 'Chercher un nom', kind: 'search' }, { key: 'niveau', label: 'Niveau', kind: 'select', choices: NIVEAUX }, { key: 'cotis', label: 'Cotisation', kind: 'select', choices: ['à jour', 'en retard', 'exempté'] },
          { key: 'ville', label: 'Ville', kind: 'select', choices: VILLES }],
        actions: { ajouter: { label: 'Ajouter un adhérent', icon: 'user-plus', submit: 'Ajouter', fields: [{ key: 'nom', type: 'text', label: 'Nom', required: true }, { key: 'email', type: 'email', label: 'E-mail', required: true },
          { key: 'tel', type: 'text', label: 'Téléphone' }, { key: 'ville', type: 'select', label: 'Ville', choices: VILLES }, { key: 'niveau', type: 'select', label: 'Niveau', choices: NIVEAUX, default: 'Facile' },
          { key: 'certif', type: 'date', label: 'Certificat médical du' }, { key: 'paye', type: 'bool', label: 'Cotisation déjà payée' }] },
          exporter: { label: 'Exporter la liste', icon: 'download' } },
        page(a, p) {
          const q = (p.q || '').toLowerCase();
          const l = M.filter((m) => (!p.niveau || m.niveau === p.niveau) && (!p.cotis || m.cotis === p.cotis) && (!p.ville || m.ville === p.ville) && (!q || m.nom.toLowerCase().includes(q)));
          return { ui: 1, subtitle: `${l.length === M.length ? 86 : l.length} adhérents`, actions: [{ label: 'Ajouter un adhérent', icon: 'user-plus', style: 'primary', action: 'ajouter', form: true }, { label: 'Exporter', icon: 'download', action: 'exporter' }],
            blocks: [{ type: 'table', empty: 'Aucun adhérent ne correspond', columns: ['Adhérent', 'Ville', 'Niveau', 'Cotisation', { key: 's', label: 'Sorties', align: 'num' }, 'Assiduité', 'Dernière sortie', { key: 'd', label: 'Depuis', align: 'num' }],
              rows: l.slice(0, 12).map((m) => ({ tone: m.cotis === 'en retard' ? 'danger' : '', cells: [{ kind: 'link', text: m.nom, screen: 'adherent', params: { id: m.id } }, m.ville, { kind: 'badge', text: m.niveau, tone: TON_NIV[m.niveau] },
                { kind: 'badge', text: m.cotis, tone: TON_COTIS[m.cotis] }, m.sorties, { kind: 'meter', ratio: m.sorties / 20, text: `${Math.round(m.sorties / 23 * 100)} %` }, { kind: 'when', at: il(m.derniere) }, m.depuis] })),
              pagination: { page: 1, total: l.length === M.length ? 86 : l.length, per_page: 12 } }] };
        } },

      /* ── Fiche d'un adhérent : on y arrive de la liste, ou des inscrits d'une sortie (deux niveaux de retour) ── */
      { key: 'adherent', label: 'Adhérent', parent: 'adherents', params: [{ key: 'id', label: 'Adhérent', kind: 'int' }, { key: 'de', label: 'Depuis', kind: 'search' }],
        actions: { modifier: { label: 'Modifier la fiche', icon: 'pen', submit: 'Enregistrer', fields: [{ key: 'tel', type: 'text', label: 'Téléphone' }, { key: 'ville', type: 'select', label: 'Ville', choices: VILLES }, { key: 'niveau', type: 'select', label: 'Niveau', choices: NIVEAUX }] },
          encaisser: { label: 'Enregistrer un paiement', icon: 'euro', submit: 'Encaisser', fields: [{ key: 'montant', type: 'number', label: 'Montant', unit: '€', required: true, default: 35 }, { key: 'moyen', type: 'select', label: 'Moyen', choices: ['Virement', 'Chèque', 'Espèces'], default: 'Virement' }] },
          radier: { label: 'Retirer de l\'association', icon: 'trash', danger: true, confirm: 'Retirer cet adhérent et ses inscriptions à venir ?', submit: 'Retirer' } },
        page(a, p) {
          const m = M.find((x) => x.id === +p.id) || M[0], de = p.de ? sortie(p.de) : null;
          return { ui: 1, title: m.nom, back: de ? { screen: 'sortie', params: { id: de.id }, label: de.t } : { screen: 'adherents' },
            actions: [{ label: 'Encaisser', icon: 'euro', style: 'primary', action: 'encaisser', form: true }, { label: 'Modifier', icon: 'pen', action: 'modifier', form: true, args: { tel: m.tel, ville: m.ville, niveau: m.niveau } },
              { label: 'Retirer de l\'association', icon: 'trash', action: 'radier', form: true }],
            blocks: [
              { type: 'hero', icon: 'user', kicker: `Adhérent depuis ${m.depuis}`, title: m.nom, text: `${m.ville} · niveau ${m.niveau.toLowerCase()}`,
                stats: [{ value: String(m.sorties), label: 'sorties' }, { value: `${m.sorties * 16} km`, label: 'parcourus' }, { value: m.cotis, label: 'cotisation' }] },
              ...(m.cotis === 'en retard' ? [{ type: 'note', tone: 'danger', title: 'Cotisation en retard', text: '35 € dus depuis le 1ᵉʳ octobre ; un rappel est parti le 12 novembre.', actions: [{ label: 'Encaisser', icon: 'euro', action: 'encaisser', form: true }] }] : []),
              { type: 'split', side_width: 'lg',
                main: [{ type: 'tabs', style: 'pills', items: [
                  { key: 's', label: 'Ses sorties', count: m.sorties, items: [{ type: 'timeline', items: PASSEES.slice(0, 4).map(([t, lieu, km], i) => ({ at: il((15 + i * 14) * J), title: t, text: `${lieu} · ${km} km`, icon: 'check', tone: 'ok', href: { screen: 'compte', params: { id: 'audomarois' } } })) }] },
                  { key: 'c', label: 'Cotisations', items: [{ type: 'table', columns: ['Saison', { key: 'm', label: 'Montant', align: 'num' }, 'Payée le', 'Moyen'], rows: [['2026–2027', '35 €', m.cotis === 'à jour' ? '3 oct.' : '—', m.cotis === 'à jour' ? 'Virement' : '—'], ['2025–2026', '35 €', '28 sept.', 'Chèque'], ['2024–2025', '32 €', '2 oct.', 'Chèque']] }] },
                  { key: 'm', label: 'Matériel emprunté', count: 1, items: [{ type: 'list', items: [{ title: 'Paire de bâtons n° 4', subtitle: 'empruntée le 15 novembre', lead: { icon: 'package', color: 'slate' }, badges: [{ text: 'à rendre', tone: 'amber' }] }] }] }] }],
                side: [{ type: 'facts', title: 'Le joindre', items: [{ label: 'Téléphone', value: m.tel, icon: 'phone' }, { label: 'E-mail', value: m.nom.toLowerCase().replace(' ', '.').normalize('NFD').replace(/[̀-ͯ]/g, '') + '@exemple.fr', icon: 'mail' },
                  { label: 'Certificat médical', value: { kind: 'badge', text: 'valable', tone: 'ok' }, icon: 'heart-pulse' }, { label: 'Dernière sortie', value: { kind: 'when', at: il(m.derniere) }, icon: 'mountain' }] }] }] };
        } },

      /* ── 4. Cotisations ── */
      { key: 'cotisations', label: 'Cotisations', icon: 'euro', group: 'Le bureau',
        actions: { relancer: { label: 'Relancer', icon: 'megaphone', confirm: 'Lui envoyer un rappel ?', fields: [{ key: 'qui', type: 'int', label: 'Adhérent' }] },
          encaisser: { label: 'Enregistrer un paiement', icon: 'euro', submit: 'Encaisser', fields: [{ key: 'qui', type: 'select', label: 'Adhérent', required: true, choices: M.slice(0, 12).map((m) => [m.id, m.nom]) },
            { key: 'montant', type: 'number', label: 'Montant', unit: '€', required: true, default: 35 }, { key: 'moyen', type: 'select', label: 'Moyen', choices: ['Virement', 'Chèque', 'Espèces'], default: 'Virement' }] } },
        page() {
          const retard = M.filter((m) => m.cotis === 'en retard');
          return { ui: 1, subtitle: '82 % encaissées', actions: [{ label: 'Enregistrer un paiement', icon: 'euro', style: 'primary', action: 'encaisser', form: true }], blocks: [
            { type: 'stats', columns: 4, items: [{ label: 'Encaissé', value: '2 485', unit: '€', icon: 'euro', progress: 0.82, sub: 'sur 3 010 € attendus' }, { label: 'À jour', value: 71, icon: 'check-circle', tone: 'ok' },
              { label: 'En retard', value: retard.length, icon: 'alert', tone: 'danger', sub: '105 € dus' }, { label: 'Exemptés', value: 2, icon: 'gift', tone: 'muted', sub: 'membres d\'honneur' }] },
            { type: 'grid', columns: 2, items: [
              { type: 'chart', kind: 'donut', title: 'Où en sont les adhérents', center_label: 'adhérents', series: [{ label: 'À jour', values: [71], color: 'green' }, { label: 'En retard', values: [retard.length], color: 'red' }, { label: 'Exemptés', values: [2], color: 'slate' }, { label: 'Pas encore relancés', values: [10], color: 'amber' }] },
              { type: 'chart', kind: 'area', title: 'Encaissements cumulés', unit: '€', x: ['sept.', 'oct.', 'nov.'], series: [{ label: 'Cette saison', values: [840, 2100, 2485] }, { label: 'L\'an dernier', values: [700, 1900, 2600], color: 'slate', dash: true }] }] },
            { type: 'section', title: 'En retard', count: retard.length, items: [{ type: 'list', items: retard.map((m) => ({ title: m.nom, subtitle: `${m.ville} · 35 € dus depuis le 1ᵉʳ octobre`, lead: { avatar: m.nom }, tone: 'danger', badges: [{ text: 'relancé le 12', tone: 'muted' }],
              href: { screen: 'adherent', params: { id: m.id } }, actions: [{ label: 'Encaisser', icon: 'euro', action: 'encaisser', form: true, args: { qui: m.id } }, { label: 'Relancer', icon: 'megaphone', style: 'plain', action: 'relancer', form: true, args: { qui: m.id } }] })) }] },
          ] };
        } },

      /* ── 5. Matériel ── */
      { key: 'materiel', label: 'Matériel', icon: 'package', group: 'La vie du club', params: [{ key: 'etat', label: 'État', kind: 'select', choices: ['Disponible', 'Prêté', 'En réparation'] }],
        actions: { emprunter: { label: 'Emprunter', icon: 'bag', submit: 'Emprunter', fields: [{ key: 'piece', type: 'text', label: 'Pièce', required: true }, { key: 'jusqu', type: 'date', label: 'Jusqu\'au', required: true }] },
          rendre: { label: 'Rendre', fields: [{ key: 'piece', type: 'text', label: 'Pièce', required: true }] } },
        page(a, p) {
          const P = [['Bâtons télescopiques', '🥢', 8, 5, '#8fb996', '#dfe7c8'], ['Gilets fluo', '🦺', 10, 10, '#f2a23a', '#f7e08a'], ['Trousse de secours', '🩹', 3, 2, '#d9534f', '#f5c6c4'], ['Lampes frontales', '🔦', 6, 4, '#4f6d7a', '#c0d6df'],
            ['Tente du bivouac', '⛺', 2, 0, '#5a8f6a', '#bcd9a9'], ['Jumelles', '🔭', 2, 2, '#6c5b7b', '#c8b6d8']].map(([n, e, tot, dispo, c1, c2]) => ({ n, e, tot, dispo, etat: dispo === 0 ? 'Prêté' : dispo < tot ? 'Prêté' : 'Disponible', img: couv(c1, c2, e) }));
          const l = P.filter((x) => !p.etat || (p.etat === 'Disponible' ? x.dispo > 0 : p.etat === 'Prêté' ? x.dispo < x.tot : false));
          return { ui: 1, subtitle: '31 pièces, 7 prêtées', blocks: [l.length ? { type: 'list', style: 'cards', min: 'sm', items: l.map((x) => ({ title: x.n, subtitle: `${x.dispo} sur ${x.tot} disponibles`, lead: { image: x.img },
            badges: [x.dispo === 0 ? { text: 'tout est prêté', tone: 'danger' } : x.dispo < x.tot ? { text: 'en partie prêté', tone: 'amber' } : { text: 'disponible', tone: 'ok' }], meter: { ratio: x.dispo / x.tot, tone: x.dispo === 0 ? 'danger' : '' },
            actions: x.dispo ? [{ label: 'Emprunter', icon: 'bag', action: 'emprunter', form: true, args: { piece: x.n } }] : [] })) }
            : { type: 'empty', icon: 'wrench', title: 'Rien en réparation', text: 'Tout le matériel est en état.' }] };
        } },

      /* ── 6. Covoiturage ── */
      { key: 'covoiturage', label: 'Covoiturage', icon: 'car', group: 'La vie du club',
        actions: { proposer: { label: 'Proposer une voiture', icon: 'car', submit: 'Proposer', fields: [{ key: 'depart', type: 'text', label: 'D\'où tu pars', required: true }, { key: 'heure', type: 'text', label: 'Heure', placeholder: '7 h 45' }, { key: 'places', type: 'int', label: 'Places', min: 1, max: 8, default: 3 }] },
          monter: { label: 'Prendre une place', fields: [{ key: 'voiture', type: 'int', label: 'Voiture', required: true }] } },
        page() {
          return { ui: 1, subtitle: S[0].court, blocks: [
            { type: 'note', tone: 'info', title: `Pour « ${S[0].t} »`, text: 'Cinq inscrits cherchent encore une place. Rendez-vous à 8 h 15 sur le parking de la Grand-Place.', actions: [{ label: 'La sortie', href: { screen: 'sortie', params: { id: S[0].id } } }] },
            { type: 'form', action: 'proposer', layout: 'inline' },
            { type: 'list', style: 'cards', min: 'md', items: [['Julien Roux', 'Lille Centre', '7 h 45', 4, 3], ['Claire Dubois', 'Armentières', '7 h 55', 3, 3], ['Karim Haddad', 'Hazebrouck', '8 h 05', 4, 1], ['Thomas Petit', 'Dunkerque', '7 h 40', 2, 0]]
              .map(([n, v, h, pl, pr], i) => ({ title: n, subtitle: `${v} · départ ${h}`, text: pr ? `Avec ${NOMS.slice(8 + i, 8 + i + pr).join(', ')}.` : 'Personne encore.', lead: { avatar: n }, meter: { ratio: pr / pl, text: `${pr}/${pl} places`, tone: pr >= pl ? 'amber' : '' },
                badges: pr >= pl ? [{ text: 'complète', tone: 'amber' }] : [], actions: pr >= pl ? [] : [{ label: 'Monter', icon: 'plus', action: 'monter', args: { voiture: i } }] })) },
          ] };
        } },

      /* ── 7. Comptes rendus : beaucoup de texte ── */
      { key: 'comptes', label: 'Comptes rendus', icon: 'newspaper', group: 'La vie du club',
        page() {
          return { ui: 1, subtitle: '18 cette saison', blocks: [{ type: 'list', style: 'feed', items: PASSEES.map(([t, lieu, km, niv, n, quand], i) => ({ title: t, subtitle: `${jour(quand)} · ${lieu} · ${n} présents · par ${NOMS[(i * 3 + 1) % 8]}`,
            text: ['Du brouillard jusqu\'à dix heures, puis un grand soleil sur les watergangs. On a vu deux busards et raté le bac de peu ; le pique-nique s\'est fait sur la digue.', 'Douze courageux sous la pluie. Le sentier du Coucou était glissant, on a coupé par la route forestière.',
              'La marée haute nous a fait remonter par les dunes : plus long, plus beau.', 'Les moulins tournaient tous. Arrêt prolongé au Noordmeulen, où le meunier nous a ouvert.', 'Huit à l\'arrivée, vent de face tout le retour : la plus dure de la saison.', 'Une belle boucle en sous-bois, des châtaignes plein les poches.'][i],
            lead: { image: couv(['#6fa8c9', '#5a8f6a', '#e0c389', '#c98b5e', '#3b7dd8', '#8a6d3b'][i], ['#d8e8c8', '#b5c9a0', '#f4e4b8', '#f0d9a8', '#bfe3ee', '#d9c08f'][i], ['🦆', '🌧️', '🏖️', '🌾', '🌬️', '🌰'][i]) },
            badges: [{ text: niv, tone: TON_NIV[niv] }, { text: `${km} km` }], href: { screen: 'compte', params: { id: 'audomarois' } } })), pagination: { page: 1, total: 18, per_page: 6 } }] };
        } },
      { key: 'compte', label: 'Compte rendu', parent: 'comptes', params: [{ key: 'id', label: 'Compte rendu', kind: 'search' }],
        page() {
          return { ui: 1, title: 'Les marais de l\'Audomarois', back: { screen: 'comptes' }, blocks: [
            { type: 'hero', style: 'plain', kicker: 'dimanche 15 novembre · Saint-Omer', title: 'Les marais de l\'Audomarois', text: 'Par Claire Dubois · 19 présents · 16 km' },
            { type: 'split', side_width: 'md', main: [
              { type: 'text', style: 'lead', text: 'Du brouillard jusqu\'à dix heures, puis un grand soleil sur les watergangs.' },
              { type: 'text', text: 'On est partis du parking de la Grange-Nature à **8 h 40**, avec dix minutes de retard : le bac de Nieurlet ne passait qu\'à la demie. Le sentier longe d\'abord le canal, puis s\'enfonce dans les *casiers* maraîchers.\nÀ mi-parcours, deux busards des roseaux au-dessus du Romelaëre. Le pique-nique s\'est fait sur la digue, à l\'abri du vent.\n- à refaire au printemps, pour les nénuphars ;\n- prévoir des bottes s\'il a plu la veille ;\n- le café du Marais est fermé le dimanche.' },
              { type: 'text', style: 'quote', text: 'La plus belle lumière de l\'automne, et pas une goutte.' },
              { type: 'gallery', columns: 3, ratio: 'wide', items: [{ src: couv('#6fa8c9', '#d8e8c8', '🦆'), title: 'Le Romelaëre' }, { src: couv('#8fb996', '#e9e2b0', '🛶'), title: 'Le bac de Nieurlet' }, { src: couv('#c9b458', '#f2e3b3', '🥪'), title: 'Sur la digue' }] }],
              side: [{ type: 'facts', title: 'La sortie', items: [{ label: 'Distance', value: '16 km' }, { label: 'Dénivelé', value: '60 m' }, { label: 'Durée', value: '4 h 50' }, { label: 'Niveau', value: { kind: 'badge', text: 'Facile', tone: 'ok' } }, { label: 'Présents', value: 19 }] },
                { type: 'card', title: 'Ils y étaient', icon: 'users', items: [{ type: 'list', style: 'compact', items: M.slice(0, 6).map((m) => ({ title: m.nom, lead: { avatar: m.nom }, href: { screen: 'adherent', params: { id: m.id } } })) }] }] }] };
        } },

      /* ── 8. Réglages de l'association : trois formulaires et une zone dangereuse ── */
      { key: 'reglages', label: 'Réglages de l\'association', icon: 'settings', group: 'Le bureau',
        actions: {
          identite: { label: 'L\'association', submit: 'Enregistrer', fields: [{ key: 'nom', type: 'text', label: 'Nom', required: true, default: 'Rando Cassel' }, { key: 'email', type: 'email', label: 'Adresse de contact', default: 'bureau@rando-cassel.exemple.fr' },
            { key: 'site', type: 'url', label: 'Site', default: 'https://example.org/rando-cassel' }, { key: 'mot', type: 'textarea', label: 'Mot d\'accueil', wide: true, default: 'On marche par tous les temps, et on finit toujours par un café.' }] },
          cotisation: { label: 'La cotisation', submit: 'Enregistrer', fields: [{ key: 'montant', type: 'number', label: 'Montant annuel', unit: '€', default: 35 }, { key: 'echeance', type: 'date', label: 'Échéance', default: '2026-10-01' },
            { key: 'invite', type: 'number', label: 'Assurance d\'un invité', unit: '€', default: 3 }, { key: 'rappel', type: 'select', label: 'Relancer', choices: ['Jamais', 'Chaque lundi', 'Le 1ᵉʳ du mois'], default: 'Chaque lundi' }] },
          avis: { label: 'Ce que l\'app signale à Mika', submit: 'Enregistrer', fields: [{ key: 'complet', type: 'bool', label: 'Une sortie est complète', default: true }, { key: 'annule', type: 'bool', label: 'Une sortie est annulée', default: true },
            { key: 'retard', type: 'bool', label: 'Une cotisation passe en retard', default: false }, { key: 'meteo', type: 'bool', label: 'La météo de dimanche tourne', default: true }] },
          clore: { label: 'Clore la saison', icon: 'archive', danger: true, confirm: 'Clore la saison 2026–2027 ? Les sorties passent aux archives et les cotisations repartent de zéro.', submit: 'Clore la saison' } },
        page() {
          return { ui: 1, blocks: [{ type: 'grid', columns: 2, items: [
            { type: 'card', title: 'L\'association', icon: 'building', items: [{ type: 'form', action: 'identite' }] },
            { type: 'card', title: 'La cotisation', icon: 'euro', items: [{ type: 'form', action: 'cotisation' }] },
            { type: 'card', title: 'Ce que l\'app signale à Mika', subtitle: 'Elle juge ensuite s\'il faut te le dire', icon: 'bell', items: [{ type: 'form', action: 'avis' }] },
            { type: 'card', style: 'tint', tone: 'danger', title: 'Zone dangereuse', icon: 'alert', items: [
              { type: 'text', text: 'Clore la saison archive les 23 sorties, remet les cotisations à zéro et garde les adhérents. **Cela ne se défait pas.**' },
              { type: 'buttons', items: [{ label: 'Clore la saison', icon: 'archive', action: 'clore', form: true }] }] }] },
            { type: 'facts', title: 'L\'app', columns: 3, items: [{ label: 'Version', value: '14' }, { label: 'Sa base', value: '2,3 Mo sur 50' }, { label: 'Dernière écriture', value: { kind: 'when', at: il(4) } }] }] };
        } },
    ],
    gestes: {
      inscrire: (d) => `Tu es inscrit à « ${sortie(d.id).t} ».`, relancer: () => 'Le rappel est parti.', fait: () => '', proposer: (d) => `« ${d.titre} » est proposée : le bureau la relit.`, modifier: () => 'La sortie est modifiée.',
      annuler: () => 'La sortie est annulée, les inscrits sont prévenus.', importer: (d) => `${String(d.lignes).split('\n').filter(Boolean).length} sorties importées.`, archiver: () => '18 sorties archivées.', retirer: () => 'Désinscrit, et prévenu.',
      monter: () => 'Ta place est prise.', pret: () => '', ajouter: (d) => `${d.nom} est adhérent.`, exporter: () => 'La liste est prête : 86 adhérents.', encaisser: (d) => `${d.montant} € encaissés.`, radier: () => 'Retiré de l\'association.',
      emprunter: (d) => `${d.piece} : emprunté.`, rendre: () => 'Rendu.', identite: () => 'Enregistré.', cotisation: () => 'Enregistré.', avis: () => 'Enregistré.', clore: () => 'La saison est close.',
    },
  };
  // Avant la vitrine, qui ferme la liste.
  DA.apps.splice(DA.apps.findIndex((x) => x.id === 'vitrine'), 0, app);
})();
