/* Le Coffre ailleurs — proposé le 2026-12-01, pas encore validé. Posé par-dessus les écrans validés, sans les retoucher :
   - le chat (#chat/coffre) : la carte « mot de passe » qu'elle te fait passer, le code 2FA, et les cartes d'accord —
     faire passer à quelqu'un qui n'a pas l'entrée, une app qui demande une entrée pour la première fois ; avec ?carte=usage,
     l'accord d'un usage pour une entrée réglée « Sur ton accord » ;
   - Paramètres › Services MCP › Factures : le jeton pris dans le coffre au lieu d'être collé. */
(function () {
  const C = M.ecrans.chat, P = M.ecrans.parametres, K = M.coffre;
  if (!K) return;
  const { h, ico, av } = M;
  const S = { revele: false, passer: null, lier: null, usage: null };
  const usage = () => new URLSearchParams(location.search).get('carte') === 'usage';

  /* ── Le chat ─────────────────────────────────────────────────────── */
  const moi = (t, txt) => `<div class="msg me"><div class="bubble">${h(txt)}</div><div class="msg-meta">${h(t)} · ${ico('checks', 'xs')} lu</div></div>`;
  const elle = (t, bulles, extra) => {
    const e = extra || {};
    return `<div class="msg her">${av('mika', 'sm')}<div class="msg-col">${e.note || ''}${bulles.map((b) => `<div class="bubble">${h(b)}</div>`).join('')}${e.carte || ''}
      <div class="msg-meta">${h(t)}</div></div></div>`;
  };
  const rangee = (lab, val, act) => `<div class="cf-row"><span class="cf-lab">${h(lab)}</span><span class="cf-val">${val}</span><span class="cf-act">${act || ''}</span></div>`;
  const copier = `<button class="btn xs icon ghost" type="button" data-cfc-copier title="Copier">${ico('copy', 'xs')}</button>`;

  function carteMdp(x) {
    return `<div class="cf-carte"><div class="cf-carte-head">${K.avatar(x)}<div class="grow"><b>${h(x.nom)}</b><small>Famille · passé par Mika</small></div></div>
      ${rangee('Réseau', `<span class="cf-login">${h(x.login)}</span>`, copier)}
      ${rangee('Mot de passe', `<span class="mono cf-secret${S.revele ? ' on' : ''}">${S.revele ? K.colorer(x.mdp) : '••••••••••••'}</span>`,
        `<button class="btn xs icon ghost" type="button" data-cfc-reveler title="${S.revele ? 'Masquer' : 'Révéler (30 s)'}">${ico(S.revele ? 'eye-off' : 'eye', 'xs')}</button>${copier}`)}
      <div class="cf-carte-foot">${ico('lock', 'xs')}<span>Toi seul peux l'ouvrir. Mika n'en a rien vu.</span><a href="#coffre/tout/wifi">Dans le Coffre</a></div></div>`;
  }
  function carteCode(x) {
    const r = K.resteTotp();
    return `<div class="cf-carte"><div class="cf-carte-head">${K.avatar(x)}<div class="grow"><b>${h(x.nom)} · code 2FA</b><small>${h(x.login)} · passé par Mika</small></div></div>
      ${rangee('Code', `<span class="cf-totp" data-totp="${x.id}">${K.code2fa(x)}</span><span class="cf-ring" data-ring style="--p:${r / 30}"><b>${r}</b></span>`, copier)}
      <div class="cf-carte-foot">${ico('lock', 'xs')}<span>Calculé par le serveur pour toi. Mika ne l'a pas vu.</span><a href="#coffre/tout/github">Dans le Coffre</a></div></div>`;
  }

  function fil() {
    const wifi = K.trouver('wifi'), gh = K.trouver('github');
    return `<div class="day"><span>Aujourd'hui · mardi 1er décembre</span></div>
      ${elle('13:38', ['les factures OVH de novembre sont sorties. je les récupère pour ton dossier compta ?'])}
      ${moi('13:39', 'oui')}
      <div class="approval done">${ico('check')}<span>Accepté à 13:39 : l'app « Factures OVH » s'est servie de « OVH », vers eu.api.ovh.com. <a href="#coffre/cat-dev/ovh/historique">Son historique</a></span></div>
      ${elle('13:40', ['c\'est fait, 3 factures, rangées dans Comptabilité/2026'])}
      ${moi('14:01', 'c\'est quoi déjà le mot de passe du wifi ? Julien passe ce soir')}
      ${elle('14:02', ['tiens', 'il ne l\'a pas dans ses partages. je lui fais passer, pour 24 h ?'], {
        note: `<a class="msg-note" href="#coffre/cat-famille/wifi/historique">${ico('key', 'xs')}Mika t'a passé « Wi-Fi maison » du Coffre</a>`, carte: carteMdp(wifi) })}
      ${moi('14:03', 'oui vas-y')}
      ${elle('14:03', ['confirme en bas, et c\'est parti'])}
      ${S.passer === 'passe' ? elle('14:04', ['c\'est fait. il l\'a jusqu\'à demain 14 h']) : ''}
      ${moi('14:19', 'et le code github stp, je suis sur le pc du boulot')}
      ${elle('14:20', ['voilà. il change dans quelques secondes, fais vite'], { carte: carteCode(gh) })}`;
  }

  function cartes() {
    const out = [];
    if (S.passer === 'passe') out.push(`<div class="approval done">${ico('check')}<span>Passé à Julien : une carte dans son chat, valable jusqu'à demain 14:04. <a href="#coffre/cat-famille/wifi/partages">Voir les partages</a></span></div>`);
    else if (S.passer === 'partage') out.push(`<div class="approval done">${ico('check')}<span>Partagé avec Julien (Utiliser) : « Wi-Fi maison » est dans son Coffre jusqu'à ce que tu le retires.</span></div>`);
    else if (S.passer === 'non') out.push(`<div class="approval done">${ico('x')}<span>Refusé : rien n'est passé à Julien.</span></div>`);
    else {
      out.push(`<div class="approval cf-ap"><div class="ap-line">${ico('key')}<div class="ap-main"><b>Mika voudrait faire passer « Wi-Fi maison » à Julien</b>
          <span class="ap-meta">Il ne l'a pas en partage · Mika demande ton accord · <span class="ap-exp">expire dans 1 h 55</span></span></div>
          <button class="btn sm" type="button" data-cfc-passer="non">Refuser</button><button class="btn sm" type="button" data-cfc-passer="partage">Partager durablement</button>
          <button class="btn sm primary" type="button" data-cfc-passer="passe">${ico('clock', 'sm')}Faire passer · 24 h</button></div>
        <details class="ap-more"><summary>${ico('chev-right', 'xs')}Ce qui partira <span class="muted">· elle en gardera : un souvenir</span></summary>
          <p class="ap-help">Une carte dans le chat de Julien, valable 24 h : le nom du réseau et le mot de passe, servis à sa session par le serveur. Mika n'en voit rien ; elle se souviendra seulement qu'elle lui a passé le Wi-Fi. Seuls ces boutons décident : un « oui » tapé dans la conversation ne vaut pas accord.</p></details></div>`);
    }
    if (usage()) {
      if (S.usage) out.push(`<div class="approval done">${ico(S.usage === 'ok' ? 'check' : 'x')}<span>${S.usage === 'ok' ? 'Accepté cette fois : l\'app « Factures OVH » s\'en sert, vers eu.api.ovh.com.' : 'Refusé : l\'app « Factures OVH » n\'a rien reçu.'}</span></div>`);
      else out.push(`<div class="approval cf-ap"><div class="ap-line">${ico('key')}<div class="ap-main"><b>Mika voudrait se servir de « OVH » par l'app « Factures OVH »</b>
          <span class="ap-meta">Vers eu.api.ovh.com · réglée « Sur ton accord » · <span class="ap-exp">l'app attend</span></span></div>
          <button class="btn sm" type="button" data-cfc-usage="non">Refuser</button><button class="btn sm primary" type="button" data-cfc-usage="ok">${ico('check', 'sm')}Accepter cette fois</button></div>
        <details class="ap-more"><summary>${ico('chev-right', 'xs')}Ce qui partira</summary>
          <div class="ap-what">GET https://eu.api.ovh.com/1.0/me/bill?date.from=2026-11-01</div>
          <p class="ap-help">La clé part dans l'en-tête de cette requête, et seulement là. L'app ne la voit pas : elle reçoit la réponse, la clé masquée si elle y revenait.</p></details></div>`);
    } else if (S.lier) {
      out.push(`<div class="approval done">${ico(S.lier === 'ok' ? 'check' : 'x')}<span>${S.lier === 'ok' ? 'Accepté : l\'app « Relevés EDF » peut se servir de « EDF », vers edf.fr seulement. Tu peux la retirer dans le Coffre.' : 'Refusé : l\'app « Relevés EDF » reçoit « introuvable ».'}</span></div>`);
    } else {
      out.push(`<div class="approval cf-ap"><div class="ap-line">${ico('apps')}<div class="ap-main"><b>L'app « Relevés EDF » demande à se servir de « EDF »</b>
          <span class="ap-meta">Première fois · ton réglage pour EDF : S'en sert seule · vers edf.fr et *.edf.fr seulement</span></div>
          <button class="btn sm" type="button" data-cfc-lier="non">Refuser</button><button class="btn sm primary" type="button" data-cfc-lier="ok">${ico('check', 'sm')}Accepter</button></div>
        <details class="ap-more"><summary>${ico('chev-right', 'xs')}Ce que ça veut dire</summary>
          <p class="ap-help">L'app a écrit api.password("edf"). Acceptée, elle s'en servira seule, chaque matin, sans plus te demander ; chaque envoi s'inscrira à l'historique de l'entrée. Elle ne voit jamais le mot de passe : le serveur le met dans la requête au moment de l'envoyer, et refuse s'il part ailleurs.</p></details></div>`);
    }
    return out.join('');
  }

  function greffer(body) {
    const thread = body.querySelector('.chat-thread'), typing = thread && thread.querySelector('[data-typing]');
    if (!thread || !typing) return;
    [...thread.children].forEach((n) => { if (n !== typing) n.remove(); });
    typing.insertAdjacentHTML('beforebegin', fil());
    const dock = body.querySelector('.chat-dock');
    if (dock) { dock.querySelectorAll(':scope > .approval').forEach((n) => n.remove()); dock.insertAdjacentHTML('afterbegin', cartes()); }
    const s = body.querySelector('[data-scroll]');
    if (s) s.scrollTop = s.scrollHeight;
  }

  if (C) {
    const rendu0 = C.rendu, monte0 = C.monte, notes0 = C.notes;
    C.rendu = (body, ctx) => { rendu0(body, ctx); if (ctx.item === 'coffre' && !body.querySelector('.pro-split')) greffer(body); };
    C.monte = (sec) => {
      monte0(sec);
      M.on(sec, '[data-cfc-reveler]', 'click', () => {
        S.revele = !S.revele; M.rafraichir();
        if (S.revele) { M.toast('Révélé · masqué de nouveau dans 30 s', { ico: 'eye' }); setTimeout(() => { S.revele = false; if (M.route().item === 'coffre') M.rafraichir(); }, 30000); }
      });
      M.on(sec, '[data-cfc-copier]', 'click', () => M.toast('Copié · le presse-papier se vide dans 30 s', { ico: 'copy' }));
      M.on(sec, '[data-cfc-passer]', 'click', (e, b) => { S.passer = b.dataset.cfcPasser; M.rafraichir(); });
      M.on(sec, '[data-cfc-lier]', 'click', (e, b) => { S.lier = b.dataset.cfcLier; M.rafraichir(); });
      M.on(sec, '[data-cfc-usage]', 'click', (e, b) => { S.usage = b.dataset.cfcUsage; M.rafraichir(); });
    };
    C.notes = (ctx) => (ctx.item !== 'coffre' ? notes0(ctx) : [
      { groupe: 'Le Coffre dans le chat (proposé le 2026-12-01)', statut: 'decide', titre: 'Faire passer', texte: 'coffre_passer → une carte « mot de passe » : le nom vient du journal, les valeurs de l\'API à ta session ; Mika ne les voit jamais', src: 'output/coffre/CONCEPTION.md' },
      { statut: 'decide', titre: 'À quelqu\'un qui n\'a pas l\'entrée', texte: 'une carte d\'accord chez le propriétaire : Refuser · Partager durablement · Faire passer (24 h)' },
      { statut: 'decide', titre: 'Une app la demande la première fois', texte: 'api.password("edf") dans une app non acceptée → la carte « demande à se servir de » ; acceptée, elle figure dans « Qui s\'en sert »' },
      { statut: 'decide', titre: 'Sur ton accord', texte: 'chaque usage d\'une entrée réglée ainsi attend une carte, comme forge.call aujourd\'hui (?carte=usage)' },
      { statut: 'existe', titre: 'Les cartes d\'accord', texte: 'approvals / approval / approval_result, « Ce qu\'elle en gardera », l\'échéance', src: 'contracts/runtime.py · plugins/mcp/calls.py' },
      { statut: 'manque', titre: 'La carte « mot de passe » et le code 2FA', texte: 'une pièce de message neuve, et sa route de l\'API qui rend la valeur à la session' },
    ]);
  }

  /* ── Paramètres › Services MCP › Factures ────────────────────────── */
  if (P) {
    const rendu0 = P.rendu, notes0 = P.notes;
    P.rendu = (body, ctx) => {
      rendu0(body, ctx);
      if (ctx.onglet !== 'mcp' || ctx.item !== 'factures') return;
      const r = [...body.querySelectorAll('.set-row')].find((n) => (n.querySelector('.set-label b') || {}).textContent === 'Authentification');
      if (!r) return;
      const x = K.trouver('factures');
      r.querySelector('.set-label p').textContent = 'Le jeton peut être pris dans ton Coffre : le changer là-bas suffit.';
      r.querySelector('.set-value').innerHTML = `<div class="cf-mcp"><select><option>en-têtes secrets</option><option selected>jeton (Authorization: Bearer …)</option><option>un en-tête nommé</option><option>aucune</option></select>
        <div class="seg" data-seg="cf-mcp-src" role="group"><button type="button" data-v="colle" aria-pressed="false">Collé ici</button><button type="button" data-v="coffre" aria-pressed="true">${ico('key', 'xs')}Pris dans le Coffre</button></div>
        <div class="cf-mcp-choix">${K.avatar(x)}<span class="grow"><b>${h(x.nom)}</b><small class="muted"> · Travail · ${h(x.sites[0])}</small></span><a class="btn xs" href="#coffre/cat-travail/factures">Ouvrir</a><button class="btn xs" type="button" data-cf-mcp-changer>Changer</button></div>
        <small class="muted">Le service lit l'entrée à chaque connexion, quel que soit le réglage de Mika : c'est toi qui l'as branché. Chaque connexion s'inscrit à l'historique de l'entrée.</small></div>`;
      M.on(r, '[data-cf-mcp-changer]', 'click', (e, b) => M.menu(b, [{ entete: 'Une entrée de ton Coffre' }, ...K.E.filter((y) => !y.de && y.sorte !== 'note').slice(0, 8).map((y) => ({ label: y.nom, ico: y.sorte === 'cle' ? 'key' : 'user', coche: y.id === 'factures' ? true : null, action: () => M.toast(`Le service prendra « ${y.nom} »`, { ico: 'key' }) }))]));
    };
    P.notes = (ctx) => (ctx.onglet === 'mcp' && ctx.item === 'factures' ? [
      { groupe: 'Le Coffre (proposé le 2026-12-01)', statut: 'decide', titre: 'Un secret pris dans le Coffre', texte: 'jeton, en-tête ou variable secrète : une référence à une entrée ; le hub l\'ouvre en se connectant', src: 'adapters/mcp/config.py' },
      ...notes0(ctx)] : notes0(ctx));
  }
})();
