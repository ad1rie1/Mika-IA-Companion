/* Les liens entre personnes (ADR 0357, 0358) — validé le 2026-12-07 (« go »). Posé par-dessus l'écran Contacts
   validé, sans le retoucher : sur la fiche d'une personne, « Son entourage » — qui elle est pour toi et pour les
   autres. Un lien n'a pas de mots à lui : chaque entrée est une phrase que Mika garde, avec en tête qui elle relie à
   la personne et la sorte du lien. Une phrase qui dit un lien paraît ici, et plus dans « Ce que Mika en sait ».
   Sans croix : le « ✕ » proposé sur une entrée a été écarté (ADR 0358). `?liens=0` montre la fiche sans. */
(function () {
  const E = M.ecrans.contacts;
  if (!E || new URLSearchParams(location.search).get('liens') === '0') return;
  const { h, ico, av } = M;

  /* Qui : 'toi', la clé d'une personne de la maquette (`M.who`) et sa fiche, ou un nom seul (connu par ce que tu en
     as dit). Une entrée : [[qui, sorte, état?]…], la phrase, d'où elle vient. */
  const QUI = { toi: { nom: 'Toi', cle: 'adrien' }, lea: { cle: 'lea', id: 'lea' }, maman: { cle: 'maman', id: 'maman' },
    julien: { cle: 'julien', id: 'julien' }, claire: { cle: 'claire', id: 'claire' }, marc: { cle: 'marc', id: 'marc' },
    ines: { nom: 'Inès', c: 6, id: 'ines' }, tom: { nom: 'Tom', c: 4 } };
  const MERE = 'Maman est votre mère, à Léa et à toi.';
  const FAC = 'Inès est une amie de Léa, depuis la fac.';
  const EX = 'Léa et Julien ont été ensemble deux ans ; c\'est fini depuis l\'été dernier.';
  const CHEF = 'Marc est ton chef et celui de Claire, chez Lumen Conseil.';
  const PAR_TOI = 'raconté par toi · ';
  const LIENS = {
    'Léa Moreau': [
      [[['toi', 'famille']], 'Léa est ta sœur ; elle vit à Lille.', PAR_TOI + 'il y a 3 semaines'],
      [[['maman', 'famille']], MERE, PAR_TOI + 'il y a 3 semaines'],
      [[['ines', 'amitié']], FAC, PAR_TOI + 'il y a 5 j'],
      [[['julien', 'en couple', 'fini']], EX, PAR_TOI + 'il y a 2 semaines'],
      [[['tom', 'en couple', 'incertain']], 'Léa verrait quelqu\'un, un certain Tom ; tu n\'en es pas sûr.', PAR_TOI + 'hier'],
    ],
    Maman: [[[['toi', 'famille'], ['lea', 'famille']], MERE, PAR_TOI + 'il y a 3 semaines']],
    'Inès': [[[['lea', 'amitié']], FAC, PAR_TOI + 'il y a 5 j']],
    'Julien Roux': [
      [[['toi', 'amitié']], 'Julien est ton ami proche ; vous randonnez ensemble depuis dix ans.', PAR_TOI + 'il y a 1 mois'],
      [[['lea', 'en couple', 'fini']], EX, PAR_TOI + 'il y a 2 semaines'],
    ],
    'Claire Dubois': [
      [[['toi', 'travail']], 'Claire et toi travaillez ensemble sur le projet Lumen ; c\'est elle qui le pilote.', PAR_TOI + 'il y a 2 semaines'],
      [[['marc', 'travail']], CHEF, PAR_TOI + 'il y a 1 mois'],
    ],
    'Marc Delmas': [[[['toi', 'travail'], ['claire', 'travail']], CHEF, PAR_TOI + 'il y a 1 mois']],
  };

  function personne([k, sorte, etat]) {
    const q = QUI[k], nom = q.nom || M.who(q.cle).nom;
    const dedans = `${av(q.cle || { nom, c: q.c }, 'xs')}<b>${h(nom)}</b>`;
    const lien = `<span class="tag${etat ? ' cl-' + etat : ''}">${h(sorte)}${etat ? ` · ${h(etat)}` : ''}</span>`;
    if (k === 'toi') return `<span class="cl-qui"><span class="cl-nom">${dedans}</span>${lien}</span>`;
    return `<span class="cl-qui"><button class="cl-nom" type="button" ${q.id ? `data-cx="${q.id}"` : `data-cl-hors="${h(nom)}"`} title="Sa fiche">${dedans}</button>${lien}</span>`;
  }
  const entree = ([qui, phrase, source]) => `<li><div class="cl-tete">${qui.map(personne).join('')}</div>
    <p>${h(phrase)}</p><small>${h(source)}</small></li>`;

  function greffer(body) {
    const nom = (body.querySelector('.cx-card .ct-head h2') || {}).textContent;
    const liens = LIENS[nom], colonne = body.querySelector('.cx-card .ct-cols > div');
    if (!liens || !colonne) return;
    colonne.insertAdjacentHTML('beforeend', `<h4 class="rd-h4 cl-h4">${ico('sparkle', 'sm')}Son entourage</h4>
      <ul class="cx-sait cl-liens">${liens.map(entree).join('')}</ul>
      <p class="small muted cl-note">Seulement ce que tu lui as dit ou montré toi-même de ses proches.</p>`);
  }

  const rendu0 = E.rendu, monte0 = E.monte, notes0 = E.notes;
  E.rendu = (body, ctx) => { rendu0(body, ctx); greffer(body); };
  E.monte = (sec) => {
    monte0(sec);
    M.on(sec, '[data-cl-hors]', 'click', (e, b) => M.toast(`Maquette : ouvrirait la fiche de ${b.dataset.clHors}, connu seulement par ce que tu en as dit.`, { ico: 'user' }));
  };
  E.notes = (ctx) => [
    { groupe: 'Validé le 2026-12-07', statut: 'existe', titre: 'Les liens entre personnes', texte: 'le moteur les garde et les lit dans les deux sens ; un lien se dit par la phrase qui le porte, et part avec elle', src: 'ADR 0357' },
    { statut: 'existe', titre: '« Son entourage » sur la fiche', texte: 'une entrée par phrase qui dit un lien : qui elle relie à la personne, la sorte (famille, en couple, amitié, travail, connaissance, en froid), l\'état (fini, incertain) ; seulement ce que tu lui as dit ou montré toi-même', src: 'ties, dans GET /api/moi/contacts/fiche' },
    { statut: 'existe', titre: 'Une phrase, un seul endroit', texte: 'ce qui dit un lien paraît dans l\'entourage et plus dans « Ce que Mika en sait » ; sans croix : une entrée ne s\'oublie pas d\'ici (on le lui dit, ou une opératrice dément la croyance)', src: 'ADR 0358' },
    ...notes0(ctx)];
})();
