"""Fast contract smoke tests; the PostgreSQL matrix is run separately."""
import unittest
from unittest.mock import MagicMock
from uuid import UUID

from versioning_adapter import VersioningAdapter, VersioningError, _digest, _json


class AdapterContract(unittest.TestCase):
    def test_canonical_fingerprint(self):
        self.assertEqual(_digest(_json({"b":[1,2],"a":"é"})), _digest(_json({"a":"é","b":[1,2]})))
        self.assertNotEqual(_digest(_json({"b":[1,2]})), _digest(_json({"b":[2,1]})))

    def test_invalid_canonical_inputs(self):
        for value in ({1:"wrong-key"}, {"a":float("nan")}, object()):
            with self.subTest(value=value),self.assertRaises(VersioningError) as result:
                _json(value)
            self.assertEqual(result.exception.code,"INVALID_INPUT")

    def test_byte_content_round_trips(self):
        import base64
        payload = b"\xff\x00\x99"
        envelope = VersioningAdapter._content(payload)
        self.assertEqual(envelope["f024_content"],"base64")
        self.assertEqual(base64.b64decode(envelope["data"],validate=True),payload)

    def test_no_authenticated_context_no_adapter(self):
        with self.assertRaises(ValueError):
            VersioningAdapter(MagicMock(),"","fixture")

    def test_invalid_idempotency_key_does_not_open_transaction(self):
        connection=MagicMock()
        a=VersioningAdapter(connection,"actor","fixture")
        with self.assertRaises(VersioningError) as result:
            a.cas_update(UUID(int=1),1,{},"")
        self.assertEqual(result.exception.code,"INVALID_INPUT")
        connection.transaction.assert_not_called()

    def test_scope_mismatch_fails_before_any_mutation(self):
        connection=MagicMock()
        connection.cursor.return_value.__enter__.return_value.execute.return_value.fetchone.return_value={"project":"other"}
        a=VersioningAdapter(connection,"actor","fixture")
        with self.assertRaises(VersioningError) as result:
            a.cas_update(UUID(int=1),1,{},"one-key")
        self.assertEqual(result.exception.code,"AUTHORIZATION_DENIED")
        connection.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
