"""บันทึก Audit Log (audit_logs เป็น append-only) และช่วยอ่าน IP ของผู้ใช้"""
from __future__ import annotations

import ipaddress
import json
from functools import partial

import psycopg
from fastapi import Request
from psycopg.types.json import Jsonb

from .security import CurrentUser

_dumps = partial(json.dumps, default=str, ensure_ascii=False)


def client_ip(request: Request) -> str | None:
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:            # เช่น 'testclient' ของ TestClient
        return None


def audit(conn: psycopg.Connection, request: Request, user: CurrentUser | None, action: str, table: str, entity_id: str,
          old: dict | None = None, new: dict | None = None) -> None:
    conn.execute(
        """INSERT INTO audit_logs (user_id, action, entity_table, entity_id, old_data, new_data, ip_address)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (user.user_id if user else None, action, table, str(entity_id),
         Jsonb(old, dumps=_dumps) if old is not None else None, Jsonb(new, dumps=_dumps) if new is not None else None,
         client_ip(request)))
