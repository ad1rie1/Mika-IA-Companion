/* Apps (proposé le 2026-11-28, pas encore validé) — le jeu d'icônes du kit d'interface.

   Une app ne dessine rien : elle nomme une icône de ce jeu fermé (`"icon": "cart"`). Le jeu est fait des icônes du
   cadre (celles du sprite de la page : `mail`, `calendar`, `star`, `check`…) et de celles-ci, ajoutées pour les apps.
   Elles sont posées dans la page au chargement, pour ne pas retoucher le sprite des écrans validés ; la maquette
   Android lit ce même fichier. Trait de 1,7 sur une grille de 24, comme les autres. `window.MIKA_KIT_ICONES` donne
   la liste entière (cadre + kit), dans l'ordre où la vitrine la montre. */
(function () {
  const KIT = {
    apps: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/>',
    home: '<path d="M3.5 11 12 3.8 20.5 11"/><path d="M5.5 9.5V20h13V9.5"/><path d="M10 20v-5.5h4V20"/>',
    list: '<path d="M8.5 6.5h12M8.5 12h12M8.5 17.5h12"/><path d="M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
    'list-check': '<path d="M11 6.5h9.5M11 12h9.5M11 17.5h9.5"/><path d="m3.5 6.3 1.5 1.5 2.6-2.8M3.5 11.8l1.5 1.5 2.6-2.8M3.5 17.3l1.5 1.5 2.6-2.8"/>',
    layout: '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M3.5 9.5h17M9.5 9.5V20"/>',
    columns: '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9.2 4v16M14.8 4v16"/>',
    table: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M3.5 14.5h17M9.5 4.5v15"/>',
    layers: '<path d="m12 3.5 9 4.7-9 4.7-9-4.7Z"/><path d="m3 12.4 9 4.7 9-4.7"/><path d="m3 16.6 9 4.7 9-4.7"/>',
    cart: '<path d="M2.5 4h2.6l2.3 11h10.4l2-8H6.2"/><circle cx="9" cy="19" r="1.5"/><circle cx="16.5" cy="19" r="1.5"/>',
    bag: '<path d="M5 8h14l1 12.5H4Z"/><path d="M8.5 8V6.5a3.5 3.5 0 0 1 7 0V8"/>',
    package: '<path d="m12 3 8.5 4.5v9L12 21l-8.5-4.5v-9Z"/><path d="M3.5 7.5 12 12l8.5-4.5M12 12v9M7.8 5.2l8.5 4.5"/>',
    wallet: '<path d="M4 7.5A2.5 2.5 0 0 1 6.5 5H18v3"/><rect x="4" y="8" width="16.5" height="11.5" rx="2"/><path d="M16 13.8h.01"/><path d="M4 7.5V17"/>',
    card: '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3 10h18M7 14.5h3.5"/>',
    euro: '<path d="M17.5 6.6A6.6 6.6 0 0 0 7.2 12a6.6 6.6 0 0 0 10.3 5.4"/><path d="M4.5 10.3h8.5M4.5 13.7h8.5"/>',
    percent: '<path d="M18.5 5.5 5.5 18.5"/><circle cx="7.5" cy="7.5" r="2.6"/><circle cx="16.5" cy="16.5" r="2.6"/>',
    receipt: '<path d="M6 3.5h12v17l-2.4-1.6-2.4 1.6-2.4-1.6L8.4 20.5 6 18.9Z"/><path d="M9.2 8.5h5.6M9.2 12h5.6"/>',
    'chart-bar': '<path d="M4 20.5h16"/><path d="M6.5 20.5v-7M11 20.5v-13M15.5 20.5v-9.5M20 20.5v-5"/>',
    'chart-line': '<path d="M3.5 4v16.5H20.5"/><path d="m6.5 15.5 4-4.5 3.2 2.8L19.5 7"/>',
    'chart-pie': '<path d="M12 3.5a8.5 8.5 0 1 0 8.5 8.5H12Z"/><path d="M15 3.9a8.5 8.5 0 0 1 5.1 5.1H15Z"/>',
    'trend-up': '<path d="m3 16.5 6-6 4 4 7.5-8"/><path d="M15 6.5h5.5V12"/>',
    'trend-down': '<path d="m3 7.5 6 6 4-4 7.5 8"/><path d="M15 17.5h5.5V12"/>',
    'arrow-up': '<path d="M12 19.5v-15M6 10.5l6-6 6 6"/>',
    'arrow-down': '<path d="M12 4.5v15M6 13.5l6 6 6-6"/>',
    'arrow-right': '<path d="M4.5 12h15M13.5 6l6 6-6 6"/>',
    activity: '<path d="M2.5 12h4l2.7-7 4.6 14 2.7-7h5"/>',
    'heart-pulse': '<path d="M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.4a4.3 4.3 0 0 1 7.5 2.4C19.5 15.4 12 20 12 20Z"/><path d="M6 12.5h3l1.5-2.5 2.2 4.5 1.3-2H18"/>',
    dumbbell: '<path d="M7 7v10M17 7v10M3.5 9.5v5M20.5 9.5v5M7 12h10"/>',
    footprints: '<path d="M7.5 3.5c1.9 0 3 2 3 4.4 0 2.2-.8 3.6-.8 5.1H5.6C5.6 11.3 4.5 10 4.5 7.9c0-2.4 1.1-4.4 3-4.4Z"/><path d="M5.7 15.5h3.9v1.2a1.95 1.95 0 0 1-3.9 0Z"/><path d="M16.5 7.5c1.9 0 3 2 3 4.4 0 2.1-1.1 3.4-1.1 5.1h-4.1c0-1.5-.8-2.9-.8-5.1 0-2.4 1.1-4.4 3-4.4Z"/><path d="M14.4 19.5h3.9v.3a1.95 1.95 0 0 1-3.9 0Z"/>',
    scale: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8.5 9.5a5 5 0 0 1 7 0L13 12h-2Z"/>',
    pill: '<rect x="2.6" y="8.2" width="18.8" height="7.6" rx="3.8" transform="rotate(-45 12 12)"/><path d="m8.6 8.6 6.8 6.8"/>',
    bed: '<path d="M3 18.5V6M3 14h18v4.5M21 14v-2a3 3 0 0 0-3-3h-7v5"/><circle cx="7" cy="10.8" r="1.7"/>',
    timer: '<circle cx="12" cy="13.5" r="7"/><path d="M12 13.5V9.8M9.5 3h5M18.2 7.3l1.3-1.3"/>',
    hourglass: '<path d="M6.5 3.5h11M6.5 20.5h11M7.5 3.5c0 4 4.5 5 4.5 8.5s-4.5 4.5-4.5 8.5M16.5 3.5c0 4-4.5 5-4.5 8.5s4.5 4.5 4.5 8.5"/>',
    target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.6"/><path d="M12 12h.01"/>',
    trophy: '<path d="M8 4h8v5.5a4 4 0 0 1-8 0Z"/><path d="M8 5.5H4.5c0 3 1.4 4.7 3.8 5M16 5.5h3.5c0 3-1.4 4.7-3.8 5M12 13.5v4M8.5 20.5h7M9.5 17.5h5"/>',
    flame: '<path d="M12 21a6.5 6.5 0 0 1-6.5-6.5c0-3 2-4.6 3-6.8.6 1.3 1.2 2 2.2 2.6C10.4 7 11.6 4.6 13.8 3c.2 3.2 4.7 5.6 4.7 11.5A6.5 6.5 0 0 1 12 21Z"/><path d="M12 21a2.7 2.7 0 0 1-2.7-2.7c0-1.6 1.3-2.4 2.7-4.3 1.4 1.9 2.7 2.7 2.7 4.3A2.7 2.7 0 0 1 12 21Z"/>',
    leaf: '<path d="M5 19c0-9 5.5-14 15-14.5C20 14 15 19.5 6.5 19.5"/><path d="M4 21c1.6-5.2 4.8-9 10-11.5"/>',
    droplet: '<path d="M12 3.5s6.5 6.6 6.5 11a6.5 6.5 0 0 1-13 0c0-4.4 6.5-11 6.5-11Z"/>',
    cloud: '<path d="M7 18.5a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 10.6a4 4 0 0 1-.5 7.9Z"/>',
    'cloud-rain': '<path d="M7 15.5a4.5 4.5 0 0 1-.6-8.96A6 6 0 0 1 18 7.6a4 4 0 0 1-.5 7.9Z"/><path d="M8.5 18.5 7.5 21M12.5 18.5l-1 2.5M16.5 18.5l-1 2.5"/>',
    thermometer: '<path d="M10 14.2V5.5a2 2 0 0 1 4 0v8.7a4 4 0 1 1-4 0Z"/><path d="M12 9v8"/>',
    mountain: '<path d="m2.5 19.5 6.8-12 4.2 7 2.3-3.5 5.7 8.5Z"/>',
    compass: '<circle cx="12" cy="12" r="8.5"/><path d="m15.5 8.5-2 5-5 2 2-5Z"/>',
    plane: '<path d="M21 3.5 3 10.2l6 2.8 2.8 6Z"/><path d="m9 13 4.5-4.5"/>',
    car: '<path d="M4.5 16.5V12l2-5h11l2 5v4.5"/><path d="M3.5 12h17M4.5 16.5h15M6.5 16.5V19M17.5 16.5V19"/><path d="M7.5 14.2h.01M16.5 14.2h.01"/>',
    bike: '<circle cx="6" cy="16" r="3.5"/><circle cx="18" cy="16" r="3.5"/><path d="M6 16 9.5 8.5h5.2L18 16M9.5 8.5 12 16M8 6h3M14.7 8.5l-1-3h2.3"/>',
    building: '<rect x="5" y="3.5" width="14" height="17" rx="1.5"/><path d="M9 8h.01M12 8h.01M15 8h.01M9 12h.01M12 12h.01M15 12h.01M10.5 20.5v-4h3v4"/>',
    gift: '<rect x="3.5" y="9" width="17" height="4" rx="1"/><path d="M5 13v7.5h14V13M12 9v11.5"/><path d="M12 9S9.5 3.5 7.2 5.2 8.5 9 12 9Zm0 0s2.5-5.5 4.8-3.8S15.5 9 12 9Z"/>',
    coffee: '<path d="M4.5 9.5h12v5a5 5 0 0 1-5 5h-2a5 5 0 0 1-5-5Z"/><path d="M16.5 11h1.5a2.5 2.5 0 0 1 0 5h-1.9M8 3.5v3M12 3.5v3"/>',
    utensils: '<path d="M6 3.5v6a2 2 0 0 0 4 0v-6M8 3.5v17"/><path d="M17.5 20.5v-7h-2.3c0-5.2.9-8.7 2.3-10Z"/>',
    music: '<path d="M9 18V5.5l11-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
    film: '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M8 4v16M16 4v16M3.5 9.3H8M3.5 14.7H8M16 9.3h4.5M16 14.7h4.5"/>',
    play: '<path d="M7.5 4.5 19 12 7.5 19.5Z"/>',
    tv: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M8.5 21.5h7M9 2.8l3 3.2 3-3.2"/>',
    gamepad: '<path d="M7.5 7.5h9a5 5 0 0 1 4.6 7l-.5 1.2a2.3 2.3 0 0 1-4 .5L15.5 15h-7l-1.1 1.2a2.3 2.3 0 0 1-4-.5L2.9 14.5a5 5 0 0 1 4.6-7Z"/><path d="M8 10v3M6.5 11.5h3M15.5 10.5h.01M17.5 12.5h.01"/>',
    camera: '<path d="M4 8h3l1.5-2.5h7L17 8h3a1 1 0 0 1 1 1v9.5a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1Z"/><circle cx="12" cy="13.5" r="3.5"/>',
    headphones: '<path d="M4 15v-2.5a8 8 0 0 1 16 0V15"/><rect x="3.5" y="14" width="4" height="6.5" rx="1.5"/><rect x="16.5" y="14" width="4" height="6.5" rx="1.5"/>',
    newspaper: '<path d="M4 5h13v14.5H5.5A1.5 1.5 0 0 1 4 18Z"/><path d="M17 9h3v9a1.5 1.5 0 0 1-3 0M7.5 9h6M7.5 12.5h6M7.5 16h3.5"/>',
    rss: '<path d="M4.5 11a8.5 8.5 0 0 1 8.5 8.5M4.5 4.5a15 15 0 0 1 15 15"/><circle cx="5.8" cy="18.2" r="1.3" fill="currentColor"/>',
    megaphone: '<path d="M4 10v4l3 .5L17.5 19V5L7 9.5Z"/><path d="M8 14.8V18a2 2 0 0 0 4 0v-1.3M20.5 10v4"/>',
    bulb: '<path d="M9 17.5h6M10 20.5h4"/><path d="M8.5 14.5a6 6 0 1 1 7 0c-.6.5-1 1.2-1 2V17h-5v-.5c0-.8-.4-1.5-1-2Z"/>',
    wrench: '<path d="M14.6 6.2a4 4 0 0 0-5.3 5.2L3.5 17.2a1.9 1.9 0 0 0 2.7 2.7l5.8-5.8a4 4 0 0 0 5.2-5.3l-2.4 2.4-2.3-.4-.4-2.3Z"/>',
    puzzle: '<path d="M9.5 5.5a2 2 0 0 1 4 0V7H17v3.5h1.5a2 2 0 0 1 0 4H17V19h-4.2v-1.5a2 2 0 0 0-4 0V19H5v-4.5h1a2 2 0 0 0 0-4H5V7h4.5Z"/>',
    palette: '<path d="M12 3.5a8.5 8.5 0 0 0 0 17c1.4 0 2-.9 2-1.9 0-1.2-1-1.5-1-2.6a2 2 0 0 1 2-2h2a3.5 3.5 0 0 0 3.5-3.5c0-3.9-3.8-7-8.5-7Z"/><path d="M7.5 12h.01M9 8h.01M13.5 7h.01M17 10h.01"/>',
    type: '<path d="M5 7V5h14v2M12 5v14.5M9 19.5h6"/>',
    sliders: '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>',
    cursor: '<path d="m5 3.5 5.3 16 2.4-6.6 6.6-2.4Z"/><path d="m13.5 13.5 5.5 5.5"/>',
    form: '<rect x="3.5" y="4" width="17" height="6" rx="1.5"/><rect x="3.5" y="14" width="10" height="6" rx="1.5"/><path d="M7 7h.01M17 15.5v3M15.5 17h3"/>',
    bookmark: '<path d="M6.5 3.5h11v17l-5.5-4.2-5.5 4.2Z"/>',
    flag: '<path d="M5 21V4M5 4.5h12.5l-2.5 4 2.5 4H5"/>',
    hash: '<path d="M9.5 3.5 7.5 20.5M16.5 3.5l-2 17M4 9h16.5M3.5 15H20"/>',
    'check-circle': '<circle cx="12" cy="12" r="8.5"/><path d="m8.3 12.3 2.5 2.5 4.9-5.3"/>',
    'plus-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M12 8v8M8 12h8"/>',
    'x-circle': '<circle cx="12" cy="12" r="8.5"/><path d="m9 9 6 6M15 9l-6 6"/>',
    circle: '<circle cx="12" cy="12" r="8.5"/>',
    paw: '<circle cx="6.5" cy="10" r="1.8"/><circle cx="10" cy="6" r="1.8"/><circle cx="14" cy="6" r="1.8"/><circle cx="17.5" cy="10" r="1.8"/><path d="M12 11.5c2.8 0 5 2.9 5 5.2 0 1.6-1.3 2.3-2.5 2.3-1 0-1.5-.5-2.5-.5s-1.5.5-2.5.5c-1.2 0-2.5-.7-2.5-2.3 0-2.3 2.2-5.2 5-5.2Z"/>',
    tree: '<path d="M12 21v-6.5"/><path d="M12 3.5a4.5 4.5 0 0 1 4.3 5.8A4 4 0 0 1 15 17H9a4 4 0 0 1-1.3-7.7A4.5 4.5 0 0 1 12 3.5Z"/>',
    'grad-cap': '<path d="m2.5 9.5 9.5-5 9.5 5-9.5 5Z"/><path d="M6.5 11.8V16c0 1.4 2.5 2.8 5.5 2.8s5.5-1.4 5.5-2.8v-4.2M21.5 9.5V15"/>',
    briefcase: '<rect x="3" y="7.5" width="18" height="12" rx="2"/><path d="M9 7.5V6a1.5 1.5 0 0 1 1.5-1.5h3A1.5 1.5 0 0 1 15 6v1.5M3 13h18"/>',
    basket: '<path d="m4 10 1.8 9.5h12.4L20 10Z"/><path d="M2.5 10h19M8.5 10l2-5.5M15.5 10l-2-5.5M9.5 13.5v3M14.5 13.5v3"/>',
    recycle: '<path d="m7.5 10-3 5.2a2 2 0 0 0 1.7 3H9M9 18.2l-2-2M9 18.2l-2 2"/><path d="m13.5 5.5-1.2-2a2 2 0 0 0-3.5 0L7 6.7M7 6.7l2.8-.7M7 6.7l-.7-2.8"/><path d="m16 9.5 3.5 5.7a2 2 0 0 1-1.7 3H13M13 18.2l2-2M13 18.2l2 2"/>',
  };

  const CADRE = ['star', 'heart', 'bell', 'calendar', 'clock', 'pin', 'map', 'user', 'users', 'tag', 'folder', 'file', 'image', 'link',
    'external', 'search', 'filter', 'refresh', 'download', 'upload', 'pen', 'trash', 'copy', 'check', 'x', 'plus', 'minus', 'lock',
    'shield', 'key', 'globe', 'server', 'plug', 'sparkle', 'bolt', 'book', 'code', 'terminal', 'mail', 'chat', 'phone', 'eye',
    'info', 'alert', 'smile', 'sun', 'moon', 'archive', 'inbox', 'send', 'video', 'repeat', 'settings', 'tools'];

  /* Les icônes du cadre que le sprite d'une des deux maquettes n'a pas encore (celui d'Android, pour la plupart) :
     leurs tracés sont ceux du sprite du client web, posés seulement là où ils manquent. */
  const REPLI = {
    tag: '<path d="M3.5 12.3V4.5a1 1 0 0 1 1-1h7.8l8.7 8.7-8.5 8.5Z"/><circle cx="8" cy="8" r="1.4"/>',
    filter: '<path d="M3.5 5h17l-6.5 7.6V19l-4 2v-8.4Z"/>',
    upload: '<path d="M12 15.5V4M7 8.5l5-5 5 5M5 20.5h14"/>',
  };

  const NS = 'http://www.w3.org/2000/svg';
  function poser() {
    if (document.getElementById('kit-sprite')) return;
    const svg = document.createElementNS(NS, 'svg');
    svg.id = 'kit-sprite';
    svg.setAttribute('class', 'sprite');
    svg.setAttribute('aria-hidden', 'true');
    svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
    const tous = Object.assign({}, REPLI, KIT);
    svg.innerHTML = Object.keys(tous).filter((n) => !document.getElementById('i-' + n))
      .map((n) => `<symbol id="i-${n}" viewBox="0 0 24 24" fill="none">${tous[n]}</symbol>`).join('');
    document.body.insertBefore(svg, document.body.firstChild);
  }
  if (document.body) poser(); else document.addEventListener('DOMContentLoaded', poser);

  window.MIKA_KIT_ICONES = { kit: Object.keys(KIT), cadre: CADRE, toutes: [...Object.keys(KIT), ...CADRE] };
})();
