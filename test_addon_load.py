"""Minimal addon load test for AnimAide.

Run from the addon directory:
    python test_addon_load.py

Or specify a custom Blender path:
    python test_addon_load.py "C:\\Path\\To\\blender.exe"

Launches Blender in --background mode, enables the addon, and checks
for import/registration errors. Exits with code 0 on success, 1 on failure.
"""

import subprocess
import sys
import os
import tempfile

# Default Blender path
DEFAULT_BLENDER = r"F:\Blender\Blender 5.2\blender.exe"

# Python script executed inside Blender
BLENDER_TEST_SCRIPT = r'''
import bpy
import sys
import traceback

addon_name = "animaide"
errors = []

# Step 1: Try enabling the addon
try:
    bpy.ops.preferences.addon_enable(module=addon_name)
    print(f"[LOAD_TEST] OK: addon '{addon_name}' enabled successfully")
except Exception as e:
    errors.append(f"addon_enable failed: {e}")
    traceback.print_exc()

# Step 2: Verify the addon is in the enabled list
prefs = bpy.context.preferences
enabled = {mod.module for mod in prefs.addons}
if addon_name not in enabled:
    errors.append(f"addon '{addon_name}' not found in enabled addons")
else:
    print(f"[LOAD_TEST] OK: addon present in bpy.context.preferences.addons")

# Step 3: Verify key types and properties are registered
try:
    _ = bpy.types.Scene.animaide
    print("[LOAD_TEST] OK: Scene.animaide registered")
except AttributeError:
    errors.append("Scene.animaide not registered")

# Step 4: Verify key operators are registered. Check bpy.ops idnames:
# since Blender 5.2, bpy.types exposes operators under their RNA identifier
# (derived from bl_idname), not the Python class name.
operators_to_check = [
    "aide_smooth",
    "aide_blend_ease",
    "aide_blend_neighbor",
    "aide_ease",
    "aide_ease_to_ease",
    "aide_blend_offset",
    "aide_push_pull",
    "aide_add_clone",
    "aide_wave_noise",
    "aide_randomize",
]
for op_name in operators_to_check:
    if hasattr(bpy.ops.anim, op_name):
        print(f"[LOAD_TEST] OK: anim.{op_name} registered")
    else:
        errors.append(f"anim.{op_name} not registered")

# Step 5: Report
if errors:
    print(f"\n[LOAD_TEST] FAIL: {len(errors)} error(s):")
    for err in errors:
        print(f"  - {err}")
    sys.exit(1)
else:
    print("\n[LOAD_TEST] PASS: All checks passed")
    sys.exit(0)
'''


def main():
    blender_exe = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BLENDER

    if not os.path.isfile(blender_exe):
        print(f"ERROR: Blender not found at: {blender_exe}")
        sys.exit(1)

    # Write the test script to a temp file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        f.write(BLENDER_TEST_SCRIPT)
        script_path = f.name

    try:
        print(f"Running addon load test with: {blender_exe}")
        print(f"Test script: {script_path}")
        print("-" * 60)

        result = subprocess.run(
            [blender_exe, "--background", "--python", script_path],
            capture_output=True,
            timeout=60,
        )

        # Decode output, ignoring binary garbage from Blender
        stdout_text = result.stdout.decode('utf-8', errors='replace') if result.stdout else ""
        stderr_text = result.stderr.decode('utf-8', errors='replace') if result.stderr else ""

        # Print only lines relevant to our addon or the test
        stdout_lines = stdout_text.splitlines()
        stderr_lines = stderr_text.splitlines()

        # Filter for relevant output
        relevant_stdout = [
            line for line in stdout_lines
            if "LOAD_TEST" in line
            or "animaide" in line.lower()
        ]

        error_lines = [
            line for line in stderr_lines
            if "animaide" in line.lower()
        ]

        print("\n--- Test Output ---")
        for line in relevant_stdout:
            print(line)

        if error_lines:
            print("\n--- Errors (filtered for animaide) ---")
            for line in error_lines:
                print(line)

        print("-" * 60)

        # Determine pass/fail
        passed = (
            result.returncode == 0
            and any("[LOAD_TEST] PASS" in line for line in stdout_lines)
            and not error_lines
        )

        if passed:
            print("RESULT: PASS")
            sys.exit(0)
        else:
            print(f"RESULT: FAIL (return code: {result.returncode})")
            if not relevant_stdout and not error_lines:
                print("\nFull stdout (no relevant lines found):")
                for line in stdout_lines[-30:]:
                    print(f"  {line}")
                print("\nFull stderr:")
                for line in stderr_lines[-30:]:
                    print(f"  {line}")
            sys.exit(1)

    finally:
        os.unlink(script_path)


if __name__ == "__main__":
    main()
