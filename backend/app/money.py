"""ฟังก์ชันกลางเรื่องจำนวนเงิน (จุดเดียวของทั้งระบบ)

ฐานข้อมูลเก็บเงินเป็น BIGINT บาทเต็มบาท ทุกการคำนวณใช้ Decimal แล้วปัดด้วย ROUND_HALF_UP ก่อนบันทึก
- ROUND_HALF_UP: 0.5 ปัดขึ้นออกจากศูนย์ (100.5 -> 101, -100.5 -> -101)
- ไม่รับ float เพราะค่าทศนิยมแบบ float คลาดเคลื่อน (ส่งเป็น int, Decimal หรือ str แทน)
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ONE_BAHT = Decimal('1')


def to_decimal(value: int | Decimal | str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError('จำนวนเงินต้องเป็น int, Decimal หรือ str (ห้ามใช้ float)')
    try:
        d = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f'จำนวนเงินไม่ถูกต้อง: {value!r}') from exc
    if not d.is_finite():
        raise ValueError(f'จำนวนเงินไม่ถูกต้อง: {value!r}')
    return d


def to_baht(value: int | Decimal | str) -> int:
    """แปลงจำนวนเงินเป็นจำนวนเต็มบาทด้วย ROUND_HALF_UP"""
    return int(to_decimal(value).quantize(ONE_BAHT, rounding=ROUND_HALF_UP))


def percent_of(amount: int | Decimal | str, rate_pct: int | Decimal | str) -> int:
    """คิดเปอร์เซ็นต์ของจำนวนเงิน แล้วปัดเป็นบาทเต็มด้วยกติกาเดียวกัน (เช่น VAT 7%)"""
    return to_baht(to_decimal(amount) * to_decimal(rate_pct) / Decimal(100))
