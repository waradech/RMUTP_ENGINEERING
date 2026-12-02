"""RMUTP ENGINEERING | scripts/gen_avatars.py: สร้างรูปโปรไฟล์เริ่มต้น (SVG) ของพนักงาน E001-E055

วิธีรัน (จากโฟลเดอร์รากของโปรเจกต์):  .venv\\Scripts\\python.exe scripts/gen_avatars.py
ผลลัพธ์:
  frontend/static/avatars/E001.svg ... E055.svg   (profile_image_path = 'avatars/E001.svg' ใน sql/demo_data.sql)
  backend/app/static/img/avatar-fallback.svg       (รูปสำรองเมื่อพนักงานไม่มีรูปหรือไฟล์หาย)

- ภาพมินิมอล: วงกลมพื้นหลัง + ศีรษะ + ไหล่ + ทรงผม + แว่นตา (บางคน) โทนเขียวมรกต-เทา
- ใช้เฉพาะสีในชุดสีของระบบ (ตรวจใน pytest) และไม่มี script/ลิงก์ภายนอกในไฟล์ SVG
- ทุกคนได้ชุดลักษณะไม่ซ้ำกัน (เลือกจากชุดค่าผสมทั้งหมดด้วย random seed คงที่ รันซ้ำได้ผลเดิม)
"""
from __future__ import annotations

import itertools
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AVATAR_DIR = ROOT / 'frontend' / 'static' / 'avatars'
FALLBACK = ROOT / 'backend' / 'app' / 'static' / 'img' / 'avatar-fallback.svg'
EMP_IDS = [f'E{n:03d}' for n in range(1, 56)]

EMERALD, MINT, MINT_LIGHT, FOREST, TINT = '#059669', '#10B981', '#34D399', '#064E3B', '#ECFDF5'
WHITE, LINE, MUTED, INK, BG = '#FFFFFF', '#D9DDE1', '#777E87', '#17191C', '#F8F9FA'

BACKGROUNDS = [TINT, LINE, MINT_LIGHT, MINT, EMERALD, FOREST]
SHIRTS = [EMERALD, FOREST, MINT, MUTED, INK]
HAIR_COLORS = [INK, FOREST, MUTED]
HAIR_STYLES = ['short', 'side', 'long', 'bun', 'curly', 'crop']

# ทรงผม: วาดทับศีรษะ (ศีรษะ = วงกลม cx 64, cy 54, r 22)
HAIR = {
    'short': '<path d="M42 52c0-15 10-24 22-24s22 9 22 24c-6-7-13-10-22-10s-16 3-22 10z" fill="{c}"/>',
    'side': '<path d="M41 54c-1-17 10-27 24-27 13 0 22 9 22 22-9-1-20-5-28-12-4 7-10 13-18 17z" fill="{c}"/>',
    'long': '<path d="M40 86V52c0-16 11-25 24-25s24 9 24 25v34h-9V54c-5-6-11-9-15-9s-10 3-15 9v32z" fill="{c}"/>',
    'bun': '<circle cx="64" cy="25" r="9" fill="{c}"/><path d="M42 52c0-14 10-22 22-22s22 8 22 22c-5-6-13-9-22-9s-17 3-22 9z" fill="{c}"/>',
    'curly': ('<g fill="{c}"><circle cx="48" cy="40" r="9"/><circle cx="58" cy="33" r="9"/><circle cx="70" cy="33" r="9"/>'
              '<circle cx="80" cy="40" r="9"/><circle cx="44" cy="50" r="6"/><circle cx="84" cy="50" r="6"/></g>'),
    'crop': '<path d="M43 47c2-12 11-18 21-18s19 6 21 18c-6-3-13-5-21-5s-15 2-21 5z" fill="{c}"/>',
}


def avatar_svg(label: str, bg: str, shirt: str, hair_color: str, hair: str, glasses: bool) -> str:
    face = WHITE
    face_stroke = f' stroke="{LINE}" stroke-width="1.5"' if bg in (TINT, LINE) else ''
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128" role="img" '
        f'aria-label="รูปโปรไฟล์ {label}">',
        f'<circle cx="64" cy="64" r="64" fill="{bg}"/>',
        # ไหล่/เสื้อ (ตัดด้วยวงกลมพื้นหลังผ่าน clipPath ให้อยู่ในกรอบวงกลม)
        '<clipPath id="c"><circle cx="64" cy="64" r="64"/></clipPath>',
        '<g clip-path="url(#c)">',
        f'<path d="M18 128c2-24 20-38 46-38s44 14 46 38z" fill="{shirt}"/>',
        f'<path d="M55 90l9 12 9-12z" fill="{face}"/>',
        f'<rect x="57" y="70" width="14" height="18" rx="6" fill="{face}"{face_stroke}/>',
        f'<circle cx="64" cy="54" r="22" fill="{face}"{face_stroke}/>',
        HAIR[hair].format(c=hair_color),
        f'<circle cx="56" cy="57" r="2.2" fill="{INK}"/><circle cx="72" cy="57" r="2.2" fill="{INK}"/>',
        f'<path d="M58 66c3 3 9 3 12 0" fill="none" stroke="{MUTED}" stroke-width="2" stroke-linecap="round"/>',
    ]
    if glasses:
        parts.append(f'<g fill="none" stroke="{INK}" stroke-width="2"><circle cx="56" cy="57" r="6"/>'
                     f'<circle cx="72" cy="57" r="6"/><path d="M62 57h4"/></g>')
    parts += ['</g>', '</svg>']
    return ''.join(parts) + '\n'


def fallback_svg() -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128" role="img" aria-label="ไม่มีรูปโปรไฟล์">'
            f'<circle cx="64" cy="64" r="64" fill="{LINE}"/>'
            '<clipPath id="c"><circle cx="64" cy="64" r="64"/></clipPath>'
            f'<g clip-path="url(#c)" fill="{MUTED}"><circle cx="64" cy="52" r="22"/>'
            '<path d="M18 128c2-26 20-40 46-40s44 14 46 40z"/></g></svg>\n')


def combos() -> list[tuple]:
    """ชุดลักษณะที่ใช้ได้ (สีเสื้อ/ผมต้องไม่กลืนกับพื้นหลัง) สุ่มลำดับด้วย seed คงที่"""
    valid = [c for c in itertools.product(BACKGROUNDS, SHIRTS, HAIR_COLORS, HAIR_STYLES, (False, True))
             if c[1] != c[0] and c[2] != c[0] and not (c[0] == FOREST and c[1] == INK) and not (c[0] == FOREST and c[2] == INK)]
    random.Random(2026).shuffle(valid)
    return valid


def main() -> None:
    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    FALLBACK.parent.mkdir(parents=True, exist_ok=True)
    chosen = combos()[:len(EMP_IDS)]
    assert len(set(chosen)) == len(EMP_IDS)
    for emp_id, (bg, shirt, hair_color, hair, glasses) in zip(EMP_IDS, chosen):
        (AVATAR_DIR / f'{emp_id}.svg').write_text(avatar_svg(emp_id, bg, shirt, hair_color, hair, glasses), encoding='utf-8', newline='\n')
    FALLBACK.write_text(fallback_svg(), encoding='utf-8', newline='\n')
    print(f'written {len(EMP_IDS)} avatars -> {AVATAR_DIR.relative_to(ROOT)} | fallback -> {FALLBACK.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
