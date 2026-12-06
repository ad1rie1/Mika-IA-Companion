/**
 * La part de la tête dans un regard — jumeau de `HeadAttentionOverlay` (`BodyOverlays.kt`, Android). Pur.
 *
 * Pour une cible à quelques degrés, les yeux seuls bougent ; au-delà, la tête tourne vers elle et en couvre
 * l'essentiel, les yeux font le reste. `vrm.ts` mesure la personne dans la tête TELLE QUE LE MOUVEMENT L'A POSÉE
 * (avant cette couche), et celle-ci adoucit une part de cet angle : un mouvement qui baisse la tête (une attente
 * triste) la garde basse, mais le visage se relève vers qui elle regarde. Mesurer avant d'ajouter garde la boucle
 * ouverte : pas de rétroaction, pas de dérive.
 */

/** La part de l'angle restant que prend la tête (les yeux gardent le reste). */
export const HEAD_FOLLOW = 0.7;
/** En dessous, la tête ne se dérange pas : les petits écarts sont pour les yeux. */
export const HEAD_DEAD_ZONE = 0.06;
export const HEAD_MAX_YAW = 0.6;
export const HEAD_MAX_PITCH = 0.32;
/** La part d'un regard détourné (une pensée, une lecture) que suit la tête. */
export const HEAD_OFFSET_SHARE = 0.55;
/** Plus lente que les yeux, exprès (s). */
const HEAD_TAU = 0.28;
/** Le partage du tour entre la nuque et la tête. */
export const NECK_SHARE = 0.35;
/** Au-delà, la personne est derrière elle : pas de torsion. */
const HEAD_REACH_YAW = 1.35;
const HEAD_REACH_PITCH = 1.0;

export interface Angles {
  /** Lacet (rad), > 0 vers sa gauche. */
  yaw: number;
  /** Tangage (rad), > 0 vers le bas. */
  pitch: number;
}

export interface AttentionIntent {
  /** Combien elle regarde la personne (0…1). */
  contact: number;
  /** Où va son regard quand il quitte la personne (une pensée, une lecture), dans son repère. */
  offset: Angles;
}

/** La part d'un angle que suit la tête, passé la zone morte. */
export function follow(angle: number): number {
  const mag = Math.abs(angle);
  if (mag < HEAD_DEAD_ZONE) return 0;
  return Math.sign(angle) * (mag - HEAD_DEAD_ZONE) * HEAD_FOLLOW;
}

/** Une direction dans le repère de la tête (+Z devant, +Y en haut, +X à sa gauche) → ses angles. */
export function directionToAngles(x: number, y: number, z: number): Angles {
  const len = Math.hypot(x, y, z);
  if (len < 1e-9) return { yaw: 0, pitch: 0 };
  return { yaw: Math.atan2(x, z), pitch: -Math.asin(Math.min(1, Math.max(-1, y / len))) };
}

export class HeadAttention {
  private yaw = 0;
  private pitch = 0;

  /**
   * Le tour de tête de l'image : `viewer`, la personne mesurée dans la tête du mouvement (`null` : pas de mesure) ;
   * `intent`, `null` quand elle dort. Rend le tour à ajouter, à répartir entre la nuque et la tête (`NECK_SHARE`).
   */
  update(dt: number, viewer: Angles | null, intent: AttentionIntent | null): Angles {
    let ty = 0;
    let tp = 0;
    if (viewer && intent) {
      const reachable = Math.abs(viewer.yaw) <= HEAD_REACH_YAW && Math.abs(viewer.pitch) <= HEAD_REACH_PITCH;
      const contact = reachable ? intent.contact : 0;
      ty = contact * follow(viewer.yaw) + intent.offset.yaw * HEAD_OFFSET_SHARE;
      tp = contact * follow(viewer.pitch) + intent.offset.pitch * HEAD_OFFSET_SHARE;
      ty = Math.min(HEAD_MAX_YAW, Math.max(-HEAD_MAX_YAW, ty));
      tp = Math.min(HEAD_MAX_PITCH, Math.max(-HEAD_MAX_PITCH, tp));
    }
    const k = 1 - Math.exp(-dt / HEAD_TAU);
    this.yaw += (ty - this.yaw) * k;
    this.pitch += (tp - this.pitch) * k;
    return { yaw: this.yaw, pitch: this.pitch };
  }
}
