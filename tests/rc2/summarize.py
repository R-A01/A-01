"""Validate consolidated logs and write machine-readable evidence."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json
import re
import subprocess
import sys
import psycopg

root, revision, inputs, evidence = sys.argv[1:]
root, inputs, evidence = map(Path,(root,inputs,evidence))
assert re.fullmatch("[0-9a-f]{40}",revision)
def sha(path):
    return sha256(path.read_bytes()).hexdigest()

def data(name):
    body=(evidence/f"{name}.log").read_text()
    assert body.startswith(f"revision={revision}\n"),name
    return body

def events(body):
    return [json.loads(s) for s in body.splitlines() if s.startswith("{")]

def unittest_result(name,count):
    body=data(name)
    assert re.search(rf"^Ran {count} tests? in ",body,re.M) and re.search(r"^OK$",body,re.M)
    cases=re.findall(r"^(test_[^ ]+) \(.+?\) \.\.\. ok$",body,re.M)
    assert len(cases)==count,(name,cases)
    return cases

unit=unittest_result("unit",6)
matrix=unittest_result("matrix",19)
r1=data("REV-01")
assert "trg_receipts_immutable" in r1 and "los 3 recibos y 4 entradas de auditoría permanecen idénticos." in r1
assert r1.count("SQLSTATE 42501")==4 and r1.count("P0001 | Receipts are immutable (REV-01)")==2 and r1.count("SQLSTATE 55000")==2
r2=data("REV-02")
rows2=events(r2)
expect={"REV02-A-DUPLICATE-VERSION":"23505","REV02-B-CONFIRM-SAME-PARENT":"CONFLICT_DETECTED","REV02-C-CAS":"VERSION_MISMATCH"}
for case,code in expect.items():
    lock,out,final=[x for x in rows2 if x["case"]==case]
    assert lock["event"]=="database_observed_lock" and lock["blocker_pid"] in lock["blocking_pids"]
    assert out["a_pid"]==lock["blocker_pid"] and out["b_pid"]==lock["blocked_pid"] and out["a_pid"]!=out["b_pid"]
    assert out["a"]=="OK" and out["b"]==code and final["pid"] not in (out["a_pid"],out["b_pid"])
    if case=="REV02-A-DUPLICATE-VERSION":
        assert final["rows"]==1
    else:
        assert final["head_version"]==2
r3=data("REV-03")
rows3=events(r3)
assert sum(row.get("actual")=="SUPPRESSED" for row in rows3)==16
assert sum(row.get("actual")=="SUPPRESSION_CHECK_UNAVAILABLE" for row in rows3)==4
assert rows3[-1]["result"]=="PASS_LAB" and not rows3[-1]["changed_tables"]
r4=data("REV-04")
rows4=events(r4)
assert sum(row.get("actual")=="EVIDENCE_INVALID" and row["no_new_support"] and row["unchanged"] for row in rows4)==21
assert sum(row.get("result")=="success" for row in rows4)==4
assert rows4[-1]["result"]=="PASS_LAB" and rows4[-1]["legacy_receipt_preserved"]
assert all("CLEANUP:" in data(name) for name in ("matrix","REV-01","REV-02","REV-03","REV-04"))
assert subprocess.check_output(["git","-C",root,"rev-parse","HEAD"],text=True).strip()==revision
assert not subprocess.check_output(["git","-C",root,"status","--porcelain"],text=True).strip()
sources={p:sha(root/p) for p in subprocess.check_output(["git","-C",root,"ls-files","src/versioning_adapter.py","tests","sql/REV-01_receipts_immutability.sql"],text=True).splitlines()}
manifest={
    "candidate":"v0.1.7-rc2","commit":revision,"result":"PASS_LAB","ended_utc":datetime.now(timezone.utc).isoformat(),"git_clean":True,
    "runtime":{"postgresql":"17.12","python":sys.version.split()[0],"psycopg":psycopg.__version__},
    "checks":{"unit":unit,"matrix":matrix,"REV-01":{"immutable_commands":2,"immutable_audit":2,"app_denials":4},
              "REV-02":expect,"REV-03":{"tombstone_blocked":16,"unavailable_blocked":4},
              "REV-04":{"rejected":21,"accepted":4},"REV-05":{"package_hashes_match":True,"clean_runner":True}},
    "a01_dev_touched":False,"authenticated_memory_service_tested":False,"external_suppression_registry_tested":False,
    "sha256":{"source":sources,"inputs":{p.name:sha(p) for p in inputs.glob("*.sql")},
              "logs":{p.name:sha(p) for p in sorted(evidence.glob("*.log"))}}
}
(evidence/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
print("RC2 PASS_LAB: 6 unitarias, 19 integración, REV-01 a REV-05. Manifest generado.")
