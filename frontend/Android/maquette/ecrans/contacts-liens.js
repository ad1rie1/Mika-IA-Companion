/* Les liens entre personnes (ADR 0357) — proposé le 2026-12-07, pas encore validé. Posé par-dessus l'écran Contacts
   validé (`ecrans/contacts.js`), sans le retoucher : sur la fiche d'une personne, « Son entourage », en rose comme
   « Ce que Mika en sait » et juste avant — c'est sa mémoire aussi. Un lien n'a pas de mots à lui : chaque entrée est
   une phrase qu'elle garde, avec en tête qui elle relie à la personne et la sorte du lien. Celle du web
   (`frontend/Web/maquette/ecrans/contacts-liens.js`), adaptée au téléphone. `?liens=0` montre la fiche sans. */
(function () {
  const vue0 = A.vue && A.vue('contacts');
  if (!vue0 || new URLSearchParams(location.search).get('liens') === '0') return;
  const { h, ico, av } = A;

  /* Qui : 'toi', une personne de la maquette et sa fiche, ou un nom seul (connu par ce que tu en as dit).
     Une entrée : [[qui, sorte, état?]…], la phrase, d'où elle vient. */
  const QUI = { toi: { nom: 'Toi', cle: 'adrien' }, lea: { cle: 'lea', id: 'lea' }, maman: { cle: 'maman', id: 'maman' },
    julien: { cle: 'julien', id: 'julien' }, claire: { cle: 'claire', id: 'claire' }, marc: { cle: 'marc', id: 'marc' },
    ines: { nom: 'Inès', c: 6, id: 'ines' }, tom: { nom: 'Tom', c: 4 } };
  const MERE = 'Maman est votre mère, à Léa et à toi.';
  const FAC = 'Inès est une amie de Léa, depuis la fac.';
  const EX = 'Léa et Julien ont été ensemble deux ans ; c\'est fini depuis l\'été dernier.';
  const CHEF = 'Marc est ton chef et celui de Claire, chez Lumen Conseil.';
  const RACONTE = 'd\'après ce que tu lui as raconté';   // les mots de la fiche validée
  const LIENS = {
    lea: [
      [[['toi', 'famille']], 'Léa est ta sœur ; elle vit à Lille.', RACONTE],
      [[['maman', 'famille']], MERE, RACONTE],
      [[['ines', 'amitié']], FAC, RACONTE],
      [[['julien', 'en couple', 'fini']], EX, RACONTE],
      [[['tom', 'en couple', 'incertain']], 'Léa verrait quelqu\'un, un certain Tom ; tu n\'en es pas sûr.', RACONTE],
    ],
    maman: [[[['toi', 'famille'], ['lea', 'famille']], MERE, RACONTE]],
    ines: [[[['lea', 'amitié']], FAC, RACONTE]],
    julien: [
      [[['toi', 'amitié']], 'Julien est ton ami proche ; vous randonnez ensemble depuis dix ans.', RACONTE],
      [[['lea', 'en couple', 'fini']], EX, RACONTE],
    ],
    claire: [
      [[['toi', 'travail']], 'Claire et toi travaillez ensemble sur le projet Lumen ; c\'est elle qui le pilote.', RACONTE],
      [[['marc', 'travail']], CHEF, RACONTE],
    ],
    marc: [[[['toi', 'travail'], ['claire', 'travail']], CHEF, RACONTE]],
  };

  function personne([k, sorte, etat]) {
    const q = QUI[k], nom = q.nom || A.who(q.cle).nom;
    const tete = q.cle ? av(q.cle, 'xs') : `<span class="av c${q.c} xs">${h(A.initiales(nom))}</span>`;
    const lien = `<span class="tag${etat ? ' cl-' + etat : ''}">${h(sorte)}${etat ? ` · ${h(etat)}` : ''}</span>`;
    const dedans = `${tete}<b>${h(nom)}</b>`;
    if (k === 'toi') return `<span class="cl-qui"><span class="cl-nom">${dedans}</span>${lien}</span>`;
    const geste = q.id ? `data-go="#contacts/${q.id}"` : `data-snack="Maquette : ouvrirait la fiche de ${h(nom)}, connu seulement par ce que tu en as dit."`;
    return `<span class="cl-qui"><button class="cl-nom" type="button" ${geste}>${dedans}</button>${lien}</span>`;
  }
  const entree = ([qui, phrase, source]) => `<div class="cx-fait cl-lien"><span class="txt"><span class="cl-tete">${qui.map(personne).join('')}</span>
    <p>${h(phrase)}</p><small>${h(source)}</small></span>
    <button class="ibtn cx-x" type="button" data-snack="Maquette : elle oublierait cette phrase, et le lien part avec elle." title="Qu'elle l'oublie" aria-label="Qu'elle oublie cette phrase">${ico('x', 'xs')}</button></div>`;
  const bloc = (liens) => `<div class="set-h mk">${ico('sparkle')}Son entourage</div><div class="set-group mk">${liens.map(entree).join('')}</div>
    <p class="note cl-note">Seulement ce que tu lui as dit toi-même de ses proches.</p>`;

  A.ecran('contacts', (args) => {
    const v = vue0(args), liens = LIENS[args[0]];
    const ou = v && v.html ? v.html.indexOf('<div class="set-h mk">') : -1;
    if (!liens || ou < 0) return v;
    return { ...v, html: v.html.slice(0, ou) + bloc(liens) + v.html.slice(ou),
      notes: { ...v.notes,
        reprend: [...(v.notes.reprend || []),
          '<b>Proposé le 2026-12-07</b> (ADR 0357) : « Son entourage », avant « Ce que Mika en sait » et en rose comme lui. Une entrée par phrase qui dit un lien : en tête, qui elle relie à la personne (un appui ouvre sa fiche) et la sorte du lien — famille, en couple, amitié, travail, connaissance, en froid ; « fini » ou « incertain » en pointillé. × l\'oublie, et le lien part avec elle.',
          'Seulement ce que tu lui as dit toi-même : ce que d\'autres lui ont confié de leurs proches reste à eux.'],
        trancher: ['« Son entourage » avant « Ce que Mika en sait » (ici), ou après ?',
          'Une phrase qui dit un lien paraît dans l\'entourage et plus dans « Ce que Mika en sait » (ici) : ou aux deux endroits ?',
          ...(v.notes.trancher || [])] } };
  });
})();
