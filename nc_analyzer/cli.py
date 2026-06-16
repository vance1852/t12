import argparse
import os
import sys
import glob as glob_mod
import io

from .config import load_config, get_output_params
from .parser import GCodeParser
from .path_builder import build_path
from .time_estimator import estimate_program_time
from .tool_wear import ToolWearTracker
from .validator import Validator
from .reporter import (
    print_summary_table, print_issues, print_program_detail,
    export_csv, export_json,
)


def _fix_encoding():
    if sys.stdout and hasattr(sys.stdout, "encoding"):
        enc = sys.stdout.encoding or ""
        if enc.lower() not in ("utf-8", "utf8"):
            try:
                sys.stdout = io.TextIOWrapper(
                    sys.stdout.buffer, encoding="utf-8", errors="replace",
                    line_buffering=True if hasattr(sys.stdout, "line_buffering") else False
                )
            except Exception:
                pass
    if sys.stderr and hasattr(sys.stderr, "encoding"):
        enc = sys.stderr.encoding or ""
        if enc.lower() not in ("utf-8", "utf8"):
            try:
                sys.stderr = io.TextIOWrapper(
                    sys.stderr.buffer, encoding="utf-8", errors="replace"
                )
            except Exception:
                pass


def _can_print_unicode():
    if sys.stdout and hasattr(sys.stdout, "encoding"):
        enc = (sys.stdout.encoding or "").lower()
        return "utf" in enc
    return False


def _safe_print(text="", end="\n"):
    if _can_print_unicode():
        print(text, end=end)
    else:
        text = (text or "").replace("⚠", "[WARN]").replace("✓", "[OK]").replace("✗", "[FAIL]")
        sys.stdout.write(str(text) + end)
        sys.stdout.flush()


def process_file(filepath, cfg, parser, validator, wear_tracker, quick=False):
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    parsed_items, final_state = parser.parse_program(text)

    before = len(validator.issues)
    validator.validate_parsed(parsed_items, os.path.basename(filepath), final_state)

    out_cfg = get_output_params(cfg)
    n_arc = out_cfg.get("arc_interpolation_points", 64)
    segments = build_path(parsed_items, n_arc_points=n_arc)

    validator.validate_segments(segments, os.path.basename(filepath))
    file_issues = validator.issues[before:]
    for iss in file_issues:
        if not iss.file_name:
            iss.file_name = os.path.basename(filepath)

    if quick:
        total_cut_length = sum(s.length for s in segments if not s.is_rapid)
        tools = sorted(set(s.tool for s in segments if s.tool is not None))
        return {
            "file": filepath,
            "time_result": None,
            "segments": [],
            "seg_times": [],
            "total_cut_length": round(total_cut_length, 2),
            "tools": tools,
            "issue_count": len(file_issues),
        }

    time_result = estimate_program_time(segments, cfg)

    if wear_tracker:
        wear_tracker.accumulate(segments, time_result.segments)

    total_cut_length = sum(s.length for s in segments if not s.is_rapid)
    tools = sorted(set(s.tool for s in segments if s.tool is not None))

    return {
        "file": filepath,
        "time_result": time_result,
        "segments": segments,
        "seg_times": time_result.segments,
        "total_cut_length": total_cut_length,
        "tools": tools,
        "issue_count": len(file_issues),
    }


def main():
    _fix_encoding()

    ap = argparse.ArgumentParser(description="数控程序批量分析工具")
    ap.add_argument("input_dir", help="包含 .nc 文件的输入目录")
    ap.add_argument("-o", "--output", default=None, help="输出目录 (默认: ./output)")
    ap.add_argument("-c", "--config", default=None, help="配置文件路径")
    ap.add_argument("--quick", action="store_true", help="快速模式: 只做校验不估算工时/磨损")
    ap.add_argument("--detail", action="store_true", help="显示每个程序的逐段明细")
    ap.add_argument("--reset-wear", action="store_true", help="重置刀具磨损累计")
    ap.add_argument("--state-dir", default=None, help="刀具磨损状态文件目录")

    args = ap.parse_args()

    if not os.path.isdir(args.input_dir):
        print(f"错误: 输入目录不存在: {args.input_dir}")
        sys.exit(1)

    cfg = load_config(args.config)
    output_dir = args.output or os.path.join(os.path.dirname(args.input_dir), "output")
    state_dir = args.state_dir or output_dir

    parser = GCodeParser()
    validator = Validator(cfg)
    wear_tracker = None if args.quick else ToolWearTracker(cfg, state_dir=state_dir)

    if args.reset_wear and wear_tracker:
        wear_tracker.reset()

    nc_files = sorted(set(
        glob_mod.glob(os.path.join(args.input_dir, "*.nc"))
        + glob_mod.glob(os.path.join(args.input_dir, "*.NC"))
        + glob_mod.glob(os.path.join(args.input_dir, "*.txt"))
    ))

    if not nc_files:
        print(f"未在 {args.input_dir} 找到数控程序文件 (.nc / .NC / .txt)")
        sys.exit(1)

    print(f"找到 {len(nc_files)} 个数控程序文件")
    mode = "快速校验" if args.quick else "完整分析"
    print(f"运行模式: {mode}\n")

    results = []
    all_issues = []

    for fp in nc_files:
        fname = os.path.basename(fp)
        print(f"  处理: {fname} ...", end=" ")
        try:
            r = process_file(fp, cfg, parser, validator, wear_tracker, quick=args.quick)
            results.append(r)
            n_issues = r.get("issue_count", 0)
            iss_mark = f"⚠ {n_issues}问题" if n_issues > 0 else "✓"
            print(iss_mark)
        except Exception as e:
            print(f"✗ 解析失败: {e}")
            results.append({
                "file": fp, "time_result": None, "segments": [],
                "seg_times": [], "total_cut_length": 0, "tools": [],
                "issue_count": 0,
            })

    all_issues = list(validator.issues)

    print_summary_table(results, wear_tracker or ToolWearTracker(cfg, state_dir=state_dir))
    print_issues(all_issues)

    if args.detail and not args.quick:
        for r in results:
            if r.get("segments"):
                print_program_detail(r)

    export_csv(results, all_issues, wear_tracker or ToolWearTracker(cfg, state_dir=state_dir), output_dir)
    export_json(results, all_issues, wear_tracker or ToolWearTracker(cfg, state_dir=state_dir), output_dir)

    if wear_tracker:
        wear_tracker.save_state()

    print(f"\n结果已导出至: {output_dir}")
    print(f"  summary.csv  - 汇总表")
    print(f"  detail.csv   - 逐段明细")
    print(f"  issues.csv   - 问题清单")
    print(f"  tool_wear.csv - 刀具磨损")
    print(f"  analysis_result.json - 完整JSON")


if __name__ == "__main__":
    main()
