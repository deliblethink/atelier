"""Check the results the Blender smoke tests wrote. Runs in plain Python, after Blender.

    python tests/blender_expect.py <scratch dir>

blender_smoke.py and blender_validation_smoke.py record what they see instead of asserting,
so a crash halfway still leaves the rest of the picture. This script turns those records
into pass/fail. It prints every failed expectation and exits 1 if there are any.
"""

import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blender"))

from atelier.constants import MAX_BONE_INFLUENCES, R15_BONES  # noqa: E402

failures: list[str] = []


def expect(ok: bool, what: str) -> None:
    if not ok:
        failures.append(what)


def load(root: str, name: str) -> dict:
    path = os.path.join(root, name)
    if not os.path.exists(path):
        failures.append(f"{name} was not written (Blender crashed before the end of the script?)")
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if "error" in data:
        failures.append(f"{name}: the script raised:\n{data['error']}")
        return {}  # the rest of the record is incomplete; the traceback is the useful part
    return data


def check_rig(label: str, rig) -> None:
    if not isinstance(rig, dict) or "bones" not in rig:
        failures.append(f"{label}: no rig ({rig!r})")
        return
    missing = sorted(set(R15_BONES) - set(rig["bones"]))
    expect(not missing, f"{label}: R15 bones missing from the rig: {missing}")
    expect(bool(rig["parts"]), f"{label}: no skinned body parts")
    for part, info in rig["parts"].items():
        expect(
            info["max_infl"] <= MAX_BONE_INFLUENCES,
            f"{label}/{part}: {info['max_infl']} bone influences (max {MAX_BONE_INFLUENCES})",
        )
        expect(info["unweighted"] == 0, f"{label}/{part}: {info['unweighted']} unweighted vertices")


def check_smoke(out: dict) -> None:
    if not out:
        return
    collections = out.get("collections", {})
    for name in ("Hoodie", "Atelier Reference: Rthro"):
        expect(name in collections, f"collection {name!r} was not created")
    for key in ("rig_rthro", "rig_slender", "rig_classic"):
        if key in out:
            check_rig(key, out[key])
        else:
            failures.append(f"{key} missing from devtest.json")

    skin = out.get("jacket_skin", {})
    expect(bool(skin.get("groups")), "the layered clothing mesh was not skinned to the mannequin")
    expect(skin.get("unweighted", 1) == 0, f"layered clothing has {skin.get('unweighted')} unweighted vertices")
    expect(skin.get("max_infl", 99) <= MAX_BONE_INFLUENCES, f"layered clothing has {skin.get('max_infl')} influences")

    export = out.get("export")
    expect(bool(export) and export[1] > 0, f"the layered FBX export is missing or empty: {export}")

    # The exported FBX must re-import at the same size (1 Blender unit = 1 stud).
    orig = out.get("orig_dims", {})
    matched = 0
    for name, (dims, *_rest) in out.get("roundtrip", {}).items():
        base = re.sub(r"\.\d{3}$", "", name)
        if base in orig and any(orig[base]):
            matched += 1
            off = max(abs(a - b) for a, b in zip(dims, orig[base], strict=True))
            expect(off <= 0.01, f"FBX round trip changed the size of {base}: {dims} vs {orig[base]}")
    expect(matched > 0, "FBX round trip: no re-imported object matched the item's objects")

    expect(bool(out.get("crown_objs")), "the rigid item on Rthro Slender was not created")
    expect(bool(out.get("crown_fbx", {}).get("models")), "the rigid item's FBX has no models")
    expect(bool(out.get("classic_skin")) and out["classic_skin"][1] > 0, "the Classic T-shirt was not skinned")
    expect(out.get("classic_job") is not None, "no handoff job for the Classic item")

    jobs = out.get("bridge_jobs", {}).get("jobs", [])
    expect(any(j.get("name") == "Hoodie" for j in jobs), f"the bridge did not list the Hoodie job: {jobs}")


def errors(summary: list[str]) -> list[str]:
    return [s for s in summary if s.startswith("ERROR")]


def check_validation(out: dict) -> None:
    if not out:
        return
    for key in ("layered_untouched_cage", "layered_cage_moved", "rigid_clean", "rigid_bad"):
        expect(isinstance(out.get(key), list), f"validation.json has no {key}")
    expect(not errors(out.get("rigid_clean", [])), f"a clean rigid hat failed validation: {out.get('rigid_clean')}")
    expect(bool(errors(out.get("rigid_bad", []))), f"a broken rigid hat passed validation: {out.get('rigid_bad')}")
    show = out.get("show")
    if show:
        _result, code, _obj, count, selected = show
        expect(selected >= count > 0, f"Show for {code} selected {selected} of {count} elements")


def main() -> int:
    root = sys.argv[1]
    check_smoke(load(root, "devtest.json"))
    check_validation(load(root, "validation.json"))
    if failures:
        print(f"{len(failures)} Blender expectation(s) failed:")
        for f in failures:
            print(" -", f)
        return 1
    print("Blender smoke results look right.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
