"""REV-02 on a disposable loopback-only PostgreSQL instance."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from queue import Queue
from threading import Event
from time import monotonic, sleep
from uuid import UUID
import json
import os
import sys

import psycopg
from evidence_fixture import confirmation_for
from versioning_adapter import VersioningAdapter, VersioningError

port = int(sys.argv[1])
assert 1024 < port <= 65535
opts = dict(host="127.0.0.1", hostaddr="127.0.0.1", port=port, sslmode="disable", autocommit=True, connect_timeout=3)
dbname = "a01_f024_disposable"
app = "a01_fixture_service"
project = "fixture-a"
actor = "rev02-lab"
sources = {
    "inputs/source-ddl.sql":"309fcd9cb14a7f61f770f6016a0b5e5432e0dd060350732e0c3390dc436541c5",
    "inputs/fixture.sql":"624cc755e2637822aa965b47b0168beeb7aab8926b1feae90e5d2699237be4f2",
    "inputs/REV-01_receipts_immutability.sql":"ee7f8e8b48b99640a4d972cb9834f48abfa6f4bb1a483c4763bdd50ca668fc8d",
    "code/versioning_adapter.py":"7509d2f89188cf3cd33736bc890faec28dffb4a4cc95cf6dd79378f8b7f874cf",
}
root = Path(os.environ["A01_RC2_ROOT"])
input_dir = Path(os.environ["A01_RC2_INPUTS"])
def resolve(path):
    return root / "src/versioning_adapter.py" if path.startswith("code/") else input_dir / Path(path).name
for path, digest in sources.items():
    assert sha256(resolve(path).read_bytes()).hexdigest()==digest, path
print("REV-02", datetime.now(timezone.utc).isoformat(), "| datos sintéticos; loopback exclusivo")
print("REV-02 sobre el candidato consolidado v0.1.7-rc2, laboratorio.")
assert psycopg.__version__=="3.2.13"
print("Psycopg",psycopg.__version__)
with psycopg.connect(dbname="postgres", **opts) as c:
    assert c.info.server_version==170012
    print("PostgreSQL",c.execute("SHOW server_version").fetchone()[0])
    c.execute("CREATE DATABASE a01_f024_disposable")
with psycopg.connect(dbname=dbname, **opts) as c:
    for path in sources:
        if path.endswith(".sql"):
            c.execute(resolve(path).read_text())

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

def report(tag,**fields):
    print(json.dumps({"case":tag,**fields},sort_keys=True))

def race(tag, action_a, action_b):
    first_wrote=Event()
    b_pid=Queue(1)
    def worker_b():
        try:
            with session() as (db,a,pid):
                b_pid.put(pid)
                if not first_wrote.wait(5):
                    raise TimeoutError("A did not reach its uncommitted write")
                try:
                    return ("OK",action_b(db,a))
                except VersioningError as e:
                    return (e.code,str(e.receipt_id) if e.receipt_id else None)
        except psycopg.errors.UniqueViolation as e:
            return (e.sqlstate,e.diag.constraint_name)

    with ThreadPoolExecutor(max_workers=1) as pool:
        f=pool.submit(worker_b)
        with session() as (db,a,pa):
            pb=b_pid.get(timeout=5)
            assert pa!=pb
            one=action_a(db,a)
            first_wrote.set()
            deadline=monotonic()+4
            blockers=[]
            while monotonic()<deadline:
                blockers=db.execute("SELECT pg_blocking_pids(%s)",(pb,)).fetchone()[0]
                if pa in blockers:
                    break
                if f.done():
                    raise AssertionError(f"B finished before wait was observed: {f.result()}")
                sleep(.01)
            assert pa in blockers,(pa,pb,blockers)
            report(tag,event="database_observed_lock",blocker_pid=pa,blocked_pid=pb,blocking_pids=blockers)
        two=f.result(timeout=10)
    report(tag,event="outcomes",a_pid=pa,b_pid=pb,a="OK",b=two[0],detail=two[1])
    return one,two

def check_head(tag,obj,head,statuses):
    with session() as (db,a,pid):
        assert a.get_current_version(obj)["version_number"]==head
        observed=db.execute("""SELECT version,status FROM a01_memory.version_states
            WHERE project_id=%s AND logical_id=%s ORDER BY version""",(project,str(obj))).fetchall()
        assert observed==statuses,observed
        confirmed=[v for v,s in observed if s=="confirmed"]
        assert confirmed==[head],confirmed
        actual=db.execute("""SELECT version FROM a01_memory.memory_versions
            WHERE project_id=%s AND logical_id=%s ORDER BY version""",(project,str(obj))).fetchall()
        assert [r[0] for r in actual]==[v for v,_ in statuses],actual
        report(tag,event="fresh_session_state",pid=pid,head_version=head,states=observed)

# Case A: two independent inserts of the exact same (project, logical_id, version).
obj=UUID(int=3)
def duplicate_version(db,_):
    db.execute("""INSERT INTO a01_memory.memory_versions
        (project_id,logical_id,version,base_version,author_id,provider,content,provenance,sensitivity,
        confidence,confidence_basis,criticality,created_at)
        SELECT project_id,logical_id,2,version,%s,'synthetic','synthetic race','lab',0,0,'self_reported',0,now()
        FROM a01_memory.memory_versions WHERE project_id=%s AND logical_id=%s AND version=1""",(actor,project,str(obj)))
    return 2
_, outcome=race("REV02-A-DUPLICATE-VERSION",duplicate_version,duplicate_version)
assert outcome==("23505","memory_versions_pkey"), outcome
with session() as (db,_,pid):
    n=db.execute("""SELECT count(*) FROM a01_memory.memory_versions
        WHERE project_id=%s AND logical_id=%s AND version=2""",(project,str(obj))).fetchone()[0]
    assert n==1
    report("REV02-A-DUPLICATE-VERSION",event="fresh_session_state",pid=pid,version=2,rows=n)

# Case B: two distinct proposals share parent 1; only one may be confirmed.
obj=UUID(int=4)
with session() as (db,a,_):
    p=a.propose_version(obj,{"candidate":"A"},1,{},"proposal-a")
    q=a.propose_version(obj,{"candidate":"B"},1,{},"proposal-b")
    assert (p["proposed_version"],q["proposed_version"])==(2,3)
    confirmations={x["proposal_id"]:confirmation_for(db,a,obj,x) for x in (p,q)}
def confirm(which,key):
    return lambda _,a:a.confirm_version(which["proposal_id"],confirmations[which["proposal_id"]],key)
winner, outcome=race("REV02-B-CONFIRM-SAME-PARENT",confirm(p,"confirm-a"),confirm(q,"confirm-b"))
assert winner["version_number"]==2 and outcome[0]=="CONFLICT_DETECTED", (winner,outcome)
with session() as (db,a,_):
    receipt=a.get_receipt(outcome[1])
    assert receipt and receipt.status=="rejected" and receipt.error_code=="CONFLICT_DETECTED"
    assert db.execute("""SELECT version FROM a01_memory.validations WHERE project_id=%s AND logical_id=%s""",
                      (project,str(obj))).fetchall()==[(2,)]
check_head("REV02-B-CONFIRM-SAME-PARENT",obj,2,[(1,"superseded"),(2,"confirmed"),(3,"proposed")])

# Case C: the same expected head is used by two CAS calls.
obj=UUID(int=5)
def cas(key):
    return lambda _,a:a.cas_update(obj,1,{"candidate":key},key)
winner, outcome=race("REV02-C-CAS",cas("cas-a"),cas("cas-b"))
assert winner["version_after"]==2 and outcome[0]=="VERSION_MISMATCH", (winner,outcome)
with session() as (_,a,_pid):
    receipt=a.get_receipt(outcome[1])
    assert receipt and receipt.status=="rejected" and receipt.error_code=="VERSION_MISMATCH"
check_head("REV02-C-CAS",obj,2,[(1,"superseded"),(2,"confirmed")])
print("REV-02 PASS_LAB | candidato RC2 + migración REV-01; no valida otros escritores SQL para el estado confirmado ni A01-DEV.")
