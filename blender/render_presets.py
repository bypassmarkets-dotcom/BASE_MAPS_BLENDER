"""VERTICAL / LANDSCAPE, 24/30/60 fps, preview / final, optional transparency."""
import json

import bpy

from blender.io_processed import REPO

CFG = json.loads((REPO / "presets" / "render.json").read_text())


def apply_render_preset(scene, orientation, fps, quality, transparent=False, frame_range=None,
                        camera_id=None, samples=None, device="CPU"):
    if orientation not in CFG["orientations"]:
        raise ValueError(f"orientation must be one of {list(CFG['orientations'])}")
    if fps not in CFG["fps"]:
        raise ValueError(f"fps must be one of {CFG['fps']}")
    if quality not in ("preview", "final"):
        raise ValueError("quality must be preview or final")
    q = CFG[quality]
    r = scene.render
    r.resolution_x, r.resolution_y = CFG["orientations"][orientation]
    r.resolution_percentage = q["percentage"]
    r.fps, r.fps_base = fps, 1.0
    r.engine = "CYCLES"
    cy = scene.cycles
    cy.device = device
    ctrl = bpy.data.objects.get("12_CTRL_MASTER")
    low = bool(ctrl and ctrl.get("low_resource"))
    cy.samples = samples or (q.get("low_resource_samples", q["samples"]) if low else q["samples"])
    cy.use_denoising = True
    cy.denoiser = "OPENIMAGEDENOISE"
    cy.use_adaptive_sampling = True
    cy.max_bounces = q.get("max_bounces", 4)
    cy.volume_bounces = 0
    cy.transparent_max_bounces = 4
    cy.tile_size = 1024 if low else 2048
    r.use_persistent_data = True
    r.film_transparent = True  # sky is composited back from the Environment pass unless transparent
    if scene.node_tree and "SKY_SWITCH" in scene.node_tree.nodes:
        scene.node_tree.nodes["SKY_SWITCH"].check = not transparent
    img = r.image_settings
    img.file_format = "PNG"
    img.color_mode = "RGBA" if transparent else "RGB"
    img.color_depth = "8" if quality == "preview" else "16"
    if quality == "final" and not transparent:
        img.file_format = "PNG"
    if camera_id:
        from blender.cameras import retime
        cam = next(o for o in bpy.data.objects if o.get("camera_id") == camera_id)
        frames = retime(cam, fps)
        scene.camera = cam
        if frame_range is None:
            frame_range = (1, frames)
    if frame_range:
        scene.frame_start, scene.frame_end = frame_range
    scene["render_preset"] = json.dumps({"orientation": orientation, "fps": fps, "quality": quality,
                                         "transparent": transparent, "camera": camera_id})
    return scene
