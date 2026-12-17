"""Build and validate the Blender -> Studio handoff job (no bpy).

The JSON contract is documented in ``shared/handoff.schema.json`` and consumed by
the Atelier Studio plugin.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from .constants import HANDOFF_SCHEMA_VERSION, LAYERED_TYPES, RIGID_TYPES

KINDS = ("layered", "rigid")
STATUSES = ("pending", "claimed", "built", "failed")


@dataclass
class Job:
    name: str
    kind: str
    accessory_type: str
    attachment: str
    body_type: str
    asset_id: int | None = None
    fbx_path: str | None = None
    render_mesh: str | None = None
    inner_cage: str | None = None
    outer_cage: str | None = None
    # Rigid only: attachment position relative to the render mesh origin, in studs,
    # Roblox axes. ``None`` lets the plugin keep the mesh's imported pivot.
    attachment_offset: list[float] | None = None
    # AvatarPartScaleType for rigid accessories: ProportionsNormal / ProportionsSlender / Classic.
    part_scale_type: str | None = None
    wrap_order: int = 1
    auto_skin: str = "EnabledOverride"
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: float = field(default_factory=time.time)
    status: str = "pending"
    message: str = ""
    result_path: str | None = None

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["schema"] = HANDOFF_SCHEMA_VERSION
        return {_camel(k): v for k, v in d.items()}


def _camel(s: str) -> str:
    head, *rest = s.split("_")
    return head + "".join(p.title() for p in rest)


def validate_job(job: Job) -> list[str]:
    """Return a list of problems; empty when the job is valid."""
    errors: list[str] = []
    if not job.name:
        errors.append("Item name is empty.")
    if job.kind not in KINDS:
        errors.append(f"Unknown kind {job.kind!r}.")
    table = LAYERED_TYPES if job.kind == "layered" else RIGID_TYPES
    if job.accessory_type not in table:
        errors.append(f"{job.accessory_type!r} is not a {job.kind} accessory type.")
    if not job.attachment.endswith("Attachment"):
        errors.append(f"Attachment {job.attachment!r} should end in 'Attachment'.")
    if job.kind == "layered" and not (job.inner_cage and job.outer_cage):
        errors.append("Layered clothing needs inner and outer cage names.")
    if job.asset_id is None and not job.fbx_path:
        errors.append("Job needs either an uploaded asset id or an FBX path.")
    if job.status not in STATUSES:
        errors.append(f"Unknown status {job.status!r}.")
    return errors
