import math
from dataclasses import dataclass
from typing import List, Tuple, Optional
import numpy as np
from .parser import ParsedMove, ParsedEvent


@dataclass
class PathSegment:
    line_no: int
    motion: Optional[float]
    start: np.ndarray
    end: np.ndarray
    length: float
    is_rapid: bool
    feed: float
    spindle_speed: float
    tool: Optional[int]
    arc_center: Optional[np.ndarray] = None
    arc_radius: Optional[float] = None
    arc_start_angle: Optional[float] = None
    arc_end_angle: Optional[float] = None
    arc_clockwise: bool = False
    interpolated_points: Optional[List[np.ndarray]] = None


def _arc_from_ijk(start, end, i, j, k, plane, n_points=64):
    if plane == 17:
        cx = start[0] + i
        cy = start[1] + j
        center = np.array([cx, cy, start[2]])
    elif plane == 18:
        cx = start[0] + i
        cz = start[2] + k
        center = np.array([cx, start[1], cz])
    elif plane == 19:
        cy = start[1] + j
        cz = start[2] + k
        center = np.array([start[0], cy, cz])
    else:
        cx = start[0] + i
        cy = start[1] + j
        center = np.array([cx, cy, start[2]])

    if plane == 17:
        r1 = math.hypot(start[0] - center[0], start[1] - center[1])
        r2 = math.hypot(end[0] - center[0], end[1] - center[1])
    elif plane == 18:
        r1 = math.hypot(start[0] - center[0], start[2] - center[2])
        r2 = math.hypot(end[0] - center[0], end[2] - center[2])
    elif plane == 19:
        r1 = math.hypot(start[1] - center[1], start[2] - center[2])
        r2 = math.hypot(end[1] - center[1], end[2] - center[2])
    else:
        r1 = math.hypot(start[0] - center[0], start[1] - center[1])
        r2 = math.hypot(end[0] - center[0], end[1] - center[1])

    radius = (r1 + r2) / 2.0
    return center, radius, r1, r2


def _arc_from_r(start, end, r_val, plane, clockwise):
    if plane == 17:
        dx = end[0] - start[0]
        dy = end[1] - start[1]
    elif plane == 18:
        dx = end[0] - start[0]
        dy = end[2] - start[2]
    elif plane == 19:
        dx = end[1] - start[1]
        dy = end[2] - start[2]
    else:
        dx = end[0] - start[0]
        dy = end[1] - start[1]

    d = math.hypot(dx, dy)
    if d < 1e-9:
        return None, None, None, None, None

    h = r_val * r_val - (d / 2.0) ** 2
    if h < 0:
        h = 0.0
    h = math.sqrt(h)

    mx = (start[0] + end[0]) / 2.0
    my = (start[1] + end[1]) / 2.0

    if plane == 17:
        pass
    elif plane == 18:
        mx = (start[0] + end[0]) / 2.0
        my = (start[2] + end[2]) / 2.0
    elif plane == 19:
        mx = (start[1] + end[1]) / 2.0
        my = (start[2] + end[2]) / 2.0

    perp_x = -dy / d
    perp_y = dx / d

    if (r_val > 0 and not clockwise) or (r_val < 0 and clockwise):
        cx = mx + perp_x * h
        cy = my + perp_y * h
    else:
        cx = mx - perp_x * h
        cy = my - perp_y * h

    if plane == 17:
        center = np.array([cx, cy, start[2]])
    elif plane == 18:
        center = np.array([cx, start[1], cy])
    elif plane == 19:
        center = np.array([start[0], cx, cy])
    else:
        center = np.array([cx, cy, start[2]])

    r_abs = abs(r_val)
    return center, r_abs, r_abs, r_abs, None


def _interpolate_arc(start, end, center, radius, plane, clockwise, n_points=64):
    if plane == 17:
        sa = math.atan2(start[1] - center[1], start[0] - center[0])
        ea = math.atan2(end[1] - center[1], end[0] - center[0])
    elif plane == 18:
        sa = math.atan2(start[2] - center[2], start[0] - center[0])
        ea = math.atan2(end[2] - center[2], end[0] - center[0])
    elif plane == 19:
        sa = math.atan2(start[2] - center[2], start[1] - center[1])
        ea = math.atan2(end[2] - center[2], end[1] - center[1])
    else:
        sa = math.atan2(start[1] - center[1], start[0] - center[0])
        ea = math.atan2(end[1] - center[1], end[0] - center[0])

    da = ea - sa
    if clockwise:
        if da >= 0:
            da -= 2 * math.pi
    else:
        if da <= 0:
            da += 2 * math.pi

    angles = np.linspace(sa, sa + da, n_points + 1)
    points = []
    for a in angles:
        if plane == 17:
            px = center[0] + radius * math.cos(a)
            py = center[1] + radius * math.sin(a)
            pz = start[2] + (end[2] - start[2]) * (a - sa) / da if abs(da) > 1e-12 else start[2]
        elif plane == 18:
            px = center[0] + radius * math.cos(a)
            py = start[1] + (end[1] - start[1]) * (a - sa) / da if abs(da) > 1e-12 else start[1]
            pz = center[2] + radius * math.sin(a)
        elif plane == 19:
            px = start[0] + (end[0] - start[0]) * (a - sa) / da if abs(da) > 1e-12 else start[0]
            py = center[1] + radius * math.cos(a)
            pz = center[2] + radius * math.sin(a)
        else:
            px = center[0] + radius * math.cos(a)
            py = center[1] + radius * math.sin(a)
            pz = start[2] + (end[2] - start[2]) * (a - sa) / da if abs(da) > 1e-12 else start[2]
        points.append(np.array([px, py, pz]))

    arc_length = abs(da) * radius
    return points, arc_length, sa, ea


def build_path(parsed_items, n_arc_points=64):
    segments: List[PathSegment] = []
    for item in parsed_items:
        if not isinstance(item, ParsedMove):
            continue
        if item.motion == 28:
            seg = PathSegment(
                line_no=item.line_no,
                motion=item.motion,
                start=np.array([item.start_x, item.start_y, item.start_z]),
                end=np.array([item.end_x, item.end_y, item.end_z]),
                length=np.linalg.norm(np.array([
                    item.end_x - item.start_x,
                    item.end_y - item.start_y,
                    item.end_z - item.start_z
                ])),
                is_rapid=True,
                feed=0,
                spindle_speed=item.spindle_speed,
                tool=item.tool,
            )
            segments.append(seg)
            continue

        if item.motion not in (0, 1, 2, 3):
            continue

        start = np.array([item.start_x, item.start_y, item.start_z])
        end = np.array([item.end_x, item.end_y, item.end_z])

        if item.motion in (0, 1):
            length = float(np.linalg.norm(end - start))
            seg = PathSegment(
                line_no=item.line_no,
                motion=item.motion,
                start=start,
                end=end,
                length=length,
                is_rapid=(item.motion == 0),
                feed=0 if item.motion == 0 else item.feed,
                spindle_speed=item.spindle_speed,
                tool=item.tool,
            )
            segments.append(seg)

        elif item.motion in (2, 3):
            clockwise = (item.motion == 2)
            center = None
            radius = None
            arc_length = 0.0
            r1 = r2 = 0.0
            sa = ea = 0.0
            interp = None

            if item.r is not None:
                result = _arc_from_r(start, end, item.r, item.plane, clockwise)
                center, radius, r1, r2, _ = result
            else:
                center, radius, r1, r2 = _arc_from_ijk(
                    start, end, item.i, item.j, item.k, item.plane
                )

            if center is not None and radius is not None and radius > 1e-9:
                interp, arc_length, sa, ea = _interpolate_arc(
                    start, end, center, radius, item.plane, clockwise, n_arc_points
                )

            seg = PathSegment(
                line_no=item.line_no,
                motion=item.motion,
                start=start,
                end=end,
                length=arc_length if arc_length > 0 else float(np.linalg.norm(end - start)),
                is_rapid=False,
                feed=item.feed,
                spindle_speed=item.spindle_speed,
                tool=item.tool,
                arc_center=center,
                arc_radius=radius,
                arc_start_angle=sa,
                arc_end_angle=ea,
                arc_clockwise=clockwise,
                interpolated_points=interp,
            )
            segments.append(seg)

    return segments
