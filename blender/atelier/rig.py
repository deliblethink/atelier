"""Pure helpers for the R15 rig: bone-name mapping, weight cleanup, part fitting.

No bpy here so it can be unit tested outside Blender.

Roblox's rigged reference characters carry extra bones (Spine, Chest, clavicles,
fingers, toes, ~90 face bones). Clothing only needs the 17 R15 bones, so every
extra bone's weight is folded into the R15 bone that owns that region.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from .constants import BODY_PARTS, MAX_BONE_INFLUENCES, R15_BONES

Vec3 = tuple[float, float, float]
Bounds = tuple[Vec3, Vec3]

_TORSO_EXTRAS = {"Spine", "Chest", "LeftClavicle", "RightClavicle"}


def r15_bone_for(name: str) -> str:
    """The R15 bone that a reference-character bone's weights belong to."""
    if name in R15_BONES:
        return name
    if name in _TORSO_EXTRAS:
        return "UpperTorso"
    for side in ("Left", "Right"):
        if name.startswith(side + "Hand"):  # LeftHandIndex1, RightHandThumb3, ...
            return side + "Hand"
        if name.startswith(side + "Toe"):  # LeftToeBase
            return side + "Foot"
    # Face and dynamic-head bones (HeadBase, DynamicHead, joint12, LeftCheek, ...).
    return "Head"


def clean_weights(weights: Mapping[str, float], limit: int = MAX_BONE_INFLUENCES) -> dict[str, float]:
    """Fold bones into R15, keep the ``limit`` strongest and renormalize to 1."""
    merged: dict[str, float] = {}
    for bone, w in weights.items():
        if w <= 0.0:
            continue
        key = r15_bone_for(bone)
        merged[key] = merged.get(key, 0.0) + w
    top = sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    total = sum(w for _, w in top)
    if total <= 0.0:
        return {}
    return {b: w / total for b, w in top}


def blend_weights(samples: Iterable[tuple[Mapping[str, float], float]]) -> dict[str, float]:
    """Mix weight dicts by factor (e.g. barycentric), then clean them."""
    out: dict[str, float] = {}
    for weights, factor in samples:
        if factor <= 0.0:
            continue
        for bone, w in weights.items():
            out[bone] = out.get(bone, 0.0) + w * factor
    return clean_weights(out)


def bone_part(bone: str) -> str:
    """Body part whose bounds place a bone when fitting a rig to another body."""
    return bone if bone in BODY_PARTS else "LowerTorso"


def to_unit(p: Vec3, bounds: Bounds) -> Vec3:
    lo, hi = bounds
    return tuple((p[i] - lo[i]) / ((hi[i] - lo[i]) or 1.0) for i in range(3))  # type: ignore[return-value]


def from_unit(u: Vec3, bounds: Bounds) -> Vec3:
    lo, hi = bounds
    return tuple(lo[i] + u[i] * (hi[i] - lo[i]) for i in range(3))  # type: ignore[return-value]


def fit_point(p: Vec3, src: Bounds, dst: Bounds) -> Vec3:
    """Map a point from one part's bounding box to the same spot in another's."""
    return from_unit(to_unit(p, src), dst)


def same_mesh(src_counts: Mapping[str, int], dst_counts: Mapping[str, int], part: str) -> bool:
    """Whether a part can take weights by vertex index (identical vertex count)."""
    return part in src_counts and src_counts.get(part) == dst_counts.get(part)
