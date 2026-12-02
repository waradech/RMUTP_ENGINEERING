"""รูปโปรไฟล์พนักงาน (employees.profile_image_path)

- profile_image_path เก็บเป็นพาธสัมพัทธ์ใต้ MEDIA_ROOT (ค่าเริ่มต้น frontend/static) เช่น
    'avatars/E001.svg'                 รูปเริ่มต้นที่สร้างด้วย scripts/gen_avatars.py
    'uploads/avatars/E001-<hex>.png'   รูปที่อัปโหลดผ่าน PUT /employees/{emp_id}/profile-image
- API คืน profile_image_url ('/media/...') เฉพาะเมื่อไฟล์มีอยู่จริง ถ้าไม่มีหรือพาธผิดรูปแบบคืน null
  แล้วหน้าเว็บแสดงรูปสำรอง (FALLBACK_URL)
- ไฟล์อัปโหลด: รับเฉพาะ .jpg/.jpeg/.png/.webp ไม่เกิน 2 MB และต้องตรงกันทั้ง 3 อย่าง
  (นามสกุลไฟล์, Content-Type ที่ส่งมา, ลายเซ็นไบต์ต้นไฟล์) ไม่รับ SVG จากผู้ใช้ (SVG มี script ได้)
- ชื่อไฟล์ที่บันทึกสร้างโดยระบบ (ไม่ใช้ชื่อไฟล์ของผู้ใช้) จึงไม่มี path traversal
"""
from __future__ import annotations

import re
from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from .config import Settings, get_settings
from .db import get_conn
from .security import optional_user

MEDIA_URL = '/media/'
FALLBACK_URL = '/static/img/avatar-fallback.svg'
UPLOAD_DIR = 'uploads/avatars'
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
PATH_RE = re.compile(r'(?:avatars|uploads/avatars)/[A-Za-z0-9][A-Za-z0-9_-]{0,100}\.(?:svg|png|jpg|jpeg|webp)')
MEDIA_TYPES = {'.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}
# Content-Type ที่รับ -> (นามสกุลที่ระบบใช้บันทึก, นามสกุลไฟล์ต้นทางที่ยอมรับ)
UPLOAD_TYPES = {'image/jpeg': ('jpg', ('.jpg', '.jpeg')), 'image/png': ('png', ('.png',)), 'image/webp': ('webp', ('.webp',))}
ALLOWED_EXTS = ('.jpg', '.jpeg', '.png', '.webp')
# ไฟล์รูปถูกส่งด้วย CSP แบบปิดทุกอย่าง: ถึงเปิดไฟล์ตรง ๆ ก็รัน script ไม่ได้
MEDIA_CSP = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"


def resolve_media(root: Path, rel: str | None) -> Path | None:
    """แปลงพาธสัมพัทธ์เป็นไฟล์จริงใต้ root (คืน None ถ้ารูปแบบไม่ถูกต้องหรือหลุดออกนอก root)"""
    if not rel or not PATH_RE.fullmatch(rel):
        return None
    base = Path(root).resolve()
    target = (base / rel).resolve()
    return target if target.is_relative_to(base) else None


def image_url(settings: Settings, rel: str | None) -> str | None:
    target = resolve_media(settings.media_root, rel)
    return MEDIA_URL + rel if target is not None and target.is_file() else None


def with_image(settings: Settings, row: dict | None) -> dict | None:
    if row is not None:
        row['profile_image_url'] = image_url(settings, row.get('profile_image_path'))
    return row


def sniff_image(data: bytes) -> str | None:
    """ชนิดรูปจากลายเซ็นไบต์ของไฟล์ (magic bytes + โครงสร้างพื้นฐาน) ไม่เชื่อนามสกุลหรือ Content-Type อย่างเดียว
    - PNG : 8 ไบต์ลายเซ็น ตามด้วย chunk แรกชื่อ IHDR
    - JPEG: ขึ้นต้น FF D8 FF และจบด้วย EOI (FF D9)
    - WEBP: RIFF....WEBP และขนาดใน header ตรงกับขนาดไฟล์จริง
    (ไม่ได้ถอดรหัสภาพทั้งไฟล์ เพราะไม่ใช้ library ประมวลผลภาพเพิ่ม)"""
    if data.startswith(b'\x89PNG\r\n\x1a\n') and data[12:16] == b'IHDR':
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff') and data.rstrip(b'\x00').endswith(b'\xff\xd9'):
        return 'image/jpeg'
    if len(data) >= 16 and data[:4] == b'RIFF' and data[8:12] == b'WEBP' and int.from_bytes(data[4:8], 'little') + 8 == len(data):
        return 'image/webp'
    return None


def declared_type(content_type: str | None) -> str:
    return (content_type or '').split(';', 1)[0].strip().lower()


def precheck_upload(filename: str, content_type: str | None, content_length: str | None) -> None:
    """ตรวจก่อนอ่านเนื้อไฟล์ (ปฏิเสธเร็วโดยไม่ต้องรับข้อมูลทั้งก้อน)"""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise HTTPException(415, f'รองรับเฉพาะไฟล์ .jpg .png .webp (ได้รับ "{ext or "ไม่มีนามสกุล"}")')
    ctype = declared_type(content_type)
    if ctype not in UPLOAD_TYPES or ext not in UPLOAD_TYPES[ctype][1]:
        raise HTTPException(415, f'Content-Type "{ctype or "-"}" ไม่ตรงกับไฟล์ {ext} (ใช้ image/jpeg, image/png หรือ image/webp)')
    if content_length and content_length.isdigit() and int(content_length) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, 'ไฟล์ใหญ่เกิน 2 MB')


async def read_limited(request: Request, limit: int = MAX_UPLOAD_BYTES) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f'ไฟล์ใหญ่เกิน {limit // (1024 * 1024)} MB')
    return bytes(data)


def validate_upload(data: bytes, content_type: str | None) -> str:
    """คืนนามสกุลที่ใช้บันทึก ถ้าเนื้อไฟล์ไม่ใช่รูปชนิดที่ระบุจะปฏิเสธ"""
    if not data:
        raise HTTPException(422, 'ไม่ได้แนบไฟล์รูป')
    ctype = declared_type(content_type)
    actual = sniff_image(data)
    if actual is None or actual != ctype:
        raise HTTPException(415, 'เนื้อไฟล์ไม่ใช่รูป JPG/PNG/WEBP ตามที่ระบุ (ตรวจจากลายเซ็นไฟล์)')
    return UPLOAD_TYPES[ctype][0]


router = APIRouter(tags=['media'])


@router.get('/media/{path:path}', include_in_schema=False)
def media_file(path: str, request: Request, conn: psycopg.Connection = Depends(get_conn),
               settings: Settings = Depends(get_settings)):
    """ส่งไฟล์รูปโปรไฟล์ (ต้องล็อกอินเมื่อ CORE_API_REQUIRE_AUTH=true เพราะเป็นข้อมูลบุคคล)"""
    if settings.require_auth and optional_user(request, conn) is None:
        raise HTTPException(401, 'ต้องเข้าสู่ระบบก่อน')
    target = resolve_media(settings.media_root, path)
    if target is None or not target.is_file():
        raise HTTPException(404, 'ไม่พบไฟล์รูป')
    return FileResponse(target, media_type=MEDIA_TYPES[target.suffix.lower()],
                        headers={'Cache-Control': 'private, max-age=3600', 'Content-Security-Policy': MEDIA_CSP})
