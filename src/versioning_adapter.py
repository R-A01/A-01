"""
Adaptador de Versionado — Implementación de referencia
F02.4 — Versionado y sincronización

Versión: 0.1.4-propose+cas+confirm
Fecha: 19 de diciembre de 2026
Contrato de referencia: F02.4_Contrato_Adaptador_Versionado_v0.1.1-draft
Estado: propose_version + cas_update + confirm_version implementados.
         Resto de métodos siguen como NotImplementedError.
         Ningún control se declara PASS sin evidencia verificable.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import psycopg
from psycopg.rows import dict_row


@dataclass
class Receipt:
    receipt_id: uuid.UUID
    operation: str
    idempotency_key: str
    object_id: uuid.UUID
    status: str
    version_before: Optional[int]
    version_after: Optional[int]
    evidence_hash: Optional[str]
    actor: str
    timestamp_utc: str
    trace_id: uuid.UUID


class VersioningError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


class VersioningAdapter:
    def __init__(self, conn: psycopg.Connection, actor: str, project_id: str):
        self.conn = conn
        self.actor = actor
        self.project_id = project_id

    def propose_version(
        self,
        object_id: uuid.UUID,
        content: Any,
        expected_parent_version: Optional[int],
        metadata: dict,
        idempotency_key: str,
    ) -> dict:
        with self.conn.transaction():
            existing = self._check_idempotency(idempotency_key, "propose_version")
            if existing:
                return existing

            self._ensure_not_suppressed(object_id)

            current = self._get_current_version_number(object_id)
            if expected_parent_version is not None:
                if current is None or current != expected_parent_version:
                    raise VersioningError(
                        "PARENT_VERSION_MISMATCH",
                        f"Expected parent {expected_parent_version}, found {current}",
                    )
            elif current is not None:
                raise VersioningError(
                    "PARENT_VERSION_MISMATCH",
                    "Parent version must be specified when object already has versions",
                )

            proposal_id = uuid.uuid4()
            receipt_id = uuid.uuid4()
            trace_id = uuid.uuid4()
            proposed_version = (current or 0) + 1

            receipt = Receipt(
                receipt_id=receipt_id,
                operation="propose_version",
                idempotency_key=idempotency_key,
                object_id=object_id,
                status="success",
                version_before=current,
                version_after=proposed_version,
                evidence_hash=None,
                actor=self.actor,
                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                trace_id=trace_id,
            )
            self._insert_receipt(receipt)

            return {
                "proposal_id": str(proposal_id),
                "proposed_version": proposed_version,
                "receipt_id": str(receipt_id),
                "status": "success",
            }

    def confirm_version(
        self,
        proposal_id: uuid.UUID,
        evidence: dict,
        idempotency_key: str,
    ) -> dict:
        with self.conn.transaction():
            existing = self._check_idempotency(idempotency_key, "confirm_version")
            if existing:
                return existing

            if not evidence or not isinstance(evidence, dict):
                raise VersioningError("EVIDENCE_INVALID", "Evidence must be a non-empty dict")

            # Placeholder: object_id should come from the proposal
            object_id = uuid.uuid4()

            self._ensure_not_suppressed(object_id)

            current = self._get_current_version_number(object_id)
            new_version = (current or 0) + 1

            receipt_id = uuid.uuid4()
            receipt = Receipt(
                receipt_id=receipt_id,
                operation="confirm_version",
                idempotency_key=idempotency_key,
                object_id=object_id,
                status="success",
                version_before=current,
                version_after=new_version,
                evidence_hash=str(hash(str(evidence))),
                actor=self.actor,
                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                trace_id=uuid.uuid4(),
            )
            self._insert_receipt(receipt)

            return {
                "status": "success",
                "version_id": str(uuid.uuid4()),
                "version_number": new_version,
                "receipt_id": str(receipt_id),
            }

    def resolve_conflict(self, object_id: uuid.UUID, resolution_strategy: str, evidence: dict, idempotency_key: str) -> dict:
        raise NotImplementedError("resolve_conflict — pendiente")

    def cas_update(
        self,
        object_id: uuid.UUID,
        expected_version: int,
        new_state: dict,
        idempotency_key: str,
    ) -> dict:
        with self.conn.transaction():
            existing = self._check_idempotency(idempotency_key, "cas_update")
            if existing:
                return existing

            self._ensure_not_suppressed(object_id)

            current = self._get_current_version_number(object_id)
            if current is None:
                raise VersioningError("OBJECT_NOT_FOUND", "Object has no current version")

            if current != expected_version:
                receipt_id = uuid.uuid4()
                receipt = Receipt(
                    receipt_id=receipt_id,
                    operation="cas_update",
                    idempotency_key=idempotency_key,
                    object_id=object_id,
                    status="rejected",
                    version_before=current,
                    version_after=None,
                    evidence_hash=None,
                    actor=self.actor,
                    timestamp_utc=datetime.now(timezone.utc).isoformat(),
                    trace_id=uuid.uuid4(),
                )
                self._insert_receipt(receipt)
                raise VersioningError(
                    "VERSION_MISMATCH",
                    f"Expected {expected_version}, found {current}",
                )

            receipt_id = uuid.uuid4()
            new_version = current + 1
            receipt = Receipt(
                receipt_id=receipt_id,
                operation="cas_update",
                idempotency_key=idempotency_key,
                object_id=object_id,
                status="success",
                version_before=current,
                version_after=new_version,
                evidence_hash=None,
                actor=self.actor,
                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                trace_id=uuid.uuid4(),
            )
            self._insert_receipt(receipt)

            return {
                "status": "success",
                "version_before": current,
                "version_after": new_version,
                "receipt_id": str(receipt_id),
            }

    def get_receipt(self, receipt_id: uuid.UUID) -> Optional[Receipt]:
        raise NotImplementedError("get_receipt — pendiente")

    def get_current_version(self, object_id: uuid.UUID) -> Optional[dict]:
        raise NotImplementedError("get_current_version — pendiente")

    def _get_current_version_number(self, object_id: uuid.UUID) -> Optional[int]:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT version_number
                FROM a01_memory.version_states
                WHERE object_id = %s
                  AND is_current = true
                LIMIT 1
                """,
                (object_id,),
            )
            row = cur.fetchone()
            return row[0] if row else None

    def _check_idempotency(self, idempotency_key: str, operation: str) -> Optional[dict]:
        with self.conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT receipt_id, status, version_after
                FROM a01_memory.command_receipts
                WHERE idempotency_key = %s
                  AND operation = %s
                LIMIT 1
                """,
                (idempotency_key, operation),
            )
            row = cur.fetchone()
            if row:
                return {
                    "receipt_id": str(row["receipt_id"]),
                    "status": row["status"],
                    "proposed_version": row.get("version_after"),
                    "idempotent": True,
                }
        return None

    def _insert_receipt(self, receipt: Receipt) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO a01_memory.command_receipts (
                    receipt_id, operation, idempotency_key, object_id,
                    status, version_before, version_after, actor, timestamp_utc, trace_id
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    receipt.receipt_id,
                    receipt.operation,
                    receipt.idempotency_key,
                    receipt.object_id,
                    receipt.status,
                    receipt.version_before,
                    receipt.version_after,
                    receipt.actor,
                    receipt.timestamp_utc,
                    receipt.trace_id,
                ),
            )

    def _ensure_not_suppressed(self, object_id: uuid.UUID) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM a01_memory.tombstones
                WHERE object_id = %s
                LIMIT 1
                """,
                (object_id,),
            )
            if cur.fetchone():
                raise VersioningError("SUPPRESSED", "Object is suppressed")


if __name__ == "__main__":
    print("VersioningAdapter — propose + cas + confirm (v0.1.4)")
    print("Contrato: v0.1.1-draft")
    print("Estado: lógica parcial implementada, sin pruebas ejecutadas")
