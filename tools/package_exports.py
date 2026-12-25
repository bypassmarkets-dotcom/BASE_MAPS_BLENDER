#!/usr/bin/env python3
"""Package a rendered flyover for Genspark AI Design.

python3 tools/package_exports.py --out exports/20261225_VERTICAL_30 --cam CAMERA_02 \
    --frames renders/flyover_vertical --fps 30 --size 1080x1920

Adds to --out (next to what blender/export.py wrote):
  frames/CAMERA_NN/####.png        rendered sequence
  preview/CAMERA_NN.mp4            H.264 yuv420p CRF 18 (+faststart)
  stills/                          key frames as PNG (first, middle, last) + contact sheet
  data/                            GeoJSON layers, heightmap/landcover/satellite rasters, sources.json
  presets/                         cameras.json, render.json
  CREDITS.txt, asset_manifest.json (sha256 of every file)
"""
import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KIND = {".png": "image", ".jpg": "image", ".mp4": "video", ".glb": "geometry", ".fbx": "geometry",
        ".obj": "geometry", ".mtl": "geometry", ".json": "data", ".geojson": "vector", ".blend": "blender",
        ".txt": "text", ".md": "text"}


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def probe(mp4):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                        "stream=width,height,r_frame_rate,nb_read_frames,codec_name,pix_fmt:format=duration",
                        "-of", "json", str(mp4)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cam", default="CAMERA_02")
    ap.add_argument("--frames", required=True)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--expect", type=int, default=300)
    a = ap.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found in PATH: install it (apt-get install ffmpeg) and re-run")
    out = Path(a.out).resolve()
    w, h = map(int, a.size.split("x"))

    src = sorted(Path(a.frames).glob("frame_*.png"))
    if len(src) != a.expect:
        sys.exit(f"expected {a.expect} frames, found {len(src)}")
    fdir = out / "frames" / a.cam
    fdir.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(src, 1):
        shutil.copy2(p, fdir / f"{i:04d}.png")

    (out / "preview").mkdir(exist_ok=True)
    mp4 = out / "preview" / f"{a.cam}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(a.fps), "-i", str(fdir / "%04d.png"),
                    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(mp4)], check=True)
    info = probe(mp4)
    st = info["streams"][0]
    got = (st["width"], st["height"], st["r_frame_rate"], int(st["nb_read_frames"]))
    want = (w, h, f"{a.fps}/1", a.expect)
    if got != want:
        sys.exit(f"mp4 probe mismatch: {got} != {want}")

    sdir = out / "stills"
    sdir.mkdir(exist_ok=True)
    n = len(src)
    picks = {"start": 1, "middle": (n + 1) // 2, "end": n}
    for k, f in picks.items():
        shutil.copy2(fdir / f"{f:04d}.png", sdir / f"{a.cam}_{k}_f{f:04d}.png")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf",
                    f"select='not(mod(n\\,{max(1, n // 12)}))',scale=270:-1,tile=6x2:padding=6:color=white",
                    "-frames:v", "1", str(sdir / f"{a.cam}_contact_sheet.png")], check=True)

    ddir = out / "data"
    ddir.mkdir(exist_ok=True)
    for p in sorted((ROOT / "data/processed").iterdir()):
        shutil.copy2(p, ddir / p.name)
    pdir = out / "presets"
    pdir.mkdir(exist_ok=True)
    for p in ("cameras.json", "render.json"):
        shutil.copy2(ROOT / "presets" / p, pdir / p)

    sources = json.loads((ROOT / "data/processed/sources.json").read_text())
    credits = []
    for s in sources:
        c = f"{s['attribution']} — licence: {s['license']}"
        if c not in credits:
            credits.append(c)
    (out / "CREDITS.txt").write_text(
        "BASE_MAPS_BLENDER — Wang Sam Mo District (อำเภอวังสามหมอ), Udon Thani, Thailand\n\n"
        "Data credits (must accompany any published use):\n" + "".join(f"- {c}\n" for c in credits) +
        "\nCopernicus DEM disclaimer: " + sources[0].get("disclaimer", "") + "\n"
        "\nOpenStreetMap data is available under the Open Database License: https://www.openstreetmap.org/copyright\n"
        "Rendered with Blender (GPL) — https://www.blender.org\n", encoding="utf-8")

    stats = json.loads((ROOT / "data/processed/terrain_stats.json").read_text())
    git_sha = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    files = []
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.name != "asset_manifest.json":
            files.append({"path": p.relative_to(out).as_posix(), "sha256": sha256(p), "bytes": p.stat().st_size,
                          "kind": KIND.get(p.suffix.lower(), "other")})
    manifest = {
        "project": "BASE_MAPS_BLENDER", "area": "อำเภอวังสามหมอ จังหวัดอุดรธานี (Wang Sam Mo, Udon Thani, TH)",
        "built_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "blender_version": "4.2.9 LTS", "git_sha": git_sha or None,
        "deliverable": {"camera": a.cam, "orientation": "VERTICAL 9:16", "width": w, "height": h, "fps": a.fps,
                        "frames": n, "duration_s": round(float(info["format"]["duration"]), 3),
                        "video": f"preview/{a.cam}.mp4", "codec": st["codec_name"], "pix_fmt": st["pix_fmt"]},
        "terrain": stats, "sources": sources, "credits": credits,
        "genspark_notes": "Import preview/*.mp4 (or frames/ PNG sequence) as the base video layer; stills/ for "
                          "thumbnails/backgrounds; geometry/*.glb for 3D; camera/*.json for matching overlays. "
                          "camera JSON is in scene metres at the render's vertical exaggeration; terrain.glb is true "
                          "scale (exaggeration 1.0) — scale its Z by the exaggeration to match the cameras.",
        "files": files,
    }
    (out / "asset_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print("PACKAGE_OK", out, len(files), "files", got)


if __name__ == "__main__":
    main()
