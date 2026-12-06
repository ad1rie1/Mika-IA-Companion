/* Mika dans le chat, à sa place (proposé le 2026-12-06 ; validé : la fenêtre, ADR 0340).

   Aujourd'hui, elle tient tout le fond de la conversation : le fil n'a qu'une bande en bas (3 ou 4 bulles sur un S25),
   les bulles s'effacent en montant avant son visage, relire l'historique la met en retrait derrière le texte, et la
   ligne des accords mange encore la bande. #chat/reel le montre aux proportions de l'app (le cadre d'`AvatarBackdrop`,
   la bande de `ChatConversation`). Trois façons de lui faire sa place sans qu'elle prenne celle du fil, posées
   par-dessus l'écran Chat validé, sans le retoucher :

   - #chat/scene : la scène en haut, qui se replie. Au repos, elle se tient dans une scène au-dessus du fil et rien ne
     passe sur elle ; relire l'historique, écrire ou déplier un accord la replie dans la barre du haut, son visage en
     pastille ; revenir en bas, le clavier fermé, la redéplie. Comme le client web, qui la montre en grand à côté du fil
     ou dans sa pastille. États : /historique, /ecrit, /accord, /nuit.
   - #chat/fenetre : sa fenêtre flottante. Le fil prend tout l'écran ; elle vit dans une petite fenêtre qu'on glisse
     d'un coin à l'autre, qu'on agrandit d'un toucher, qu'on range contre le bord. États : /grande, /ecrit, /rangee.
   - #chat/fond : le fond d'aujourd'hui, allégé. Plus petite et plus haut, le fil a les deux tiers de l'écran. État :
     /ecrit.

   Dans l'app, c'est sa 3D (Filament) qui tient le cadre ; ici, ses portraits pré-rendus. Les gestes se jugent en vrai :
   faire défiler le fil, toucher le champ (le clavier s'ouvre), toucher le fil (il se ferme), déplier la ligne des
   accords, glisser la fenêtre. */
(function () {
  const { h, D } = A;
  const C0 = A.vue && A.vue('chat');
  if (!C0) return;
  const PORTRAITS = '../app/src/main/assets/avatar/';

  const sombre = () => document.documentElement.dataset.theme === 'dark';
  const sb = () => parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sb')) || 0;
  /** La lumière de son humeur (claire, sombre) et le fond de l'écran. */
  function aura(hm) {
    const [clair, fonce] = D.auras[D.aura[hm] || 'neutre'];
    return sombre() ? [fonce, '#131318'] : [clair, '#fdfcff'];
  }
  /** Son portrait, de largeur `w`, le centre de son visage posé en (cx, cy). */
  function portrait(hm, w, cx, cy) {
    const p = D.portraits[hm] || D.portraits.neutral;
    const hh = w * 1440 / 1080;
    return `<img class="pv-img" src="${PORTRAITS}${hm}.webp" alt="" style="width:${w.toFixed(0)}px;left:${(cx - p.f[0] * w).toFixed(0)}px;top:${(cy - p.f[1] * hh).toFixed(0)}px" onerror="this.remove()">`;
  }
  /** Sans transition le temps d'une image : l'état d'une route se pose d'emblée. */
  function instant(root) {
    root.classList.add('pv-instant');
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('pv-instant')));
  }
  /** Le fil reste collé en bas pendant `ms` (le temps qu'une scène se déplie ou qu'un clavier s'ouvre). */
  function suivreLeBas(thread, ms) {
    const fin = performance.now() + ms;
    const pas = () => { thread.scrollTop = thread.scrollHeight; if (performance.now() < fin) requestAnimationFrame(pas); };
    pas();
  }

  // ── Le clavier du téléphone, dessiné (celui de Serveurs) : il s'ouvre au champ, se ferme en touchant le fil ──
  function clavier() {
    const r = (keys, cls) => `<div class="sv-kb-r${cls ? ' ' + cls : ''}">${keys.map((k) => `<span class="sv-kb-k${k.length > 1 ? ' w' : ''}">${h(k)}</span>`).join('')}</div>`;
    return `<div class="sv-kbd pv-kbd" aria-hidden="true">${r('azertyuiop'.split(''))}${r('qsdfghjklm'.split(''))}${r(['⇧', ...'wxcvbn'.split(''), '\'', '⌫'])}${r(['?123', ',', 'espace', '.', '⏎'], 'bas')}</div>`;
  }
  function clavierVivant(root, ouvert, quand) {
    const input = root.querySelector('[data-input]'), thread = root.querySelector('.thread');
    const montrer = (oui) => {
      const k = root.querySelector('.pv-kbd');
      if (oui === !!k) return;
      if (oui) root.querySelector('.composer').insertAdjacentHTML('afterend', clavier());
      else k.remove();
      root.classList.toggle('pv-clavier', oui);
      quand(oui);
      suivreLeBas(thread, 380);
    };
    if (input) input.addEventListener('focus', () => montrer(true));
    if (thread) thread.addEventListener('pointerdown', () => { if (input) input.blur(); montrer(false); });
    if (ouvert) montrer(true);
    return montrer;
  }

  // ── Aujourd'hui, aux proportions de l'app ─────────────────────────────
  /** Relire l'historique : le fil prend tout l'écran, elle se met en retrait (aujourd'hui et le fond allégé). */
  function recul(root) {
    const thread = root.querySelector('.thread');
    let avant = Infinity;
    thread.addEventListener('scroll', () => {
      const t = thread.scrollTop, reste = thread.scrollHeight - t - thread.clientHeight;
      const monte = t < avant - 1;
      avant = t;
      if (monte && reste > 24) root.classList.add('pv-recul');
      else if (!monte && reste < 2 && root.classList.contains('pv-recul')) { root.classList.remove('pv-recul'); suivreLeBas(thread, 380); }
    }, { passive: true });
  }
  function reel(root) {
    const st = root.querySelector('.stage');
    const W = root.clientWidth || 384, H = root.clientHeight || 832, s = sb(), haut = s + 64;
    // AvatarBackdrop.stageFrame : un cadre 3:4 de la largeur de l'écran, la tête juste sous la barre du haut
    const fw = Math.min(W, 560, H * 0.95 / (4 / 3)), fh = fw * 4 / 3, fl = (W - fw) / 2, ft = haut - fh * 0.045;
    if (st) st.innerHTML = `<img class="pv-img pv-cadre" src="${PORTRAITS}${D.mika.humeur}.webp" alt="" style="left:${fl.toFixed(0)}px;top:${ft.toFixed(0)}px;width:${fw.toFixed(0)}px" onerror="this.remove()">`;
    // ChatConversation : la bande sous son visage (son menton + 22 dp), au moins 168 dp, sinon 42 % du fil, fondue sur 40 dp
    const r = root.getBoundingClientRect();
    const bas = (root.querySelector('.tray') || root.querySelector('.composer')).getBoundingClientRect().top - r.top;
    const bande = Math.max(168, (bas - haut) * 0.42);
    const limite = Math.min(Math.max(ft + fh * 0.347 + 22, bas - bande), bas - 168);
    root.style.setProperty('--pv-inset', `${Math.max(0, limite - 40 - haut).toFixed(0)}px`);
    recul(root);
  }

  // ── A. La scène en haut, qui se replie ────────────────────────────────
  const SCENE = 216;   // sous la barre du haut : sa tête et ses épaules
  function scene(root, etat) {
    root.querySelector('.stage')?.remove();
    const W = root.clientWidth || 384, haut = sb() + 64, nuit = etat === 'nuit';
    const hm = nuit ? 'sleep' : D.mika.humeur;
    const [a, b] = aura(hm);
    root.style.setProperty('--pv-h', `${haut + SCENE}px`);
    const dit = nuit ? 'elle dort · depuis 23:40' : `${D.mika.humeurDite} · ${D.mika.fait}`;
    root.insertAdjacentHTML('afterbegin', `<div class="pv-stage${nuit ? ' nuit' : ''}" style="--aura-a:${a};--aura-b:${b}" aria-hidden="true">
        ${portrait(hm, W * 1.22, W / 2, haut + 64)}${nuit ? '<span class="pv-z" style="left:68%;top:' + (haut + 2) + 'px"><i>z</i><i>z</i><i>z</i></span>' : ''}</div>
      <button class="pv-cap" type="button" data-go="#mika" title="Ce qu'elle fait"><b>Mika</b><small>${h(dit)}</small></button>`);
    if (nuit) {
      const mh = root.querySelector('.mika-head');
      mh.querySelector('.face-wrap').outerHTML = `<span class="face-wrap">${A.face(40, 'sleep')}<i class="on-dot"></i></span>`;
      mh.querySelector('small').textContent = 'elle dort';
    }

    const thread = root.querySelector('.thread');
    const raisons = new Set();
    let verrou = 0, avant = Infinity;
    const maj = () => {
      const plie = raisons.size > 0;
      if (plie === root.classList.contains('pv-plie')) return;
      root.classList.toggle('pv-plie', plie);
      verrou = Date.now() + 380;
      if (!plie) suivreLeBas(thread, 380);
    };
    const plier = (raison, oui) => { if (oui) raisons.add(raison); else raisons.delete(raison); maj(); };

    // relire l'historique la replie ; revenir tout en bas la redéplie
    thread.addEventListener('scroll', () => {
      const t = thread.scrollTop, reste = thread.scrollHeight - t - thread.clientHeight;
      const monte = t < avant - 1;
      avant = t;
      if (Date.now() < verrou) return;
      if (monte && reste > 24) plier('historique', true);
      else if (!monte && reste < 2) plier('historique', false);
    }, { passive: true });
    // écrire la replie (le clavier prend la moitié de l'écran)
    const montrer = clavierVivant(root, etat === 'ecrit', (oui) => plier('clavier', oui));
    // la ligne des accords dépliée la replie
    const fold = root.querySelector('.tray-fold');
    const accordOuvert = () => { const o = root.querySelector('.tray-open'); return !!o && !o.hidden; };
    if (fold) fold.addEventListener('click', () => setTimeout(() => plier('accord', accordOuvert())));
    // repliée, toucher son visage la redéplie (son nom et sa ligne ouvrent toujours « Ce qu'elle fait »)
    root.addEventListener('click', (e) => {
      if (!root.classList.contains('pv-plie') || !e.target.closest('.mika-head .face-wrap')) return;
      e.preventDefault();
      e.stopPropagation();
      montrer(false);
      raisons.clear();
      maj();
    }, true);

    if (etat === 'accord' || etat === 'ecrit' || etat === 'historique') instant(root);
    if (etat === 'accord') plier('accord', accordOuvert());
    if (etat === 'historique') {
      requestAnimationFrame(() => {
        plier('historique', true);
        thread.scrollTop = thread.scrollHeight - thread.clientHeight - 430;
        avant = thread.scrollTop;
      });
    }
  }

  // ── B. Sa fenêtre flottante ───────────────────────────────────────────
  const TAILLES = { petite: [112, 150], grande: [212, 284] };
  function fenetre(root, etat) {
    root.querySelector('.stage')?.remove();
    root.querySelector('.top')?.classList.remove('clear');
    const hm = D.mika.humeur, [a, b] = aura(hm);
    const f = { coin: 'hd', grande: etat === 'grande', rangee: etat === 'rangee' };
    root.insertAdjacentHTML('beforeend', `<div class="pv-pip" role="img" aria-label="Mika" style="--aura-a:${a};--aura-b:${b}"></div>`);
    const pip = root.querySelector('.pv-pip');
    function placer() {
      const [w, hg] = TAILLES[f.grande ? 'grande' : 'petite'];
      const W = root.clientWidth, r = root.getBoundingClientRect();
      const bas = (root.querySelector('.tray') || root.querySelector('.composer')).getBoundingClientRect().top - r.top;
      const droite = f.coin[1] === 'd';
      const x = f.rangee ? (droite ? W - 30 : 30 - w) : (droite ? W - w - 12 : 12);
      const y = f.coin[0] === 'h' ? sb() + 64 + 10 : bas - hg - 10;
      Object.assign(pip.style, { width: `${w}px`, height: `${hg}px`, left: `${x}px`, top: `${y}px` });
      pip.classList.toggle('rangee', f.rangee);
      root.classList.toggle('pv-pip-rangee', f.rangee);
      pip.classList.toggle('gauche', !droite);
    }
    function peindre() {
      const [w, hg] = TAILLES[f.grande ? 'grande' : 'petite'];
      pip.innerHTML = `${portrait(hm, w * 1.75, w / 2, hg * 0.36)}<i class="pv-pip-dot"></i>`;
      placer();
    }
    // la glisser : lâchée, elle va au coin le plus proche ; poussée contre un bord, elle s'y range
    let tir = null;
    pip.addEventListener('pointerdown', (e) => {
      tir = { x0: e.clientX, y0: e.clientY, l: pip.offsetLeft, t: pip.offsetTop, bouge: false };
      pip.setPointerCapture(e.pointerId);
    });
    pip.addEventListener('pointermove', (e) => {
      if (!tir) return;
      const dx = e.clientX - tir.x0, dy = e.clientY - tir.y0;
      if (!tir.bouge && Math.hypot(dx, dy) < 6) return;
      tir.bouge = true;
      pip.classList.add('tire');
      pip.style.left = `${tir.l + dx}px`;
      pip.style.top = `${tir.t + dy}px`;
    });
    pip.addEventListener('pointerup', () => {
      if (!tir) return;
      const t = tir;
      tir = null;
      pip.classList.remove('tire');
      if (!t.bouge) {
        // un toucher : rangée, elle revient ; sinon elle s'agrandit ou rapetisse
        if (f.rangee) f.rangee = false; else f.grande = !f.grande;
        peindre();
        return;
      }
      const W = root.clientWidth, cx = pip.offsetLeft + pip.offsetWidth / 2, cy = pip.offsetTop + pip.offsetHeight / 2;
      f.rangee = cx < 36 || cx > W - 36;
      if (f.rangee) f.grande = false;
      f.coin = (cy < root.clientHeight / 2 ? 'h' : 'b') + (cx < W / 2 ? 'g' : 'd');
      peindre();
    });
    instant(root);
    peindre();
    clavierVivant(root, etat === 'ecrit', () => requestAnimationFrame(placer));
  }

  // ── C. Le fond, allégé ────────────────────────────────────────────────
  function fond(root, etat) {
    const st = root.querySelector('.stage');
    const W = root.clientWidth || 384, haut = sb() + 64;
    if (st) st.innerHTML = portrait(D.mika.humeur, W * 0.86, W / 2, haut + 86);
    recul(root);
    clavierVivant(root, etat === 'ecrit', () => {});
  }

  // ── Ce que le panneau en dit ──────────────────────────────────────────
  const NOTES = {
    reel: () => ({
      titre: 'Chat · aujourd\'hui, aux proportions de l\'app',
      reprend: [
        'L\'écran tel qu\'il est sur ton téléphone : son cadre 3:4 de toute la largeur, la tête sous la barre ; le fil n\'a que la bande sous son menton, au moins 168 dp ou 42 % de la place, son haut fondu.',
        'Sur un S25, trois ou quatre bulles. Une bulle qui monte se dissout avant son visage ; la ligne des accords, puis le clavier, mangent la bande.',
        'Remonter dans le fil rend tout l\'écran au texte, et elle reste derrière, en retrait : le texte passe sur elle.',
      ],
      trancher: ['Les trois propositions ci-dessous (Scène, Fenêtre, Fond allégé) : laquelle ?'],
    }),
    scene: (etat) => ({
      titre: `Chat · la scène en haut${etat === 'historique' ? ', repliée pour relire' : etat === 'ecrit' ? ', repliée pour écrire' : etat === 'accord' ? ', repliée par un accord' : etat === 'nuit' ? ', la nuit' : ''}`,
      reprend: [
        'Au repos, Mika se tient dans une scène au-dessus du fil : sa tête et ses épaules, dans la lumière de son humeur (sa 3D dans l\'app). Rien ne passe sur elle, aucune bulle ne s\'efface : le fil commence sous la scène, sur un fond plein.',
        'Son nom et ce qu\'elle fait sont écrits en bas de la scène ; les toucher ouvre « Ce qu\'elle fait ». La barre du haut ne garde que ☰, la loupe et ⋮.',
        'Remonter dans le fil, toucher le champ (le clavier s\'ouvre) ou déplier la ligne des accords la replie : la barre du haut redevient pleine, son visage en pastille vivante, comme sur les autres écrans et dans le client web. Le fil a alors tout l\'écran.',
        'Revenir tout en bas, le clavier fermé et les accords repliés, la redéplie. Repliée, toucher son visage la redéplie à la main.',
        'Elle vit dans les deux tailles : elle te regarde quand tu écris, dit sa bulle, salue. Sa bulle arrive en bas du fil quand sa bouche commence à la dire, comme aujourd\'hui.',
        etat === 'nuit' ? 'La nuit : endormie dans la lumière bleue, les « z » au-dessus de sa tête ; en thème sombre, les étoiles.' : 'Sur un S25 : 280 dp de scène et 376 dp de fil au repos (255 aujourd\'hui) ; repliée, 592 dp de fil.',
      ],
      trancher: [
        'La hauteur de la scène au repos : sa tête et ses épaules (ici, un gros quart de l\'écran), ou seulement son visage, plus serré ?',
        'Clavier ouvert : repliée en pastille (le fil garde le plus de place, ici), ou un bandeau sur son visage pour la voir te regarder écrire ?',
        'Ce qu\'elle dit : seulement dans sa bulle en bas du fil, ou aussi en sous-titre sur la scène, sous son visage, le temps qu\'elle le dise ?',
        'Faut-il un geste pour la replier à la main sans remonter dans le fil (balayer la scène vers le haut) ?',
      ],
    }),
    fenetre: (etat) => ({
      titre: `Chat · sa fenêtre flottante${etat === 'grande' ? ', agrandie' : etat === 'ecrit' ? ', en écrivant' : etat === 'rangee' ? ', rangée sur le bord' : ''}`,
      reprend: [
        'Le fil prend tout l\'écran, sur un fond plein, comme une messagerie ; la barre du haut garde son visage en pastille et ce qu\'elle fait.',
        'Mika vit dans une petite fenêtre (sa 3D, sa lumière) en haut à droite. On la glisse : lâchée, elle va au coin le plus proche.',
        'Un toucher l\'agrandit (sa tête et ses épaules), un autre la rapetisse. Poussée contre le bord, elle s\'y range : il ne dépasse qu\'une languette, qu\'un toucher ramène.',
        'Elle ne quitte jamais l\'écran du chat, même clavier ouvert, et le fil ne lui cède rien : elle passe par-dessus ce qui est derrière elle.',
      ],
      trancher: [
        'Elle cache un coin du fil (en haut à droite, tes bulles) : gênant, ou on la glisse là où elle ne dérange pas ?',
        'Où se met-elle par défaut : en haut à droite (ici), ou en bas, au-dessus du champ, près de ce qu\'elle dit ?',
        'Retenir sa place et sa taille d\'une ouverture à l\'autre ?',
      ],
    }),
    fond: (etat) => ({
      titre: `Chat · le fond allégé${etat === 'ecrit' ? ', en écrivant' : ''}`,
      reprend: [
        'Le fond d\'aujourd\'hui, en plus petit : son visage et ses épaules en haut, fondus vers la taille ; le fil commence sous son menton et a les deux tiers de l\'écran.',
        'Les bulles passent encore sur le bas de son corps, sur un fond plein ; relire l\'historique la met en retrait, comme aujourd\'hui.',
        'Le moins de changement : une affaire de réglages (son cadrage, la bande du fil).',
      ],
      trancher: ['Assez de place pour le fil, ou on reste dans le même défaut, en moins grave ?'],
    }),
  };

  const POSE = { reel, scene, fenetre, fond };
  A.ecran('chat', (args) => {
    const variante = args[0];
    if (!POSE[variante]) return C0(args);
    const etat = args[1] || '';
    const v = C0(etat === 'accord' ? ['accord'] : []);
    return { ...v, cls: `${v.cls} pv pv-${variante}`, after(root) { if (v.after) v.after(root); POSE[variante](root, etat); }, notes: NOTES[variante](etat) };
  });

  A.index('Chat · sa place (proposé)', [
    ['Aujourd\'hui, en vrai', '#chat/reel'],
    ['Scène', '#chat/scene'], ['Scène · relire', '#chat/scene/historique'], ['Scène · écrire', '#chat/scene/ecrit'],
    ['Scène · un accord', '#chat/scene/accord'], ['Scène · la nuit', '#chat/scene/nuit'],
    ['Fenêtre', '#chat/fenetre'], ['Fenêtre · grande', '#chat/fenetre/grande'], ['Fenêtre · écrire', '#chat/fenetre/ecrit'],
    ['Fenêtre · rangée', '#chat/fenetre/rangee'],
    ['Fond allégé', '#chat/fond'], ['Fond allégé · écrire', '#chat/fond/ecrit'],
  ]);
})();
