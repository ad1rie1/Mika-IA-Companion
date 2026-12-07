# La revue d'un geste : le voir sur elle, en mouvement, avant de le brancher (ADR 0353).
#
# Une planche fige dix images : elle ne dit ni la vitesse d'un bras, ni ce que le geste donne dans le cadre où on la
# voit. On rend donc tout le clip, avec ses vêtements et le visage de l'émotion qui le déclenche, deux fois : en buste
# (le cadre des portraits, celui du chat) et en pied. Les deux vues sont assemblées côte à côte en une vidéo.
#
#   blender --gpu-backend opengl -b frontend/Assets/atelier/mika_rig.blend \
#       --python frontend/Assets/blender/gesture_review.py -- gesture_love:love gesture_proud:proud [--scale 50]
#
# Chaque argument est `clip:émotion`. Sortie (non versionnée, comme tout rendu du modèle) :
# `atelier/previews/revue/<clip>.mp4`, et les images dans `atelier/previews/revue/<clip>/`.
import argparse
import math
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portraits as pt  # noqa: E402

al = pt.al
OUT = al.WORKDIR / "previews" / "revue"


def wide_camera():
    """Une caméra en pied, de face, à hauteur de ses hanches."""
    scene = bpy.context.scene
    cam = scene.objects.get("ReviewCam")
    if cam is None:
        cam = bpy.data.objects.new("ReviewCam", bpy.data.cameras.new("ReviewCam"))
        scene.collection.objects.link(cam)
    cam.data.lens = 50
    cam.data.sensor_fit = "AUTO"
    cam.data.sensor_width = 36
    cam.location = Vector((0.0, -2.9, 0.78))
    cam.rotation_euler = (math.radians(90), 0, 0)
    return cam


def face_ramp(t):
    """Le visage arrive avec le geste et repart avec lui."""
    def smooth(a, b, x):
        u = max(0.0, min(1.0, (x - a) / (b - a)))
        return u * u * (3 - 2 * u)
    return smooth(0.0, 0.15, t) * (1.0 - smooth(0.85, 1.0, t))


def render_clip(rig, bust, wide, groups, clip, emotion, step):
    scene = bpy.context.scene
    arm = rig.arm
    motion = pt.load_motion(rig, clip)
    folder = OUT / clip
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    face = emotion if emotion in pt.FACE else "neutral"
    picks = list(range(0, len(motion.frames), step))
    for k, f in enumerate(picks):
        r = face_ramp(f / max(1, len(motion.frames) - 1))
        pt.pose_frame(motion, f)
        pt.look_at_camera(arm, rig, bust, tuple(v * r for v in pt.HEAD.get(face, (0.0, 0.0, 0.0))))
        pt.hang_hair(arm, rig)
        pt.set_face(pt.face_weights(groups, face, r), blink=0.0, groups=groups)
        for view, cam in (("b", bust), ("w", wide)):
            scene.camera = cam
            pt.render(folder / f"{view}_{k:03d}.png")
    fps = motion.fps / step
    video = OUT / f"{clip}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(folder / "b_%03d.png"),
         "-framerate", str(fps), "-i", str(folder / "w_%03d.png"), "-filter_complex", "hstack",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(video)],
        check=True,
    )
    return video, len(picks)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Revue des gestes de Mika, en vidéo")
    parser.add_argument("clips", nargs="+", help="clip:émotion (gesture_love:love)")
    parser.add_argument("--scale", type=int, default=50, help="taille en pourcentage de %dx%d par vue" % pt.SIZE)
    parser.add_argument("--step", type=int, default=1, help="une image sur N")
    args = parser.parse_args(argv)
    try:
        import addon_utils

        addon_utils.enable("bl_ext.blender_org.vrm", default_set=False, persistent=False)
    except Exception as exc:
        print(f"module VRM indisponible ({exc})")

    pt.dress()
    bust = pt.stage(args.scale)
    wide = wide_camera()
    scene = bpy.context.scene
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"
    scene.eevee.taa_render_samples = 16
    arm = pt.mika()
    rig = al.Rig(arm)
    groups = pt.expression_groups(arm)
    for item in args.clips:
        clip, _, emotion = item.partition(":")
        video, n = render_clip(rig, bust, wide, groups, clip, emotion or "neutral", args.step)
        print(f"[revue] {clip} ({emotion or 'neutral'}) : {n} images → {video}", flush=True)


if __name__ == "__main__":
    main()
