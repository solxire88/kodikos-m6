"""CowModel adapter contract (brief section 3.1).

The vision worker owns frame grabbing and tracking. A model is stateless: it gets one
frame plus context and returns detections. Every model ships a manifest that validates
against ``model-manifest.schema.json``.

This file is a contract: standard library only, no implementation. It is copied verbatim
into ``packages/contracts-py`` by ``make codegen`` as ``barn_contracts.model_adapter``.
Change it only through the contract change procedure (docs/contracts/README.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

PostureLabel = Literal["standing", "lying", "unknown"]
BehaviourLabel = Literal["eating", "drinking", "walking", "mounting", "none"]

# Manifest as parsed JSON; validate with model-manifest.schema.json.
ModelManifest = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Frame:
    """One decoded video frame, already resized to the manifest input size by the worker."""

    cam_id: str
    frame_seq: int
    ts: datetime  # UTC capture time
    width: int
    height: int
    format: Literal["rgb", "bgr", "gray"]
    data: bytes  # row-major pixel buffer; numpy users wrap with np.frombuffer
    source: Literal["real", "sim"] = "real"


@dataclass(frozen=True, slots=True)
class Zone:
    name: str
    roi: tuple[tuple[float, float], ...]  # normalised polygon, origin top-left


@dataclass(frozen=True, slots=True)
class Context:
    """What the worker knows about the frame. Read-only for the model."""

    site_id: str
    zones: tuple[Zone, ...] = ()
    # For runtime 'mock' only: simulator ground truth near this ts (sim.truth.v1 dicts).
    sim_truth: tuple[dict[str, Any], ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Scored[T]:
    label: T
    p: float  # 0..1


@dataclass(frozen=True, slots=True)
class Detection:
    """One detected animal in one frame. Tracking (track_id) is added by the worker."""

    bbox: tuple[float, float, float, float]  # normalised xyxy, 0..1
    cls: str  # one of manifest["labels"]
    det_p: float
    posture: Scored[PostureLabel] = Scored("unknown", 0.0)
    behaviour: Scored[BehaviourLabel] = Scored("none", 0.0)
    keypoints: tuple[tuple[float, float, float], ...] | None = None  # (x, y, p)
    embedding: tuple[float, ...] | None = None  # only with capability 'reid_embedding'


@runtime_checkable
class CowModel(Protocol):
    """A vision model behind the adapter interface.

    Rules:
    - ``predict`` must not keep state between frames (tracking belongs to the worker).
    - Only emit signals listed in ``manifest["capabilities"]``.
    - Raise an exception rather than return nonsense; the orchestrator watchdog disables
      models that fail or emit implausible output.
    """

    manifest: ModelManifest

    def load(self) -> None:
        """Load weights and warm up. Called once before the first predict."""
        ...

    def predict(self, frame: Frame, ctx: Context) -> list[Detection]:
        """Return detections for one frame."""
        ...
