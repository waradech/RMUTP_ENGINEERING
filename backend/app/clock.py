"""เวลาปัจจุบันของระบบ (เวลาไทย Asia/Bangkok) แยกเป็น dependency เพื่อให้ pytest กำหนดเวลาได้

ใช้กับงานที่ขึ้นกับ "ตอนนี้" เช่น ลงเวลาเข้า-ออก (สาย/OT) และตรวจปีของใบลา
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

BANGKOK = ZoneInfo('Asia/Bangkok')


def get_now() -> datetime:
    return datetime.now(BANGKOK)


def month_bounds(year: int, month: int) -> tuple[date, date]:
    """วันแรกและวันสุดท้ายของเดือน"""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return first, nxt - timedelta(days=1)
