"""Range un essai de Kimodo comme source de l'atelier : `<clip>.npz`, à côté de ce fichier.

Kimodo (NVIDIA, texte → mouvement) écrit un NPZ par essai : l'orientation monde de chaque articulation du squelette
SOMA (77 os), par rapport à sa pose en T, et la position du bassin. On n'en garde que ce que l'atelier lit
(`../../blender/atelier_lib.py::from_soma`), en quaternions, avec le nom des os : Blender n'a pas Kimodo.

    python pack.py <essai.npz> <clip> --prompt "A person…" --seed 1 --takes 3 --sample 2 --seconds 4.5 \
        [--start 0] [--end 135]

À lancer avec le Python de l'environnement Kimodo (il lit le squelette dans le paquet `kimodo`). `sources.json`
garde de quoi refaire chaque clip : la phrase, la graine, le nombre d'essais tirés ensemble (il change ce que donne
chacun), l'essai retenu, la durée demandée et les images gardées.
"""

import argparse
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL = "Kimodo-SOMA-RP-v1.1"


def quaternions(mats: np.ndarray) -> np.ndarray:
    """Matrices de rotation (…, 3, 3) → quaternions (…, 4) w, x, y, z, continus d'une image à la suivante."""
    from scipy.spatial.transform import Rotation

    flat = Rotation.from_matrix(mats.reshape(-1, 3, 3)).as_quat()  # x, y, z, w
    q = np.concatenate([flat[:, 3:], flat[:, :3]], axis=1).reshape(*mats.shape[:-2], 4)
    for t in range(1, q.shape[0]):
        flip = np.sum(q[t] * q[t - 1], axis=-1) < 0
        q[t, flip] *= -1
    return q.astype(np.float32)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("take")
    parser.add_argument("clip")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--takes", type=int, required=True, help="essais tirés ensemble (--num_samples)")
    parser.add_argument("--sample", type=int, default=0, help="l'essai retenu, de 0 à takes - 1")
    parser.add_argument("--seconds", type=float, required=True, help="durée demandée (--duration)")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=None)
    args = parser.parse_args()

    from kimodo.skeleton.definitions import SOMASkeleton77

    skeleton = SOMASkeleton77()
    take = np.load(args.take)
    span = slice(args.start, args.end)
    rot = quaternions(take["global_rot_mats"][span])
    np.savez_compressed(
        HERE / f"{args.clip}.npz",
        names=np.array(list(skeleton.bone_order_names)),
        parents=skeleton.joint_parents.cpu().numpy().astype(np.int16),
        neutral=skeleton.neutral_joints.cpu().numpy().astype(np.float32),
        rot=rot,
        hips=take["posed_joints"][span, int(skeleton.root_idx)].astype(np.float32),
        contacts=take["foot_contacts"][span],
        fps=np.float32(30),
    )
    index_path = HERE / "sources.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    index[args.clip] = {"model": MODEL, "prompt": args.prompt, "seed": args.seed, "takes": args.takes,
                        "sample": args.sample, "seconds": args.seconds,
                        "frames": [args.start, args.start + int(rot.shape[0])]}
    index_path.write_text(json.dumps(dict(sorted(index.items())), indent=2, ensure_ascii=False) + "\n")
    print(f"{args.clip}.npz : {rot.shape[0]} images")


if __name__ == "__main__":
    main()
