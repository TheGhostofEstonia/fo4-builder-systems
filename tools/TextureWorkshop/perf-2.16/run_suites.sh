#!/bin/sh
# Run every Texture Workshop suite headless against the installed add-on; one log per suite in logs/.
cd "$(dirname "$0")/.."
B="/c/Program Files (x86)/Steam/steamapps/common/Blender/blender.exe"
for t in map-controls/test_map_controls.py map-controls/smoke_ui.py \
         packed-maps/test_packed_maps.py packed-maps/check_slot_map.py packed-maps/regression_mask_memory.py \
         collision-export-upgrade/test_collision_helper.py collision-export-upgrade/test_collision_integration.py \
         perf-2.15/check_nif_identical.py perf-2.15/check_misc_identical.py perf-2.15/check_packer_identical.py \
         perf-2.16/check_export_identical.py perf-2.16/check_mask_identical.py; do
    log="perf-2.16/logs/$(echo "$t" | sed 's#/#_#; s#\.py$##').log"
    "$B" -b --factory-startup --python-exit-code 1 --python "$t" > "$log" 2>&1
    echo "EXIT $?" >> "$log"
    echo "$t: $(grep -c '^PASS' "$log") pass, $(grep -c '^FAIL' "$log") fail, $(tail -1 "$log")"
done
