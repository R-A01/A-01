"""Contract tests T-01..T-14; disposable PostgreSQL only. No secrets or remote host options."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from threading import Barrier
import unittest
from unittest.mock import patch
import uuid
import psycopg
from evidence_fixture import confirmation_for,resolution_for
from versioning_adapter import VersioningAdapter, VersioningError

class Contract(unittest.TestCase):
    race_evidence = []

    @classmethod
    def tearDownClass(cls):
        for line in cls.race_evidence:
            print(line)

    @classmethod
    def setUpClass(cls):
        cls.port = int(os.environ["F024_LOOPBACK_PORT"])
        if not 1024 < cls.port <= 65535:
            raise RuntimeError("invalid local port")
        with cls.connect() as db:
            row = db.execute("""SELECT current_user, session_user, current_database(),
                inet_server_addr()::text, rolsuper, rolbypassrls,
                row_security_active('a01_memory.memory_objects') FROM pg_roles WHERE rolname=current_user""").fetchone()
            if row != ("a01_fixture_service","a01_fixture_service","a01_f024_disposable","127.0.0.1/32",False,False,True):
                raise RuntimeError("disposable non-owner active-RLS boundary not proven")
            if len(cls.tables(db))!=12 or not all(x[1] and x[2] for x in cls.tables(db)):
                raise RuntimeError("unexpected schema layout")

    @classmethod
    def connect(cls,role="a01_fixture_service"):
        return psycopg.connect(host="127.0.0.1",hostaddr="127.0.0.1",port=cls.port,
            dbname="a01_f024_disposable",user=role,sslmode="disable",autocommit=True,connect_timeout=4)

    def setUp(self):
        self.obj = uuid.UUID(int=int(self._testMethodName[6:8])+(20 if self._testMethodName[5] == "X" else 1))
        self.evidence = {"source":"fixture","claim":"version"}
        self.actor="synthetic"

    @contextmanager
    def session(self, role="a01_fixture_service", project="fixture-a"):
        with self.connect(role) as db:
            with db.transaction():
                db.execute("SELECT set_config('a01.project_id',%s,true)", (project,))
                db.execute("SET LOCAL lock_timeout='3s'")
                db.execute("SET LOCAL statement_timeout='6s'")
                yield db,VersioningAdapter(db,self.actor,project,suppression_gate=lambda p,o: True)

    def counts(self,db):
        return tuple(db.execute("SELECT count(*) FROM a01_memory."+name+" WHERE project_id='fixture-a' AND logical_id=%s",(str(self.obj),)).fetchone()[0]
                     for name in ("memory_versions","version_states","command_receipts"))

    @staticmethod
    def tables(db):
        return db.execute("""SELECT relname,relrowsecurity,relforcerowsecurity FROM pg_class
            WHERE relnamespace='a01_memory'::regnamespace AND relkind='r' ORDER BY 1""").fetchall()

    def propose(self,a,key="propose",value="data",parent=1):
        return a.propose_version(self.obj,{"value":value},parent,{},key+"-"+str(self.obj))

    def confirm(self,a,p,key="confirm"):
        return a.confirm_version(uuid.UUID(str(p["proposal_id"])),confirmation_for(a.conn,a,self.obj,p),key+"-"+str(self.obj))

    def race(self,call):
        start=Barrier(2,timeout=6)
        def one(i):
            with self.session() as (db,a):
                pid=db.execute("SELECT pg_backend_pid()").fetchone()[0]
                start.wait()
                try: return pid,"OK",call(a,str(i))
                except VersioningError as e: return pid,e.code,None
        with ThreadPoolExecutor(max_workers=2) as x: out=list(x.map(one,(0,1)))
        self.assertNotEqual(out[0][0],out[1][0]); return out

    def test_T01_proposal_replay(self):
        with self.session() as (db,a):
            p=self.propose(a)
            r=self.propose(a)
            self.assertEqual((r["proposal_id"],r["receipt_id"]),(p["proposal_id"],p["receipt_id"]))
            self.assertEqual(self.counts(db),(2,2,1))

    def test_T02_confirmation_replay(self):
        with self.session() as (db,a):
            p=self.propose(a)
            c=self.confirm(a,p)
            again=self.confirm(a,p)
            self.assertEqual((c["version_id"],c["receipt_id"]),(again["version_id"],again["receipt_id"]))
            self.assertEqual(a.get_current_version(self.obj)["version_number"],2)
            self.assertEqual(self.counts(db),(2,2,2))

    def test_T03_key_conflict(self):
        with self.session() as (db,a):
            self.propose(a)
            before=self.counts(db)
            with self.assertRaises(VersioningError) as e: self.propose(a,value="different")
            self.assertEqual(e.exception.code,"IDEMPOTENCY_CONFLICT")
            self.assertEqual(self.counts(db)[:2],before[:2])

    def test_T04_two_concurrent_CAS(self):
        results=self.race(lambda a,i:a.cas_update(self.obj,1,{"value":i},"cas-"+i+str(self.obj)))
        self.assertCountEqual([x[1] for x in results],["OK","VERSION_MISMATCH"])
        with self.session() as (db,a):
            self.assertEqual(a.get_current_version(self.obj)["version_number"],2)
            self.assertEqual(self.counts(db)[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM a01_memory.version_states WHERE logical_id=%s AND status='confirmed'",(str(self.obj),)).fetchone()[0],1)
        self.race_evidence.append("T-04 backends/outcomes: " + repr([(row[0],row[1]) for row in results]))

    def test_T05_proposal_race(self):
        results=self.race(lambda a,i:self.propose(a,key="race-"+i,value=i))
        winners=[x[2]["proposed_version"] for x in results if x[1]=="OK"]
        self.assertTrue(winners)
        self.assertEqual(len(winners),len(set(winners)))
        self.assertTrue(all(x[1] in {"OK","CONFLICT_DETECTED","PARENT_VERSION_MISMATCH"} for x in results))
        with self.session() as (db,a):
            self.assertEqual(self.counts(db)[0],1+len(winners))
            self.assertEqual(a.get_current_version(self.obj)["version_number"],1)
        self.race_evidence.append("T-05 backends/outcomes: " + repr([(row[0],row[1]) for row in results]))

    def test_T06_mid_confirm_rollback(self):
        with self.session() as (db,a):
            p=self.propose(a)
            before=self.counts(db)
            original=a._insert_receipt
            def insert_then_error(row):
                original(row)
                raise RuntimeError("synthetic confirm interruption")
            with patch.object(a,"_insert_receipt",side_effect=insert_then_error):
                with self.assertRaisesRegex(RuntimeError,"synthetic confirm interruption"):
                    self.confirm(a,p)
            self.assertEqual(self.counts(db),before)
            self.assertEqual(db.execute("SELECT count(*) FROM a01_memory.validations WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],0)
            self.assertEqual(db.execute("SELECT count(*) FROM a01_memory.audit_events WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],1)
            self.assertEqual(a.get_current_version(self.obj)["version_number"],1)

    def test_T07_outer_rollback(self):
        with self.assertRaisesRegex(RuntimeError,"synthetic rollback"):
            with self.session() as (db,a):
                self.propose(a)
                raise RuntimeError("synthetic rollback")
        with self.session() as (db,_):
            self.assertEqual(self.counts(db),(1,1,0))

    def test_T08_adapter_cannot_read_foreign_project(self):
        # Operators use distinct login roles; logical IDs intentionally coincide.
        with self.session("a01_fixture_other","fixture-b") as (db,a):
            self.assertIsNotNone(a.get_current_version(self.obj))
            foreign = VersioningAdapter(db,self.actor,"fixture-a",suppression_gate=lambda p,o: True)
            self.assertIsNone(foreign.get_current_version(self.obj))
            with self.assertRaises(VersioningError) as denied:
                foreign.cas_update(self.obj,1,{},"wrong-project")
            self.assertEqual(denied.exception.code,"AUTHORIZATION_DENIED")
            db.execute("SELECT set_config('a01.project_id','fixture-a',true)")
            self.assertIsNone(foreign.get_current_version(self.obj))  # same mutable GUC, role still fixed
            try:
                self.assertIsNone(a.get_current_version(self.obj))
            except VersioningError as e:
                self.assertIn(e.code,{"AUTHORIZATION_DENIED","OBJECT_NOT_FOUND"})

    def test_T09_database_force_rls(self):
        with self.session() as (db,_):
            self.assertTrue(db.execute("SELECT has_table_privilege(current_user,'a01_memory.command_receipts','INSERT')").fetchone()[0])
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with db.transaction():
                    db.execute("""INSERT INTO a01_memory.command_receipts
                       (actor_id,project_id,operation,request_id,logical_id,version,fingerprint,result)
                       VALUES ('fixture','fixture-b','propose_version','bad',%s,1,'fixture',1)""",(str(self.obj),))

    def tombstone(self,db):
        db.execute("INSERT INTO a01_memory.tombstones VALUES ('fixture-a',%s,now())",(str(self.obj),))

    def test_T10_suppressed_confirmation(self):
        with self.session() as (db,a):
            p=self.propose(a)
            self.tombstone(db)
            with self.assertRaises(VersioningError) as e: self.confirm(a,p)
            self.assertEqual(e.exception.code,"SUPPRESSED")

    def test_T11_suppressed_CAS(self):
        with self.session() as (db,a):
            self.tombstone(db)
            with self.assertRaises(VersioningError) as e:
                a.cas_update(self.obj,1,{},str(self.obj))
            self.assertEqual(e.exception.code,"SUPPRESSED")

    def test_T12_durable_receipts(self):
        with self.session() as (_,a):
            p=self.propose(a); c=self.confirm(a,p)
            s=a.cas_update(self.obj,2,{"value":"new"},str(self.obj))
        with self.session() as (db,a):
            for out in (p,c,s):
                receipt=a.get_receipt(uuid.UUID(str(out["receipt_id"])))
                self.assertIsNotNone(receipt)
                self.assertEqual(str(receipt.object_id),str(self.obj))
            self.assertEqual(self.counts(db)[2],3)

    def test_T13_duplicate_revision_rejected(self):
        with self.session() as (db,a):
            p=self.propose(a); self.confirm(a,p)
            with self.assertRaises(psycopg.errors.UniqueViolation):
                with db.transaction():
                    db.execute("""INSERT INTO a01_memory.memory_versions SELECT * FROM a01_memory.memory_versions
                        WHERE project_id='fixture-a' AND logical_id=%s AND version=2""",(str(self.obj),))

    def test_T14_adapter_keeps_catalog(self):
        with self.session() as (db,a):
            before=self.tables(db)
            p=self.propose(a); self.confirm(a,p)
            self.assertEqual(before,self.tables(db))

    def test_X01_rejected_receipt_survives_and_replays(self):
        with self.session() as (db,a):
            with self.assertRaises(VersioningError) as err:
                a.cas_update(self.obj,99,{},"stale")
            receipt_id = err.exception.receipt_id
            self.assertEqual(err.exception.code,"VERSION_MISMATCH")
        with self.session() as (db,a):
            receipt = a.get_receipt(receipt_id)
            self.assertEqual((receipt.error_code,receipt.version_before,receipt.version_after),("VERSION_MISMATCH",1,None))
            with self.assertRaises(VersioningError) as replay:
                a.cas_update(self.obj,99,{},"stale")
            self.assertEqual(replay.exception.receipt_id,receipt_id)
            self.assertEqual(self.counts(db),(1,1,0))
            self.assertEqual(db.execute("SELECT count(*) FROM a01_memory.audit_events WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],1)
            other_actor=VersioningAdapter(db,"other",a.project_id,suppression_gate=lambda p,o: True)
            self.assertIsNone(other_actor.get_receipt(receipt_id))

    def test_X02_same_key_concurrent_single_effect(self):
        results = self.race(lambda a,i:self.propose(a,key="same"))
        self.assertEqual([x[1] for x in results],["OK","OK"])
        self.assertEqual(results[0][2]["receipt_id"],results[1][2]["receipt_id"])
        self.assertEqual(sum(bool(r[2].get("idempotent")) for r in results),1)
        with self.session() as (db,a):
            self.assertEqual(self.counts(db),(2,2,1))

    def test_X03_resolve_conflict_and_preserve_source(self):
        with self.session() as (db,a):
            resolution_evidence=resolution_for(db,a,self.obj)
            r = a.resolve_conflict(self.obj,"keep_latest",resolution_evidence,"resolve")
            retry = a.resolve_conflict(self.obj,"keep_latest",resolution_evidence,"resolve")
            self.assertEqual(r["receipt_id"],retry["receipt_id"])
            self.assertEqual(r["version_number"],3)
            self.assertEqual(a.get_current_version(self.obj)["version_number"],3)
            self.assertEqual([(v["version_number"],v["status"]) for v in a.list_versions(self.obj)],
                             [(3,"confirmed"),(2,"proposed"),(1,"superseded")])
            self.assertEqual(db.execute("SELECT content,sensitivity FROM a01_memory.memory_versions WHERE logical_id=%s AND version=3",(str(self.obj),)).fetchone(),("divergent content",2))
            self.assertEqual(db.execute("SELECT resolved_version FROM a01_memory.conflicts WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],3)
            self.assertEqual(db.execute("SELECT verdict FROM a01_memory.validations WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],"supports")
            self.assertEqual(len(a.get_receipt(r["receipt_id"]).evidence_hash),64)

    def test_X04_missing_or_stale_suppression_gate_fails_closed(self):
        with self.session() as (db,a):
            for gate in (None,lambda p,o: False):
                a.suppression_gate=gate
                with self.assertRaises(VersioningError) as denied:
                    a.cas_update(self.obj,1,{},"no-gate")
                self.assertEqual(denied.exception.code,"SUPPRESSION_CHECK_UNAVAILABLE")
                with self.assertRaises(VersioningError):
                    a.get_current_version(self.obj)
                self.assertEqual(self.counts(db),(1,1,0))
            self.assertEqual(db.execute("SELECT count(*) FROM a01_memory.audit_events WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],0)

    def test_X05_interruption_before_receipt_rolls_back_version(self):
        with self.session() as (db,a):
            with patch.object(a,"_insert_receipt",side_effect=RuntimeError("before receipt")):
                with self.assertRaisesRegex(RuntimeError,"before receipt"):
                    self.propose(a)
            self.assertEqual(self.counts(db),(1,1,0))
            self.assertEqual(db.execute("SELECT next_version FROM a01_memory.memory_objects WHERE logical_id=%s",(str(self.obj),)).fetchone()[0],2)

if __name__=="__main__":
    unittest.main(verbosity=2)
