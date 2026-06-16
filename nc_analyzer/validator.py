import math
from dataclasses import dataclass
from typing import List
from .parser import ParsedMove, ParsedEvent, ModalState
from .path_builder import PathSegment, _arc_from_ijk, _arc_from_r
from .config import load_config, get_axis_config, get_spindle_config, get_safe_retract_z, get_output_params


@dataclass
class ValidationIssue:
    file_name: str = ""
    line_no: int = 0
    severity: str = "warning"
    category: str = ""
    message: str = ""


class Validator:
    def __init__(self, cfg):
        self.cfg = cfg
        self.issues: List[ValidationIssue] = []
        self._safe_retract_z = get_safe_retract_z(cfg)
        self._spindle = get_spindle_config(cfg)
        self._output = get_output_params(cfg)
        self._current_z = None
        self._last_tool = None
        self._tool_changed = False
        self._modal_state_ok = True

    def _add(self, line_no, severity, category, message):
        self.issues.append(ValidationIssue(
            line_no=line_no, severity=severity, category=category, message=message
        ))

    def validate_modal_state(self, parsed_items, file_name=""):
        state = ModalState()
        first_motion_line = None
        first_feed_line = None

        for item in parsed_items:
            if isinstance(item, ParsedMove):
                if first_motion_line is None:
                    first_motion_line = item.line_no
                if not state.unit_set and item.motion in (0, 1, 2, 3):
                    self._add(
                        item.line_no, "error", "modal_state",
                        "未设定单位制(G20/G21)就开始走刀"
                    )
                    state.unit_set = True
                if item.motion in (1, 2, 3) and not state.feed_ever_set:
                    self._add(
                        item.line_no, "error", "modal_state",
                        "未设定进给速度(F)就开始切削运动"
                    )
                    state.feed_ever_set = True

            elif isinstance(item, ParsedEvent):
                if item.event_type == "comment":
                    continue
                for orig in parsed_items:
                    if hasattr(orig, 'words') and orig.line_no == item.line_no:
                        pass

        return self.issues

    def validate_segments(self, segments: List[PathSegment], file_name=""):
        self._current_z = None
        self._last_tool = None
        self._tool_changed = False
        self._checked_limits = set()
        self._warned_spindle = set()
        self._warned_feed = set()

        for seg in segments:
            if seg.tool != self._last_tool and self._last_tool is not None:
                self._tool_changed = True
            self._last_tool = seg.tool

            for point in [seg.start, seg.end]:
                key = (round(point[0], 2), round(point[1], 2), round(point[2], 2))
                if key not in self._checked_limits:
                    self._check_limits(point, seg.line_no, file_name)
                    self._checked_limits.add(key)

            if seg.interpolated_points:
                for pt in seg.interpolated_points[1:-1]:
                    self._check_limits(pt, seg.line_no, file_name)

            if self._tool_changed and seg.is_rapid:
                if seg.start[2] < self._safe_retract_z and seg.end[2] < self._safe_retract_z:
                    dx = abs(seg.end[0] - seg.start[0])
                    dy = abs(seg.end[1] - seg.start[1])
                    if dx > 1.0 or dy > 1.0:
                        self._add(
                            seg.line_no, "error", "collision_risk",
                            f"换刀后未抬至安全高度(Z>{self._safe_retract_z})即横移，"
                            f"起点Z={seg.start[2]:.1f} 终点Z={seg.end[2]:.1f}"
                        )
                self._tool_changed = False

            if not seg.is_rapid and seg.feed > 0:
                feed_key = round(seg.feed)
                if feed_key not in self._warned_feed:
                    for axis_name, idx in [("x", 0), ("y", 1), ("z", 2)]:
                        ax_cfg = get_axis_config(self.cfg, axis_name)
                        if seg.feed > ax_cfg["max_feed"]:
                            self._add(
                                seg.line_no, "warning", "feed_exceeded",
                                f"进给速度 {seg.feed:.0f} 超过 {axis_name.upper()} 轴最大进给 {ax_cfg['max_feed']:.0f}"
                            )
                            self._warned_feed.add(feed_key)
                            break

            if seg.spindle_speed > 0:
                spd_key = round(seg.spindle_speed)
                if spd_key not in self._warned_spindle:
                    if seg.spindle_speed > self._spindle["max_rpm"]:
                        self._add(
                            seg.line_no, "warning", "spindle_exceeded",
                            f"主轴转速 {seg.spindle_speed:.0f} 超过上限 {self._spindle['max_rpm']}"
                        )
                        self._warned_spindle.add(spd_key)
                    elif seg.spindle_speed < self._spindle["min_rpm"] and seg.spindle_speed > 0:
                        self._add(
                            seg.line_no, "warning", "spindle_exceeded",
                            f"主轴转速 {seg.spindle_speed:.0f} 低于下限 {self._spindle['min_rpm']}"
                        )
                        self._warned_spindle.add(spd_key)

            if seg.arc_center is not None and seg.arc_radius is not None:
                self._check_arc_consistency(seg, file_name)

        return self.issues

    def _check_limits(self, point, line_no, file_name):
        for axis_name, idx in [("x", 0), ("y", 1), ("z", 2)]:
            ax_cfg = get_axis_config(self.cfg, axis_name)
            val = point[idx]
            if val < ax_cfg["min"] or val > ax_cfg["max"]:
                self._add(
                    line_no, "error", "travel_exceeded",
                    f"{axis_name.upper()}={val:.2f} 超出机床行程"
                    f" [{ax_cfg['min']:.0f}, {ax_cfg['max']:.0f}]"
                )

    def _check_arc_consistency(self, seg: PathSegment, file_name: str):
        tol = self._output.get("arc_radius_tolerance", 0.05)
        center = seg.arc_center
        radius = seg.arc_radius

        if radius < 1e-9:
            self._add(
                seg.line_no, "error", "arc_inconsistent",
                "圆弧半径为零或极小"
            )
            return

        if seg.start is not None and center is not None:
            r_start = float(np.linalg.norm(seg.start[:2] - center[:2])) if seg.start.shape[0] >= 2 else 0
            r_end = float(np.linalg.norm(seg.end[:2] - center[:2])) if seg.end.shape[0] >= 2 else 0

            diff_start = abs(r_start - radius)
            diff_end = abs(r_end - radius)

            if diff_start > tol or diff_end > tol:
                self._add(
                    seg.line_no, "error", "arc_inconsistent",
                    f"圆弧端点不在圆弧上: 起点半径偏差={diff_start:.4f} "
                    f"终点半径偏差={diff_end:.4f} (容差={tol})"
                )

    def validate_parsed(self, parsed_items, file_name="", final_state=None):
        self.issues = [i for i in self.issues if i.file_name != file_name]
        unit_set = False
        feed_set = False

        if final_state is not None:
            unit_set = getattr(final_state, "unit_set", False)
            feed_set = getattr(final_state, "feed_ever_set", False)

        for item in parsed_items:
            if not isinstance(item, ParsedMove):
                continue

            if item.motion in (1, 2, 3):
                if not unit_set:
                    self._add(
                        item.line_no, "error", "modal_state",
                        "未设定单位制(G20/G21)就开始切削运动"
                    )
                    unit_set = True
                if not feed_set and item.feed <= 0:
                    self._add(
                        item.line_no, "error", "modal_state",
                        "切削运动未设定进给速度"
                    )
                    feed_set = True

            if item.feed > 0:
                feed_set = True

        return self.issues


import numpy as np
