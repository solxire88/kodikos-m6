"""Zone assignment: which camera zone (ROI polygon) a track is in. Coordinates are normalised."""

from __future__ import annotations

from collections.abc import Iterable

from barn_contracts.model_adapter import Zone

Point = tuple[float, float]


def point_in_polygon(point: Point, polygon: Iterable[Point]) -> bool:
    """Ray casting. A point exactly on an edge may fall either way; ROIs are not that exact."""
    x, y = point
    pts = list(polygon)
    inside = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def zone_for_bbox(bbox: tuple[float, float, float, float], zones: Iterable[Zone]) -> str | None:
    """The first zone containing the box centre, or None when the box is outside every ROI.

    The centre, not the feet, so a cow leaning over the feed rail still counts as in the alley.
    """
    centre = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
    return next((z.name for z in zones if point_in_polygon(centre, z.roi)), None)


def zones_from_rows(rows: Iterable[dict]) -> tuple[Zone, ...]:
    """Zones from `cfg_v_camera_zone` rows (`zone_name`, `roi` as a list of [x, y])."""
    return tuple(
        Zone(name=r["zone_name"], roi=tuple((float(x), float(y)) for x, y in r["roi"]))
        for r in rows
    )
