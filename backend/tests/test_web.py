"""หน้าเว็บ (Jinja2), session cookie + CSRF, security headers และไฟล์ static"""
import re

import pytest

from conftest import login, login_cookie

PAGES = ['/app/summary', '/app/employees', '/app/projects']


@pytest.mark.parametrize('path', PAGES)
def test_pages_redirect_to_login_when_not_logged_in(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers['location'] == f'/login?next={path}'


def test_login_page_renders_without_external_resources(client):
    r = client.get('/login')
    assert r.status_code == 200 and 'text/html' in r.headers['content-type']
    html = r.text
    assert 'id="login-form"' in html
    assert not re.search(r'(src|href)="(https?:)?//', html)          # ไม่มี CDN / ไฟล์จากภายนอก
    assert '<script>' not in html                                     # ไม่มี inline script


def test_login_page_next_parameter_is_sanitized(client):
    for evil in ('//evil.example', 'https://evil.example', '/\\evil.example'):
        html = client.get('/login', params={'next': evil}).text
        assert 'data-next="/app/summary"' in html, evil
    assert 'data-next="/app/projects"' in client.get('/login', params={'next': '/app/projects'}).text


def test_cookie_login_opens_pages_and_shows_user(client):
    login_cookie(client, 'hr_tester')
    r = client.get('/app/summary')
    assert r.status_code == 200
    assert 'ผู้จัดการบุคคล ทดสอบ' in r.text and 'HR_MANAGER' in r.text
    assert re.search(r'<meta name="csrf-token" content="[0-9a-f]{64}">', r.text)
    assert client.get('/', follow_redirects=False).headers['location'] == '/app/summary'


def test_page_permissions_enforced_server_side(client):
    login_cookie(client, 'emp_tester')                     # EMPLOYEE: มีแค่ employee:view
    assert client.get('/app/employees').status_code == 200
    denied = client.get('/app/summary')
    assert denied.status_code == 403 and 'salary:view' in denied.text
    assert client.get('/app/projects').status_code == 403
    assert client.get('/', follow_redirects=False).headers['location'] == '/app/employees'


def test_template_escapes_user_data(client, conn):
    conn.execute("UPDATE employees SET full_name = '<script>alert(1)</script>' WHERE emp_id = 'E900'")
    login_cookie(client, 'hr_tester')
    html = client.get('/app/summary').text
    assert '<script>alert(1)</script>' not in html and '&lt;script&gt;alert(1)&lt;/script&gt;' in html


def test_cookie_get_works_without_csrf(client):
    login_cookie(client, 'hr_tester')
    assert client.get('/employees/E001/summary').status_code == 200


def test_cookie_write_requires_csrf_token(client):
    csrf = login_cookie(client, 'hr_tester')
    body = {'base_salary': 31000, 'effective_date': '2026-03-01'}
    assert client.post('/employees/E002/salaries', json=body).status_code == 403
    assert client.post('/employees/E002/salaries', json=body, headers={'X-CSRF-Token': 'wrong'}).status_code == 403
    assert client.post('/employees/E002/salaries', json=body, headers={'X-CSRF-Token': csrf}).status_code == 201
    assert client.patch('/projects/P001/status', json={'status': 'ON_HOLD'}).status_code == 403
    assert client.patch('/projects/P001/status', json={'status': 'ON_HOLD'}, headers={'X-CSRF-Token': csrf}).status_code == 200


def test_bearer_requests_do_not_need_csrf(client):
    headers = login(client, 'hr_tester')
    assert client.post('/employees/E002/salaries', json={'base_salary': 31000, 'effective_date': '2026-03-01'}, headers=headers).status_code == 201


def test_cookie_logout_revokes_session_and_clears_cookie(client):
    csrf = login_cookie(client, 'hr_tester')
    assert client.post('/auth/logout').status_code == 403              # logout ก็ต้องมี CSRF
    r = client.post('/auth/logout', headers={'X-CSRF-Token': csrf})
    assert r.status_code == 204
    assert 'rmutp_session=""' in r.headers.get('set-cookie', '') or 'Max-Age=0' in r.headers.get('set-cookie', '')
    assert client.get('/app/summary', follow_redirects=False).status_code == 303


def test_session_cookie_flags(client):
    r = client.post('/auth/login', json={'username': 'hr_tester', 'password': 'Test@1234'})
    cookie = r.headers['set-cookie']
    assert 'rmutp_session=' in cookie and 'HttpOnly' in cookie and 'SameSite=lax' in cookie and 'Path=/' in cookie


def test_security_headers_on_pages_and_api(client):
    for path in ('/login', '/health', '/static/css/app.css'):
        h = client.get(path).headers
        assert "script-src 'self'" in h['content-security-policy'], path
        assert h['x-content-type-options'] == 'nosniff' and h['x-frame-options'] == 'DENY'
    assert 'content-security-policy' not in client.get('/docs').headers         # Swagger UI ใช้ CDN จึงยกเว้น


@pytest.mark.parametrize('path', ['/static/css/app.css', '/static/js/api.js', '/static/js/login.js', '/static/js/summary.js',
                                  '/static/js/employees.js', '/static/js/projects.js'])
def test_static_assets_served_and_self_contained(client, path):
    r = client.get(path)
    assert r.status_code == 200
    code = r.text.replace("'http://www.w3.org/2000/svg'", '')       # namespace ของ SVG (สร้างไอคอน) เป็นตัวระบุ ไม่ใช่การโหลดไฟล์
    assert not re.search(r'https?://', code)            # ไม่เรียกทรัพยากรภายนอก
    if path.endswith('.js'):                            # สร้าง DOM ด้วย textContent เท่านั้น (ไม่แปลงข้อความเป็น HTML)
        assert not re.search(r'\.(innerHTML|outerHTML)\s*[+]?=|insertAdjacentHTML|document\.write|\beval\(|new Function\(', r.text)


# Dark Tactile: พื้นหลัง / การ์ด+Sidebar / ช่องกรอก+เมนูย่อยแบบยุบลึก / ข้อความหลัก / ข้อความรอง
BASE_COLORS = {'#121316', '#1B1D21', '#131417', '#F3F4F6', '#9CA3AF'}
EMERALD_COLORS = {'#10B981', '#059669', '#064E3B', '#0D281E'}                  # Accent / Hover / เขียวเข้ม / พื้นไฮไลต์เข้ม
# rgba ที่อนุญาต: เส้นขอบ/แสงขอบบน (ขาวโปร่ง), เงา/ฉากหลัง dialog (ดำโปร่ง), เรืองแสง (#10B981 โปร่ง)
ALLOWED_RGBA = {'255, 255, 255', '0, 0, 0', '16, 185, 129'}


def css_text(client) -> str:
    return re.sub(r'/\*.*?\*/', '', client.get('/static/css/app.css').text, flags=re.S)   # ไม่นับสีที่เขียนในคอมเมนต์


def test_css_uses_only_the_specified_palette(client):
    css = css_text(client)
    colors = {c.upper() for c in re.findall(r'#[0-9A-Fa-f]{3,8}\b', css)}
    assert colors == BASE_COLORS | EMERALD_COLORS                             # ใช้ครบทุกสีและไม่มีสีอื่น
    rgba = re.findall(r'rgba\((\d+, \d+, \d+), (0?\.\d+)\)', css)
    assert len(rgba) == len(re.findall(r'rgba?\(', css)) and {c for c, _ in rgba} == ALLOWED_RGBA
    assert 'rgba(255, 255, 255, 0.08)' in css                                 # เส้นขอบบางตามสเปก
    assert not re.search(r'\b(hsla?|hwb|lab|lch|oklch|color-mix)\(', css)
    values = re.findall(r'[{;]\s*-{0,2}[a-z][a-z-]*\s*:\s*([^;{}]*)', css)          # ค่าของทุก declaration
    named = [v for v in values if re.search(r'(?<![\w-])(red|green|blue|black|white|gray|grey|teal|lime|olive|navy|silver)(?![\w-])', v, flags=re.I)]
    assert len(values) > 200 and named == []                                  # ไม่ใช้ชื่อสีแทนรหัสสี


def test_css_theme_variables_and_components(client):
    css = css_text(client)
    variables = dict(re.findall(r'--([a-z-]+):\s*(#[0-9A-Fa-f]{6})', css))
    assert variables == {'bg': '#121316', 'card': '#1B1D21', 'well': '#131417', 'ink': '#F3F4F6', 'muted': '#9CA3AF',
                         'primary': '#10B981', 'primary-hover': '#059669', 'forest': '#064E3B', 'tint': '#0D281E'}
    assert re.search(r'--line:\s*rgba\(255, 255, 255, 0\.08\)', css) and re.search(r'--edge:\s*rgba\(255, 255, 255, 0\.08\)', css)
    rule = lambda sel: re.search(re.escape(sel) + r'\s*\{([^}]*)\}', css).group(1)     # noqa: E731
    assert 'background: var(--primary)' in rule('.btn-primary') and 'color: var(--bg)' in rule('.btn-primary')   # ปุ่มหลัก ตัวอักษรเข้มบนเขียวสว่าง
    assert 'var(--primary-hover)' in rule('.btn-primary:hover')                       # Hover #059669
    assert 'inset 0 1px 0 var(--edge)' in rule('.btn ') and 'translateY(1px)' in rule('.btn:active')   # มิติแสงขอบบน + ยุบเมื่อกด
    assert 'var(--well)' in rule('input, select, textarea') and 'var(--well)' in rule('.nav-list')     # ช่องกรอก/เมนูย่อยแบบยุบลึก
    assert 'var(--tint)' in rule('.nav-link.is-active')                               # Active Menu
    assert 'var(--glow)' in rule('.nav-link.is-active .nav-dot') and 'var(--glow)' in rule('.nav-group.is-active .nav-bar')   # Bullet/ขีดสถานะเรืองแสง
    assert 'var(--tint)' in rule('.pill-strong')                                      # Badge สถานะ
    assert 'var(--tint)' in rule('.data-table tr.is-selected td')                     # รายการที่เลือก
    assert 'var(--forest)' in rule('.brand-logo')                                     # Dark accent ใน Sidebar (พื้นหลังโลโก้)
    assert 'color-scheme: dark' in rule(':root') and 'color-scheme: dark' in rule('select ')   # รายการ <select> ที่กางออกเป็นโทนมืด
    assert 'var(--well)' not in rule('option, optgroup') and 'var(--card)' in rule('option, optgroup')


def test_logo_svg_in_sidebar_login_and_favicon(client):
    """โลโก้ SVG ชุดเดียว: symbol #rmutp-logo ใน sprite (Sidebar/Login) ต้องตรงกับไฟล์ favicon /static/img/logo.svg ทุก element"""
    favicon = client.get('/static/img/logo.svg')
    assert favicon.status_code == 200 and favicon.headers['content-type'].startswith('image/svg+xml')
    login_cookie(client, 'hr_tester')
    html = client.get('/app/employees').text
    symbol = re.search(r'<symbol id="rmutp-logo" viewBox="0 0 48 48">(.*?)</symbol>', html, flags=re.S).group(1)
    shapes = re.findall(r'<(?:path|circle)[^>]*/>', symbol)
    assert len(shapes) >= 10 and all(s in favicon.text for s in shapes)
    for grad in ('rl-top', 'rl-left', 'rl-right'):                                              # gradient ที่ใช้ทำมิติแสงเงา
        assert f'<linearGradient id="{grad}"' in html and f'<linearGradient id="{grad}"' in favicon.text
    assert {'#10B981', '#064E3B'} <= set(re.findall(r'#[0-9A-F]{6}', symbol + favicon.text))
    assert '<use href="#rmutp-logo">' in html and '>RE</span>' not in html
    assert '<link rel="icon" type="image/svg+xml" href="/static/img/logo.svg">' in html
    client.cookies.clear()
    login = client.get('/login').text
    assert '<use href="#rmutp-logo">' in login and '<link rel="icon" type="image/svg+xml" href="/static/img/logo.svg">' in login


def test_login_page_split_card_keeps_hooks(client):
    html = client.get('/login', params={'next': '/app/projects'}).text
    for hook in ('id="login-form"', 'id="username" name="username"', 'id="password" name="password" type="password"', 'id="login-error"',
                 'id="login-submit"', 'data-next="/app/projects"', 'class="auth-card"', 'class="auth-brand"', 'class="auth-form"',
                 'aria-controls="password"', 'aria-pressed="false"'):
        assert hook in html, hook
    # ปุ่มดูรหัสผ่าน: type="button" (ไม่ส่งฟอร์ม) อยู่ในกล่องเดียวกับช่องรหัสผ่าน และไม่มี inline handler (CSP script-src 'self')
    assert re.search(r'<div class="input-icon has-toggle">.*?<input id="password"[^>]*>\s*<button type="button" id="toggle-password" class="pw-toggle"', html, flags=re.S)
    assert not re.search(r'\son[a-z]+=', html) and '<script>' not in html
    assert 'src="/static/js/login.js?v=' in html and 'href="/static/css/app.css?v=' in html   # บังคับโหลดไฟล์รุ่นใหม่ ไม่ใช้ของเก่าใน cache
    css_all = css_text(client)
    rule = lambda sel: re.search(re.escape(sel) + r'\s*\{([^}]*)\}', css_all).group(1)     # noqa: E731
    assert 'position: relative' in rule('.input-icon ') and 'z-index: 1' in rule('.input-icon input ')
    assert 'z-index: 3' in rule('.pw-toggle ') and 'pointer-events: none' in rule('.pw-toggle svg, .pw-toggle use')
    js_toggle = client.get('/static/js/login.js').text
    assert "getElementById('toggle-password')" in js_toggle and "toggle.addEventListener('click'" in js_toggle
    assert "setAttribute('aria-pressed'" in js_toggle and "setAttribute('aria-label'" in js_toggle and 'pass.focus()' in js_toggle
    # ฝั่งซ้ายเหลือเฉพาะโลโก้ + ชื่อบริษัท + tagline (ไม่มีคำอธิบาย การ์ดจุดเด่น หรือแถบสถานะ)
    brand = re.search(r'<section class="auth-brand"[^>]*>(.*?)</section>', html, flags=re.S).group(1)
    assert re.sub(r'\s+', ' ', re.sub(r'<svg.*?</svg>', 'LOGO', brand, flags=re.S)).strip() == \
        'LOGO <h1 id="intro-title">RMUTP ENGINEERING</h1> <p class="auth-tagline">Software Engineering ERP</p>'
    assert '<use href="#rmutp-logo">' in brand
    for gone in ('auth-features', 'lede', 'login-status', 'sys-status', '21 โมดูล'):
        assert gone not in html, gone
    css_brand = re.search(r'\.auth-brand \{([^}]*)\}', css_text(client)).group(1)
    assert all(k in css_brand for k in ('justify-content: center', 'align-items: center', 'text-align: center'))
    # ไม่เปิดเผยบัญชีทดลองบนหน้า Login (ข้อมูลบัญชี demo อยู่ใน README.md เท่านั้น)
    for leak in ('Demo@2026', 'demo-fill', 'demo-accounts', 'data-user=', 'บัญชีทดลอง', 'superadmin', 'hr.manager', 'customer01'):
        assert leak not in html, leak
    for field in ('username', 'password'):                                                          # ช่องกรอกว่างตั้งแต่เริ่ม
        tag = re.search(rf'<input id="{field}"[^>]*>', html).group(0)
        assert ' value=' not in tag, tag
    note = re.search(r'id="login-submit"[^>]*>.*?</button>\s*<p class="auth-note"><svg class="ico auth-note-ico"[^>]*><use href="#i-lock"></use></svg><span>([^<]+)</span>', html, flags=re.S)
    assert note and 'RBAC' in note.group(1) and 'ติดต่อผู้ดูแลระบบ' in note.group(1)
    css = css_text(client)
    assert not re.search(r'\.demo-', css)
    assert 'align-content: center' in re.search(r'\.auth-form\s*\{([^}]*)\}', css).group(1)         # ฟอร์มอยู่กึ่งกลางแนวตั้ง
    bg = re.search(r'\.login-page\s*\{([^}]*)\}', css).group(1)
    assert 'radial-gradient' in bg and 'var(--grid-line) 1px' in bg                                   # Emerald glow + ลายตาราง
    js = client.get('/static/js/login.js').text
    assert "pass.type = show ? 'text' : 'password'" in js and '#i-eye-off' in js and 'login-status' not in js
    assert 'Demo@2026' not in js and 'demo-fill' not in js and 'pass.value =' not in js and 'user.value =' not in js


def test_project_work_shows_hint_when_no_projects(client, modules):
    login_cookie(client, 'admin_tester')
    html = client.get('/app/project-work').text
    hint = re.search(r'<div class="empty-hint" id="pw-empty" role="status" hidden>(.*?)</div>\s*</div>', html, flags=re.S)
    assert hint and ('บัญชีนี้ยังไม่ได้รับมอบหมายให้ดูแลโครงการใด (หากต้องการทดสอบจัดการงานโครงการ '
                     'กรุณาเข้าสู่ระบบด้วยบัญชี pm, teamlead, developer หรือ superadmin)') in hint.group(1)
    js = client.get('/static/js/project_work.js').text
    assert "if (!rows.length)" in js and "getElementById('pw-empty').hidden = false" in js


def test_css_cards_do_not_overflow_on_mobile(client):
    """ตรวจจริงด้วย headless Chrome ที่ 390px แล้ว: การ์ดแบบ grid ต้องมีคอลัมน์ minmax(0, 1fr) และ grid-2 ต้องไม่บังคับกว้างเกินจอ"""
    css = css_text(client)
    rule = lambda sel: re.search(re.escape(sel) + r'\s*\{([^}]*)\}', css).group(1)     # noqa: E731
    assert 'grid-template-columns: minmax(0, 1fr)' in rule('.card ')
    assert 'min(320px, 100%)' in rule('.grid-2')
    assert re.search(r'\.card > \*[^{]*\[data-panel\]\s*\{\s*min-width: 0;', css)


def test_icons_are_inline_svg_from_shared_partial(client):
    """ไอคอนมาจาก frontend/templates/partials/icons.html (sprite + macro) ไม่ใช้ฟอนต์ไอคอน/CDN และทุก <use> อ้าง symbol ที่มีอยู่จริง"""
    login_cookie(client, 'hr_tester')
    html = client.get('/app/employees').text
    symbols = set(re.findall(r'<symbol id="i-([a-z-]+)" viewBox="0 0 24 24">', html))
    used = set(re.findall(r'<use href="#i-([a-z-]+)">', html))
    assert len(symbols) >= 40 and used and used <= symbols
    js = client.get('/static/js/api.js').text
    assert set(re.findall(r"\['([a-z-]+)', \[", js)) | {'arrow'} <= symbols     # ไอคอนที่ปุ่ม JS เลือกใช้ต้องมีใน sprite
    assert not re.search(r'(fontawesome|font-awesome|<i class="fa|material-icons)', html, flags=re.I)
    client.cookies.clear()                                                     # หน้าเข้าสู่ระบบ (ยังไม่ล็อกอิน) ก็ใช้ sprite เดียวกัน
    login = client.get('/login').text
    assert '<use href="#i-login">' in login and '<symbol id="i-login"' in login


def test_sidebar_groups_clock_and_header(client):
    login_cookie(client, 'hr_tester')
    html = client.get('/app/employees').text
    groups = re.findall(r'<button class="nav-group-btn" type="button" aria-expanded="(true|false)" aria-controls="(nav-g\d+)">', html)
    assert len(groups) > 1 and sum(e == 'true' for e, _ in groups) == 1                                 # กางเฉพาะกลุ่มของหน้าปัจจุบัน
    for expanded, gid in groups:                                                                        # กลุ่มที่พับ: เมนูย่อย hidden
        assert re.search(rf'<ul class="nav-list" id="{gid}"{"" if expanded == "true" else " hidden"}>', html)
    active = re.search(r'<a class="nav-link is-active" href="/app/employees" aria-current="page">\s*<span class="nav-dot"', html)
    assert active and html.count('class="nav-bar"') == len(groups)
    for hook in ('id="sys-time"', 'id="sys-date"', 'id="sys-status"', 'id="quick-search"', 'id="notif-link"', 'id="notif-count"',
                 'id="logout-btn"', 'id="menu-toggle"', 'class="profile-capsule"', 'class="greeting"'):
        assert hook in html, hook


@pytest.mark.parametrize('path, ids', [
    ('/app/employees', ['emp-preview', 'ep-name', 'ep-check', 'add-employee-form', 'a-emp-id', 'add-employee-error']),
    ('/app/projects', ['proj-preview', 'pp-name', 'pp-value', 'pp-check', 'add-project-form', 'n-id', 'add-project-error']),
    ('/app/crm', ['quote-preview', 'qp-total', 'qp-check', 'quote-form', 'q-lines', 'q-totals', 'q-error']),
])
def test_split_workspace_has_form_preview_and_tips(client, modules, path, ids):
    login_cookie(client, 'admin_tester')
    html = client.get(path).text
    assert 'class="dialog is-workspace"' in html and 'class="workspace' in html and 'class="ws-side"' in html and 'class="tips"' in html
    for i in ids:
        assert f'id="{i}"' in html, i


@pytest.mark.parametrize('path', ['/static/js/api.js', '/static/js/admin.js', '/static/js/login.js', '/static/css/app.css', '/static/img/logo.svg'])
def test_static_files_must_revalidate(client, path):
    """ไฟล์ static ต้องมี Cache-Control: no-cache (เบราว์เซอร์ถามเซิร์ฟเวอร์ทุกครั้ง ใช้ ETag ตอบ 304) กัน HTML ใหม่ทำงานกับ JS รุ่นเก่าใน cache"""
    r = client.get(path)
    assert r.status_code == 200 and r.headers['cache-control'] == 'no-cache' and r.headers.get('etag')
    assert client.get(path, headers={'If-None-Match': r.headers['etag']}).status_code == 304


def test_sidebar_is_pinned_on_desktop(client):
    """ตรวจใน Headless Chrome แล้ว (1280x800, scrollTo 600 -> .sidebar top = 0): body.app ต้องสูงตามเนื้อหา sticky จึงไม่หลุดหลังเลื่อนเกิน 1 จอ"""
    css = css_text(client)
    rule = lambda sel: re.search(re.escape(sel) + r'\s*\{([^}]*)\}', css).group(1)     # noqa: E731
    app, side = rule('.app '), rule('.sidebar ')
    assert 'height: auto' in app and 'min-height: 100vh' in app                         # ไม่ถูก html, body { height: 100% } ล็อกไว้ 1 จอ
    for decl in ('position: sticky', 'top: 0', 'height: 100vh', 'align-self: start', 'overflow-y: auto'):
        assert decl in side, decl
    assert 'position: sticky' in rule('.sys-panel ') and 'bottom: 0' in rule('.sys-panel ')   # นาฬิกาตรึงขอบล่าง Sidebar
    mobile = re.search(r'@media \(max-width: 860px\)\s*\{(.*?)\n\}', css, flags=re.S).group(1)
    assert re.search(r'\.sidebar \{ position: fixed;', mobile)                            # มือถือยังเป็นลิ้นชักแบบเดิม


def test_css_has_no_external_imports(client):
    css = client.get('/static/css/app.css').text
    assert '@import' not in css and '@font-face' not in css and 'url(' not in css
