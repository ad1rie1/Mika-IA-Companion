import { buildControls, button } from "./controls";
import { importProfile, newProfile, type ProfilMika, type Wardrobe } from "./profile";
import { ACTIONS, makePreview, type Frame } from "./preview";

const studio = document.querySelector<HTMLElement>("#appearance-studio")!;
const q = <T extends HTMLElement = HTMLButtonElement>(id: string) => studio.querySelector<T>("#ap-" + id)!;

async function profiles(change?: Wardrobe): Promise<Wardrobe> {
  const request = await fetch(studio.dataset.api!, {
    method: change ? "POST" : "GET",
    headers: change ? { "Content-Type": "application/json", "X-CSRFToken": studio.dataset.csrf! } : {},
    body: change && JSON.stringify(change),
    cache: "no-store",
  });
  if (request.redirected || !request.headers.get("content-type")?.includes("application/json"))
    throw Error("Session expirée. Exporte ta variante avant de recharger la page.");
  const answer = await request.json();
  if (!request.ok) throw Error(answer.error || "Enregistrement impossible.");
  if (answer.version !== 1 || answer.slots?.length !== 4) throw Error("Format de sauvegarde incompatible.");
  return answer;
}

async function setup(saved: Wardrobe) {
  studio.innerHTML = `
    <div class="ap-bar">
      <div class="ap-label"><b>Atelier 3D</b><span id="ap-source"></span></div>
      <div class="ap-row">
        <button type="button" id="ap-undo" title="Annuler la dernière modification" aria-label="Annuler">↶</button>
        <button type="button" id="ap-redo" title="Rétablir la dernière modification" aria-label="Rétablir">↷</button>
        <button type="button" id="ap-cancel">Revenir au début</button>
        <button type="button" id="ap-apply" class="ap-primary">Appliquer au chat</button>
      </div>
    </div>
    <div id="ap-note" role="status" aria-live="polite"></div>
    <div class="ap-work">
      <section class="ap-scene" aria-label="Aperçu de Mika">
        <div class="ap-stage">
          <div class="ap-floor"></div>
          <canvas id="ap-canvas" tabindex="0" aria-label="Modèle 3D. Glisse pour tourner, molette pour zoomer. Flèches gauche et droite, plus et moins au clavier."></canvas>
          <div id="ap-frame" class="ap-overlay" role="group" aria-label="Cadrage"></div>
          <div class="ap-orbit ap-overlay">
            <button type="button" id="ap-left" aria-label="Tourner vers la gauche">↶</button>
            <button type="button" id="ap-front">Face</button>
            <button type="button" id="ap-side">Profil</button>
            <button type="button" id="ap-back">Dos</button>
            <button type="button" id="ap-right" aria-label="Tourner vers la droite">↷</button>
          </div>
          <div class="ap-zoom ap-overlay">
            <button type="button" id="ap-in" aria-label="Zoom avant">+</button>
            <button type="button" id="ap-out" aria-label="Zoom arrière">−</button>
          </div>
          <div id="ap-progress" role="status">Chargement du modèle…</div>
        </div>
        <div class="ap-player">
          <button type="button" id="ap-play" disabled>Pause</button>
          <select id="ap-motion" aria-label="Mouvement" disabled></select>
          <input type="range" min="0" max="1" value="0" id="ap-seek" aria-label="Image du mouvement" disabled>
          <button type="button" id="ap-compare" aria-pressed="false" title="Afficher la dernière apparence appliquée au modèle libre">Comparer</button>
        </div>
      </section>
      <section id="ap-controls" aria-label="Réglages de l’apparence"></section>
    </div>
    <div class="ap-footer">
      <div class="ap-saves">
        <b>Variantes</b><div id="ap-slots" role="group" aria-label="Emplacement"></div>
        <button type="button" id="ap-load">Charger</button>
        <button type="button" id="ap-save">Sauvegarder</button>
        <button type="button" id="ap-clear">Effacer</button>
      </div>
      <div class="ap-row">
        <input type="file" id="ap-file" hidden accept="application/json,.json">
        <button type="button" id="ap-import">Importer</button>
        <button type="button" id="ap-export">Exporter</button>
      </div>
    </div>
    <div class="ap-help"><span>Les variantes restent dans la console. Le profil actif s’affiche pour tous dans le chat Web et sur Android.
      L’import et l’export utilisent le profil JSON de Multiverse.</span>
      <button type="button" id="ap-disable">Reprendre le modèle habituel</button>
    </div>`;
  let preview: Awaited<ReturnType<typeof makePreview>> | undefined;
  let draft = structuredClone(saved.active ?? newProfile());
  let slot = 0, pending = false, compare = false;
  let frame: Frame = "Entier";
  const history: ProfilMika[] = [];
  const future: ProfilMika[] = [];
  let previous = structuredClone(draft);
  let holding = false;
  let stamp = JSON.stringify(draft);
  let clean = stamp;
  const message = (text: string, error = false) => {
    q("note").textContent = text;
    q("note").classList.toggle("ap-error", error);
  };
  const problem = (e: unknown) => message(e instanceof Error ? e.message : "Serveur indisponible.", true);
  function paint() {
    preview?.apply(compare ? saved.active ?? newProfile() : draft);
    q("compare").setAttribute("aria-pressed", String(compare));
    q("compare").textContent = compare ? "Voir l’essai" : "Comparer";
    q("source").textContent = compare ? (saved.active ? "Apparence appliquée" : "Modèle libre initial") :
      (stamp !== clean ? "Essai modifié" : saved.active && stamp === JSON.stringify(saved.active) ? "En ligne" : "Modèle libre");
    q("undo").disabled = !history.length;
    q("redo").disabled = !future.length;
    q("cancel").disabled = stamp === JSON.stringify(saved.active ?? newProfile());
    q("apply").disabled = pending || compare || !preview || (!!saved.active && stamp === JSON.stringify(saved.active));
    q("disable").disabled = pending || !saved.active;
    q("save").disabled = pending || compare;
    q("load").disabled = pending || !saved.slots[slot];
    q("clear").disabled = q("load").disabled;
    Array.from(q("slots").children).forEach((el, i) => {
      el.setAttribute("aria-pressed", String(i === slot));
      el.setAttribute("aria-label", "Emplacement " + (i + 1) + (saved.slots[i] ? " occupé" : " vide"));
      el.classList.toggle("ap-used", !!saved.slots[i]);
    });
  }
  function show(f: Frame) {
    frame = f;
    preview?.frame(f);
    Array.from(q("frame").children).forEach(b => b.setAttribute("aria-pressed", String(b.textContent === f)));
  }
  function changed(push = true) {
    const next = JSON.stringify(draft);
    if (push && next !== stamp) {
      // Un déplacement continu d'un curseur ne fait qu'une entrée dans l'historique.
      if (!holding) {
        history.push(previous);
        if (history.length > 50) history.shift();
        holding = document.activeElement instanceof HTMLInputElement && document.activeElement.type === "range";
      }
      future.length = 0;
    }
    stamp = next;
    previous = structuredClone(draft);
    compare = false;
    message("");
    paint();
  }
  q("controls").addEventListener("change", () => { holding = false; });
  q("controls").addEventListener("focusout", () => { holding = false; });
  const redraw = buildControls(q("controls"), () => draft, () => changed(), show);
  function replace(profile: ProfilMika, push = true) {
    draft = structuredClone(profile);
    changed(push);
    redraw();
  }
  q("undo").onclick = () => { if (history.length) { future.push(previous); replace(history.pop()!, false); } };
  q("redo").onclick = () => { if (future.length) { history.push(previous); replace(future.pop()!, false); } };
  q("cancel").onclick = () => replace(saved.active ?? newProfile());
  q("compare").onclick = () => { compare = !compare; paint(); };

  async function write(delta: Partial<Pick<Wardrobe, "slots" | "active">>, success: string) {
    if (pending) return;
    pending = true;
    paint();
    message("Enregistrement…");
    try {
      saved = await profiles({ ...saved, ...delta });
      if (delta.active) clean = JSON.stringify(delta.active);
      if (delta.active === null) clean = JSON.stringify(newProfile());
      message(success);
    } catch (e) { problem(e); }
    finally { pending = false; paint(); }
  }
  q("apply").onclick = () => void write({ active: structuredClone(draft) }, "Apparence appliquée au chat Web et à Android.");
  q("disable").onclick = () => {
    if (confirm("Rétablir le modèle habituel de chaque appareil pour tous les utilisateurs du chat ? Les variantes resteront disponibles."))
      void write({ active: null }, "Le chat reprend son modèle habituel. L’essai reste ouvert.");
  };
  for (let i = 0; i < 4; i++) {
    q("slots").append(button("0" + (i + 1), () => { slot = i; paint(); }));
  }
  const store = (value: ProfilMika | null) => {
    const n = slot + 1;
    if (saved.slots[slot] && !confirm((value ? "Remplacer" : "Effacer") + " la variante 0" + n + " ?")) return;
    const slots = [...saved.slots];
    slots[slot] = structuredClone(value);
    void write({ slots }, "Variante 0" + n + (value ? " sauvegardée." : " effacée."));
  };
  q("save").onclick = () => store(draft);
  q("clear").onclick = () => store(null);
  q("load").onclick = () => { const p = saved.slots[slot]; if (p) replace(p); };
  q("export").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(draft)], { type: "application/json" }));
    a.download = "Mika.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };
  const input = q<HTMLInputElement>("file");
  q("import").onclick = () => input.click();
  input.onchange = async () => {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    try {
      if (file.size > 128 * 1024) throw Error("Le profil dépasse 128 Kio.");
      replace(importProfile(JSON.parse((await file.text()).replace(/^\uFEFF/, ""))));
      message("Profil chargé dans l’aperçu.");
    } catch (err) {
      if (err instanceof SyntaxError) message("Fichier JSON illisible.", true);
      else problem(err);
    }
  };
  for (const f of ["Entier", "Visage", "Buste", "Jambes"] as const) {
    q("frame").append(button(f, () => show(f)));
  }
  q("in").onclick = () => preview?.magnify(1.15);
  q("out").onclick = () => preview?.magnify(1 / 1.15);
  q("left").onclick = () => preview?.rotate(-Math.PI / 4);
  q("right").onclick = () => preview?.rotate(Math.PI / 4);
  q("front").onclick = () => preview?.angle(0);
  q("side").onclick = () => preview?.angle(Math.PI / 2);
  q("back").onclick = () => preview?.angle(Math.PI);
  const play = q("play"), motion = q<HTMLSelectElement>("motion");
  for (const [id, label] of ACTIONS) motion.add(new Option(label, id));
  motion.onchange = () => { void preview?.animate(motion.value as (typeof ACTIONS)[number][0]); };
  const playLabel = () => { play.textContent = preview?.playing() ? "Pause" : "Animer"; };
  play.onclick = () => { preview?.play(); playLabel(); };
  paint();
  show(frame);
  try {
    const cursor = q<HTMLInputElement>("seek");
    preview = await makePreview(q<HTMLCanvasElement>("canvas"), cursor, text => message(text, !!text));
    paint();
    show(frame);
    play.disabled = motion.disabled = cursor.disabled = false;
    cursor.oninput = () => { preview?.seek(cursor.valueAsNumber); playLabel(); };
    playLabel();
    q("progress").hidden = true;
    window.addEventListener("pagehide", e => { if (!e.persisted) preview?.dispose(); });
  } catch (error) {
    console.error(error);
    q("progress").textContent = "Aperçu indisponible. Vérifie WebGL et la construction de l’atelier.";
  }
}

void profiles().then(setup).catch(e => {
  studio.textContent = e instanceof Error ? e.message : "Impossible d’ouvrir l’atelier.";
});
