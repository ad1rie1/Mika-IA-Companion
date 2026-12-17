/**
 * Mika en VRM dans son coin, au cadrage de la maquette (`frontend/Web/maquette/mika-vrm.js`) : son visage seul dans
 * le rond de la pastille, son buste dans la colonne du chat. Le modèle est dans `frontend/Assets/models/`, servi sous
 * `/ext/models/` (ADR 0252) : le sien s'il est là (`default.vrm`, non versionné), sinon le modèle libre du dépôt
 * (`mika-libre.vrm`) ; `VITE_MIKA_VRM_URL` les remplace.
 *
 * Ce qu'elle vit, ce qu'elle ressent et ce qu'elle fait se décident dans `avatar/director.ts` (pur, le jumeau du
 * client Android, ADR 0338) ; ce module charge le modèle et ses mouvements, puis pose à chaque image ce que le
 * metteur en scène rend : le corps (les mouvements de l'atelier, `/ext/motions/`), le tour de tête vers la personne
 * (`avatar/attention.ts`, mesuré ici dans la tête du mouvement), le port de tête, le regard et les morphoses du visage.
 *
 * Chargé à part (import dynamique) : three et three-vrm ne retardent pas l'écran. Sans WebGL, ou sans le fichier,
 * le portrait reste ; sans les mouvements, le corps garde une attente procédurale.
 */
import { followActive, FREE_MODEL } from "../appearance/active";
import { renderAvatar } from "./avatarScene";
import type { AvatarDirector, Mood } from "./avatar/director";
export { MOTIONS_BASE, ANIMATIONS_MANIFEST } from "./avatarScene";
import type { MikaCorner } from "./corner";
import type { Mood as StateMood } from "./state";
import type { MikaStore } from "./store";

/** Où chercher sa VRM, dans l'ordre : la sienne, puis le modèle libre ; ou la seule adresse qu'on a donnée. */
export function vrmUrls(): string[] {
  const env = import.meta.env.VITE_MIKA_VRM_URL;
  return typeof env === "string" && env.trim() ? [env.trim()] : ["/ext/models/default.vrm", "/ext/models/mika-libre.vrm"];
}

function moodOf(mood: StateMood | null): Mood | null {
  return mood ? { emotion: mood.emotion, intensity: mood.intensity, blend: mood.blend } : null;
}

/**
 * Sa VRM dans son coin. `petted` apprend qu'une caresse vient de finir, et sa durée (s) : le chat le dit au serveur
 * (ADR 0369).
 */
export function startVrm(
  corner: MikaCorner,
  store: MikaStore,
  petted: (seconds: number) => void,
  urls: readonly string[] = vrmUrls(),
): void {
  renderAvatar(corner, {
    urls, free: FREE_MODEL, follow: followActive, petted,
    wire(d: AvatarDirector) {
      const watching = () => !document.hidden && !!(corner.canvas.offsetParent || corner.el.offsetParent);
      store.setVoiced(watching);
      const snap = store.current;
      d.setSleepPhase(snap.state.sleepPhase);
      d.setEnergy(snap.state.energy);
      d.feel(moodOf(snap.state.mood), false);
      const offState = store.subscribe((s) => {
        d.setSleepPhase(s.state.sleepPhase);
        d.setEnergy(s.state.energy);
        d.setReplyPending(s.typing);
      });
      const offCues = store.onCue((cue) => {
        const seen = watching();
        switch (cue.kind) {
          case "felt":
            // son visage suit toujours son humeur ; un geste, seulement sous tes yeux
            d.feel(moodOf(store.current.state.mood), cue.said && seen);
            return;
          case "say":
            if (seen) d.say(cue.text, cue.raw, cue.inner);
            return;
          case "read":
            if (seen) d.read(cue.chars);
            return;
          case "listen":
            if (seen) d.listen();
            return;
          case "greet":
            if (seen) d.greet(cue.greeting);
            return;
        }
      });
      // un salut fait avant que le modèle soit là, s'il est encore frais
      const g = store.greeting;
      if (g && performance.now() - g.at < 15_000 && watching()) d.greet(g.greeting);
      return () => { offState(); offCues(); };
    },
  });
}
