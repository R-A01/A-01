"""REV-04 acceptance of evidentiary claims, on disposable PostgreSQL only."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime,timezone
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import UUID
import json
import os
import sys

import psycopg
from evidence_fixture import confirmation_for,resolution_for,seal
from versioning_adapter import VersioningAdapter, VersioningError, __file__ as adapter_file

source_dir=Path(os.environ["REV04_INPUTS"])
expected_inputs={
    "source-ddl.sql":"309fcd9cb14a7f61f770f6016a0b5e5432e0dd060350732e0c3390dc436541c5",
    "fixture.sql":"624cc755e2637822aa965b47b0168beeb7aab8926b1feae90e5d2699237be4f2",
    "REV-01_receipts_immutability.sql":"ee7f8e8b48b99640a4d972cb9834f48abfa6f4bb1a483c4763bdd50ca668fc8d",
}
for name,expected in expected_inputs.items():
    assert sha256((source_dir/name).read_bytes()).hexdigest()==expected,name
legacy_path=Path(os.environ["REV04_LEGACY_SOURCE"])
assert sha256(legacy_path.read_bytes()).hexdigest()=="ef2341709277526a217cdd28c5ac3d9399673e707dc097a1c74ebee6968c96d7"
spec=spec_from_file_location("rev04_legacy_adapter",legacy_path)
legacy=module_from_spec(spec)
sys.modules[spec.name]=legacy
spec.loader.exec_module(legacy)

port=int(sys.argv[1])
assert 1024 < port <= 65535
opts=dict(host="127.0.0.1",hostaddr="127.0.0.1",port=port,sslmode="disable",autocommit=True,connect_timeout=3)
dbname="a01_f024_disposable"
project="fixture-a"
role="a01_fixture_service"
actor="rev04-validator"
assert psycopg.__version__=="3.2.13"
print("REV-04",datetime.now(timezone.utc).isoformat(),"| adaptador SHA-256",sha256(Path(adapter_file).read_bytes()).hexdigest())
with psycopg.connect(dbname="postgres",**opts) as c:
    assert c.execute("SELECT inet_server_addr()::text").fetchone()==("127.0.0.1/32",)
    assert c.info.server_version==170012
    print("PostgreSQL",c.execute("SHOW server_version").fetchone()[0],"| Psycopg",psycopg.__version__,"| local sintético")
    c.execute("CREATE DATABASE a01_f024_disposable")
with psycopg.connect(dbname=dbname,**opts) as c:
    for name in expected_inputs:
        c.execute((source_dir/name).read_text())
    c.execute("""INSERT INTO a01_memory.memory_versions
        (project_id,logical_id,version,base_version,author_id,provider,content,provenance,sensitivity,confidence,confidence_basis,criticality,created_at)
        VALUES ('fixture-a','00000000-0000-0000-0000-000000000018',2,1,'fixture','lab','alt text','lab',0,0,'self_reported',0,now());
        INSERT INTO a01_memory.version_states VALUES ('fixture-a','00000000-0000-0000-0000-000000000018',2,'proposed');
        UPDATE a01_memory.memory_objects SET next_version=3 WHERE project_id='fixture-a' AND logical_id='00000000-0000-0000-0000-000000000018';
        INSERT INTO a01_memory.conflicts VALUES ('fixture-a','00000000-0000-0000-0000-000000000018',1,1,2,NULL,'synthetic');
    """)

@contextmanager
def session():
    with psycopg.connect(dbname=dbname,user=role,**opts) as db,db.transaction():
        db.execute("SELECT set_config('a01.project_id',%s,true)",(project,))
        row=db.execute("""SELECT current_user,rolsuper,rolbypassrls,row_security_active('a01_memory.validations')
                         FROM pg_roles WHERE rolname=current_user""").fetchone()
        assert row==(role,False,False,True)
        cls=legacy.VersioningAdapter if os.environ.get("REV04_BASELINE")=="1" else VersioningAdapter
        yield db,cls(db,actor,project,suppression_gate=lambda p,o:p==project)

def report(**fields):
    print(json.dumps(fields,sort_keys=True))

def snapshot(db,obj):
    key=(project,str(obj))
    head=db.execute("SELECT head_version,next_version FROM a01_memory.memory_objects WHERE project_id=%s AND logical_id=%s",key).fetchone()
    states=db.execute("SELECT version,status FROM a01_memory.version_states WHERE project_id=%s AND logical_id=%s ORDER BY version",key).fetchall()
    votes=db.execute("SELECT version,verdict,evidence FROM a01_memory.validations WHERE project_id=%s AND logical_id=%s ORDER BY version,validator_id",key).fetchall()
    conflicts=db.execute("SELECT conflict_id,resolved_version FROM a01_memory.conflicts WHERE project_id=%s AND logical_id=%s",key).fetchall()
    return head,states,votes,conflicts

def mutate(original,**changes):
    d=deepcopy(original)
    d.update(changes)
    return seal(d)

def wrong_target(source,**changes):
    return mutate(source,target={**source["target"],**changes})

if os.environ.get("REV04_BASELINE")=="1":
    with session() as (db,a):
        obj=UUID(int=2)
        p=a.propose_version(obj,{"synthetic":"critical content"},1,{},"proposal")
        counter=mutate(confirmation_for(db,a,obj,p),verdict="refutes",type="contradiction")
        prior=a.confirm_version(p["proposal_id"],counter,"wrongly-accepted")
        state=snapshot(db,obj)
        assert prior["status"]=="success" and state[0][0]==2 and state[2][0][1]=="supports",state
        report(case="baseline",result="FAIL_LAB",supplied_verdict="refutes",stored_verdict="supports",head=2)
    raise SystemExit(1)

def reject(case,obj,action):
    with session() as (db,a):
        before=snapshot(db,obj)
        try:
            action(a)
        except VersioningError as e:
            assert e.code=="EVIDENCE_INVALID",(case,e.code)
            if e.receipt_id:
                receipt=a.get_receipt(e.receipt_id)
                assert receipt and receipt.status=="rejected" and receipt.error_code=="EVIDENCE_INVALID"
        else:
            raise AssertionError(f"{case}: unexpectedly accepted evidence")
        assert snapshot(db,obj)==before,case
    with session() as (db,_):
        assert snapshot(db,obj)==before,case
        report(case=case,actual="EVIDENCE_INVALID",no_new_support=True,unchanged=True)

obj=UUID(int=2)
with session() as (db,a):
    p=a.propose_version(obj,{"synthetic":"candidate UTF-8 café"},1,{},"proposal")
    good=confirmation_for(db,a,obj,p)
bad=[]
missing={k:v for k,v in good.items() if k!="source"}
bad.extend([
    ("missing-source",seal(missing)),("not-an-object",["invalid"]),
    ("unknown-extra-field",mutate(good,extra="x")),
    ("wrong-actor",mutate(good,source="different-actor")),
    ("non-utc",mutate(good,timestamp_utc="2026-12-19T03:00:00+03:00")),
    ("bad-date",mutate(good,timestamp_utc="2026-02-30T00:00:00Z")),
    ("refutes",mutate(good,verdict="refutes")),
    ("insufficient",mutate(good,verdict="insufficient_evidence")),
    ("needs-changes",mutate(good,verdict="needs_changes")),
    ("wrong-type",mutate(good,type="contradiction")),
    ("wrong-project-rehashed",wrong_target(good,project_id="fixture-b")),
    ("wrong-proposal-rehashed",wrong_target(good,proposal_id=str(UUID(int=99)))),
    ("wrong-version-rehashed",wrong_target(good,version=3)),
    ("wrong-content-rehashed",wrong_target(good,content_hash="sha256:"+"0"*64)),
    ("wrong-base-type",wrong_target(good,base_version=True)),
    ("bad-evidence-hash",{**good,"hash":"sha256:"+"0"*64}),
])
for label,value in bad:
    reject(label,obj,lambda a,l=label,v=value:a.confirm_version(p["proposal_id"],v,l))
with session() as (db,a):
    outcome=a.confirm_version(p["proposal_id"],good,"supports")
    assert a.confirm_version(p["proposal_id"],good,"supports").get("idempotent")
    report(case="accept-confirmation",result=outcome["status"],receipt=outcome["receipt_id"])
with session() as (db,a):
    state=snapshot(db,obj)
    assert state[0][0]==2 and state[2]==[(2,"supports",json.dumps(good,sort_keys=True,ensure_ascii=True,separators=(",",":")))]
    assert a.get_receipt(outcome["receipt_id"]).evidence_hash==good["hash"][7:]

with session() as (db,a):
    other=UUID(int=3)
    p2=a.propose_version(other,{"synthetic":"validation workflow"},1,{},"validation-proposal")
    v=confirmation_for(db,a,other,p2,kind="validation")
    assert a.confirm_version(p2["proposal_id"],v,"validation-ok")["status"]=="success"
    assert snapshot(db,other)[2][0][:2]==(2,"supports")
    report(case="accept-validation",result="success")

conf=UUID(int=23)
with session() as (db,a):
    valid_resolution=resolution_for(db,a,conf)
for label,ev in (
    ("resolution-refutes",mutate(valid_resolution,verdict="refutes")),
    ("resolution-wrong-conflict",wrong_target(valid_resolution,conflict_id=987)),
    ("resolution-wrong-strategy",wrong_target(valid_resolution,strategy="manual")),
):
    reject(label,conf,lambda a,l=label,e=ev:a.resolve_conflict(conf,"keep_latest",e,l))
with session() as (db,a):
    res=a.resolve_conflict(conf,"keep_latest",valid_resolution,"resolve-good")
    assert a.resolve_conflict(conf,"keep_latest",valid_resolution,"resolve-good").get("idempotent")
    assert snapshot(db,conf)[2][0][:2]==(3,"supports") and snapshot(db,conf)[3]==[(1,3)]
    report(case="accept-resolution",result=res["status"])

merge=UUID(int=24)
with session() as (db,a):
    merge_ok=resolution_for(db,a,merge,"merge",{"combined":"accepted"})
reject("merge-tampered-rehashed",merge,lambda a:a.resolve_conflict(merge,"merge",
    mutate(merge_ok,resolution_content={"combined":"changed"}),"merge-altered"))
with session() as (db,a):
    assert a.resolve_conflict(merge,"merge",merge_ok,"merge-good")["status"]=="success"
    assert snapshot(db,merge)[2][0][:2]==(3,"supports")
    report(case="accept-merge",result="success")

old=UUID(int=5)
with session() as (db,a):
    old_adapter=legacy.VersioningAdapter(db,actor,project,suppression_gate=lambda p,o:p==project)
    old_p=old_adapter.propose_version(old,{"synthetic":"legacy"},1,{},"legacy-proposal")
    historical={"synthetic":True}
    historical_result=old_adapter.confirm_version(old_p["proposal_id"],historical,"legacy-confirm")
reject("legacy-success-not-replayed",old,lambda a:a.confirm_version(old_p["proposal_id"],historical,"legacy-confirm"))
with session() as (db,a):
    assert a.get_receipt(historical_result["receipt_id"]).status=="success"

report(result="PASS_LAB",rejected=len(bad)+3+1+1,accepted=4,legacy_receipt_preserved=True)
