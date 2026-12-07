/**
 * Le corps dans le temps — jumeau de `AvatarAnimator.kt` (Android) : un mouvement en cours (une attente qui boucle,
 * un geste) et, pendant un changement, le précédent qui s'efface. Le fondu est une interpolation os par os des deux
 * poses : une attente qui passe à une autre glisse, un geste démarre d'où le corps était. Deux règles tiennent le
 * corps sans à-coup :
 *  - un changement qui tombe pendant un fondu part de la pose affichée, figée, et non du seul clip qui arrivait :
 *    sinon le corps saute d'un coup de ce mélange au clip seul ;
 *  - un fondu s'allonge quand le chemin à faire est long : un geste qui lève le bras de 90° en 0,2 s claque.
 * Pur.
 */
import { MotionClip, Pose } from "./motionClip";

/** La vitesse de pointe qu'un fondu s'autorise sur un os du buste ou des bras (rad/s) : au-delà, il s'allonge. */
export const FADE_MAX_SPEED = 6;
/** Jusqu'où un fondu s'allonge pour s'y tenir (s) ; un fondu demandé plus long le reste. */
export const FADE_MAX_SECONDS = 0.9;
/** La pente de pointe de la courbe douce du fondu : une fois et demie sa pente moyenne. */
const SMOOTHSTEP_PEAK = 1.5;
/** Les doigts ne comptent pas : ils se plient vite, et un poing qui s'ouvre n'a pas à ralentir le bras. */
const FINGER = /Thumb|Index|Middle|Ring|Little/;

export class Animator {
  readonly pose = new Pose();
  private readonly fromPose = new Pose();
  /** La pose affichée quand un changement a interrompu un fondu : le nouveau fondu part d'elle. */
  private readonly heldPose = new Pose();
  private holding = false;
  /** La première pose du clip qui arrive, pour mesurer le chemin du fondu. */
  private readonly targetPose = new Pose();
  private readonly limbs: readonly number[] = this.pose.bones.flatMap((b, i) => (FINGER.test(b) ? [] : [i]));

  private current: MotionClip | null = null;
  private currentTime = 0;
  private currentLoop = true;
  private previous: MotionClip | null = null;
  private previousTime = 0;
  private previousLoop = true;
  private previousScale = 1;
  private fade = 1;
  private fadeDuration = 0.5;

  /** La vitesse de lecture du clip en cours (l'humeur la règle, ± le tirage de chaque choix). */
  timeScale = 1;

  get clip(): MotionClip | null {
    return this.current;
  }

  get time(): number {
    return this.currentTime;
  }

  get duration(): number {
    return this.current?.duration ?? 0;
  }

  /** Le clip en cours est-il fini (un geste joué une fois) ? */
  get finished(): boolean {
    const c = this.current;
    return c ? !this.currentLoop && this.currentTime >= c.duration : true;
  }

  /** Le temps restant avant la fin du clip en cours, à la vitesse actuelle (l'infini s'il boucle). */
  get remaining(): number {
    const c = this.current;
    if (!c) return 0;
    return this.currentLoop ? Infinity : (c.duration - this.currentTime) / Math.max(1e-4, this.timeScale);
  }

  /**
   * Joue `clip` depuis `at`, en fondant depuis la pose actuelle sur `fadeSeconds` au moins : plus, si le chemin d'un
   * os jusqu'au clip est trop long pour être fait sans dépasser `FADE_MAX_SPEED`.
   */
  play(clip: MotionClip, fadeSeconds = 0.5, at = 0, loop: boolean = clip.loop, timeScale = 1): void {
    if (this.current && fadeSeconds > 0) {
      if (this.fade < 1 && (this.previous || this.holding)) {
        // un fondu en cours : ce qui est affiché est un mélange, qu'aucun clip seul ne redonne
        this.heldPose.copyFrom(this.pose);
        this.holding = true;
        this.previous = null;
      } else {
        this.holding = false;
        this.previous = this.current;
        this.previousTime = this.currentTime;
        this.previousLoop = this.currentLoop;
        this.previousScale = this.timeScale;
      }
      this.fade = 0;
      this.fadeDuration = this.fadeFor(clip, at, loop, fadeSeconds);
    } else {
      this.previous = null;
      this.holding = false;
      this.fade = 1;
    }
    this.current = clip;
    this.currentTime = at;
    this.currentLoop = loop;
    this.timeScale = timeScale;
  }

  /** La durée du fondu vers `clip` : celle demandée, allongée tant que le plus long chemin d'un os l'exige. */
  private fadeFor(clip: MotionClip, at: number, loop: boolean, fadeSeconds: number): number {
    // un os que le clip n'écrit pas reste où il est : il n'a pas de chemin à faire
    this.targetPose.copyFrom(this.pose);
    clip.sample(at, this.targetPose, loop);
    let widest = 0;
    for (const i of this.limbs) widest = Math.max(widest, this.pose.rotations[i].angleTo(this.targetPose.rotations[i]));
    const needed = (SMOOTHSTEP_PEAK * widest) / FADE_MAX_SPEED;
    return Math.max(fadeSeconds, Math.min(FADE_MAX_SECONDS, needed));
  }

  /** Avance de `dt` secondes et calcule `pose`. */
  update(dt: number): Pose {
    const c = this.current;
    if (!c) return this.pose;
    this.currentTime += dt * this.timeScale;
    c.sample(this.currentTime, this.pose, this.currentLoop);
    const p = this.previous;
    if ((p || this.holding) && this.fade < 1) {
      if (p) {
        this.previousTime += dt * this.previousScale;
        p.sample(this.previousTime, this.fromPose, this.previousLoop);
      } else {
        this.fromPose.copyFrom(this.heldPose);
      }
      this.fade = Math.min(1, this.fade + dt / this.fadeDuration);
      // de l'ancienne pose vers la nouvelle, avec une courbe douce
      const t = this.fade * this.fade * (3 - 2 * this.fade);
      this.fromPose.blendTowards(this.pose, t);
      this.pose.copyFrom(this.fromPose);
      if (this.fade >= 1) {
        this.previous = null;
        this.holding = false;
      }
    }
    return this.pose;
  }
}
