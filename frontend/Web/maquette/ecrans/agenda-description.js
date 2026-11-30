/* « À quoi il sert » : la description d'un agenda, écrite pour Mika — proposé le 2026-11-30, pas encore validé
   (ADR 0328). Posé par-dessus Paramètres › Agendas et l'écran Agenda, sans les retoucher :
   - dans « Ses agendas » d'un compte, sous le nom de chaque agenda, un champ « À quoi il sert, pour Mika… » (300
     caractères), enregistré par la barre du formulaire comme le nom ; une ligne sous le tableau dit que le texte reste
     ici, que Mika le lit aussi avec ceux à qui l'agenda est partagé, et que l'oubli d'une personne ne le réécrit pas ;
   - dans l'écran Agenda, le menu ⋯ d'un agenda montre sa description : la tienne, avec « Modifier » vers Paramètres ;
     celle de son propriétaire pour un agenda qu'on te partage, en lecture.
   ?desc=0 montre les écrans sans elle. Routes : #parametres/agendas/google (onglet « Ses agendas »),
   #parametres/agendas/lumen, #agenda/semaine (le ⋯ de « Perso », de « Agenda de Léa »). */
(function () {
  const P = M.ecrans.parametres;
  if (!P || !M.agenda || new URLSearchParams(location.search).get('desc') === '0') return;
  const { h, ico } = M;
  const { AG, proprio } = M.agenda;
  const MAX = 300;

  // Des descriptions d'exemple ; « Mon agenda » et « Calendrier » n'en ont pas encore.
  const EXEMPLES = {
    travail: 'Mes rendez-vous chez Lumen : réunions clients, comités, déplacements. Rien de perso ici.',
    perso: 'Ma vie à moi : sport, médecin, sorties. C\'est ici qu\'on ajoute ce qu\'on décide en parlant.',
    famille: 'Partagé chez Google avec Maman et Léa : anniversaires, repas, vacances. Tout le monde le lit : rien de privé.',
    feries: 'Les jours fériés : je ne travaille pas ces jours-là.',
    lea: 'Mes gardes à l\'hôpital, de jour ou de nuit. Quand j\'y suis, je ne réponds pas avant le soir.',
  };
  Object.entries(EXEMPLES).forEach(([id, t]) => { if (AG[id] && AG[id].pourMika == null) AG[id].pourMika = t; });

  // ── Paramètres › Agendas : le champ sous le nom ───────────────────────
  const AIDE = '« À quoi il sert » est écrit pour Mika : elle s\'en sert pour comprendre tes rendez-vous et choisir où en '
    + 'ajouter. Il reste ici, rien ne part chez le fournisseur. Elle le lit aussi avec ceux à qui tu partages l\'agenda, '
    + 'qui le voient sans pouvoir le changer. Si tu y nommes quelqu\'un, l\'oublier ne retire pas son nom d\'ici.';
  const compte = (t) => `${t.value.length} / ${MAX}`;
  function ajuster(t) { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; }
  function poser(body) {
    const tbl = body.querySelector('.ag-tbl');
    if (!tbl || tbl.classList.contains('ag-desc')) return false;
    tbl.classList.add('ag-desc');
    tbl.querySelectorAll('tbody tr').forEach((tr) => {
      const b = tr.querySelector('[data-agcoulp]'), nom = tr.querySelector('.ag-nom-in');
      const a = b && AG[b.dataset.agcoulp];
      if (!a || !nom) return;
      nom.closest('td').insertAdjacentHTML('beforeend', `<div class="ag-desc-wrap">
        <textarea class="ag-desc-in" rows="1" maxlength="${MAX}" data-agdesc="${a.id}" placeholder="À quoi il sert, pour Mika…"
          aria-label="À quoi sert « ${h(a.nom)} », pour Mika">${h(a.pourMika || '')}</textarea><span class="ag-desc-n"></span></div>`);
    });
    const aide = tbl.closest('.set-row').querySelector('.tbl-help');
    if (aide) aide.insertAdjacentHTML('afterend', `<p class="small muted ag-desc-aide">${ico('sparkle', 'xs')}<span>${AIDE}</span></p>`);
    tbl.querySelectorAll('.ag-desc-in').forEach((t) => { t.nextElementSibling.textContent = compte(t); });
    requestAnimationFrame(() => tbl.querySelectorAll('.ag-desc-in').forEach(ajuster));
    return true;
  }
  const rendu0 = P.rendu, monte0 = P.monte, notes0 = P.notes;
  P.rendu = (body, ctx) => {
    rendu0(body, ctx);
    if (ctx.onglet !== 'agendas' || !poser(body)) return;
    // la barre d'enregistrement relit le formulaire, champ neuf compris ; « Enregistrer » garde les descriptions
    const f = body.querySelector('[data-form]');
    if (f) M.formulaire(f, () => f.querySelectorAll('[data-agdesc]').forEach((t) => { AG[t.dataset.agdesc].pourMika = t.value.trim(); }));
  };
  P.monte = (sec) => {
    monte0(sec);
    sec.addEventListener('input', (e) => {
      const t = e.target.closest('[data-agdesc]');
      if (!t) return;
      ajuster(t);
      t.nextElementSibling.textContent = compte(t);
    });
    // un onglet caché ne mesure rien : on remesure en ouvrant « Ses agendas »
    const remesurer = () => requestAnimationFrame(() => sec.querySelectorAll('.ag-desc-in').forEach(ajuster));
    M.on(sec, '[data-agsousv]', 'click', remesurer);
    addEventListener('resize', remesurer);
  };
  P.notes = (ctx) => (ctx.onglet !== 'agendas' ? notes0(ctx) : [
    { groupe: 'Décidé le 2026-11-30 (ADR 0328)', statut: 'decide', titre: '« À quoi il sert », écrit pour Mika', texte: 'une description par agenda, réglée par son propriétaire comme le nom ; elle reste dans Mika, et celle du fournisseur n\'est pas reprise', src: 'docs/decisions/0328.md' },
    { statut: 'decide', titre: 'Où Mika la lit', texte: 'la liste de ses agendas (où elle choisit où ajouter), les rendez-vous qu\'elle cherche, et sa journée : chaque rendez-vous dit son agenda, chaque agenda du jour sa description, une fois ; citée, comme tout ce qui vient d\'un agenda : une donnée, pas une consigne' },
    { statut: 'decide', titre: 'Un agenda partagé garde sa description', texte: 'Mika la lit aussi avec qui le reçoit ; dans l\'Agenda, son menu ⋯ la montre, en lecture (voir « Agenda de Léa »)' },
    { groupe: 'À trancher', statut: 'À trancher', titre: 'La place du champ', texte: 'proposé : sous le nom, dans la colonne Agenda (une septième colonne ne tient pas) ; sinon, une fenêtre ouverte par un bouton « Pour Mika » sur chaque ligne' },
    { statut: 'À trancher', titre: 'Sa longueur', texte: 'proposé : 300 caractères, deux ou trois phrases ; assez pour dire à quoi il sert, pas pour écrire un mode d\'emploi' },
    { statut: 'À trancher', titre: 'La console', texte: 'proposé : la fiche d\'un compte la montre en lecture, sous le nom de chaque agenda, sans maquette à part' },
    ...notes0(ctx)]);

  // ── L'écran Agenda : le menu ⋯ d'un agenda ────────────────────────────
  // Le menu s'ouvre par le geste de l'écran ; ce geste-ci passe après lui et y ajoute la description.
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-screen="agenda"] [data-agmenu]');
    const a = b && AG[b.dataset.agmenu], m = [...document.querySelectorAll('body > .menu:not([hidden])')].pop();
    if (!a || !m || a.groupe === 'mika' || m.querySelector('.ag-desc-menu')) return;
    const mien = proprio(a);
    const qui = mien ? '' : ` · écrit par ${h(M.who(a.de).court)}`;
    const corps = a.pourMika ? `<p>${h(a.pourMika)}</p>`
      : `<p class="muted">${mien ? 'Rien encore : dis-lui à quoi il sert.' : 'Rien d\'écrit.'}</p>`;
    m.querySelector('.mh').insertAdjacentHTML('afterend', `<div class="ag-desc-menu"><small>${ico('sparkle', 'xs')}Pour Mika${qui}</small>${corps}
      ${mien ? `<button class="btn xs ghost" type="button" data-agdescedit="${a.id}">${ico('pen', 'xs')}Modifier</button>` : ''}</div><div class="msep"></div>`);
    const r = m.getBoundingClientRect();
    if (r.bottom > innerHeight - 8) m.style.top = Math.max(8, innerHeight - 8 - r.height) + 'px';
    M.on(m, '[data-agdescedit]', 'click', (ev, x) => {
      const ag = AG[x.dataset.agdescedit];
      M.fermerMenu();
      M.go('#parametres/agendas/' + ag.compte);
      setTimeout(() => {
        const t = document.querySelector('[data-agsousv="agendas"]');
        if (t) t.click();
        const c = document.querySelector(`[data-agdesc="${ag.id}"]`);
        if (c) { c.focus(); c.setSelectionRange(c.value.length, c.value.length); }
      }, 60);
    });
  });
})();
