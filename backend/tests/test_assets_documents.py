"""ทรัพย์สิน (ค่าเสื่อม, ซ่อมบำรุง, โอนย้ายใน transaction เดียว) และเอกสาร (อัปโหลด/ดาวน์โหลดปลอดภัย + Workflow)

ไฟล์เอกสารเขียนลงโฟลเดอร์ชั่วคราวของ pytest (STORAGE_ROOT ถูกแทนที่) ไม่แตะ storage/ จริง
"""
import io
import re
import zipfile
from dataclasses import replace
from datetime import date

import pytest

from app.config import get_settings
from app.main import app
from app.routers.assets import depreciation, months_between
from app.routers.documents import clean_filename, resolve_stored, sniff_document


# ---------------- ค่าเสื่อมราคา (unit) ----------------
@pytest.mark.parametrize('start, end, months', [(date(2024, 1, 15), date(2024, 2, 14), 0), (date(2024, 1, 15), date(2024, 2, 15), 1),
                                                (date(2024, 1, 31), date(2024, 2, 29), 0), (date(2023, 11, 30), date(2026, 11, 30), 36),
                                                (date(2026, 12, 1), date(2026, 11, 30), 0)])
def test_months_between(start, end, months):
    assert months_between(start, end) == months


def test_straight_line_depreciation():
    d = depreciation(36000, 0, 3, date(2025, 11, 30), date(2026, 11, 30))
    assert (d['months_used'], d['accumulated_depreciation'], d['book_value'], d['monthly_depreciation']) == (12, 12000, 24000, 1000)
    assert depreciation(1000, 0, 3, date(2026, 10, 30), date(2026, 11, 30))['accumulated_depreciation'] == 28          # 27.78 -> 28
    full = depreciation(10000, 1000, 3, date(2020, 1, 1), date(2026, 11, 30))
    assert (full['accumulated_depreciation'], full['book_value'], full['fully_depreciated']) == (9000, 1000, True)   # ไม่ต่ำกว่ามูลค่าซาก


# ---------------- ทรัพย์สิน ----------------
def new_asset(client, h, **kw):
    r = client.post('/assets', headers=h, json={'asset_name': 'โน้ตบุ๊กนักพัฒนา', 'asset_category_id': 1, 'purchase_price': '36000', 'purchase_date': '2025-11-30',
                                                'custodian_emp_id': 'E008', **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_asset_register_and_depreciation(client, u3, set3):
    a = new_asset(client, u3['it'])
    assert (a['asset_code'], a['useful_life_years'], a['dept_id'], a['book_value'], a['status']) == ('AS-2025-001', 3, 1, 24000, 'IN_USE')
    lst = client.get('/assets', headers=u3['finance']).json()
    assert (lst['total_cost'], lst['total_book_value']) == (36000, 24000)
    assert client.post('/assets', headers=u3['finance'], json={'asset_name': 'x', 'asset_category_id': 1, 'purchase_price': '1', 'purchase_date': '2025-01-01'}).status_code == 403
    assert client.get('/assets', headers=u3['emp']).status_code == 403
    bad = lambda **kw: client.post('/assets', headers=u3['it'], json={'asset_name': 'x', 'asset_category_id': 1, 'purchase_price': '100', 'purchase_date': '2025-01-01', **kw})  # noqa: E731
    assert bad(salvage_value='101').status_code == 422
    assert bad(purchase_date='2026-12-01').status_code == 422
    assert bad(custodian_emp_id='E004').status_code == 422                                        # พ้นสภาพ
    assert bad(asset_category_id=99).status_code == 422


def test_transfer_updates_asset_and_history_together(client, u3, set3):
    a = new_asset(client, u3['it'])
    r = client.post(f"/assets/{a['asset_id']}/transfers", headers=u3['it'], json={'to_emp_id': 'E013', 'transfer_date': '2026-11-15', 'reason': 'ย้ายไปฝ่ายจัดซื้อ'})
    assert r.status_code == 201, r.text
    t = r.json()
    assert (t['custodian_emp_id'], t['dept_id']) == ('E013', 2)                                    # แผนกตามผู้รับ
    h = t['transfers'][0]
    assert (h['from_emp_id'], h['to_emp_id'], h['from_dept_id'], h['to_dept_id']) == ('E008', 'E013', 1, 2)
    log = set3.execute("SELECT old_data, new_data FROM audit_logs WHERE action = 'TRANSFER' AND entity_table = 'assets'").fetchone()
    assert log['old_data'] == {'custodian_emp_id': 'E008', 'dept_id': 1} and log['new_data']['custodian_emp_id'] == 'E013'
    tr = lambda **kw: client.post(f"/assets/{a['asset_id']}/transfers", headers=u3['it'], json={'transfer_date': '2026-11-20', 'reason': 'x', **kw})  # noqa: E731
    assert tr(to_emp_id='E013').status_code == 422                                                # ไม่เปลี่ยน
    assert tr(to_emp_id='E015', to_dept_id=99).status_code == 422
    assert tr(to_emp_id='E015', transfer_date='2026-11-10').status_code == 409                    # ก่อนการโอนล่าสุด
    assert tr(to_emp_id='E015', transfer_date='2026-12-01').status_code == 422
    after = set3.execute("SELECT custodian_emp_id, dept_id, (SELECT count(*) FROM asset_transfers) AS n FROM assets WHERE asset_id = %s", (a['asset_id'],)).fetchone()
    assert after == {'custodian_emp_id': 'E013', 'dept_id': 2, 'n': 1}                            # คำขอที่ล้มเหลวไม่เปลี่ยนอะไร
    assert tr(to_dept_id=1).json()['custodian_emp_id'] is None                                   # ย้ายแผนกโดยไม่ระบุผู้ถือ = ไม่มีผู้ถือครอง


def test_maintenance_and_dispose(client, u3, set3):
    a = new_asset(client, u3['it'])
    m = client.post(f"/assets/{a['asset_id']}/maintenance", headers=u3['it'], json={'maintenance_date': '2026-11-29', 'description': 'เปลี่ยนแบตเตอรี่',
                                                                                  'cost': '1500.5', 'set_status': 'UNDER_REPAIR', 'next_due_date': '2027-05-29'}).json()
    assert m['status'] == 'UNDER_REPAIR' and m['maintenance'][0]['cost'] == 1501
    assert client.post(f"/assets/{a['asset_id']}/maintenance", headers=u3['it'], json={'maintenance_date': '2026-11-29', 'description': 'x', 'next_due_date': '2026-11-01'}).status_code == 422
    assert client.post(f"/assets/{a['asset_id']}/dispose", headers=u3['finance'], json={'reason': 'x'}).status_code == 403
    assert client.post(f"/assets/{a['asset_id']}/dispose", headers=u3['it'], json={'reason': 'ชำรุดเกินซ่อม'}).json()['status'] == 'DISPOSED'
    assert client.post(f"/assets/{a['asset_id']}/maintenance", headers=u3['it'], json={'maintenance_date': '2026-11-30', 'description': 'x'}).status_code == 409
    assert client.post(f"/assets/{a['asset_id']}/transfers", headers=u3['it'], json={'to_emp_id': 'E015', 'transfer_date': '2026-11-30', 'reason': 'x'}).status_code == 409
    assert client.get('/assets', headers=u3['it']).json()['total_cost'] == 0                       # ไม่นับที่จำหน่ายแล้ว


# ---------------- เอกสาร ----------------
@pytest.fixture
def storage(tmp_path, settings):
    app.dependency_overrides[get_settings] = lambda: replace(settings, storage_root=tmp_path)
    yield tmp_path
    app.dependency_overrides.pop(get_settings, None)


def docx_bytes(folder='word/') -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr(f'{folder}document.xml', '<w:document/>')
    return buf.getvalue()


PDF = b'%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n'


@pytest.mark.parametrize('ext, data, ok', [('.pdf', PDF, True), ('.pdf', b'<html><script>alert(1)</script>', False), ('.docx', docx_bytes(), True),
                                           ('.docx', docx_bytes('xl/'), False), ('.xlsx', docx_bytes('xl/'), True), ('.docx', b'PK\x03\x04broken', False),
                                           ('.txt', 'สวัสดี'.encode(), True), ('.txt', b'abc\x00def', False), ('.csv', b'\xff\xfe\x00', False),
                                           ('.png', b'\x89PNG\r\n\x1a\n' + b'\x00\x00\x00\rIHDR' + b'\x00' * 20, True), ('.jpg', PDF, False), ('.exe', b'MZ', False)])
def test_sniff_document(ext, data, ok):
    assert sniff_document(ext, data) is ok


def test_safe_names_and_paths(tmp_path):
    assert clean_filename('../../etc/passwd') == 'passwd' and clean_filename('C:\\x\\ราย งาน<1>.pdf') == 'ราย งาน_1_.pdf'
    assert resolve_stored(tmp_path, 'documents/A/v1.pdf') == (tmp_path / 'documents/A/v1.pdf').resolve()
    assert resolve_stored(tmp_path, 'storage/documents/A/v1.pdf') == (tmp_path / 'documents/A/v1.pdf').resolve()
    assert resolve_stored(tmp_path, '../../.env') is None and resolve_stored(tmp_path, 'documents/../../x') is None
    assert resolve_stored(tmp_path, str(tmp_path.parent / 'x.pdf')) is None


def new_doc(client, h, **kw):
    r = client.post('/documents', headers=h, json={'title': 'นโยบายความปลอดภัยไอที', 'category_id': 1, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def upload(client, h, doc_id, data, filename='policy.pdf', **params):
    return client.put(f'/documents/{doc_id}/versions', headers={**h, 'Content-Type': 'application/octet-stream'}, params={'filename': filename, **params}, content=data)


def test_upload_download_round_trip(client, u3, set3, storage):
    d = new_doc(client, u3['emp'])
    assert re.fullmatch(r'DOC-\d{4}-001', d['document_no']) and d['status'] == 'DRAFT'
    r = upload(client, u3['emp'], d['document_id'], PDF, filename='../../นโยบาย v1.pdf', change_note='ฉบับแรก')
    assert r.status_code == 201, r.text
    v = r.json()['versions'][0]
    assert (v['version_no'], v['file_name'], v['file_size_bytes'], v['file_available']) == (1, 'นโยบาย v1.pdf', len(PDF), True)
    stored = set3.execute("SELECT stored_path FROM document_versions WHERE version_id = %s", (v['version_id'],)).fetchone()['stored_path']
    assert re.fullmatch(r'documents/DOC-\d{4}-001/v1_[0-9a-f]{16}\.pdf', stored) and (storage / stored).read_bytes() == PDF
    dl = client.get(v['download_url'], headers=u3['dev'])
    assert dl.status_code == 200 and dl.content == PDF and dl.headers['content-type'] == 'application/pdf'
    assert 'attachment' in dl.headers['content-disposition'] and dl.headers['x-content-type-options'] == 'nosniff' and 'sandbox' in dl.headers['content-security-policy']
    assert client.get(v['download_url'], headers=u3['cust']).status_code == 403
    assert upload(client, u3['emp'], d['document_id'], docx_bytes(), filename='policy.docx').json()['latest_version'] == 2
    assert set3.execute("SELECT count(*) AS n FROM audit_logs WHERE action = 'UPLOAD'").fetchone()['n'] == 2


@pytest.mark.parametrize('filename, data, status', [('a.html', b'<html>', 415), ('a.svg', b'<svg/>', 415), ('a.pdf', b'<script>', 415),
                                                    ('a.exe', b'MZ', 415), ('a.pdf', b'', 422), ('noext', PDF, 415)])
def test_upload_rejections(client, u3, set3, storage, filename, data, status):
    d = new_doc(client, u3['emp'])
    assert upload(client, u3['emp'], d['document_id'], data, filename=filename).status_code == status
    assert not list(storage.rglob('*.*')) and set3.execute("SELECT count(*) AS n FROM document_versions").fetchone()['n'] == 0


def test_upload_size_limit(client, u3, storage):
    d = new_doc(client, u3['emp'])
    big = PDF + b'0' * (10 * 1024 * 1024)
    assert upload(client, u3['emp'], d['document_id'], big).status_code == 413
    def chunks():
        yield PDF
        for _ in range(11):
            yield b'0' * (1024 * 1024)
    r = client.put(f"/documents/{d['document_id']}/versions", headers={**u3['emp'], 'Content-Type': 'application/pdf'}, params={'filename': 'big.pdf'}, content=chunks())
    assert r.status_code == 413
    assert not list(storage.rglob('*.pdf'))


def test_missing_or_unsafe_stored_files(client, u3, set3, storage):
    d = new_doc(client, u3['emp'])
    vid = set3.execute("""INSERT INTO document_versions (document_id, version_no, file_name, stored_path, mime_type, file_size_bytes)
                          VALUES (%s, 1, 'demo.pdf', 'storage/documents/X/v1_demo.pdf', 'application/pdf', 10) RETURNING version_id""", (d['document_id'],)).fetchone()['version_id']
    r = client.get(f'/documents/versions/{vid}/download', headers=u3['emp'])
    assert r.status_code == 404 and 'ไม่มีไฟล์จริง' in r.text
    (storage.parent / 'secret.txt').write_text('secret')
    set3.execute("UPDATE document_versions SET stored_path = '../secret.txt' WHERE version_id = %s", (vid,))
    assert client.get(f'/documents/versions/{vid}/download', headers=u3['emp']).status_code == 404
    assert client.get(f"/documents/{d['document_id']}", headers=u3['emp']).json()['versions'][0]['file_available'] is False


def test_download_blocks_link_escaping_storage(client, u3, set3, storage, tmp_path_factory):
    """ลิงก์ (symlink/junction) ใต้ STORAGE_ROOT ที่ชี้ออกไปข้างนอกต้องดาวน์โหลดไม่ได้ (ตรวจ resolve().is_relative_to)"""
    import os
    outside = tmp_path_factory.mktemp('outside')
    (outside / 'secret.txt').write_text('secret', encoding='utf-8')
    (storage / 'documents').mkdir()
    link = storage / 'documents' / 'link'
    try:
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        else:
            link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:                                     # pragma: no cover
        pytest.skip(f'สร้างลิงก์ไม่ได้: {exc}')
    assert (link / 'secret.txt').read_text(encoding='utf-8') == 'secret'          # ลิงก์ทำงานจริง
    assert resolve_stored(storage, 'documents/link/secret.txt') is None
    d = new_doc(client, u3['emp'])
    vid = set3.execute("""INSERT INTO document_versions (document_id, version_no, file_name, stored_path, mime_type, file_size_bytes)
                          VALUES (%s, 1, 'secret.txt', 'documents/link/secret.txt', 'text/plain', 6) RETURNING version_id""", (d['document_id'],)).fetchone()['version_id']
    assert client.get(f'/documents/versions/{vid}/download', headers=u3['emp']).status_code == 404
    os.rmdir(link) if os.name == 'nt' else link.unlink()


def test_document_workflow(client, u3, set3, storage):
    d = new_doc(client, u3['emp'])
    did = d['document_id']
    assert client.post(f'/documents/{did}/submit', headers=u3['emp']).status_code == 409                     # ยังไม่มีไฟล์
    assert upload(client, u3['dev'], did, PDF).status_code == 403                                           # ไม่ใช่เจ้าของและไม่มี document:update
    upload(client, u3['emp'], did, PDF)
    assert client.post(f'/documents/{did}/submit', headers=u3['dev']).status_code == 403
    s = client.post(f'/documents/{did}/submit', headers=u3['emp']).json()
    assert s['status'] == 'PENDING'
    assert upload(client, u3['emp'], did, PDF).status_code == 409                                           # ล็อกระหว่างรออนุมัติ
    client.post(f"/approvals/{s['approval_request_id']}/actions", headers=u3['boss'], json={'action': 'APPROVE'})
    assert client.get(f'/documents/{did}', headers=u3['emp']).json()['status'] == 'APPROVED'
    assert client.post(f'/documents/{did}/archive', headers=u3['emp']).status_code == 403                    # ไม่มี document:approve
    assert upload(client, u3['pm'], did, PDF).json()['status'] == 'DRAFT'                                   # เวอร์ชันใหม่หลังอนุมัติ -> ต้องอนุมัติใหม่
    s2 = client.post(f'/documents/{did}/submit', headers=u3['emp']).json()
    client.post(f"/approvals/{s2['approval_request_id']}/actions", headers=u3['boss'], json={'action': 'APPROVE'})
    assert client.post(f'/documents/{did}/archive', headers=u3['pm']).json()['status'] == 'ARCHIVED'
    assert upload(client, u3['emp'], did, PDF).status_code == 409


def test_document_list_search_and_permissions(client, u3, storage):
    new_doc(client, u3['emp'], title='คู่มือพนักงาน')
    new_doc(client, u3['pm'], title='SRS โครงการ', category_id=2, project_id='P001')
    assert [x['title'] for x in client.get('/documents', headers=u3['dev'], params={'q': 'SRS'}).json()['documents']] == ['SRS โครงการ']
    assert len(client.get('/documents', headers=u3['dev'], params={'category_id': 1}).json()['documents']) == 1
    assert client.get('/documents', headers=u3['cust']).status_code == 403
    assert client.post('/documents', headers=u3['emp'], json={'title': 'x', 'category_id': 99}).status_code == 422
