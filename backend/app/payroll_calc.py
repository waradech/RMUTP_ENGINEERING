"""คำนวณเงินเดือนจำลอง (Payroll Simulator) เพื่อการศึกษาเท่านั้น

ไม่ใช่การคำนวณภาษีหรือประกันสังคมตามกฎหมายปัจจุบัน และไม่ใช่ระบบจ่ายเงินจริง
อัตราทั้งหมดอ่านจาก payroll_settings / payroll_tax_brackets (ปรับได้ที่หน้า Payroll)
เงินทุกค่าเป็นบาทเต็ม: คำนวณด้วย Decimal แล้วปัดด้วย ROUND_HALF_UP (app/money.py) ก่อนบันทึก

สูตร (ตรงกับข้อมูลตัวอย่างใน sql/demo_modules_data.sql)
- ค่าล่วงเวลา = ฐานเงินเดือน / ชั่วโมงทำงานต่อเดือน x (ตัวคูณวันทำงาน x นาที OT วันทำงาน + ตัวคูณวันหยุด x นาที OT วันหยุด) / 60
- ประกันสังคม = min(ปัด(ฐานค่าจ้าง x อัตรา%), เพดานต่อเดือน) โดยฐานค่าจ้าง = ฐานเงินเดือนที่ถูกจำกัดในช่วง [ขั้นต่ำ, สูงสุด]
- ภาษีหัก ณ ที่จ่ายจำลอง: เงินได้ต่อปี = ฐานเงินเดือน x 12
    เงินได้สุทธิ = เงินได้ต่อปี - min(เงินได้ x หักค่าใช้จ่าย%, เพดานหักค่าใช้จ่าย) - ค่าลดหย่อนส่วนตัว - ประกันสังคม x 12
    ภาษีต่อปีคิดแบบขั้นบันได (min_income, max_income] แล้วหาร 12 ปัดเป็นบาท
- รวมรับ = ฐาน + OT + เบี้ยเลี้ยง + โบนัส + คอมมิชชัน / สุทธิ = รวมรับ - ประกันสังคม - ภาษี - รายการหัก
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .money import to_baht

SETTING_KEYS = ('sso_rate_pct', 'sso_wage_floor', 'sso_wage_cap', 'sso_monthly_cap', 'ot_multiplier', 'ot_holiday_multiplier',
                'work_hours_per_month', 'personal_allowance', 'expense_deduction_pct', 'expense_deduction_cap')
# ช่วงค่าที่ยอมให้ตั้ง (กันค่าผิดพลาดที่ทำให้ผลคำนวณไร้ความหมาย)
LIMITS = {
    'sso_rate_pct': (Decimal(0), Decimal(100)), 'sso_employer_rate_pct': (Decimal(0), Decimal(100)),
    'ot_multiplier': (Decimal(1), Decimal(10)), 'ot_holiday_multiplier': (Decimal(1), Decimal(10)),
    'work_hours_per_month': (Decimal(1), Decimal(400)), 'vat_rate_pct': (Decimal(0), Decimal(100)),
    'expense_deduction_pct': (Decimal(0), Decimal(100)),
    'sso_wage_floor': (0, 10_000_000), 'sso_wage_cap': (0, 10_000_000), 'sso_monthly_cap': (0, 10_000_000),
    'personal_allowance': (0, 100_000_000), 'expense_deduction_cap': (0, 100_000_000),
}


@dataclass(frozen=True)
class Rates:
    sso_rate_pct: Decimal
    sso_wage_floor: int
    sso_wage_cap: int
    sso_monthly_cap: int
    ot_multiplier: Decimal
    ot_holiday_multiplier: Decimal
    work_hours_per_month: Decimal
    personal_allowance: int
    expense_deduction_pct: Decimal
    expense_deduction_cap: int
    brackets: tuple[tuple[int, int | None, Decimal], ...]

    @classmethod
    def from_rows(cls, settings: list[dict], brackets: list[dict]) -> 'Rates':
        values = {r['setting_key']: (r['rate_value'] if r['value_type'] == 'RATE' else r['amount_value']) for r in settings}
        missing = [k for k in SETTING_KEYS if values.get(k) is None]
        if missing:
            raise ValueError(f'ยังไม่ได้ตั้งค่า payroll_settings: {", ".join(missing)}')
        if not brackets:
            raise ValueError('ยังไม่ได้ตั้งค่าขั้นภาษีจำลอง (payroll_tax_brackets)')
        return cls(**{k: values[k] for k in SETTING_KEYS},
                   brackets=tuple((b['min_income'], b['max_income'], Decimal(b['rate_pct'])) for b in sorted(brackets, key=lambda b: b['min_income'])))


def ot_pay(base: int, rates: Rates, normal_minutes: int, holiday_minutes: int = 0) -> int:
    if not normal_minutes and not holiday_minutes:
        return 0
    weighted = rates.ot_multiplier * Decimal(normal_minutes) + rates.ot_holiday_multiplier * Decimal(holiday_minutes)
    return to_baht(Decimal(base) / rates.work_hours_per_month * weighted / 60)


def social_security(base: int, rates: Rates) -> int:
    wage = min(max(base, rates.sso_wage_floor), rates.sso_wage_cap)
    return min(to_baht(Decimal(wage) * rates.sso_rate_pct / 100), rates.sso_monthly_cap)


def annual_tax(taxable: Decimal, rates: Rates) -> Decimal:
    tax = Decimal(0)
    for lo, hi, rate in rates.brackets:
        if taxable > lo:
            top = taxable if hi is None else min(taxable, Decimal(hi))
            tax += (top - lo) * rate / 100
    return tax


def withholding_tax(base: int, sso: int, rates: Rates) -> int:
    annual = Decimal(base * 12)
    taxable = annual - min(annual * rates.expense_deduction_pct / 100, Decimal(rates.expense_deduction_cap)) - rates.personal_allowance - sso * 12
    tax = annual_tax(taxable, rates)
    return to_baht(tax / 12) if tax > 0 else 0


def payslip(base: int, rates: Rates, *, ot_normal_min: int = 0, ot_holiday_min: int = 0, allowance: int = 0, bonus: int = 0,
            commission: int = 0, deduction: int = 0) -> dict:
    ot = ot_pay(base, rates, ot_normal_min, ot_holiday_min)
    sso = social_security(base, rates)
    tax = withholding_tax(base, sso, rates)
    gross = base + ot + allowance + bonus + commission
    return {'base_salary': base, 'ot_pay': ot, 'allowance': allowance, 'bonus': bonus, 'commission': commission,
            'other_deduction': deduction, 'social_security': sso, 'withholding_tax': tax, 'gross_pay': gross,
            'net_pay': gross - sso - tax - deduction}


def validate_brackets(rows: list[tuple[int, int | None, Decimal]]) -> None:
    """ขั้นภาษีต้องเริ่มที่ 0 ต่อเนื่องกัน (max ของขั้นก่อน = min ของขั้นถัดไป) และขั้นสุดท้ายไม่จำกัด (max = null)"""
    if not rows:
        raise ValueError('ต้องมีขั้นภาษีอย่างน้อย 1 ขั้น')
    if rows[0][0] != 0:
        raise ValueError('ขั้นแรกต้องเริ่มที่ 0 บาท')
    for i, (lo, hi, rate) in enumerate(rows):
        if not Decimal(0) <= rate <= Decimal(100):
            raise ValueError(f'ขั้นที่ {i + 1}: อัตราต้องอยู่ระหว่าง 0-100%')
        last = i == len(rows) - 1
        if last and hi is not None:
            raise ValueError('ขั้นสุดท้ายต้องไม่จำกัดเพดาน (max_income = null)')
        if not last:
            if hi is None or hi <= lo:
                raise ValueError(f'ขั้นที่ {i + 1}: max_income ต้องมากกว่า min_income')
            if rows[i + 1][0] != hi:
                raise ValueError(f'ขั้นที่ {i + 2}: min_income ต้องเท่ากับ max_income ของขั้นก่อนหน้า ({hi})')
