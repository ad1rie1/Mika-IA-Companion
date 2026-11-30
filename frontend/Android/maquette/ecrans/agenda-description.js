/* « À quoi il sert » : la description d'un agenda, écrite pour Mika — proposé le 2026-11-30, pas encore validé
   (ADR 0328). C'est celle du web (frontend/Web/maquette/ecrans/agenda-description.js) en pages de téléphone, posée
   par-dessus Paramètres › Agendas sans le retoucher :
   - la page d'un agenda gagne, sous son nom, un champ « À quoi il sert, pour Mika » (300 caractères), et une ligne qui
     dit que le texte reste ici, que Mika le lit aussi avec ceux à qui l'agenda est partagé, et que l'oubli d'une
     personne ne le réécrit pas ;
   - « Partagé avec toi » montre, sous l'agenda de Léa, la description qu'elle a écrite, en lecture.
   ?desc=0 montre les pages sans elle. Routes : #parametres/agendas/google/perso, #parametres/agendas/systeme/mon,
   #parametres/agendas. */
(function () {
  const X = A.agenda;
  const P1 = A.vue('parametres');
  if (!X || !P1 || new URLSearchParams(location.search).get('desc') === '0') return;
  const { h, ico } = A;
  const { AG, CPT } = X;
  const MAX = 300;

  // Les mêmes exemples que sur le web ; « Mon agenda » et « Calendrier » n'en ont pas encore.
  const EXEMPLES = {
    travail: 'Mes rendez-vous chez Lumen : réunions clients, comités, déplacements. Rien de perso ici.',
    perso: 'Ma vie à moi : sport, médecin, sorties. C\'est ici qu\'on ajoute ce qu\'on décide en parlant.',
    famille: 'Partagé chez Google avec Maman et Léa : anniversaires, repas, vacances. Tout le monde le lit : rien de privé.',
    feries: 'Les jours fériés : je ne travaille pas ces jours-là.',
    lea: 'Mes gardes à l\'hôpital, de jour ou de nuit. Quand j\'y suis, je ne réponds pas avant le soir.',
  };
  Object.entries(EXEMPLES).forEach(([id, t]) => { if (AG[id] && AG[id].pourMika == null) AG[id].pourMika = t; });

  const NOTE = 'Pour Mika : elle s\'en sert pour comprendre tes rendez-vous et choisir où en ajouter. Il reste ici, rien '
    + 'ne part chez le fournisseur ; elle le lit aussi avec ceux à qui tu partages l\'agenda, sans qu\'ils puissent le '
    + 'changer. Si tu y nommes quelqu\'un, l\'oublier ne retire pas son nom d\'ici.';
  function champ(root, a) {
    const nom = root.querySelector('.ag-param .tf input');
    const row = nom && nom.closest('.set-row');
    if (!row || root.querySelector('[data-agdesc]')) return;
    row.insertAdjacentHTML('afterend', `<div class="set-row" style="display:block">
      <label class="tf"><span>${ico('sparkle', 'xxs')} À quoi il sert, pour Mika</span><textarea rows="3" maxlength="${MAX}" data-agdesc="${a.id}"
        placeholder="Ce qu'elle doit savoir de cet agenda : ce qu'on y met, ce qu'il veut dire">${h(a.pourMika || '')}</textarea></label>
      <p class="note" style="padding:6px 2px 0">${NOTE} <span data-agdescn>${(a.pourMika || '').length} / ${MAX}</span></p></div>`);
  }
  function partage(root) {
    const v = root.querySelector('[data-agvis="lea"]');
    const txt = v && v.closest('.li').querySelector('.txt');
    if (!txt || txt.querySelector('.ag-desc-lu') || !AG.lea.pourMika) return;
    txt.insertAdjacentHTML('beforeend', `<small class="ag-wrap ag-desc-lu">${ico('sparkle', 'xxs')} Pour Mika, écrit par Léa : « ${h(AG.lea.pourMika)} »</small>`);
  }
  const plus = (v, after, reprend, trancher) => ({ ...v,
    notes: { ...v.notes, reprend: [...(v.notes && v.notes.reprend || []), ...reprend], trancher: [...(v.notes && v.notes.trancher || []), ...trancher] },
    after(root) { if (v.after) v.after(root); after(root); } });

  A.ecran('parametres', (args) => {
    const v = P1(args);
    if (args[0] !== 'agendas') return v;
    const [, c, g] = args;
    if (c && CPT[c] && g && AG[g] && AG[g].compte === c) {
      return plus(v, (root) => champ(root, AG[g]),
        ['Proposé le 2026-11-30 (ADR 0328) : « À quoi il sert, pour Mika », sous le nom ; il reste dans Mika, celui du fournisseur n\'est pas repris. Mika le lit dans la liste de ses agendas, les rendez-vous qu\'elle cherche et sa journée.'],
        ['« À quoi il sert » : 300 caractères, deux ou trois phrases, d\'accord ?']);
    }
    if (!c) {
      return plus(v, partage,
        ['Proposé le 2026-11-30 (ADR 0328) : un agenda qu\'on te partage montre ce que son propriétaire a écrit pour Mika, en lecture.'], []);
    }
    return v;
  });

  document.addEventListener('input', (e) => {
    const t = e.target.closest('[data-agdesc]');
    if (!t) return;
    const n = t.closest('.set-row').querySelector('[data-agdescn]');
    if (n) n.textContent = `${t.value.length} / ${MAX}`;
  });
  document.addEventListener('change', (e) => {
    const t = e.target.closest('[data-agdesc]');
    if (!t) return;
    const a = AG[t.dataset.agdesc];
    a.pourMika = t.value.trim();
    A.snack(a.pourMika ? `Mika sait à quoi sert « ${a.nom} »` : `« ${a.nom} » n'a plus de description pour Mika`);
  });
})();
