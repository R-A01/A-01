"""Independent issuer for synthetic evidence in PostgreSQL acceptance tests."""
import json
from hashlib import sha256

STAMP = "2026-12-19T00:00:00Z"


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False)


def hashed(text):
    return "sha256:" + sha256(text.encode("utf-8")).hexdigest()


def seal(evidence):
    plain={k:v for k,v in evidence.items() if k!="hash"}
    return {**plain,"hash":hashed(canonical(plain))}


def confirmation_for(db, a, obj, proposal, *, kind="confirmation"):
    n=proposal["proposed_version"]
    base,content=db.execute("""SELECT base_version,content FROM a01_memory.memory_versions
        WHERE project_id=%s AND logical_id=%s AND version=%s""",(a.project_id,str(obj),n)).fetchone()
    target={"project_id":a.project_id,"object_id":str(obj),"proposal_id":proposal["proposal_id"],
            "version":n,"base_version":base,"content_hash":hashed(content)}
    return seal({"type":kind,"source":a.actor,"timestamp_utc":STAMP,"verdict":"supports","target":target})


def resolution_for(db,a,obj,strategy="keep_latest",content=None):
    key=(a.project_id,str(obj))
    conflict,left,right=db.execute("""SELECT conflict_id,left_version,right_version
        FROM a01_memory.conflicts WHERE project_id=%s AND logical_id=%s AND resolved_version IS NULL""",key).fetchone()
    parent=db.execute("""SELECT head_version FROM a01_memory.memory_objects
        WHERE project_id=%s AND logical_id=%s""",key).fetchone()[0]
    if strategy=="keep_latest":
        stored=db.execute("""SELECT content FROM a01_memory.memory_versions
            WHERE project_id=%s AND logical_id=%s AND version=%s""",(*key,max(left,right))).fetchone()[0]
    else:
        stored=canonical({"f024_content":"json","data":content})
    target={"project_id":a.project_id,"object_id":str(obj),"conflict_id":conflict,"left_version":left,
            "right_version":right,"base_version":parent,"strategy":strategy,"content_hash":hashed(stored)}
    payload={"type":"resolution","source":a.actor,"timestamp_utc":STAMP,"verdict":"supports","target":target}
    if strategy!="keep_latest":
        payload["resolution_content"]=content
    return seal(payload)
