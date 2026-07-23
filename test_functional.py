"""Functional smoke test for AnimAide slider operators on Blender 5.2.

Registers the addon, builds a keyframed cube, and runs every slider operator
headless in a Graph Editor context, asserting keys actually move. Also pins
the two noise contracts: aide_wave_noise is deterministic (same settings ->
same result) and aide_randomize varies run to run.

Run from the addon directory:
    python test_functional.py ["C:\\Path\\To\\blender.exe"]
"""

import os
import subprocess
import sys
import tempfile

DEFAULT_BLENDER = r"F:\Blender\Blender 5.2\blender.exe"

BLENDER_TEST_SCRIPT = r'''
import sys
import bpy

sys.path.insert(0, _parent_folder)
bpy.ops.preferences.addon_enable(module="animaide")

errors = []


def check(label, ok, detail=""):
    if ok:
        print(f"[FUNC_TEST] OK: {label}")
    else:
        errors.append(f"{label} {detail}")
        print(f"[FUNC_TEST] BAD: {label} {detail}")


def get_fcurve(obj):
    act = obj.animation_data.action
    fcs = getattr(act, "fcurves", None)
    if fcs is not None and len(fcs):
        return fcs[0]
    slot = obj.animation_data.action_slot
    for layer in act.layers:
        for strip in layer.strips:
            bag = strip.channelbag(slot)
            if bag:
                return bag.fcurves[0]
    return None


# --- scene: cube, 3 keys on location.x, middle key selected ---
bpy.ops.mesh.primitive_cube_add()
cube = bpy.context.active_object
for frame, value in ((1, 0.0), (25, 0.7), (50, 2.0)):
    cube.location.x = value
    cube.keyframe_insert("location", index=0, frame=frame)

fc = get_fcurve(cube)
check("fcurve exists", fc is not None)
for kf in fc.keyframe_points:
    kf.select_control_point = (kf.co[0] == 25)

originals = [kf.co[1] for kf in fc.keyframe_points]


def restore():
    for kf, y in zip(fc.keyframe_points, originals):
        kf.co_ui.y = y
    fc.keyframe_points.sort()
    fc.keyframe_points.handles_recalc()
    for kf in fc.keyframe_points:
        kf.select_control_point = (kf.co[0] == 25)


def middle_value():
    for kf in fc.keyframe_points:
        if kf.co[0] == 25:
            return kf.co[1]
    return None


window = bpy.context.window_manager.windows[0]
area = window.screen.areas[0]
area.type = 'GRAPH_EDITOR'
region = next(r for r in area.regions if r.type == 'WINDOW')


def run_op(idname, factor=0.7):
    op = getattr(bpy.ops.anim, idname)
    with bpy.context.temp_override(window=window, area=area, region=region):
        return op('EXEC_DEFAULT', factor=factor, op_context='EXEC_DEFAULT')


# --- every slider op must run and move the selected key ---
slider_ops = [
    "aide_ease",
    "aide_ease_to_ease",
    "aide_blend_ease",
    "aide_blend_neighbor",
    "aide_blend_offset",
    "aide_push_pull",
    "aide_smooth",
    "aide_tween",
    "aide_wave_noise",
    "aide_randomize",
]
for idname in slider_ops:
    restore()
    if idname == "aide_smooth":
        # smooth pins "book end" keys (selected keys whose neighbors are not
        # selected) by design -- it needs a run of selected keys to act on.
        for kf in fc.keyframe_points:
            kf.select_control_point = True
    try:
        result = run_op(idname)
    except Exception as e:
        check(f"{idname} runs", False, f"exception: {e}")
        continue
    moved = abs(middle_value() - originals[1]) > 1e-6
    check(f"{idname} runs and moves the key",
          result == {'FINISHED'} and moved,
          f"result {result}, moved {moved}")

# --- contract: wave_noise deterministic ---
restore()
run_op("aide_wave_noise")
first = middle_value()
restore()
run_op("aide_wave_noise")
second = middle_value()
check("wave_noise is deterministic", abs(first - second) < 1e-9,
      f"{first:.6f} vs {second:.6f}")

# --- regression: pose.bones fcurve on a non-armature object (dope sheet) ---
# is_fcurve_locked crashed on obj.pose.bones when the paired object has no
# pose (shared/misassigned actions). Also runs in the DOPESHEET, where the
# user hit it.
act = cube.animation_data.action
fcs = getattr(act, "fcurves", None)
if fcs is None:  # slotted actions (5.x): fcurves live on the channelbag
    slot = cube.animation_data.action_slot
    fcs = next(strip.channelbag(slot).fcurves
               for layer in act.layers for strip in layer.strips
               if strip.channelbag(slot))
pose_fc = fcs.new('pose.bones["Bone"].location', index=0)
pose_fc.keyframe_points.insert(10, 0.5)
pose_fc.keyframe_points.insert(30, 1.5)
for kf in pose_fc.keyframe_points:
    kf.select_control_point = True
restore()
area.type = 'DOPESHEET_EDITOR'
region = next(r for r in area.regions if r.type == 'WINDOW')
try:
    result = run_op("aide_randomize")
    check("randomize survives pose fcurve on non-armature (dope sheet)",
          result == {'FINISHED'}, f"got {result}")
except Exception as e:
    check("randomize survives pose fcurve on non-armature (dope sheet)",
          False, f"exception: {e}")
fcs.remove(pose_fc)
area.type = 'GRAPH_EDITOR'
region = next(r for r in area.regions if r.type == 'WINDOW')

# --- contract: randomize varies across runs ---
values = set()
for _ in range(4):
    restore()
    run_op("aide_randomize")
    values.add(round(middle_value(), 6))
check("randomize varies run to run", len(values) > 1,
      f"got identical value {values}")

# --- channel visibility: tools must not edit curves the editor hides ---
bpy.ops.mesh.primitive_cube_add()
ghost = bpy.context.active_object
ghost.name = "Ghost"
for frame, value in ((1, 0.0), (25, 0.7), (50, 2.0)):
    ghost.location.x = value
    ghost.keyframe_insert("location", index=0, frame=frame)
gfc = get_fcurve(ghost)
for kf in gfc.keyframe_points:
    kf.select_control_point = (kf.co[0] == 25)
ghost_original = gfc.keyframe_points[1].co[1]
ghost.hide_set(True)

sp = area.spaces[0]
sp.dopesheet.show_only_selected = False  # the all-objects path

sp.dopesheet.show_hidden = False
run_op("aide_ease")
check("hidden object untouched (show_hidden off)",
      abs(gfc.keyframe_points[1].co[1] - ghost_original) < 1e-9)

sp.dopesheet.show_hidden = True
run_op("aide_ease")
check("hidden object edited when revealed (show_hidden on)",
      abs(gfc.keyframe_points[1].co[1] - ghost_original) > 1e-6)

# excluded collection: never edited, even with show_hidden on
gfc.keyframe_points[1].co_ui.y = ghost_original
ghost.hide_set(False)
coll = bpy.data.collections.new("Excluded")
bpy.context.scene.collection.children.link(coll)
for c in ghost.users_collection:
    c.objects.unlink(ghost)
coll.objects.link(ghost)
bpy.context.view_layer.layer_collection.children["Excluded"].exclude = True
run_op("aide_ease")
check("excluded collection untouched (even with show_hidden on)",
      abs(gfc.keyframe_points[1].co[1] - ghost_original) < 1e-9)

if errors:
    print(f"\n[FUNC_TEST] FAIL: {len(errors)} error(s)")
    sys.exit(1)
print("\n[FUNC_TEST] PASS: All checks passed")
sys.exit(0)
'''


def main():
    blender_exe = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BLENDER
    if not os.path.isfile(blender_exe):
        print(f"ERROR: Blender not found at: {blender_exe}")
        sys.exit(1)

    addon_folder = os.path.dirname(os.path.abspath(__file__))
    script = (f"_parent_folder = {os.path.dirname(addon_folder)!r}\n"
              + BLENDER_TEST_SCRIPT)

    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        f.write(script)
        script_path = f.name

    try:
        result = subprocess.run(
            [blender_exe, "--background", "--factory-startup",
             "--python", script_path],
            capture_output=True, timeout=180,
        )
        out = result.stdout.decode('utf-8', errors='replace') if result.stdout else ""
        lines = out.splitlines()
        for line in lines:
            if "FUNC_TEST" in line:
                print(line)
        if result.returncode == 0 and any("[FUNC_TEST] PASS" in ln for ln in lines):
            print("RESULT: PASS")
            sys.exit(0)
        print(f"RESULT: FAIL (return code: {result.returncode})")
        err = result.stderr.decode('utf-8', errors='replace') if result.stderr else ""
        for line in (lines[-25:] + err.splitlines()[-15:]):
            print(f"  {line}")
        sys.exit(1)
    finally:
        os.unlink(script_path)


if __name__ == "__main__":
    main()
