# =====================================================================
# RMUTP ENGINEERING | tests/db/run_db_tests.ps1 | ทดสอบ Schema v0.4 บน PostgreSQL 17 จริง
# ครอบคลุม Change Log ส่วนที่ 5 ข้อ 1-15 (ข้อ 16 Mermaid ตรวจด้วยการเรนเดอร์ ไม่ใช่สคริปต์นี้)
#
# วิธีรัน (จากโฟลเดอร์รากของโปรเจกต์ ต้องมี .env):
#   powershell -ExecutionPolicy Bypass -File tests/db/run_db_tests.ps1
#
# ความปลอดภัย:
#   * อ่านค่าเชื่อมต่อจาก .env และส่งรหัสผ่านผ่าน PGPASSWORD ใน process นี้เท่านั้น ไม่พิมพ์ออกจอ
#   * รันเฉพาะฐาน DB_NAME_TEST และหยุดทันทีถ้าฐานนั้นมีข้อมูลแล้ว (กันรันบนฐาน demo)
#   * ชุดหลักรันใน transaction เดียวแล้ว ROLLBACK
#   * ข้อ 3 และ 8 ใช้ schema ชั่วคราว (t_r1check, t_r1neg, t_conc) ในฐาน test แล้ว DROP ทิ้งตอนจบ
#   * ข้อ 1 และ 2 รัน create_databases.sql / schema.sql ซ้ำเพื่อยืนยันว่า "ล้มเหลวโดยไม่แตะของเดิม"
# exit code: 0 = ผ่านทุกข้อ, 1 = มีข้อไม่ผ่าน, 2 = ตั้งค่าไม่ครบหรือไม่ปลอดภัยที่จะรัน
# =====================================================================
# Windows PowerShell 5.1: stderr ของ psql (NOTICE/ERROR) จะกลายเป็น ErrorRecord จึงห้ามใช้ 'Stop'
# ไฟล์นี้ต้องบันทึกเป็น UTF-8 แบบมี BOM เพื่อให้ PowerShell 5.1 อ่านข้อความไทยถูก
$ErrorActionPreference = 'Continue'
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $Root
$PSQL = 'C:\Program Files\PostgreSQL\17\bin\psql.exe'
if (-not (Test-Path $PSQL)) { $PSQL = 'psql' }

# ---------- โหลด .env ----------
if (-not (Test-Path '.env')) { Write-Host 'ไม่พบ .env ที่โฟลเดอร์รากของโปรเจกต์'; exit 2 }
$kv = @{}
Get-Content '.env' | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=' } | ForEach-Object {
  $k, $v = $_ -split '=', 2; $kv[$k.Trim()] = $v.Trim().Trim('"').Trim("'")
}
foreach ($k in 'DB_HOST', 'DB_PORT', 'DB_USER', 'DB_PASSWORD', 'DB_ADMIN_DB', 'DB_NAME_TEST') {
  if (-not $kv[$k]) { Write-Host "ค่า $k ใน .env ว่างหรือไม่มี"; exit 2 }
}
$env:PGHOST = $kv['DB_HOST']; $env:PGPORT = $kv['DB_PORT']; $env:PGUSER = $kv['DB_USER']; $env:PGPASSWORD = $kv['DB_PASSWORD']
$env:PGCLIENTENCODING = 'UTF8'; $env:PGAPPNAME = 'rmutp_db_tests'; $env:PGOPTIONS = $null
$DB = $kv['DB_NAME_TEST']; $ADMIN = $kv['DB_ADMIN_DB']
$Tmp = Join-Path ([IO.Path]::GetTempPath()) ('rmutp_dbtest_' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $Tmp | Out-Null
$Utf8 = [Text.UTF8Encoding]::new($false)
$Results = New-Object System.Collections.Generic.List[object]
function Add-Result($no, $name, $ok, $detail) { $Results.Add([pscustomobject]@{ No = $no; Result = $(if ($ok) { 'PASS' } else { 'FAIL' }); Name = $name; Detail = $detail }) }
function Invoke-Psql { param([string[]]$PsqlArgs) $out = & $PSQL @PsqlArgs 2>&1 | ForEach-Object { "$_" }; return , @($LASTEXITCODE, $out) }
function Get-Scalar($db, $sql) { $r = Invoke-Psql @('-d', $db, '-X', '-A', '-t', '-c', $sql); return ($r[1] | Select-Object -First 1) }

$CountSql = "SELECT (SELECT count(*) FROM pg_tables WHERE schemaname='public') || '/' || (SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid WHERE c.relnamespace='public'::regnamespace AND NOT t.tgisinternal) || '/' || (SELECT count(*) FROM pg_proc WHERE pronamespace='public'::regnamespace AND proname LIKE 'fn\_%');"

# ---------- ตรวจความปลอดภัยก่อนรัน ----------
$exists = Get-Scalar $ADMIN "SELECT count(*) FROM pg_database WHERE datname = '$DB';"
if ($exists -ne '1') { Write-Host "ไม่พบฐาน $DB (สร้างด้วย scripts/create_databases.sql และ sql/schema.sql ก่อน)"; exit 2 }
$rows = Get-Scalar $DB "SELECT (SELECT count(*) FROM employees) + (SELECT count(*) FROM users) + (SELECT count(*) FROM projects);"
if ($rows -ne '0') { Write-Host "ฐาน $DB มีข้อมูลอยู่แล้ว ($rows แถว) จึงไม่รันทดสอบ เพราะชุดทดสอบต้องการฐานที่มีแต่ schema"; exit 2 }
$before = Get-Scalar $DB $CountSql
Write-Host "ฐานทดสอบ: $DB | ตาราง/trigger/function ก่อนรัน = $before"

try {
  # ---------- ข้อ 1: create_databases.sql รันซ้ำต้องล้มเหลว ----------
  $r = Invoke-Psql @('-d', $ADMIN, '-X', '-v', 'ON_ERROR_STOP=1', '-f', 'scripts/create_databases.sql')
  $err = ($r[1] | Where-Object { $_ -match 'ERROR' }) -join ' '
  $enc = Get-Scalar $ADMIN "SELECT pg_encoding_to_char(encoding) FROM pg_database WHERE datname = '$DB';"
  $tz = Get-Scalar $ADMIN "SELECT array_to_string(s.setconfig, ',') FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase WHERE d.datname = '$DB';"
  Add-Result 'T01' 'create_databases.sql รันซ้ำล้มเหลว (already exists) และฐานเป็น UTF8 + TimeZone=Asia/Bangkok' ($r[0] -ne 0 -and $err -match 'already exists' -and $enc -eq 'UTF8' -and $tz -match 'TimeZone=Asia/Bangkok') "exit=$($r[0]) | $err | encoding=$enc | $tz"

  # ---------- ข้อ 2: schema.sql รันซ้ำต้องล้มเหลวและ ROLLBACK ----------
  $r = Invoke-Psql @('-d', $DB, '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', 'sql/schema.sql')
  $err = ($r[1] | Where-Object { $_ -match 'ERROR' }) -join ' '
  $after = Get-Scalar $DB $CountSql
  Add-Result 'T02' 'schema.sql รันซ้ำล้มเหลวและจำนวนวัตถุไม่เปลี่ยน' ($r[0] -ne 0 -and $after -eq $before) "exit=$($r[0]) | $err | before=$before after=$after"

  # ---------- ข้อ 3: encoding (client WIN874) + ข้อ 4 pg_trgm ----------
  $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-c', 'CREATE SCHEMA t_r1check; CREATE SCHEMA t_r1neg;')
  $lines = [IO.File]::ReadAllLines((Resolve-Path 'sql/schema.sql'), $Utf8)
  [IO.File]::WriteAllLines("$Tmp\schema_noset.sql", $lines[1..($lines.Count - 1)], $Utf8)
  $env:PGCLIENTENCODING = 'WIN874'
  $env:PGOPTIONS = '-c search_path=t_r1check,public'; $pos = Invoke-Psql @('-d', $DB, '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', 'sql/schema.sql')
  $env:PGOPTIONS = '-c search_path=t_r1neg,public'; $neg = Invoke-Psql @('-d', $DB, '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', "$Tmp\schema_noset.sql")
  $env:PGOPTIONS = $null; $env:PGCLIENTENCODING = 'UTF8'
  $cmp = Get-Scalar $DB @"
SELECT (SELECT bool_and(a.prosrc = b.prosrc) FROM pg_proc a JOIN pg_proc b ON b.proname = a.proname AND b.pronamespace = 'public'::regnamespace WHERE a.pronamespace = 't_r1check'::regnamespace)
   AND (SELECT bool_and(a.column_default IS NOT DISTINCT FROM b.column_default) FROM information_schema.columns a JOIN information_schema.columns b ON b.table_schema = 'public' AND b.table_name = a.table_name AND b.column_name = a.column_name WHERE a.table_schema = 't_r1check')
   AND (SELECT column_default = '''' || U&'\0E07\0E32\0E19' || '''::character varying' FROM information_schema.columns WHERE table_schema = 't_r1check' AND table_name = 'services_catalog' AND column_name = 'unit_name');
"@
  $negErr = ($neg[1] | Where-Object { $_ -match 'ERROR' }) -join ' '
  Add-Result 'T03' 'client WIN874 + บรรทัด SET client_encoding: รันผ่านและข้อความไทยตรงกับฐาน UTF8' ($pos[0] -eq 0 -and $cmp -eq 't') "exit=$($pos[0]) compare=$cmp"
  Add-Result 'T03' 'ชุดควบคุม: ตัดบรรทัด SET ออกแล้วต้องล้มเหลวด้วย encoding error' ($neg[0] -ne 0 -and $negErr -match 'WIN874') "exit=$($neg[0]) | $negErr"
  $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-c', 'DROP SCHEMA t_r1check CASCADE; DROP SCHEMA t_r1neg CASCADE;')
  $ext = Get-Scalar $DB "SELECT e.extname || ' ' || e.extversion || ' owner_superuser=' || r.rolsuper FROM pg_extension e JOIN pg_roles r ON r.oid = e.extowner WHERE e.extname = 'pg_trgm';"
  Add-Result 'T04' 'pg_trgm ถูกสร้างแล้ว (หมายเหตุ: ทดสอบด้วยผู้ใช้ปัจจุบันเท่านั้น)' ($ext -match '^pg_trgm') $ext

  # ---------- ข้อ 5-7, 9-15: ชุดหลัก (transaction + ROLLBACK) ----------
  $r = Invoke-Psql @('-d', $DB, '-X', '-q', '-A', '-F', '|', '-f', 'tests/db/test_schema_v04.sql')
  $caseRows = $r[1] | Where-Object { $_ -match '^T\d\d\|(PASS|FAIL)\|' }
  foreach ($line in $caseRows) { $p = $line -split '\|', 4; Add-Result $p[0] $p[2] ($p[1] -eq 'PASS') $p[3] }
  if ($r[0] -ne 0 -or -not $caseRows) { Add-Result 'MAIN' 'ชุดหลักรันจบโดยไม่มี error ของสคริปต์' $false (($r[1] | Where-Object { $_ -match 'ERROR' }) -join ' ') }

  # ---------- ข้อ 8: ทำงานพร้อมกัน 2 session ----------
  $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-c', 'CREATE SCHEMA t_conc;')
  $env:PGOPTIONS = '-c search_path=t_conc,public'
  $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-f', 'sql/schema.sql')
  $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-c', @"
INSERT INTO positions (position_id, position_name) VALUES (1, 'Dev');
INSERT INTO departments (dept_id, dept_code, dept_name) VALUES (1, 'IT', 'IT');
INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date) VALUES ('E001', 'A', 1, 1, '2024-01-01');
INSERT INTO accounts (account_id, account_code, account_name, account_type) VALUES (1, '1000', 'Cash', 'ASSET'), (2, '4000', 'Rev', 'REVENUE');
INSERT INTO fiscal_years (year_no, start_date, end_date, is_current) VALUES (2026, '2026-01-01', '2026-12-31', true);
INSERT INTO journal_entries (journal_entry_id, entry_no, entry_date, description) VALUES (1, 'C-1', '2026-06-01', 'a'), (2, 'C-2', '2026-06-01', 'b');
INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (1,1,100,0),(1,2,0,100),(2,1,100,0),(2,2,0,100);
INSERT INTO payroll_runs (payroll_run_id, period_year, period_month) VALUES (1, 2026, 6);
"@)
  $cases = @(
    @{ No = 'T08'; Name = 'POST (BG) ก่อน แล้วเพิ่ม journal_line (FG): FG ต้องรอแล้วถูกปฏิเสธ'; Bg = "UPDATE journal_entries SET status='POSTED' WHERE journal_entry_id=1;"; Fg = 'INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (1, 1, 50, 0);'; Expect = 'POSTED' },
    @{ No = 'T08'; Name = 'เพิ่ม line ไม่สมดุล (BG) ก่อน แล้ว POST (FG): FG ต้องรอแล้วเห็นว่าไม่สมดุล'; Bg = 'INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (2, 1, 50, 0);'; Fg = "UPDATE journal_entries SET status='POSTED' WHERE journal_entry_id=2;"; Expect = '150' },
    @{ No = 'T08'; Name = 'อนุมัติรอบเงินเดือน (BG) ก่อน แล้วเพิ่ม payslip (FG): FG ต้องรอแล้วถูกปฏิเสธ'; Bg = "UPDATE payroll_runs SET status='APPROVED' WHERE payroll_run_id=1;"; Fg = "INSERT INTO payslips (payroll_run_id, emp_id, base_salary, gross_pay, net_pay) VALUES (1, 'E001', 100, 100, 100);"; Expect = 'payslips' }
  )
  foreach ($c in $cases) {
    [IO.File]::WriteAllText("$Tmp\bg.sql", "SET client_encoding='UTF8';`nBEGIN;`n$($c.Bg)`nSELECT pg_sleep(4);`nCOMMIT;`n", $Utf8)
    [IO.File]::WriteAllText("$Tmp\fg.sql", "SET client_encoding='UTF8';`n$($c.Fg)`n", $Utf8)
    $bg = Start-Process -FilePath $PSQL -ArgumentList @('-d', $DB, '-X', '-q', '-f', "$Tmp\bg.sql") -NoNewWindow -PassThru -RedirectStandardOutput "$Tmp\bg.out" -RedirectStandardError "$Tmp\bg.err"
    Start-Sleep -Seconds 1
    $sw = [Diagnostics.Stopwatch]::StartNew(); $fg = Invoke-Psql @('-d', $DB, '-X', '-q', '-f', "$Tmp\fg.sql"); $sw.Stop(); $bg.WaitForExit()
    $fgErr = ($fg[1] | Where-Object { $_ -match 'ERROR' }) -join ' '
    $waited = $sw.Elapsed.TotalSeconds -ge 2.5
    Add-Result $c.No $c.Name ($waited -and $fgErr -match $c.Expect) ("FG waited {0:N1}s | {1}" -f $sw.Elapsed.TotalSeconds, $fgErr)
  }
  $env:PGOPTIONS = $null
  $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-c', 'DROP SCHEMA t_conc CASCADE;')
}
finally {
  $env:PGOPTIONS = $null; $env:PGCLIENTENCODING = 'UTF8'
  foreach ($s in 't_r1check', 't_r1neg', 't_conc') { $null = Invoke-Psql @('-d', $DB, '-X', '-q', '-c', "DROP SCHEMA IF EXISTS $s CASCADE;") }
  Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}

# ---------- สถานะหลังทดสอบ ----------
$schemas = Get-Scalar $DB "SELECT string_agg(nspname, ',') FROM pg_namespace WHERE nspname NOT LIKE 'pg\_%' AND nspname <> 'information_schema';"
$rowsAfter = Get-Scalar $DB "SELECT (SELECT count(*) FROM employees) + (SELECT count(*) FROM users) + (SELECT count(*) FROM projects);"
Add-Result 'END' 'หลังทดสอบ: ฐาน test มีแต่ schema public และไม่มีข้อมูลค้าง' ($schemas -eq 'public' -and $rowsAfter -eq '0') "schemas=$schemas rows=$rowsAfter"

$Results | Format-Table -AutoSize -Wrap No, Result, Name, Detail | Out-String -Width 220 | Write-Host
$fail = @($Results | Where-Object Result -eq 'FAIL').Count
$byNo = $Results | Group-Object No | ForEach-Object { '{0}: {1}/{2}' -f $_.Name, @($_.Group | Where-Object Result -eq 'PASS').Count, $_.Count }
Write-Host ('สรุปรายข้อ: ' + ($byNo -join ', '))
Write-Host ("รวม PASS {0} / FAIL {1} / ทั้งหมด {2}" -f ($Results.Count - $fail), $fail, $Results.Count)
if ($fail -gt 0) { exit 1 } else { exit 0 }
