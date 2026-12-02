"""การเชื่อมต่อ PostgreSQL ด้วย Psycopg 3

- ทุก connection ตั้ง timezone=Asia/Bangkok และ client_encoding=UTF8
- autocommit=True: การเขียนข้อมูลทุกจุดต้องอยู่ใน `with conn.transaction():`
  (ถ้ามี transaction ครอบอยู่แล้ว เช่น ตอน pytest จะกลายเป็น SAVEPOINT อัตโนมัติ จึงทดสอบแล้ว ROLLBACK ได้ทั้งหมด)
- ทุก query ต้องส่งค่าผ่าน placeholder (%s / %(name)s) ห้ามต่อสตริง SQL ด้วยค่าจากผู้ใช้
"""
from __future__ import annotations

from collections.abc import Iterator

import psycopg
from fastapi import Depends
from psycopg.rows import dict_row

from .config import Settings, get_settings


def connect(settings: Settings) -> psycopg.Connection:
    return psycopg.connect(autocommit=True, row_factory=dict_row, **settings.connect_kwargs())


def get_conn(settings: Settings = Depends(get_settings)) -> Iterator[psycopg.Connection]:
    conn = connect(settings)
    try:
        yield conn
    finally:
        conn.close()
