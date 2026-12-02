"""เอกสารและเวอร์ชัน (documents, document_versions) + ส่งอนุมัติผ่าน Workflow DOCUMENT

ความปลอดภัยของไฟล์
- รับเฉพาะ .pdf .docx .xlsx .pptx .png .jpg .jpeg .txt .csv ไม่เกิน 10 MB (ตรงกับ CHECK ในฐานข้อมูล)
- ตรวจเนื้อไฟล์จริง: PDF ต้องขึ้นต้น %PDF-, Office ต้องเป็น ZIP ที่มี [Content_Types].xml, รูปตรวจลายเซ็น, ข้อความต้องเป็น UTF-8 และไม่มีไบต์ NUL
- ชื่อไฟล์ที่เก็บสร้างโดยระบบ (documents/<เลขที่>/v<n>_<สุ่ม>.<นามสกุล>) ไม่ใช้ชื่อจากผู้ใช้ จึงไม่มี path traversal
  ตอนดาวน์โหลดตรวจซ้ำว่าพาธอยู่ใต้ STORAGE_ROOT และส่งแบบ attachment + nosniff + CSP sandbox
สถานะ: DRAFT -> PENDING (รออนุมัติ) -> APPROVED / REJECTED / RETURNED; อัปโหลดเวอร์ชันใหม่หลังอนุมัติ = กลับเป็น DRAFT (ต้องอนุมัติใหม่)
สิทธิ์: document:view ดู/ดาวน์โหลด / document:create สร้างและอัปโหลดของตนเอง / document:update อัปโหลดแทนผู้อื่น / document:approve จัดเก็บ (ARCHIVED)
"""
from __future__ import annotations

import io
import os
import re
import secrets
import zipfile
from pathlib import Path

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from .. import ledger, workflow
from ..audit import audit
from ..config import Settings, get_settings
from ..db import get_conn
from ..errors import map_db_errors
from ..media import MEDIA_CSP, read_limited, sniff_image
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['documents'])
MAX_DOC_BYTES = 10 * 1024 * 1024
DOC_TYPES = {
    '.pdf': 'application/pdf',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.txt': 'text/plain', '.csv': 'text/csv',
}
SAFE_NAME = re.compile(r'[^A-Za-z0-9ก-๙._ -]+')


def sniff_document(ext: str, data: bytes) -> bool:
    """เนื้อไฟล์ตรงกับนามสกุลหรือไม่"""
    if ext == '.pdf':
        return data.startswith(b'%PDF-')
    if ext in ('.docx', '.xlsx', '.pptx'):
        if not data.startswith(b'PK\x03\x04'):
            return False
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
        except zipfile.BadZipFile:
            return False
        folder = {'.docx': 'word/', '.xlsx': 'xl/', '.pptx': 'ppt/'}[ext]
        return '[Content_Types].xml' in names and any(n.startswith(folder) for n in names)
    if ext == '.png':
        return sniff_image(data) == 'image/png'
    if ext in ('.jpg', '.jpeg'):
        return sniff_image(data) == 'image/jpeg'
    if ext in ('.txt', '.csv'):
        if b'\x00' in data:
            return False
        try:
            data.decode('utf-8')
        except UnicodeDecodeError:
            return False
        return True
    return False


def clean_filename(name: str) -> str:
    """ชื่อไฟล์สำหรับแสดง/ดาวน์โหลดเท่านั้น (ตัดพาธและอักขระพิเศษออก)"""
    base = name.replace('\\', '/').rsplit('/', 1)[-1]
    base = SAFE_NAME.sub('_', base).strip(' .') or 'file'
    return base[:200]


def resolve_stored(root: Path, stored: str) -> Path | None:
    rel = stored[len('storage/'):] if stored.startswith('storage/') else stored     # ข้อมูล demo เก็บพาธขึ้นต้น storage/
    if '..' in Path(rel).parts or Path(rel).is_absolute():
        return None
    base = Path(root).resolve()
    target = (base / rel).resolve()
    return target if target.is_relative_to(base) else None


class DocumentIn(Strict):
    title: str = Field(min_length=1, max_length=250)
    category_id: int = Field(gt=0)
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    description: str | None = Field(default=None, max_length=4000)


DOC_SELECT = """SELECT d.*, c.category_name, e.full_name AS created_by_name, p.project_name, ar.status AS approval_status, ar.current_step_order,
                       (SELECT max(v.version_no) FROM document_versions v WHERE v.document_id = d.document_id) AS latest_version
                  FROM documents d JOIN document_categories c USING (category_id) JOIN employees e ON e.emp_id = d.created_by_emp_id
                  LEFT JOIN projects p ON p.project_id = d.project_id LEFT JOIN approval_requests ar ON ar.approval_request_id = d.approval_request_id
                 WHERE d.deleted_at IS NULL"""


def _doc(conn: psycopg.Connection, doc_id: int, settings: Settings) -> dict:
    d = conn.execute(DOC_SELECT + ' AND d.document_id = %s', (doc_id,)).fetchone()
    if d is None:
        raise HTTPException(404, 'ไม่พบเอกสาร')
    d['versions'] = conn.execute("""SELECT v.version_id, v.version_no, v.file_name, v.mime_type, v.file_size_bytes, v.uploaded_at, v.change_note,
                                           e.full_name AS uploaded_by FROM document_versions v LEFT JOIN employees e ON e.emp_id = v.uploaded_by_emp_id
                                     WHERE v.document_id = %s ORDER BY v.version_no DESC""", (doc_id,)).fetchall()
    for v in d['versions']:
        stored = conn.execute("SELECT stored_path FROM document_versions WHERE version_id = %s", (v['version_id'],)).fetchone()['stored_path']
        path = resolve_stored(settings.storage_root, stored)
        v['file_available'] = bool(path and path.is_file())
        v['download_url'] = f'/documents/versions/{v["version_id"]}/download'
    return d


@router.get('/documents', summary='รายการเอกสาร')
def list_docs(status: str | None = Query(default=None, pattern='^(DRAFT|PENDING|APPROVED|REJECTED|RETURNED|ARCHIVED)$'),
              category_id: int | None = Query(default=None, gt=0), q: str | None = Query(default=None, max_length=100),
              conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('document:view', employee_only=True))):
    sql, params = DOC_SELECT, {}
    if status:
        sql += ' AND d.status = %(s)s'; params['s'] = status
    if category_id:
        sql += ' AND d.category_id = %(c)s'; params['c'] = category_id
    if q:
        sql += r" AND (d.title ILIKE %(q)s ESCAPE '\' OR d.document_no ILIKE %(q)s ESCAPE '\')"
        params['q'] = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    return {'documents': conn.execute(sql + ' ORDER BY d.created_at DESC, d.document_id DESC', params).fetchall(),
            'categories': conn.execute("SELECT * FROM document_categories ORDER BY category_id").fetchall(),
            'allowed_extensions': sorted(DOC_TYPES), 'max_bytes': MAX_DOC_BYTES}


@router.get('/documents/{document_id}', summary='เอกสาร 1 รายการพร้อมทุกเวอร์ชัน')
def get_doc(document_id: int, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
            _: CurrentUser = Depends(require_access('document:view', employee_only=True))):
    return _doc(conn, document_id, settings)


@router.post('/documents', status_code=201, summary='สร้างเอกสาร (DRAFT) แล้วอัปโหลดไฟล์เป็นเวอร์ชัน')
def create_doc(body: DocumentIn, request: Request, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
               user: CurrentUser = Depends(require_access('document:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM document_categories WHERE category_id = %s", (body.category_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบหมวดเอกสาร')
        if body.project_id and conn.execute("SELECT 1 FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบโครงการ')
        year = conn.execute("SELECT EXTRACT(YEAR FROM CURRENT_DATE)::int AS y").fetchone()['y']
        no = ledger.next_doc_no(conn, 'documents', year)
        did = conn.execute("""INSERT INTO documents (document_no, title, category_id, project_id, created_by_emp_id, description)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING document_id""",
                           (no, body.title, body.category_id, body.project_id, user.emp_id, body.description)).fetchone()['document_id']
        audit(conn, request, user, 'CREATE', 'documents', no, new=body.model_dump())
    return _doc(conn, did, settings)


def _store_version(conn: psycopg.Connection, request: Request, user: CurrentUser, settings: Settings, doc_id: int, filename: str, ext: str,
                   data: bytes, change_note: str | None) -> None:
    target = None
    try:
        with map_db_errors(), conn.transaction():
            d = conn.execute("SELECT * FROM documents WHERE document_id = %s AND deleted_at IS NULL FOR UPDATE", (doc_id,)).fetchone()
            if d is None:
                raise HTTPException(404, 'ไม่พบเอกสาร')
            if d['created_by_emp_id'] != user.emp_id and not user.can('document:update'):
                raise HTTPException(403, 'อัปโหลดได้เฉพาะเอกสารของตนเอง (หรือมีสิทธิ์ document:update)')
            if d['status'] not in ('DRAFT', 'RETURNED', 'APPROVED'):
                raise HTTPException(409, f'เอกสารสถานะ {d["status"]} อัปโหลดเวอร์ชันใหม่ไม่ได้')
            n = conn.execute("SELECT COALESCE(max(version_no), 0) + 1 AS n FROM document_versions WHERE document_id = %s", (doc_id,)).fetchone()['n']
            folder = re.sub(r'[^A-Za-z0-9-]', '_', d['document_no'])
            rel = f'documents/{folder}/v{n}_{secrets.token_hex(8)}{ext}'
            target = Path(settings.storage_root) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(target.name + '.part')
            part.write_bytes(data)
            os.replace(part, target)
            vid = conn.execute("""INSERT INTO document_versions (document_id, version_no, file_name, stored_path, mime_type, file_size_bytes, uploaded_by_emp_id, change_note)
                                  VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING version_id""",
                               (doc_id, n, clean_filename(filename), rel, DOC_TYPES[ext], len(data), user.emp_id, change_note)).fetchone()['version_id']
            if d['status'] == 'APPROVED':
                conn.execute("UPDATE documents SET status = 'DRAFT' WHERE document_id = %s", (doc_id,))
            audit(conn, request, user, 'UPLOAD', 'documents', d['document_no'],
                  new={'version_no': n, 'version_id': vid, 'file_name': clean_filename(filename), 'bytes': len(data), 'status_reset': d['status'] == 'APPROVED'})
    except BaseException:
        if target is not None:
            target.unlink(missing_ok=True)
        raise


@router.put('/documents/{document_id}/versions', status_code=201, summary='อัปโหลดเวอร์ชันใหม่ (ส่งไฟล์เป็น body, filename ใน query, ≤ 10 MB)',
            openapi_extra={'requestBody': {'required': True, 'content': {'application/octet-stream': {'schema': {'type': 'string', 'format': 'binary'}}}}})
async def upload_version(document_id: int, request: Request, filename: str = Query(min_length=1, max_length=255),
                         change_note: str | None = Query(default=None, max_length=300),
                         conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
                         user: CurrentUser = Depends(require_access('document:create', employee_only=True))):
    ext = Path(filename).suffix.lower()
    if ext not in DOC_TYPES:
        raise HTTPException(415, f'รองรับเฉพาะไฟล์ {" ".join(sorted(DOC_TYPES))}')
    length = request.headers.get('content-length')
    if length and length.isdigit() and int(length) > MAX_DOC_BYTES:
        raise HTTPException(413, 'ไฟล์ใหญ่เกิน 10 MB')
    data = await read_limited(request, MAX_DOC_BYTES)
    if not data:
        raise HTTPException(422, 'ไม่ได้แนบไฟล์')
    if not await run_in_threadpool(sniff_document, ext, data):
        raise HTTPException(415, f'เนื้อไฟล์ไม่ตรงกับนามสกุล {ext}')
    await run_in_threadpool(_store_version, conn, request, user, settings, document_id, filename, ext, data, change_note)
    return await run_in_threadpool(_doc, conn, document_id, settings)


@router.get('/documents/versions/{version_id}/download', summary='ดาวน์โหลดไฟล์ของเวอร์ชัน (attachment)')
def download(version_id: int, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
             user: CurrentUser = Depends(require_access('document:view', employee_only=True))):
    v = conn.execute("""SELECT v.*, d.document_no FROM document_versions v JOIN documents d USING (document_id)
                         WHERE v.version_id = %s AND d.deleted_at IS NULL""", (version_id,)).fetchone()
    if v is None:
        raise HTTPException(404, 'ไม่พบเวอร์ชันเอกสาร')
    path = resolve_stored(settings.storage_root, v['stored_path'])
    if path is None or not path.is_file():
        raise HTTPException(404, 'ไม่พบไฟล์ในที่เก็บ (ข้อมูลตัวอย่างใน demo มีเฉพาะรายการ ไม่มีไฟล์จริง)')
    return FileResponse(path, media_type=v['mime_type'], filename=clean_filename(v['file_name']),
                        headers={'Content-Security-Policy': MEDIA_CSP, 'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


def _lock_doc(conn: psycopg.Connection, doc_id: int) -> dict:
    d = conn.execute("""SELECT d.*, ar.status AS approval_status FROM documents d LEFT JOIN approval_requests ar USING (approval_request_id)
                         WHERE d.document_id = %s AND d.deleted_at IS NULL FOR UPDATE OF d""", (doc_id,)).fetchone()
    if d is None:
        raise HTTPException(404, 'ไม่พบเอกสาร')
    return d


@router.post('/documents/{document_id}/submit', summary='ส่งเอกสารเข้า Workflow DOCUMENT (หัวหน้างานอนุมัติ)')
def submit_doc(document_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
               user: CurrentUser = Depends(require_access('document:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        d = _lock_doc(conn, document_id)
        if d['created_by_emp_id'] != user.emp_id:
            raise HTTPException(403, 'ส่งอนุมัติได้เฉพาะเอกสารของตนเอง')
        if d['status'] not in ('DRAFT', 'RETURNED'):
            raise HTTPException(409, f'ส่งอนุมัติได้เฉพาะเอกสารร่างหรือถูกส่งกลับแก้ไข (สถานะตอนนี้ {d["status"]})')
        if conn.execute("SELECT 1 FROM document_versions WHERE document_id = %s LIMIT 1", (document_id,)).fetchone() is None:
            raise HTTPException(409, 'ต้องอัปโหลดไฟล์อย่างน้อย 1 เวอร์ชันก่อนส่งอนุมัติ')
        existing = d['approval_request_id'] if d['approval_status'] == 'RETURNED' else None
        rid = workflow.submit(conn, request, user, 'DOCUMENT', 'documents', document_id, note=d['document_no'], existing_request_id=existing)
        conn.execute("UPDATE documents SET status = 'PENDING', approval_request_id = %s WHERE document_id = %s", (rid, document_id))
        audit(conn, request, user, 'SUBMIT', 'documents', d['document_no'], old={'status': d['status']}, new={'status': 'PENDING'})
    return _doc(conn, document_id, settings)


@router.post('/documents/{document_id}/archive', summary='จัดเก็บเอกสารที่อนุมัติแล้ว (APPROVED -> ARCHIVED)')
def archive_doc(document_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
                user: CurrentUser = Depends(require_access('document:approve', employee_only=True))):
    with map_db_errors(), conn.transaction():
        d = _lock_doc(conn, document_id)
        if d['status'] != 'APPROVED':
            raise HTTPException(409, 'จัดเก็บได้เฉพาะเอกสารที่อนุมัติแล้ว')
        conn.execute("UPDATE documents SET status = 'ARCHIVED' WHERE document_id = %s", (document_id,))
        audit(conn, request, user, 'ARCHIVE', 'documents', d['document_no'], old={'status': 'APPROVED'}, new={'status': 'ARCHIVED'})
    return _doc(conn, document_id, settings)
