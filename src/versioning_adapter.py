"""F02.4 / 0.1.7-rc2-rev04. PostgreSQL adapter against the existing a01_memory schema."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import re
from typing import Any, Callable
from uuid import UUID, uuid5

import psycopg
from psycopg.rows import dict_row


_NAMESPACE = UUID("9e11813a-508b-43d9-83f1-51c8ecba1152")
_ACTION = "f024.versioning.receipt.v1"
_EVIDENCE_POLICY = "rev04-v1"
_EVIDENCE_OPERATIONS = frozenset({"confirm_version", "resolve_conflict"})
_UTC_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)")

_CONTROLLED = frozenset({
    "VERSION_MISMATCH", "PARENT_VERSION_MISMATCH", "CONFLICT_DETECTED",
    "EVIDENCE_INVALID", "SUPPRESSED", "CONFLICT_NOT_FOUND", "PROPOSAL_NOT_FOUND",
    "INVALID_STRATEGY", "OBJECT_NOT_FOUND", "INVALID_INPUT",
})


@dataclass(frozen=True)
class Receipt:
    receipt_id: UUID
    operation: str
    idempotency_key: str
    object_id: UUID | None
    status: str
    version_before: int | None
    version_after: int | None
    evidence_hash: str | None
    actor: str
    timestamp_utc: str
    trace_id: UUID
    error_code: str | None = None


class VersioningError(Exception):
    def __init__(self, code: str, message: str = "", receipt_id: UUID | None = None):
        self.code = code
        self.message = message or code
        self.receipt_id = receipt_id
        super().__init__(f"{code}: {self.message}")


def _json(value: Any) -> str:
    def check(v):
        if isinstance(v, dict):
            if any(not isinstance(key, str) for key in v):
                raise ValueError("JSON object keys must be strings")
            for item in v.values():
                check(item)
        elif isinstance(v, (list, tuple)):
            for item in v:
                check(item)
    try:
        check(value)
        return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError, RecursionError) as e:
        raise VersioningError("INVALID_INPUT", "Expected canonical JSON or bytes content") from e


def _digest(encoded: str) -> str:
    return sha256(encoded.encode("ascii")).hexdigest()


def _uuid(value: UUID | str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, AttributeError) as exc:
        raise VersioningError("INVALID_INPUT", "Expected logical/proposal UUID") from exc


class VersioningAdapter:
    """actor, provider, project and suppression gate are trusted server context.

    The caller owns the external suppression fence for the whole DB transaction,
    including commit. The injected gate must only return True for a reconciled
    object within that fence. Missing/unavailable assurance never permits a write.
    An existing outer PostgreSQL transaction remains caller-owned.
    """

    def __init__(self, conn: psycopg.Connection, actor: str, project_id: str, *,
                 provider: str = "one", suppression_gate: Callable[[str, str], bool] | None = None):
        if not all(isinstance(x, str) and x.strip() for x in (actor, project_id, provider)):
            raise ValueError("Authenticated actor, project and provider required")
        self.conn = conn
        self.actor = actor
        self.project_id = project_id
        self.provider = provider
        self.suppression_gate = suppression_gate

    def _one(self, query, params=()):
        with self.conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(query, params).fetchone()

    def _scope(self):
        row = self._one("SELECT current_setting('a01.project_id', true) AS project")
        return row["project"] == self.project_id

    def _id(self, *parts):
        return uuid5(_NAMESPACE, _json(parts))

    def _object(self, logical, *, lock=False):
        sql = """SELECT head_version,next_version,quarantined FROM a01_memory.memory_objects
                 WHERE project_id=%s AND logical_id=%s"""
        return self._one(sql + (" FOR UPDATE" if lock else ""), (self.project_id, logical))

    def _ensure_not_suppressed(self, logical, obj):
        # A tombstone can outlive the underlying object.
        if (obj is not None and obj["quarantined"]) or self._one(
            "SELECT 1 FROM a01_memory.tombstones WHERE project_id=%s AND logical_id=%s",
            (self.project_id, logical),
        ):
            raise VersioningError("SUPPRESSED")

    def _ensure_visible(self, logical, obj):
        self._ensure_not_suppressed(logical, obj)
        if obj is None:
            raise VersioningError("OBJECT_NOT_FOUND")
        if self.suppression_gate is None or self.suppression_gate(self.project_id, logical) is not True:
            raise VersioningError("SUPPRESSION_CHECK_UNAVAILABLE")

    def _read_receipt(self, receipt_id, *, proposal=False):
        sql = """SELECT actor_id, logical_id, ts, detail FROM a01_memory.audit_events
                 WHERE project_id=%s AND action=%s AND left(detail,36)=%s"""
        args = (self.project_id, _ACTION, str(receipt_id))
        if not proposal:
            sql += " AND actor_id=%s"
            args += (self.actor,)
        with self.conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(sql + " LIMIT 2", args).fetchall()
        if len(rows) > 1:
            raise VersioningError("RECEIPT_INCONSISTENT")
        if not rows:
            return None
        row = rows[0]
        details = json.loads(row["detail"][37:])
        if proposal and (details["operation"] != "propose_version" or details["error"] is not None):
            return None
        return row, details

    def _insert_receipt(self, entry):
        oid, operation, key, digest, detail = entry
        if detail["error"] is None:
            version = detail["after"]
            self.conn.execute("""INSERT INTO a01_memory.command_receipts
                (actor_id,project_id,operation,request_id,logical_id,version,fingerprint,result)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (self.actor,self.project_id,operation,key,oid,version,digest,version))
        self.conn.execute("""INSERT INTO a01_memory.audit_events
            (ts,actor_id,project_id,logical_id,action,version,detail)
            VALUES (clock_timestamp(),%s,%s,%s,%s,%s,%s)""",
            (self.actor,self.project_id,oid or "",_ACTION,detail["after"],
             detail["receipt_id"] + ":" + _json(detail)))

    def _mutate(self, operation, key, params, action, *, logical=None, proposal=None):
        if not isinstance(key,str) or not 1 <= len(key) <= 256 or "\0" in key:
            raise VersioningError("INVALID_INPUT", "Invalid idempotency key")
        identity = _json(["f024",self.actor,self.project_id,operation,key])
        receipt_id = self._id(self.actor,self.project_id,operation,key)
        error = None
        with self.conn.transaction():
            if not self._scope():
                raise VersioningError("AUTHORIZATION_DENIED")
            if self._one("SELECT current_setting('transaction_isolation') AS level")["level"] != "read committed":
                raise VersioningError("UNSUPPORTED_ISOLATION")
            # Serialize the full command key, including when contenders target different objects.
            # Row locks then serialize domain changes per object, in this order.
            self.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (identity,))
            # Resolve confirmation's logical target without returning a historical
            # response, then enforce suppression before idempotency or domain checks.
            # The row lock order stays command -> object. The external fence is
            # caller-owned and must cover this transaction through commit.
            if proposal is not None:
                binding = self._read_receipt(proposal, proposal=True)
                logical = binding[0]["logical_id"] if binding else None
            if logical is not None:
                obj = self._object(logical, lock=True)
                self._ensure_not_suppressed(logical, obj)
            else:
                obj = None
            digest = _digest(_json([operation, self.provider, params]))
            previous = self._read_receipt(receipt_id)
            if previous:
                _, details = previous
                if logical is not None and (obj is not None or details["error"] is None):
                    self._ensure_visible(logical, obj)
                if details["fingerprint"] != digest:
                    raise VersioningError("IDEMPOTENCY_CONFLICT")
                if details["error"]:
                    raise VersioningError(details["error"], receipt_id=receipt_id)
                if operation in _EVIDENCE_OPERATIONS and details.get("evidence_policy") != _EVIDENCE_POLICY:
                    # Preserve old receipts, but do not replay historical
                    # successes that were never verified under this policy.
                    raise VersioningError("EVIDENCE_INVALID", "Historical result requires review")
                return {**details["response"],"idempotent":True}
            legacy = self._one("""SELECT 1 FROM a01_memory.command_receipts
                WHERE actor_id=%s AND project_id=%s AND operation=%s AND request_id=%s""",
                (self.actor,self.project_id,operation,key))
            if legacy:
                raise VersioningError("RECEIPT_INCONSISTENT", "Existing command requires reconciliation")
            journal = {"logical":logical,"before":None,"after":None,"evidence_hash":None}
            result = None
            try:
                with self.conn.transaction():
                    result = action(journal, receipt_id)
            except VersioningError as exc:
                if exc.code not in _CONTROLLED:
                    raise
                error = exc
                journal["after"] = None
            if result is not None:
                result = {**result,"status":"success","receipt_id":str(receipt_id)}
            details = {**journal,"operation":operation,"key":key,"fingerprint":digest,
                       "receipt_id":str(receipt_id),"trace_id":str(self._id("trace",str(receipt_id))),
                       "error":error.code if error else None,"response":result}
            self._insert_receipt((journal["logical"],operation,key,digest,details))
        if error:
            raise VersioningError(error.code, error.message, receipt_id=receipt_id)
        return result

    def _new_version(self, logical, obj, content, metadata, *, stored_text=None):
        if not isinstance(metadata,dict) or set(metadata) - {
            "provenance","sensitivity","confidence","confidence_basis","criticality","valid_until"
        }:
            raise VersioningError("INVALID_INPUT", "Unsupported version metadata")
        sensitivity, confidence, criticality = (metadata.get(k,default)
            for k,default in (("sensitivity",3),("confidence",0),("criticality",0)))
        provenance = metadata.get("provenance","f024")
        basis = metadata.get("confidence_basis","self_reported")
        valid_until = metadata.get("valid_until")
        if (type(sensitivity) is not int or not 0 <= sensitivity <= 3
                or type(confidence) not in (int,float) or not 0 <= confidence <= 1
                or not math.isfinite(confidence) or type(criticality) is not int
                or not 0 <= criticality <= 4 or not isinstance(provenance,str)
                or not provenance.strip() or basis not in ("human_confirmed","self_reported")
                or (valid_until is not None and not isinstance(valid_until,str))):
            raise VersioningError("INVALID_INPUT", "Invalid version metadata")
        if valid_until is not None:
            try:
                valid_until = datetime.fromisoformat(valid_until)
                if valid_until.utcoffset() is None:
                    raise ValueError("timezone required")
                valid_until = valid_until.astimezone(timezone.utc)
            except ValueError as exc:
                raise VersioningError("INVALID_INPUT", "Expected an ISO 8601 timestamp with timezone") from exc
        # Content is a tagged envelope in the existing text column; old rows are not rewritten.
        version = obj["next_version"]
        key = (self.project_id,logical,version)
        self.conn.execute("""INSERT INTO a01_memory.memory_versions
            (project_id,logical_id,version,base_version,author_id,provider,content,provenance,
             sensitivity,confidence,confidence_basis,criticality,valid_until,created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,clock_timestamp())""",
            (*key,obj["head_version"] or 0,self.actor,self.provider,_json(content) if stored_text is None else stored_text,provenance,
             sensitivity,confidence,basis,criticality,valid_until))
        self.conn.execute("""INSERT INTO a01_memory.version_states (project_id,logical_id,version,status)
            VALUES (%s,%s,%s,'proposed')""", key)
        self.conn.execute("""UPDATE a01_memory.memory_objects SET next_version=%s
            WHERE project_id=%s AND logical_id=%s""", (version+1,*key[:2]))
        return version

    def _activate(self, logical, before, version):
        if before is not None:
            changed = self.conn.execute("""UPDATE a01_memory.version_states SET status='superseded'
                WHERE project_id=%s AND logical_id=%s AND version=%s AND status='confirmed'""",
                (self.project_id,logical,before)).rowcount
            if changed != 1:
                raise VersioningError("CONFLICT_DETECTED")
        changed = self.conn.execute("""UPDATE a01_memory.version_states SET status='confirmed'
                WHERE project_id=%s AND logical_id=%s AND version=%s AND status='proposed'""",
                (self.project_id,logical,version)).rowcount
        if changed != 1:
            raise VersioningError("CONFLICT_DETECTED")
        changed = self.conn.execute("""UPDATE a01_memory.memory_objects SET head_version=%s
            WHERE project_id=%s AND logical_id=%s AND head_version IS NOT DISTINCT FROM %s""",
            (version,self.project_id,logical,before)).rowcount
        if changed != 1:
            raise VersioningError("VERSION_MISMATCH")

    @staticmethod
    def _content(content):
        if isinstance(content,bytes):
            return {"f024_content":"base64","data":base64.b64encode(content).decode("ascii")}
        return {"f024_content":"json","data":content}

    def _validate(self, logical, version, evidence):
        self.conn.execute("""INSERT INTO a01_memory.validations
            (project_id,logical_id,version,validator_id,provider,verdict,evidence)
            VALUES (%s,%s,%s,%s,%s,'supports',%s)""",
            (self.project_id,logical,version,self.actor,self.provider,_json(evidence)))

    @staticmethod
    def _content_hash(stored_text: str) -> str:
        return "sha256:" + sha256(stored_text.encode("utf-8")).hexdigest()

    def _evidence(self, evidence, log, *, kinds, target, resolution_content=False):
        """Validate the claim and its binding, not the factual truth of the claim."""
        required = {"type", "source", "timestamp_utc", "verdict", "target", "hash"}
        if resolution_content:
            required.add("resolution_content")
        if not isinstance(evidence,dict) or set(evidence) != required:
            raise VersioningError("EVIDENCE_INVALID", "Incomplete or unexpected evidence fields")
        if evidence["type"] not in kinds or evidence["verdict"] != "supports":
            raise VersioningError("EVIDENCE_INVALID", "Evidence must support this operation")
        if evidence["source"] != self.actor:
            raise VersioningError("EVIDENCE_INVALID", "Evidence source differs from the authenticated actor")
        stamp = evidence["timestamp_utc"]
        if not isinstance(stamp,str) or _UTC_TIMESTAMP.fullmatch(stamp) is None:
            raise VersioningError("EVIDENCE_INVALID", "Expected an explicit UTC timestamp")
        try:
            datetime.fromisoformat(stamp)
        except ValueError as exc:
            raise VersioningError("EVIDENCE_INVALID", "Invalid UTC timestamp") from exc
        if not isinstance(evidence["target"],dict) or _json(evidence["target"]) != _json(target):
            raise VersioningError("EVIDENCE_INVALID", "Evidence does not match the intended version")
        body = {key:value for key,value in evidence.items() if key != "hash"}
        expected = "sha256:" + _digest(_json(body))
        if evidence["hash"] != expected:
            raise VersioningError("EVIDENCE_INVALID", "Evidence digest does not match")
        log["evidence_hash"] = expected.removeprefix("sha256:")
        log["evidence_policy"] = _EVIDENCE_POLICY

    def propose_version(self, object_id, content, expected_parent_version, metadata, idempotency_key):
        logical = _uuid(object_id)
        def apply(log,rid):
            obj = self._object(logical,lock=True)
            self._ensure_visible(logical,obj)
            log["before"] = obj["head_version"]
            if expected_parent_version is not None and (
                type(expected_parent_version) is not int or expected_parent_version < 1
            ):
                raise VersioningError("INVALID_INPUT")
            if obj["head_version"] != expected_parent_version:
                raise VersioningError("PARENT_VERSION_MISMATCH")
            version = self._new_version(logical,obj,self._content(content),metadata)
            log["after"] = version
            return {"proposal_id":str(rid),"proposed_version":version}
        return self._mutate("propose_version",idempotency_key,
            [logical,self._content(content),expected_parent_version,metadata],apply,logical=logical)

    def confirm_version(self, proposal_id, evidence, idempotency_key):
        proposal = _uuid(proposal_id)
        def apply(log,_):
            resolved = self._read_receipt(proposal,proposal=True)
            if not resolved:
                raise VersioningError("PROPOSAL_NOT_FOUND")
            row, details = resolved
            logical, version = row["logical_id"],details["after"]
            log["logical"] = logical
            obj = self._object(logical,lock=True)
            self._ensure_visible(logical,obj)
            before = obj["head_version"]
            log["before"] = before
            draft = self._one("""SELECT v.base_version,v.content,s.status FROM a01_memory.memory_versions v
                JOIN a01_memory.version_states s USING (project_id,logical_id,version)
                WHERE v.project_id=%s AND v.logical_id=%s AND v.version=%s""",
                (self.project_id,logical,version))
            if not draft or draft["status"] != "proposed" or draft["base_version"] != (before or 0):
                raise VersioningError("CONFLICT_DETECTED")
            self._evidence(evidence,log,kinds=("confirmation","validation"),target={
                "project_id":self.project_id,"object_id":logical,"proposal_id":proposal,
                "version":version,"base_version":draft["base_version"],
                "content_hash":self._content_hash(draft["content"]),
            })
            self._activate(logical,before,version)
            self._validate(logical,version,evidence)
            log["after"] = version
            return {"version_id":str(self._id(self.project_id,logical,version)),"version_number":version}
        return self._mutate("confirm_version",idempotency_key,[proposal,evidence],apply,proposal=proposal)

    def cas_update(self, object_id, expected_version, new_state, idempotency_key):
        logical = _uuid(object_id)
        def apply(log,_):
            obj = self._object(logical,lock=True)
            self._ensure_visible(logical,obj)
            before = obj["head_version"]
            log["before"] = before
            if type(expected_version) is not int or expected_version < 1:
                raise VersioningError("INVALID_INPUT")
            if before is None:
                raise VersioningError("OBJECT_NOT_FOUND")
            if before != expected_version:
                raise VersioningError("VERSION_MISMATCH")
            version = self._new_version(logical,obj,self._content(new_state),{})
            self._activate(logical,before,version)
            log["after"] = version
            return {"version_before":before,"version_after":version}
        return self._mutate("cas_update",idempotency_key,[logical,expected_version,self._content(new_state)],apply,logical=logical)

    def resolve_conflict(self, object_id, resolution_strategy, evidence, idempotency_key):
        logical = _uuid(object_id)
        def apply(log,_):
            if resolution_strategy not in ("keep_latest","merge","manual"):
                raise VersioningError("INVALID_STRATEGY")
            obj = self._object(logical,lock=True)
            self._ensure_visible(logical,obj)
            before = obj["head_version"]
            log["before"] = before
            with self.conn.cursor(row_factory=dict_row) as cur:
                conflicts = cur.execute("""SELECT conflict_id,left_version,right_version
                    FROM a01_memory.conflicts WHERE project_id=%s AND logical_id=%s
                    AND resolved_version IS NULL ORDER BY conflict_id LIMIT 2""",
                    (self.project_id,logical)).fetchall()
            if not conflicts:
                raise VersioningError("CONFLICT_NOT_FOUND")
            if len(conflicts) != 1 or before not in (conflicts[0]["left_version"],conflicts[0]["right_version"]):
                raise VersioningError("CONFLICT_DETECTED")
            conflict = conflicts[0]
            stored_text = None
            if resolution_strategy == "keep_latest":
                latest = self._one("""SELECT content,provenance,sensitivity,confidence,
                    confidence_basis,criticality,valid_until FROM a01_memory.memory_versions
                    WHERE project_id=%s AND logical_id=%s AND version=%s""",
                    (self.project_id,logical,max(conflict["left_version"],conflict["right_version"])))
                stored_text = latest.pop("content")
                if latest["valid_until"] is not None:
                    latest["valid_until"] = latest["valid_until"].isoformat()
                # Preserve legacy or tagged stored text without reinterpreting or leaking it.
                content = None
                metadata = latest
            else:
                if not isinstance(evidence,dict) or "resolution_content" not in evidence:
                    raise VersioningError("EVIDENCE_INVALID", "Resolved content is required")
                content,metadata = self._content(evidence["resolution_content"]),{}
            text_to_store = stored_text if stored_text is not None else _json(content)
            self._evidence(evidence,log,kinds=("resolution",),target={
                "project_id":self.project_id,"object_id":logical,"conflict_id":conflict["conflict_id"],
                "left_version":conflict["left_version"],"right_version":conflict["right_version"],
                "base_version":before,"strategy":resolution_strategy,"content_hash":self._content_hash(text_to_store),
            },resolution_content=resolution_strategy in ("merge","manual"))
            version = self._new_version(logical,obj,content,metadata,stored_text=text_to_store)
            self._activate(logical,before,version)
            self._validate(logical,version,evidence)
            changed = self.conn.execute("""UPDATE a01_memory.conflicts SET resolved_version=%s
                WHERE project_id=%s AND logical_id=%s AND conflict_id=%s AND resolved_version IS NULL""",
                (version,self.project_id,logical,conflict["conflict_id"])).rowcount
            if changed != 1:
                raise VersioningError("CONFLICT_DETECTED")
            log["after"] = version
            return {"resolution_strategy":resolution_strategy,"version_number":version}
        return self._mutate("resolve_conflict",idempotency_key,[logical,resolution_strategy,evidence],apply,logical=logical)

    def get_receipt(self, receipt_id):
        rid = _uuid(receipt_id)
        with self.conn.transaction():
            found = self._read_receipt(rid) if self._scope() else None
            if not found:
                return None
            row,d = found
            return Receipt(UUID(rid),d["operation"],d["key"],
                UUID(row["logical_id"]) if row["logical_id"] else None,
                "rejected" if d["error"] else "success",d["before"],d["after"],d["evidence_hash"],
                row["actor_id"],row["ts"].isoformat(),UUID(d["trace_id"]),d["error"])

    def get_current_version(self, object_id):
        logical = _uuid(object_id)
        with self.conn.transaction():
            if not self._scope():
                return None
            obj = self._object(logical)
            if not obj or obj["head_version"] is None:
                return None
            self._ensure_visible(logical,obj)
            return {"object_id":logical,"version_number":obj["head_version"],"is_current":True}

    def list_versions(self, object_id, limit=50):
        logical = _uuid(object_id)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise VersioningError("INVALID_INPUT")
        with self.conn.transaction():
            if not self._scope():
                return []
            obj = self._object(logical)
            if not obj:
                return []
            self._ensure_visible(logical,obj)
            with self.conn.cursor(row_factory=dict_row) as cur:
                return cur.execute("""SELECT v.version AS version_number,v.base_version,s.status,
                    v.created_at FROM a01_memory.memory_versions v
                    JOIN a01_memory.version_states s USING (project_id,logical_id,version)
                    WHERE v.project_id=%s AND v.logical_id=%s ORDER BY v.version DESC LIMIT %s""",
                    (self.project_id,logical,limit)).fetchall()
