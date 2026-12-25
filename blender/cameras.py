"""Eight reusable camera rigs: Bezier path + Follow Path, target empty + Track To."""
import json
import math

import bpy
import numpy as np

from blender.io_processed import REPO, lines, load_json
from blender.scene_master import link

PRESETS = REPO / "presets" / "cameras.json"
MIN_CLEARANCE_M = 20.0


class Ground:
    """Scene-space ground height (with exaggeration) from the real DEM."""

    def __init__(self, heights, ctrl):
        self.h = heights
        self.exag = float(ctrl["exaggeration"])
        self.base = float(ctrl["exaggeration_base_m"])

    def z(self, x, y):
        return self.base + (self.h.z(x, y) - self.base) * self.exag


def _curve(name, pts, col):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.path_duration = 1000
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(pts) - 1)
    for bp, p in zip(sp.bezier_points, pts):
        bp.co = p
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    ob = bpy.data.objects.new(name, cu)
    link(ob, col)
    ob.hide_render = True
    return ob


def _follow(obj, path, start, end):
    c = obj.constraints.new("FOLLOW_PATH")
    c.target = path
    c.use_fixed_location = True
    c.use_curve_follow = False
    for f, v in ((start, 0.0), (end, 1.0)):
        c.offset_factor = v
        c.keyframe_insert("offset_factor", frame=f)
    fcu = obj.animation_data.action.fcurves.find(f'constraints["{c.name}"].offset_factor')
    for k in fcu.keyframe_points:
        k.interpolation = "BEZIER"
        k.handle_left_type = k.handle_right_type = "AUTO_CLAMPED"
    return c


def _smooth_line(pts, n):
    pts = np.asarray(pts, dtype=float)
    seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts[:, :2], axis=0), axis=1))]
    t = np.linspace(0, seg[-1], n)
    return np.stack([np.interp(t, seg, pts[:, i]) for i in range(pts.shape[1])], axis=1)


def _longest(fc, pred):
    best, blen = None, 0
    for p, c in lines(fc):
        if not pred(p):
            continue
        a = np.asarray(c)[:, :2]
        ln = float(np.linalg.norm(np.diff(a, axis=0), axis=1).sum())
        if ln > blen:
            best, blen = (p, a), ln
    return best, blen


def _subpath(a, length, center=None):
    """Window of `length` metres along a polyline, centred on the point nearest `center`."""
    seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(a, axis=0), axis=1))]
    mid = seg[-1] / 2 if center is None else seg[np.argmin(np.linalg.norm(a - center, axis=1))]
    s0 = max(0.0, min(mid - length / 2, seg[-1] - length))
    t = np.linspace(s0, min(seg[-1], s0 + length), 12)
    return np.stack([np.interp(t, seg, a[:, 0]), np.interp(t, seg, a[:, 1])], axis=1)


def plan_paths(cid, p, g):
    """Return (cam_pts Nx3, tgt_pts Mx3) in scene metres, or raise ValueError(reason)."""
    src = p["path_source"]
    if src == "orbit":
        r, alt, arc = p["radius_m"], p["altitude_m"], math.radians(p["arc_deg"])
        a = np.linspace(math.radians(200), math.radians(200) + arc, 9)
        cam = np.stack([r * np.cos(a), r * np.sin(a), np.full_like(a, alt)], 1)
        tgt = np.array([[0, -2000, g.z(0, -2000)], [0, -2000, g.z(0, -2000)]])
        return cam, tgt
    if src == "waypoints":
        cxy = np.array(p["cam_xy"], float)
        cz = g.z(cxy[:, 0], cxy[:, 1]) + np.array(p["cam_agl_m"], float)
        txy = np.array(p["tgt_xy"], float)
        return np.c_[cxy, cz], np.c_[txy, g.z(txy[:, 0], txy[:, 1])]
    if src == "descent":
        st = load_json("terrain_stats.json")["district_peak"]
        px, py = st["x"], st["y"]
        pz = g.z(px, py)
        sx, sy = px - p["approach_m"] * 0.8, py - p["approach_m"] * 0.6
        t = np.linspace(0, 1, 8)
        ease = t * t * (3 - 2 * t)
        x = sx + (px - 2500 - sx) * t
        y = sy + (py - 1800 - sy) * t
        z = p["start_alt_m"] + (pz + p["end_agl_m"] - p["start_alt_m"]) * ease
        return np.c_[x, y, z], np.array([[px, py, pz], [px, py, pz]])
    if src in ("river", "road"):
        fc = load_json("osm_waterways.geojson" if src == "river" else "osm_roads_major.geojson")
        pred = (lambda q: q.get("waterway") == "river") if src == "river" else (lambda q: q.get("highway") == "primary")
        best, blen = _longest(fc, pred)
        if not best:
            raise ValueError(f"no OSM {src} in the AOI")
        length = p["speed_mps"] * p["duration_s"]
        a = _subpath(best[1], length + 600, center=np.array([0.0, -8000.0]))
        cam2 = _smooth_line(a[:-3], 10)
        tgt2 = _smooth_line(a[3:], 10)
        side = np.array([-250.0, -250.0])
        cam = np.c_[cam2 + side, g.z(cam2[:, 0] + side[0], cam2[:, 1] + side[1]) + p["agl_m"]]
        tgt = np.c_[tgt2, g.z(tgt2[:, 0], tgt2[:, 1])]
        return cam, tgt
    if src.startswith("poi:"):
        places = load_json("osm_places.geojson")
        cands = [f for f in places["features"] if f["properties"].get("place") == "town"
                 and "วังสามหมอ" in (f["properties"].get("name:th", "") + f["properties"].get("name", ""))]
        if not cands:
            raise ValueError("no OSM place=town named วังสามหมอ")
        x, y = cands[0]["geometry"]["coordinates"]
        tz = g.z(x, y)
        d = np.linspace(p["start_dist_m"], p["end_dist_m"], 6)
        ang = math.radians(225)
        cam = np.stack([x + d * math.cos(ang), y + d * math.sin(ang), tz + p["agl_m"] * d / d[0]], 1)
        return cam, np.array([[x, y, tz], [x, y, tz]])
    if src == "ground_to_aerial":
        places = load_json("osm_places.geojson")
        f = next(f for f in places["features"] if f["properties"].get("place") == "town"
                 and "วังสามหมอ" in (f["properties"].get("name:th", "") + f["properties"].get("name", "")))
        x, y = f["geometry"]["coordinates"]
        t = np.linspace(0, 1, 8)
        ease = t * t * (3 - 2 * t)
        cx, cy = x - 2500 + 1500 * t, y - 2500 + 1500 * t
        cz = g.z(cx, cy) + p["start_agl_m"] + (p["end_agl_m"] - p["start_agl_m"]) * ease
        tx, ty = np.array([x + 1500, x + 6000]), np.array([y + 1500, y + 6000])
        return np.c_[cx, cy, cz], np.c_[tx, ty, g.z(tx, ty)]
    raise ValueError(f"unknown path_source {src}")


def clearance(cam_obj, g, scene, every=5):
    worst = 1e9
    for f in range(scene.frame_start, scene.frame_end + 1, every):
        scene.frame_set(f)
        x, y, z = cam_obj.matrix_world.translation
        worst = min(worst, z - float(g.z([x], [y])[0]))
    return worst


def build_camera_rigs(scene, cols, ctrl, heights, fps=30):
    presets = json.loads(PRESETS.read_text(encoding="utf-8"))
    g = Ground(heights, ctrl)
    col = cols["11_CAMERA_RIGS"]
    rigs = {}
    for cid, p in presets.items():
        nn = cid[-2:]
        cam_d = bpy.data.cameras.new(f"11_CAM_{nn}_{p['name']}")
        cam_d.lens = p["focal_mm"]
        cam_d.sensor_fit = "AUTO"
        cam_d.sensor_width = 36.0
        cam_d.clip_start = 5.0
        cam_d.clip_end = 400000.0
        cam = bpy.data.objects.new(f"11_CAM_{nn}_{p['name']}", cam_d)
        link(cam, col)
        cam["camera_id"] = cid
        cam["preset"] = json.dumps(p, ensure_ascii=False)
        tgt = bpy.data.objects.new(f"11_TGT_{nn}", None)
        tgt.empty_display_type = "SPHERE"
        tgt.empty_display_size = 80
        link(tgt, col)
        try:
            cpts, tpts = plan_paths(cid, p, g)
        except ValueError as exc:
            cam["disabled_reason"] = str(exc)
            rigs[cid] = cam
            continue
        frames = int(round(p["duration_s"] * fps))
        path = _curve(f"11_PATH_{nn}", [tuple(map(float, v)) for v in cpts], col)
        tpath = _curve(f"11_TGTPATH_{nn}", [tuple(map(float, v)) for v in tpts], col)
        _follow(cam, path, 1, frames)
        _follow(tgt, tpath, 1, frames)
        tr = cam.constraints.new("TRACK_TO")
        tr.target = tgt
        tr.track_axis = "TRACK_NEGATIVE_Z"
        tr.up_axis = "UP_Y"
        cam_d.dof.use_dof = bool(p["dof_enabled"])
        cam_d.dof.focus_object = tgt
        cam_d.dof.aperture_fstop = p["fstop"]
        cam["duration_s"] = p["duration_s"]
        rigs[cid] = cam
    scene.frame_start, scene.frame_end = 1, int(round(10 * fps))
    for cid, cam in rigs.items():
        if "disabled_reason" in cam:
            continue
        c = clearance(cam, g, scene)
        cam["min_clearance_m"] = c
        if c < MIN_CLEARANCE_M:
            path = cam.constraints["Follow Path"].target
            for bp in path.data.splines[0].bezier_points:
                bp.co.z += MIN_CLEARANCE_M - c + 30
                bp.handle_left.z += MIN_CLEARANCE_M - c + 30
                bp.handle_right.z += MIN_CLEARANCE_M - c + 30
            cam["min_clearance_m"] = clearance(cam, g, scene)
    scene.frame_set(1)
    return rigs


def retime(cam, fps):
    """Re-key a rig so its duration_s holds at a new fps."""
    frames = int(round(cam["duration_s"] * fps))
    objs = [cam, cam.constraints["Track To"].target]
    for ob in objs:
        fcu = ob.animation_data.action.fcurves.find('constraints["Follow Path"].offset_factor')
        ks = fcu.keyframe_points
        ks[0].co.x, ks[-1].co.x = 1, frames
        ks[-1].handle_left.x = frames - (frames - 1) / 3
        ks[0].handle_right.x = 1 + (frames - 1) / 3
        fcu.update()
    return frames


def apply_camera_preset(cam_id, preset):
    cam = next(o for o in bpy.data.objects if o.get("camera_id") == cam_id)
    if "focal_mm" in preset:
        cam.data.lens = preset["focal_mm"]
    if "dof_enabled" in preset:
        cam.data.dof.use_dof = bool(preset["dof_enabled"])
    if "fstop" in preset:
        cam.data.dof.aperture_fstop = preset["fstop"]
    if "duration_s" in preset:
        cam["duration_s"] = preset["duration_s"]
    return cam
