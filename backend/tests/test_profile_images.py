"""รูปโปรไฟล์พนักงาน: profile_image_path/url ใน GET, อัปโหลด PUT /employees/{emp_id}/profile-image, /media และรูปเริ่มต้น 55 คน

ไฟล์ที่อัปโหลดระหว่างทดสอบเขียนลงโฟลเดอร์ชั่วคราวของ pytest (MEDIA_ROOT ถูกแทนที่) ไม่แตะ frontend/static จริง
"""
from __future__ import annotations

import os
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.config import PROJECT_ROOT, get_settings
from app.main import app
from app.media import MAX_UPLOAD_BYTES, precheck_upload, resolve_media, sniff_image
from conftest import login, login_cookie

AVATARS = PROJECT_ROOT / 'frontend' / 'static' / 'avatars'
FALLBACK = PROJECT_ROOT / 'backend' / 'app' / 'static' / 'img' / 'avatar-fallback.svg'
PALETTE = {'#F8F9FA', '#FFFFFF', '#D9DDE1', '#777E87', '#17191C', '#059669', '#10B981', '#34D399', '#064E3B', '#ECFDF5'}
UPLOAD_RE = re.compile(r'uploads/avatars/E002-[0-9a-f]{16}\.(png|jpg|webp)')


# ---------------- ไฟล์รูปตัวอย่าง (สร้างในหน่วยความจำ) ----------------
def png_bytes(width: int = 2, height: int = 2) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b''.join(b'\x00' + b'\x05\x96\x69' * width for _ in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9'


def webp_bytes() -> bytes:
    body = b'WEBP' + b'VP8L' + (5).to_bytes(4, 'little') + b'\x2f\x00\x00\x00\x00' + b'\x00'
    return b'RIFF' + len(body).to_bytes(4, 'little') + body


@pytest.fixture
def media(tmp_path, settings):
    """MEDIA_ROOT ชั่วคราว มีรูปเริ่มต้นของ E001 และ E002 (E003 ไม่มีไฟล์)"""
    (tmp_path / 'avatars').mkdir()
    for emp in ('E001', 'E002'):
        (tmp_path / 'avatars' / f'{emp}.svg').write_bytes((AVATARS / f'{emp}.svg').read_bytes())
    app.dependency_overrides[get_settings] = lambda: replace(settings, media_root=tmp_path)
    yield tmp_path
    app.dependency_overrides.pop(get_settings, None)


@pytest.fixture
def with_paths(conn):
    conn.execute("UPDATE employees SET profile_image_path = 'avatars/' || emp_id || '.svg' WHERE emp_id IN ('E001', 'E002', 'E003')")
    conn.execute("UPDATE employees SET profile_image_path = '../../.env' WHERE emp_id = 'E004'")


def upload(client, headers, data, content_type, filename, emp='E002'):
    return client.put(f'/employees/{emp}/profile-image', params={'filename': filename}, content=data,
                      headers={**headers, 'Content-Type': content_type})


def uploaded_files(root: Path) -> list[Path]:
    d = root / 'uploads' / 'avatars'
    return sorted(d.iterdir()) if d.exists() else []


# ---------------- GET: profile_image_path / profile_image_url ----------------
def test_list_and_detail_include_profile_image(client, hr, media, with_paths):
    rows = {r['emp_id']: r for r in client.get('/employees', headers=hr).json()}
    assert rows['E001']['profile_image_path'] == 'avatars/E001.svg'
    assert rows['E001']['profile_image_url'] == '/media/avatars/E001.svg'
    assert rows['E003']['profile_image_path'] == 'avatars/E003.svg' and rows['E003']['profile_image_url'] is None   # ไฟล์หาย
    assert rows['E004']['profile_image_url'] is None                                                               # พาธผิดรูปแบบ
    assert rows['E900']['profile_image_path'] is None and rows['E900']['profile_image_url'] is None                # ไม่มีรูป
    one = client.get('/employees/E002', headers=hr).json()
    assert one['profile_image_path'] == 'avatars/E002.svg' and one['profile_image_url'] == '/media/avatars/E002.svg'


def test_summary_still_returns_only_five_fields(client, hr, media, with_paths):
    body = client.get('/employees/E001/summary', headers=hr).json()
    assert set(body) == {'emp_id', 'full_name', 'base_salary', 'projects', 'total_project_value'}
    assert 'profile_image' not in client.get('/employees/E001/summary', headers=hr).text


def test_project_members_include_profile_image(client, hr, media, with_paths):
    members = client.get('/projects/P001', headers=hr).json()['members']
    assert members[0]['emp_id'] == 'E001' and members[0]['profile_image_url'] == '/media/avatars/E001.svg'


# ---------------- PUT /employees/{emp_id}/profile-image ----------------
@pytest.mark.parametrize('data, ctype, filename, ext', [
    (png_bytes(), 'image/png', 'photo.png', 'png'),
    (JPEG, 'image/jpeg', 'photo.JPG', 'jpg'),
    (JPEG, 'image/jpeg', 'my photo.jpeg', 'jpg'),
    (webp_bytes(), 'image/webp', 'photo.webp', 'webp'),
])
def test_upload_accepted_formats(client, conn, hr, media, data, ctype, filename, ext):
    r = upload(client, hr, data, ctype, filename)
    assert r.status_code == 200, r.text
    body = r.json()
    assert UPLOAD_RE.fullmatch(body['profile_image_path']) and body['profile_image_path'].endswith('.' + ext)
    assert body['profile_image_url'] == '/media/' + body['profile_image_path']
    assert (media / body['profile_image_path']).read_bytes() == data
    assert conn.execute("SELECT profile_image_path FROM employees WHERE emp_id = 'E002'").fetchone()['profile_image_path'] == body['profile_image_path']
    assert not list((media / 'uploads' / 'avatars').glob('*.part'))


def test_uploaded_image_is_served_with_safe_headers(client, hr, media):
    path = upload(client, hr, png_bytes(), 'image/png', 'a.png').json()['profile_image_path']
    r = client.get(f'/media/{path}', headers=hr)
    assert r.status_code == 200 and r.content == png_bytes()
    assert r.headers['content-type'] == 'image/png'
    assert 'sandbox' in r.headers['content-security-policy'] and r.headers['x-content-type-options'] == 'nosniff'


def test_upload_is_audited(client, conn, hr, media, with_paths):
    path = upload(client, hr, png_bytes(), 'image/png', 'a.png').json()['profile_image_path']
    row = conn.execute("""SELECT u.username, a.action, a.old_data, a.new_data FROM audit_logs a JOIN users u USING (user_id)
                           WHERE a.entity_table = 'employees' AND a.entity_id = 'E002'""").fetchone()
    assert row['username'] == 'hr_tester' and row['action'] == 'UPDATE'
    assert row['old_data'] == {'profile_image_path': 'avatars/E002.svg'}
    assert row['new_data'] == {'profile_image_path': path, 'bytes': len(png_bytes())}


def test_new_upload_replaces_old_upload_but_keeps_default_avatar(client, hr, media, with_paths):
    first = upload(client, hr, png_bytes(), 'image/png', 'a.png').json()['profile_image_path']
    assert (media / 'avatars' / 'E002.svg').exists()                       # รูปเริ่มต้นไม่ถูกลบ
    second = upload(client, hr, webp_bytes(), 'image/webp', 'b.webp').json()['profile_image_path']
    assert first != second
    assert uploaded_files(media) == [media / second]                         # รูปอัปโหลดเก่าถูกลบ ไม่มีไฟล์ค้าง


@pytest.mark.parametrize('data, ctype, filename, status', [
    (b'GIF89a\x01\x00\x01\x00', 'image/gif', 'a.gif', 415),                 # นามสกุลที่ไม่รองรับ
    (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', 'image/svg+xml', 'a.svg', 415),
    (png_bytes(), 'image/jpeg', 'a.png', 415),                               # Content-Type ไม่ตรงนามสกุล
    (png_bytes(), 'image/jpeg', 'a.jpg', 415),                               # เนื้อไฟล์เป็น PNG แต่อ้างว่า JPEG
    (b'not an image at all', 'image/png', 'a.png', 415),                     # ไฟล์ข้อความเปลี่ยนนามสกุล
    (b'\x89PNG\r\n\x1a\nXXXXXXXX', 'image/png', 'a.png', 415),               # มีแค่ลายเซ็น ไม่มีโครงสร้าง PNG
    (b'\xff\xd8\xff\xe0<?php echo 1; ?>', 'image/jpeg', 'a.jpg', 415),       # JPEG ไม่สมบูรณ์ (ไม่มี EOI)
    (png_bytes(), 'image/png', 'a.png.exe', 415),                            # นามสกุลซ้อน
    (png_bytes(), 'application/octet-stream', 'a.png', 415),
    (b'', 'image/png', 'a.png', 422),                                        # ไฟล์ว่าง
])
def test_upload_rejects_invalid_files(client, conn, hr, media, data, ctype, filename, status):
    r = upload(client, hr, data, ctype, filename)
    assert r.status_code == status, r.text
    assert uploaded_files(media) == []
    assert conn.execute("SELECT profile_image_path FROM employees WHERE emp_id = 'E002'").fetchone()['profile_image_path'] is None


def test_upload_rejects_files_over_2mb(client, hr, media):
    big = png_bytes() + b'\x00' * (MAX_UPLOAD_BYTES + 1 - len(png_bytes()))
    r = upload(client, hr, big, 'image/png', 'big.png')
    assert r.status_code == 413
    # ขนาดพอดี 2 MB ผ่าน (ตรวจขอบเขต) - JPEG เติม 0 ท้ายไฟล์หลัง EOI
    exact = JPEG + b'\x00' * (MAX_UPLOAD_BYTES - len(JPEG))
    assert upload(client, hr, exact, 'image/jpeg', 'exact.jpg').status_code == 200


def test_upload_size_limit_also_applies_without_content_length(client, hr, media):
    """ส่งแบบ chunked (ไม่มี Content-Length) ระบบต้องหยุดอ่านเมื่อเกิน 2 MB"""
    def chunks():
        yield png_bytes()
        for _ in range(3):
            yield b'\x00' * (1024 * 1024)
    r = client.put('/employees/E002/profile-image', params={'filename': 'big.png'}, content=chunks(),
                   headers={**hr, 'Content-Type': 'image/png'})
    assert r.status_code == 413
    assert uploaded_files(media) == []


def test_upload_requires_login_permission_and_csrf(client, hr, media):
    assert upload(client, {}, png_bytes(), 'image/png', 'a.png').status_code == 401
    emp = login(client, 'emp_tester')                                        # EMPLOYEE ไม่มี employee:update
    assert upload(client, emp, png_bytes(), 'image/png', 'a.png').status_code == 403
    csrf = login_cookie(client, 'hr_tester')
    assert upload(client, {}, png_bytes(), 'image/png', 'a.png').status_code == 403                    # cookie แต่ไม่มี CSRF
    assert upload(client, {'X-CSRF-Token': csrf}, png_bytes(), 'image/png', 'a.png').status_code == 200
    assert len(uploaded_files(media)) == 1


def test_upload_unknown_or_invalid_employee(client, hr, media):
    assert upload(client, hr, png_bytes(), 'image/png', 'a.png', emp='E777').status_code == 404
    assert upload(client, hr, png_bytes(), 'image/png', 'a.png', emp="E001' OR '1'='1").status_code == 404
    assert client.put('/employees/E002/profile-image', content=png_bytes(), headers={**hr, 'Content-Type': 'image/png'}).status_code == 422
    assert uploaded_files(media) == []                                       # ไม่มีไฟล์ค้างจากคำขอที่ล้มเหลว


def test_failed_database_write_removes_new_file(client, conn, hr, media, monkeypatch):
    import app.routers.employees as employees

    def broken_audit(*args, **kwargs):
        raise RuntimeError('audit failed')
    monkeypatch.setattr(employees, 'audit', broken_audit)
    with pytest.raises(RuntimeError):
        upload(client, hr, png_bytes(), 'image/png', 'a.png')
    assert uploaded_files(media) == []
    assert conn.execute("SELECT profile_image_path FROM employees WHERE emp_id = 'E002'").fetchone()['profile_image_path'] is None


# ---------------- /media ----------------
def test_media_requires_login(client, media):
    assert client.get('/media/avatars/E001.svg').status_code == 401
    login_cookie(client, 'emp_tester')                                       # เปิดรูปผ่าน cookie ของหน้าเว็บได้ (<img>)
    r = client.get('/media/avatars/E001.svg')
    assert r.status_code == 200 and r.headers['content-type'].startswith('image/svg+xml')
    assert 'sandbox' in r.headers['content-security-policy']
    assert client.get('/media/avatars/E003.svg').status_code == 404


@pytest.mark.parametrize('path', ['../../.env', 'avatars/../../.env', 'avatars/..%2F..%2F.env', 'uploads/avatars/x.exe',
                                  'avatars/E001.svg.php', 'C:/Windows/win.ini', '/etc/passwd', 'avatars/.hidden.svg', ''])
def test_resolve_media_rejects_unsafe_paths(media, path):
    assert resolve_media(media, path) is None


def test_precheck_rejects_by_content_length_before_reading_body():
    """ชั้นแรก: Content-Length เกิน 2 MB ถูกปฏิเสธก่อนอ่านเนื้อไฟล์ (ชั้นที่สองคือการนับไบต์ตอนอ่าน stream)"""
    with pytest.raises(HTTPException) as e:
        precheck_upload('a.png', 'image/png', str(MAX_UPLOAD_BYTES + 1))
    assert e.value.status_code == 413
    precheck_upload('a.png', 'image/png; charset=binary', str(MAX_UPLOAD_BYTES))     # พอดี 2 MB ผ่าน


def test_resolve_media_rejects_symlink_escaping_root(media):
    """ชั้นที่สอง: แม้ชื่อไฟล์ผ่าน regex แต่ถ้าเป็น symlink ชี้ออกนอก MEDIA_ROOT ต้องไม่ถูกส่ง"""
    outside = media.parent / f'{media.name}-outside'
    outside.mkdir()
    (outside / 'E999.png').write_bytes(png_bytes())
    (media / 'uploads').mkdir()
    link = media / 'uploads' / 'avatars'
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        try:                                                  # Windows: junction สร้างได้โดยไม่ต้องเป็นผู้ดูแล
            import _winapi
            _winapi.CreateJunction(str(outside), str(link))
        except (ImportError, OSError):
            pytest.skip('ระบบนี้สร้าง symlink/junction ไม่ได้')
    assert (link / 'E999.png').is_file()                      # ไฟล์เข้าถึงได้ผ่านลิงก์จริง
    assert resolve_media(media, 'uploads/avatars/E999.png') is None
    assert resolve_media(media, 'avatars/E001.svg') == (media / 'avatars' / 'E001.svg').resolve()


def test_media_route_blocks_traversal(client, hr, media):
    (media.parent / 'secret.svg').write_text('<svg/>', encoding='utf-8')
    assert client.get('/media/avatars/%2E%2E/%2E%2E/secret.svg', headers=hr).status_code == 404
    assert client.get('/media/avatars/..%2F..%2Fsecret.svg', headers=hr).status_code == 404


def test_sniff_image():
    assert sniff_image(png_bytes()) == 'image/png'
    assert sniff_image(JPEG) == 'image/jpeg'
    assert sniff_image(webp_bytes()) == 'image/webp'
    assert sniff_image(webp_bytes()[:-1]) is None                            # ขนาดใน RIFF header ไม่ตรงไฟล์
    assert sniff_image(b'') is None


# ---------------- รูปเริ่มต้น 55 คน + รูปสำรอง ----------------
def svg_colors(text: str) -> set[str]:
    return {c.upper() for c in re.findall(r'#[0-9A-Fa-f]{6}\b', text)}


def test_default_avatars_for_all_55_employees():
    files = sorted(AVATARS.glob('*.svg'))
    assert [f.stem for f in files] == [f'E{n:03d}' for n in range(1, 56)]
    contents = [f.read_bytes() for f in files]
    assert len(set(contents)) == 55                                          # ไม่ซ้ำกัน
    for f, raw in zip(files, contents):
        text = raw.decode('utf-8')
        root = ET.fromstring(text)                                           # เป็น XML ที่ถูกต้อง
        assert root.tag == '{http://www.w3.org/2000/svg}svg', f.name
        assert svg_colors(text) <= PALETTE, (f.name, svg_colors(text) - PALETTE)
        assert '<script' not in text.lower() and 'href' not in text.lower() and not re.search(r'\bon[a-z]+=', text), f.name
        assert len(raw) < 4096


def test_fallback_avatar_is_served_and_on_palette(client):
    r = client.get('/static/img/avatar-fallback.svg')
    assert r.status_code == 200 and r.headers['content-type'].startswith('image/svg+xml')
    assert svg_colors(r.text) <= PALETTE and '<script' not in r.text


def test_api_profile_image_urls_load_with_real_media_root(client, conn):
    """ใช้ MEDIA_ROOT จริง (frontend/static) ไม่แทนที่: ทุก profile_image_path ที่ API ส่งมีไฟล์จริง และ URL โหลดได้ 200
    ผ่าน cookie แบบเดียวกับ <img> บนหน้าเว็บ (กันกรณีหน้า /app/summary แสดงรูปสำรองแทนรูปเริ่มต้น)"""
    conn.execute("UPDATE employees SET profile_image_path = 'avatars/' || emp_id || '.svg' WHERE emp_id <> 'E900'")
    login_cookie(client, 'hr_tester')
    rows = client.get('/employees').json()
    with_path = [r for r in rows if r['profile_image_path']]
    assert {r['emp_id'] for r in with_path} == {'E001', 'E002', 'E003', 'E004'}
    for r in with_path + [client.get('/employees/E002').json()]:
        file = PROJECT_ROOT / 'frontend' / 'static' / r['profile_image_path']
        assert file.is_file(), r
        assert r['profile_image_url'] == '/media/' + r['profile_image_path']
        img = client.get(r['profile_image_url'])
        assert img.status_code == 200, (r['emp_id'], img.status_code)
        assert img.headers['content-type'].startswith('image/svg+xml') and img.content == file.read_bytes()
    # /summary ยังคงเป็น 5 ฟิลด์ หน้าเว็บจึงต้องเอารูปจาก GET /employees/{emp_id}
    assert list(client.get('/employees/E002/summary').json()) == ['emp_id', 'full_name', 'base_salary', 'projects', 'total_project_value']


def test_all_55_default_avatar_urls_return_200(client):
    login_cookie(client, 'hr_tester')
    for n in range(1, 56):
        r = client.get(f'/media/avatars/E{n:03d}.svg')
        assert r.status_code == 200 and r.content.startswith(b'<svg'), n


def test_summary_page_reads_image_from_employee_detail(client):
    js = client.get('/static/js/summary.js').text
    assert "api(`/employees/${encodeURIComponent(empId)}`)" in js           # GET /employees/{emp_id}
    assert 'avatar(emp ||' in js                                             # รูปมาจากข้อมูลพนักงาน ไม่ใช่จาก /summary
    api_js = client.get('/static/js/api.js').text
    assert 'profile_image_url' in api_js


def test_demo_data_sets_profile_image_for_all_employees():
    sql = (PROJECT_ROOT / 'sql' / 'demo_data.sql').read_text(encoding='utf-8')
    assert 'phone, profile_image_path) VALUES' in sql
    paths = re.findall(r"'(avatars/E\d{3}\.svg)'\)", sql)
    assert paths == [f'avatars/E{n:03d}.svg' for n in range(1, 56)]
    assert all((PROJECT_ROOT / 'frontend' / 'static' / p).is_file() for p in paths)


# ---------------- หน้าเว็บ ----------------
def test_employees_page_shows_upload_only_with_permission(client):
    login_cookie(client, 'hr_tester')
    html = client.get('/app/employees').text
    assert 'id="photo-file"' in html and 'accept=".jpg,.jpeg,.png,.webp' in html and 'id="detail-dialog"' in html
    client.cookies.clear()
    login_cookie(client, 'emp_tester')
    html = client.get('/app/employees').text
    assert 'id="detail-dialog"' in html and 'id="photo-file"' not in html


def test_frontend_uses_avatar_with_fallback(client):
    api_js = client.get('/static/js/api.js').text
    assert "AVATAR_FALLBACK = '/static/img/avatar-fallback.svg'" in api_js and "addEventListener('error'" in api_js
    assert 'avatar(' in client.get('/static/js/summary.js').text
    assert 'personCell(r)' in client.get('/static/js/employees.js').text
    assert 'personCell(m)' in client.get('/static/js/projects.js').text
    assert 'profile-image?filename=' in client.get('/static/js/employees.js').text
