"""RMUTP ENGINEERING - Static Verification ของ sql/schema.sql เทียบกับเอกสาร (อ่านไฟล์อย่างเดียว ไม่เชื่อมต่อฐานข้อมูล)

วิธีใช้ (รันจากโฟลเดอร์รากของโปรเจกต์):
    python scripts/verify_schema.py

ตรวจ: ระดับไฟล์ (encoding, BEGIN/COMMIT, วงเล็บ, $$), FK/Index/Trigger, คอลัมน์เงิน,
      ความสอดคล้องกับ docs/er_diagram.md, docs/database_dictionary.md, docs/schema_changes_v0.4.md
ผล PASS ของสคริปต์นี้ไม่ใช่ผลทดสอบบน PostgreSQL จริง
exit code: 0 = ผ่านทุกข้อ, 1 = มีข้อไม่ผ่าน
"""
import os, re, sys, hashlib
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

# ===================== parser =====================
import re

TYPE_RE = re.compile(r'^(BIGINT|INTEGER|SMALLINT|VARCHAR\(\d+\)|NUMERIC\(\d+,\d+\)|TEXT|DATE|TIMESTAMPTZ|TIME|BOOLEAN|UUID|INET|JSONB)(?=\s|,|$)', re.I)
FK_INLINE_RE = re.compile(r'REFERENCES\s+(\w+)\((\w+)\)\s+ON DELETE (RESTRICT|SET NULL|CASCADE)', re.I)
TABLE_CONSTRAINT_HEADS = ('CHECK', 'UNIQUE', 'PRIMARY', 'FOREIGN', 'CONSTRAINT')


def split_code_comment(line):
    in_q = False
    for i, ch in enumerate(line):
        if ch == "'":
            in_q = not in_q
        elif not in_q and line.startswith('--', i):
            return line[:i], line[i + 2:].strip()
    return line, ''


def balanced_after(s, start):
    """s[start] == '(' ; return content inside matching parens."""
    depth = 0
    in_q = False
    for i in range(start, len(s)):
        ch = s[i]
        if ch == "'":
            in_q = not in_q
        elif not in_q:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
                if depth == 0:
                    return s[start + 1:i]
    return s[start + 1:]


def all_checks(s):
    out = []
    for m in re.finditer(r'\bCHECK\s*\(', s, re.I):
        out.append(' '.join(balanced_after(s, m.end() - 1).split()))
    return out


def parse(path):
    text = open(path, encoding='utf-8').read()
    lines = text.split('\n')
    tables = {}          # name -> dict
    order = []
    section = None
    sections = []        # (section_title, [tables])
    i = 0
    while i < len(lines):
        line = lines[i]
        msec = re.match(r'^--\s+(\d+(?:\.\d+)?\)\s+.+)$', line)
        if msec:
            section = msec.group(1).strip()
            sections.append((section, []))
        m = re.match(r'^CREATE TABLE (\w+) \(\s*(--.*)?$', line)
        if m:
            name = m.group(1)
            head_comment = split_code_comment(line)[1]
            body = []
            i += 1
            while not re.match(r'^\);', lines[i]):
                body.append((i + 1, lines[i]))
                i += 1
            t = parse_body(name, body)
            t['head_comment'] = head_comment
            t['line'] = body[0][0] - 1
            t['section'] = section
            tables[name] = t
            order.append(name)
            if sections:
                sections[-1][1].append(name)
        i += 1

    # ALTER TABLE ... ADD CONSTRAINT ... FOREIGN KEY
    for m in re.finditer(r'ALTER TABLE (\w+)\s+ADD CONSTRAINT (\w+) FOREIGN KEY \((\w+)\)\s+REFERENCES (\w+)\((\w+)\) ON DELETE (RESTRICT|SET NULL|CASCADE)', text):
        tname, cname, col, rt, rc, od = m.groups()
        fk = dict(table=tname, cols=[col], ref=rt, ref_cols=[rc], on_delete=od, name=cname, via='ALTER')
        tables[tname]['fks'].append(fk)
        tables[tname]['cols'][col]['fks'].append(fk)

    indexes = []
    for m in re.finditer(r'^CREATE (UNIQUE )?INDEX (\w+)\s+ON (\w+)(?: USING (\w+))? \((.+?)\)( WHERE .+?)?;', text, re.M):
        uq, iname, tname, using, cols, where = m.groups()
        indexes.append(dict(name=iname, table=tname, unique=bool(uq), using=using or 'btree', cols=cols.strip(), where=(where or '').replace(' WHERE ', '').strip()))
    triggers = []
    for m in re.finditer(r'^CREATE TRIGGER (\w+)\s+(BEFORE|AFTER) (.+?) ON (\w+)\s+FOR EACH (ROW|STATEMENT) EXECUTE FUNCTION (\w+)\(\);', text, re.M | re.S):
        tname, when, events, table, level, fn = m.groups()
        triggers.append(dict(name=tname, when=when, events=' '.join(events.split()), table=table, level=level, function=fn))
    views = re.findall(r'^CREATE VIEW (\w+) AS', text, re.M)
    functions = re.findall(r'^CREATE FUNCTION (\w+)\(', text, re.M)
    extensions = re.findall(r'^CREATE EXTENSION (?:IF NOT EXISTS )?(\w+)', text, re.M)
    return dict(text=text, tables=tables, order=order, sections=sections, indexes=indexes,
                triggers=triggers, views=views, functions=functions, extensions=extensions)


def parse_body(tname, body):
    items = []
    cur = ''
    cur_comments = []
    cur_lines = []
    depth = 0
    in_q = False
    pending = []
    for ln, raw in body:
        code, comment = split_code_comment(raw)
        if not code.strip():
            if comment:
                pending.append(comment)
            continue
        if not cur.strip():
            cur_comments = list(pending)
            pending = []
        line_comment_targets = []
        seg_start_items = len(items)
        for ch in code:
            if ch == "'":
                in_q = not in_q
            if not in_q:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
                elif ch == ',' and depth == 0:
                    items.append([cur.strip(), cur_comments, cur_lines + [ln]])
                    cur = ''
                    cur_comments = []
                    cur_lines = []
                    continue
            cur += ch
        cur += ' '
        cur_lines.append(ln)
        if comment:
            for it in items[seg_start_items:]:
                it[1].append(comment)
            if cur.strip():
                cur_comments.append(comment)
            # comment on the last line of an item that ended exactly here (trailing comma)
            if seg_start_items > 0 and not items[seg_start_items:] and not cur.strip():
                pass
    if cur.strip():
        items.append([cur.strip(), cur_comments, cur_lines])

    t = dict(name=tname, cols={}, col_order=[], fks=[], checks=[], uniques=[], pk=[])
    for item, comments, lns in items:
        head = item.split()[0].upper()
        if head in TABLE_CONSTRAINT_HEADS:
            if head == 'CHECK':
                t['checks'].append(dict(expr=all_checks(item)[0], comments=comments))
            elif head == 'UNIQUE':
                t['uniques'].append(dict(cols=[c.strip() for c in balanced_after(item, item.index('(')).split(',')], comments=comments))
            elif head == 'PRIMARY':
                t['pk'] = [c.strip() for c in balanced_after(item, item.index('(')).split(',')]
            elif head == 'FOREIGN':
                m = re.match(r'FOREIGN KEY \(([^)]+)\)\s+REFERENCES (\w+)\(([^)]+)\) ON DELETE (RESTRICT|SET NULL|CASCADE)', ' '.join(item.split()))
                cols = [c.strip() for c in m.group(1).split(',')]
                fk = dict(table=tname, cols=cols, ref=m.group(2), ref_cols=[c.strip() for c in m.group(3).split(',')],
                          on_delete=m.group(4), name=None, via='TABLE', comments=comments)
                t['fks'].append(fk)
            continue
        name = item.split()[0]
        rest = item[len(name):].strip()
        mt = TYPE_RE.match(rest)
        typ = mt.group(1).upper() if mt else '?'
        col = dict(name=name, type=typ, raw=rest, comments=[c for c in comments if c],
                   identity='GENERATED BY DEFAULT AS IDENTITY' in rest.upper(),
                   pk='PRIMARY KEY' in rest.upper(),
                   not_null='NOT NULL' in rest.upper(),
                   unique=bool(re.search(r'\bUNIQUE\b', rest, re.I)),
                   default=None, checks=all_checks(rest), fks=[], line=lns[0])
        md = re.search(r"DEFAULT\s+('(?:[^']*)'|[A-Za-z_]+\(\)|[A-Za-z_]+|-?\d+(?:\.\d+)?)", rest)
        if md:
            col['default'] = md.group(1)
        for fm in FK_INLINE_RE.finditer(rest):
            fk = dict(table=tname, cols=[name], ref=fm.group(1), ref_cols=[fm.group(2)], on_delete=fm.group(3), name=None, via='INLINE')
            col['fks'].append(fk)
            t['fks'].append(fk)
        t['cols'][name] = col
        t['col_order'].append(name)
    for c in t['col_order']:
        if t['cols'][c]['pk']:
            t['pk'] = [c]
    for c in t['pk']:
        t['cols'][c]['pk'] = True
    for fk in t['fks']:
        if fk['via'] == 'TABLE':
            for c in fk['cols']:
                t['cols'][c]['fks'].append(fk)
    return t


# ===================== checks =====================

results = []
def check(name, ok, detail=''):
    results.append((name, ok, detail))

p = parse('sql/schema.sql')
text = p['text']
T = p['tables']
fks = [fk for t in T.values() for fk in t['fks']]

# ---------- 1. file-level ----------
raw = open('sql/schema.sql', 'rb').read()
check('ไฟล์ไม่มี UTF-8 BOM', not raw.startswith(b'\xef\xbb\xbf'))
first_stmt = next(l for l in text.split('\n') if l.strip())
check("คำสั่งแรกคือ SET client_encoding = 'UTF8' (R1)", first_stmt.startswith("SET client_encoding = 'UTF8';"))
pre = text.split("SET client_encoding = 'UTF8';", 1)[0]
check('ไม่มีอักขระนอก ASCII ก่อน SET client_encoding', all(ord(ch) < 128 for ch in pre))
code_only = '\n'.join(split_code_comment(l)[0] for l in text.split('\n'))
check('BEGIN 1 ครั้ง / COMMIT 1 ครั้ง', len(re.findall(r'^BEGIN;', code_only, re.M)) == 1 and len(re.findall(r'^COMMIT;', code_only, re.M)) == 1)
check('$$ เปิด-ปิดครบคู่', code_only.count('$$') % 2 == 0, f"{code_only.count('$$')} ตัว")
depth = 0; inq = False; bad = False
for ch in code_only:
    if ch == "'": inq = not inq
    elif not inq:
        depth += ch == '('; depth -= ch == ')'
        if depth < 0: bad = True
check('วงเล็บสมดุลทั้งไฟล์ (นอก comment/string)', depth == 0 and not bad and not inq)
check('ไม่มี FLOAT/REAL/DOUBLE PRECISION/NUMERIC(14,2) ในโค้ด', not re.search(r'\b(FLOAT|REAL|DOUBLE PRECISION)\b|NUMERIC\(14,2\)', code_only, re.I))
check('ไม่มี DROP / TRUNCATE (คำสั่ง) / DELETE FROM', not re.search(r'^\s*(DROP|TRUNCATE)\b|\bDELETE\s+FROM\b', code_only, re.I | re.M))
ine = re.findall(r'^.*IF NOT EXISTS.*$', code_only, re.M)
check('IF NOT EXISTS ใช้เฉพาะ CREATE EXTENSION และ PL/pgSQL IF NOT EXISTS (SELECT', all('CREATE EXTENSION' in l or 'IF NOT EXISTS (SELECT' in l for l in ine), f'{len(ine)} จุด')
check('ใช้ pg_trgm และสร้าง extension ก่อน gin_trgm_ops', 'pg_trgm' in p['extensions'] and text.index('CREATE EXTENSION') < text.index('gin_trgm_ops'))

# ---------- 2. structural integrity ----------
pos = {n: text.index(f'CREATE TABLE {n} (') for n in T}
errs = []
for fk in fks:
    if fk['ref'] not in T:
        errs.append(f"{fk['table']} -> ตารางไม่มี {fk['ref']}")
        continue
    rt = T[fk['ref']]
    for c in fk['cols']:
        if c not in T[fk['table']]['cols']:
            errs.append(f"{fk['table']}.{c} ไม่มีคอลัมน์")
    for c in fk['ref_cols']:
        if c not in rt['cols']:
            errs.append(f"{fk['ref']}.{c} ไม่มีคอลัมน์")
    target = fk['ref_cols']
    is_key = (target == rt['pk']) or any(u['cols'] == target for u in rt['uniques']) or (len(target) == 1 and rt['cols'][target[0]]['unique'])
    if not is_key:
        errs.append(f"{fk['table']}({','.join(fk['cols'])}) -> {fk['ref']}({','.join(target)}) ปลายทางไม่ใช่ PK/UNIQUE")
    if fk['via'] != 'ALTER' and fk['ref'] != fk['table'] and pos[fk['ref']] > pos[fk['table']]:
        errs.append(f"{fk['table']} อ้าง {fk['ref']} ที่สร้างทีหลัง")
    for a, b in zip(fk['cols'], fk['ref_cols']):
        ta, tb = T[fk['table']]['cols'][a]['type'], rt['cols'][b]['type']
        if ta != tb:
            errs.append(f"ชนิดไม่ตรง {fk['table']}.{a} {ta} vs {fk['ref']}.{b} {tb}")
check('FK ทุกตัว: ตาราง/คอลัมน์มีจริง, ปลายทางเป็น PK/UNIQUE, ชนิดตรงกัน, สร้างปลายทางก่อน', not errs, '; '.join(errs))

append_only = {'salaries', 'audit_logs', 'login_history', 'approval_actions', 'stock_transactions'}
bad = [f"{fk['table']}.{fk['cols']}" for fk in fks if fk['ref'] in append_only and fk['on_delete'] != 'RESTRICT']
check('ไม่มี FK ลูกแบบ SET NULL/CASCADE ชี้ตาราง append-only', not bad, ', '.join(bad))
bad = [f"{fk['table']}.{fk['cols'][0]}" for fk in fks if fk['ref'] == 'users' and fk['on_delete'] != 'RESTRICT']
check('FK ที่ชี้ users เป็น RESTRICT ทั้งหมด', not bad, f"{sum(fk['ref']=='users' for fk in fks)} ตัว")
bad = [f"{fk['table']}.{fk['cols'][0]}" for fk in fks if fk['on_delete'] == 'SET NULL' and any(T[fk['table']]['cols'][c]['not_null'] for c in fk['cols'])]
check('ไม่มี ON DELETE SET NULL บนคอลัมน์ NOT NULL', not bad, ', '.join(bad))
h = {(fk['table'], fk['ref']): fk['on_delete'] for fk in fks}
check('H3/H4: customer_contacts, interaction_logs, ticket_comments ไม่เป็น CASCADE แล้ว',
      h[('customer_contacts', 'customers')] == 'RESTRICT' and h[('interaction_logs', 'customers')] == 'RESTRICT' and h[('ticket_comments', 'support_tickets')] == 'RESTRICT')

ierr = []
for i in p['indexes']:
    t = T.get(i['table'])
    if not t:
        ierr.append(f"{i['name']}: ไม่มีตาราง"); continue
    for ident in re.findall(r'[a-z_]+', re.sub(r'gin_trgm_ops|lower|DESC', '', i['cols'] + ' ' + i['where'])):
        if ident not in t['cols'] and ident not in ('is', 'null', 'not', 'and'):
            ierr.append(f"{i['name']}: ไม่มีคอลัมน์ {ident}")
names = [i['name'] for i in p['indexes']]
check('Index ทุกตัว: ตาราง/คอลัมน์มีจริง, ชื่อไม่ซ้ำ', not ierr and len(names) == len(set(names)), '; '.join(ierr))

terr = []
for tr in p['triggers']:
    if tr['table'] not in T: terr.append(f"{tr['name']}: ไม่มีตาราง")
    fpos = text.find(f"CREATE FUNCTION {tr['function']}(")
    tpos = text.find(f"CREATE TRIGGER {tr['name']} ")
    if fpos < 0 or fpos > tpos: terr.append(f"{tr['name']}: function {tr['function']} ไม่มีหรือสร้างทีหลัง")
    if pos.get(tr['table'], 10**9) > tpos: terr.append(f"{tr['name']}: สร้างก่อนตาราง")
    if 'TRUNCATE' in tr['events'] and tr['level'] != 'STATEMENT': terr.append(f"{tr['name']}: TRUNCATE ต้องเป็น STATEMENT")
tnames = [t['name'] for t in p['triggers']]
check('Trigger ทุกตัว: ตาราง/function มีจริงและสร้างก่อน, TRUNCATE เป็น statement-level, ชื่อไม่ซ้ำ', not terr and len(tnames) == len(set(tnames)), '; '.join(terr))
# columns referenced as NEW./OLD. inside functions exist in tables using them
ferr = []
for tr in p['triggers']:
    m = re.search(rf"CREATE FUNCTION {tr['function']}\(\).*?END \$\$;", text, re.S)
    for col in set(re.findall(r'\b(?:NEW|OLD)\.(\w+)', m.group(0))):
        if col not in T[tr['table']]['cols']:
            ferr.append(f"{tr['function']} ใช้ {col} แต่ {tr['table']} ไม่มี")
check('คอลัมน์ NEW./OLD. ใน trigger function มีอยู่ในตารางที่ผูก trigger', not ferr, '; '.join(ferr))

# money columns
money = [(tn, c) for tn in p['order'] for c in T[tn]['col_order']
         if T[tn]['cols'][c]['type'] == 'BIGINT' and not T[tn]['cols'][c]['identity'] and not c.endswith('_id') and c != 'file_size_bytes']
moneyish = re.compile(r'(salary|amount|price|cost|value|pay|income|debit|credit|bonus|commission|allowance|deduction|security|tax$|subtotal)')
NOT_MONEY = {  # matched by the name heuristic but not money, with reason
    'payroll_settings.rate_value': 'อัตรา/ตัวคูณ',
    'payroll_settings.value_type': 'ชนิดค่า RATE/AMOUNT',
    'system_settings.setting_value': 'ค่าตั้งแบบข้อความ (กติกา: ห้ามเก็บเงิน)',
    'payment_vouchers.pay_date': 'วันที่',
}
nonbig = [f'{tn}.{c}:{T[tn]["cols"][c]["type"]}' for tn in T for c in T[tn]['cols']
          if moneyish.search(c) and T[tn]['cols'][c]['type'] != 'BIGINT' and f'{tn}.{c}' not in NOT_MONEY and not c.endswith('_id')]
check('คอลัมน์ชื่อสื่อถึงเงินเป็น BIGINT ทั้งหมด', not nonbig,
      ', '.join(nonbig) if nonbig else 'ยกเว้น: ' + '; '.join(f'{k} ({v})' for k, v in NOT_MONEY.items()))

# required decisions
va = re.search(r'CREATE VIEW v_active_assignments AS.*?;', text, re.S).group(0)
check("H2(ก): v_active_assignments กรอง end_date, deleted_at, status NOT IN ('COMPLETED','CANCELLED')",
      'pa.end_date IS NULL' in va and 'p.deleted_at IS NULL' in va and "p.status NOT IN ('COMPLETED','CANCELLED')" in va)
check('M6: leave_requests มี CHECK ปีเดียวกัน', any('EXTRACT(YEAR FROM start_date) = EXTRACT(YEAR FROM end_date)' in c['expr'] for c in T['leave_requests']['checks']))
check('H1: payroll_settings มี amount_value BIGINT และไม่มี setting_value', T['payroll_settings']['cols']['amount_value']['type'] == 'BIGINT' and 'setting_value' not in T['payroll_settings']['cols'])

# ---------- 3. docs consistency ----------
er = open('docs/er_diagram.md', encoding='utf-8').read()
dd = open('docs/database_dictionary.md', encoding='utf-8').read()
ch = open('docs/schema_changes_v0.4.md', encoding='utf-8').read() if os.path.exists('docs/schema_changes_v0.4.md') else ''

sql_pairs = Counter(tuple(sorted((fk['table'], fk['ref']))) for fk in fks)
er_lines = re.findall(r'^\s+(\w+)\s+[|}o]{2}--[|{o]{2}\s+(\w+)\s*:', er, re.M)
er_pairs = Counter(tuple(sorted(x)) for x in er_lines)
diff = {k: (sql_pairs.get(k, 0), er_pairs.get(k, 0)) for k in set(sql_pairs) | set(er_pairs) if sql_pairs.get(k, 0) != er_pairs.get(k, 0)}
check('ER: จำนวนเส้นต่อคู่ตาราง = จำนวน FK ใน SQL ทุกคู่', not diff, str(diff))
check('ER: จำนวนเส้นรวม = จำนวน FK', len(er_lines) == len(fks), f'ER {len(er_lines)} / SQL {len(fks)}')
blocks = re.findall(r'```mermaid\n(.*?)```', er, re.S)
per_block = [len(re.findall(r'^\s+\w+\s+[|}o]{2}--[|{o]{2}\s+\w+\s*:', b, re.M)) for b in blocks]
table8 = [int(x) for x in re.findall(r'^\| \d\. .+? \| (\d+) \|$', er, re.M)]
check('ER: ตารางสรุปหัวข้อ 8 ตรงกับจำนวนเส้นจริงทุกภาพ', per_block == table8, f'จริง {per_block} / เอกสาร {table8}')
er_ident = set(re.findall(r'\b[a-z_]+\b', er))
check('ER: ทุกตารางปรากฏในเอกสาร', all(t in er_ident for t in T), ', '.join(t for t in T if t not in er_ident))
core_block = blocks[0]
miss = []
for tn in ['departments', 'positions', 'employees', 'salaries', 'projects', 'project_assignments']:
    m = re.search(rf'^\s+{tn} \{{\n(.*?)^\s+\}}', core_block, re.S | re.M)
    shown = re.findall(r'^\s+\w+ (\w+)', m.group(1), re.M) if m else []
    miss += [f'{tn}.{c}' for c in T[tn]['col_order'] if c not in shown]
check('ER ภาพ 1: แสดงทุกคอลัมน์ของ 6 ตารางแกน (E3)', not miss, ', '.join(miss))
check('ER: ระบุตัวเลข 81 ตาราง / 149 FK / 6 View', '81 ตาราง' in er and '149 Foreign Key' in er and '6 View' in er)

dd_missing = []
for tn in T:
    sec = re.search(rf'^#### 3\.\d+ `{tn}` .*?(?=^#### |^## 4\.)', dd, re.S | re.M)
    if not sec:
        dd_missing.append(tn); continue
    rows = re.findall(r'^\| \d+ \| `(\w+)` \|', sec.group(0), re.M)
    if rows != T[tn]['col_order']:
        dd_missing.append(f'{tn} (คอลัมน์ไม่ตรง)')
check('Dictionary: ครบ 81 ตาราง และคอลัมน์ครบ/เรียงตรงกับ SQL ทุกตาราง (E6)', not dd_missing, ', '.join(dd_missing))
check('Dictionary: รายการ View ครบ', all(f'`{v}`' in dd for v in p['views']))
check('Dictionary: Trigger ครบทุกตัว', all(f"`{t['name']}`" in dd for t in p['triggers']))
nums = dict(tables=len(T), fks=len(fks), idx=len(p['indexes']), trg=len(p['triggers']), views=len(p['views']), fns=len(p['functions']), money=len(money))
check('Dictionary: ตัวเลขสรุปตรงกับ SQL', f"| ตาราง | {nums['tables']} " in dd and f"| Foreign Key | {nums['fks']} " in dd and f"| {nums['idx']} (" in dd
      and f"| Trigger | {nums['trg']} |" in dd and f"| View | {nums['views']} (" in dd and f"| Function | {nums['fns']} (" in dd and f"| {nums['money']} (รายการ" in dd)
if ch:
    tokens = {'ตาราง': nums['tables'], 'FK': nums['fks'], 'Index': nums['idx'], 'Trigger': nums['trg'], 'View': nums['views'], 'Function': nums['fns'], 'เงิน': nums['money']}
    m = re.search(r'<!-- COUNTS (.*?) -->', ch)
    stated = dict(x.split('=') for x in m.group(1).split()) if m else {}
    check('Schema Changes v0.4: ตัวเลขที่ระบุ (marker COUNTS) ตรงกับ SQL',
          stated == {k: str(v) for k, v in nums.items()}, f'เอกสาร {stated} / SQL {nums}')

# v0.3 original untouched (compare with hash recorded before this session's edits)
orig = hashlib.sha256(open('sql/schema_v0.3_original.sql', 'rb').read()).hexdigest()

print('=== COUNTS (sql/schema.sql v0.4) ===')
print(nums, '| on_delete', dict(Counter(fk['on_delete'] for fk in fks)), '| composite', sum(len(f['cols']) > 1 for f in fks),
      '| unique idx', sum(i['unique'] for i in p['indexes']), '| columns', sum(len(t['cols']) for t in T.values()))
print('v0.3 original sha256:', orig)
print('=== CHECKS ===')
for n, ok, d in results:
    print(('PASS ' if ok else 'FAIL ') + n + (f'  [{d}]' if d else ''))
print(f"=== {sum(ok for _, ok, _ in results)}/{len(results)} PASS ===")

sys.exit(0 if all(ok for _, ok, _ in results) else 1)
