import math
import json
import os
from dataclasses import dataclass, field
from typing import Dict, Optional, List
from .config import get_tool_wear_params
from .path_builder import PathSegment


@dataclass
class ToolRecord:
    tool_no: int
    total_cut_length: float = 0.0
    total_cut_time: float = 0.0
    avg_speed: float = 0.0
    avg_feed: float = 0.0
    max_speed: float = 0.0
    max_feed: float = 0.0
    cumulative_wear: float = 0.0
    remaining_life: float = 1.0
    cut_count: int = 0
    _speed_sum: float = 0.0
    _feed_sum: float = 0.0


_WEAR_STATE_FILE = "tool_wear_state.json"


def _compute_wear_increment(cut_length, speed_rpm, feed, params, tool_diameter=10.0):
    n = params.get("taylor_n", 0.25)
    f_exp = params.get("feed_exponent", 0.75)
    coeff = params.get("wear_coefficient", 1.0)

    v_c = math.pi * tool_diameter * speed_rpm / 1000.0
    if v_c < 1e-6:
        v_c = 1.0
    if feed < 1e-6:
        feed = 1.0

    wear_rate = coeff * (v_c ** n) * (feed ** f_exp) / 1000.0
    wear = wear_rate * cut_length / 1000.0
    return wear


class ToolWearTracker:
    def __init__(self, cfg, state_dir=None):
        self.cfg = cfg
        self.tools: Dict[int, ToolRecord] = {}
        self.state_dir = state_dir or "."
        self._load_state()

    def _state_path(self):
        return os.path.join(self.state_dir, _WEAR_STATE_FILE)

    def _load_state(self):
        p = self._state_path()
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for k, v in data.items():
                    tno = int(k)
                    rec = ToolRecord(tool_no=tno)
                    rec.total_cut_length = v.get("total_cut_length", 0.0)
                    rec.total_cut_time = v.get("total_cut_time", 0.0)
                    rec.cumulative_wear = v.get("cumulative_wear", 0.0)
                    rec.max_speed = v.get("max_speed", 0.0)
                    rec.max_feed = v.get("max_feed", 0.0)
                    rec.cut_count = v.get("cut_count", 0)
                    rec._speed_sum = v.get("_speed_sum", 0.0)
                    rec._feed_sum = v.get("_feed_sum", 0.0)
                    self.tools[tno] = rec
            except (json.JSONDecodeError, ValueError):
                pass

    def save_state(self):
        data = {}
        for tno, rec in self.tools.items():
            data[str(tno)] = {
                "total_cut_length": rec.total_cut_length,
                "total_cut_time": rec.total_cut_time,
                "cumulative_wear": rec.cumulative_wear,
                "max_speed": rec.max_speed,
                "max_feed": rec.max_feed,
                "cut_count": rec.cut_count,
                "_speed_sum": rec._speed_sum,
                "_feed_sum": rec._feed_sum,
            }
        with open(self._state_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def _get_or_create(self, tool_no):
        if tool_no not in self.tools:
            self.tools[tool_no] = ToolRecord(tool_no=tool_no)
        return self.tools[tool_no]

    def accumulate(self, segments: List[PathSegment], seg_times=None):
        for seg in segments:
            if seg.is_rapid or seg.tool is None:
                continue
            if seg.length < 1e-9:
                continue

            tno = seg.tool
            rec = self._get_or_create(tno)
            params = get_tool_wear_params(self.cfg, tno)

            wear = _compute_wear_increment(
                seg.length, seg.spindle_speed, seg.feed, params
            )

            rec.total_cut_length += seg.length
            rec.cumulative_wear += wear
            rec._speed_sum += seg.spindle_speed
            rec._feed_sum += seg.feed
            rec.cut_count += 1
            rec.max_speed = max(rec.max_speed, seg.spindle_speed)
            rec.max_feed = max(rec.max_feed, seg.feed)

            if seg_times:
                for st in seg_times:
                    if st.line_no == seg.line_no:
                        rec.total_cut_time += st.time_sec
                        break

        for rec in self.tools.values():
            if rec.cut_count > 0:
                rec.avg_speed = rec._speed_sum / rec.cut_count
                rec.avg_feed = rec._feed_sum / rec.cut_count
            threshold = get_tool_wear_params(self.cfg, rec.tool_no).get("wear_threshold", 0.3)
            rec.remaining_life = max(0.0, 1.0 - rec.cumulative_wear / threshold)

    def get_warnings(self):
        warnings = []
        for tno, rec in sorted(self.tools.items()):
            threshold = get_tool_wear_params(self.cfg, tno).get("wear_threshold", 0.3)
            if rec.cumulative_wear >= threshold:
                warnings.append({
                    "tool": tno,
                    "wear": rec.cumulative_wear,
                    "threshold": threshold,
                    "remaining": 0.0,
                    "message": f"T{tno} 累计磨损 {rec.cumulative_wear:.4f} 已达阈值 {threshold:.4f}，该换刀！"
                })
            elif rec.remaining_life < 0.2:
                warnings.append({
                    "tool": tno,
                    "wear": rec.cumulative_wear,
                    "threshold": threshold,
                    "remaining": rec.remaining_life,
                    "message": f"T{tno} 剩余寿命 {rec.remaining_life:.1%}，即将达到磨损阈值"
                })
        return warnings

    def reset(self):
        self.tools.clear()
        p = self._state_path()
        if os.path.exists(p):
            os.remove(p)
