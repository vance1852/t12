import json
import os
import sys
import subprocess

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
sys.path.insert(0, _PROJECT_ROOT)


def main():
    expected_path = os.path.join(_HERE, 'expected', 'expected_answers.json')
    with open(expected_path, 'r', encoding='utf-8') as f:
        expected = json.load(f)

    input_dir = os.path.join(_HERE, 'input')

    from nc_analyzer.config import load_config, get_output_params
    from nc_analyzer.parser import GCodeParser
    from nc_analyzer.path_builder import build_path
    from nc_analyzer.time_estimator import estimate_program_time
    from nc_analyzer.validator import Validator

    cfg = load_config(os.path.join(_PROJECT_ROOT, 'nc_analyzer', 'config.yaml'))
    out_cfg = get_output_params(cfg)
    n_arc = out_cfg.get('arc_interpolation_points', 64)
    parser = GCodeParser()

    all_ok = True
    print("=" * 70)
    print("核对运行结果 vs expected_answers.json")
    print("=" * 70)

    for fname in sorted(expected.keys()):
        exp = expected[fname]
        fp = os.path.join(input_dir, fname)
        with open(fp, 'r', encoding='utf-8') as f:
            text = f.read()
        parsed_items, final_state = parser.parse_program(text)
        segments = build_path(parsed_items, n_arc_points=n_arc)
        time_result = estimate_program_time(segments, cfg)

        rapid_len = round(sum(s.length for s in segments if s.is_rapid), 3)
        cut_len = round(sum(s.length for s in segments if not s.is_rapid), 3)
        total_len = round(rapid_len + cut_len, 3)
        rapid_t = round(time_result.rapid_time, 5)
        cut_t = round(time_result.cut_time, 5)
        total_t = round(time_result.total_time, 5)
        n_seg = len(segments)
        tools = sorted(set(s.tool for s in segments if s.tool is not None))

        validator = Validator(cfg)
        validator.validate_parsed(parsed_items, fname, final_state)
        validator.validate_segments(segments, fname)
        actual_issues = []
        for iss in validator.issues:
            actual_issues.append((iss.line_no, iss.severity, iss.category))
        expected_issues = []
        for iss in exp['expected_issues']:
            expected_issues.append((iss['line_no'], iss['severity'], iss['category']))

        ok = True
        diffs = []
        def check(name, a, b):
            nonlocal ok
            if a != b:
                ok = False
                diffs.append(f"    {name}: 实际{a} vs 预期{b}")

        check('快移路程(mm)', rapid_len, exp['rapid_length_mm'])
        check('切削路程(mm)', cut_len, exp['cut_length_mm'])
        check('总路程(mm)', total_len, exp['total_length_mm'])
        check('快移工时(s)', rapid_t, exp['rapid_time_sec'])
        check('切削工时(s)', cut_t, exp['cut_time_sec'])
        check('总工时(s)', total_t, exp['total_time_sec'])
        check('段数', n_seg, exp['segment_count'])
        check('刀具列表', tools, exp['tools_used'])
        check('问题(行号,严重度,类别)', sorted(actual_issues), sorted(expected_issues))

        status = "✓ 匹配" if ok else "✗ 不匹配"
        if not ok:
            all_ok = False
        print(f"\n{fname}: {status}")
        if not ok:
            for d in diffs:
                print(d)

    print()
    print("=" * 70)
    if all_ok:
        print("✓ 全部核对通过！")
    else:
        print("✗ 存在不匹配项，请检查上面的差异")
        sys.exit(1)


if __name__ == "__main__":
    main()
