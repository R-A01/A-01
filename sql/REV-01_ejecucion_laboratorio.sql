-- REV-01 — Ejecución y evidencia en laboratorio
-- F02.4 — 19 de diciembre de 2026

\set ON_ERROR_STOP off

\i REV-01_receipts_immutability.sql

SELECT tgname, tgrelid::regclass
FROM pg_trigger
WHERE tgname = 'trg_receipts_immutable';

-- (resto del script de evidencia)
