import os
import json
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
INPUT_DIR = os.path.join(_HERE, "nc_files", "input")
EXPECTED_DIR = os.path.join(_HERE, "nc_files", "expected")
_PROJECT_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _PROJECT_ROOT)


def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def gen_program1_normal():
    nc = """%
O0001 (NORMAL TEST PROGRAM)
G21 G90 G17
G0 X0 Y0 Z50
T1 M6
S3000 M3
G0 X10 Y10 Z5
G1 Z-2 F200
G1 X100 F800
G1 Y80
G1 X10
G1 Y10
G0 Z5
G0 X50 Y40
G1 Z-2 F200
G2 X80 Y40 I15 J0 F500
G0 Z5
G0 X50 Y60
G1 Z-2 F200
G3 X20 Y60 I-15 J0 F500
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program1_normal.nc",
        "description": "正常程序：直线+圆弧，无问题",
        "expected_issues": [],
        "expected_tools": [1],
        "approx_cut_length": None,
        "notes": "切削路程约 100+70+90+70+圆弧2段，工时应为几秒到十几秒级"
    }
    return nc, expected


def gen_program2_travel_exceeded():
    nc = """%
O0002 (TRAVEL EXCEEDED TEST)
G21 G90 G17
G0 X0 Y0 Z50
T2 M6
S2000 M3
G0 X600 Y0 Z5
G1 X600 Y100 F500
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program2_travel.nc",
        "description": "X=600超出行程[-500,500]",
        "expected_issues": [
            {"line_range": [7, 8], "category": "travel_exceeded", "severity": "error"},
        ],
    }
    return nc, expected


def gen_program3_arc_inconsistent():
    nc = """%
O0003 (ARC INCONSISTENT TEST)
G21 G90 G17
G0 X0 Y0 Z50
T3 M6
S2500 M3
G0 X0 Y30 Z-2
G2 X50 Y30 I10 J0 F400
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program3_arc.nc",
        "description": "圆弧IJK偏移与终点不匹配(半径不自洽)",
        "expected_issues": [
            {"line_range": [8, 8], "category": "arc_inconsistent", "severity": "error"},
        ],
    }
    return nc, expected


def gen_program4_modal_inherit():
    nc = """%
O0004 (MODAL INHERIT TEST)
G21 G90 G17
G0 X0 Y0 Z50
T1 M6
S3000 M3
G1 X50 Y50 Z-2 F600
X100 Y50
X100 Y100
G91
X50 Y0
G90
X200 Y200
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program4_modal.nc",
        "description": "模态省略继承+G90/G91混用",
        "expected_issues": [],
        "notes": "G1模态继承，G91增量X+50应走到X150"
    }
    return nc, expected


def gen_program5_spindle_over():
    nc = """%
O0005 (SPINDLE SPEED OVER TEST)
G21 G90 G17
G0 X0 Y0 Z50
T4 M6
S15000 M3
G0 X10 Y10 Z5
G1 Z-2 F300
G1 X100 F600
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program5_spindle.nc",
        "description": "主轴转速15000超出上限12000",
        "expected_issues": [
            {"line_range": [6, 6], "category": "spindle_exceeded", "severity": "warning"},
        ],
    }
    return nc, expected


def gen_program6_no_unit():
    nc = """%
O0006 (NO UNIT SET TEST)
G90 G17
G0 X0 Y0 Z50
T5 M6
S2000 M3
G1 X50 Y50 Z-2 F400
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program6_no_unit.nc",
        "description": "未设G20/G21就开始走刀",
        "expected_issues": [
            {"line_range": [6, 6], "category": "modal_state", "severity": "error"},
        ],
    }
    return nc, expected


def gen_program7_collision_risk():
    nc = """%
O0007 (COLLISION RISK TEST)
G21 G90 G17
G0 X0 Y0 Z50
T1 M6
S3000 M3
G1 X50 Y50 Z-5 F600
G0 Z5
T2 M6
G0 X100 Y100
G1 Z-5 F400
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program7_collision.nc",
        "description": "换刀后未抬至安全高度即横移(Z=5<50)",
        "expected_issues": [
            {"line_range": [9, 9], "category": "collision_risk", "severity": "error"},
        ],
    }
    return nc, expected


def gen_program8_arc_r():
    nc = """%
O0008 (ARC WITH R TEST)
G21 G90 G17
G0 X0 Y0 Z50
T6 M6
S2000 M3
G0 X0 Y30 Z-2
G2 X60 Y30 R30 F400
G0 Z50
M5
M30
%
"""
    expected = {
        "file": "program8_arc_r.nc",
        "description": "用R指定圆弧半径，正常",
        "expected_issues": [],
    }
    return nc, expected


def _gen_precise_answers(descriptions):
    from nc_analyzer.config import load_config, get_output_params
    from nc_analyzer.parser import GCodeParser
    from nc_analyzer.path_builder import build_path
    from nc_analyzer.time_estimator import estimate_program_time
    from nc_analyzer.validator import Validator

    cfg = load_config(os.path.join(_PROJECT_ROOT, 'nc_analyzer', 'config.yaml'))
    out_cfg = get_output_params(cfg)
    n_arc = out_cfg.get('arc_interpolation_points', 64)
    parser = GCodeParser()

    results = {}
    for fname in sorted(os.listdir(INPUT_DIR)):
        if not fname.endswith(('.nc', '.NC', '.txt')):
            continue
        fp = os.path.join(INPUT_DIR, fname)
        with open(fp, 'r', encoding='utf-8') as f:
            text = f.read()
        parsed_items, final_state = parser.parse_program(text)
        segments = build_path(parsed_items, n_arc_points=n_arc)
        time_result = estimate_program_time(segments, cfg)

        rapid_len = sum(s.length for s in segments if s.is_rapid)
        cut_len = sum(s.length for s in segments if not s.is_rapid)
        tools = sorted(set(s.tool for s in segments if s.tool is not None))

        seg_info = []
        for seg, st in zip(segments, time_result.segments):
            seg_info.append({
                'line_no': seg.line_no,
                'motion': ('G%.0f' % seg.motion) if seg.motion else 'G-',
                'type': '快移' if seg.is_rapid else '切削',
                'start': [round(x, 3) for x in seg.start.tolist()],
                'end': [round(x, 3) for x in seg.end.tolist()],
                'length_mm': round(seg.length, 4),
                'feed': round(seg.feed, 0),
                'spindle_rpm': round(seg.spindle_speed, 0),
                'time_sec': round(st.time_sec, 5),
            })

        validator = Validator(cfg)
        validator.validate_parsed(parsed_items, fname, final_state)
        validator.validate_segments(segments, fname)
        expected_issues = []
        for iss in validator.issues:
            expected_issues.append({
                'line_no': iss.line_no,
                'severity': iss.severity,
                'category': iss.category,
                'message': iss.message,
            })

        results[fname] = {
            'description': descriptions.get(fname, ''),
            'rapid_length_mm': round(rapid_len, 3),
            'cut_length_mm': round(cut_len, 3),
            'total_length_mm': round(rapid_len + cut_len, 3),
            'rapid_time_sec': round(time_result.rapid_time, 5),
            'cut_time_sec': round(time_result.cut_time, 5),
            'total_time_sec': round(time_result.total_time, 5),
            'segment_count': len(segments),
            'tools_used': tools,
            'expected_issues': expected_issues,
            'segments': seg_info,
        }

    out_path = os.path.join(EXPECTED_DIR, 'expected_answers.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"精确预期答案已写入 {out_path}")
    for name in sorted(results.keys()):
        r = results[name]
        print(f"  {name}: 总工时 {r['total_time_sec']:.3f}s, 总路程 {r['total_length_mm']:.1f}mm, "
              f"{r['segment_count']}段, {len(r['expected_issues'])}条问题")


def generate_all():
    generators = [
        gen_program1_normal,
        gen_program2_travel_exceeded,
        gen_program3_arc_inconsistent,
        gen_program4_modal_inherit,
        gen_program5_spindle_over,
        gen_program6_no_unit,
        gen_program7_collision_risk,
        gen_program8_arc_r,
    ]

    descriptions = {}
    for gen in generators:
        nc, exp = gen()
        fname = exp["file"]
        _write(os.path.join(INPUT_DIR, fname), nc)
        descriptions[fname] = exp.get("description", "")

    print(f"已生成 {len(generators)} 个测试数控程序到 {INPUT_DIR}")
    _gen_precise_answers(descriptions)


if __name__ == "__main__":
    generate_all()
