/* หน้าเข้าสู่ระบบ: ส่ง POST /auth/login แล้ว Backend ตั้ง session cookie แบบ HttpOnly ให้ */
'use strict';

document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('login-form');
  const user = document.getElementById('username');
  const pass = document.getElementById('password');
  const error = document.getElementById('login-error');
  const submit = document.getElementById('login-submit');
  const next = document.body.dataset.next || '/app/summary';

  // ปุ่มลูกตา: สลับแสดง/ซ่อนรหัสผ่าน (เปลี่ยนเฉพาะชนิดช่องกรอก ไม่ส่งข้อมูลไปไหน) ผูก event ที่นี่เท่านั้น (CSP script-src 'self' ห้าม inline onclick)
  const toggle = document.getElementById('toggle-password');
  if (toggle && pass) {
    // กันปุ่มแย่งโฟกัสตอนกดเมาส์ ช่องรหัสผ่านจึงยังโฟกัสอยู่และเคอร์เซอร์ไม่กระโดด
    toggle.addEventListener('mousedown', (e) => e.preventDefault());
    toggle.addEventListener('click', () => {
      const show = pass.type === 'password';
      const caret = [pass.selectionStart, pass.selectionEnd];
      pass.type = show ? 'text' : 'password';
      const label = show ? 'ซ่อนรหัสผ่าน' : 'แสดงรหัสผ่าน';
      toggle.setAttribute('aria-pressed', String(show));
      toggle.setAttribute('aria-label', label);
      toggle.title = label;
      toggle.querySelector('use').setAttribute('href', show ? '#i-eye-off' : '#i-eye');
      pass.focus();
      try { pass.setSelectionRange(caret[0] ?? pass.value.length, caret[1] ?? pass.value.length); } catch { /* บางชนิดช่องไม่รองรับ selection */ }
    });
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    error.hidden = true;
    if (!user.value.trim() || !pass.value) {
      error.textContent = 'กรุณากรอกชื่อผู้ใช้และรหัสผ่าน';
      error.hidden = false;
      return;
    }
    submit.disabled = true;
    submit.setAttribute('aria-busy', 'true');
    try {
      const res = await fetch('/auth/login', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ username: user.value.trim(), password: pass.value }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'เข้าสู่ระบบไม่สำเร็จ');
      window.location.assign(next);
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      pass.select();
    } finally {
      submit.disabled = false;
      submit.removeAttribute('aria-busy');
    }
  });
});
