"""Entry point: blender -b --factory-startup --python blender/build_scene.py -- [--out PATH]

Builds BASE_MAPS_BLENDER.blend from data/processed only. Re-running gives the same scene.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bpy  # noqa: E402

from blender import cameras, environment, lighting, render_presets, scene_master, terrain  # noqa: E402
from blender.io_processed import REPO, Heights, load_json  # noqa: E402


def main(out):
    t0 = time.time()
    scene_master.reset_scene()
    scene = bpy.context.scene
    scene.name = "BASE_MAPS_BLENDER"
    cols = scene_master.build_collections(scene)
    geo, ctrl = scene_master.build_master(scene, cols)
    heights = Heights(bpy)
    ter = terrain.build_terrain(cols, ctrl, heights)
    hm = load_json("heightmap.json")
    presets = __import__("json").loads((REPO / "presets" / "cameras.json").read_text(encoding="utf-8"))
    c2 = presets["CAMERA_02"]["cam_xy"]
    center = ((c2[0][0] + c2[-1][0]) / 2, (c2[0][1] + c2[-1][1]) / 2 + 2500)
    env = environment.build_environment(cols, ctrl, heights, ter, center)
    lighting.build_lighting(scene, cols, ctrl, (*hm["bbox_m"], hm["min_m"]))
    rigs = cameras.build_camera_rigs(scene, cols, ctrl, heights, fps=30)
    render_presets.apply_render_preset(scene, "VERTICAL", 30, "final", camera_id="CAMERA_02")
    scene.frame_set(1)
    haze = lighting.calibrate_haze(scene, ctrl)
    print("HAZE_COLOR", haze)
    # Output collection: a marker that records the active output preset.
    mk = bpy.data.objects.new("13_OUTPUT_PRESET", None)
    cols["13_VIDEO_OUTPUT"].objects.link(mk)
    mk["preset"] = scene["render_preset"]
    scene.render.filepath = "//exports/frames/CAMERA_02/"
    for img in bpy.data.images:
        if img.filepath:
            img.filepath = bpy.path.relpath(img.filepath, start=str(Path(out).parent))
    bpy.ops.wm.save_as_mainfile(filepath=str(out), relative_remap=True, compress=True)
    print(f"BUILD_OK {out} in {time.time() - t0:.1f}s; objects={len(bpy.data.objects)} poi={env['poi_count']}")
    for cid, cam in rigs.items():
        print("RIG", cid, cam.name, cam.get("min_clearance_m"), cam.get("disabled_reason"))


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else REPO / "BASE_MAPS_BLENDER.blend"
    main(out.resolve())
