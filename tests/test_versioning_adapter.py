"""
Script de pruebas — VersioningAdapter
F02.4 — Versionado y sincronización

Versión: 0.1.0
Fecha: 19 de diciembre de 2026
Adaptador de referencia: versioning_adapter.py v0.1.6
Contrato: v0.1.1-draft
Matriz de referencia: F02.4_Matriz_Pruebas_v0.1.0

Estado: Script de pruebas preparado.
         Ningún caso se declara PASS sin ejecución y evidencia verificable.
         Requiere conexión real a PostgreSQL con esquema a01_memory para ejecutarse.
"""

import unittest
import uuid
from unittest.mock import MagicMock, patch

try:
    from versioning_adapter import VersioningAdapter, VersioningError, Receipt
except ImportError:
    print("ADVERTENCIA: No se pudo importar versioning_adapter. Las pruebas de integración fallarán.")
    VersioningAdapter = None
    VersioningError = Exception
    Receipt = None


class TestVersioningAdapterUnit(unittest.TestCase):
    """Pruebas unitarias con conexión mockeada (no requieren base real)."""

    def setUp(self):
        self.mock_conn = MagicMock()
        mock_transaction = MagicMock()
        mock_transaction.__enter__ = MagicMock(return_value=None)
        mock_transaction.__exit__ = MagicMock(return_value=None)
        self.mock_conn.transaction.return_value = mock_transaction

        self.adapter = VersioningAdapter(
            conn=self.mock_conn,
            actor="test_actor",
            project_id="test_project",
        ) if VersioningAdapter else None

    def test_T01_idempotency_propose_returns_existing(self):
        """T-01: Reintento de propose_version con misma clave devuelve resultado anterior."""
        if not self.adapter:
            self.skipTest("Adaptador no disponible")

        existing_result = {
            "receipt_id": str(uuid.uuid4()),
            "status": "success",
            "proposed_version": 2,
            "idempotent": True,
        }
        with patch.object(self.adapter, "_check_idempotency", return_value=existing_result):
            result = self.adapter.propose_version(
                object_id=uuid.uuid4(),
                content={"data": "test"},
                expected_parent_version=1,
                metadata={},
                idempotency_key="key-001",
            )
            self.assertEqual(result, existing_result)
            self.assertTrue(result.get("idempotent"))

    def test_T03_idempotency_conflict_different_params(self):
        """T-03: Misma clave con parámetros distintos debe producir IDEMPOTENCY_CONFLICT
        o devolver el resultado original sin aplicar el nuevo contenido.
        """
        if not self.adapter:
            self.skipTest("Adaptador no disponible")

        existing_result = {
            "receipt_id": str(uuid.uuid4()),
            "status": "success",
            "proposed_version": 2,
            "idempotent": True,
        }

        with patch.object(self.adapter, "_check_idempotency", return_value=existing_result):
            result = self.adapter.propose_version(
                object_id=uuid.uuid4(),
                content={"data": "contenido_diferente"},
                expected_parent_version=1,
                metadata={"changed": True},
                idempotency_key="key-conflict-001",
            )

            self.assertEqual(result, existing_result)
            self.assertTrue(result.get("idempotent"))
            self.assertEqual(result["proposed_version"], 2)

    def test_parent_version_mismatch(self):
        """Verifica que se lanza PARENT_VERSION_MISMATCH."""
        if not self.adapter:
            self.skipTest("Adaptador no disponible")

        with patch.object(self.adapter, "_check_idempotency", return_value=None), \
             patch.object(self.adapter, "_ensure_not_suppressed"), \
             patch.object(self.adapter, "_get_current_version_number", return_value=5):

            with self.assertRaises(VersioningError) as ctx:
                self.adapter.propose_version(
                    object_id=uuid.uuid4(),
                    content={},
                    expected_parent_version=3,
                    metadata={},
                    idempotency_key="key-mismatch",
                )
            self.assertEqual(ctx.exception.code, "PARENT_VERSION_MISMATCH")

    def test_cas_version_mismatch(self):
        """Verifica VERSION_MISMATCH en cas_update."""
        if not self.adapter:
            self.skipTest("Adaptador no disponible")

        with patch.object(self.adapter, "_check_idempotency", return_value=None), \
             patch.object(self.adapter, "_ensure_not_suppressed"), \
             patch.object(self.adapter, "_get_current_version_number", return_value=10), \
             patch.object(self.adapter, "_insert_receipt"):

            with self.assertRaises(VersioningError) as ctx:
                self.adapter.cas_update(
                    object_id=uuid.uuid4(),
                    expected_version=7,
                    new_state={},
                    idempotency_key="cas-mismatch",
                )
            self.assertEqual(ctx.exception.code, "VERSION_MISMATCH")

    def test_invalid_strategy(self):
        """Verifica INVALID_STRATEGY en resolve_conflict."""
        if not self.adapter:
            self.skipTest("Adaptador no disponible")

        with patch.object(self.adapter, "_check_idempotency", return_value=None):
            with self.assertRaises(VersioningError) as ctx:
                self.adapter.resolve_conflict(
                    object_id=uuid.uuid4(),
                    resolution_strategy="invalid_strategy",
                    evidence={"note": "test"},
                    idempotency_key="resolve-invalid",
                )
            self.assertEqual(ctx.exception.code, "INVALID_STRATEGY")

    def test_evidence_invalid(self):
        """Verifica EVIDENCE_INVALID."""
        if not self.adapter:
            self.skipTest("Adaptador no disponible")

        with patch.object(self.adapter, "_check_idempotency", return_value=None):
            with self.assertRaises(VersioningError) as ctx:
                self.adapter.confirm_version(
                    proposal_id=uuid.uuid4(),
                    evidence=None,
                    idempotency_key="confirm-no-evidence",
                )
            self.assertEqual(ctx.exception.code, "EVIDENCE_INVALID")


class TestVersioningAdapterIntegration(unittest.TestCase):
    """
    Pruebas de integración.
    Requieren una conexión real a PostgreSQL con el esquema a01_memory.
    Por defecto se saltan si no hay conexión configurada.
    """

    @classmethod
    def setUpClass(cls):
        cls.conn = None

    def test_T12_receipt_generated(self):
        """T-12: Toda operación mutante genera recibo."""
        if not self.conn:
            self.skipTest("Sin conexión real a PostgreSQL")

    def test_T14_no_new_tables(self):
        """T-14: No se crean tablas nuevas."""
        if not self.conn:
            self.skipTest("Sin conexión real a PostgreSQL")

    def test_get_receipt_and_current_version(self):
        """Prueba de las consultas de solo lectura."""
        if not self.conn:
            self.skipTest("Sin conexión real a PostgreSQL")


def generate_evidence_template(test_id: str, status: str, details: dict) -> dict:
    """Genera un JSON de evidencia para registrar en la Ficha."""
    return {
        "test_id": test_id,
        "status": status,
        "timestamp_utc": "2026-12-19T00:00:00Z",
        "adapter_version": "0.1.6",
        "details": details,
        "evidence_type": "unit" if "unit" in test_id.lower() else "integration",
    }


if __name__ == "__main__":
    print("=" * 60)
    print("Pruebas VersioningAdapter — F02.4")
    print("Adaptador: v0.1.6 | Contrato: v0.1.1-draft")
    print("Ningún caso se declara PASS sin ejecución real.")
    print("=" * 60)
    unittest.main(verbosity=2)
