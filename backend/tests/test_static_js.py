"""ตรวจโครงสร้างวงเล็บของไฟล์ JavaScript ทุกไฟล์ (ไม่มี Node.js ในเครื่อง จึงตรวจแบบเบื้องต้นด้วย Python)

จับข้อผิดพลาดประเภท "วงเล็บเกิน/ขาด/ปิดผิดชนิด" ซึ่งทำให้ทั้งไฟล์ไม่ทำงาน (เคยเกิดใน crm.js ระหว่างพัฒนาชุดที่ 2)
รองรับสตริง '…' "…" template literal `…${…}…` และคอมเมนต์ // กับ /* */
"""
from pathlib import Path

import pytest

JS_DIR = Path(__file__).resolve().parents[1] / 'app' / 'static' / 'js'
PAIRS = {'(': ')', '[': ']', '{': '}'}


def bracket_problem(src: str) -> str | None:
    stack, mode, i, line = [], [None], 0, 1
    while i < len(src):
        ch = src[i]
        if ch == '\n':
            line += 1
        m = mode[-1]
        if m in ("'", '"', '`'):
            if ch == '\\':
                i += 2
                continue
            if ch == m:
                mode.pop()
            elif m == '`' and src.startswith('${', i):
                mode.append(None); stack.append(('${', line)); i += 2
                continue
        else:
            if src.startswith('//', i) and (i == 0 or src[i - 1] != ':'):
                i = src.find('\n', i)
                if i < 0:
                    break
                continue
            if src.startswith('/*', i):
                end = src.find('*/', i)
                line += src.count('\n', i, end)
                i = end + 2
                continue
            if ch in '\'"`':
                mode.append(ch)
            elif ch in PAIRS:
                stack.append((ch, line))
            elif ch in ')]}':
                if not stack:
                    return f'มี {ch} เกินที่บรรทัด {line}'
                opened, at = stack.pop()
                if opened == '${':
                    mode.pop()
                    if ch != '}':
                        return f'template literal ปิดผิดที่บรรทัด {line}'
                elif PAIRS[opened] != ch:
                    return f'{opened} จากบรรทัด {at} ถูกปิดด้วย {ch} ที่บรรทัด {line}'
        i += 1
    return f'{stack[-1][0]} จากบรรทัด {stack[-1][1]} ไม่ถูกปิด' if stack else None


@pytest.mark.parametrize('path', sorted(JS_DIR.glob('*.js')), ids=lambda p: p.name)
def test_javascript_brackets_balanced(path):
    assert bracket_problem(path.read_text(encoding='utf-8')) is None


def test_checker_detects_known_mistakes():
    assert bracket_problem("f(a(b));") is None
    assert 'เกิน' in bracket_problem("f(a(b)));")
    assert 'ไม่ถูกปิด' in bracket_problem("f(a(b);")
    assert bracket_problem("const s = `x ${a.map((y) => y)} ')'`; // )") is None
    assert 'ถูกปิดด้วย' in bracket_problem("f([1, 2)];")
