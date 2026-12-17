/**
 * Parures de l'atelier (parures.py), en millimètres autour de l'articulation de la tête.
 * Un maillage coloré par sommet, sans image ni import de la scène Unity.
 */
import { BufferGeometry, Color, Float32BufferAttribute, Vector3 } from "three";

const { sin, cos, PI } = Math, tau = 2 * PI;
const gold = 0xe3ac53, cream = 0xfff1cc, emerald = 0x11635e, cherry = 0xa12f3a;
const xAxis = new Vector3(1, 0, 0), yAxis = new Vector3(0, 1, 0), zAxis = new Vector3(0, 0, 1);
const xyz = (x: number, y: number, z: number) => new Vector3(x, y, z);
type Path = (t: number) => Vector3;

export function ornament(style: number, high: boolean): BufferGeometry {
  const vertices: number[] = [], colors: number[] = [], indices: number[] = [];
  const c = new Color();
  function surface(rows: number, cols: number, tint: number, point: (t: number, a: number) => Vector3, closed = true) {
    c.set(tint);
    const start = vertices.length / 3;
    for (let i = 0; i <= rows; i++) {
      for (let j = 0; j < cols; j++) {
        const p = point(i / rows, j / (closed ? cols : cols - 1));
        vertices.push(-p.x * 0.001, p.y * 0.001, p.z * 0.001);
        colors.push(c.r, c.g, c.b);
        if (i === rows || (!closed && j === cols - 1)) continue;
        const v = start + i * cols + j, next = start + i * cols + (j + 1) % cols;
        indices.push(v, v + cols, next, next, v + cols, next + cols);
      }
    }
  }

  function bead(center: Vector3, scale: number | Vector3, tint: number) {
    const radius = typeof scale === "number" ? xyz(scale, scale, scale) : scale;
    surface(7, 12, tint, (t, a) => xyz(sin(PI * t) * cos(tau * a), -cos(PI * t), sin(PI * t) * sin(tau * a))
      .multiply(radius).add(center));
  }

  function tube(path: Path, radius: number, tint: number, rows = 36) {
    const u = new Vector3(0, 0, 1);
    let at = -1, p: Vector3, v: Vector3;
    surface(rows, 7, tint, (t, a) => {
      if (at !== t) {
        at = t;
        p = path(t);
        const dir = path(Math.min(t + 0.001, 1)).sub(path(Math.max(t - 0.001, 0))).normalize();
        if (Math.abs(u.dot(dir)) > 0.999) u.copy(yAxis);
        u.projectOnPlane(dir).normalize();
        v = dir.cross(u);
      }
      return p.clone().addScaledVector(u, radius * cos(a * tau)).addScaledVector(v, radius * sin(a * tau));
    });
  }
  const wire = (p: Vector3, q: Vector3, r: number, tint = gold) => tube(t => p.clone().lerp(q, t), r, tint, 2);

  function flower(center: Vector3, size: number, tint: number, normal: Vector3, count = 5) {
    const x = yAxis.clone().cross(normal).normalize(), y = normal.clone().cross(x);
    for (let j = -2; j < count; j++) {
      const leaf = j < 0;
      const a = leaf ? (j === -2 ? 1.03 : -1.08) : j * tau / count + 0.032;
      const direction = x.clone().multiplyScalar(cos(a)).addScaledVector(y, sin(a));
      const side = normal.clone().cross(direction);
      surface(5, 6, leaf ? 0x608c58 : tint, (t, s) => {
        const r = (leaf ? 0.36 : count === 5 ? 0.49 : 0.24) * (0.018 + sin(PI * t) ** 0.68);
        return center.clone().addScaledVector(direction, size * t * (leaf ? 1.6 : 1))
          .addScaledVector(normal, size * (0.32 * t * t - 0.12 * t + 0.15 * r * sin(tau * s) - (leaf ? 0.3 : 0)))
          .addScaledVector(side, size * r * cos(tau * s));
      });
    }
    bead(center.clone().addScaledVector(normal, size * 0.13), size * 0.25, gold);
  }

  function ribbon(pivot: Vector3, size: number, tint: number, raised: boolean) {
    const place = (p: Vector3) => raised ?
      p.multiplyScalar(size).applyAxisAngle(xAxis, 61 * PI / 180).add(xyz(0, 203, -135))
      : p.multiplyScalar(size).add(pivot);
    for (const sign of [-1, 1]) {
      const panel = (t: number, w: number) => {
        const v = w * 2 - 1;
        return place(xyz(sign * (0.01 + 0.98 * t), 0.17 * t + 0.04 * sin(t * PI) + v * (0.09 + 0.38 * t),
          -(0.12 + 0.067 * cos(v * 5 + 0.6)) * sin(t * PI) - 0.08 * v * v));
      };
      surface(12, 13, tint, panel, false);
      for (const w of [0.105, 0.895]) tube(t => panel(t, w), 0.65, gold, 12);
      surface(13, 5, tint, (t, s) => {
        const v = 2 * s - 1;
        return place(xyz(sign * (0.32 * t + 0.14 * sin(t * PI) + v * 0.18), -0.16 - 1.1 * t + 0.11 * Math.abs(v) * t ** 7,
          -0.07 - 0.45 * t - 0.06 * sin(t * tau + v)));
      }, false);
    }
    bead(place(new Vector3()), xyz(0.21, 0.23, 0.18).multiplyScalar(size), tint);
    bead(place(xyz(0, 0, -0.18)), 0.11 * size, gold);
  }

  function hat(straw: boolean) {
    const pivot = straw ? 145 : 158;
    function tilt(point: Vector3) {
      point.y -= pivot;
      point.applyAxisAngle(xAxis, -0.105).applyAxisAngle(zAxis, straw ? 0.072 : -0.105);
      if (!straw) point.x += Math.max(0, point.y) * 0.22;
      point.y += pivot;
      return point;
    }
    function circle(radius: number, height: number, a: number) {
      const wave = straw ? 3 * (sin(3 * a + 0.4) + 0.47 * sin(2 * a + 1)) * (radius / 192) ** 3 : 0;
      return tilt(xyz(radius * cos(a), height + wave, radius * 1.075 * sin(a) - 3));
    }
    const brim = (radius: number, h: number, tint: number, width = 1.3) => tube(t => circle(radius, h, t * tau), width, tint, 72);
    function lathe(profile: number[][], tint: number) {
      surface(profile.length, 80, tint, (t, s) => {
        const [radius, height] = profile[Math.round(t * profile.length) % profile.length];
        return circle(radius, height, s * tau);
      });
    }
    if (!straw) {
      const navy = 0x29384f;
      lathe([[112,145],[118,145],[120,154],[135,163],[143,175],[142,187],[133,201],[109,217],[75,229],
        [46,235],[9,237],[0.5,237],[0.5,227],[58,224],[108,205],[113,167]], navy);
      brim(120, 154, 0xb79158);
      brim(118, 146, 0x19253b);
      brim(142, 189, 0x40516b);
      bead(tilt(xyz(0, 237, 0)), xyz(10, 5, 11), navy);
      wire(tilt(xyz(0, 238, 0)), tilt(xyz(3, 249, 0)), 3, navy);
      const moon = tilt(xyz(-64, 185, 137));
      tube(t => xyz(15 * cos(1.1 + t * 4.12), 15 * sin(1.1 + t * 4.12), 4 * cos(1.1 + t * 4.12)).add(moon), 2.8, gold);
      for (const [dx, dy] of [[3, 6], [15, -4]]) {
        const star = xyz(dx, dy, 3).add(moon);
        bead(star, xyz(1.5, 5, 1.5), cream);
        bead(star, xyz(5, 1.5, 1.5), cream);
      }
      for (const side of [-1, 1]) {
        const eye = (t: number) => xyz(side * (40 + 34 * cos(t * tau)), 56 + 29 * sin(t * tau), 105 - 8 * cos(t * tau));
        tube(eye, 1.54, 0x865328, 48);
        tube(t => eye(t / 2).add(xyz(0, 0.8, 0.8)), 1.05, 0x19253b);
        bead(eye(0), xyz(3.8, 2.35, 2.43), 0xffe8a3);
        wire(eye(0), xyz(side * 85, 57, 90), 1.56);
        wire(xyz(side * 85, 57, 90), xyz(side * 100, 47, -7), 1.56);
      }
      tube(t => xyz(14 * t - 7, 57 + 4 * cos((14 * t - 7) * 0.19), 105), 1.33, 0xa27644, 14);
      return;
    }
    lathe([[113,144],[135,144],[180,140],[204,136],[208,138],[208,141],[177,147],[128,151],[126,166],
      [120,220],[116,228],[106,233],[83,236],[0.1,236],[0.1,230],[109,224]], 0xdfb469);
    for (let k = 1; k < 10; k++) brim(125 + 8 * k, 152 - 0.976 * k, k % 2 ? 0xf2cf86 : 0xbc8947);
    for (let k = 0; k < 5; k++) brim(125 - 1.15 * k, 190 + 7 * k, 0xedc577);
    brim(207, 139, 0xbd874b, 3);
    lathe([[122,151],[129,151],[126,186],[119,185]], 0xae4438);
    brim(129, 153, cream);
    brim(126, 184, cream);
    for (let j = 0; j < 10; j++) {
      const a = 1.84 + j * 0.158, normal = xyz(cos(a), 0.06, sin(a)).normalize();
      const p = tilt(xyz(132 * cos(a), 169 + 6 * sin(1.7 * j), 142 * sin(a)));
      flower(p.addScaledVector(normal, 6), 12.5 + 3 * sin(j), [0xfff0ba, 0xfffbea, 0xff997a][j % 3], normal, 9);
    }
    ribbon(xyz(18, 166, -143), 68, 0xa84135, false);
    for (let j = 0; j < 5; j++) {
      const a = 0.78 + j * 0.076, normal = xyz(0.52, -0.16, 0.83).normalize();
      const q = tilt(xyz(194 * cos(a), 135 - 2 * sin(j), 207 * sin(a)));
      flower(q.addScaledVector(normal, 5), j % 2 ? 8 : 12, j % 2 ? 0xf69774 : 0xfff2c2, normal, 7);
    }
  }

  if (style === 0) {
    const normal = xyz(0.47, 0.05, 0.89).normalize();
    wire(xyz(77, 77, 80), xyz(119, 154, 29), 2);
    bead(xyz(118, 154, 29), 4.6, gold);
    flower(xyz(89, 116, 82), 24, cream, normal);
    flower(xyz(108, 100, 78), 16, 0xf69776, normal);
    flower(xyz(77, 95, 85), 11, 0xfff3d3, normal);
    for (let k = 0; k < 2; k++) {
      const top = xyz(103 + 10 * k, 99, 77), bottom = xyz(107 + 10 * k, 41 + 14 * k, 79);
      wire(top, bottom, 0.74);
      for (let j = 1; j <= 3; j++) bead(top.clone().lerp(bottom, j * 0.23), 2.02, cream);
      bead(bottom, xyz(4.1, 7.3, 4.1), 0x257d76);
    }
    ribbon(xyz(0, 84, -128), 72, emerald, high);
  } else if (style === 3) {
    ribbon(xyz(0, 72, -131), 65, cherry, high);
    for (const side of [-1, 1]) for (let j = 0; j < 2; j++) {
      const p = xyz(side * 92, 103 + 10 * j, 74 - 6 * j);
      wire(p, p.clone().add(xyz(side * 12, 6, -27)), 1.92);
    }
  } else {
    hat(style === 2);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(vertices, 3));
  geometry.setAttribute("color", new Float32BufferAttribute(colors, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}
