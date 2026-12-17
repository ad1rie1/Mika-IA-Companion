import { getJson, MOI } from "../api/moi";
import { live } from "../live/live";
import type { ProfilMika } from "./profile";

export const FREE_MODEL = "/ext/models/mika-libre.vrm";

/** Évite de recharger un modèle pour chaque réglage du serveur ou pour un enregistrement de variante. */
export function followActive(apply: (p: ProfilMika | null) => void) {
  let generation = 0;
  let previous: string | undefined;
  async function refresh() {
    const current = ++generation;
    let profile: ProfilMika | null = null;
    try {
      const doc = await getJson<{ version: number; active: ProfilMika | null }>(MOI + "/apparence");
      if (doc.version !== 1) throw Error("Version de profil inconnue");
      profile = doc.active;
    } catch (error) {
      if (current !== generation || previous !== undefined) return;
      console.warn("Profil indisponible, utilisation du modèle configuré.", error);
    }
    if (current !== generation) return;
    const next = JSON.stringify(profile);
    if (next === previous) return;
    previous = next;
    apply(profile);
  }
  live.onChange("settings", refresh);
  live.onResync(refresh);
  void refresh();
}
