/* Le coffre d'Adrien — proposé le 2026-12-01, pas encore validé (output/coffre/CONCEPTION.md). Tout est inventé : les
   mots de passe montrés quand on « révèle » sont des exemples, et le code 2FA change toutes les 30 s sans rien calculer.
   L'écran se passe le mardi 1er décembre 2026 à 14:20. */
(function () {
  /* Ce que Mika peut faire d'une entrée : [clé, libellé, icône, ce que ça veut dire]. */
  const NIVEAUX = [
    ['invisible', 'Invisible', 'eye-off', 'Elle ignore que cette entrée existe. Une app qui la demande reçoit « introuvable ».'],
    ['connait', 'Le connaît', 'eye', 'Elle voit le nom, les sites et l\'identifiant, et peut te la faire passer. Elle ne s\'en sert pas.'],
    ['accord', 'Sur ton accord', 'shield', 'Elle s\'en sert après ton accord, à chaque fois : une carte dans le chat.'],
    ['seule', 'S\'en sert seule', 'bolt', 'Elle s\'en sert sans demander, par les apps que tu as acceptées et vers les sites de l\'entrée seulement.'],
  ];

  /* Les catégories : leur icône, leur couleur, le niveau de Mika par défaut, et à qui la catégorie entière est partagée. */
  const CATS = [
    { id: 'perso', nom: 'Personnel', ico: 'user', couleur: 'indigo', mika: 'connait' },
    { id: 'famille', nom: 'Famille', ico: 'heart', couleur: 'orange', mika: 'connait', partage: [['lea', 'utiliser']] },
    { id: 'travail', nom: 'Travail', ico: 'teams', couleur: 'bleu', mika: 'connait' },
    { id: 'banque', nom: 'Banque et papiers', ico: 'shield', couleur: 'vert', mika: 'invisible' },
    { id: 'achats', nom: 'Achats', ico: 'tag', couleur: 'ambre', mika: 'connait' },
    { id: 'social', nom: 'Réseaux sociaux', ico: 'at', couleur: 'violet', mika: 'connait' },
    { id: 'dev', nom: 'Développement', ico: 'code', couleur: 'sarcelle', mika: 'accord' },
  ];

  /* L'historique : [quand, qui ('moi', 'mika', une personne, 'mcp:<service>'), sorte ('usage', 'personne', 'changement'),
     ce qui s'est passé, par où ou vers quoi, issue ('ok', 'refuse', 'attente', '')]. Le plus récent d'abord. */
  const E = [
    { id: 'edf', ico: 'bolt', cle: 'edf', sorte: 'login', nom: 'EDF', cat: 'perso', login: 'adrien.moreau@outlook.fr', mdp: 'Kq7!vR2m#Lx9wT', force: 'forte',
      change: 'il y a 3 semaines', sites: ['edf.fr', '*.edf.fr'], fav: true, mika: 'seule',
      champs: [['N° de client', '6012 345 678', false], ['Code confidentiel', '4471', true]],
      notes: 'Contrat Tempo depuis mars. Le relevé du compteur se fait le 2 de chaque mois.',
      sert: [['app', 'Relevés EDF', 'app de la Forge · acceptée le 20 nov. · 12 envois vers espace-client.edf.fr']],
      versions: 3, cree: '14 mars 2025', modifie: '10 nov. 2026',
      histo: [
        ['Aujourd\'hui 06:00', 'mika', 'usage', 'Envoyé par l\'app « Relevés EDF »', 'vers espace-client.edf.fr', 'ok'],
        ['Hier 06:00', 'mika', 'usage', 'Envoyé par l\'app « Relevés EDF »', 'vers espace-client.edf.fr', 'ok'],
        ['28 nov. 21:14', 'mika', 'usage', 'Refusé : l\'app « Relevés EDF » l\'envoyait ailleurs', 'vers edf-releves.app, pas un site de l\'entrée', 'refuse'],
        ['27 nov. 18:32', 'moi', 'personne', 'Copié', 'web · Firefox', ''],
        ['20 nov. 09:41', 'moi', 'changement', 'Accepté : l\'app « Relevés EDF » peut s\'en servir', 'carte du chat', 'ok'],
        ['20 nov. 09:40', 'mika', 'usage', 'Demandé par l\'app « Relevés EDF »', 'première fois : carte d\'accord', 'attente'],
        ['10 nov. 19:05', 'moi', 'changement', 'Mot de passe changé (version 3)', 'web', ''],
        ['3 nov. 12:20', 'moi', 'personne', 'Révélé', 'Android · Pixel 7a', ''],
        ['14 mars 2025', 'moi', 'changement', 'Créée', 'importée de KeePass', ''],
      ] },
    { id: 'free', cle: 'free', sorte: 'login', nom: 'Freebox · espace abonné', cat: 'perso', login: 'fbx87412093', mdp: 'mardi-houle-Cobalt-38', force: 'forte',
      change: 'il y a 8 mois', sites: ['subscribe.free.fr', 'mafreebox.freebox.fr'], cree: '2 févr. 2025', modifie: '4 avr. 2026', versions: 1,
      histo: [['15 nov. 10:02', 'moi', 'personne', 'Copié', 'web', ''], ['4 avr. 2026', 'moi', 'changement', 'Mot de passe changé', 'web', '']] },
    { id: 'doctolib', ico: 'heart-pulse', cle: 'doctolib', sorte: 'login', nom: 'Doctolib', cat: 'perso', login: 'adrien.moreau@outlook.fr', mdp: 'Lw4$hP0n!eZ2', force: 'forte',
      change: 'il y a 5 mois', sites: ['doctolib.fr'], cree: '9 janv. 2026', modifie: '2 juil. 2026', versions: 1,
      histo: [['2 juil. 2026', 'moi', 'changement', 'Mot de passe changé', 'Android', '']] },

    { id: 'wifi', ico: 'wifi', cle: 'wifi', sorte: 'login', nom: 'Wi-Fi maison', cat: 'famille', loginLib: 'Réseau', login: 'Freebox-Moreau', mdp: 'falaise-Ortie-cobalt-7', force: 'forte',
      change: 'il y a 1 an', sites: [], fav: true, cree: '2 févr. 2025', modifie: '2 févr. 2025', versions: 0,
      cartes: [['julien', 'reçue de Mika aujourd\'hui à 14:03', 'expire dans 23 h']],
      histo: [
        ['Aujourd\'hui 14:05', 'julien', 'personne', 'Révélé par Julien', 'sa carte à usage limité · Android', ''],
        ['Aujourd\'hui 14:03', 'mika', 'usage', 'Passé à Julien par Mika, après ton accord', 'carte à usage limité, 24 h', 'ok'],
        ['Aujourd\'hui 14:02', 'mika', 'usage', 'Passé à toi par Mika', 'carte du chat', 'ok'],
        ['Aujourd\'hui 14:02', 'moi', 'personne', 'Révélé', 'carte du chat · web', ''],
        ['22 nov. 20:12', 'lea', 'personne', 'Révélé par Léa', 'Android', ''],
        ['2 févr. 2025', 'moi', 'changement', 'Créée', 'web', ''],
      ] },
    { id: 'netflix', ico: 'film', cle: 'netflix', sorte: 'login', nom: 'Netflix', cat: 'famille', login: 'moreau.famille@gmail.com', mdp: 'Ns8%tY3qB!a1', force: 'forte',
      change: 'il y a 2 mois', sites: ['netflix.com'], cree: '5 mai 2025', modifie: '30 sept. 2026', versions: 2,
      histo: [['26 nov. 21:40', 'lea', 'personne', 'Copié par Léa', 'web', ''], ['30 sept. 2026', 'moi', 'changement', 'Mot de passe changé (version 2)', 'web', '']] },
    { id: 'portail', cle: 'portail', sorte: 'note', nom: 'Code du portail et de l\'alarme', cat: 'famille', note: 'Portail : 4 8 1 5 #\nAlarme : 2604, puis « OK ». En cas d\'erreur, attendre 30 s.',
      cree: '2 févr. 2025', modifie: '12 sept. 2026', versions: 1,
      histo: [['12 sept. 2026', 'moi', 'changement', 'Note modifiée', 'web', '']] },

    { id: 'm365', cle: 'lumen-m365', sorte: 'login', nom: 'Lumen · Microsoft 365', cat: 'travail', login: 'a.moreau@lumen-conseil.fr', mdp: 'Zr5&mK8p@Wd3', force: 'forte',
      change: 'il y a 2 mois', sites: ['login.microsoftonline.com', 'office.com'], totp: true, mika: 'invisible', cree: '1 sept. 2025', modifie: '2 oct. 2026', versions: 4,
      histo: [['Aujourd\'hui 08:51', 'moi', 'personne', 'Code 2FA montré', 'web', ''], ['2 oct. 2026', 'moi', 'changement', 'Mot de passe changé (version 4)', 'web', '']] },
    { id: 'factures', cle: 'factures-mcp', sorte: 'cle', nom: 'Factures · jeton du service', cat: 'travail', mdp: 'fct_live_9f2c41d07ab84e6d91c3', force: 'forte',
      change: 'il y a 6 mois', sites: ['factures.lan'], cree: '3 juin 2026', modifie: '3 juin 2026', versions: 0,
      sert: [['mcp', 'Factures', 'service MCP · en-tête Authorization · branché par toi']],
      histo: [
        ['Aujourd\'hui 13:58', 'mcp:Factures', 'usage', 'Connexion du service « Factures »', 'vers factures.lan', 'ok'],
        ['Aujourd\'hui 09:12', 'mcp:Factures', 'usage', 'Connexion du service « Factures »', 'vers factures.lan', 'ok'],
        ['3 juin 2026', 'moi', 'changement', 'Pris par le service « Factures » à la place de son jeton collé', 'Paramètres › Services MCP', ''],
      ] },

    { id: 'banque', ico: 'wallet', cle: 'credit-agricole', sorte: 'login', nom: 'Crédit Agricole', cat: 'banque', login: '81204977', mdp: '730519', force: 'moyenne',
      change: 'il y a 7 mois', sites: ['credit-agricole.fr'], cree: '14 mars 2025', modifie: '28 avr. 2026', versions: 2,
      histo: [['Hier 19:30', 'moi', 'personne', 'Copié', 'Android · Pixel 7a', '']] },
    { id: 'impots', ico: 'building', cle: 'impots', sorte: 'login', nom: 'impots.gouv.fr', cat: 'banque', login: '1 23 45 678 901 234', mdp: 'Rt2#bN6v!Qs4', force: 'forte',
      change: 'il y a 2 ans', sites: ['impots.gouv.fr'], sante: ['ancien'], cree: '14 mars 2025', modifie: '14 mars 2025', versions: 0,
      histo: [['12 mai 2026', 'moi', 'personne', 'Révélé', 'web', '']] },
    { id: 'ameli', ico: 'pill', cle: 'ameli', sorte: 'login', nom: 'ameli.fr', cat: 'banque', login: '1 88 07 59 350 042', mdp: 'Hm9!cX4r$Lp2', force: 'forte',
      change: 'il y a 9 mois', sites: ['ameli.fr'], cree: '14 mars 2025', modifie: '3 mars 2026', versions: 1, histo: [] },

    { id: 'amazon', ico: 'cart', cle: 'amazon', sorte: 'login', nom: 'Amazon', cat: 'achats', login: 'adrien.moreau@outlook.fr', mdp: 'Moreau.Lille59', force: 'moyenne',
      change: 'il y a 1 an', sites: ['amazon.fr'], sante: ['reutilise', '2fa'], cree: '14 mars 2025', modifie: '14 mars 2025', versions: 0,
      histo: [['19 nov. 20:44', 'moi', 'personne', 'Copié', 'web', '']] },
    { id: 'fnac', cle: 'fnac', sorte: 'login', nom: 'Fnac', cat: 'achats', login: 'adrien.moreau@outlook.fr', mdp: 'Moreau.Lille59', force: 'moyenne',
      change: 'il y a 1 an', sites: ['fnac.com'], sante: ['reutilise'], cree: '14 mars 2025', modifie: '14 mars 2025', versions: 0, histo: [] },
    { id: 'leboncoin', cle: 'leboncoin', sorte: 'login', nom: 'leboncoin', cat: 'achats', login: 'adrien.m', mdp: 'soleil2019', force: 'faible',
      change: 'il y a 3 ans', sites: ['leboncoin.fr'], sante: ['faible', 'ancien'], cree: '14 mars 2025', modifie: '14 mars 2025', versions: 0, histo: [] },

    { id: 'instagram', cle: 'instagram', sorte: 'login', nom: 'Instagram', cat: 'social', login: 'adrien.mrx', mdp: 'Ig3@wQ7z!Kd5', force: 'forte',
      change: 'il y a 4 mois', sites: ['instagram.com'], totp: true, cree: '14 mars 2025', modifie: '1 août 2026', versions: 1, histo: [] },
    { id: 'linkedin', cle: 'linkedin', sorte: 'login', nom: 'LinkedIn', cat: 'social', login: 'adrien.moreau@outlook.fr', mdp: 'Lk2!pV9e#Rt0', force: 'forte',
      change: 'il y a 3 ans', sites: ['linkedin.com'], sante: ['ancien'], cree: '14 mars 2025', modifie: '14 mars 2025', versions: 0, histo: [] },

    { id: 'github', ico: 'code', cle: 'github', sorte: 'login', nom: 'GitHub', cat: 'dev', login: 'qwartz', mdp: 'Gh7$yT2k!Nm8vB', force: 'forte',
      change: 'il y a 5 mois', sites: ['github.com'], totp: true, fav: true, mika: 'connait', cree: '14 mars 2025', modifie: '1 juil. 2026', versions: 2,
      histo: [['Aujourd\'hui 14:20', 'mika', 'usage', 'Code 2FA passé à toi par Mika', 'carte du chat', 'ok'], ['Aujourd\'hui 14:20', 'moi', 'personne', 'Code 2FA copié', 'carte du chat · web', '']] },
    { id: 'ovh', cle: 'ovh', sorte: 'cle', nom: 'OVH · clé d\'API', cat: 'dev', mdp: 'ovh-ak-4f1b0e9c-AS-7d22e81f', force: 'forte',
      change: 'il y a 3 mois', sites: ['api.ovh.com', 'eu.api.ovh.com'], cree: '2 sept. 2026', modifie: '2 sept. 2026', versions: 0,
      sert: [['app', 'Factures OVH', 'app de la Forge · acceptée le 2 sept. · chaque usage sur ton accord']],
      histo: [
        ['Aujourd\'hui 13:40', 'mika', 'usage', 'Envoyé par l\'app « Factures OVH », après ton accord', 'vers eu.api.ovh.com', 'ok'],
        ['Aujourd\'hui 13:38', 'mika', 'usage', 'Accord demandé pour l\'app « Factures OVH »', 'carte du chat', 'attente'],
        ['1 nov. 08:00', 'mika', 'usage', 'Envoyé par l\'app « Factures OVH », après ton accord', 'vers eu.api.ovh.com', 'ok'],
      ] },
    { id: 'strava', cle: 'strava', sorte: 'cle', nom: 'Strava · clé d\'API', cat: 'dev', mdp: 'st_5c0e88a1b94f27d3e6', force: 'forte', mika: 'seule',
      change: 'il y a 1 mois', sites: ['www.strava.com'], cree: '28 oct. 2026', modifie: '28 oct. 2026', versions: 0,
      sert: [['app', 'Course à pied', 'app de la Forge · acceptée le 28 oct. · 34 envois vers www.strava.com']],
      histo: [['Aujourd\'hui 07:15', 'mika', 'usage', 'Envoyé par l\'app « Course à pied »', 'vers www.strava.com', 'ok'], ['Hier 07:15', 'mika', 'usage', 'Envoyé par l\'app « Course à pied »', 'vers www.strava.com', 'ok']] },
    { id: 'openweather', cle: 'openweather', sorte: 'cle', nom: 'OpenWeather · clé d\'API', cat: 'dev', mdp: 'owm_b71f0c2a9e4d', force: 'forte', mika: 'seule',
      change: 'il y a 6 mois', sites: ['api.openweathermap.org'], cree: '2 juin 2026', modifie: '2 juin 2026', versions: 0,
      sert: [['app', 'Météo', 'app de la Forge · acceptée le 2 juin · en panne depuis hier']], histo: [['Hier 12:05', 'mika', 'usage', 'Envoyé par l\'app « Météo » : le site a répondu 401', 'vers api.openweathermap.org', 'refuse']] },

    // Partagées avec toi : à quelqu'un d'autre, qui règle ce que Mika en fait.
    { id: 'disney', cle: 'disney', sorte: 'login', nom: 'Disney+', cat: null, de: 'lea', niveau: 'utiliser', login: 'lea.moreau@gmail.com', mdp: 'Dp4!kW8s#Hn1',
      force: 'forte', change: 'il y a 6 mois', sites: ['disneyplus.com'], mikaDe: 'connait', cree: '—', modifie: '18 juin 2026', versions: 0,
      histo: [['20 nov. 21:02', 'moi', 'personne', 'Copié', 'web', '']] },
    { id: 'helloasso', cle: 'helloasso', sorte: 'login', nom: 'HelloAsso · Rando Cassel', cat: null, de: 'julien', niveau: 'modifier', login: 'rando.cassel@proton.me',
      mdp: 'Ra2#sV7m!Ck4', force: 'forte', change: 'il y a 3 mois', sites: ['helloasso.com'], mikaDe: 'invisible', cree: '—', modifie: '1 sept. 2026', versions: 1, histo: [] },
  ];

  const SANTE = {
    faible: ['Faible', 'danger', 'Il se devine en quelques minutes.'],
    reutilise: ['Réutilisé', 'warn', 'Le même mot de passe sert ailleurs dans ton coffre.'],
    ancien: ['Ancien', 'warn', 'Pas changé depuis plus d\'un an.'],
    '2fa': ['2FA possible', 'info', 'Le site propose un code 2FA, et l\'entrée n\'en a pas.'],
  };

  window.COFFRE = { NIVEAUX, CATS, E, SANTE };
})();
