# ROLE: SENIOR BLENDER 3D GEO-SPATIAL ARTIST & CINEMATIC ENVIRONMENT ENGINEER

สร้างโปรเจกต์ Blender ชื่อ `BASE_MAPS_BLENDER` เพื่อเป็นระบบต้นแบบสำหรับผลิตวิดีโอแผนที่ 3D Cinematic ใน Genspark AI Design

## PROJECT OBJECTIVE

สร้างแผนที่ภูมิประเทศ 3D ของอำเภอวังสามหมอ จังหวัดอุดรธานี ประเทศไทย ให้มีความสมจริงระดับ Documentary / Cinematic Geography โดยต้องเป็น Blender Project ที่แก้ไขได้จริง นำกลับมาใช้ซ้ำได้ และรองรับการสร้างวิดีโอหลายตอน

ไม่ใช่เพียงภาพ Render สำเร็จรูป

## 1. GEOGRAPHIC FOUNDATION

กำหนดพื้นที่หลัก:
- Wang Sam Mo District, Udon Thani, Thailand
- สร้างขอบเขตพื้นที่อำเภอเป็น Geographic Reference
- รองรับข้อมูล DEM / Elevation / Terrain
- สร้างภูมิประเทศ ภูเขา ป่าไม้ พื้นที่เกษตรกรรม และแหล่งน้ำ
- รองรับถนนสายหลัก ถนนท้องถิ่น และชุมชน
- รองรับการเพิ่ม POI และพิกัดสถานที่สำคัญ

ใช้ข้อมูลภูมิศาสตร์จริงจากแหล่งข้อมูลที่ตรวจสอบได้ เช่น OpenStreetMap, SRTM, Copernicus DEM หรือแหล่งข้อมูลภาครัฐ

ห้ามสร้างข้อมูลพิกัด ถนน แม่น้ำ หรือขอบเขตการปกครองขึ้นเองแล้วนำเสนอว่าเป็นข้อมูลจริง

## 2. BLENDER SCENE ARCHITECTURE

สร้าง Collection แยกตามระบบ:

BASE_MAPS_BLENDER/
├── 00_SCENE_MASTER
├── 01_GEO_REFERENCE
├── 02_TERRAIN_MESH
├── 03_MOUNTAIN_SYSTEM
├── 04_FOREST_SYSTEM
├── 05_WATER_SYSTEM
├── 06_ROAD_NETWORK
├── 07_URBAN_SETTLEMENT
├── 08_POI_LANDMARKS
├── 09_ATMOSPHERE_CLOUDS
├── 10_LIGHTING_SYSTEM
├── 11_CAMERA_RIGS
├── 12_ANIMATION_CONTROLS
├── 13_VIDEO_OUTPUT
└── 14_ASSET_LIBRARY

ใช้ชื่อ Object และ Collection ให้เป็นมาตรฐาน สามารถค้นหาและแก้ไขได้ง่าย

## 3. TERRAIN & ENVIRONMENT

สร้างภูมิประเทศแบบ 3D:
- Realistic elevation displacement
- Natural mountain formations
- Forest coverage
- Agricultural land
- River and water systems
- Terrain texture blending
- Natural atmospheric depth

รักษาสัดส่วนภูมิประเทศตามข้อมูลจริง

ปรับ Vertical Exaggeration ได้ โดยต้องแยกจากข้อมูลระดับความสูงต้นฉบับ

## 4. CINEMATIC VISUAL SYSTEM

กำหนด Art Direction:

Style: Geospatial Cinematic Documentary

Visual Reference:
- Google Earth Studio cinematic flyover
- National Geographic aerial documentary
- Realistic satellite terrain
- High-end 3D landscape visualization

ระบบภาพ:
- Physically based lighting
- Realistic terrain materials
- Atmospheric perspective
- Volumetric clouds
- Natural sunlight
- Soft shadows
- Realistic water reflections
- Subtle filmic color grading

หลีกเลี่ยงภาพการ์ตูน แผนที่แบน และโมเดล Low-poly

## 5. CAMERA SYSTEM

สร้าง Camera Rig ที่นำกลับมาใช้ซ้ำได้:

CAMERA_01: Aerial Overview
CAMERA_02: High Altitude Flyover
CAMERA_03: Mountain Descent
CAMERA_04: River Tracking
CAMERA_05: Road Following
CAMERA_06: Location Reveal
CAMERA_07: Cinematic Orbit
CAMERA_08: Ground-to-Aerial Transition

รองรับ:
- Camera Path Animation
- Smooth Bezier Motion
- Camera Target Tracking
- Adjustable Focal Length
- Depth of Field
- Smooth Transition
- Reusable Camera Presets

## 6. VIDEO PRODUCTION PRESETS

สร้าง Preset สำหรับการผลิต:

VERTICAL:
- 1080 × 1920
- Aspect Ratio 9:16

LANDSCAPE:
- 1920 × 1080
- Aspect Ratio 16:9

รองรับ:
- 24 / 30 / 60 FPS
- Frame Range Control
- Render Resolution Control
- Preview Render
- Final Render
- Transparent Background เมื่อเหมาะสม

## 7. GENSpark AI DESIGN COMPATIBILITY

ออกแบบโครงสร้างให้ทำงานร่วมกับ Genspark AI Design ได้

เป้าหมาย:
1. Blender ทำหน้าที่สร้างภูมิประเทศและฉาก 3D จริง
2. Camera Animation ใช้สร้างภาพเคลื่อนไหว
3. Render แต่ละ Scene เป็น Image Sequence หรือ Video
4. ส่งออก Assets ไปยัง Genspark Design
5. นำ Footage ไปประกอบเป็นวิดีโอ Documentary
6. สามารถนำ Scene เดิมกลับมาใช้ใน EP. ถัดไปได้

ส่งออก:
- .blend (Editable Master Project)
- .fbx / .glb (3D Assets เมื่อจำเป็น)
- .obj (Geometry เมื่อจำเป็น)
- .exr / .png (Image Sequence)
- .mp4 (Preview Render)
- Camera Path / Animation Data
- Asset Manifest
- Project Documentation

## 8. PERFORMANCE & ENGINEERING

- ใช้ Blender Python API เพื่อสร้าง Scene อัตโนมัติ
- แยก Geometry และ Materials ออกจากกัน
- ใช้ Geometry Nodes เมื่อเหมาะสม
- ใช้ Instancing สำหรับต้นไม้และวัตถุซ้ำ
- ใช้ LOD สำหรับ Terrain และ Environment
- Optimize Viewport Performance
- รองรับการ Render บนเครื่องที่มีทรัพยากรจำกัด
- ห้ามสร้าง Object จำนวนมากโดยไม่จำเป็น

## 9. VALIDATION & QUALITY CONTROL

ก่อนส่งมอบ:
- ตรวจสอบ Geographic Reference
- ตรวจสอบ Terrain Geometry
- ตรวจสอบ Material และ Lighting
- ตรวจสอบ Camera Movement
- ทดสอบ Render จริง
- เปิดไฟล์ .blend ใหม่เพื่อตรวจสอบความสมบูรณ์
- ตรวจสอบไฟล์ Export ทุกประเภท

ห้ามรายงานว่าเสร็จหากยังไม่ได้ทดสอบจริง

## 10. FINAL DELIVERABLE

ส่งมอบโปรเจกต์ `BASE_MAPS_BLENDER` ที่ประกอบด้วย:

1. Editable Blender Master Scene
2. Geographic Terrain Model
3. Reusable Camera Rig
4. Cinematic Lighting & Atmosphere
5. Reusable Animation Presets
6. Vertical / Landscape Render Presets
7. Export Pipeline for Genspark Design
8. Documentation และวิธีใช้งาน

## EXECUTION RULE

เริ่มจากการตรวจสอบข้อมูลภูมิศาสตร์จริงและสภาพแวดล้อม Blender ก่อน

จากนั้นสร้างโปรเจกต์เป็นลำดับ:
A. Geographic Data
B. Terrain Foundation
C. Environment System
D. Camera & Animation
E. Lighting & Materials
F. Render Pipeline
G. Genspark Export

ทำงานจริงทีละขั้นตอน พร้อมตรวจสอบผลลัพธ์จาก Blender ก่อนเดินหน้าขั้นต่อไป

เป้าหมายสูงสุดคือสร้างระบบ 3D Map Production ที่สามารถใช้ผลิตวิดีโอ Tour Der Wang ได้หลายตอน โดยไม่ต้องสร้างแผนที่ใหม่ทุกครั้ง