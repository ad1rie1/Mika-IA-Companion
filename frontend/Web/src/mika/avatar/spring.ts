/**
 * Un ressort amorti sur un axe — jumeau de `DampedSpring` (`BodyOverlays.kt`, Android). Un peu sous-amorti : une vraie
 * nuque dépasse d'un cheveu, puis se pose. Un temps fort de la parole lui donne une impulsion de vitesse, jamais un
 * saut de position : la tête part, culmine et revient sans à-coup. Euler semi-implicite en sous-pas de 1/120 s :
 * stable à toute durée d'image qu'on lui donne. Pur.
 */
const SUBSTEP = 1 / 120;

export class DampedSpring {
  x = 0;
  v = 0;

  constructor(
    private readonly omega: number,
    private readonly zeta: number,
  ) {}

  /** Avance de `dt` secondes vers `target`, et rend la position. */
  step(dt: number, target: number): number {
    if (!(dt > 0) || !Number.isFinite(dt)) return this.x;
    const n = Math.max(1, Math.ceil(dt / SUBSTEP));
    const h = dt / n;
    for (let i = 0; i < n; i++) {
      const a = -this.omega * this.omega * (this.x - target) - 2 * this.zeta * this.omega * this.v;
      this.v += a * h;
      this.x += this.v * h;
    }
    return this.x;
  }

  /** Une impulsion de vitesse dimensionnée pour que la réponse libre culmine à ≈ `peak`. */
  kick(peak: number): void {
    this.v += peak * this.omega * 1.7;
  }
}
