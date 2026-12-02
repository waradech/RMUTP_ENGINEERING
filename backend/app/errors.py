"""แปลง error จาก PostgreSQL เป็น HTTP status ที่สื่อความหมาย"""
from __future__ import annotations

from contextlib import contextmanager

from fastapi import HTTPException
from psycopg import errors as pg


def db_http_error(exc: Exception) -> HTTPException:
    diag = getattr(exc, 'diag', None)
    message = (diag.message_primary if diag and diag.message_primary else str(exc)).strip()
    constraint = diag.constraint_name if diag else None
    detail = {'message': message, **({'constraint': constraint} if constraint else {})}
    if isinstance(exc, pg.UniqueViolation):
        return HTTPException(409, detail)
    if isinstance(exc, pg.RaiseException):          # กติกาธุรกิจจาก trigger (P0001)
        return HTTPException(409, detail)
    if isinstance(exc, (pg.ForeignKeyViolation, pg.CheckViolation, pg.NotNullViolation, pg.DataError)):
        return HTTPException(422, detail)
    raise exc


@contextmanager
def map_db_errors():
    try:
        yield
    except (pg.UniqueViolation, pg.RaiseException, pg.ForeignKeyViolation, pg.CheckViolation, pg.NotNullViolation, pg.DataError) as exc:
        raise db_http_error(exc) from exc
