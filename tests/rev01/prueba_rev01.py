"""REV-01 acceptance. Fixed loopback DB created by ejecutar_rev01.sh only."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import os
from uuid import UUID
import sys

import psycopg

assert psycopg.__version__ == "3.2.13", "Expected Psycopg 3.2.13"
from evidence_fixture import confirmation_for,resolution_for
from versioning_adapter import VersioningAdapter, VersioningError

port = int(sys.argv[1])
assert 1024 < port <= 65535
options = dict(host="127.0.0.1",hostaddr="127.0.0.1",port=port,sslmode="disable",connect_timeout=5,autocommit=True)
lab_db = "a01_f024_disposable"
root = Path(os.environ["REV01_ROOT"])
ddl = Path(os.environ["REV01_SCHEMA"])
fixture = Path(os.environ["REV01_FIXTURE"])
trigger_sql = root / "sql/REV-01_receipts_immutability.sql"
git_file = Path(os.environ["REV01_ORIGINAL"])
source = root / "src/versioning_adapter.py"
for path, expected in ((ddl, "309fcd9cb14a7f61f770f6016a0b5e5432e0dd060350732e0c3390dc436541c5"), (fixture, "624cc755e2637822aa965b47b0168beeb7aab8926b1feae90e5d2699237be4f2")):
    actual = sha256(path.read_bytes()).hexdigest()
    assert actual == expected, f"Unexpected SHA-256 for {path.name}"
    print(f"Input privado: {path.name} | SHA-256 {actual}")
expected_git = {trigger_sql:"955d63cdad9f201f3078d420f4a515959fbdfd58",
                git_file:"599d45eb8262126146a91c21774e2e8812523174"}
from hashlib import sha1
for path,expected in expected_git.items():
    raw=path.read_bytes()
    assert sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest() == expected
    print(f"GitHub blob: {path.name} {expected}; SHA-256 {sha256(raw).hexdigest()}")
assert sha256(source.read_bytes()).hexdigest()=="7509d2f89188cf3cd33736bc890faec28dffb4a4cc95cf6dd79378f8b7f874cf"
print("REV-01 |",datetime.now(timezone.utc).isoformat(),"| loopback exclusivo; datos sintéticos")
print("Adaptador v0.1.7-rc2. Migración REV-01 aplicada en la réplica desechable.")
print("El archivo GitHub de ejecución solo lista el trigger. Esta prueba añade comprobaciones verificables.")
print("Psycopg:",psycopg.__version__,"| esquema semilla SHA-256:",sha256(ddl.read_bytes()).hexdigest())

with psycopg.connect(dbname="postgres", **options) as db:
    assert db.execute("SELECT inet_server_addr()::text").fetchone()==("127.0.0.1/32",)
    db.execute("CREATE DATABASE a01_f024_disposable")

with psycopg.connect(dbname=lab_db, **options) as db:
    assert db.info.server_version==170012, db.info.server_version
    print("PostgreSQL:",db.execute("SHOW server_version").fetchone()[0])
    db.execute(ddl.read_text()); db.execute(fixture.read_text())
    db.execute(trigger_sql.read_text())
    confirmed=db.execute("""SELECT tgname,tgrelid::regclass::text,tgenabled
        FROM pg_trigger WHERE tgrelid='a01_memory.command_receipts'::regclass
        AND tgname='trg_receipts_immutable' AND NOT tgisinternal""").fetchall()
    assert confirmed==[("trg_receipts_immutable","a01_memory.command_receipts","O")], confirmed
    print("CATÁLOGO:",confirmed[0])
    # ONLY the disposable lab: give a separate non-owner role DML so the trigger
    # fires instead of the grants rejecting the normal app role first.
    db.execute("""CREATE ROLE a01_rev01_trigger_probe LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS
        NOCREATEROLE NOCREATEDB NOREPLICATION CONNECTION LIMIT 1;
        GRANT USAGE ON SCHEMA a01_memory TO a01_rev01_trigger_probe;
        GRANT SELECT, DELETE ON a01_memory.command_receipts,a01_memory.audit_events TO a01_rev01_trigger_probe;
        GRANT UPDATE (result) ON a01_memory.command_receipts TO a01_rev01_trigger_probe;
        GRANT UPDATE (detail) ON a01_memory.audit_events TO a01_rev01_trigger_probe;
        CREATE POLICY rev01_trigger_probe ON a01_memory.command_receipts TO a01_rev01_trigger_probe
        USING (project_id='fixture-a' AND project_id=current_setting('a01.project_id',true))
        WITH CHECK (project_id='fixture-a' AND project_id=current_setting('a01.project_id',true));
        CREATE POLICY rev01_trigger_probe ON a01_memory.audit_events TO a01_rev01_trigger_probe
        USING (project_id='fixture-a' AND project_id=current_setting('a01.project_id',true))
        WITH CHECK (project_id='fixture-a' AND project_id=current_setting('a01.project_id',true));""")

@contextmanager
def session(role):
    with psycopg.connect(dbname=lab_db,user=role,**options) as db, db.transaction():
        db.execute("SELECT set_config('a01.project_id','fixture-a',true)")
        db.execute("SET LOCAL statement_timeout='5s'")
        info=db.execute("""SELECT current_user,session_user,pg_backend_pid(),rolsuper,rolbypassrls,
            row_security_active('a01_memory.command_receipts'),
            row_security_active('a01_memory.audit_events')
            FROM pg_roles WHERE rolname=current_user""").fetchone()
        assert info[:2]==(role,role) and info[3:]==(False,False,True,True),info
        yield db,info[2]

def snapshot(db):
    commands=db.execute("""SELECT request_id, result, version, fingerprint FROM a01_memory.command_receipts
        WHERE actor_id='rev01-lab' AND project_id='fixture-a' ORDER BY request_id""").fetchall()
    audits=db.execute("""SELECT id, detail FROM a01_memory.audit_events
        WHERE actor_id='rev01-lab' AND project_id='fixture-a' ORDER BY id""").fetchall()
    return commands,audits

def compare_failure(db,label,sql,want_state,want_message=None):
    try:
        with db.transaction():
            db.execute(sql)
    except psycopg.Error as exc:
        actual=(exc.sqlstate,exc.diag.message_primary)
        assert actual[0]==want_state and (want_message is None or actual[1]==want_message),actual
        print(f"{label}: SQLSTATE {actual[0]} | {actual[1]}")
    else:
        raise AssertionError(f"Mutation unexpectedly succeeded: {label}")

restrict=" WHERE project_id='fixture-a' AND actor_id='rev01-lab'"
queries={
    "command_receipts UPDATE":"UPDATE a01_memory.command_receipts SET result=result+1"+restrict,
    "command_receipts DELETE":"DELETE FROM a01_memory.command_receipts"+restrict,
    "audit_events UPDATE":"UPDATE a01_memory.audit_events SET detail='modified'"+restrict,
    "audit_events DELETE":"DELETE FROM a01_memory.audit_events"+restrict,
}
app="a01_fixture_service"
with session(app) as (db,pid):
    adapter=VersioningAdapter(db,"rev01-lab","fixture-a",suppression_gate=lambda p,l: p=="fixture-a")
    obj=UUID(int=2)
    proposal=adapter.propose_version(obj,{"synthetic":True},1,{},"proposal")
    confirm=adapter.confirm_version(proposal["proposal_id"],confirmation_for(db,adapter,obj,proposal),"confirmation")
    resolved=adapter.resolve_conflict(UUID(int=23),"keep_latest",resolution_for(db,adapter,UUID(int=23)),"resolution")
    try:
        adapter.cas_update(obj,99,{},"rejected")
    except VersioningError as e:
        assert e.code=="VERSION_MISMATCH" and e.receipt_id is not None
        rejected=e.receipt_id
    else:
        raise AssertionError("Expected stale version rejection")
    before=snapshot(db); assert (len(before[0]),len(before[1]))==(3,4)
    expected_ids={proposal["receipt_id"],confirm["receipt_id"],resolved["receipt_id"],str(rejected)}
    assert {json.loads(detail[37:])["receipt_id"] for _,detail in before[1]}==expected_ids
    print(f"Rol de aplicación no propietario PID={pid}, RLS activo; tres éxitos y un rechazo registrados.")
    for label,sql in queries.items():
        compare_failure(db,"Aplicación "+label,sql,"42501")

with session("a01_rev01_trigger_probe") as (db,probe_pid):
    assert db.execute("SELECT count(*) FROM a01_memory.command_receipts"+restrict).fetchone()==(3,)
    assert db.execute("SELECT count(*) FROM a01_memory.audit_events"+restrict).fetchone()==(4,)
    print(f"Rol auxiliar de pruebas PID={probe_pid}, permisos limitados a la réplica desechable.")
    for label,sql in queries.items():
        is_command=label.startswith("command")
        compare_failure(db,"Trigger "+label,sql,"P0001" if is_command else "55000",
                        "Receipts are immutable (REV-01)" if is_command else "immutable record")
    assert snapshot(db)==before

with session(app) as (db,read_pid):
    adapter=VersioningAdapter(db,"rev01-lab","fixture-a",suppression_gate=lambda p,l: p=="fixture-a")
    assert read_pid not in (probe_pid,pid)
    after=snapshot(db)
    assert after==before
    print(f"SELECT final, nueva conexión PID={read_pid}: los 3 recibos y 4 entradas de auditoría permanecen idénticos.")
    for request_id,result,version,fingerprint in after[0]:
        print(f"  recibo SQL: {request_id} | result={result} | version={version} | fingerprint={fingerprint}")
    for rid in sorted(expected_ids):
        found=adapter.get_receipt(rid)
        assert found and str(found.receipt_id)==rid
        if rid==str(rejected):
            assert found.status=="rejected" and found.error_code=="VERSION_MISMATCH"
        else:
            assert found.status=="success"
        print(f"  adaptador: {found.operation} | {found.status} | {found.receipt_id}")

print("REV-01: PASS EN LABORATORIO; no equivale a aprobación de despliegue o ejecución en A01-DEV.")
