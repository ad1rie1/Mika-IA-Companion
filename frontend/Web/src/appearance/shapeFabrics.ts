import { Color, type Material, type ShaderMaterial } from "three";
import type { Aspect } from "./profile";

/**
 * Pigments de Multiverse, en ordre de sauvegarde. Ces facteurs travaillent sur les
 * textures linéaires de Mika. Le panneau affiche, lui, les couleurs perçues en sRGB.
 */
const SKIN = [
  [1, 1, 1], [1, .84, .72], [.83, .61, .47], [.56, .34, .24], [.32, .16, .11], [.17, .08, .055],
];
const EYES = [
  [1.32, .54, .69], [1.65, .71, .18], [.29, 1.15, .55],
  [.32, .65, 1.8], [.91, .42, 1.65], [.62, .32, .18],
];
const KNIT = [
  [.50, .115, .105], [.98, .51, .29], [1, .89, .58], [.24, .60, .40],
  [.067, .28, .27], [.13, .32, .59], [.052, .10, .25], [.10, .08, .17],
  [.39, .25, .65], [.84, .35, .50], [.63, .67, .82], [.97, .97, .97],
];
const TIES = [[.08, .50, .46], [.74, .22, .13], [.96, .49, .31], [1.04, .78, .51]];
const SKIRTS = [[.038, .104, .099], [.044, .075, .142], [.69, .431, .21], [.052, .057, .089]];

// Les coordonnées du patron, avant la pose et le changement de silhouette, gardent les motifs fixés au tricot.
const PATTERN = `
varying vec3 mikaPoint;
uniform vec3 mikaTint;
uniform float mikaStyle;
float seam(float x, float r) {
  float aa = max(fwidth(x) * .63, .00031);
  return 1. - smoothstep(r - aa, r + aa, abs(x));
}
float spot(vec2 v, vec2 radius) {
  v /= radius;
  return exp(-dot(v, v));
}
vec3 pigment(vec3 sourceColor) {
  vec3 p = mikaPoint;
  float x = abs(p.x);
  float grey = dot(sourceColor, vec3(.43,.39,.18));
  vec3 sand = vec3(.94,.775,.49), ink = vec3(.029,.059,.108);
  vec3 col = sourceColor * mikaTint;
`;

const MOTIFS = {
  Face: `
    vec2 cheek = vec2(x, p.y);
    float blush = spot(cheek - vec2(.054,1.433), vec2(.026,.012));
    col *= mix(vec3(1.), vec3(1.,.72,.69), blush * .38);
    if (mikaStyle > .5) {
      float dots = spot(cheek - vec2(.044,1.433), vec2(.0017,.0012))
                 + spot(cheek - vec2(.058,1.438), vec2(.0012,.0012))
                 + spot(cheek - vec2(.052,1.429), vec2(.0012,.0016))
                 + spot(cheek - vec2(.035,1.437), vec2(.0014,.0012));
      col *= 1. - .57 * dots;
    }
  `,
  EyeIris: "col = (1.86 * grey + .009) * mikaTint;",
  Tie: "col = grey * mikaTint * 2.45;",
  Tops: `
    col = grey * mikaTint;
    float cuff = seam(x - .532, .013) * step(1.235, p.y);
    float hem = seam(p.y - .939, .011);
    float collar = seam(p.y - 1.255 - .50*x, .024) * step(.01, p.z) * step(x, .13);
    if (mikaStyle == 0.) {
      float line = 1.204 + .008 * cos(x * 30.);
      float apron = step(.024, p.z) * step(x, .138 - (p.y-.96)*.08) * step(p.y, line);
      float strap = seam(x-.096, .014) * step(1.18, p.y) * step(0., p.z);
      col = mix(col, vec3(.009,.133,.122) * grey, max(apron, strap));
      col = mix(col, sand * grey, seam(p.y-line+.012,.00195) * step(x,.114) * step(.02,p.z));
      col = mix(col, vec3(.05,.20,.17) * grey, max(cuff, hem) * .76);
    } else if (mikaStyle == 1.) {
      float edge = 1.207 + x * .68;
      float yoke = step(edge, p.y) * step(-.012, p.z) * step(x, .148);
      col = mix(col, ink * grey, max(yoke, max(cuff, hem)));
      float piping = seam(p.y-edge-.012,.0018) + seam(p.y-edge-.023,.0012);
      col = mix(col, sand * grey, yoke * min(piping,1.));
      float placket = step(.03,p.z) * step(p.y,1.218);
      col = mix(col, ink*.6, placket * seam(x,.0018));
      float row = fract((p.y-.972)*21.5)-.5;
      col = mix(col, vec3(.64,.36,.115), seam(x,.006) * seam(row,.098) * placket);
    } else if (mikaStyle == 2.) {
      col = mix(col, vec3(.83,.71,.46)*grey, min(1.,collar+hem+cuff));
      vec2 cell = fract(vec2((p.x+.023)*20.+.5,p.y*20.)) - .5;
      float dots = (1.-smoothstep(.06,.15,length(cell))) * (1.-smoothstep(3.,8.,fwidth(p.x)*715.));
      col = mix(col, sand*.96, dots*.56);
    } else {
      col = mix(col, ink * grey, min(1.,cuff+hem+collar));
      col = mix(col, sand * grey, step(.04,p.z) * step(p.y,1.22) * seam(x,.0045));
    }
    float weave = sin(2020.*p.x + 6.*sin(693.*p.y)) * sin(880.*p.y);
    col *= 1.+.067 * weave * max(0., 1.-length(fwidth(p))*180.);
  `,
  Bottoms: `
    float lightness = clamp(sqrt(grey)*4.65,.39,1.56);
    col = mikaTint * lightness;
    float stripes = seam(p.y-.719,.0027) + seam(p.y-.734,.0017);
    col = mix(col, sand * lightness * .72, min(1., stripes)*.74);
    if (mikaStyle == 1.) {
      float check = seam(cos(36.*atan(p.x,p.z)),.20) + seam(cos(135.*p.y),.15);
      col += vec3(.055,.041,.039) * min(1., check);
    }
  `,
  Body: `
    float height = mikaStyle == 2. ? .236 : mikaStyle == 1. ? .566 : .374;
    vec3 sock = mikaStyle == 1. ? vec3(.087,.091,.14) : mikaStyle == 3. ? ink : vec3(1.,.928,.817);
    col = mix(grey * sock, col, smoothstep(height-.005,height,p.y));
    col *= 1. - .14 * seam(p.y - height + .021,.003);
  `,
};
type Part = keyof typeof MOTIFS;

/** Garde le shader MToon (lumière, ombre, transparence, liseré) et son mécanisme de compilation.
 * On intervient uniquement sur l'albédo, et sur la bouche juste avant le skinning.
 */
export function dressMaterial(material: Material, withSmile: boolean) {
  const mat = material as ShaderMaterial;
  const part = (Object.keys(MOTIFS) as Part[]).find(key => mat.name.includes("_" + key + "_"));
  if (!mat.isShaderMaterial || (!part && !withSmile)) return null;
  const vertex = mat.vertexShader, fragment = mat.fragmentShader;
  const tint = new Color(), style = { value: 0 };
  if (part && !mat.name.includes("(Outline)")) {
    Object.assign(mat.uniforms, { mikaStyle: style, mikaTint: { value: tint } });
    mat.vertexShader = "attribute vec3 mikaBase; varying vec3 mikaPoint;\n"
      + vertex.replace("#include <begin_vertex>", "#include <begin_vertex>\n mikaPoint = mikaBase;");
    // Sur mika-libre, le même dessin est échantillonné dans la lumière et dans l'ombre.
    mat.fragmentShader = PATTERN + MOTIFS[part] + "\n  return col;\n}\n"
      + fragment.replace("material.shadingShift = shadingShiftFactor;", `
        material.diffuseColor = pigment(material.diffuseColor);
        material.shadeColor = material.diffuseColor * shadeColorFactor;
        material.shadingShift = shadingShiftFactor;`);
  }
  if (withSmile) {
    // Une syllabe ou un rire a priorité sur le sourire de repos.
    mat.vertexShader = "attribute vec3 mikaSmile;\n" + mat.vertexShader.replace("#include <skinning_vertex>", `
      transformed += mikaSmile * (1. - smoothstep(.0002, .006, length(transformed - position)));
      #include <skinning_vertex>
    `);
  }
  mat.needsUpdate = true;
  return {
    apply(p: Aspect) {
      switch (part) {
        case "Face": tint.fromArray(SKIN[p.teint]); style.value = Number(p.taches); break;
        case "EyeIris": tint.fromArray(EYES[p.iris]); break;
        case "Body": tint.fromArray(SKIN[p.teint]); style.value = p.jupe; break;
        case "Tops": tint.fromArray(KNIT[p.veste]); style.value = p.motif; break;
        case "Tie": tint.fromArray(TIES[p.motif]); break;
        case "Bottoms": tint.fromArray(SKIRTS[p.jupe]); style.value = p.jupe; break;
      }
    },
    dispose() {
      mat.vertexShader = vertex;
      mat.fragmentShader = fragment;
      delete mat.uniforms.mikaStyle;
      delete mat.uniforms.mikaTint;
      mat.needsUpdate = true;
    },
  };
}
