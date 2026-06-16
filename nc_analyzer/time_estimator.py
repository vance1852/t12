import math
from dataclasses import dataclass
from typing import List
from .path_builder import PathSegment
from .config import load_config, get_axis_config


@dataclass
class SegmentTime:
    line_no: int
    motion: float
    length: float
    is_rapid: bool
    time_sec: float
    accel_time: float
    cruise_time: float
    decel_time: float
    peak_speed: float


@dataclass
class ProgramTimeResult:
    rapid_time: float
    cut_time: float
    total_time: float
    segments: List[SegmentTime]


def _trapezoidal_time(distance, v_max, accel):
    if distance < 1e-9:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    if accel < 1e-9:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    if v_max < 1e-9:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    t_accel = v_max / accel
    d_accel = 0.5 * accel * t_accel * t_accel
    d_decel = d_accel
    d_total_ramp = d_accel + d_decel

    if d_total_ramp <= distance:
        d_cruise = distance - d_total_ramp
        t_cruise = d_cruise / v_max
        t_decel = t_accel
        peak = v_max
    else:
        peak = math.sqrt(accel * distance)
        t_accel = peak / accel
        t_cruise = 0.0
        t_decel = t_accel
        d_accel = 0.5 * accel * t_accel * t_accel

    total = t_accel + t_cruise + t_decel
    return total, t_accel, t_cruise, t_decel, peak


def estimate_program_time(segments: List[PathSegment], cfg) -> ProgramTimeResult:
    rapid_total = 0.0
    cut_total = 0.0
    seg_times: List[SegmentTime] = []

    x_cfg = get_axis_config(cfg, "x")
    y_cfg = get_axis_config(cfg, "y")
    z_cfg = get_axis_config(cfg, "z")

    max_rapid = min(x_cfg["max_rapid"], y_cfg["max_rapid"], z_cfg["max_rapid"])
    max_feed = min(x_cfg["max_feed"], y_cfg["max_feed"], z_cfg["max_feed"])
    accel = min(x_cfg["accel"], y_cfg["accel"], z_cfg["accel"])

    for seg in segments:
        if seg.length < 1e-9:
            seg_times.append(SegmentTime(
                line_no=seg.line_no, motion=seg.motion or 0,
                length=0.0, is_rapid=seg.is_rapid,
                time_sec=0.0, accel_time=0.0, cruise_time=0.0,
                decel_time=0.0, peak_speed=0.0
            ))
            continue

        dx = abs(seg.end[0] - seg.start[0])
        dy = abs(seg.end[1] - seg.start[1])
        dz = abs(seg.end[2] - seg.start[2])

        if seg.is_rapid:
            v_cmd = max_rapid
            a = accel
        else:
            feed = seg.feed
            if feed < 1e-6:
                feed = max_feed
            v_cmd = feed
            a = accel

        dx = max(dx, 1e-9) if dx > 0 else 0
        dy = max(dy, 1e-9) if dy > 0 else 0
        dz = max(dz, 1e-9) if dz > 0 else 0

        axis_accel = accel
        if dz > dx and dz > dy:
            axis_accel = z_cfg["accel"]
        elif dy > dx:
            axis_accel = y_cfg["accel"]

        total_t, ta, tc, td, peak = _trapezoidal_time(seg.length, v_cmd, axis_accel)

        seg_times.append(SegmentTime(
            line_no=seg.line_no, motion=seg.motion or 0,
            length=seg.length, is_rapid=seg.is_rapid,
            time_sec=total_t, accel_time=ta, cruise_time=tc,
            decel_time=td, peak_speed=peak
        ))

        if seg.is_rapid:
            rapid_total += total_t
        else:
            cut_total += total_t

    return ProgramTimeResult(
        rapid_time=rapid_total,
        cut_time=cut_total,
        total_time=rapid_total + cut_total,
        segments=seg_times,
    )
