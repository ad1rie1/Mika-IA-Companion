/**
 * Mika en ce moment, partagée par la pastille du haut, sa colonne du chat, son coin et sa VRM : ce qu'on sait
 * d'elle (state.ts), si elle écrit, l'état de la connexion. La pastille et la VRM ne lisent qu'ici ; seules les
 * trames et le chat y écrivent.
 *
 * Et ce qui se passe sous ses yeux, en signaux (`MikaCue`) que son visage et son corps jouent : elle dit une bulle,
 * elle lit le message qu'on vient d'envoyer, son humeur vient de changer (en parlant, ou d'elle-même), la personne
 * écrit, elle la retrouve. Un signal n'est pas un état : il n'est pas gardé, sauf le dernier salut (`greeting`), que
 * la VRM, chargée plus tard, peut encore jouer.
 */
import type { Greeting } from "./greeting";
import { EMPTY_MIKA, withInnerState, withMood, type MikaState, type MoodFrame } from "./state";
import type { LinkState } from "./view";

export interface MikaSnapshot {
  state: MikaState;
  typing: boolean;
  link: LinkState;
}

export type MikaCue =
  /** Elle dit une bulle maintenant : `text` tel que la bulle le montre, `raw` avec ses jetons de voix (`[LAUGH]`). */
  | { kind: "say"; text: string; raw: string; inner: boolean }
  /** La personne vient d'envoyer un message de `chars` caractères : elle le lit, puis hoche la tête. */
  | { kind: "read"; chars: number }
  /** Son humeur vient d'arriver : `said`, avec ce qu'elle vient de dire (un geste est permis) ; sinon une dérive. */
  | { kind: "felt"; said: boolean }
  /** La personne écrit : elle la regarde. */
  | { kind: "listen" }
  /** Elle retrouve la personne : un coucou ou un hochement (`greeting.ts`). */
  | { kind: "greet"; greeting: Exclude<Greeting, "none"> };

type Listener = (snap: MikaSnapshot) => void;
type CueListener = (cue: MikaCue) => void;

export class MikaStore {
  private snap: MikaSnapshot = { state: EMPTY_MIKA, typing: false, link: "connecting" };
  private readonly listeners = new Set<Listener>();
  private readonly cueListeners = new Set<CueListener>();
  /** Le dernier salut et quand (ms, `performance.now()`), pour qui s'abonne après. */
  private lastGreeting: { greeting: Exclude<Greeting, "none">; at: number } | null = null;
  /** Sa VRM dit-elle ses bulles sous tes yeux ? (posé par `vrm.ts`) : le chat fait attendre la suivante. */
  private voicedBy: (() => boolean) | null = null;

  get current(): MikaSnapshot {
    return this.snap;
  }

  get greeting(): { greeting: Exclude<Greeting, "none">; at: number } | null {
    return this.lastGreeting;
  }

  get voiced(): boolean {
    return this.voicedBy?.() ?? false;
  }

  setVoiced(by: () => boolean): void {
    this.voicedBy = by;
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn);
    fn(this.snap);
    return () => this.listeners.delete(fn);
  }

  onCue(fn: CueListener): () => void {
    this.cueListeners.add(fn);
    return () => this.cueListeners.delete(fn);
  }

  innerState(raw: unknown): void {
    this.set({ state: withInnerState(this.snap.state, raw) });
  }

  /**
   * Son humeur : celle d'une `speech` (`said`, elle vient de le dire) ou d'un `emotion_update` (une dérive). Une
   * réplique redit son humeur même inchangée : elle peut porter un geste.
   */
  mood(frame: MoodFrame, said = false): void {
    const state = withMood(this.snap.state, frame);
    if (state === this.snap.state) return;
    const changed =
      state.mood?.emotion !== this.snap.state.mood?.emotion ||
      state.mood?.intensity !== this.snap.state.mood?.intensity ||
      JSON.stringify(state.mood?.blend) !== JSON.stringify(this.snap.state.mood?.blend);
    this.set({ state });
    if (said || changed) this.cue({ kind: "felt", said });
  }

  setTyping(typing: boolean): void {
    if (typing !== this.snap.typing) this.set({ typing });
  }

  setLink(link: LinkState): void {
    if (link !== this.snap.link) this.set({ link });
  }

  cue(cue: MikaCue): void {
    if (cue.kind === "greet") this.lastGreeting = { greeting: cue.greeting, at: performance.now() };
    for (const fn of this.cueListeners) fn(cue);
  }

  private set(change: Partial<MikaSnapshot>): void {
    this.snap = { ...this.snap, ...change };
    for (const fn of this.listeners) fn(this.snap);
  }
}
