import subprocess
import sys
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_HERE)
_PROJECT_ROOT2 = os.path.dirname(_PROJECT_ROOT)

print('PROJECT_ROOT:', _PROJECT_ROOT2)

r = subprocess.run(
    [sys.executable, '-m', 'nc_analyzer.cli',
     os.path.join(_PROJECT_ROOT, 'nc_files', 'input'), '--reset-wear'],
    capture_output=True, text=False,
    cwd=_PROJECT_ROOT2
)
print('[1] GBK编码崩溃测试')
print(f'   退出码: {r.returncode} (0=无崩溃)')
print(f'   stdout: {len(r.stdout)} bytes  stderr: {len(r.stderr)} bytes')
out = r.stdout.decode('utf-8')
lines = out.splitlines()
print(f'   共 {len(lines)} 行')

warnings = 0
errors_in_table = 0
for l in lines:
    if '⚠' in l or 'WARN' in l:
        warnings += 1
    if '错误' in l:
        errors_in_table += 1
print(f'   告警符号行: {warnings}')
print(f'   "错误"字样行: {errors_in_table}')

print()
print('[2] Quick模式校验完整性')
r2 = subprocess.run(
    [sys.executable, '-m', 'nc_analyzer.cli',
     os.path.join(_PROJECT_ROOT, 'nc_files', 'input'), '--quick', '--reset-wear'],
    capture_output=True, text=False,
    cwd=_PROJECT_ROOT2
)
out2 = r2.stdout.decode('utf-8')
issues_lines = 0
for l in out2.splitlines():
    for k in ['超行程', '圆弧不自洽', '撞刀风险', '模态状态', '转速超限', '进给超限']:
        if k in l:
            issues_lines += 1
            break
print(f'   快速模式检出问题: {issues_lines} 条')
print(f'   预期: 7 条, 匹配: {issues_lines == 7}')
