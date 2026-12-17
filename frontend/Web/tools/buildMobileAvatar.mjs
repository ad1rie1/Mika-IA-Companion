/** L'APK utilise le même modèle, le même maquillage et le même lecteur que le chat, sans le réseau du site. */
import { build } from "vite";
import { readFile, writeFile, copyFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const web = fileURLToPath(new URL("../", import.meta.url));
const outDir = process.argv[2] || join(web, "../Android/app/build/generated/portableAvatar/avatar3d/portable");
await build({
  configFile: false, publicDir: false, root: web, base: "./", envFile: false,
  build: {
    target: "es2020", outDir, emptyOutDir: false, minify: "esbuild",
    lib: { entry: join(web, "src/appearance/mobile.ts"), formats: ["es"], fileName: () => "mobile.js" },
  },
});
const model = join(web, "../Assets/models/mika-libre.vrm");
await copyFile(model, join(outDir, "mika-libre.vrm"));
// Miniature incorporée à la VRM pour les appareils sur lesquels WebGL 2 est indisponible.
const vrm = await readFile(model);
const end = 20 + vrm.readUInt32LE(12);
const doc = JSON.parse(vrm.toString("utf8", 20, end));
const image = doc.images[doc.extensions.VRMC_vrm.meta.thumbnailImage];
const view = doc.bufferViews[image.bufferView];
const start = end + 8 + (view.byteOffset || 0);
await writeFile(join(outDir, "portrait"), vrm.subarray(start, start + view.byteLength));
await writeFile(join(outDir, "index.html"), `<!doctype html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>html,body,main,canvas{display:block;width:100%;height:100%;margin:0;overflow:hidden}main{position:relative}</style>
<script type="module" src="mobile.js"></script></head>
<body><main><canvas aria-hidden="true"></canvas></main></body></html>`);
