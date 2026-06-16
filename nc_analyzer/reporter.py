import csv
import json
import os
from typing import Dict, List, Any
from .time_estimator import ProgramTimeResult
from .tool_wear import ToolWearTracker, ToolRecord
from .validator import ValidationIssue
from .path_builder import PathSegment


def _fmt_time(seconds):
    if seconds < 60:
        return f"{seconds:.1f}s"
    m = int(seconds // 60)
    s = seconds % 60
    if m < 60:
        return f"{m}m{s:.0f}s"
    h = int(m // 60)
    m2 = m % 60
    return f"{h}h{m2}m{s:.0f}s"


def print_summary_table(results: List[Dict], wear_tracker: ToolWearTracker):
    print("\n" + "=" * 90)
    print("数控程序批量分析汇总")
    print("=" * 90)

    header = f"{'文件':<20} {'总工时':>10} {'快移':>10} {'切削':>10} {'切削路程':>12} {'刀具':>8} {'问题':>6}"
    print(header)
    print("-" * 90)

    for r in results:
        fname = os.path.basename(r["file"])
        t = r.get("time_result")
        if t:
            total = _fmt_time(t.total_time)
            rapid = _fmt_time(t.rapid_time)
            cut = _fmt_time(t.cut_time)
        else:
            total = rapid = cut = "-"
        cut_len = r.get("total_cut_length", 0)
        tools = ",".join(f"T{n}" for n in r.get("tools", []))
        n_issues = r.get("issue_count", 0)
        print(f"{fname:<20} {total:>10} {rapid:>10} {cut:>10} {cut_len:>10.1f}mm {tools:>8} {n_issues:>6}")

    print("-" * 90)

    print("\n刀具磨损汇总")
    print("-" * 60)
    header2 = f"{'刀具':>6} {'切削路程':>12} {'切削时间':>12} {'累计磨损':>10} {'剩余寿命':>10}"
    print(header2)
    print("-" * 60)

    for tno in sorted(wear_tracker.tools.keys()):
        rec = wear_tracker.tools[tno]
        cut_len = f"{rec.total_cut_length:.1f}mm"
        cut_time = _fmt_time(rec.total_cut_time)
        wear = f"{rec.cumulative_wear:.4f}"
        remain = f"{rec.remaining_life:.1%}"
        print(f"  T{tno:<4} {cut_len:>12} {cut_time:>12} {wear:>10} {remain:>10}")

    print("-" * 60)

    warnings = wear_tracker.get_warnings()
    if warnings:
        print("\n⚠ 刀具磨损告警:")
        for w in warnings:
            print(f"  {w['message']}")


def print_issues(issues: List[ValidationIssue]):
    print("\n校验问题清单")
    print("=" * 100)
    if not issues:
        print("  无问题")
        return

    header = f"{'文件':<16} {'行号':>6} {'严重度':>8} {'类别':<18} {'描述':<50}"
    print(header)
    print("-" * 100)

    for iss in issues:
        fname = os.path.basename(iss.file_name) if iss.file_name else ""
        sev_map = {"error": "错误", "warning": "警告", "info": "提示"}
        sev = sev_map.get(iss.severity, iss.severity)
        cat_map = {
            "travel_exceeded": "超行程",
            "feed_exceeded": "进给超限",
            "spindle_exceeded": "转速超限",
            "arc_inconsistent": "圆弧不自洽",
            "collision_risk": "撞刀风险",
            "modal_state": "模态状态",
        }
        cat = cat_map.get(iss.category, iss.category)
        print(f"{fname:<16} {iss.line_no:>6} {sev:>8} {cat:<18} {iss.message:<50}")

    print("-" * 100)
    errors = sum(1 for i in issues if i.severity == "error")
    warns = sum(1 for i in issues if i.severity == "warning")
    print(f"  共 {len(issues)} 条问题: {errors} 错误, {warns} 警告")


def print_program_detail(r: Dict):
    fname = os.path.basename(r["file"])
    print(f"\n{'=' * 70}")
    print(f"程序明细: {fname}")
    print("=" * 70)

    t = r.get("time_result")
    if t:
        print(f"  总工时: {_fmt_time(t.total_time)}  "
              f"快移: {_fmt_time(t.rapid_time)}  "
              f"切削: {_fmt_time(t.cut_time)}")

    segments = r.get("segments", [])
    print(f"\n  {'行号':>6} {'运动':>4} {'类型':>6} {'路程(mm)':>10} {'进给':>8} {'转速':>8} {'时间':>8}")
    print("  " + "-" * 60)
    for seg, st in zip(segments, r.get("seg_times", [])):
        motion_map = {0: "G0", 1: "G1", 2: "G2", 3: "G3", 28: "G28"}
        motion = motion_map.get(seg.motion or 0, f"G{seg.motion or 0}")
        typ = "快移" if seg.is_rapid else "切削"
        print(f"  {seg.line_no:>6} {motion:>4} {typ:>6} {seg.length:>10.2f} "
              f"{seg.feed:>8.0f} {seg.spindle_speed:>8.0f} {_fmt_time(st.time_sec):>8}")

    tools = r.get("tools", [])
    if tools:
        print(f"\n  使用刀具: {', '.join(f'T{n}' for n in tools)}")


def export_csv(results: List[Dict], issues: List[ValidationIssue], wear_tracker: ToolWearTracker, output_dir: str):
    os.makedirs(output_dir, exist_ok=True)

    summary_path = os.path.join(output_dir, "summary.csv")
    with open(summary_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["文件", "总工时(s)", "快移工时(s)", "切削工时(s)",
                     "切削路程(mm)", "刀具", "问题数"])
        for r in results:
            t = r.get("time_result")
            fname = os.path.basename(r["file"])
            if t:
                w.writerow([fname, f"{t.total_time:.2f}", f"{t.rapid_time:.2f}",
                            f"{t.cut_time:.2f}", f"{r.get('total_cut_length', 0):.1f}",
                            ",".join(f"T{n}" for n in r.get("tools", [])),
                            r.get("issue_count", 0)])
            else:
                w.writerow([fname, "", "", "", "", "", r.get("issue_count", 0)])

    detail_path = os.path.join(output_dir, "detail.csv")
    with open(detail_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["文件", "行号", "运动", "类型", "起点X", "起点Y", "起点Z",
                     "终点X", "终点Y", "终点Z", "路程(mm)", "进给", "转速", "时间(s)"])
        for r in results:
            fname = os.path.basename(r["file"])
            for seg, st in zip(r.get("segments", []), r.get("seg_times", [])):
                motion_map = {0: "G0", 1: "G1", 2: "G2", 3: "G3", 28: "G28"}
                motion = motion_map.get(seg.motion or 0, f"G{seg.motion or 0}")
                typ = "快移" if seg.is_rapid else "切削"
                w.writerow([fname, seg.line_no, motion, typ,
                            f"{seg.start[0]:.3f}", f"{seg.start[1]:.3f}", f"{seg.start[2]:.3f}",
                            f"{seg.end[0]:.3f}", f"{seg.end[1]:.3f}", f"{seg.end[2]:.3f}",
                            f"{seg.length:.3f}", f"{seg.feed:.0f}", f"{seg.spindle_speed:.0f}",
                            f"{st.time_sec:.3f}"])

    issues_path = os.path.join(output_dir, "issues.csv")
    with open(issues_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["文件", "行号", "严重度", "类别", "描述"])
        for iss in issues:
            w.writerow([os.path.basename(iss.file_name), iss.line_no,
                        iss.severity, iss.category, iss.message])

    wear_path = os.path.join(output_dir, "tool_wear.csv")
    with open(wear_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["刀具", "切削路程(mm)", "切削时间(s)", "累计磨损", "剩余寿命"])
        for tno in sorted(wear_tracker.tools.keys()):
            rec = wear_tracker.tools[tno]
            w.writerow([f"T{tno}", f"{rec.total_cut_length:.1f}", f"{rec.total_cut_time:.1f}",
                        f"{rec.cumulative_wear:.4f}", f"{rec.remaining_life:.2%}"])


def export_json(results: List[Dict], issues: List[ValidationIssue], wear_tracker: ToolWearTracker, output_dir: str):
    os.makedirs(output_dir, exist_ok=True)

    data = {
        "programs": [],
        "tools": {},
        "issues": [],
    }

    for r in results:
        t = r.get("time_result")
        prog = {
            "file": os.path.basename(r["file"]),
            "time": {
                "total": t.total_time if t else 0,
                "rapid": t.rapid_time if t else 0,
                "cut": t.cut_time if t else 0,
            } if t else {},
            "total_cut_length": r.get("total_cut_length", 0),
            "tools": r.get("tools", []),
            "issue_count": r.get("issue_count", 0),
            "segments": [],
        }
        for seg, st in zip(r.get("segments", []), r.get("seg_times", [])):
            s = {
                "line_no": seg.line_no,
                "motion": seg.motion,
                "is_rapid": seg.is_rapid,
                "start": [float(v) for v in seg.start],
                "end": [float(v) for v in seg.end],
                "length": seg.length,
                "feed": seg.feed,
                "spindle_speed": seg.spindle_speed,
                "time_sec": st.time_sec,
            }
            prog["segments"].append(s)
        data["programs"].append(prog)

    for tno in sorted(wear_tracker.tools.keys()):
        rec = wear_tracker.tools[tno]
        data["tools"][f"T{tno}"] = {
            "total_cut_length": rec.total_cut_length,
            "total_cut_time": rec.total_cut_time,
            "cumulative_wear": rec.cumulative_wear,
            "remaining_life": rec.remaining_life,
            "avg_speed": rec.avg_speed,
            "avg_feed": rec.avg_feed,
        }

    for iss in issues:
        data["issues"].append({
            "file": os.path.basename(iss.file_name),
            "line_no": iss.line_no,
            "severity": iss.severity,
            "category": iss.category,
            "message": iss.message,
        })

    json_path = os.path.join(output_dir, "analysis_result.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
