"""Contrôles des fichiers livrés, indépendants du moteur de rendu.

python3 -m unittest discover -s frontend/Assets/animations
"""

import ast
import gzip
import json
import unittest
from pathlib import Path

import choreography as ch
import numpy as np

HERE = Path(__file__).resolve().parent


def read(name):
    with gzip.open(ch.MOTIONS / f"{name}.json.gz", "rt", encoding="utf-8") as file:
        return json.load(file)


def delta(clip, name):
    """Rotation monde par rapport à la pose T en coordonnées de l'atelier (Z en haut)."""
    i = clip["bones"].index(name)
    q = np.array([row[3 + i * 4:7 + i * 4] for row in clip["frames"]])
    inverse = np.array(clip["rest"][name]["q"]) * [1, -1, -1, -1]
    return ch.unit(ch.multiply(q, inverse))


def rotate(q, vector):
    t = 2 * np.cross(q[:, 1:], vector)
    return vector + q[:, :1] * t + np.cross(q[:, 1:], t)


def path(clip, names):
    p = np.array([row[:3] for row in clip["frames"]])
    last = "hips"
    for name in names:
        offset = np.array(clip["rest"][name]["p"]) - clip["rest"][last]["p"]
        p += rotate(delta(clip, last), offset)
        last = name
    return p


class ChoreographyTests(unittest.TestCase):
    def test_contract_and_ground_contacts(self):
        manifest = json.loads((HERE / "manifest.json").read_text())["clips"]
        rig = read("walking")
        self.assertEqual(len(ch.END), 21)
        for name, end in ch.END.items():
            with self.subTest(clip=name):
                clip = read(name)
                spec = manifest[name]
                self.assertEqual(clip["name"], name)
                self.assertEqual(clip["loop"], spec.get("loop", spec["category"] in ("idle", "talk")))
                self.assertFalse(clip["travel"])
                self.assertEqual(clip["bones"], rig["bones"])
                self.assertEqual(clip["rest"], rig["rest"])
                self.assertEqual(clip["fps"], 30)
                self.assertEqual(len(clip["frames"]), end + 1)
                self.assertEqual(np.shape(clip["frames"]), (end + 1, 3 + 4 * len(clip["bones"])))
                self.assertLess(ch.check(clip), 20)
                for side in ("left", "right"):
                    shoe = path(clip, [side + part for part in ("UpperLeg", "LowerLeg", "Foot", "Toes")])
                    # Tolérance 0,1 mm après l'arrondi du fichier.
                    self.assertLess(np.ptp(shoe, axis=0).max(), .0001)

    def test_wave_has_an_open_hand_facing_forward(self):
        clip = read("gesture_wave")
        hand = path(clip, ["spine", "chest", "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand"])
        fingers = delta(clip, "rightMiddleProximal")
        # Paume vers -Y, au-dessus des épaules, oscillation visible en vue de face.
        self.assertGreater(hand[40:93, 2].min(), 1.04)
        self.assertLess(rotate(fingers, [0, 0, -1])[40:93, 1].mean(), -.7)
        tips = hand + rotate(fingers, [-.12, 0, 0])
        self.assertGreater(np.ptp(tips[40:93, 0]), .075)

    def test_the_four_phrases_use_their_arms_and_head(self):
        names = [name for name in ch.END if name.startswith("talk_")]
        self.assertEqual(len(names), 4)
        for name in names:
            clip = read(name)
            with self.subTest(clip=name):
                self.assertGreater(np.ptp(rotate(delta(clip, "head"), [0, -1, 0])[:, 2]), .065)
                for side in ("left", "right"):
                    arm = [side + part for part in ("Shoulder", "UpperArm", "LowerArm", "Hand")]
                    self.assertGreater(np.ptp(path(clip, ["spine", "chest", *arm])[:, 2]), .2)

    def test_portrait_images_are_available(self):
        # Les portraits figent l'image par numéro. Ne pas importer Blender pour vérifier ces indices.
        for script in ("portraits.py", "portrait_loops.py"):
            code = ast.parse((HERE.parent / "blender" / script).read_text())
            for call in ast.walk(code):
                if not isinstance(call, ast.Call):
                    continue
                args = {arg.arg: arg.value.value for arg in call.keywords if isinstance(arg.value, ast.Constant)}
                name = args.get("motion")
                if name in ch.END:
                    for key in ("frame", "start", "end"):
                        self.assertLessEqual(args.get(key, 0), ch.END[name], name)


if __name__ == "__main__":
    unittest.main()
