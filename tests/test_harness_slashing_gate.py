"""Slashing broadcast gate: invalid validation alone never signs/sends.

All chain interaction is mocked; no live transaction is possible here.
web3 is stubbed so the suite runs without the dependency installed.
"""
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Stub web3 before importing harness (harness does `from web3 import Web3`).
_web3_stub = types.ModuleType("web3")
_web3_stub.Web3 = MagicMock(name="Web3")
sys.modules.setdefault("web3", _web3_stub)

import harness  # noqa: E402

OFFENDER = "0x" + "11" * 20
TELEMETRY = {"expected_root": "0x" + "aa" * 32, "claimed_root": "0x" + "bb" * 32}


def make_harness(dry_run=True):
    """Harness with every chain call mocked."""
    with patch.object(harness, "Web3") as mock_web3, \
            patch.object(harness, "AntiSystemEngine") as mock_engine:
        w3 = mock_web3.return_value
        w3.to_checksum_address.side_effect = lambda a: a
        w3.eth.account.from_key.return_value.address = "0x" + "22" * 20
        w3.eth.get_transaction_count.return_value = 0
        w3.eth.gas_price = 1
        w3.eth.chain_id = 1
        signed = MagicMock()
        signed.raw_transaction = b"\x00"
        w3.eth.account.sign_transaction.return_value = signed
        w3.eth.send_raw_transaction.return_value = b"\x01" * 32
        w3.to_hex.return_value = "0x" + "01" * 32
        engine = mock_engine.return_value
        engine.process_id = "test-process"
        h = harness.CRARuntimeHarness(
            process_id="test-process", cycle_limit=100,
            rpc_url="http://localhost:0", contract_address=OFFENDER,
            private_key="test-only-not-a-real-key", dry_run=dry_run,
        )
    return h


class SlashingGateTests(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop(harness.BROADCAST_ENABLE_ENV, None)
        self.addCleanup(self._env.stop)

    def assert_not_sent(self, h):
        h.w3.eth.account.sign_transaction.assert_not_called()
        h.w3.eth.send_raw_transaction.assert_not_called()

    def test_default_dry_run_never_signs_or_sends(self):
        h = make_harness()  # dry_run defaults to True
        result = h.trigger_autonomous_financial_slashing(OFFENDER, TELEMETRY, "ART-1")
        self.assertEqual(result["status"], "dry_run")
        self.assertFalse(result["broadcast"])
        self.assert_not_sent(h)

    def test_invalid_validation_alone_never_broadcasts(self):
        h = make_harness(dry_run=False)  # even with dry-run off
        h.engine.process.return_value = (False, dict(TELEMETRY, status="DIVERGENCE_HALT"))
        batch = [{"message": {"seq": 1}, "override_root": TELEMETRY["claimed_root"], "cycles": 450}]
        result = h.run_harness_suite(batch, OFFENDER)  # no approval, no env gate
        self.assertFalse(result["broadcast"])
        self.assert_not_sent(h)

    def test_approval_without_env_gate_does_not_send(self):
        h = make_harness(dry_run=False)
        result = h.trigger_autonomous_financial_slashing(
            OFFENDER, TELEMETRY, "ART-2", approved=True)
        self.assertEqual(result["reason"], "broadcast_env_disabled")
        self.assert_not_sent(h)

    def test_env_gate_without_approval_does_not_send(self):
        os.environ[harness.BROADCAST_ENABLE_ENV] = "1"
        h = make_harness(dry_run=False)
        result = h.trigger_autonomous_financial_slashing(OFFENDER, TELEMETRY, "ART-3")
        self.assertEqual(result["reason"], "not_approved")
        self.assert_not_sent(h)

    def test_dry_run_overrides_approval_and_env_gate(self):
        os.environ[harness.BROADCAST_ENABLE_ENV] = "true"
        h = make_harness(dry_run=True)
        result = h.trigger_autonomous_financial_slashing(
            OFFENDER, TELEMETRY, "ART-4", approved=True)
        self.assertEqual(result["reason"], "dry_run")
        self.assert_not_sent(h)

    def test_explicit_approval_plus_env_gate_sends_once_mocked(self):
        os.environ[harness.BROADCAST_ENABLE_ENV] = "1"
        h = make_harness(dry_run=False)
        result = h.trigger_autonomous_financial_slashing(
            OFFENDER, TELEMETRY, "ART-5", approved=True)
        self.assertTrue(result["broadcast"])
        h.w3.eth.account.sign_transaction.assert_called_once()
        h.w3.eth.send_raw_transaction.assert_called_once()


if __name__ == "__main__":
    unittest.main()
