-- REV-01 — Inmutabilidad de recibos
-- F02.4 — Candidato objetivo v0.1.7-rc2
-- Fecha: 19 de diciembre de 2026
--
-- Objetivo: Impedir que los recibos en command_receipts puedan ser
-- modificados o eliminados una vez insertados.
--
-- Compatible con el esquema existente. No crea tablas nuevas.

-- 1. Función de protección
CREATE OR REPLACE FUNCTION a01_memory.prevent_receipt_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'Receipts are immutable (REV-01)'
    USING ERRCODE = 'P0001';
END;
$$;

-- 2. Trigger
DROP TRIGGER IF EXISTS trg_receipts_immutable ON a01_memory.command_receipts;

CREATE TRIGGER trg_receipts_immutable
  BEFORE UPDATE OR DELETE ON a01_memory.command_receipts
  FOR EACH ROW
  EXECUTE FUNCTION a01_memory.prevent_receipt_mutation();

-- 3. Revocación de privilegios (refuerzo)
-- Nota: ajustar el rol de aplicación según el entorno.
-- REVOKE UPDATE, DELETE ON a01_memory.command_receipts FROM PUBLIC;
-- GRANT INSERT, SELECT ON a01_memory.command_receipts TO a01_app_role;

-- 4. Comentario de documentación
COMMENT ON TRIGGER trg_receipts_immutable ON a01_memory.command_receipts
  IS 'REV-01: Prevents UPDATE and DELETE on receipts to guarantee immutability.';

-- Fin de REV-01
