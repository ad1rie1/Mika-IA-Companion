/* Apps (proposé le 2026-11-28, pas encore validé) — le kit d'interface : ce qu'une app de la Forge peut montrer.

   Une app ne rend ni HTML, ni CSS, ni script : son écran est un JSON,

     { "ui": 1, "title"?, "subtitle"?, "actions"?: [bouton…], "blocks": [bloc…] }

   fait de blocs d'un vocabulaire fermé, que le serveur vérifie (un champ inconnu refuse tout l'écran) et que chaque
   client dessine à sa façon : ce fichier pour les deux maquettes (web et Android), le vrai client web en TypeScript,
   l'app en Compose. La forme tient à trois choses que l'app choisit dans des jeux fermés : une couleur (douze
   teintes), des icônes (apps-icones.js), des tons (ok, warn, danger, info, accent, muted).

   Les blocs (« type ») :
     mise en page   hero · section · grid · split · tabs · card · divider
     contenu        text · note · stats · facts · list (rows, cards, compact, feed) · table · timeline · tags · empty
     chiffres       chart (line, area, bars, stack, donut, spark) · progress (bar, ring, steps) · calendar
     images         image · gallery (servies par le serveur, jamais chargées du dehors par le client)
     gestes         buttons · form (une action déclarée au manifeste)

   Un lien (« href ») : { screen, params? } vers un autre écran de la même app, { url } vers le dehors (http ou
   https, ouvert à part), { chat } qui préremplit le champ du chat sans rien envoyer. Un bouton : un lien, ou une
   action déclarée ({ action, args? } ; « form »: true ouvre son formulaire au lieu de l'exécuter).

   MikaKit.rendre(page, ctx) rend le HTML ; ctx = { app, actions (celles de l'écran, lues du manifeste), peutAgir,
   compact (un téléphone), extra (des blocs propres à la maquette, préfixés « _ ») }. MikaKit.brancher(racine, gestes)
   relie les clics : gestes = { aller(href), agir(cle, args, ouvrirFormulaire), cocher(cle, args, coche),
   menu(ancre, entrées, choisir) }.

   Quand la place manque (ctx.compact), c'est le client qui s'arrange, jamais l'app : les boutons d'une ligne se
   rangent sous un menu ⋯ dès qu'il y en a deux, une table de plus de quatre colonnes devient une fiche par ligne, les
   filtres passent en puces sur une rangée qui défile. */
(function () {
  'use strict';
  const h = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ico = (n, cls) => `<svg class="ico${cls ? ' ' + cls : ''}" aria-hidden="true"><use href="#i-${h(n)}"/></svg>`;
  const J = (o) => h(JSON.stringify(o));

  const COULEURS = ['indigo', 'blue', 'cyan', 'teal', 'green', 'lime', 'amber', 'orange', 'red', 'fuchsia', 'violet', 'slate'];
  const TONS = ['accent', 'info', 'ok', 'warn', 'danger', 'muted'];
  /* La teinte d'un élément : un ton, ou une des douze couleurs ; sans rien, celle de l'app. */
  const teinte = (o) => {
    const t = o && (o.tone || o.color);
    return !t ? '' : COULEURS.includes(t) ? ` data-c="${t}"` : TONS.includes(t) ? ` data-t="${t}"` : '';
  };
  const nombre = (n) => typeof n === 'number' ? n.toLocaleString('fr-FR', { maximumFractionDigits: 2 }) : String(n);

  /* ── Un texte : un Markdown réduit (gras, italique, code, liens http(s), listes), toujours échappé ── */
  function md(src) {
    const ligne = (s) => h(s)
      .replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[^*])\*([^*]+)\*/g, '$1<i>$2</i>').replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noreferrer noopener">$1</a>');
    const out = [];
    let liste = null;
    String(src || '').split(/\n/).forEach((l) => {
      const m = l.match(/^\s*[-•]\s+(.*)$/);
      if (m) { (liste = liste || []).push(`<li>${ligne(m[1])}</li>`); return; }
      if (liste) { out.push(`<ul>${liste.join('')}</ul>`); liste = null; }
      if (l.trim()) out.push(`<p>${ligne(l)}</p>`);
    });
    if (liste) out.push(`<ul>${liste.join('')}</ul>`);
    return out.join('');
  }

  /* ── Liens et boutons ── */
  function lien(href, dedans, cls, attrs) {
    const c = cls ? ` class="${cls}"` : '';
    if (!href) return `<span${c}${attrs || ''}>${dedans}</span>`;
    if (href.url) return `<a${c} href="${h(href.url)}" target="_blank" rel="noreferrer noopener"${attrs || ''}>${dedans}</a>`;
    return `<a${c} href="#" data-k-go="${J(href)}"${attrs || ''}>${dedans}</a>`;
  }
  function bouton(b, ctx, tailleDefaut) {
    if (!b) return '';
    if (b.action && !ctx.peutAgir) return '';        // en lecture seule, un geste n'est pas offert
    const def = b.action ? (ctx.actions || {})[b.action] || {} : {};
    const style = b.style || (def.danger ? 'danger' : 'soft');
    const cls = `k-btn ${style}${(b.size || tailleDefaut) === 'sm' ? ' sm' : ''}${b.label ? '' : ' icon'}`;
    const dedans = `${b.icon ? ico(b.icon) : ''}${b.label ? `<span>${h(b.label)}</span>` : ''}`;
    const titre = b.label ? '' : ` title="${h(b.hint || def.label || '')}" aria-label="${h(b.hint || def.label || '')}"`;
    if (b.href) return lien(b.href, dedans + (b.href.url ? ico('external', 'xs') : ''), cls, titre);
    return `<button type="button" class="${cls}"${titre} data-k-act="${h(b.action)}" data-k-args="${J(b.args || {})}"${b.form ? ' data-k-form' : ''}>${dedans}</button>`;
  }
  const boutons = (list, ctx, taille) => (list || []).map((b) => bouton(b, ctx, taille)).join('');
  /* Les mêmes gestes, rangés sous un menu ⋯ : chaque entrée garde son nom (celui du bouton, sinon celui de l'action). */
  function entrees(list, ctx) {
    return (list || []).filter((b) => b && (!b.action || ctx.peutAgir)).map((b) => {
      const def = b.action ? (ctx.actions || {})[b.action] || {} : {};
      return { label: b.label || b.hint || def.label || '', icon: b.icon || def.icon || '', action: b.action || '', args: b.args || {}, form: !!b.form, href: b.href || null,
        danger: b.style === 'danger' || !!def.danger };
    });
  }
  function gestesDeLigne(list, ctx) {
    const l = entrees(list, ctx);
    if (!ctx.compact || l.length < 2) return boutons(list, ctx, 'sm');
    return `<button type="button" class="k-btn sm plain icon" data-k-menu="${J(l)}" title="Plus" aria-label="Plus">${ico('more')}</button>`;
  }

  /* ── Petites pièces ── */
  const pastille = (b) => b ? `<span class="k-badge"${teinte(b)}>${b.icon ? ico(b.icon, 'xs') : ''}${h(b.text)}</span>` : '';
  const tuile = (icon, o, cls) => `<span class="k-tile${cls ? ' ' + cls : ''}"${teinte(o)}>${ico(icon)}</span>`;
  const jauge = (m) => {
    const r = Math.max(0, Math.min(1, m.ratio || 0));
    return `<span class="k-meter"${teinte(m)}><i><b style="width:${(r * 100).toFixed(1)}%"></b></i>${m.text ? `<span>${h(m.text)}</span>` : ''}</span>`;
  };
  const initiales = (nom) => String(nom).split(/[\s.-]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('');
  const avatar = (nom, cls) => `<span class="k-av${cls ? ' ' + cls : ''}" data-h="${[...String(nom)].reduce((x, c) => (x * 31 + c.charCodeAt(0)) >>> 0, 0) % 6}">${h(initiales(nom))}</span>`;
  function quand(at, relatif) {
    const d = new Date(at);
    if (relatif === false) return d.toLocaleString('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    const min = Math.round((MikaKit.maintenant - d.getTime()) / 60000);
    if (min < 1) return 'à l\'instant';
    if (min < 60) return `il y a ${min} min`;
    if (min < 60 * 24) return `il y a ${Math.round(min / 60)} h`;
    if (min < 60 * 24 * 7) return `il y a ${Math.round(min / 1440)} j`;
    return d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' });
  }
  /* Une valeur (dans facts, une cellule de table) : un texte, un nombre, ou un objet { kind }. */
  function valeur(v) {
    if (v == null || v === '') return '<span class="k-muted">—</span>';
    if (typeof v === 'number') return `<span class="k-num">${nombre(v)}</span>`;
    if (typeof v === 'boolean') return v ? ico('check', 'sm') : '<span class="k-muted">—</span>';
    if (typeof v !== 'object') return h(v);
    switch (v.kind) {
      case 'badge': return pastille(v);
      case 'meter': return jauge(v);
      case 'when': return `<time class="k-muted">${h(quand(v.at, v.relative))}</time>`;
      case 'link': return lien(v.url ? { url: v.url } : { screen: v.screen, params: v.params }, h(v.text), 'k-link');
      case 'icon': return `<span class="k-inl"${teinte(v)}>${ico(v.icon, 'sm')}${v.text ? h(v.text) : ''}</span>`;
      case 'avatar': return `<span class="k-inl">${avatar(v.text, 'xs')}${h(v.text)}</span>`;
      case 'num': return `<span class="k-num"${teinte(v)}>${h(v.text)}</span>`;
      case 'mono': return `<code>${h(v.text)}</code>`;
      case 'muted': return `<span class="k-muted">${h(v.text)}</span>`;
      default: return `<span${teinte(v)}${v.tone || v.color ? ' class="k-tinted"' : ''}>${v.emphasis ? `<b>${h(v.text)}</b>` : h(v.text)}</span>${v.secondary ? `<small class="k-muted"> ${h(v.secondary)}</small>` : ''}`;
    }
  }

  /* ── Les courbes : du SVG étiré (traits à épaisseur fixe), les libellés en HTML ── */
  const SERIE = ['', 'blue', 'amber', 'fuchsia', 'teal', 'slate'];   // la première série prend la couleur de l'app
  const cSerie = (s, i) => (s.color && COULEURS.includes(s.color)) ? ` data-c="${s.color}"` : (SERIE[i % SERIE.length] ? ` data-c="${SERIE[i % SERIE.length]}"` : '');
  function bornes(series, zero, y) {
    const tout = series.flatMap((s) => s.values).filter((v) => v != null);
    let lo = Math.min(...tout), hi = Math.max(...tout);
    if (y) return [y[0], y[1]];
    if (zero !== false) lo = Math.min(0, lo);
    if (hi === lo) hi = lo + 1;
    const pas = Math.pow(10, Math.floor(Math.log10(hi - lo))) / 2;
    return [Math.floor(lo / pas) * pas, Math.ceil(hi / pas) * pas];
  }
  const chemin = (vals, lo, hi) => vals.map((v, i) => `${i ? 'L' : 'M'}${(vals.length < 2 ? 50 : i / (vals.length - 1) * 100).toFixed(2)} ${(100 - (v - lo) / (hi - lo) * 100).toFixed(2)}`).join(' ');
  function trace(vals, cls) {
    const lo = Math.min(...vals), hi = Math.max(...vals) === lo ? lo + 1 : Math.max(...vals);
    const d = chemin(vals, lo - (hi - lo) * 0.12, hi + (hi - lo) * 0.12);
    return `<svg class="k-spark${cls ? ' ' + cls : ''}" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path class="aire" d="${d} L100 100 L0 100 Z"/><path class="trait" d="${d}"/></svg>`;
  }
  function courbe(b) {
    const kind = b.kind || 'line', unit = b.unit || '';
    const dit = (v) => `${nombre(v)}${unit ? ' ' + unit : ''}`;
    const legende = b.series.length > 1 || b.legend ? `<div class="k-legend">${b.series.map((s, i) => `<span${cSerie(s, i)}><i${s.dash ? ' class="tirets"' : ''}></i>${h(s.label)}</span>`).join('')}</div>` : '';
    const tete = b.title || legende ? `<div class="k-chart-head">${b.title ? `<b>${h(b.title)}</b>` : ''}${legende}</div>` : '';
    if (kind === 'spark') return `<div class="k-chart spark"${teinte(b)}>${trace(b.series[0].values)}</div>`;
    if (kind === 'donut') {
      const s = b.series, total = s.reduce((a, x) => a + x.values[0], 0) || 1;
      let acc = 0;
      const arcs = s.map((x, i) => {
        const part = x.values[0] / total * 100, a = `<circle r="15.915" cx="21" cy="21" pathLength="100" stroke-dasharray="${Math.max(0, part - 0.8).toFixed(2)} ${(100 - Math.max(0, part - 0.8)).toFixed(2)}" stroke-dashoffset="${(-acc).toFixed(2)}"${cSerie(x, i)}/>`;
        acc += part;
        return a;
      }).join('');
      return `<div class="k-chart donut">${b.title ? `<div class="k-chart-head"><b>${h(b.title)}</b></div>` : ''}<div class="k-donut">
        <div class="k-donut-ring"><svg viewBox="0 0 42 42" aria-hidden="true">${arcs}</svg><div><b>${h(b.center || dit(total))}</b>${b.center_label ? `<small>${h(b.center_label)}</small>` : ''}</div></div>
        <ul>${s.map((x, i) => `<li${cSerie(x, i)}><i></i><span>${h(x.label)}</span><b>${dit(x.values[0])}</b><small>${Math.round(x.values[0] / total * 100)} %</small></li>`).join('')}</ul></div></div>`;
    }
    const labels = b.x || [];
    if (kind === 'bars' || kind === 'stack') {
      const n = Math.max(...b.series.map((s) => s.values.length));
      const sommes = Array.from({ length: n }, (_, i) => b.series.reduce((a, s) => a + (s.values[i] || 0), 0));
      const [lo, hi] = bornes(kind === 'stack' ? [{ values: sommes }] : b.series, true, b.y);
      const cols = Array.from({ length: n }, (_, i) => {
        const barres = b.series.map((s, k) => `<i${cSerie(s, k)} style="height:${(((s.values[i] || 0) - lo) / (hi - lo) * 100).toFixed(1)}%" title="${h(s.label)} : ${h(dit(s.values[i] || 0))}"></i>`).join('');
        return `<div class="k-bar${b.mark === i ? ' on' : ''}"><div class="k-bar-in${kind === 'stack' ? ' stack' : ''}">${barres}</div><span>${h(labels[i] == null ? '' : labels[i])}</span></div>`;
      }).join('');
      return `<div class="k-chart ${kind}"${b.height ? ` data-h="${h(b.height)}"` : ''}>${tete}<div class="k-plot"><div class="k-yaxis"><span>${h(dit(hi))}</span><span>${h(dit((hi + lo) / 2))}</span><span>${h(dit(lo))}</span></div>
        <div class="k-bars" style="--n:${n}">${cols}</div></div></div>`;
    }
    const [lo, hi] = bornes(b.series, b.zero, b.y);
    const traits = b.series.map((s, i) => {
      const d = chemin(s.values, lo, hi);
      return `<g${cSerie(s, i)}>${kind === 'area' && !s.dash ? `<path class="aire" d="${d} L100 100 L0 100 Z"/>` : ''}<path class="trait${s.dash ? ' tirets' : ''}" d="${d}"/></g>`;
    }).join('');
    const pas = Math.max(1, Math.ceil(labels.length / 8));
    return `<div class="k-chart ${kind}"${b.height ? ` data-h="${h(b.height)}"` : ''}>${tete}<div class="k-plot"><div class="k-yaxis"><span>${h(dit(hi))}</span><span>${h(dit((hi + lo) / 2))}</span><span>${h(dit(lo))}</span></div>
      <div class="k-lines"><div class="k-lines-in"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${traits}</svg></div>
        <div class="k-xaxis">${labels.map((l, i) => i % pas === 0 || i === labels.length - 1 ? `<span>${h(l)}</span>` : '').join('')}</div></div></div></div>`;
  }
  function anneau(ratio, dedans, cls, o) {
    const r = Math.max(0, Math.min(1, ratio));
    return `<span class="k-ring${cls ? ' ' + cls : ''}"${teinte(o)}><svg viewBox="0 0 42 42" aria-hidden="true"><circle class="fond" r="17" cx="21" cy="21"/><circle class="part" r="17" cx="21" cy="21" pathLength="100" stroke-dasharray="${(r * 100).toFixed(1)} 100"/></svg><span>${dedans}</span></span>`;
  }

  /* ── Les formulaires : les champs d'une action déclarée au manifeste ── */
  function champ(f, initial, enLigne) {
    const v = initial && initial[f.key] != null ? initial[f.key] : (f.default != null ? f.default : '');
    const nom = `name="${h(f.key)}"${f.required ? ' required' : ''}`;
    const aide = f.description ? `<small>${h(f.description)}</small>` : '';
    const choix = (f.choices || []).map((c) => Array.isArray(c) ? c : [c, c]);
    let ctl;
    if (f.type === 'bool') return `<label class="k-field bool"><span class="k-switch"><input type="checkbox" ${nom}${v ? ' checked' : ''}><i></i></span><span>${h(f.label)}</span>${aide}</label>`;
    if (f.type === 'select' && choix.length <= 4) ctl = `<div class="k-seg" role="radiogroup">${choix.map(([val, lab]) => `<label><input type="radio" name="${h(f.key)}" value="${h(val)}"${String(v) === String(val) ? ' checked' : ''}><span>${h(lab)}</span></label>`).join('')}</div>`;
    else if (f.type === 'select') ctl = `<select ${nom}>${f.required ? '' : '<option value=""></option>'}${choix.map(([val, lab]) => `<option value="${h(val)}"${String(v) === String(val) ? ' selected' : ''}>${h(lab)}</option>`).join('')}</select>`;
    else if (f.type === 'textarea' || f.type === 'lines') ctl = `<textarea ${nom} rows="${f.type === 'lines' ? 4 : 3}" placeholder="${h(f.placeholder || (f.type === 'lines' ? 'Une ligne par élément' : ''))}">${h(Array.isArray(v) ? v.join('\n') : v)}</textarea>`;
    else {
      const type = { int: 'number', number: 'number', email: 'email', url: 'url', date: 'date', time: 'time' }[f.type] || 'text';
      const bornesAttr = `${f.min != null ? ` min="${h(f.min)}"` : ''}${f.max != null ? ` max="${h(f.max)}"` : ''}${f.type === 'number' ? ' step="any"' : ''}${f.max_length ? ` maxlength="${h(f.max_length)}"` : ''}`;
      const input = `<input type="${type}" ${nom} value="${h(v)}" placeholder="${h(f.placeholder || (enLigne ? f.label : ''))}"${bornesAttr}>`;
      ctl = f.unit ? `<span class="k-unit">${input}<span>${h(f.unit)}</span></span>` : input;
    }
    return `<label class="k-field${f.wide ? ' wide' : ''}"><span>${h(f.label)}${f.required ? '<em> *</em>' : ''}</span>${ctl}${aide}</label>`;
  }
  function formulaire(cle, def, initial, o) {
    const opts = o || {};
    let groupe = '';
    const fields = (def.fields || []).map((f) => {
      const tete = f.group && f.group !== groupe ? `<b class="k-fgroup">${h(f.group)}</b>` : '';
      if (f.group) groupe = f.group;
      return tete + champ(f, initial, opts.layout === 'inline');
    }).join('');
    const confirmer = def.confirm ? `<label class="k-field bool confirm"><input type="checkbox" required><span>${h(def.confirm)}</span></label>` : '';
    return `<form class="k-form${opts.layout ? ' ' + opts.layout : ''}" data-k-submit="${h(cle)}" data-k-args="${J(opts.args || {})}" novalidate>
      ${opts.title ? `<b class="k-form-title">${h(opts.title)}</b>` : ''}<div class="k-fields">${fields}</div>${confirmer}
      <div class="k-form-foot">${opts.annuler ? '<button type="button" class="k-btn plain" data-k-fermer>Annuler</button>' : ''}<button type="submit" class="k-btn ${def.danger ? 'danger fill' : 'primary'}">${def.icon ? ico(def.icon) : ''}<span>${h(opts.submit || def.submit || def.label)}</span></button></div></form>`;
  }

  /* ── Les blocs ── */
  const B = {};
  const blocs = (items, ctx) => (items || []).map((b) => bloc(b, ctx)).join('');
  function bloc(b, ctx) {
    const f = B[b.type] || (ctx.extra && ctx.extra[b.type]);
    if (!f) return `<div class="k-note" data-t="muted">${ico('puzzle')}<div><b class="k-note-t">Bloc « ${h(b.type)} »</b><p>Cette version du client ne sait pas encore le montrer : mets-la à jour.</p></div></div>`;
    const html = f(b, ctx);
    return b.span ? `<div class="k-span" style="--span:${Math.max(1, Math.min(4, b.span))}">${html}</div>` : html;
  }

  B.hero = (b, ctx) => {
    const style = b.style || 'band';
    const faits = (b.stats || []).map((s) => `<div><b>${h(s.value)}</b><span>${h(s.label)}</span></div>`).join('');
    const p = b.progress;
    const cote = p ? anneau(p.value / (p.max || 1), `<b>${h(p.text || Math.round(p.value / (p.max || 1) * 100) + ' %')}</b>${p.label ? `<small>${h(p.label)}</small>` : ''}`, 'xl') : '';
    return `<section class="k-hero ${style}"${teinte(b)}${style === 'cover' && b.image ? ` style="--img:url('${h(b.image)}')"` : ''}>
      <div class="k-hero-main">${b.icon ? tuile(b.icon, null, 'xl solid') : ''}<div class="k-hero-txt">${b.kicker ? `<small class="k-kicker">${h(b.kicker)}</small>` : ''}
        <h2>${h(b.title)}</h2>${b.text ? `<p>${h(b.text)}</p>` : ''}${b.actions ? `<div class="k-hero-actions">${boutons(b.actions, ctx)}</div>` : ''}</div></div>
      ${faits ? `<div class="k-hero-stats">${faits}</div>` : ''}${cote ? `<div class="k-hero-side">${cote}</div>` : ''}</section>`;
  };

  B.section = (b, ctx) => {
    const tete = `${b.icon ? tuile(b.icon, b, 'sm') : ''}<div class="k-sec-t"><h3>${h(b.title)}${b.count != null ? `<span class="k-cnt">${h(b.count)}</span>` : ''}</h3>${b.description ? `<p>${h(b.description)}</p>` : ''}</div>`;
    if (b.collapsible) return `<details class="k-section fold"${b.open === false ? '' : ' open'}><summary class="k-sec-head">${tete}<span class="k-sec-actions">${boutons(b.actions, ctx, 'sm')}${ico('chev-down', 'pli')}</span></summary><div class="k-stack">${blocs(b.items, ctx)}</div></details>`;
    return `<section class="k-section"><header class="k-sec-head">${tete}<span class="k-sec-actions">${boutons(b.actions, ctx, 'sm')}</span></header><div class="k-stack">${blocs(b.items, ctx)}</div></section>`;
  };

  B.grid = (b, ctx) => `<div class="k-grid"${b.columns ? ` data-cols="${Math.max(1, Math.min(4, b.columns))}"` : ` data-min="${h(b.min || 'md')}"`}>${blocs(b.items, ctx)}</div>`;

  B.split = (b, ctx) => `<div class="k-split${b.side_first ? ' first' : ''}" data-side="${h(b.side_width || 'md')}"><div class="k-stack">${blocs(b.main, ctx)}</div><aside class="k-stack">${blocs(b.side, ctx)}</aside></div>`;

  B.tabs = (b, ctx) => {
    const actif = b.active || (b.items[0] && b.items[0].key);
    return `<div class="k-tabs ${b.style || 'line'}"><div class="k-tabs-nav" role="tablist">${b.items.map((t) => `<button type="button" role="tab" data-k-tab="${h(t.key)}" aria-selected="${t.key === actif}">${t.icon ? ico(t.icon, 'sm') : ''}${h(t.label)}${t.count != null ? `<span class="k-cnt">${h(t.count)}</span>` : ''}</button>`).join('')}</div>
      ${b.items.map((t) => `<div class="k-tab k-stack" role="tabpanel" data-k-panel="${h(t.key)}"${t.key === actif ? '' : ' hidden'}>${blocs(t.items, ctx)}</div>`).join('')}</div>`;
  };

  B.card = (b, ctx) => {
    const tete = b.title || b.icon ? `<header class="k-card-head">${b.icon ? tuile(b.icon, null, 'sm') : ''}<div><b>${h(b.title || '')}</b>${b.subtitle ? `<small>${h(b.subtitle)}</small>` : ''}</div>${pastille(b.badge)}</header>` : '';
    const dedans = `${b.image ? `<div class="k-cover" style="background-image:url('${h(b.image)}')"></div>` : ''}${tete}${b.items && b.items.length ? `<div class="k-card-body k-stack">${blocs(b.items, ctx)}</div>` : ''}`;
    const pied = boutons(b.actions, ctx, 'sm');
    const cls = `k-card ${b.style || 'outline'}${b.href ? ' lien' : ''}`;
    const corps = b.href ? lien(b.href, dedans, 'k-card-in') : `<div class="k-card-in">${dedans}</div>`;
    return `<article class="${cls}"${teinte(b)}>${corps}${pied ? `<footer class="k-card-foot">${pied}</footer>` : ''}</article>`;
  };

  B.divider = (b) => b.label ? `<div class="k-divider"><span>${h(b.label)}</span></div>` : '<hr class="k-divider">';

  B.text = (b) => {
    const s = b.style || 'body';
    if (s === 'title') return `<h3 class="k-text title">${b.icon ? ico(b.icon) : ''}${h(b.text)}</h3>`;
    return `<div class="k-text ${s}">${md(b.text)}</div>`;
  };

  const ICONE_TON = { ok: 'check-circle', warn: 'alert', danger: 'alert', info: 'info', accent: 'sparkle', muted: 'info' };
  B.note = (b, ctx) => `<div class="k-note" data-t="${TONS.includes(b.tone) ? b.tone : 'info'}">${ico(b.icon || ICONE_TON[b.tone] || 'info')}<div>${b.title ? `<b class="k-note-t">${h(b.title)}</b>` : ''}${md(b.text)}</div>${b.actions ? `<div class="k-note-actions">${boutons(b.actions, ctx, 'sm')}</div>` : ''}</div>`;

  B.stats = (b) => `<div class="k-stats${b.style === 'inline' ? ' inline' : ''}"${b.columns ? ` data-cols="${Math.max(1, Math.min(6, b.columns))}"` : ''}>${b.items.map((s) => {
    const d = s.delta;
    const delta = d ? `<span class="k-delta" data-t="${d.tone || (d.dir === 'up' ? 'ok' : d.dir === 'down' ? 'danger' : 'muted')}">${ico(d.dir === 'up' ? 'trend-up' : d.dir === 'down' ? 'trend-down' : 'minus', 'xs')}${h(d.text)}</span>` : '';
    const dedans = `<div class="k-stat-top">${s.icon ? tuile(s.icon, null, 'sm') : ''}<span>${h(s.label)}</span></div>
      <div class="k-stat-val"><b>${typeof s.value === 'number' ? nombre(s.value) : h(s.value)}</b>${s.unit ? `<small>${h(s.unit)}</small>` : ''}${delta}</div>
      ${s.sub ? `<p>${h(s.sub)}</p>` : ''}${s.progress != null ? `<span class="k-meter wide"><i><b style="width:${(Math.max(0, Math.min(1, s.progress)) * 100).toFixed(1)}%"></b></i></span>` : ''}${s.spark ? trace(s.spark) : ''}`;
    return lien(s.href, dedans, `k-stat${s.href ? ' lien' : ''}${s.spark ? ' avec-trace' : ''}`, teinte(s));
  }).join('')}</div>`;

  B.facts = (b) => `<div class="k-facts-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ''}<dl class="k-facts" data-cols="${Math.max(1, Math.min(3, b.columns || 1))}">${b.items.map((f) => `<div><dt>${f.icon ? ico(f.icon, 'sm') : ''}${h(f.label)}</dt><dd>${valeur(f.value)}${f.hint ? `<small>${h(f.hint)}</small>` : ''}</dd></div>`).join('')}</dl></div>`;

  /* En tête d'une ligne : une case à cocher (une action), une icône, un émoji, une image, un avatar, un rang. */
  function tete(it, ctx) {
    const l = it.lead;
    if (it.check) {
      const off = ctx.peutAgir ? '' : ' disabled';
      return `<label class="k-check"><input type="checkbox"${it.check.on ? ' checked' : ''}${off} data-k-check="${h(it.check.action)}" data-k-args="${J(it.check.args || {})}"><i>${ico('check', 'xs')}</i></label>`;
    }
    if (!l) return '';
    if (l.image) return `<span class="k-thumb" style="background-image:url('${h(l.image)}')"></span>`;
    if (l.emoji) return `<span class="k-emoji">${h(l.emoji)}</span>`;
    if (l.avatar) return avatar(l.avatar);
    if (l.number != null) return `<span class="k-rank"${teinte(l)}>${h(l.number)}</span>`;
    if (l.value != null) return `<span class="k-score"${teinte(l)}><b>${h(l.value)}</b>${l.label ? `<small>${h(l.label)}</small>` : ''}</span>`;
    return l.icon ? tuile(l.icon, l) : '';
  }
  function ligne(it, ctx, style) {
    const cartes = style === 'cards', fil = style === 'feed';
    const pastilles = (it.badges || []).map(pastille).join('');
    const main = `<div class="k-row-main"><div class="k-row-t"><b>${h(it.title)}</b>${fil ? '' : pastilles}</div>
      ${it.subtitle ? `<div class="k-row-s">${h(it.subtitle)}</div>` : ''}${it.text ? `<p>${h(it.text)}</p>` : ''}${fil && pastilles ? `<div class="k-row-b">${pastilles}</div>` : ''}${it.meter && cartes ? jauge(it.meter) : ''}</div>`;
    const cote = `${it.meter && !cartes ? jauge(it.meter) : ''}${it.meta ? `<span class="k-row-meta">${h(it.meta)}</span>` : ''}`;
    const gestes = gestesDeLigne(it.actions, ctx);
    const cls = `k-row${it.check && it.check.on ? ' fait' : ''}${it.href ? ' lien' : ''}${it.tone ? ' tinte' : ''}`;
    if (cartes) {
      const img = it.lead && it.lead.image ? `<div class="k-cover" style="background-image:url('${h(it.lead.image)}')"></div>` : '';
      const dedans = `${img}<div class="k-rowc-body">${img ? '' : tete(it, ctx)}${main}</div>`;
      return `<li class="${cls}"${teinte(it)}>${it.href ? lien(it.href, dedans, 'k-row-in') : `<div class="k-row-in">${dedans}</div>`}${cote || gestes ? `<div class="k-rowc-foot">${cote}<span class="k-row-actions">${gestes}</span></div>` : ''}</li>`;
    }
    const dedans = `${it.check ? '' : tete(it, ctx)}${main}`;
    return `<li class="${cls}"${teinte(it)}>${it.check ? tete(it, ctx) : ''}${it.href ? lien(it.href, dedans, 'k-row-in') : `<div class="k-row-in">${dedans}</div>`}
      ${cote ? `<div class="k-row-side">${cote}</div>` : ''}${gestes ? `<div class="k-row-actions">${gestes}</div>` : ''}${it.href && !gestes ? ico('chev-right', 'k-chev') : ''}</li>`;
  }
  const pages = (p) => {
    if (!p || p.total <= p.per_page) return '';
    const n = Math.ceil(p.total / p.per_page), cle = p.param || 'page';
    const b = (page, dedans, off) => off ? `<span class="k-btn sm plain icon" aria-disabled="true">${dedans}</span>` : `<a class="k-btn sm plain icon" href="#" data-k-page="${h(cle)}" data-k-n="${page}">${dedans}</a>`;
    return `<div class="k-pager"><span>${(p.page - 1) * p.per_page + 1}–${Math.min(p.total, p.page * p.per_page)} sur ${nombre(p.total)}</span>${b(p.page - 1, ico('chev-left'), p.page <= 1)}<b>${p.page} / ${n}</b>${b(p.page + 1, ico('chev-right'), p.page >= n)}</div>`;
  };
  B.list = (b, ctx) => {
    const style = b.style || 'rows';
    const cartes = style === 'cards';
    if (!b.items.length) return B.empty({ title: b.empty || 'Rien ici pour le moment', icon: 'inbox', compact: true }, ctx);
    return `<div class="k-list-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ''}<ul class="k-list ${style}"${cartes ? ` data-min="${h(b.min || 'md')}"` : ''}>${b.items.map((it) => ligne(it, ctx, style)).join('')}</ul>${pages(b.pagination)}</div>`;
  };

  B.table = (b, ctx) => {
    const cols = b.columns.map((c) => typeof c === 'string' ? { key: c, label: c } : c);
    if (!b.rows.length) return B.empty({ title: b.empty || 'Aucune ligne', icon: 'table', compact: true });
    if (ctx && ctx.compact && cols.length > 4) {
      // Sur un téléphone, plus de quatre colonnes ne tiennent pas : la première devient le titre, les autres des paires.
      return `<div class="k-table-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ''}<ul class="k-list rows k-fiches">${b.rows.map((r) => { const cells = Array.isArray(r) ? r : r.cells;
        const reste = cols.slice(1).map((c, i) => [c, cells[i + 1]]);
        const estPastille = ([, v]) => v && typeof v === 'object' && v.kind === 'badge';
        return `<li class="k-fiche${r.tone ? ' tinte' : ''}"${teinte(r)}><div class="k-fiche-t">${valeur(cells[0])}${reste.filter(estPastille).map(([, v]) => pastille(v)).join('')}</div>
          <dl>${reste.filter((x) => !estPastille(x)).map(([c, v]) => `<div><dt>${h(c.label)}</dt><dd>${valeur(v)}</dd></div>`).join('')}</dl></li>`; }).join('')}</ul>${pages(b.pagination)}</div>`;
    }
    return `<div class="k-table-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ''}<div class="k-table-scroll"><table class="k-table${b.dense ? ' dense' : ''}"><thead><tr>${cols.map((c) => `<th class="${c.align === 'num' ? 'num' : ''}">${h(c.label)}</th>`).join('')}</tr></thead>
      <tbody>${b.rows.map((r) => { const cells = Array.isArray(r) ? r : r.cells; return `<tr${teinte(r)}${r.tone ? ' class="tinte"' : ''}>${cells.map((c, i) => `<td class="${cols[i] && cols[i].align === 'num' ? 'num' : ''}">${valeur(c)}</td>`).join('')}</tr>`; }).join('')}</tbody></table></div>${pages(b.pagination)}</div>`;
  };

  B.timeline = (b) => !b.items.length ? B.empty({ title: b.empty || 'Rien encore', icon: 'clock', compact: true }) : `<div class="k-tl-wrap">${b.title ? `<b class="k-sub">${h(b.title)}</b>` : ''}<ol class="k-timeline">${b.items.map((e) => {
    const dedans = `<div class="k-tl-t"><b>${h(e.title)}</b><time>${h(quand(e.at))}</time></div>${e.text ? `<p>${h(e.text)}</p>` : ''}${e.meta ? `<small>${h(e.meta)}</small>` : ''}`;
    return `<li${teinte(e)}><span class="k-tl-dot">${e.icon ? ico(e.icon, 'xs') : ''}</span>${lien(e.href, dedans, 'k-tl-body')}</li>`;
  }).join('')}</ol></div>`;

  /* Une puce : un lien (un filtre vers le même écran), ou une action (ajouter d'un clic). */
  B.tags = (b, ctx) => `<div class="k-tags">${b.title ? `<span class="k-muted">${h(b.title)}</span>` : ''}${b.items.map((t) => {
    const dedans = `${t.icon ? ico(t.icon, 'xs') : ''}${h(t.text)}${t.count != null ? `<small>${h(t.count)}</small>` : ''}`, cls = `k-chip${t.on ? ' on' : ''}`;
    if (!t.action) return lien(t.href, dedans, cls, teinte(t));
    return ctx.peutAgir ? `<button type="button" class="${cls} geste"${teinte(t)} data-k-act="${h(t.action)}" data-k-args="${J(t.args || {})}">${dedans}</button>` : `<span class="${cls}"${teinte(t)}>${dedans}</span>`;
  }).join('')}</div>`;

  B.empty = (b, ctx) => `<div class="k-empty${b.compact ? ' compact' : ''}"><span class="k-empty-ico">${ico(b.icon || 'inbox')}</span><b>${h(b.title)}</b>${b.text ? `<p>${h(b.text)}</p>` : ''}${b.action && ctx ? bouton(b.action, ctx) : ''}</div>`;

  B.chart = (b) => courbe(b);

  B.progress = (b) => {
    const r = Math.max(0, Math.min(1, b.value / (b.max || 1)));
    const dit = b.text || `${Math.round(r * 100)} %`;
    if (b.style === 'ring') return `<div class="k-progress ring"${teinte(b)}>${anneau(r, `<b>${h(dit)}</b>`, 'lg')}<div>${b.label ? `<b>${h(b.label)}</b>` : ''}${b.hint ? `<p>${h(b.hint)}</p>` : ''}</div></div>`;
    if (b.style === 'steps') {
      const n = b.max || 1;
      return `<div class="k-progress steps"${teinte(b)}><div class="k-prog-t"><span>${h(b.label || '')}</span><b>${h(b.text || `${b.value} / ${n}`)}</b></div><div class="k-steps">${Array.from({ length: n }, (_, i) => `<i class="${i < b.value ? 'on' : ''}"></i>`).join('')}</div></div>`;
    }
    return `<div class="k-progress"${teinte(b)}><div class="k-prog-t"><span>${h(b.label || '')}</span><b>${h(dit)}</b></div><span class="k-meter wide big"><i><b style="width:${(r * 100).toFixed(1)}%"></b></i></span>${b.hint ? `<p>${h(b.hint)}</p>` : ''}</div>`;
  };

  B.calendar = (b) => {
    const [an, mois] = b.month.split('-').map(Number);
    const premier = (new Date(an, mois - 1, 1).getDay() + 6) % 7, jours = new Date(an, mois, 0).getDate();
    const nom = new Date(an, mois - 1, 1).toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' });
    const cases = Array.from({ length: premier }, () => '<span class="vide"></span>').concat(Array.from({ length: jours }, (_, i) => {
      const cle = `${b.month}-${String(i + 1).padStart(2, '0')}`, d = (b.days || {})[cle] || {};
      const dedans = `<b>${i + 1}</b>${d.label ? `<small>${h(d.label)}</small>` : ''}`;
      return lien(d.href, dedans, `k-day${d.level ? ' n' + Math.max(1, Math.min(4, d.level)) : ''}${cle === b.today ? ' auj' : ''}`, `${teinte(d)}${d.hint ? ` title="${h(d.hint)}"` : ''}`);
    })).join('');
    return `<div class="k-calendar"${teinte(b)}><div class="k-cal-head"><b>${h(b.title || nom.charAt(0).toUpperCase() + nom.slice(1))}</b>${b.legend ? `<span class="k-cal-leg"><span>${h(b.legend[0])}</span><i class="n1"></i><i class="n2"></i><i class="n3"></i><i class="n4"></i><span>${h(b.legend[1])}</span></span>` : ''}</div>
      <div class="k-cal-grid">${['L', 'M', 'M', 'J', 'V', 'S', 'D'].map((j) => `<em>${j}</em>`).join('')}${cases}</div></div>`;
  };

  B.image = (b) => {
    const img = `<span class="k-img" data-ratio="${h(b.ratio || 'wide')}" style="background-image:url('${h(b.src)}')${b.fit === 'contain' ? ';background-size:contain' : ''}" role="img" aria-label="${h(b.alt || '')}"></span>`;
    return `<figure class="k-image">${lien(b.href, img)}${b.caption ? `<figcaption>${h(b.caption)}</figcaption>` : ''}</figure>`;
  };

  B.gallery = (b) => `<div class="k-gallery" data-min="${h(b.min || 'md')}"${b.columns ? ` data-cols="${Math.max(1, Math.min(6, b.columns))}"` : ''}>${b.items.map((g) => lien(g.href,
    `<span class="k-img" data-ratio="${h(b.ratio || 'wide')}" style="background-image:url('${h(g.src)}')">${pastille(g.badge)}</span>${g.title ? `<b>${h(g.title)}</b>` : ''}${g.subtitle ? `<small>${h(g.subtitle)}</small>` : ''}`, `k-shot${g.href ? ' lien' : ''}`)).join('')}</div>`;

  B.buttons = (b, ctx) => { const html = boutons(b.items, ctx); return html ? `<div class="k-buttons ${b.align || 'start'}">${html}</div>` : ''; };

  B.form = (b, ctx) => {
    const def = (ctx.actions || {})[b.action];
    if (!def || !ctx.peutAgir) return '';
    return `<div class="k-form-box${b.layout === 'inline' ? ' inline' : ''}">${formulaire(b.action, def, b.initial, { layout: b.layout || 'stack', title: b.title, submit: b.submit, args: b.args })}</div>`;
  };

  /* ── L'écran entier, et la barre de filtres que donnent ses paramètres déclarés ── */
  function rendre(page, ctx) {
    return `<div class="k-page k-stack">${blocs(page.blocks, ctx)}</div>`;
  }
  function filtres(params, valeurs, opts) {
    if (!params || !params.length) return '';
    const v = valeurs || {};
    if (opts && opts.compact) {
      const lu = (p) => (v[p.key] != null ? v[p.key] : (p.default || ''));
      const texte = params.filter((p) => p.kind !== 'select' && p.kind !== 'bool' && p.kind !== 'int');
      const puces = params.filter((p) => !texte.includes(p)).map((p) => {
        const cur = lu(p), choix = (p.choices || []).map((c) => Array.isArray(c) ? c : [c, c]);
        if (p.kind === 'bool') return `<label class="k-fchip${cur ? ' on' : ''}"><input type="checkbox" name="${h(p.key)}"${cur ? ' checked' : ''}>${cur ? ico('check', 'xs') : ''}<span>${h(p.label)}</span></label>`;
        if (p.kind === 'int') return `<label class="k-fchip num${cur ? ' on' : ''}"><span>${h(p.label)}</span><input type="number" name="${h(p.key)}" value="${h(cur)}" inputmode="numeric"></label>`;
        const dit = (choix.find(([val]) => String(val) === String(cur)) || [])[1];
        return `<label class="k-fchip${cur ? ' on' : ''}"><span>${h(dit || p.label)}</span>${ico('chev-down', 'xs')}<select name="${h(p.key)}" aria-label="${h(p.label)}"><option value="">${h(p.all || 'Tout')}</option>${choix.map(([val, lab]) => `<option value="${h(val)}"${String(cur) === String(val) ? ' selected' : ''}>${h(lab)}</option>`).join('')}</select></label>`;
      }).join('');
      const actifs = params.filter((p) => lu(p) && lu(p) !== (p.default || '')).length;
      return `<form class="k-filters compact" data-k-filtres>${texte.map((p) => `<label class="k-search">${ico('search', 'sm')}<input type="search" name="${h(p.key)}" value="${h(lu(p))}" placeholder="${h(p.label)}"></label>`).join('')}
        ${puces ? `<div class="k-fchips">${actifs ? `<a class="k-fchip clear" href="#" data-k-go="${J({ params: {} })}">${ico('x', 'xs')}<span>Effacer${actifs > 1 ? ` (${actifs})` : ''}</span></a>` : ''}${puces}</div>` : ''}</form>`;
    }
    return `<form class="k-filters" data-k-filtres>${params.map((p) => {
      const cur = v[p.key] != null ? v[p.key] : (p.default || '');
      const choix = (p.choices || []).map((c) => Array.isArray(c) ? c : [c, c]);
      if (p.kind === 'select' && choix.length <= 5) return `<div class="k-seg" title="${h(p.label)}">${[['', p.all || 'Tout'], ...choix].map(([val, lab]) => `<label><input type="radio" name="${h(p.key)}" value="${h(val)}"${String(cur) === String(val) ? ' checked' : ''}><span>${h(lab)}</span></label>`).join('')}</div>`;
      if (p.kind === 'select') return `<label class="k-fsel"><span>${h(p.label)}</span><select name="${h(p.key)}"><option value="">${h(p.all || 'Tout')}</option>${choix.map(([val, lab]) => `<option value="${h(val)}"${String(cur) === String(val) ? ' selected' : ''}>${h(lab)}</option>`).join('')}</select></label>`;
      if (p.kind === 'bool') return `<label class="k-fbool"><span class="k-switch"><input type="checkbox" name="${h(p.key)}"${cur ? ' checked' : ''}><i></i></span><span>${h(p.label)}</span></label>`;
      if (p.kind === 'int') return `<label class="k-fnum"><span>${h(p.label)}</span><input type="number" name="${h(p.key)}" value="${h(cur)}" inputmode="numeric"></label>`;
      return `<label class="k-search">${ico('search', 'sm')}<input type="search" name="${h(p.key)}" value="${h(cur)}" placeholder="${h(p.label)}"></label>`;
    }).join('')}</form>`;
  }

  /* ── Les gestes ── */
  function brancher(root, g) {
    const lire = (el) => { try { return JSON.parse(el.getAttribute('data-k-args') || '{}'); } catch (e) { return {}; } };
    root.addEventListener('click', (e) => {
      const t = e.target.closest('[data-k-go], [data-k-act], [data-k-tab], [data-k-page], [data-k-fermer], [data-k-menu]');
      if (!t || !root.contains(t)) return;
      if (t.hasAttribute('data-k-menu')) {
        e.preventDefault(); e.stopPropagation();
        if (g.menu) g.menu(t, JSON.parse(t.getAttribute('data-k-menu')), (it) => { if (it.href) g.aller(it.href); else g.agir(it.action, it.args || {}, it.form, t); });
        return;
      }
      if (t.hasAttribute('data-k-tab')) {
        const box = t.closest('.k-tabs');
        box.querySelectorAll(':scope > .k-tabs-nav > [data-k-tab]').forEach((x) => x.setAttribute('aria-selected', String(x === t)));
        box.querySelectorAll(':scope > [data-k-panel]').forEach((p) => { p.hidden = p.getAttribute('data-k-panel') !== t.getAttribute('data-k-tab'); });
        return;
      }
      e.preventDefault();
      if (t.hasAttribute('data-k-fermer')) { if (g.fermer) g.fermer(); return; }
      if (t.hasAttribute('data-k-go')) { g.aller(JSON.parse(t.getAttribute('data-k-go'))); return; }
      if (t.hasAttribute('data-k-page')) { g.aller({ params: { [t.getAttribute('data-k-page')]: +t.getAttribute('data-k-n') }, garde: true }); return; }
      g.agir(t.getAttribute('data-k-act'), lire(t), t.hasAttribute('data-k-form'), t);
    });
    root.addEventListener('change', (e) => {
      const c = e.target.closest('[data-k-check]');
      if (c) { c.closest('.k-row').classList.toggle('fait', c.checked); g.cocher(c.getAttribute('data-k-check'), lire(c), c.checked, c); return; }
      const f = e.target.closest('[data-k-filtres]');
      if (f && g.filtrer) g.filtrer(Object.fromEntries(new FormData(f)));
    });
    root.addEventListener('submit', (e) => {
      const f = e.target.closest('[data-k-submit]');
      if (f) {
        e.preventDefault();
        const manque = [...f.querySelectorAll('[required]')].find((x) => x.type === 'checkbox' ? !x.checked : !String(x.value).trim());
        if (manque) { manque.focus(); manque.closest('.k-field').classList.add('erreur'); return; }
        g.envoyer(f.getAttribute('data-k-submit'), { ...lire(f), ...Object.fromEntries(new FormData(f)) }, f);
        return;
      }
      if (e.target.closest('[data-k-filtres]')) e.preventDefault();
    });
  }

  const MikaKit = { h, ico, md, rendre, bloc, blocs, filtres, formulaire, bouton, boutons, entrees, brancher, tuile, avatar, pastille, COULEURS, TONS,
    /* L'instant de la maquette : le samedi 28 novembre 2026, 10:24. */
    maintenant: new Date(2026, 10, 28, 10, 24).getTime() };
  window.MikaKit = MikaKit;
})();
