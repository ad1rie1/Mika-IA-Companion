/** Lecteur autonome du modèle libre dans l'APK. Aucun client HTTP de Mika ni identifiant de session. */
import { renderAvatar } from "../mika/avatarScene";
import type { AvatarDirector, Mood } from "../mika/avatar/director";
import type { Hand } from "../mika/avatar/petting";
import { importProfile, type ProfilMika } from "./profile";

const MODEL = "/ext/models/mika-libre.vrm";
const canvas = document.querySelector("canvas")!;
const stage = document.querySelector("main")!;
// Une WebView mesurée par Compose peut conserver une hauteur CSS de 0 pour 100 % et 100vh.
// Sa fenêtre visible a déjà une hauteur réelle, y compris au retour de veille.
function fitWindow() {
  const height = window.innerHeight || document.documentElement.clientHeight;
  if (height > 0) stage.style.height = canvas.style.height = height + "px";
}
fitWindow();
window.addEventListener("resize", fitWindow);
document.addEventListener("visibilitychange", fitWindow);
window.visualViewport?.addEventListener("resize", fitWindow);

type Signal =
  | { type: "profile"; value: string | null; full: boolean }
  | { type: "rate"; fps: number }
  | { type: "state"; sleep: string; energy: number; pending: boolean }
  | { type: "mood"; value: Mood; reply: boolean }
  | { type: "greet"; value: "wave" | "nod" }
  | { type: "listen" }
  | { type: "read"; seconds: number }
  | { type: "speech"; value: string; cps: number }
  | { type: "hand"; value: Hand | null };

function connect(port: MessagePort) {
  fitWindow();
  let actor: AvatarDirector | null = null;
  let apply: (profile: ProfilMika | null) => void;
  let touch: Hand | null = null;
  let lastHead = -Infinity;
  let announced = false;
  const send = (packet: object) => port.postMessage(JSON.stringify(packet));
  const failed = () => send({ type: "failed" });
  const mobile = {
    fps: 30, full: false,
    hand() {
      const current = touch;
      if (touch) touch = { ...touch, moved: 0 };
      return current;
    },
    head(x: number, y: number, radius: number) {
      const now = performance.now();
      if (now - lastHead < (touch ? 40 : 100)) return;
      lastHead = now;
      send({ type: "head", x, y, radius });
    },
  };
  canvas.addEventListener("webglcontextlost", failed);
  window.addEventListener("error", failed);
  window.addEventListener("unhandledrejection", failed);
  renderAvatar({
    canvas, stage, el: stage, live: document.createElement("span"), size: "large",
    onSize() {}, vrmReady() { send({ type: "ready" }); },
  }, {
    urls: [MODEL], free: MODEL, follow: fn => { apply = fn; },
    wire(d) {
      actor = d;
      return () => { actor = null; touch = null; };
    },
    failed, mobile, petted: seconds => send({ type: "petted", seconds }),
  });
  port.onmessage = event => {
    const m: Signal = JSON.parse(event.data);
    switch (m.type) {
      case "profile": {
        let p: ProfilMika | null = null;
        try {
          if (m.value !== null) p = importProfile(JSON.parse(m.value));
        } catch {
          // Un profil incompatible ne remplace jamais une apparence déjà visible.
          if (announced) return;
        }
        announced = true;
        mobile.full = m.full;
        apply(p);
        break;
      }
      case "rate": mobile.fps = m.fps; break;
      case "state":
        actor?.setSleepPhase(m.sleep);
        actor?.setEnergy(m.energy);
        actor?.setReplyPending(m.pending);
        break;
      case "mood": actor?.feel(m.value, m.reply); break;
      case "greet": actor?.greet(m.value); break;
      case "listen": actor?.listen(); break;
      case "read": actor?.readFor(m.seconds); break;
      case "speech":
        if (m.value) actor?.say(m.value, m.value, false, m.cps);
        else actor?.endSpeech();
        break;
      case "hand":
        touch = m.value && { ...m.value, moved: m.value.moved + (touch?.moved ?? 0) };
        break;
    }
  };
}

// Une seule extrémité de canal, transférée à cette page par Android après son chargement.
window.addEventListener("message", function open(event: MessageEvent) {
  if (event.data !== "mika-avatar" || event.ports.length !== 1) return;
  window.removeEventListener("message", open);
  connect(event.ports[0]);
});
