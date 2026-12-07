/* Le chat du terminal — proposé le 2026-12-06, pas encore validé. Posé par-dessus le terminal validé, sans le retoucher.

   Le panneau « Mika » du terminal devient une conversation en mode pro : le fil de travail de la machine (un par
   machine, le même à chaque terminal ouvert, et dans la liste des fils du Chat). Ce qu'il a décidé le 2026-12-06 :
   - elle lit ton écran quand ta question l'exige (un outil à elle ; le fil le dit) ; une sélection dans le terminal
     offre « Demander à Mika », qui la met en citation dans ton message ;
   - quand tu lui demandes une commande, elle la tape dans ton shell, à une invite libre ; « Un par un » met une carte
     avant chaque commande, « Tout accepter » les laisse partir ;
   - ta présence suffit : dans ton terminal ouvert, le niveau de Mika sur la machine ne compte pas (il vaut quand elle
     agit sans toi, depuis le Chat ou une procédure) ;
   - une commande sensible demande toujours sa carte, même en « Tout accepter ».

   États figés : ?carte=attente|tape|refuse (sa commande, en « Un par un ») · ?mode=tout (« Tout accepter ») ·
   ?sensible=1 (une commande sensible en « Tout accepter ») · ?sudo=1 (sudo demande un mot de passe dans ton shell) ·
   ?occupe=1 (ton invite n'est pas libre) · ?selection=1 (du texte choisi dans ton écran) · ?coupee=1 ·
   ?chat=0 (le panneau validé, pour comparer). Routes : #serveurs/terminal/vps, #serveurs/terminal/pi (?confirmee=1). */
(function () {
  const UI = M.serveurs, S = window.SERVEURS;
  if (!UI || !S || !UI.vueTerminal) return;
  const { h, ico, av } = M;
  const Q = new URLSearchParams(location.search);
  const T = UI.term;
  const machine = (k) => S.MACHINES.find((m) => m.cle === k);
  const lvl = (m) => S.LEVELS.find((l) => l[0] === m.mika);

  const CH = {
    on: Q.get('chat') !== '0',
    mode: Q.get('mode') === 'tout' || Q.get('sensible') === '1' || Q.get('sudo') === '1' ? 'tout' : 'un',
    carte: Q.get('carte') || 'attente',          // attente | tape | refuse : sa commande en « Un par un »
    sensible: Q.get('sensible') === '1' ? 'attente' : '',
    sudo: Q.get('sudo') === '1' ? 'attente' : '',
    occupe: Q.get('occupe') === '1',
    selection: Q.get('selection') === '1',
    citation: false,
    envoyes: {},                                 // ce que la maquette a « envoyé » dans chaque fil
  };
  UI.chatTerm = CH;

  const PRUNE = 'podman image prune -a --filter until=720h';
  const RMBK = 'rm -rf ~/backups/forgejo-2025';
  const VACUUM = 'sudo journalctl --vacuum-time=14d';

  /* ── L'écran : ce qu'elle a tapé dans ton shell, marqué « Mika » ──── */
  const P = (m) => UI.ansi(S.P(T.comptes[m.cle] || 'deploy', m.cle));
  const sienne = (m, cmd) => `<div class="sv-l svc-par-mika">${P(m)}<span class="st-cmd">${h(cmd)}</span><span class="svc-tag" title="Tapé par Mika dans ton shell, sur ta carte ou en « Tout accepter » ; l'enregistrement le marque">${ico('sparkle', 'xs')}Mika</span></div>`;
  const sortie = (lignes) => lignes.map((l) => `<div class="sv-l">${UI.ansi(l) || '&#8203;'}</div>`).join('');
  const DF_SYS = ['TYPE           TOTAL   ACTIVE   SIZE     RECLAIMABLE', 'Images         41      7        14.2GB   «y:6.8GB (48%)»', 'Containers     7       7        1.1GB    0B (0%)', 'Local Volumes  12      9        21.6GB   1.9GB (9%)'];
  const PRUNED = ['Deleted Images', '«d:3f1c9e0b2a77 7d24e11c0f98 a90b3e5d1c42 2e8f7a06b1d3 …»', '«d:(34 images)»', 'Total reclaimed space: 6.8GB'];
  const DF_APRES = ['Filesystem      Size  Used Avail Use% Mounted on', '/dev/vda1        79G   66G   13G  «g:83%» /'];

  function ecranVps(m) {
    const L = UI.lignes(S.SESSIONS.find((s) => s.id === 'vps-1402').ev, Infinity).map(UI.ligneHtml);
    const sel = CH.selection && !T.coupee;
    let out = L.join('') + sienne(m, 'podman system df');
    out += sel ? `<div class="svc-sel">${sortie(DF_SYS)}<button class="svc-ask" type="button" data-svc-demander>${av('mika', 'xs')}Demander à Mika</button></div>` : sortie(DF_SYS);
    const fini = CH.mode === 'tout' || CH.carte === 'tape';
    if (CH.occupe) {
      out += `<div class="sv-l">${P(m)}<span class="st-cmd">journalctl -u caddy -f</span></div>`
        + sortie(['Dec 02 14:12:58 vps caddy[812]: {"level":"info","msg":"handled request","uri":"/","status":200,"duration":0.41}',
          'Dec 02 14:13:04 vps caddy[812]: {"level":"info","msg":"handled request","uri":"/jeux","status":200,"duration":1.87}',
          'Dec 02 14:13:09 vps caddy[812]: {"level":"warn","msg":"upstream slow","upstream":"site:8080","duration":2.96}'])
        + '<div class="sv-l"><i class="sv-cur on"></i></div>';
      return out;
    }
    if (fini) {
      out += sienne(m, PRUNE) + sortie(PRUNED);
      if (CH.mode === 'tout') out += sienne(m, 'df -h /') + sortie(DF_APRES);
    }
    if (CH.sudo) {
      out += sienne(m, VACUUM);
      if (CH.sudo === 'attente') return out + '<div class="sv-l">[sudo] password for deploy: <i class="sv-cur on"></i></div>';
      out += '<div class="sv-l">[sudo] password for deploy: <span class="sv-inj" title="Le serveur a tapé la valeur ; ni ton navigateur, ni l\'enregistrement, ni Mika ne l\'ont">' + ico('key', 'xs') + 'injection de « VPS · sudo deploy »</span></div>'
        + sortie(['Vacuuming done, freed 812.0M of archived journals from /var/log/journal/5c1d….']);
    }
    if (CH.sensible === 'tape') out += sienne(m, RMBK);
    return out + `<div class="sv-l">${P(m)}${h(T.tapees.vps || '')}<i class="sv-cur on"></i></div>`;
  }

  /* ── Le fil de la machine ────────────────────────────────────────── */
  const moi = (t, txt, cit) => `<div class="msg me">${cit ? `<div class="svc-cit">${ico('terminal', 'xs')}<span>Ton écran · 4 lignes</span></div>` : ''}<div class="bubble">${h(txt)}</div><div class="msg-meta">${h(t)}</div></div>`;
  const pro = (t, html) => `<div class="msg pro">${av('mika', 'sm')}<div class="msg-col"><div class="bubble md">${html}</div><div class="msg-meta">${h(t)} · mode pro</div></div></div>`;
  const jour = (txt) => `<div class="day"><span>${h(txt)}</span></div>`;
  function outils(liste, resume, live) {
    return `<details class="tools-card svc-tools${live ? ' live' : ''}"${live ? ' open' : ''}><summary>${ico('terminal', 'sm')}<b>Son travail</b><span class="muted">${h(resume)}</span>${ico('chev-down', 'sm')}</summary>
      <ol>${liste.map((o) => `<li class="${o.encours ? 'run' : o.ok === false ? 'ko' : 'ok'}"><span class="st">${o.encours ? '<i class="spin"></i>' : ico(o.ok === false ? 'x' : 'check', 'xs')}</span>
        <code>${h(o.nom)}</code><span class="arg">${h(o.arg)}</span><span class="d">${h(o.d)}</span>${o.out ? `<pre>${h(o.out)}</pre>` : ''}</li>`).join('')}</ol></details>`;
  }
  const LIRE = (arg) => ({ nom: 'terminal_read', arg, d: '30 ms' });
  const TAPER = (cmd, d, out, extra) => ({ nom: 'terminal_type', arg: `${cmd} · ${extra || 'dans ton shell'}`, d, out });

  function filVps(m) {
    let f = jour('Hier · mardi 1er décembre')
      + moi('22:44', 'forgejo crache un avertissement SMTP au démarrage, c\'est grave ?')
      + outils([LIRE('ton écran · les 50 dernières lignes')], '1 outil · elle a lu ton écran · 0,4 s')
      + pro('22:45', '<p>Non. Forgejo n\'arrive pas à joindre son serveur de courrier au démarrage (<code>lookup smtp.exemple.net: no such host</code>) : les notifications par mail ne partent pas, le reste marche.</p><p>La section <code>[mailer]</code> de <code>app.ini</code> pointe vers un nom qui ne résout pas. À corriger quand tu veux.</p>')
      + jour('Aujourd\'hui · mercredi 2 décembre')
      + moi('14:09', '92 % sur / . c\'est les volumes ou les images ?')
      + outils([LIRE('ton écran · 38 lignes (df, du, podman ps)'), TAPER('podman system df', '1,4 s', 'Images 41 · 7 actives · 6.8GB récupérables', 'dans ton shell · ta carte, 14:10')], '2 outils · ton écran, 1 commande dans ton shell · 1 min 4 s')
      + pro('14:10', `<p>Les <strong>volumes</strong> (21,6 Go) servent presque tous : 1,9 Go à reprendre. La place est dans les <strong>images</strong> : 41, dont 7 servent à un conteneur, et <strong>6,8 Go</strong> récupérables.</p>
          <p>Je peux purger celles qui ne servent à aucun conteneur et ont plus de 30 jours :</p><pre class="svc-code">${h(PRUNE)}</pre>`)
      + moi('14:12', 'vas-y');
    if (T.coupee) return f + pro('14:20', '<p>Tu m\'as coupée de ta session : je ne lis plus ton écran et je ne tape plus rien. J\'ai retiré ma commande. On peut continuer à en parler.</p>');
    if (CH.occupe) return f + outils([TAPER(PRUNE, 'attend ton invite', '', 'une commande tourne : journalctl -u caddy -f')].map((o) => ({ ...o, encours: true })), 'Au travail… · elle attend ton invite', true);
    if (CH.mode === 'tout') {
      f += outils([TAPER(PRUNE, '38 s', 'Deleted Images · 34 images · 6.8GB', 'dans ton shell · Tout accepter'), TAPER('df -h /', '0,2 s', '/dev/vda1 79G 66G 13G 83% /', 'dans ton shell · Tout accepter')], '2 commandes dans ton shell, sans carte · 41 s')
        + pro('14:13', '<p>C\'est fait : 34 images en moins, <strong>6,8 Go</strong> repris. Le disque est à <strong>83 %</strong> (13 Go libres).</p>');
      if (CH.sensible) {
        f += moi('14:15', 'supprime aussi ~/backups/forgejo-2025, ça ne sert plus');
        if (CH.sensible === 'attente') f += outils([{ ...TAPER(RMBK, 'attend ta carte', '', 'commande sensible (rm -rf)'), encours: true }], 'Au travail… · une commande sensible attend ta carte', true);
        else if (CH.sensible === 'tape') f += outils([TAPER(RMBK, '0,9 s', '', 'dans ton shell · ta carte, 14:16')], '1 commande dans ton shell · ta carte') + pro('14:16', '<p>Supprimé : <code>~/backups/forgejo-2025</code> n\'existe plus (2,1 Go).</p>');
        else f += `<div class="approval done">${ico('x')}<span>Refusé à 14:16 : rien n'est tapé dans ton shell.</span></div>` + pro('14:16', '<p>D\'accord, je n\'y touche pas.</p>');
      }
      if (CH.sudo) {
        f += moi('14:15', 'et les journaux, 1,1 Go c\'est trop. garde deux semaines');
        if (CH.sudo === 'attente') f += outils([{ ...TAPER(VACUUM, 'attend ton mot de passe', '', 'sudo le demande dans ton shell'), encours: true }], 'Au travail… · sudo attend ton mot de passe', true);
        else f += outils([TAPER(VACUUM, '2,2 s', 'Vacuuming done, freed 812.0M', 'dans ton shell · Tout accepter')], '1 commande dans ton shell · le mot de passe injecté par toi') + pro('14:16', '<p>Fait : les journaux gardent deux semaines, <strong>812 Mo</strong> repris.</p>');
      }
      return f;
    }
    if (CH.carte === 'attente') return f + outils([{ ...TAPER(PRUNE, 'attend ta carte', '', 'dans ton shell'), encours: true }], 'Au travail… · sa commande attend ta carte', true);
    if (CH.carte === 'tape') {
      return f + outils([TAPER(PRUNE, '38 s', 'Deleted Images · 34 images · 6.8GB', 'dans ton shell · ta carte, 14:20')], '1 commande dans ton shell · 38 s')
        + pro('14:21', '<p>C\'est fait : 34 images supprimées, <strong>6,8 Go</strong> repris.</p><p>Je te tape <code>df -h /</code> pour voir où en est le disque ?</p>');
    }
    return f + `<div class="approval done">${ico('x')}<span>Refusé à 14:20 : rien n'est tapé dans ton shell.</span></div>` + pro('14:20', '<p>D\'accord, je laisse les images. Il reste 6,4 Go de libre sur <code>/</code>.</p>');
  }

  function filVide(m) {
    return `<div class="svc-vide">${av('mika', 'lg')}<b>Le fil de ${h(m.cle)}</b>
      <p>Une conversation en mode pro, rien que sur cette machine : tu la retrouves à chaque terminal ouvert ici, et dans le Chat.</p>
      <ul><li>${ico('eye', 'xs')}Elle lit ton écran quand ta question l'exige, et le dit.</li><li>${ico('terminal', 'xs')}Ce que tu lui demandes, elle le tape dans ton shell${CH.mode === 'tout' ? '' : ', sur ta carte'}.</li><li>${ico('shield', 'xs')}Une commande sensible attend toujours ta carte.</li></ul></div>`;
  }

  /* La carte (en bas, au-dessus du champ), ou ce qui attend un geste de toi. */
  function dock(m) {
    if (m.cle !== 'vps' || T.coupee) return '';
    if (CH.occupe) {
      return `<div class="approval svc-wait"><div class="ap-line">${ico('clock')}<div class="ap-main"><b>Elle attend ton invite</b>
        <span class="ap-meta"><code>journalctl -u caddy -f</code> tourne dans ton shell : elle tapera <code>${h(PRUNE.split(' ').slice(0, 3).join(' '))}…</code> dès que tu reprends la main (Ctrl C).</span></div>
        <button class="btn sm" type="button" data-svc-annuler>Annuler sa commande</button></div></div>`;
    }
    if (CH.sudo === 'attente') {
      return `<div class="approval svc-wait"><div class="ap-line">${ico('key')}<div class="ap-main"><b>sudo demande le mot de passe de deploy</b>
        <span class="ap-meta">Elle ne tape jamais un secret dans ton shell : l'injecter est ton geste.</span></div>
        <button class="btn sm" type="button" data-svc-annuler>Annuler (Ctrl C)</button><button class="btn sm primary" type="button" data-svc-injecter>${ico('key', 'sm')}Injecter « VPS · sudo deploy »</button></div></div>`;
    }
    if (CH.mode === 'tout' && CH.sensible === 'attente') return carte(RMBK, true);
    if (CH.mode === 'un' && CH.carte === 'attente') return carte(PRUNE, false);
    return '';
  }
  function carte(cmd, sensible) {
    return `<div class="approval svc-ap${sensible ? ' sensible' : ''}"><div class="ap-line">${ico('shield')}<div class="ap-main"><b>${sensible ? 'Mika voudrait taper une commande sensible' : 'Mika voudrait taper dans ton shell'}</b>
        <code class="svc-ap-cmd">${h(cmd)}</code>
        <span class="ap-meta">${sensible ? '<span class="tag danger">rm -rf</span> toujours sur ta carte, même en « Tout accepter »' : 'vps · deploy · à ton invite'} · <span class="ap-exp">la boucle attend</span></span></div></div>
      <div class="svc-ap-btns"><button class="btn sm" type="button" data-svc-carte="refuse">Refuser</button><button class="btn sm primary" type="button" data-svc-carte="tape">${ico('terminal', 'sm')}Taper la commande</button></div>
      <details class="ap-more"><summary>${ico('chev-right', 'xs')}Ce qui se passera</summary>
        <p class="ap-help">Elle la tape à ton invite, comme si c'était toi, puis lit la sortie sur ton écran. Tu la vois s'écrire dans ton terminal ; l'enregistrement marque ses frappes « Mika ». ${sensible ? 'C\'est une commande sensible (la liste de la console) : « Tout accepter » ne la laisse jamais passer seule.' : '« Tout accepter », en bas, laisse partir les suivantes sans carte, sauf les commandes sensibles.'} Seuls ces boutons décident : un « oui » tapé dans le fil ne vaut pas accord.</p></details></div>`;
  }

  function champ(m) {
    const off = m.cle === 'pi' && !T.confirmee;
    return `<div class="composer pro svc-composer">${CH.citation ? `<div class="svc-cit-chip">${ico('terminal', 'xs')}<span><b>Ton écran · 4 lignes</b> <span class="muted">podman system df</span></span><button class="btn icon ghost xs" type="button" data-svc-sans-cit title="Retirer">${ico('x', 'xs')}</button></div>` : ''}
      <textarea data-svc-input rows="1" placeholder="${off ? 'La session attend ta confirmation…' : `Demande à Mika, sur ${h(m.cle)}…`}"></textarea>
      <div class="cmp-bar"><button class="pill-toggle${CH.mode === 'tout' ? ' bolt' : ''}" type="button" data-svc-mode title="${CH.mode === 'tout' ? 'Ses commandes partent dans ton shell sans carte, sauf les commandes sensibles' : 'Chaque commande qu\'elle voudrait taper attend ta carte'}">${ico(CH.mode === 'tout' ? 'bolt' : 'shield', 'sm')}<span>${CH.mode === 'tout' ? 'Tout accepter' : 'Un par un'}</span></button>
        <span class="grow"></span><button class="btn primary sm" type="button" data-svc-envoyer>${ico('send', 'sm')}<span class="lbl">Envoyer</span></button></div></div>`;
  }

  function niveau(m) {
    const lv = lvl(m);
    if (T.coupee && m.cle === 'vps') {
      return `<div class="svc-etat coupee">${ico('sv-ciseaux', 'sm')}<div><b>Coupée de ta session</b><span>Elle ne lit plus ton écran et ne tape plus rien ; vous pouvez toujours parler.</span></div><button class="btn sm" type="button" data-svc-rendre>Lui rendre</button></div>`;
    }
    if (m.cle === 'pi' && !T.confirmee) return `<div class="svc-etat">${ico('sv-empreinte', 'sm')}<div><b>Pas encore de session</b><span>La clé d'hôte attend ta confirmation : elle n'a ni écran à lire ni shell où taper. Vous pouvez parler.</span></div></div>`;
    return `<div class="svc-etat">${ico('eye', 'sm')}<div><b>Ta présence suffit</b><span>Ici, elle lit ton écran et tape dans ton shell. Sans toi, depuis le Chat : « ${h(lv[1])} ». <a href="#serveurs/machines/${m.cle}/acces">Son niveau</a></span></div></div>`;
  }

  function panneau(m) {
    if (!T.panneau) {
      const n = m.cle === 'vps' && !T.coupee && dock(m) ? '<b class="badge mika">1</b>' : '';
      return `<aside class="sv-mpanel replie"><button class="sv-mp-rail" type="button" data-sv-panneau title="Ouvrir le fil de Mika">${av('mika', 'sm', 'on')}${n}<span>Mika · fil de ${h(m.cle)}</span>${ico('chev-left', 'xs')}</button></aside>`;
    }
    const envoyes = (CH.envoyes[m.cle] || []).map((x) => moi(x.t, x.txt, x.cit) + (x.rep ? pro(x.t, x.rep) : '')).join('');
    const fil = (m.cle === 'vps' ? filVps(m) : filVide(m)) + envoyes;
    return `<aside class="sv-mpanel svc"><div class="sv-mp-head">${av('mika', 'sm', 'on')}<div class="grow"><b>Mika</b><small>fil de travail de ${h(m.cle)} · mode pro</small></div>
        <button class="btn icon ghost sm" type="button" data-svc-chat title="Ce fil dans le Chat">${ico('chat', 'sm')}</button>
        <button class="btn icon ghost sm" type="button" data-svc-menu title="Le fil">${ico('more', 'sm')}</button>
        <button class="btn icon ghost sm" type="button" data-sv-panneau title="Replier">${ico('chev-right', 'sm')}</button></div>
      ${niveau(m)}
      <div class="sv-mp-scroll svc-scroll" data-sv-mp-scroll><div class="chat-thread svc-thread">${fil}</div></div>
      <div class="svc-dock">${dock(m)}${champ(m)}</div></aside>`;
  }

  function presence(m) {
    const n = m.cle === 'vps' && !T.coupee && dock(m) ? '<b class="badge mika">1</b>' : '';
    if (m.cle === 'vps' && T.coupee) return `<button class="sv-th-mika off" type="button" data-sv-panneau title="Elle ne lit plus ton écran et ne tape plus rien">${av('mika', 'xs')}<span>Mika coupée</span></button>`;
    const quoi = m.cle === 'vps' && CH.occupe ? 'attend ton invite' : m.cle === 'vps' && CH.sudo === 'attente' ? 'attend ton mot de passe' : `fil de ${m.cle}`;
    return `<button class="sv-th-mika" type="button" data-sv-panneau aria-pressed="${T.panneau}" title="Le fil de Mika sur cette machine">${av('mika', 'xs', 'on')}<span>Mika · ${h(quoi)}</span>${n}</button>`;
  }

  /* ── Greffe sur le terminal validé ───────────────────────────────── */
  const vue0 = UI.vueTerminal;
  UI.vueTerminal = function (body, ctx) {
    vue0(body, ctx);
    if (!CH.on) return;
    const k = body.querySelector('.sv-ttab.on b');
    const m = k && machine(k.textContent);
    if (!m) return;
    const panel = body.querySelector('.sv-mpanel');
    if (panel) panel.outerHTML = panneau(m);
    const pres = body.querySelector('.sv-th-mika');
    if (pres) pres.outerHTML = presence(m);
    const dot = body.querySelector('.sv-ttab.on .sv-tt-dot.mika');
    if (dot) dot.title = 'Le fil de Mika est ouvert sur cette session';
    if (m.cle === 'vps') {
      const sc = body.querySelector('.sv-screen');
      if (sc) {
        sc.innerHTML = ecranVps(m);
        sc.removeAttribute('data-sv-ecran');            // « Demander à Mika » est dans l'écran : pas le toast du terminal
        sc.setAttribute('data-svc-ecran', '');
        sc.scrollTop = sc.scrollHeight;
      }
      const st = body.querySelector('.sv-tstatus');
      if (st && !T.coupee) st.insertAdjacentHTML('beforeend', `<span class="svc-lu">${ico('eye', 'xs')}Mika a lu ton écran à 14:09</span>`);
    }
    const tb = body.querySelector('.sv-tbody');
    if (tb) tb.classList.add('svc-on');
    const s = body.querySelector('.svc-scroll');
    if (s) s.scrollTop = s.scrollHeight;
  };

  const heure = () => { const d = new Date(); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; };
  function envoyer(sec) {
    const ta = sec.querySelector('[data-svc-input]');
    const k = sec.querySelector('.sv-ttab.on b');
    if (!ta || !k) return;
    const txt = ta.value.trim();
    if (!txt && !CH.citation) return;
    const cle = k.textContent;
    (CH.envoyes[cle] = CH.envoyes[cle] || []).push({ t: heure(), txt: txt || 'c\'est quoi, ça ?', cit: CH.citation,
      rep: CH.citation ? '<p>C\'est la place que prend Podman : 41 images dont 34 inutilisées (6,8 Go), 12 volumes dont 9 servent. Rien d\'anormal, juste de vieilles images après les mises à jour.</p>' : '' });
    CH.citation = false;
    M.rafraichir();
    if (!CH.envoyes[cle][CH.envoyes[cle].length - 1].rep) M.toast('Maquette : elle répondrait ici, en mode pro, dans le fil de ' + cle + '.', { mika: true, ico: 'terminal' });
  }

  const brancher0 = UI.brancherTerminal;
  UI.brancherTerminal = function (sec) {
    brancher0(sec);
    M.on(sec, '[data-svc-envoyer]', 'click', () => envoyer(sec));
    sec.addEventListener('keydown', (e) => { if (e.target.matches('[data-svc-input]') && e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); envoyer(sec); } });
    sec.addEventListener('input', (e) => { if (e.target.matches('[data-svc-input]')) { e.target.style.height = 'auto'; e.target.style.height = Math.min(e.target.scrollHeight, 160) + 'px'; } });
    M.on(sec, '[data-svc-mode]', 'click', () => {
      CH.mode = CH.mode === 'tout' ? 'un' : 'tout';
      M.rafraichir();
      M.toast(CH.mode === 'tout' ? 'Tout accepter : ses commandes partent dans ton shell sans carte, sauf les commandes sensibles. Pour cette session.' : 'Un par un : chaque commande attend ta carte.', { ico: CH.mode === 'tout' ? 'bolt' : 'shield', duree: 3600 });
    });
    M.on(sec, '[data-svc-carte]', 'click', (e, b) => {
      const v = b.dataset.svcCarte;
      if (CH.mode === 'tout' && CH.sensible === 'attente') CH.sensible = v; else CH.carte = v;
      M.rafraichir();
      M.toast(v === 'tape' ? 'Elle la tape à ton invite : regarde ton terminal' : 'Refusé : rien n\'est tapé', { ico: v === 'tape' ? 'terminal' : 'x', mika: v === 'tape' });
    });
    M.on(sec, '[data-svc-injecter]', 'click', () => { CH.sudo = 'fait'; M.rafraichir(); M.toast('Injecté : « VPS · sudo deploy » · ni ton navigateur, ni l\'enregistrement, ni Mika n\'ont la valeur', { ico: 'key', duree: 3600 }); });
    M.on(sec, '[data-svc-annuler]', 'click', () => M.toast('Maquette : sa commande serait retirée, elle le dirait dans le fil.', { ico: 'x' }));
    M.on(sec, '[data-svc-demander]', 'click', () => {
      CH.selection = false; CH.citation = true; M.rafraichir();
      setTimeout(() => { const ta = sec.querySelector('[data-svc-input]'); if (ta) ta.focus(); }, 30);
    });
    M.on(sec, '[data-svc-ecran]', 'click', (e) => { if (!e.target.closest('[data-svc-demander]')) M.toast('Maquette : le vrai terminal (xterm.js) prend tes frappes ici. Sélectionne du texte : « Demander à Mika » apparaît.', { ico: 'terminal' }); });
    M.on(sec, '[data-svc-sans-cit]', 'click', () => { CH.citation = false; M.rafraichir(); });
    M.on(sec, '[data-svc-rendre]', 'click', () => { T.coupee = false; M.rafraichir(); M.toast('Elle lit de nouveau ton écran et tape dans ton shell', { mika: true }); });
    M.on(sec, '[data-svc-chat]', 'click', () => M.toast('Ce fil est aussi dans le Chat, en mode pro : « VPS du site et des jeux », dans la liste des fils.', { ico: 'chat', duree: 3600 }));
    M.on(sec, '[data-svc-menu]', 'click', (e, b) => {
      const k = sec.querySelector('.sv-ttab.on b');
      const cle = k ? k.textContent : 'vps';
      M.menu(b, [
        { entete: `Le fil de ${cle}` },
        { label: 'Ouvrir dans le Chat', ico: 'chat', action: () => M.toast('Le Chat s\'ouvrirait en mode pro sur ce fil.', { ico: 'chat' }) },
        { label: 'Renommer, décrire', ico: 'pen', action: () => M.toast('Le titre et la description du fil, comme dans le Chat (/renommer).', { ico: 'pen' }) },
        { label: 'Nouveau fil pour cette machine', ico: 'plus', action: () => M.toast('L\'ancien fil reste dans la liste du Chat ; le nouveau devient celui de la machine (/clear).', { ico: 'plus', duree: 3600 }) },
        'sep',
        ...(cle === 'vps' && !T.coupee ? [{ label: 'Couper Mika de ta session', ico: 'sv-ciseaux', action: () => couper() }] : []),
      ]);
    });
  };

  function couper() {
    const el = M.modal({ titre: 'Couper Mika', taille: 'narrow', corps: '<p>Elle ne lit plus ton écran et ne tape plus rien dans ton shell tant que ce terminal est ouvert ; sa commande en attente est retirée. Le fil reste : vous pouvez continuer à parler. Ce qu\'elle a déjà tapé reste dans l\'enregistrement.</p>',
      pied: '<span class="grow"></span><button class="btn" type="button" data-close>Annuler</button><button class="btn danger" type="button" data-ok>Couper Mika</button>' });
    el.querySelector('[data-ok]').addEventListener('click', () => { M.fermerModal(); T.coupee = true; M.rafraichir(); M.toast('Mika coupée de ta session', { ico: 'x' }); });
  }

  /* ── Les notes de l'écran ────────────────────────────────────────── */
  const def = M.ecrans.serveurs;
  if (def && def.notes) {
    const notes0 = def.notes;
    def.notes = (ctx) => {
      const base = notes0(ctx);
      if (!ctx || ctx.onglet !== 'terminal' || !CH.on) return base;
      return [
        { groupe: 'Le chat du terminal (proposé le 2026-12-06)', statut: 'decide', titre: 'Un fil de travail par machine', texte: 'le panneau « Mika » devient une conversation en mode pro ; le même fil à chaque terminal ouvert sur la machine, et dans la liste des fils du Chat, où il se continue' },
        { statut: 'decide', titre: 'Elle lit ton écran quand il faut', texte: 'un outil à elle (terminal_read) lit les dernières lignes de ta session, masquées comme tout ce qui revient ; le fil le dit, la barre d\'état aussi ; une sélection offre « Demander à Mika » (une citation dans ton message)' },
        { statut: 'decide', titre: 'Elle tape dans ton shell', texte: 'à une invite libre, jamais pendant que tu tapes ou qu\'une commande tourne ; « Un par un » : une carte par commande ; « Tout accepter » : sans carte. Ses frappes sont marquées « Mika » à l\'écran et dans l\'enregistrement' },
        { statut: 'decide', titre: 'Ta présence suffit', texte: 'dans ton terminal ouvert, le niveau de Mika sur la machine ne compte pas ; il vaut quand elle agit sans toi (Chat, procédures)' },
        { statut: 'decide', titre: 'Commandes sensibles', texte: 'toujours une carte, même en « Tout accepter »' },
        { statut: 'decide', titre: 'Serveurs et Coffre réservés aux opérateurs', texte: 'par défaut, ouvrables par compte dans la console : un chantier à part, après celui-ci' },
        { groupe: 'Choisi pour la maquette, à valider', statut: 'À trancher', titre: '« Tout accepter » vaut pour cette session', texte: 'chaque terminal ouvert repart en « Un par un » ; distinct du « Tout accepter » du Chat (ADR 0170), qui ne décide jamais une carte du bastion' },
        { statut: 'À trancher', titre: 'Un secret ne se tape pas par elle', texte: 'quand sudo demande un mot de passe dans ton shell, le fil offre « Injecter » : c\'est ton geste. Une commande qui cite le coffre (⟦coffre:…⟧) passe par son propre canal, comme aujourd\'hui' },
        { statut: 'À trancher', titre: 'Invisible, et les comptes « réservés aux personnes »', texte: 'Invisible : pas de fil sur la machine (elle ignore qu\'elle existe). Un compte réservé aux personnes : elle parle et lit ton écran, mais ne tape pas' },
        { statut: 'À trancher', titre: 'Qui décide sa carte', texte: 'la personne dont c\'est le shell, même sur la machine d\'un autre (le NUC de Léa, que tu administres) : elle tape en ton nom, dans ta session' },
        { statut: 'À trancher', titre: 'Le rebond sur son canal', texte: 'dans le terminal, il laisse la place au shell partagé ; depuis le Chat, elle passe toujours par la route serveur et son propre canal (ADR 0333)' },
        { statut: 'existe', titre: 'Les fils du mode pro, la trame tool, la boucle qui attend la carte', src: 'ADR 0164 · ADR 0165 · ADR 0170' },
        { statut: 'existe', titre: 'Le repérage des commandes du terminal', texte: 'le serveur suit déjà l\'invite et la ligne tapée pour l\'enregistrement : la base de « invite libre »', src: 'app/domains/bastion/api/terminal.py' },
        { statut: 'manque', titre: 'Le fil lié à la machine, terminal_read et terminal_type', texte: 'le fil qui garde sa machine (comme projects.strand_entered), les deux outils, la session tenue pour le fil, la carte « taper dans ton shell », les marques « Mika » de l\'écran ; les ADR qui révisent 0333 et 0334' },
        ...base,
      ];
    };
  }
})();
