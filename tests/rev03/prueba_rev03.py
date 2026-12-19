"""REV-03 on a disposable loopback-only PostgreSQL instance."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import UUID
import json
import os
import sys

import psycopg
from evidence_fixture import confirmation_for,resolution_for
from versioning_adapter import VersioningAdapter, VersioningError, __file__ as adapter_file

port = int(sys.argv[1])
assert 1024 < port <= 65535
opts = dict(host="127.0.0.1", hostaddr="127.0.0.1", port=port, sslmode="disable", autocommit=True, connect_timeout=3)
dbname = "a01_f024_disposable"
app = "a01_fixture_service"
project = "fixture-a"
actor = "rev03-lab"
sources = {
    "inputs/source-ddl.sql":"309fcd9cb14a7f61f770f6016a0b5e5432e0dd060350732e0c3390dc436541c5",
    "inputs/fixture.sql":"624cc755e2637822aa965b47b0168beeb7aab8926b1feae90e5d2699237be4f2",
    "inputs/REV-01_receipts_immutability.sql":"ee7f8e8b48b99640a4d972cb9834f48abfa6f4bb1a483c4763bdd50ca668fc8d",
}
source_dir = Path(os.environ['REV03_INPUTS'])
for path, digest in sources.items():
    assert sha256((source_dir / Path(path).name).read_bytes()).hexdigest()==digest, path
print("REV-03", datetime.now(timezone.utc).isoformat(), "| datos sintéticos; loopback exclusivo")
print("Adaptador SHA-256:",sha256(Path(adapter_file).read_bytes()).hexdigest())
assert psycopg.__version__=="3.2.13"
print("Psycopg",psycopg.__version__)
with psycopg.connect(dbname="postgres", **opts) as c:
    assert c.info.server_version==170012
    print("PostgreSQL",c.execute("SHOW server_version").fetchone()[0])
    c.execute("CREATE DATABASE a01_f024_disposable")
with psycopg.connect(dbname=dbname, **opts) as c:
    for path in sources:
        if path.endswith(".sql"):
            c.execute((source_dir / Path(path).name).read_text())

@contextmanager
def session():
    with psycopg.connect(dbname=dbname,user=app,**opts) as db,db.transaction():
        db.execute("SELECT set_config('a01.project_id',%s,true)", (project,))
        db.execute("SET LOCAL lock_timeout='7s'")
        db.execute("SET LOCAL statement_timeout='9s'")
        info=db.execute("""SELECT current_user,session_user,pg_backend_pid(),rolsuper,rolbypassrls,
            row_security_active('a01_memory.memory_objects'),
            row_security_active('a01_memory.memory_versions'),
            row_security_active('a01_memory.version_states')
            FROM pg_roles WHERE rolname=current_user""").fetchone()
        assert info[:2]==(app,app) and info[3:]==(False,False,True,True,True),info
        adapter=VersioningAdapter(db,actor,project,suppression_gate=lambda p,o:p==project)
        yield db,adapter,info[2]

def report(**fields):
    print(json.dumps(fields,sort_keys=True))


ops = ("propose_version","confirm_version","cas_update","resolve_conflict")
proposed_obj, confirmed_obj, cas_obj, conflict_obj = (UUID(int=n) for n in (2,3,4,23))
objects = (proposed_obj,confirmed_obj,cas_obj,conflict_obj)
evidence = {"synthetic": True}

def invoke(a,op,key,change=False):
    ev = {"synthetic":"changed"} if change else evidence
    if op=="propose_version":
        return a.propose_version(proposed_obj,{"candidate": "changed" if change else "A"},1,{},key)
    if op=="confirm_version":
        return a.confirm_version(confirmation_proposal, {} if change else confirmation_evidence,key)
    if op=="cas_update":
        return a.cas_update(cas_obj,1,{"candidate": "changed" if change else "A"},key)
    return a.resolve_conflict(conflict_obj,"keep_latest",ev if change else conflict_evidence,key)

def snapshot(db):
    # Limit every query to the four synthetic objects and the scoped project.
    from psycopg import sql
    out={}
    for table,order in (
        ("memory_objects","logical_id"),("memory_versions","logical_id,version"),
        ("version_states","logical_id,version"),("command_receipts","logical_id,operation,request_id"),
        ("audit_events","id"),("validations","logical_id,version,validator_id"),("conflicts","logical_id,conflict_id"),
        ("tombstones","logical_id"),
    ):
        qry=sql.SQL("SELECT * FROM a01_memory.{} WHERE project_id=%s AND logical_id=ANY(%s) ORDER BY {}").format(
            sql.Identifier(table),sql.SQL(order))
        out[table]=db.execute(qry,(project,[str(x) for x in objects])).fetchall()
    return out

with session() as (db,a,_):
    confirm_seed=a.propose_version(confirmed_obj,{"candidate":"C"},1,{},"setup-confirm")
    confirmation_proposal=confirm_seed["proposal_id"]
    confirmation_evidence=confirmation_for(db,a,confirmed_obj,confirm_seed)
    conflict_evidence=resolution_for(db,a,conflict_obj)
    initial={op:invoke(a,op,"original") for op in ops}

with session() as (db,a,pid):
    for op in ops:
        actual=invoke(a,op,"original")
        assert actual.get("idempotent") and actual["receipt_id"]==initial[op]["receipt_id"]
    scoped_before=snapshot(db)
    assert len(scoped_before["tombstones"])==0
    report(stage="before_tombstone",pid=pid,successful_replays=4,rows={k:len(v) for k,v in scoped_before.items()})

# A missing external reconciliation must not replay successful receipts even without a tombstone.
mismatches=[]
with session() as (db,a,pid):
    a.suppression_gate=None
    for op in ops:
        try:
            returned=invoke(a,op,"original")
        except VersioningError as exc:
            actual=exc.code
        else:
            actual=returned["status"]
        report(stage="external_check_unavailable",operation=op,expected="SUPPRESSION_CHECK_UNAVAILABLE",actual=actual,pid=pid)
        if actual!="SUPPRESSION_CHECK_UNAVAILABLE":
            mismatches.append((op,"external_check_unavailable",actual))
    assert snapshot(db)==scoped_before

with session() as (db,a,pid):
    # Fixture role can add tombstones solely in this disposable environment.
    for o in objects:
        db.execute("INSERT INTO a01_memory.tombstones(project_id,logical_id,deleted_at) VALUES (%s,%s,now())",(project,str(o)))
    secured_before=snapshot(db)
    assert len(secured_before["tombstones"])==4
    assert {k:v for k,v in secured_before.items() if k!="tombstones"} == {k:v for k,v in scoped_before.items() if k!="tombstones"}
    report(stage="tombstones_committed",pid=pid,tombstones=4)

with session() as (db,a,pid):
    for label,key,change,gate in (
        ("historical_same_key","original",False,True),
        ("fresh_key","new-after-tombstone",False,True),
        ("changed_payload_same_key","original",True,True),
        ("historical_key_external_unavailable","original",False,False),
    ):
        a.suppression_gate=(lambda p,o:p==project) if gate else None
        for op in ops:
            try:
                returned=invoke(a,op,key,change)
            except VersioningError as exc:
                actual=exc.code
            else:
                actual=returned["status"]
            report(stage=label,operation=op,expected="SUPPRESSED",actual=actual,pid=pid)
            if actual!="SUPPRESSED":
                mismatches.append((op,label,actual))

with session() as (db,a,pid):
    final=snapshot(db)
    different=[k for k in final if final[k]!=secured_before[k]]
    report(stage="fresh_session_invariants",pid=pid,unchanged=not different,changed_tables=different,rows={k:len(v) for k,v in final.items()})
    if different:
        mismatches.append(("fresh_session_invariants","unchanged",different))

if mismatches:
    report(result="FAIL_LAB",mismatches=mismatches)
    raise SystemExit(1)
report(result="PASS_LAB",suppressed_attempts=16,unavailable_without_tombstone=4,
       freshness="new connection",changed_tables=[])
