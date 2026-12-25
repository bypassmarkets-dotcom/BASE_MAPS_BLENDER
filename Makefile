BLENDER ?= blender
PY ?= python3
BLEND := BASE_MAPS_BLENDER.blend
OUT ?= exports/$(shell date +%Y%m%d)_VERTICAL_30
DEVICE ?= CPU
SAMPLES ?= 16

.PHONY: pipeline build test validate render export all
pipeline:   ; $(PY) -m pipeline.run
build:      ; $(BLENDER) -b --factory-startup --python blender/build_scene.py
test:       ; $(PY) -m pytest -q
validate:   ; $(BLENDER) -b --factory-startup --python blender/validate_blend.py -- $(BLEND)
render:     ; $(BLENDER) -b $(BLEND) --python blender/render_anim.py -- --start 1 --end 300 --out renders/flyover_vertical/frame_ --samples $(SAMPLES) --device $(DEVICE)
export:
	$(BLENDER) -b $(BLEND) --python blender/export.py -- --out $(OUT) --cams CAMERA_01,CAMERA_02,CAMERA_03,CAMERA_04,CAMERA_05,CAMERA_06,CAMERA_07,CAMERA_08
	$(PY) tools/package_exports.py --out $(OUT) --cam CAMERA_02 --frames renders/flyover_vertical --fps 30
all: pipeline build validate render export
