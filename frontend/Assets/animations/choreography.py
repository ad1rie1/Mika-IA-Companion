"""Rejouer les partitions de Mika : python3 frontend/Assets/animations/choreography.py [--check].

Le seul modèle de référence est la pose en T des 53 os de l'atelier. Aucune image
d'une autre prise n'est utilisée. Les durées et les noms restent ceux attendus par
les portraits, le chat, le téléphone et l'importeur du jeu.
"""

import argparse
import gzip
import json
from pathlib import Path

import numpy as np

MOTIONS = Path(__file__).resolve().parents[1] / "atelier" / "motions"
FPS = 30
# Dernière image incluse. Une boucle se joue sur exactement ce nombre d'intervalles.
END = {
    "idle_breathing": 298, "talk_main": 155, "talk_variant_b": 308, "talk_variant_c": 178,
    "talk_heated": 624, "gesture_wave": 142, "gesture_think": 127, "gesture_laugh": 293,
    "gesture_nod": 78, "gesture_stretch": 344, "idle_bored": 320, "idle_happy": 88,
    "idle_nervous": 188, "idle_sad": 84, "gesture_angry": 575, "gesture_bashful": 330,
    "gesture_excited": 197, "gesture_headshake": 54, "gesture_sigh": 90,
    "gesture_surprised": 120, "gesture_yawn": 250,
}


def unit(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def multiply(q, r):
    """Quaternions (w,x,y,z), éventuellement une série entière."""
    w, v, t, u = q[..., :1], q[..., 1:], r[..., :1], r[..., 1:]
    return np.concatenate((w * t - (v * u).sum(-1, keepdims=True), w * u + t * v + np.cross(v, u)), -1)


def chain(q, *others):
    for r in others:
        q = multiply(q, r)
    return q


def axis(i, angle):
    half = np.deg2rad(angle) * .5
    q = np.zeros((*half.shape, 4))
    q[..., 0], q[..., i] = np.cos(half), np.sin(half)
    return q


def x(a):
    return axis(1, a)


def y(a):
    return axis(2, a)


def z(a):
    return axis(3, a)


def align(a, b):
    """Plus courte rotation d'un vecteur de repos vers sa direction visée."""
    u, v = unit(a), unit(b)
    return unit(np.concatenate((1 + (u * v).sum(-1, keepdims=True), np.cross(u, v)), -1))


def ramp(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def window(t, start, peak, release, end):
    return ramp((t - start) / (peak - start)) * ramp((end - t) / (end - release))


def beat(t, centers, width):
    """Les accents se chevauchent légèrement, sans marche à leurs extrémités."""
    return sum(np.exp(-((t - i) / width) ** 2) for i in centers)


# Angles des bras en degrés. Lever en avant, écarter, plier le coude, ouvrir le plan
# du coude, tourner la paume, incliner le poignet, le dévier, fermer les doigts (0..1).
REST = (-3, 15, 13, 0, 6, 0, -6, .29)
SHOW = (23, 19, 88, -8, 76, -9, 5, .08)
OFFER = (34, 20, 72, 10, 87, -5, 1, .10)
NOTE = (27, 16, 110, -8, 25, -5, -4, .18)
EDGE = (26, 19, 89, -4, -6, -6, -7, .07)
CHIN = (37, 19, 125, -17, 25, 4, 3, .65)
COVER = (34, 17, 121, -17, 65, -5, 3, .19)
FIST = (19, 18, 123, -9, 8, 2, -3, .91)
STOP = (38, 21, 107, 11, -63, 16, 0, .04)
WAVE = (42, 22, 130, 18, -67, 2, 0, .03)
REACH = (155, 16, 15, -3, -48, 0, 0, .10)


def score(name):
    """Le texte d'un mouvement. Anticipation du regard, coude, puis main en retard de quelques images."""
    end = END[name]
    t = np.arange(end + 1, dtype=float)
    u = t / end
    phase = 2 * np.pi * u
    cycles = max(1, round(end / 119))
    breath = np.sin(cycles * phase - .4) + .13 * np.sin(2 * cycles * phase + .6)
    weight = np.sin(phase + .3) + .26 * np.sin(phase * 2 - .7)
    # Repère du VRM 1.0, vers l'avant en +Z, sa gauche en +X.
    pitch = -.75 * breath
    twist = .94 * np.sin(phase - .3)
    lean = -.87 * weight
    nod = .55 * np.sin(phase * (cycles + 1)) + .9 * breath
    look = 1.38 * np.sin(phase + .4)
    tilt = 1.1 * np.sin(phase * 2 - .6)
    lift = 1.35 * breath
    sink = np.zeros_like(u)
    arms = {}
    for hand, side in (("left", 1), ("right", -1)):
        a = np.tile(np.array(REST, dtype=float)[:, None], (1, len(t)))
        a[0] += .9 * np.sin(phase * cycles + side * .53) + side * .88 * weight
        a[1] += .65 * breath + side * .45
        a[2] += 1.7 * np.sin(phase * cycles - side * .37)
        a[4] += 2.1 * np.sin(phase - side * .49)
        a[7] += .029 * np.sin(phase * 2 + side * .83)
        arms[hand] = a
    left, right = arms.values()

    def move(arm, pose, start, peak, release, finish):
        # La flexion précède l'ouverture des doigts. Retard inverse en fin de geste.
        shift = min(1., (peak - start) / 17., (finish - release) / 17.)
        delay = np.array([0, 0, 1, 0, 2, 3, 3, 4])[:, None] * shift
        w = window(t, start + delay, peak + delay, release - delay, finish - delay)
        arm[:] += (np.asarray(pose)[:, None] - arm) * w
        return w[0]

    def say(arm, pose, span, accents, energy=1):
        a, b, c, d = span
        w = move(arm, pose, a, b, c, d)
        hits = beat(t, accents, 5.3) * w * energy
        recoil = beat(t, [i - 7 for i in accents], 6.4) * w * energy
        arm[0] += 6 * hits - 3 * recoil
        arm[2] += 9 * recoil - 12 * hits
        arm[3] += (5 * np.sin((t - a) * .084) + 2.5 * (hits - recoil)) * w
        arm[4] += 9 * np.sin((t - b) * .066) * w
        arm[5] += 8 * np.roll(hits, 2) - 6 * recoil
        arm[7] += .17 * recoil
        return hits, recoil

    if name.startswith("talk_"):
        # Les quatre phrases ont une prosodie distincte et des mains dominantes différentes.
        phrases = {
            "talk_main": [
                (left, SHOW, (6, 32, 109, 145), [41, 66, 94]),
                (right, NOTE, (62, 86, 122, 150), [106, 119]),
            ],
            "talk_variant_b": [
                (left, NOTE, (5, 34, 102, 140), [42, 61, 93]),
                (right, OFFER, (67, 103, 169, 205), [112, 145, 159]),
                (left, EDGE, (151, 185, 272, 304), [199, 222, 264]),
                (right, SHOW, (202, 231, 262, 292), [249]),
            ],
            "talk_variant_c": [
                (right, OFFER, (3, 31, 94, 135), [38, 78]),
                (left, SHOW, (40, 72, 109, 137), [92]),
                (right, NOTE, (94, 119, 147, 173), [133, 146]),
            ],
            "talk_heated": [
                (left, EDGE, (3, 24, 72, 98), [32, 46, 67]),
                (right, FIST, (20, 55, 121, 160), [64, 82, 110]),
                (left, OFFER, (92, 126, 181, 207), [138, 155, 171]),
                (right, SHOW, (152, 182, 232, 262), [192, 226]),
                (left, STOP, (208, 235, 285, 320), [246, 275]),
                (right, EDGE, (276, 302, 364, 401), [315, 339, 358]),
                (left, NOTE, (351, 381, 449, 486), [396, 419, 440]),
                (right, OFFER, (409, 441, 476, 505), [458, 472]),
                (left, EDGE, (480, 507, 568, 601), [516, 541, 565]),
                (right, SHOW, (526, 556, 591, 620), [576, 589]),
            ],
        }
        energy = 1.13 if name == "talk_heated" else .85
        for arm, pose, span, accents in phrases[name]:
            hits, recoil = say(arm, pose, span, accents, energy)
            side = 1 if arm is left else -1
            hold = window(t, *span)
            pitch += 1.25 * hits + 1.48 * hold
            twist -= side * (4.1 * hold + 1.8 * hits)
            nod += 3.9 * np.roll(hits, -2) - 2.58 * recoil
            look += side * (6.6 * hold - 4.7 * recoil)
            tilt += side * (2.6 * hold - 2 * hits)
            lift += 1.6 * hits
    elif name == "gesture_wave":
        w = move(right, WAVE, 5, 34, 103, 137)
        swings = window(t, 27, 39, 93, 110)
        rhythm = (t - 34) * .278 + .36 * np.sin((t - 26) * .078)
        right[3] += 10.2 * swings * np.sin(rhythm)
        right[5] -= 14.5 * swings * np.sin(rhythm - .68)
        right[2] += 3.3 * swings * np.sin(rhythm + .55)
        right[0] += 1.9 * w * np.sin(phase * 2)
        lift += 3.5 * w
        tilt -= 7.5 * w
        lean += 2.4 * w
        nod += 6 * beat(t, [29], 7)
    elif name == "gesture_think":
        w = move(right, CHIN, 2, 35, 91, 126)
        right[2] += 3.2 * w * np.sin(phase * 2)
        pitch += 3 * w
        tilt += 6.5 * w
        look += 10 * w * np.sin(phase - .7)
        nod += (3 + 5 * np.sin(phase + 2.8)) * w
    elif name == "gesture_laugh":
        w = move(right, COVER, 12, 48, 210, 261)
        laughs = beat(t, [47, 57, 68, 80, 107, 118, 130, 146, 182, 195, 209], 4)
        pulse = np.roll(laughs, 2)
        lift += 5.5 * laughs + 1.4 * w
        pitch += 3.7 * w + 3.6 * pulse
        nod += -5 * w + 6.5 * pulse
        tilt += 5 * w
        right[0] += 2.8 * pulse
        right[3] += 1.6 * w * np.sin(phase * 3)
        left[2] += 17 * w
        sink += .004 * pulse
    elif name == "gesture_nod":
        nod += 13.2 * beat(t, [23, 45], 5.8) - 4.6 * beat(t, [12, 34, 56], 6.5)
        pitch += 2.3 * beat(t, [26, 48], 7.6)
    elif name == "gesture_headshake":
        look += 15 * np.sin((t - 5) * .284) * window(t, 3, 13, 36, 52)
        twist += np.roll(look, 4) * .16
        tilt += 3.7 * window(t, 4, 16, 32, 51)
    elif name == "gesture_sigh":
        inhale = window(t, 5, 28, 33, 54)
        exhale = window(t, 30, 55, 63, 89)
        lift += 7.5 * inhale - 3 * exhale
        nod += -5.8 * inhale + 9.5 * exhale
        pitch += -2.35 * inhale + 5 * exhale
        sink += .006 * exhale
    elif name == "gesture_yawn":
        w = move(left, COVER, 28, 66, 171, 224)
        slow = window(t, 42, 102, 135, 192)
        left[2] += 3.5 * w * np.sin(phase * 2)
        lift += 5.9 * slow
        nod -= 7.8 * slow
        pitch += 2.1 * w - 4.8 * slow
        tilt -= 4.5 * w
        right[0] -= 6 * slow
    elif name == "gesture_stretch":
        w = move(left, REACH, 31, 114, 199, 277)
        move(right, REACH, 20, 91, 225, 296)
        reach = window(t, 78, 111, 222, 255)
        lean += 6 * np.sin(phase * 2) * reach
        nod -= 9 * reach
        lift += 18 * reach
        pitch -= 4 * w
        left[1] += 9 * w * np.sin(phase * 2.2)
        right[1] -= 8 * w * np.sin(phase * 2)
    elif name == "gesture_excited":
        w = move(left, FIST, 7, 37, 151, 189)
        move(right, FIST, 12, 42, 159, 195)
        hops = beat(t, [47, 65, 103, 121, 147], 5)
        left[0] += 16 * hops
        right[0] += 16 * np.roll(hops, 3)
        nod += 5.3 * hops - 2 * w
        lift += 4 * w + 6 * hops
        sink += .016 * np.roll(hops, -6)
    elif name == "gesture_surprised":
        w = move(left, STOP, 4, 23, 54, 100)
        move(right, STOP, 5, 25, 59, 113)
        nod -= 7 * w
        pitch -= 5 * w
        lift += 6.6 * w
        sink += .025 * beat(t, [21], 7.5)
        tilt += 4 * w
    elif name == "gesture_bashful":
        w = move(right, CHIN, 28, 78, 248, 315)
        right[3] += 9 * w
        right[2] -= 12 * w
        nod += 13 * w - 7 * beat(t, [151, 249], 15)
        look -= 16 * w + 5.5 * np.sin(phase * 2) * w
        twist += 7 * w
        tilt -= 8 * w
        lift += 4 * w
    elif name == "gesture_angry":
        move(left, FIST, 18, 56, 167, 224)
        move(right, FIST, 74, 128, 293, 347)
        move(left, EDGE, 257, 288, 393, 426)
        move(right, EDGE, 399, 433, 502, 551)
        tension = window(t, 6, 41, 495, 570)
        hits = beat(t, [69, 106, 149, 172, 261, 319, 359, 449, 475], 7)
        left[0] += 13 * hits * window(t, 15, 49, 379, 411)
        right[2] -= 14 * hits * window(t, 25, 87, 487, 544)
        pitch += 6 * tension + 3 * hits
        nod += 6 * hits - 3 * tension
        twist += 5 * tension * np.sin(phase * 3)
        lift += 3 * tension
    elif name == "idle_happy":
        tilt += 5 + 2.4 * weight
        nod -= 2.6 + breath
        lift += 2 + 2.2 * breath
        right[2] += 8 + 4 * weight
        lean -= 3 * weight
    elif name == "idle_nervous":
        glance = beat(t, [49, 127], 9) - beat(t, [81, 149], 8)
        look += 10.5 * glance
        tilt += 3.2 * weight
        lift += 3.3 + beat(t, [58, 110, 142], 6) * 2.5
        left[7] += .3 + .17 * np.sin(phase * 6)
        right[2] += 14 + 5.3 * np.sin(phase * 3)
        pitch += 2
    elif name == "idle_bored":
        look -= 9 * weight
        tilt += 7.5 + 3.1 * np.sin(phase + .1)
        pitch += 4
        lean += 3.4 * weight
        right[1] += 3.5 * np.maximum(0, weight)
        right[2] += 5 * np.sin(phase * 2 - .5)
    elif name == "idle_sad":
        nod += 10 - 1.6 * breath
        tilt -= 4.6
        pitch += 5.5
        lift -= 2.8
        right[7] += .20
    elif name != "idle_breathing":
        raise KeyError(name)
    return weight, sink, pitch, twist, lean, nod, look, tilt, lift, arms


def feet(d, hips, rest, hand, side):
    """Deux segments de longueur constante vers chaque cheville fixe. Le genou plie vers l'avant."""
    thigh, shin, foot, toe = (hand + part for part in ("UpperLeg", "LowerLeg", "Foot", "Toes"))
    def pos(key):
        return np.array(rest[key]["p"])[[0, 2, 1]] * [1, 1, -1]

    a = pos(thigh) - pos("hips") + hips
    upper, lower = pos(shin) - pos(thigh), pos(foot) - pos(shin)
    b = pos(foot) + [side * .029, .00213, .004]
    length = np.linalg.norm(b - a, axis=1, keepdims=True)
    along = unit(b - a)
    reach = (np.dot(upper, upper) - np.dot(lower, lower) + length ** 2) / (2 * length)
    radius = np.sqrt(np.dot(upper, upper) - reach ** 2)
    hint = np.array([side * .20, 0., 1.])
    bend = unit(hint - (along @ hint)[:, None] * along)
    knee = along * reach + bend * radius
    d[thigh], d[shin] = align(upper, knee), align(lower, b - a - knee)
    d[foot] = d[toe] = y(7 * side)


def arm(d, name, s, channels, lift):
    """Angles dans le plan du coude. Le radius prend une part de la torsion de la paume."""
    flex, spread, bend, swivel, palm, wrist, deviation, grip = channels
    d[name + "Shoulder"] = chain(d["chest"], y(-s * .06 * flex), z(s * lift))
    upper = chain(d["chest"], y(s * swivel), x(-flex), z(s * (spread - 90)))
    forearm = multiply(upper, y(-s * bend))
    hand = chain(forearm, x(-palm), y(-s * wrist), z(s * deviation))
    d[name + "UpperArm"] = upper
    d[name + "LowerArm"] = multiply(forearm, x(-.47 * palm))
    d[name + "Hand"] = hand
    # Une main relâchée ferme progressivement ses doigts, le petit doigt plus que l'index.
    for finger, fan, gain in (("Index", 8, .83), ("Middle", 2, .97), ("Ring", -4, 1.02), ("Little", -11, 1.10)):
        q = multiply(hand, y(-s * fan * (1 - grip) ** 2))
        for section, angle in (("Proximal", 71), ("Intermediate", 92), ("Distal", 48)):
            q = multiply(q, z(-s * gain * angle * grip))
            d[name + finger + section] = q
    thumb = chain(hand, y(s * (9 + 12 * grip)), z(-s * (8 + 36 * grip)))
    d[name + "ThumbProximal"] = thumb
    d[name + "ThumbIntermediate"] = multiply(thumb, y(s * (5 + 21 * grip)))
    d[name + "ThumbDistal"] = multiply(d[name + "ThumbIntermediate"], y(s * (4 + 19 * grip)))


def compose(name, bones, rest):
    weight, sink, pitch, twist, lean, nod, look, tilt, lift, arms = score(name)
    count = END[name] + 1
    hips = np.stack((.009 * weight, .7801 - .001 * weight ** 2 - sink, -.00387 + .002 * weight), -1)
    d = {"hips": x(0)}
    d["spine"] = chain(y(.42 * twist), x(.42 * pitch), z(.42 * lean))
    d["chest"] = chain(y(twist), x(pitch), z(lean))
    d["neck"] = chain(d["chest"], y(.43 * look), x(.43 * nod), z(.43 * tilt))
    d["head"] = chain(d["chest"], y(look), x(nod), z(tilt))
    for hand, side in (("left", 1), ("right", -1)):
        d[hand + "Eye"] = d["head"]
        feet(d, hips, rest, hand, side)
        arm(d, hand, side, arms[hand], lift)
    # Repère Y-haut, +Z devant -> atelier Blender Z-haut, -Y devant.
    rows = np.empty((count, 3 + 4 * len(bones)))
    rows[:, :3] = hips[:, [0, 2, 1]] * [1, -1, 1]
    for i, bone in enumerate(bones):
        q = d[bone][..., [0, 1, 3, 2]] * [1, 1, -1, 1]
        rows[:, 3 + 4 * i:7 + 4 * i] = unit(multiply(q, np.asarray(rest[bone]["q"])))
    # Le jeu peut répéter même les gestes ponctuels.
    rows[-1] = rows[0]
    loop = name.startswith(("idle_", "talk_")) or name == "gesture_think"
    return {"name": name, "fps": FPS, "loop": loop, "travel": False,
            "note": "Mika · chorégraphie originale, pieds ancrés", "bones": bones,
            "rest": rest, "frames": rows.round(6).tolist()}


def check(clip):
    """Valider les valeurs qu'utiliseront les lecteurs, après arrondi."""
    rows = np.array(clip["frames"])
    rotations = rows[:, 3:].reshape((len(rows), -1, 4))
    if not np.all(np.isfinite(rows)) or not np.array_equal(rows[0], rows[-1]):
        raise ValueError(f"{clip['name']} : pose ou raccord invalide")
    if not np.allclose(np.linalg.norm(rotations, axis=2), 1, atol=1e-6, rtol=0):
        raise ValueError(f"{clip['name']} : quaternion non unitaire")
    q = unit(rotations)
    angles = np.rad2deg(2 * np.arccos(np.minimum(1, abs((q[1:] * q[:-1]).sum(axis=-1)))))
    if angles.max() > 25 or angles.max() < .01:
        raise ValueError(f"{clip['name']} : pic de {angles.max():.2f}°")
    return angles.max()


def generate(names, verify=False):
    # La pose de repos de l'atelier est la même dans tous les clips. On ne garde que ces deux tables.
    with gzip.open(MOTIONS / "walking.json.gz", "rt", encoding="utf-8") as file:
        template = json.load(file)
    for name in names:
        clip = compose(name, template["bones"], template["rest"])
        peak = check(clip)
        path = MOTIONS / (name + ".json.gz")
        if verify:
            with gzip.open(path, "rt", encoding="utf-8") as file:
                if json.load(file) != clip:
                    raise ValueError(f"{path} doit être régénéré.")
        else:
            body = json.dumps(clip, separators=(",", ":"), ensure_ascii=False).encode()
            path.write_bytes(gzip.compress(body, compresslevel=8, mtime=0))
        print(f"{name:<22} {len(clip['frames']):>4} images, pic de {peak:.2f}° par image")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Comparer aux fichiers publiés sans les écrire.")
    parser.add_argument("--only", nargs="+", choices=list(END), help="Seulement ces mouvements.")
    args = parser.parse_args()
    generate(args.only or END, args.check)
