"""
Adaptador de Versionado — Implementación de referencia (esqueleto)
F02.4 — Versionado y sincronización

Versión: 0.1.0-skeleton
Fecha: 19 de diciembre de 2026
Contrato de referencia: F02.4_Contrato_Adaptador_Versionado_v0.1.1-draft
Estado: Esqueleto (sin lógica de negocio completa ni pruebas ejecutadas)

Requisitos:
- Python 3.13+
- Psycopg 3.x
- Esquema a01_memory existente en PostgreSQL (A01-DEV)
- No crea tablas nuevas
- Ningún control se declara PASS sin evidencia verificable
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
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


class VersioningAdapter:
    """
    Esqueleto del Adaptador de Versionado.

    Todas las operaciones mutantes deben ejecutarse dentro de una transacción.
    El ámbito (project_id) y el actor provienen exclusivamente del contexto del servidor.
    """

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
        """
        Crea una propuesta de nueva versión.
        TODO: implementar verificación de idempotency_key, inserción en memory_versions
        y generación de recibo en la misma transacción.
        """
        raise NotImplementedError("propose_version — esqueleto")

    def confirm_version(
        self,
        proposal_id: uuid.UUID,
        evidence: dict,
        idempotency_key: str,
    ) -> dict:
        """
        Confirma una propuesta y la convierte en versión activa.
        TODO: actualizar version_states, registrar en validations, generar recibo.
        """
        raise NotImplementedError("confirm_version — esqueleto")

    def resolve_conflict(
        self,
        object_id: uuid.UUID,
        resolution_strategy: str,
        evidence: dict,
        idempotency_key: str,
    ) -> dict:
        """
        Resuelve un conflicto.
        TODO: registrar en conflicts y producir versión resuelta.
        """
        raise NotImplementedError("resolve_conflict — esqueleto")

    def cas_update(
        self,
        object_id: uuid.UUID,
        expected_version: int,
        new_state: dict,
        idempotency_key: str,
    ) -> dict:
        """
        Compare-and-Swap sobre el estado de versión.
        TODO: comprobar versión actual, actualizar o rechazar con VERSION_MISMATCH.
        """
        raise NotImplementedError("cas_update — esqueleto")

    def get_receipt(self, receipt_id: uuid.UUID) -> Optional[Receipt]:
        """
        Consulta idempotente de un recibo.
        TODO: leer de receipts / command_receipts.
        """
        raise NotImplementedError("get_receipt — esqueleto")

    def get_current_version(self, object_id: uuid.UUID) -> Optional[dict]:
        """
        Consulta sin efectos secundarios del estado actual.
        TODO: leer de version_states respetando RLS.
        """
        raise NotImplementedError("get_current_version — esqueleto")

    def _check_idempotency(self, idempotency_key: str, operation: str) -> Optional[dict]:
        """
        Comprueba si ya existe un recibo para esta clave.
        Debe llamarse al inicio de toda operación mutante.
        """
        # Placeholder: consultar tablas de recibos existentes
        return None

    def _insert_receipt(self, receipt: Receipt) -> None:
        """
        Inserta el recibo en la misma transacción.
        Debe usar las tablas receipts / command_receipts ya existentes.
        """
        # Placeholder
        pass

    def _ensure_not_suppressed(self, object_id: uuid.UUID) -> None:
        """
        Verifica que el objeto no tenga tombstone activo ni watermark inconsistente.
        Lanza error SUPPRESSED si corresponde.
        """
        # Placeholder: consultar tombstones y suppression_watermark
        pass


# Ejemplo de uso (no ejecutable sin conexión real)
if __name__ == "__main__":
    print("VersioningAdapter skeleton — F02.4 #04")
    print("Contrato: v0.1.1-draft")
    print("Estado: esqueleto, sin pruebas ejecutadas")
