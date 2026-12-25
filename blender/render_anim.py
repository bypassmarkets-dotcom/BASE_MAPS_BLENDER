"""Render a frame range of the active preset to PNG frames.

blender -b BASE_MAPS_BLENDER.blend --python blender/render_anim.py -- --start 1 --end 300 \
    --out renders/flyover_vertical/frame_ --samples 16
"""
import argparse
import sys
import time

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--start", type=int, default=1)
ap.add_argument("--end", type=int, default=300)
ap.add_argument("--out", required=True)
ap.add_argument("--samples", type=int, default=16)
ap.add_argument("--bounces", type=int, default=3)
ap.add_argument("--device", default="CPU", help="CPU, or GPU (uses OPTIX, then CUDA; e.g. Colab T4/A100)")
a = ap.parse_args(argv)

sc = bpy.context.scene
if a.device == "GPU":
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "CUDA", "HIP", "METAL"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type == backend]
        if gpus:
            for d in prefs.devices:
                d.use = d.type == backend
            sc.cycles.device = "GPU"
            print("GPU", backend, [d.name for d in gpus])
            break
    else:
        print("GPU requested but none found; rendering on CPU")
sc.cycles.samples = a.samples
sc.cycles.max_bounces = a.bounces
sc.cycles.adaptive_threshold = 0.05
sc.render.use_persistent_data = True
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_depth = "8"
sc.render.use_overwrite = False  # resumable
sc.frame_start, sc.frame_end = a.start, a.end
sc.render.filepath = a.out
t = time.time()
bpy.ops.render.render(animation=True)
print(f"ANIM_OK {a.start}-{a.end} {time.time() - t:.1f}s")
