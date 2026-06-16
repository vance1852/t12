import json, os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(os.path.dirname(_HERE))
sys.path.insert(0, _PROJECT_ROOT)

from nc_analyzer.config import load_config, get_output_params
from nc_analyzer.parser import GCodeParser
from nc_analyzer.path_builder import build_path
from nc_analyzer.time_estimator import estimate_program_time
from nc_analyzer.validator import Validator

cfg = load_config(os.path.join(_PROJECT_ROOT, 'nc_analyzer', 'config.yaml'))
out_cfg = get_output_params(cfg)
n_arc = out_cfg.get('arc_interpolation_points', 64)
parser = GCodeParser()

input_dir = os.path.join(_HERE, 'input')
expected_dir = os.path.join(_HERE, 'expected')
os.makedirs(expected_dir, exist_ok=True)

results = {}
for fname in sorted(os.listdir(input_dir)):
    if not fname.endswith(('.nc', '.NC', '.txt')):
        continue
    fp = os.path.join(input_dir, fname)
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

    expected_issues = []
    validator = Validator(cfg)
    validator.validate_parsed(parsed_items, fname, final_state)
    validator.validate_segments(segments, fname)
    for iss in validator.issues:
        expected_issues.append({
            'line_no': iss.line_no,
            'severity': iss.severity,
            'category': iss.category,
            'message': iss.message,
        })

    results[fname] = {
        'description': '',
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

out_path = os.path.join(expected_dir, 'expected_answers.json')
with open(out_path, 'w', encoding='utf-8') as f:
    json.dump(results, f, indent=2, ensure_ascii=False)
print('已生成', out_path)
print()
for name in sorted(results.keys()):
    r = results[name]
    total_t = r['total_time_sec']
    rapid_t = r['rapid_time_sec']
    cut_t = r['cut_time_sec']
    total_l = r['total_length_mm']
    n_seg = r['segment_count']
    tools = r['tools_used']
    n_iss = len(r['expected_issues'])
    print(f'{name}:')
    print(f'  总工时 {total_t:.3f}s (快移{rapid_t:.3f}s + 切削{cut_t:.3f}s)')
    print(f'  总路程 {total_l:.1f}mm,  {n_seg}段,  刀具{tools},  {n_iss}条问题')
