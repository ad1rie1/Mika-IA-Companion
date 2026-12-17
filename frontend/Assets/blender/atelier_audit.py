# Audit des mouvements de Mika, composés pour le chat ou transférés depuis une prise FBX.
# On mesure les pieds (glissement, enfoncement, appui qui monte), le raccord de boucle,
# sauts d'un os d'une image à l'autre, posture (buste, cou), genoux en hyperextension, avant-bras et mains dans le
# corps (sur son maillage). Pour un FBX, « --clean » mesure aussi le mouvement exporté par l'atelier.
#
#   blender -b frontend/Assets/atelier/mika_rig.blend --python frontend/Assets/blender/atelier_audit.py -- \
#       [--only idle_happy,talk_main] [--clean] [--no-mesh] [--json chemin]
import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atelier_lib as al  # noqa: E402
from atelier_mika import catalog, choreography  # noqa: E402
from portraits import load_motion  # noqa: E402


def measure(motion, soles, clearance):
    r = {"images": len(motion.frames)}
    r.update(al.loop_report(motion))
    r.update(al.jumps(motion))
    r.update(al.posture(motion))
    r.update(al.knees(motion))
    r["pieds"] = al.feet_report(motion, soles)
    if clearance is not None:
        r["mains"] = clearance.measure(motion)
    return r


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--no-mesh", action="store_true")
    ap.add_argument("--json", default="")
    args = ap.parse_args(argv)
    only = [n for n in args.only.split(",") if n]
    rig = al.Rig(al.mika_armature())
    soles = al.Soles(rig)
    clearance = None if args.no_mesh else al.Clearance(rig)
    report = {}
    rest = al.Motion(rig, "repos", [{"hips": rig.rest_pos["hips"].copy(), "d": {h: al.Quaternion() for h in rig.hmap}}])
    report["_repos"] = al.posture(rest)
    print(f"[audit] pose de repos : {report['_repos']}", flush=True)
    # Même sélection que la génération. Les anciens FBX du poste ne doivent jamais masquer
    # les 21 mouvements livrés, y compris quand on demande un geste précis avec --only.
    captures = {name: spec for name, spec in catalog().items() if spec["src"].suffix == ".fbx"}
    for name in [*choreography.END, *captures]:
        if only and name not in only:
            continue
        report[name] = {}
        spec = captures.get(name)
        if spec:
            src = al.import_fbx(spec["src"])
            motion = al.retarget(src, rig, name, loop=spec["loop"], travel=spec.get("travel", False))
            bpy.data.objects.remove(src, do_unlink=True)
            al.ground(motion, soles)
            report[name]["brut"] = measure(motion, soles, clearance)
        if not spec or args.clean:
            motion = load_motion(rig, name)
            report[name]["export"] = measure(motion, soles, clearance)
        for stage, metrics in report[name].items():
            print(f"[audit] {name} {stage} : {json.dumps(metrics, ensure_ascii=False)}", flush=True)
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
