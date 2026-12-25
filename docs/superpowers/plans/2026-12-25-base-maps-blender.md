# BASE_MAPS_BLENDER Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** สร้างระบบ Blender ที่แก้ไขและใช้ซ้ำได้ สำหรับผลิตวิดีโอแผนที่ 3D แนวสารคดีของอำเภอวังสามหมอ จังหวัดอุดรธานี จากข้อมูลภูมิศาสตร์จริงที่ตรวจสอบได้ ใช้ได้หลายตอนโดยไม่ต้องสร้างแผนที่ใหม่

**Architecture:** แบ่งเป็นสองชั้น (1) `pipeline/` เป็น Python ปกติ (ไม่ใช้ bpy) ทำหน้าที่ดาวน์โหลด ตรวจสอบ ฉายพิกัด และแปลงข้อมูลเป็นไฟล์กลางใน `data/processed/` (heightmap PNG 16-bit, GeoJSON หน่วยเมตร, JSON metadata) (2) `blender/` เป็นสคริปต์ที่รันด้วย `blender -b --python` อ่านไฟล์กลางเหล่านี้อย่างเดียว แล้วสร้าง `BASE_MAPS_BLENDER.blend` ทุกครั้งที่ build จะได้ผลเหมือนเดิม การแยกแบบนี้ทำให้ Python ใน Blender ไม่ต้องติดตั้ง rasterio หรือ GDAL

**Tech Stack:** Blender 4.2 LTS (Cycles สำหรับ Final, EEVEE Next สำหรับ Preview, Geometry Nodes), Python 3.11, numpy, rasterio, pyproj, shapely, requests, pytest, FFmpeg

**Spec:** `docs/spec/brief.md` (บรีฟจากผู้ใช้) และแหล่งขอบเขตพื้นที่ https://github.com/GeoThai/boundaries

## Global Constraints

- ชื่อโปรเจกต์และไฟล์หลัก: `BASE_MAPS_BLENDER` / `BASE_MAPS_BLENDER.blend`
- พื้นที่: อำเภอวังสามหมอ รหัส DOPA `4110` (`province_code` `41`) มี 6 ตำบล คือ `411001` หนองกุงทับม้า, `411002` หนองหญ้าไซ, `411003` บะยาว, `411004` ผาสุก, `411005` คำโคกสูง, `411006` วังสามหมอ
- ขอบเขตการปกครอง: GeoThai/boundaries ล็อกไว้ที่ release `v2026.12.7` ผ่าน `https://cdn.jsdelivr.net/gh/GeoThai/boundaries@v2026.12.7/` ต้องไม่ดึงจาก HEAD
- bbox ของอำเภอ 4110 ในข้อมูลชุดนี้: lon 103.3165–103.6681, lat 16.8031–17.2299 (WGS 84) ใช้เป็นค่าคาดหวังในเทสต์
- DEM: Copernicus GLO-30 จาก AWS Open Data (`s3://copernicus-dem-30m/`) ไทล์ `N16_00_E103_00` และ `N17_00_E103_00`
- เส้นทาง น้ำ ป่า ชุมชน: OpenStreetMap ผ่าน Overpass API บันทึกวันที่ดึงข้อมูลไว้ทุกครั้ง
- ระบบพิกัดที่ใช้ทำงาน: UTM zone 48N `EPSG:32648` ให้ 1 Blender unit = 1 เมตร โดย origin ของฉากอยู่ที่ centroid ของอำเภอ 4110
- ห้ามสร้างพิกัด ถนน แม่น้ำ หรือขอบเขตการปกครองขึ้นเองแล้วนำเสนอว่าเป็นข้อมูลจริง ถ้าดึงข้อมูลไม่สำเร็จ pipeline ต้องหยุดพร้อม error ห้ามใช้ข้อมูลแทน
- เครดิตที่ต้องแสดงใน manifest และเอกสาร: "GeoThai, from OCHA COD-AB and the Royal Thai Survey Department" (CC BY 3.0 IGO), "© OpenStreetMap contributors" (ODbL), "Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA"
- Collection 15 ชุด ตั้งชื่อตรงตามนี้: `00_SCENE_MASTER`, `01_GEO_REFERENCE`, `02_TERRAIN_MESH`, `03_MOUNTAIN_SYSTEM`, `04_FOREST_SYSTEM`, `05_WATER_SYSTEM`, `06_ROAD_NETWORK`, `07_URBAN_SETTLEMENT`, `08_POI_LANDMARKS`, `09_ATMOSPHERE_CLOUDS`, `10_LIGHTING_SYSTEM`, `11_CAMERA_RIGS`, `12_ANIMATION_CONTROLS`, `13_VIDEO_OUTPUT`, `14_ASSET_LIBRARY`
- ชื่อ Object: `<COLLECTION_PREFIX>_<TYPE>_<NAME>` เป็น ASCII ตัวพิมพ์ใหญ่ เช่น `06_ROAD_MAJOR`, `11_CAM_01_AERIAL_OVERVIEW` ชื่อภาษาไทยเก็บไว้ใน custom property `name_th`
- กล้อง 8 ตัว: `CAMERA_01` Aerial Overview, `CAMERA_02` High Altitude Flyover, `CAMERA_03` Mountain Descent, `CAMERA_04` River Tracking, `CAMERA_05` Road Following, `CAMERA_06` Location Reveal, `CAMERA_07` Cinematic Orbit, `CAMERA_08` Ground-to-Aerial Transition
- Render preset: VERTICAL 1080×1920 (9:16), LANDSCAPE 1920×1080 (16:9), FPS 24/30/60, โหมด preview/final, พื้นหลังโปร่งใสเป็นตัวเลือก
- ไฟล์ส่งออก: `.blend`, `.glb`, `.fbx`, `.obj`, ลำดับภาพ `.exr`/`.png`, `.mp4` สำหรับ preview, ข้อมูลกล้องเป็น JSON, `asset_manifest.json`, เอกสาร
- Vertical exaggeration ต้องปรับได้ และแยกจากความสูงต้นฉบับ (heightmap ไม่ถูกแก้ไข)
- ห้ามรายงานว่าเสร็จถ้ายังไม่ได้ render จริงและยังไม่ได้เปิดไฟล์ .blend ใหม่เพื่อตรวจ

## Review Focus

1. **AOI คร่อมรอยต่อไทล์ DEM ที่ lat 17°** ต้อง mosaic ทั้งสองไทล์โดยไม่มีรอยต่อหรือแถบ nodata ตรงแนว 17° (เทสต์อยู่ใน Task 3)
2. **DEM มีจุด void/nodata** ต้องเติมค่าด้วยการ interpolate และนับจำนวนจุดที่เติมไว้ใน metadata ห้ามปล่อยให้เป็นค่า -32767 แล้วกลายเป็นหลุมลึก (Task 3)
3. **Overpass ล่ม, timeout หรือได้ผลลัพธ์ว่าง** ต้องหยุดพร้อมข้อความที่บอกว่า layer ไหนล้ม ห้ามเขียนไฟล์ว่างแล้วไปต่อ (Task 4)
4. **ตั้ง exaggeration กลับเป็น 1.0 ต้องได้ความสูงจริงพอดี** ยอดเขาใน Blender ต้องตรงกับค่าสูงสุดของ DEM ภายใน ±1 m และค่า exaggeration ต้องไม่ถูกคูณซ้ำเมื่อ rebuild (Task 7)
5. **ชื่อภาษาไทยต้องผ่านทุกขั้นโดยไม่เพี้ยน** ทั้ง GeoJSON, custom property ใน Blender, manifest และ glb ต้องได้ `วังสามหมอ` ครบทุกตัวอักษร (Task 1, Task 13)

---

## File Structure

```
BASE_MAPS_BLENDER/
├── config/project.toml            # ค่าคงที่ทั้งหมดจาก Global Constraints
├── pipeline/                      # Python ปกติ ไม่ใช้ bpy
│   ├── config.py                  # อ่าน project.toml
│   ├── boundary.py                # ดึงและตรวจสอบขอบเขต GeoThai
│   ├── aoi.py                     # ฉายพิกัด, origin, buffer
│   ├── dem.py                     # ดึง DEM, mosaic, เติม void, heightmap
│   ├── osm.py                     # ดึงและจัดกลุ่มข้อมูล OSM
│   ├── poi.py                     # ตรวจสอบรายการ POI
│   └── run_pipeline.py            # CLI: python -m pipeline.run_pipeline
├── blender/                       # รันใน Blender เท่านั้น
│   ├── io_processed.py            # อ่าน data/processed (stdlib + numpy)
│   ├── scene_master.py            # collections, หน่วย, georef
│   ├── terrain.py                 # terrain mesh, exaggeration, LOD, material
│   ├── environment.py             # น้ำ ถนน ป่า เกษตร ชุมชน ภูเขา POI
│   ├── lighting.py                # ดวงอาทิตย์ ท้องฟ้า หมอก เมฆ color management
│   ├── cameras.py                 # camera rig 8 ตัวและ presets
│   ├── render_presets.py          # preset ขนาด, fps, คุณภาพ
│   ├── export.py                  # glb/fbx/obj, ลำดับภาพ, mp4, กล้อง JSON, manifest
│   ├── build_scene.py             # entry: blender -b --python blender/build_scene.py
│   └── validate_blend.py          # เปิด .blend ใหม่แล้วตรวจ
├── presets/cameras.json, presets/render.json
├── data/raw/ (gitignored), data/processed/, data/poi/poi.csv
├── tests/pipeline/ (pytest), tests/blender/ (unittest ที่รันใน Blender)
├── tests/blender/run_tests.py     # blender -b --factory-startup --python tests/blender/run_tests.py
└── docs/USAGE.md, docs/DATA_SOURCES.md
```

ไฟล์ที่ pipeline ส่งต่อให้ Blender ใช้ (`data/processed/`):
- `aoi.json` เก็บ `{epsg, origin_e, origin_n, bbox_m:[minx,miny,maxx,maxy], buffer_m}`
- `boundary_district.geojson`, `boundary_subdistricts.geojson` เป็นพิกัดเมตรที่ลบ origin แล้ว
- `heightmap.png` (uint16) และ `heightmap.json` เก็บ `{min_m, max_m, width_px, height_px, pixel_size_m, bbox_m, voids_filled, source}`
- `osm_<layer>.geojson` สำหรับ layer `roads_major`, `roads_local`, `waterways`, `water_bodies`, `forest`, `agriculture`, `settlements`, `places` แต่ละไฟล์มี `properties.source` และ `properties.fetched_at` ระดับ FeatureCollection
- `poi.geojson`
- `sources.json` เก็บรายการแหล่งข้อมูลพร้อม url, วันที่, sha256, license

---

### Task 1: Project scaffold และขอบเขตการปกครอง

**Files:**
- Create: `config/project.toml`, `pipeline/config.py`, `pipeline/boundary.py`, `pyproject.toml`, `.gitignore`
- Test: `tests/pipeline/test_boundary.py`

**Interfaces:**
- Produces: `load_config() -> dict`; `fetch_boundaries(cfg) -> tuple[dict, dict]` คืน `(district_fc, subdistricts_fc)` เป็น WGS 84 และเขียน raw ไปที่ `data/raw/geothai/`; `verify_boundaries(district_fc, subdistricts_fc) -> None` ถ้าไม่ผ่านให้ raise `DataIntegrityError`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน** ใช้ fixture `tests/fixtures/geothai_4110.geojson` (ตัดมาจาก v2026.12.7 จริง)

```python
def test_district_identity(district_fc):
    f = district_fc["features"]
    assert len(f) == 1
    assert f[0]["properties"]["code"] == "4110"
    assert f[0]["properties"]["name_th"] == "วังสามหมอ"

def test_district_bbox(district_fc):
    assert bbox(district_fc) == pytest.approx((103.3165, 16.8031, 103.6681, 17.2299), abs=1e-4)

def test_six_subdistricts(subdistricts_fc):
    assert sorted(p["properties"]["code"] for p in subdistricts_fc["features"]) == \
        ["411001", "411002", "411003", "411004", "411005", "411006"]

def test_wrong_release_rejected():
    with pytest.raises(DataIntegrityError):
        verify_boundaries(fc_with_code("4109"), SIX_SUBDISTRICTS)
```

- [ ] **Step 2: รัน `pytest tests/pipeline/test_boundary.py -v`** ต้องได้ FAIL เพราะ import ไม่เจอ
- [ ] **Step 3: เขียน `fetch_boundaries` และ `verify_boundaries`** ดึง `districts.geojson` และ `subdistricts.geojson` จาก URL ที่ล็อก release ไว้ใน config กรอง `code == "4110"` / `district_code == "4110"` เปิดไฟล์แบบ UTF-8 บันทึก sha256 ของไฟล์ที่ดาวน์โหลดลง `sources.json`
- [ ] **Step 4: รันเทสต์อีกครั้ง** ต้องได้ PASS
- [ ] **Step 5: Commit** `git commit -m "pipeline: pinned GeoThai boundaries for district 4110"`

### Task 2: AOI และการฉายพิกัด

**Files:** Create `pipeline/aoi.py` · Test `tests/pipeline/test_aoi.py`

**Interfaces:**
- Consumes: `district_fc`, `subdistricts_fc` จาก Task 1
- Produces: `build_aoi(district_fc, buffer_m: float = 3000) -> Aoi` (dataclass: `epsg, origin_e, origin_n, bbox_m, buffer_m, bbox_wgs84_buffered`); `to_local(fc, aoi) -> dict` คืน GeoJSON เป็นเมตรที่ลบ origin แล้ว; เขียน `aoi.json`, `boundary_district.geojson`, `boundary_subdistricts.geojson`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_epsg(aoi): assert aoi.epsg == 32648
def test_origin_is_centroid(aoi, district_fc):
    c = local_centroid(to_local(district_fc, aoi))
    assert abs(c[0]) < 1 and abs(c[1]) < 1
def test_extent_plausible(aoi):
    w, h = aoi.bbox_m[2]-aoi.bbox_m[0], aoi.bbox_m[3]-aoi.bbox_m[1]
    assert 37_000 + 6_000 < w < 40_000 + 6_000   # ราว 0.35° ที่ lat 17 บวก buffer 2 ข้าง
    assert 47_000 + 6_000 < h < 48_000 + 6_000
def test_roundtrip_wgs84(aoi): assert to_wgs84(to_local_pt((103.5, 17.0), aoi), aoi) == pytest.approx((103.5, 17.0), abs=1e-7)
```

- [ ] **Step 2: รันเทสต์** ต้องได้ FAIL
- [ ] **Step 3: เขียนโค้ด** ใช้ `pyproj.Transformer` แบบ `always_xy=True` และ centroid จาก `shapely`
- [ ] **Step 4: รันเทสต์** ต้องได้ PASS
- [ ] **Step 5: Commit**

### Task 3: DEM เป็น heightmap

**Files:** Create `pipeline/dem.py` · Test `tests/pipeline/test_dem.py`

**Interfaces:**
- Consumes: `Aoi`
- Produces: `fetch_dem_tiles(aoi) -> list[Path]`; `build_heightmap(tiles, aoi, pixel_size_m: float = 30) -> HeightmapMeta` เขียน `heightmap.png` (uint16, ค่าที่ map แบบเส้นตรงจาก `min_m..max_m` ไปเป็น `0..65535`) และ `heightmap.json`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน** ใช้ไทล์สังเคราะห์ขนาดเล็กสองไทล์ใน `tests/fixtures/dem/` (สำหรับเทสต์เท่านั้น ไม่ใช้ใน build)

```python
def test_tiles_selected(aoi): assert {t.name for t in tile_names(aoi)} == {"Copernicus_DSM_COG_10_N16_00_E103_00_DEM", "Copernicus_DSM_COG_10_N17_00_E103_00_DEM"}
def test_no_seam_at_17(meta, arr): assert not np.any(arr == 0) and seam_row_delta(arr, lat=17.0) < 5   # เมตร
def test_voids_filled(meta_with_voids): assert meta_with_voids.voids_filled == 12 and meta_with_voids.min_m > -100
def test_decode_roundtrip(meta, arr): assert decode(arr, meta).max() == pytest.approx(meta.max_m, abs=0.01)
def test_real_relief_sanity():  # @pytest.mark.network
    m = build_real(); assert 150 < m.min_m < 250 and 400 < m.max_m < 800   # ช่วงคร่าว ๆ ของที่ราบสูงโคราชกับเทือกเขาภูพาน ให้ปรับหลังรันจริงครั้งแรกแล้วบันทึกค่าจริงไว้
```

- [ ] **Step 2: รันเทสต์** ต้องได้ FAIL
- [ ] **Step 3: เขียนโค้ด** ใช้ `rasterio.merge.merge`, reproject ไป EPSG:32648 ด้วย bilinear ที่ `pixel_size_m`, เติม void ด้วย `rasterio.fill.fillnodata`, crop ตาม `aoi.bbox_m`
- [ ] **Step 4: รันเทสต์ทั้งแบบ offline และ `-m network`** ต้องได้ PASS แล้วบันทึก min/max จริงลง `docs/DATA_SOURCES.md`
- [ ] **Step 5: Commit**

### Task 4: ชั้นข้อมูล OSM

**Files:** Create `pipeline/osm.py` · Test `tests/pipeline/test_osm.py`

**Interfaces:**
- Consumes: `Aoi.bbox_wgs84_buffered`, `to_local`
- Produces: `fetch_osm(aoi) -> dict[str, dict]` คืน layer เป็น FeatureCollection; `classify(elements) -> dict[str, list]`; เขียน `osm_<layer>.geojson` ให้ครบ 8 layer

กฎการจัดกลุ่ม: `roads_major` = highway ∈ {motorway, trunk, primary, secondary} · `roads_local` = {tertiary, unclassified, residential, track} · `waterways` = waterway ∈ {river, stream, canal} · `water_bodies` = natural=water หรือ landuse=reservoir · `forest` = landuse=forest หรือ natural=wood · `agriculture` = landuse ∈ {farmland, orchard, paddy} · `settlements` = landuse=residential · `places` = place ∈ {town, village, hamlet} (จุด เก็บ `name`, `name:th`)

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน** ใช้ fixture ที่บันทึกคำตอบ Overpass ไว้

```python
def test_classify(): assert set(classify(FIXTURE)) == set(LAYERS) and len(classify(FIXTURE)["roads_major"]) == 3
def test_track_is_local(): assert classify([way(highway="track")])["roads_local"]
def test_empty_response_fails(monkeypatch):
    monkeypatch.setattr(osm, "_overpass", lambda q: {"elements": []})
    with pytest.raises(DataIntegrityError, match="roads_major"): fetch_osm(AOI)
def test_timeout_fails(monkeypatch): ...  # ให้ _overpass raise requests.Timeout แล้วตรวจว่าได้ DataIntegrityError และไม่มีไฟล์ใน processed
def test_provenance(written): assert all("fetched_at" in fc and fc["source"] == "OpenStreetMap" for fc in written.values())
```

- [ ] **Step 2: รันเทสต์** ต้องได้ FAIL
- [ ] **Step 3: เขียนโค้ด** ยิง query ไปที่ `https://overpass-api.de/api/interpreter` ตั้ง `[timeout:180]` retry 2 ครั้ง ถ้า layer ไหนว่างให้นับเป็นความล้มเหลว ยกเว้น layer ที่ตั้งเป็น `optional_layers` ใน config (ค่าเริ่มต้นคือ `settlements`) เขียนไฟล์แบบ atomic คือเขียนไฟล์ชั่วคราวก่อนแล้ว rename
- [ ] **Step 4: รันเทสต์** ต้องได้ PASS
- [ ] **Step 5: Commit**

### Task 5: POI registry และ CLI ของ pipeline

**Files:** Create `pipeline/poi.py`, `pipeline/run_pipeline.py`, `data/poi/poi.csv` (มีแค่ header) · Test `tests/pipeline/test_poi.py`

**Interfaces:**
- Produces: `load_poi(path, aoi) -> dict` ใช้คอลัมน์ CSV `id,name_th,name_en,lat,lon,category,source_url,verified_on`; `python -m pipeline.run_pipeline [--offline]` รัน Task 1–5 แล้วเขียน `sources.json`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_missing_source_rejected(): with pytest.raises(DataIntegrityError): load_poi(csv(row(source_url="")), AOI)
def test_outside_district_rejected(): with pytest.raises(DataIntegrityError, match="outside"): load_poi(csv(row(lat=13.75, lon=100.5)), AOI)
def test_empty_registry_ok(): assert load_poi(HEADER_ONLY, AOI)["features"] == []
def test_cli_offline_writes_all(tmp_path): run(["--offline", "--fixtures"]); assert set(os.listdir(tmp_path)) >= EXPECTED_PROCESSED
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS** ตรวจว่า POI อยู่ใน polygon ของอำเภอบวก buffer
- [ ] **Step 5: Commit**

### Task 6: Scene master และ collections ใน Blender

**Files:** Create `blender/io_processed.py`, `blender/scene_master.py`, `blender/build_scene.py`, `tests/blender/run_tests.py` · Test `tests/blender/test_scene_master.py`

**Interfaces:**
- Produces: `read_processed(root: Path) -> Processed` (dataclass ที่มี aoi, heightmap meta, ชั้น geojson); `ensure_collections(scene) -> dict[str, bpy.types.Collection]`; `setup_scene(scene, processed) -> None` ตั้งหน่วยเป็น metric scale 1.0 และใส่ custom props `geo_epsg`, `geo_origin_e`, `geo_origin_n`, `geo_sources` (JSON) ลงใน `01_GEO_REF_ANCHOR` (Empty); `build(processed_root, out_blend) -> None` เรียก builder ทุกตัวตามลำดับ
- ตัวรันเทสต์: `blender -b --factory-startup --python tests/blender/run_tests.py -- <pattern>` ถ้ามีเทสต์ล้มให้ exit 1

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_fifteen_collections(self): self.assertEqual([c.name for c in bpy.context.scene.collection.children], COLLECTIONS)
def test_idempotent(self): build(FIX, OUT); build(FIX, OUT); self.assertEqual(len(bpy.data.collections), 15)
def test_georef(self): a = bpy.data.objects["01_GEO_REF_ANCHOR"]; self.assertEqual(a["geo_epsg"], 32648)
def test_boundary_curves(self): self.assertEqual(len([o for o in coll("01_GEO_REFERENCE").objects if o.name.startswith("01_BOUNDARY_SUB_")]), 6)
def test_thai_name(self): self.assertEqual(bpy.data.objects["01_BOUNDARY_DISTRICT"]["name_th"], "วังสามหมอ")
```

- [ ] **Step 2: รัน** ต้องได้ FAIL
- [ ] **Step 3: เขียนโค้ด** ทำขอบเขตเป็น curve object (`01_BOUNDARY_DISTRICT`, `01_BOUNDARY_SUB_<code>`) และให้ build ล้าง scene ทั้งหมดก่อนทุกครั้ง
- [ ] **Step 4: รัน** ต้องได้ PASS
- [ ] **Step 5: Commit**

### Task 7: Terrain mesh, exaggeration และ LOD

**Files:** Create `blender/terrain.py` · Test `tests/blender/test_terrain.py`

**Interfaces:**
- Consumes: `Processed.heightmap`
- Produces: `build_terrain(processed, collections) -> bpy.types.Object` ชื่อ `02_TERRAIN_MAIN` เป็น Geometry Nodes ที่ใช้ Grid ตามขนาด `bbox_m` แล้ว Set Position z = `min_m + h*(max_m-min_m) * exaggeration` โดยรับ input ของ node group `TerrainGN` คือ `Vertical Exaggeration` (ค่าเริ่มต้น 1.0) ซึ่งขับด้วย driver จาก `12_CTRL_MASTER["vertical_exaggeration"]`, `LOD Viewport` (เริ่มต้น 256), `LOD Render` (เริ่มต้น 1024 vertices ต่อด้าน); material `MAT_TERRAIN` ผสม texture ตามความชันและความสูง; `03_MOUNTAIN_MASK` เป็น attribute ของจุดที่สูงกว่า percentile 85 สำหรับใช้ใน material และวาง label

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_true_scale(self): set_exag(1.0); self.assertAlmostEqual(eval_max_z("02_TERRAIN_MAIN"), META.max_m, delta=1.0)
def test_exag_linear(self): set_exag(2.0); self.assertAlmostEqual(eval_max_z(...)-META.min_m, 2*(META.max_m-META.min_m), delta=2.0)
def test_exag_not_compounded(self): set_exag(2.0); build(FIX, OUT); self.assertEqual(ctrl()["vertical_exaggeration"], 2.0) ; self.assertAlmostEqual(eval_max_z(...)-META.min_m, 2*(META.max_m-META.min_m), delta=2.0)
def test_extent(self): self.assertAlmostEqual(dims("02_TERRAIN_MAIN").x, META.bbox_m[2]-META.bbox_m[0], delta=META.pixel_size_m)
def test_lod_counts(self): self.assertLessEqual(viewport_verts(), 256**2 * 1.05)
```

- [ ] **Step 2: รัน** ต้องได้ FAIL
- [ ] **Step 3: เขียนโค้ด** โหลด heightmap เป็น image แบบ Non-Color เพื่อไม่ให้ค่าถูกแก้ด้วย gamma ส่วน exaggeration ที่ผู้ใช้ตั้งไว้ใน `.blend` เดิมให้อ่านและเก็บไว้ก่อน rebuild
- [ ] **Step 4: รัน** ต้องได้ PASS
- [ ] **Step 5: Commit**

### Task 8: น้ำ ถนน ชุมชน และ POI ที่วางบนภูมิประเทศ

**Files:** Create `blender/environment.py` (ส่วน vector) · Test `tests/blender/test_vectors.py`

**Interfaces:**
- Consumes: `02_TERRAIN_MAIN`, `Processed.layers`, `Processed.poi`
- Produces: `build_vectors(processed, collections, terrain) -> None` สร้าง `05_WATER_RIVERS` (curve จาก waterways), `05_WATER_BODIES` (mesh พร้อม `MAT_WATER` แบบ glossy+transmission), `06_ROAD_MAJOR`, `06_ROAD_LOCAL` (curve ที่ใช้ GN `DrapeOnTerrain` ซึ่ง raycast ลงพื้นแล้วยกขึ้น +1.5 m), `07_SETTLEMENT_AREAS`, `07_PLACE_LABELS`, `08_POI_<id>` (Empty ที่ใส่ `name_th`, `source_url`) ทุก object เก็บ custom prop `source`

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_counts_match_geojson(self): self.assertEqual(spline_count("06_ROAD_MAJOR"), len(FIX.layers["roads_major"]["features"]))
def test_draped(self): self.assertTrue(all(0.5 < z - terrain_z(x, y) < 3 for x, y, z in sample_evaluated("06_ROAD_MAJOR", 50)))
def test_draped_follows_exag(self): set_exag(2.0); self.test_draped()
def test_source_props(self): self.assertTrue(all("source" in o for o in vector_objects()))
def test_no_poi_ok(self): build(FIX_NO_POI, OUT); self.assertEqual(len(coll("08_POI_LANDMARKS").objects), 0)
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS**
- [ ] **Step 5: Commit**

### Task 9: ป่าและพื้นที่เกษตรด้วย instancing

**Files:** Modify `blender/environment.py` (ส่วน surfaces) · Create `assets/trees/tree_lib.blend` (ต้นไม้ 3 แบบ แต่ละแบบไม่เกิน 5k tris อยู่ใน `14_ASSET_LIBRARY`) · Test `tests/blender/test_surfaces.py`

**Interfaces:**
- Produces: `build_surfaces(processed, collections, terrain) -> None` rasterize polygon ของ `forest` และ `agriculture` เป็น mask image (`MASK_FOREST`, `MASK_AGRI`) ที่ความละเอียดเดียวกับ heightmap; `04_FOREST_SCATTER` เป็น GN ที่ใช้ Distribute Points (density จาก mask, `Tree Density` เริ่มต้น 0.002/m², `Seed`) แล้ว Instance on Points จาก collection `14_ASSET_TREES` และไม่ realize instances; `MAT_TERRAIN` ใช้ `MASK_AGRI` ผสม texture นา/ไร่

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_single_scatter_object(self): self.assertEqual(len(coll("04_FOREST_SYSTEM").objects), 1)
def test_instances_not_realized(self): self.assertGreater(instance_count("04_FOREST_SCATTER"), 1000); self.assertLess(len(bpy.data.objects), 200)
def test_trees_only_in_forest(self): self.assertGreater(fraction_inside(points("04_FOREST_SCATTER"), FIX.layers["forest"]), 0.98)
def test_viewport_density_reduced(self): self.assertLess(instance_count(viewport=True), instance_count(viewport=False) * 0.25)
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS** ใน viewport ให้แสดงเป็น bounds ผ่าน input `Viewport Density Factor` ที่ค่าเริ่มต้น 0.1
- [ ] **Step 5: Commit**

### Task 10: แสงและบรรยากาศ

**Files:** Create `blender/lighting.py` · Test `tests/blender/test_lighting.py`

**Interfaces:**
- Produces: `build_lighting(scene, collections, processed) -> None` สร้าง `10_SUN` (ต่อ driver กับ `12_CTRL_MASTER["sun_elevation_deg"]` ค่าเริ่มต้น 35 และ `"sun_azimuth_deg"` ค่าเริ่มต้น 135), World ใช้ Nishita sky ตั้ง altitude ตาม DEM, `09_ATMOS_VOLUME` (box ครอบ AOI ใช้ Volume Scatter density 0.00002 เพื่อทำ atmospheric perspective), `09_CLOUDS` (volume ที่ทำจาก noise texture ระดับ 1,500–2,500 m มีตัวควบคุม `cloud_coverage`), color management เป็น AgX และ look "Medium High Contrast"

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_agx(self): self.assertEqual(bpy.context.scene.view_settings.view_transform, "AgX")
def test_sun_driver(self): ctrl()["sun_elevation_deg"] = 10; update(); self.assertAlmostEqual(degrees(sun_elevation()), 10, delta=0.1)
def test_test_render_not_black(self): img = render_frame(preset="LANDSCAPE", quality="preview", scale=0.25); self.assertTrue(0.05 < mean_luma(img) < 0.85)
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS**
- [ ] **Step 5: Commit**

### Task 11: Camera rig และ presets

**Files:** Create `blender/cameras.py`, `presets/cameras.json` · Test `tests/blender/test_cameras.py`

**Interfaces:**
- Consumes: terrain, `05_WATER_RIVERS`, `06_ROAD_MAJOR`, POI
- Produces: `build_camera_rigs(scene, collections, presets: dict) -> dict[str, bpy.types.Object]`; ใน `11_CAMERA_RIGS` มีชุดของแต่ละกล้องคือ `11_CAM_NN_<NAME>` (camera), `11_TGT_NN` (Empty ที่ใช้ Track To), `11_PATH_NN` (Bezier curve ที่ใช้ Follow Path ใช้ `eval_time` ที่ทำ keyframe แบบ Bezier ease); `apply_camera_preset(cam_id: str, preset: dict) -> None` ตั้ง `focal_mm`, `dof_enabled`, `fstop`, `duration_s`, `path_source`; `path_source` เลือกได้จาก `orbit` (วงกลมรอบ origin), `river` (offset จากแม่น้ำสายที่ยาวที่สุด), `road` (ถนนสาย major ที่ยาวที่สุด), `poi:<id>`, `descent` (จากความสูง 6,000 m ลงไปที่จุดสูงสุด), `ground_to_aerial` ส่วน `12_CTRL_MASTER` เป็นที่รวม custom props ทั้งหมดที่ใช้ควบคุม

ค่าเริ่มต้นใน `presets/cameras.json`: CAM_01 orbit สูง 15,000 m 35 mm · CAM_02 ทางตรงยาว 4,000 m 24 mm · CAM_03 descent 50 mm · CAM_04 river สูง 400 m 35 mm · CAM_05 road สูง 250 m 28 mm · CAM_06 poi ถ้าไม่มี POI ให้ใช้ `places` ที่ชื่อ `วังสามหมอ` แทน 85 mm DOF f/4 · CAM_07 orbit รัศมี 8,000 m 50 mm · CAM_08 ground_to_aerial จาก 30 m ถึง 3,000 m 24 mm

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_eight_cameras(self): self.assertEqual(sorted(c.name[:9] for c in cams()), [f"11_CAM_0{i}" for i in range(1, 9)])
def test_never_below_terrain(self): self.assertTrue(all(min_clearance(c, every=5) > 20 for c in cams()))
def test_target_visible(self): self.assertTrue(all(target_in_frame(c, frames=(start, mid, end)) for c in cams()))
def test_smooth(self): self.assertTrue(all(max_accel(c) < ACCEL_LIMIT for c in cams()))
def test_preset_roundtrip(self): apply_camera_preset("CAMERA_06", {"focal_mm": 135}); self.assertEqual(cam("06").data.lens, 135)
def test_river_cam_without_rivers(self): build(FIX_NO_RIVERS, OUT); self.assertTrue(cam("04")["disabled_reason"])
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS** ถ้าไม่มีข้อมูลที่ต้องใช้ ให้ปิดกล้องตัวนั้นและบันทึก `disabled_reason` ห้ามสร้างเส้นทางขึ้นเอง
- [ ] **Step 5: Commit**

### Task 12: Render presets

**Files:** Create `blender/render_presets.py`, `presets/render.json` · Test `tests/blender/test_render_presets.py`

**Interfaces:**
- Produces: `apply_render_preset(scene, orientation: Literal["VERTICAL","LANDSCAPE"], fps: Literal[24,30,60], quality: Literal["preview","final"], transparent: bool = False, frame_range: tuple[int,int] | None = None) -> None` แบบ preview ใช้ EEVEE ที่ 50% resolution 16 samples ส่วน final ใช้ Cycles ที่ 100% 256 samples พร้อม OpenImageDenoise เปิด persistent data และ `max_bounces` 6; ถ้าตั้ง transparent ให้ `film_transparent` เป็น True และ output เป็น PNG RGBA; `12_CTRL_MASTER["low_resource"]` ทำให้ final ลดเหลือ 128 samples และใช้ tile 1024
- กล้องปรับ sensor fit ตาม orientation ทำให้ CAM ตัวเดิมใช้ได้ทั้ง 9:16 และ 16:9

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_vertical(self): apply_render_preset(S, "VERTICAL", 30, "final"); self.assertEqual((S.render.resolution_x, S.render.resolution_y, S.render.fps), (1080, 1920, 30))
def test_landscape(self): apply_render_preset(S, "LANDSCAPE", 24, "final"); self.assertEqual((S.render.resolution_x, S.render.resolution_y), (1920, 1080))
def test_frame_range_from_duration(self): apply_render_preset(S, "LANDSCAPE", 60, "preview"); self.assertEqual(S.frame_end - S.frame_start + 1, 60 * cam_duration_s())
def test_transparent_forces_rgba(self): apply_render_preset(S, "VERTICAL", 24, "final", transparent=True); self.assertEqual(S.render.image_settings.color_mode, "RGBA")
def test_bad_fps(self): self.assertRaises(ValueError, apply_render_preset, S, "VERTICAL", 25, "final")
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS**
- [ ] **Step 5: Commit**

### Task 13: Export pipeline สำหรับ Genspark

**Files:** Create `blender/export.py` · Test `tests/blender/test_export.py`

**Interfaces:**
- Produces: `export_all(out_dir: Path, cams: list[str], orientation, fps, quality) -> Path` คืน path ของ manifest โดยสร้างโครงสร้างนี้

```
exports/<YYYYMMDD>_<orientation>_<fps>/
  BASE_MAPS_BLENDER.blend
  geometry/terrain.glb, terrain.fbx, terrain.obj   (decimated LOD ไม่เกิน 500k tris)
  geometry/vectors.glb                             (ถนน น้ำ ขอบเขต)
  frames/CAMERA_NN/####.exr (final) หรือ ####.png (preview)
  preview/CAMERA_NN.mp4                            (ffmpeg H.264 yuv420p CRF 18)
  camera/CAMERA_NN.json   {fps, frames:[{frame, loc, rot_quat, focal_mm, fstop}], epsg, origin}
  asset_manifest.json     {project, built_at, blender_version, git_sha, sources[], credits[], files:[{path, sha256, bytes, kind}]}
  CREDITS.txt
```

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_manifest_lists_every_file(self): m = export_all(TMP, ["CAMERA_01"], "LANDSCAPE", 24, "preview"); self.assertEqual(set(f["path"] for f in load(m)["files"]), files_on_disk(TMP) - {"asset_manifest.json"})
def test_hashes(self): self.assertTrue(all(sha256(p) == f["sha256"] for p, f in manifest_files()))
def test_glb_reimports_with_thai(self): self.assertEqual(reimport_glb("vectors.glb")["01_BOUNDARY_DISTRICT"]["name_th"], "วังสามหมอ")
def test_mp4_probe(self): self.assertEqual(ffprobe("preview/CAMERA_01.mp4")[:3], (1920, 1080, 24))
def test_camera_json_frames(self): self.assertEqual(len(load("camera/CAMERA_01.json")["frames"]), frame_count())
def test_credits(self): self.assertTrue(all(c in read("CREDITS.txt") for c in REQUIRED_CREDITS))
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS** ตอน export glTF ต้องเปิด `export_extras=True` เพื่อให้ custom props ติดไปด้วย และถ้าไม่มี `ffmpeg` ใน PATH ต้องหยุดพร้อม error ที่ชัดเจน
- [ ] **Step 5: Commit**

### Task 14: Validation จากไฟล์ที่เปิดใหม่และเอกสาร

**Files:** Create `blender/validate_blend.py`, `docs/USAGE.md`, `docs/DATA_SOURCES.md`, `Makefile` · Test `tests/blender/test_validate.py`

**Interfaces:**
- Produces: `validate(blend_path) -> Report` ให้โหลดด้วย `bpy.ops.wm.open_mainfile` ในโปรเซสใหม่ แล้วตรวจ collections 15 ชุด, georef props, ช่วง z ของ terrain ที่ exag=1, กล้อง 8 ตัว (ตัวที่ disabled ต้องมีเหตุผลกำกับ), ไม่มี missing image ใน `bpy.data.images`, render เฟรมกลางของ CAM_01 แบบ preview ได้และไม่ดำ, จำนวน object ไม่เกิน 300; Makefile มี target `pipeline`, `build`, `test`, `validate`, `export`, `all`
- `docs/USAGE.md` ต้องอธิบายวิธีเปลี่ยน exaggeration, เพิ่ม POI (พร้อม source_url), สลับ 9:16 กับ 16:9, render ตอนใหม่จาก scene เดิม และนำผลไปใช้ใน Genspark AI Design (นำเข้า mp4/PNG sequence และ glb)

- [ ] **Step 1: เขียนเทสต์ที่ยังไม่ผ่าน**

```python
def test_clean_build_validates(self): self.assertTrue(validate(OUT).ok)
def test_detects_missing_collection(self): self.assertIn("07_URBAN_SETTLEMENT", validate(remove_collection(OUT, "07_URBAN_SETTLEMENT")).errors[0])
def test_detects_missing_texture(self): self.assertFalse(validate(break_image_path(OUT)).ok)
```

- [ ] **Step 2–4: รันให้ FAIL แล้วเขียนโค้ดจน PASS**
- [ ] **Step 5: End-to-end ด้วยข้อมูลจริง** รัน `make all` (`pipeline` ต่อด้วย `build`, `validate` และ `export` แบบ LANDSCAPE 24 preview ของ CAMERA_01–08 แล้ว VERTICAL 30 final ของ CAMERA_01) ผลที่ต้องได้คือ validate ผ่าน, manifest ครบทุกไฟล์ และนำ mp4 ทั้ง 8 ไฟล์ไปเปิดดูจริง
- [ ] **Step 6: Commit** `git commit -m "validation, docs, end-to-end build"`
