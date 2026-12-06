/**
 * Le corps dans le temps — jumeau de `AvatarAnimator.kt` (Android) : un mouvement en cours (une attente qui boucle,
 * un geste) et, pendant un changement, le précédent qui s'efface. Le fondu est une interpolation os par os des deux
 * poses : une attente qui passe à une autre glisse, un geste démarre d'où le corps était. Pur.
 */
import { MotionClip, Pose } from "./motionClip";

export class Animator {
  readonly pose = new Pose();
  private readonly fromPose = new Pose();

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

  /** Joue `clip` depuis `at`, en fondant depuis la pose actuelle sur `fadeSeconds`. */
  play(clip: MotionClip, fadeSeconds = 0.5, at = 0, loop: boolean = clip.loop, timeScale = 1): void {
    if (this.current && fadeSeconds > 0) {
      this.previous = this.current;
      this.previousTime = this.currentTime;
      this.previousLoop = this.currentLoop;
      this.previousScale = this.timeScale;
      this.fade = 0;
      this.fadeDuration = fadeSeconds;
    } else {
      this.previous = null;
      this.fade = 1;
    }
    this.current = clip;
    this.currentTime = at;
    this.currentLoop = loop;
    this.timeScale = timeScale;
  }

  /** Avance de `dt` secondes et calcule `pose`. */
  update(dt: number): Pose {
    const c = this.current;
    if (!c) return this.pose;
    this.currentTime += dt * this.timeScale;
    c.sample(this.currentTime, this.pose, this.currentLoop);
    const p = this.previous;
    if (p && this.fade < 1) {
      this.previousTime += dt * this.previousScale;
      p.sample(this.previousTime, this.fromPose, this.previousLoop);
      this.fade = Math.min(1, this.fade + dt / this.fadeDuration);
      // de l'ancienne pose vers la nouvelle, avec une courbe douce
      const t = this.fade * this.fade * (3 - 2 * this.fade);
      this.fromPose.blendTowards(this.pose, t);
      this.pose.copyFrom(this.fromPose);
      if (this.fade >= 1) this.previous = null;
    }
    return this.pose;
  }
}
