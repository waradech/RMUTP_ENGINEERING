"""อ่านค่าตั้งจาก .env (โฟลเดอร์รากของโปรเจกต์) และตัวแปรสภาพแวดล้อม

- ไม่ใช้ package เพิ่ม (parser เล็ก ๆ ในไฟล์นี้)
- APP_ENV=test -> ใช้ DB_NAME_TEST (pytest ตั้งค่านี้ก่อน import แอป), อื่น ๆ -> DB_NAME_DEMO
- รหัสผ่านไม่ถูกแสดงใน repr() ของ Settings
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / '.env'
TIMEZONE = 'Asia/Bangkok'


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        values[key] = value
    return values


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == '':
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_user: str
    db_password: str = field(repr=False)
    db_name: str
    app_env: str
    require_auth: bool = True
    session_ttl_minutes: int = 480
    login_max_attempts: int = 5
    login_lock_minutes: int = 15
    media_root: Path = PROJECT_ROOT / 'frontend' / 'static'      # รูปโปรไฟล์: avatars/ (สร้างจากสคริปต์) และ uploads/avatars/ (อัปโหลด)
    storage_root: Path = PROJECT_ROOT / 'storage'                # ไฟล์เอกสารแนบ: documents/<เลขที่>/... (อยู่ใน .gitignore)

    def connect_kwargs(self) -> dict:
        return dict(host=self.db_host, port=self.db_port, user=self.db_user, password=self.db_password, dbname=self.db_name,
                    options=f'-c timezone={TIMEZONE}', client_encoding='UTF8', application_name=f'rmutp_backend_{self.app_env}')


def build_settings(values: dict[str, str]) -> Settings:
    missing = [k for k in ('DB_HOST', 'DB_PORT', 'DB_USER', 'DB_PASSWORD', 'DB_NAME_DEMO', 'DB_NAME_TEST') if not values.get(k)]
    if missing:
        raise RuntimeError(f'ค่าตั้งไม่ครบใน .env: {", ".join(missing)}')
    app_env = values.get('APP_ENV', 'demo').strip().lower()
    db_name = values['DB_NAME_TEST'] if app_env == 'test' else values['DB_NAME_DEMO']
    if app_env == 'test' and values['DB_NAME_TEST'] == values['DB_NAME_DEMO']:
        raise RuntimeError('DB_NAME_TEST ต้องไม่ใช่ฐานเดียวกับ DB_NAME_DEMO (กันการทดสอบลบ/แก้ข้อมูล demo)')
    return Settings(
        db_host=values['DB_HOST'], db_port=int(values['DB_PORT']), db_user=values['DB_USER'], db_password=values['DB_PASSWORD'],
        db_name=db_name, app_env=app_env,
        require_auth=_bool(values.get('CORE_API_REQUIRE_AUTH'), True),
        session_ttl_minutes=int(values.get('SESSION_TTL_MINUTES') or 480),
        login_max_attempts=int(values.get('LOGIN_MAX_ATTEMPTS') or 5),
        login_lock_minutes=int(values.get('LOGIN_LOCK_MINUTES') or 15),
        media_root=Path(values['MEDIA_ROOT']).resolve() if values.get('MEDIA_ROOT') else PROJECT_ROOT / 'frontend' / 'static',
        storage_root=Path(values['STORAGE_ROOT']).resolve() if values.get('STORAGE_ROOT') else PROJECT_ROOT / 'storage',
    )


@lru_cache
def get_settings() -> Settings:
    values = parse_env_file(ENV_FILE)
    values.update({k: v for k, v in os.environ.items() if k.startswith(('DB_', 'APP_', 'CORE_', 'SESSION_', 'LOGIN_', 'MEDIA_', 'STORAGE_'))})
    return build_settings(values)
