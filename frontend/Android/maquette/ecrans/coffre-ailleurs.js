/* Le Coffre ailleurs (proposé le 2026-12-01, pas encore validé) : `coffre-ailleurs.js` du web sur le téléphone, posé
   par-dessus les écrans validés sans les retoucher.
   - Le chat (#chat/coffre) : la carte « mot de passe » que Mika te fait passer (le Wi-Fi), la carte du code 2FA (GitHub),
     et, au-dessus du champ, la carte d'accord pour le faire passer à Julien, qui ne l'a pas (Refuser · Partager
     durablement · Faire passer 24 h) ; dessous, repliée, l'app « Relevés EDF » qui demande « EDF » la première fois.
     #chat/coffre/usage : l'accord d'un usage, pour une entrée réglée « Sur ton accord » (OVH).
   - Paramètres › Services MCP : le service « Factures », dont le jeton est pris dans le Coffre (#parametres/mcp/factures). */
(function () {
  const { h, ico, av } = A;
  const K = A.coffre, C0 = A.vue && A.vue('chat'), P0 = A.vue && A.vue('parametres');
  if (!K || !C0 || !P0) return;
  const S = { revele: false, passer: null, lier: null, usage: null };

  // ── Le chat ───────────────────────────────────────────────────────────
  const moi = (t, txt) => `<div class="msg me"><div class="bubble">${h(txt)}</div><div class="meta">${h(t)} ${ico('checks')}</div></div>`;
  const elle = (t, bulles, extra) => {
    const e = extra || {};
    return `<div class="msg her">${e.note || ''}${bulles.map((b) => `<div class="bubble">${h(b)}</div>`).join('')}${e.carte || ''}<div class="row"><span class="meta">${h(t)}</span></div></div>`;
  };
  const fait = (txt, go) => `<button class="cfc-fait" type="button" data-go="${go}">${ico('check', 'xs')}<span>${txt}</span></button>`;
  const copier = (lib) => `<button class="ibtn cf-ib" type="button" data-cfc-copier title="Copier ${lib}" aria-label="Copier ${lib}">${ico('copy', 'sm')}</button>`;
  const ligneCarte = (lab, val, act) => `<div class="cf-r"><span class="cf-r-t"><small>${h(lab)}</small>${val}</span><span class="cf-r-a">${act}</span></div>`;
  const mdp = (x) => (S.revele ? K.colorer(x.mdp) : '•'.repeat(12));

  function carteMdp(x) {
    return `<div class="cf-carte"><div class="cf-carte-h">${K.avatar(x, 'sm')}<span class="grow"><b>${h(x.nom)}</b><small>Famille · passé par Mika</small></span></div>
      ${ligneCarte('Réseau', `<span class="cf-v">${h(x.login)}</span>`, copier('le réseau'))}
      ${ligneCarte('Mot de passe', `<span class="cf-v mono cf-secret${S.revele ? ' on' : ''}" data-cfc-mdp>${mdp(x)}</span>`,
        `<button class="ibtn cf-ib" type="button" data-cfc-reveler title="${S.revele ? 'Masquer' : 'Révéler (30 s)'}" aria-label="Révéler">${ico(S.revele ? 'eye-off' : 'eye', 'sm')}</button>${copier('le mot de passe')}`)}
      <div class="cf-carte-pied">${ico('lock', 'xxs')}<span class="grow">Toi seul peux l'ouvrir. Mika n'en a rien vu.</span><button class="cf-lien" type="button" data-go="#coffre/cat-famille/wifi">Coffre</button></div></div>`;
  }
  function carteCode(x) {
    return `<div class="cf-carte"><div class="cf-carte-h">${K.avatar(x, 'sm')}<span class="grow"><b>${h(x.nom)} · code 2FA</b><small>${h(x.login)} · passé par Mika</small></span></div>
      ${ligneCarte('Code', `<span class="cf-totp" data-totp="${x.id}">${K.code2fa(x)}</span>`, `<span class="cf-ring" data-ring style="--p:${K.resteTotp() / 30}"><b>${K.resteTotp()}</b></span>${copier('le code')}`)}
      <div class="cf-carte-pied">${ico('lock', 'xxs')}<span class="grow">Calculé par le serveur pour toi. Mika ne l'a pas vu.</span><button class="cf-lien" type="button" data-go="#coffre/cat-dev/github">Coffre</button></div></div>`;
  }
  function fil() {
    const wifi = K.trouver('wifi'), gh = K.trouver('github');
    return `<div class="day">Aujourd'hui</div>
      ${elle('13:38', ['les factures OVH de novembre sont sorties. je les récupère pour ton dossier compta ?'])}
      ${moi('13:39', 'oui')}
      ${fait('Accepté à 13:39 : l\'app « Factures OVH » s\'est servie de « OVH », vers eu.api.ovh.com', '#coffre/cat-dev/ovh/historique')}
      ${elle('13:40', ['c\'est fait, 3 factures, rangées dans Comptabilité/2026'])}
      ${moi('14:01', 'c\'est quoi déjà le mot de passe du wifi ? Julien passe ce soir')}
      ${elle('14:02', ['tiens', 'il ne l\'a pas dans ses partages. je lui fais passer, pour 24 h ?'], {
        note: `<button class="msg-note" type="button" data-go="#coffre/cat-famille/wifi/historique">${ico('key')}Mika t'a passé « Wi-Fi maison » du Coffre</button>`, carte: carteMdp(wifi) })}
      ${moi('14:03', 'oui vas-y')}
      ${elle('14:03', ['confirme en bas, et c\'est parti'])}
      ${S.passer === 'passe' ? elle('14:04', ['c\'est fait. il l\'a jusqu\'à demain 14 h']) : ''}
      ${moi('14:19', 'et le code github stp, je suis sur le pc du boulot')}
      ${elle('14:20', ['voilà. il change dans quelques secondes, fais vite'], { carte: carteCode(gh) })}`;
  }

  // Les cartes d'accord : celle qu'on attend, dépliée ; l'autre repliée sur une ligne.
  const plie = (cls, quoi) => `<button class="cf-ap-plus" type="button" data-fold=".${cls}"><svg class="ico xs"><use class="fold-ico" href="#i-chev-down"/></svg>${quoi}</button>`;
  function cartePasser() {
    if (S.passer) {
      const [i, txt, go] = { passe: ['check', '<b>Passé à Julien</b> · une carte dans son chat, jusqu\'à demain 14:04', '#coffre/cat-famille/wifi/partages'],
        partage: ['check', '<b>Partagé avec Julien</b> (Utiliser) · dans son Coffre jusqu\'à ce que tu le retires', '#coffre/cat-famille/wifi/partages'],
        non: ['x', '<b>Refusé</b> · rien n\'est passé à Julien', '#coffre/cat-famille/wifi/historique'] }[S.passer];
      return `<button class="tray-fold" type="button" data-go="${go}">${ico(i, 'sm')}<span class="grow ellipsis">${txt}</span>${ico('chev-right', 'sm')}</button>`;
    }
    return `<div class="approval cf-ap" data-foldroot>
      <div class="ap-h">${ico('key')}<span class="grow"><b>Mika voudrait faire passer « Wi-Fi maison » à Julien</b><small>Il ne l'a pas en partage · Mika demande ton accord · expire dans 1 h 55</small></span></div>
      ${plie('cf-ap-raw', 'Ce qui partira · elle en gardera : un souvenir')}
      <div class="cf-ap-raw" hidden><p>Une carte dans le chat de Julien, valable 24 h : le nom du réseau et le mot de passe, servis à sa session par le serveur. Mika n'en voit rien ; elle se souviendra seulement qu'elle lui a passé le Wi-Fi. Seuls ces boutons décident : un « oui » tapé dans la conversation ne vaut pas accord.</p></div>
      <div class="cf-ap-btns"><button class="btn text sm" type="button" data-cfc-passer="non">Refuser</button><button class="btn text sm" type="button" data-cfc-passer="partage">Partager durablement</button>
        <button class="btn filled sm" type="button" data-cfc-passer="passe">${ico('clock')}Faire passer · 24 h</button></div></div>`;
  }
  function carteLier() {
    if (S.lier) return `<button class="tray-fold" type="button" data-go="#coffre/tout/edf/partages">${ico(S.lier === 'ok' ? 'check' : 'x', 'sm')}<span class="grow ellipsis">${S.lier === 'ok' ? '<b>Accepté</b> · Relevés EDF peut se servir de « EDF », vers edf.fr seulement' : '<b>Refusé</b> · l\'app Relevés EDF reçoit « introuvable »'}</span>${ico('chev-right', 'sm')}</button>`;
    return `<div class="approval cf-ap" data-foldroot>
      <div class="ap-h">${ico('apps')}<span class="grow"><b>L'app « Relevés EDF » demande à se servir de « EDF »</b><small>Première fois · ton réglage pour EDF : S'en sert seule · vers edf.fr et *.edf.fr seulement</small></span></div>
      ${plie('cf-ap-raw', 'Ce que ça veut dire')}
      <div class="cf-ap-raw" hidden><p>L'app a écrit <code>api.password("edf")</code>. Acceptée, elle s'en servira seule, chaque matin, sans plus te demander ; chaque envoi s'inscrira à l'historique de l'entrée. Elle ne voit jamais le mot de passe : le serveur le met dans la requête au moment de l'envoyer, et refuse s'il part ailleurs.</p></div>
      <div class="ap-foot"><small>tu pourras la retirer dans le Coffre</small><button class="btn text sm" type="button" data-cfc-lier="non">Refuser</button><button class="btn filled sm" type="button" data-cfc-lier="ok">${ico('check')}Accepter</button></div></div>`;
  }
  function carteUsage() {
    if (S.usage) return `<button class="tray-fold" type="button" data-go="#coffre/cat-dev/ovh/historique">${ico(S.usage === 'ok' ? 'check' : 'x', 'sm')}<span class="grow ellipsis">${S.usage === 'ok' ? '<b>Accepté cette fois</b> · Factures OVH s\'en sert, vers eu.api.ovh.com' : '<b>Refusé</b> · l\'app Factures OVH n\'a rien reçu'}</span>${ico('chev-right', 'sm')}</button>`;
    return `<div class="approval cf-ap" data-foldroot>
      <div class="ap-h">${ico('key')}<span class="grow"><b>Mika voudrait se servir de « OVH » par l'app « Factures OVH »</b><small>Vers eu.api.ovh.com · réglée « Sur ton accord » · l'app attend</small></span></div>
      ${plie('cf-ap-raw', 'Ce qui partira')}
      <div class="cf-ap-raw" hidden><pre>GET https://eu.api.ovh.com/1.0/me/bill?date.from=2026-11-01</pre><p>La clé part dans l'en-tête de cette requête, et seulement là. L'app ne la voit pas : elle reçoit la réponse, la clé masquée si elle y revenait.</p></div>
      <div class="ap-foot"><small>chaque usage te le demande</small><button class="btn text sm" type="button" data-cfc-usage="non">Refuser</button><button class="btn filled sm" type="button" data-cfc-usage="ok">${ico('check')}Accepter cette fois</button></div></div>`;
  }
  function plateau(usage) {
    const [premiere, autre, quoi] = usage ? [carteUsage(), cartePasser(), 'faire passer « Wi-Fi maison » à Julien'] : [cartePasser(), carteLier(), 'Relevés EDF demande « EDF »'];
    const attend = usage ? !S.passer : !S.lier;
    return `<div class="tray cf-tray">${premiere}
      <div data-foldroot>${attend ? `<button class="tray-fold" type="button" data-fold=".cf-autre">${ico('shield', 'sm')}<span class="grow ellipsis"><b>1 autre accord</b> · ${quoi}</span><svg class="ico sm"><use class="fold-ico" href="#i-chev-down"/></svg></button>
        <div class="cf-autre" hidden>${autre}</div>` : autre}</div></div>`;
  }
  function poser(root, usage) {
    const thread = root.querySelector('.thread'), tray = root.querySelector('.tray');
    if (!thread) return;
    root.classList.add('cf-chat');
    thread.innerHTML = `<div class="spacer"></div>${fil()}`;
    if (tray) tray.outerHTML = plateau(usage);
    thread.scrollTop = thread.scrollHeight;
  }

  A.ecran('chat', (args) => {
    if (args[0] !== 'coffre') return C0(args);
    const usage = args[1] === 'usage';
    const v = C0([]);
    const after0 = v.after;
    return { ...v,
      after(root) { if (after0) after0(root); poser(root, usage); },
      notes: {
        titre: `Chat · le Coffre${usage ? ', l\'accord d\'un usage' : ''} (proposé)`,
        reprend: [
          'Le chat du web (<code>#chat/coffre</code>) sur le téléphone : tu demandes le Wi-Fi, Mika te le fait passer. Sa note rose (« Mika t\'a passé… ») mène à l\'historique de l\'entrée.',
          'La carte « mot de passe » : l\'identifiant, le mot de passe (Révéler 30 s, Copier). Les valeurs sont servies à ta session par le serveur, jamais par elle ; le journal ne garde que la carte. « Coffre » ouvre l\'entrée.',
          'La carte du code 2FA (GitHub) : le code et son anneau des 30 s, Copier.',
          'Au-dessus du champ, la carte d\'accord du web : faire passer à Julien, qui n\'a pas l\'entrée — Refuser · Partager durablement · <b>Faire passer · 24 h</b>. Trois boutons ne tiennent pas sur une ligne de téléphone : le geste principal passe dessous, à droite.',
          usage ? 'L\'accord d\'un usage, pour une entrée réglée « Sur ton accord » : l\'app attend ; « Ce qui partira » déplie la requête exacte. L\'accord du Wi-Fi est replié dessous.'
            : 'Dessous, repliée sur une ligne : l\'app « Relevés EDF » qui demande « EDF » la première fois. Une app n\'a jamais accès d\'office. (<code>#chat/coffre/usage</code> : l\'accord d\'un usage.)',
          'Une fois décidée, une carte se replie en une ligne qui mène au Coffre (ses partages, son historique).',
        ],
        trancher: [
          'Deux accords à la fois : celui de la conversation déplié et l\'autre replié (ici), ou les deux repliés sur une seule ligne comme les autres accords du chat ?',
          'La carte « mot de passe » dans la conversation : la garder révélable pendant combien de temps ? Toujours (ici), ou éteinte au bout d\'une heure, comme une carte à usage limité ?',
        ],
      } };
  });

  document.addEventListener('click', (e) => {
    const t = e.target;
    let x;
    if (t.closest('[data-cfc-copier]')) { A.snack('Copié · le presse-papier se vide dans 30 s'); return; }
    if ((x = t.closest('[data-cfc-reveler]'))) {
      S.revele = !S.revele;
      const v = document.querySelector('[data-cfc-mdp]');
      if (v) { v.innerHTML = mdp(K.trouver('wifi')); v.classList.toggle('on', S.revele); }
      x.querySelector('use').setAttribute('href', S.revele ? '#i-eye-off' : '#i-eye');
      if (S.revele) {
        A.snack('Révélé · masqué de nouveau dans 30 s');
        setTimeout(() => { S.revele = false; const w = document.querySelector('[data-cfc-mdp]'); if (w) { w.innerHTML = mdp(K.trouver('wifi')); w.classList.remove('on'); } const b = document.querySelector('[data-cfc-reveler] use'); if (b) b.setAttribute('href', '#i-eye'); }, 30000);
      }
      return;
    }
    const choix = (k, cle, msg) => { S[k] = cle; A.render(); A.snack(msg); };
    if ((x = t.closest('[data-cfc-passer]'))) { const v = x.dataset.cfcPasser; choix('passer', v, v === 'passe' ? 'Carte partie : Julien l\'a pour 24 h' : v === 'partage' ? 'Partagé avec Julien (Utiliser)' : 'Refusé : rien n\'est passé à Julien'); return; }
    if ((x = t.closest('[data-cfc-lier]'))) { const v = x.dataset.cfcLier; choix('lier', v, v === 'ok' ? 'Relevés EDF peut se servir de « EDF »' : 'Refusé : Relevés EDF reçoit « introuvable »'); return; }
    if ((x = t.closest('[data-cfc-usage]'))) { const v = x.dataset.cfcUsage; choix('usage', v, v === 'ok' ? 'Accepté cette fois' : 'Refusé : l\'app n\'a rien reçu'); }
  });

  // ── Paramètres › Services MCP : le jeton de « Factures », pris dans le Coffre ──
  const row = (b, s, val) => `<div class="set-row"><span class="txt"><b>${b}</b>${s ? `<small>${s}</small>` : ''}</span>${val || ''}</div>`;
  const seg = (on) => `<div class="seg" data-seg style="height:32px;width:150px">${['Coupé', 'Lit', 'Agit'].map((l) => `<button type="button" aria-pressed="${l === on}">${l}</button>`).join('')}</div>`;
  function pageFactures(changer) {
    const x = K.trouver('factures');
    return {
      nav: A.v.nav === 'barre' ? 'plus' : 'parametres', back: '#parametres/mcp',
      html: `${A.top({ title: 'Factures', sub: 'service MCP · connecté', small: true, back: true, face: false })}
        <div class="body" style="padding-bottom:28px">
          <div class="set-h">Le service</div><div class="set-group">
            ${row('Adresse', 'Les factures et les devis de Lumen Conseil', '<span class="mono">factures.lan/mcp</span>')}
            ${row('État', '2 outils servis sur 3', '<span class="tag ok">connecté</span>')}</div>
          <div class="set-h">Authentification</div><div class="set-group">
            <button class="li" type="button" data-sheet="cf-mcp-sorte"><span class="lead">${ico('lock')}</span><span class="txt"><b>Jeton</b><small>Authorization: Bearer …</small></span>${ico('chev-down', 'sm')}</button>
            <div class="set-row cf-mcp-src"><div class="seg" data-seg role="group" aria-label="D'où vient le jeton"><button type="button" data-cf-mcp-src="colle" aria-pressed="false">Collé ici</button><button type="button" data-cf-mcp-src="coffre" aria-pressed="true">${ico('key')}Pris dans le Coffre</button></div></div>
            <button class="li cf-mcp-choix" type="button" data-cf-mcp="coffre" data-go="#coffre/cat-travail/factures"><span class="lead">${K.avatar(x)}</span><span class="txt"><b>${h(x.nom)}</b><small>Travail · ${h(x.sites[0])} · l'ouvrir dans le Coffre</small></span>${ico('chev-right', 'sm')}</button>
            <div class="cf-mcp-changer" data-cf-mcp="coffre"><button class="btn text sm" type="button" data-sheet="cf-mcp-changer">${ico('refresh')}Prendre une autre entrée</button></div>
            <div class="set-row" data-cf-mcp="colle" hidden><label class="tf grow"><span>Jeton</span><input type="password" placeholder="colle le jeton ici"></label></div></div>
          <p class="note" style="padding:8px 28px 0">Le service lit l'entrée à chaque connexion, quel que soit le réglage de Mika : c'est toi qui l'as branché. Chaque connexion s'inscrit à l'historique de l'entrée. La changer dans le Coffre suffit.</p>
          <div class="set-h">Ses outils</div><div class="set-group">
            ${row('devis_list', 'lister les devis ouverts', seg('Lit'))}${row('devis_create', 'créer un devis neuf', seg('Agit'))}${row('facture_delete', 'supprimer une facture · à regarder', seg('Coupé'))}</div>
        </div>`,
      notes: {
        titre: 'Paramètres · Services MCP · Factures (proposé)',
        reprend: ['Le service « Factures » du web, en page de téléphone. Son jeton n\'est plus collé : il est <b>pris dans le Coffre</b> (« Factures · jeton du service », Travail). « Ouvrir » mène à l\'entrée, « Changer » choisit une autre entrée de ton coffre.',
          'Le service lit l\'entrée à chaque connexion, quel que soit le niveau de Mika (c\'est toi qui l\'as branché, recommandation n° 6) ; il figure dans les Partages de l\'entrée, et chaque connexion dans son historique.',
          'La maquette Android n\'avait pas de page par service : celle-ci est posée pour montrer le jeton ; ses outils reprennent les réglages de la liste.'],
        trancher: ['Une page par service sur le téléphone (ici), ou les services MCP réglés seulement sur le web, la liste restant en lecture ?'],
      },
      after() { if (changer) A.sheets['cf-mcp-changer'](); },
    };
  }
  A.sheets['cf-mcp-changer'] = () => A.sheet('Une entrée de ton Coffre', K.E.filter((y) => !y.de && y.sorte !== 'note').slice(0, 9).map((y) =>
    `<button class="li${y.id === 'factures' ? ' sel' : ''}" type="button" data-close data-snack="Le service prendra « ${h(y.nom)} »"><span class="lead">${K.avatar(y)}</span><span class="txt"><b>${h(y.nom)}</b><small>${h(y.sorte === 'cle' ? 'Clé d\'API' : y.login)}</small></span>${y.id === 'factures' ? ico('check') : ''}</button>`).join(''));
  A.sheets['cf-mcp-sorte'] = () => A.sheet('Authentification', [['Jeton', 'Authorization: Bearer …', true], ['Un en-tête nommé', 'X-Api-Key, X-Tenant…'], ['En-têtes secrets', 'plusieurs, chacun collé ou pris dans le Coffre'], ['Aucune', '']].map(([l, s, on]) =>
    `<button class="li${on ? ' sel' : ''}" type="button" data-close><span class="lead">${ico('lock')}</span><span class="txt"><b>${l}</b>${s ? `<small>${s}</small>` : ''}</span>${on ? ico('check') : ''}</button>`).join(''));

  A.ecran('parametres', (args) => {
    if (args[0] === 'mcp' && args[1] === 'factures') return pageFactures(args[2] === 'changer');
    const v = P0(args);
    if (args[0] === 'mcp' && !args[1]) {
      const after0 = v.after;
      return { ...v, after(root) {
        if (after0) after0(root);
        const g = root.querySelector('.set-group');
        if (g && !g.querySelector('[data-go="#parametres/mcp/factures"]')) {
          g.insertAdjacentHTML('afterbegin', `<button class="li" type="button" data-go="#parametres/mcp/factures"><span class="lead box">${ico('plug')}</span><span class="txt"><b>Factures</b><small>factures.lan/mcp · jeton du Coffre</small></span><span class="tag ok">branché</span></button>`);
        }
      } };
    }
    if (!args[0]) {
      const after0 = v.after;
      return { ...v, after(root) {
        if (after0) after0(root);
        const s = root.querySelector('.li[data-go="#parametres/mcp"] small');
        if (s) s.textContent = 'Météo Locale · Factures';
      } };
    }
    return v;
  });
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-cf-mcp-src]');
    if (!b) return;
    document.querySelectorAll('[data-cf-mcp]').forEach((n) => { n.hidden = n.dataset.cfMcp !== b.dataset.cfMcpSrc; });
  });

  A.index('Coffre · ailleurs (proposé)', [['Le chat', '#chat/coffre'], ['Le chat · accord d\'un usage', '#chat/coffre/usage'], ['Services MCP', '#parametres/mcp'],
    ['Factures · jeton du Coffre', '#parametres/mcp/factures'], ['Changer d\'entrée', '#parametres/mcp/factures/changer']]);
})();
