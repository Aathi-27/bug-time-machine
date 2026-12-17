"""Tests for the capture, scrub and replay loop."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from btm import capsule as capsule_mod  # noqa: E402
from btm.capture import CapturedError, capture_call  # noqa: E402
from btm.replay import replay  # noqa: E402
from demo.clients import PricingClient  # noqa: E402
from demo.handler import handle_order  # noqa: E402

BAD = json.loads((ROOT / "demo/requests/order_bad_currency.json").read_text())
GOOD = json.loads((ROOT / "demo/requests/order_ok.json").read_text())
REQUEST = {"method": "POST", "path": "/orders",
           "headers": {"authorization": "Bearer super-secret-token", "content-type": "application/json"},
           "body": BAD}


def run(request, directory):
    return capture_call(handle_order, request, app="demo-orders",
                        handler_ref="demo.handler:handle_order",
                        clients={"pricing": PricingClient()}, directory=directory)


class ScrubTests(unittest.TestCase):
    def test_allowlisted_values_survive(self):
        scrubber = capsule_mod.Scrubber()
        out = scrubber.scrub({"currency": "XYZ", "order_id": "o-1002", "qty": 3})
        self.assertEqual(out, {"currency": "XYZ", "order_id": "o-1002", "qty": 3})
        self.assertEqual(scrubber.counts, {})

    def test_personal_data_is_replaced(self):
        scrubber = capsule_mod.Scrubber()
        out = scrubber.scrub({"email": "priya.raman@example.com", "phone": "+919876543210",
                              "name": "Priya Raman", "authorization": "Bearer abc"})
        self.assertTrue(out["email"].startswith("<email:"))
        self.assertTrue(out["phone"].startswith("<phone:"))
        self.assertTrue(out["name"].startswith("<name:"))
        self.assertTrue(out["authorization"].startswith("<secret:"))
        self.assertEqual(scrubber.counts["email"], 1)

    def test_pii_under_an_unexpected_key_is_still_caught(self):
        scrubber = capsule_mod.Scrubber()
        out = scrubber.scrub({"misc": "write to priya.raman@example.com"})
        self.assertNotIn("priya.raman", json.dumps(out))

    def test_same_value_gets_the_same_token(self):
        scrubber = capsule_mod.Scrubber()
        a = scrubber.scrub({"email": "x@y.com"})
        b = scrubber.scrub({"email": "x@y.com"})
        self.assertEqual(a["email"], b["email"])


class CaptureTests(unittest.TestCase):
    def test_crash_writes_a_capsule(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CapturedError) as ctx:
                run(REQUEST, tmp)
            capsule = ctx.exception.capsule
            self.assertEqual(capsule["error"]["type"], "UnknownCurrency")
            self.assertEqual(len(capsule["downstream"]), 3)
            self.assertEqual([c["operation"] for c in capsule["downstream"]],
                             ["get_price", "get_price", "fx_rate"])
            self.assertFalse(capsule["downstream"][-1]["ok"])
            self.assertEqual(len(list(Path(tmp).glob("cap-*.json"))), 1)
            self.assertEqual(capsule["env"]["values"], "not recorded")

    def test_no_personal_data_in_the_capsule_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CapturedError):
                run(REQUEST, tmp)
            raw = next(Path(tmp).glob("cap-*.json")).read_text()
            for secret in ("priya.raman@example.com", "9876543210", "98765 43210",
                           "Priya Raman", "super-secret-token"):
                self.assertNotIn(secret, raw)
            # The words that caused the bug survive, minus the identity in them.
            self.assertIn("leave at the door", raw)

    def test_success_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run({"method": "POST", "path": "/orders", "headers": {}, "body": GOOD}, tmp)
            self.assertEqual(result["order_id"], "o-1001")
            self.assertEqual(list(Path(tmp).glob("cap-*.json")), [])


class ReplayTests(unittest.TestCase):
    def _capsule(self, tmp, request=REQUEST):
        try:
            run(request, tmp)
        except CapturedError as exc:
            return exc.capsule
        raise AssertionError("expected a crash")

    def test_replay_reproduces_the_same_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = replay(self._capsule(tmp))
            self.assertTrue(outcome["reproduced"], outcome)
            self.assertEqual(outcome["calls_used"], 3)

    def test_replay_diverges_when_the_handler_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            capsule = self._capsule(tmp)
            capsule["downstream"] = capsule["downstream"][:1]
            outcome = replay(capsule)
            self.assertFalse(outcome["reproduced"])
            self.assertTrue(outcome["diverged"])

    def test_replay_confirms_a_fix(self):
        """After the bug is fixed, the same capsule reports that it no longer crashes."""
        import demo.handler as handler_mod

        def fixed(request, ctx):
            body = request["body"]
            if body["currency"] not in ("INR", "USD", "EUR"):
                return {"order_id": body["order_id"], "error": "unsupported currency"}
            return handler_mod.__dict__["_original"](request, ctx)

        with tempfile.TemporaryDirectory() as tmp:
            capsule = self._capsule(tmp)
            handler_mod._original = handler_mod.handle_order
            handler_mod.handle_order = fixed
            try:
                outcome = replay(capsule)
            finally:
                handler_mod.handle_order = handler_mod._original
            self.assertFalse(outcome["reproduced"])
            self.assertFalse(outcome["diverged"])
            self.assertIn("returned", outcome.get("note", ""))

    def test_capsule_alone_is_enough(self):
        """Replay reads only the capsule: no request fixture, no live client."""
        with tempfile.TemporaryDirectory() as tmp:
            capsule = self._capsule(tmp)
            stripped = json.loads(json.dumps(capsule))
            outcome = replay(stripped)
            self.assertTrue(outcome["reproduced"], outcome)


class CloudPullTests(unittest.TestCase):
    class FakeLogs:
        def __init__(self, messages):
            self.messages = messages

        def filter_log_events(self, **kwargs):
            return {"events": [{"message": m} for m in self.messages]}

    class FakeS3:
        def __init__(self, objects):
            self.objects = objects

        def get_object(self, Bucket, Key):
            import io
            return {"Body": io.BytesIO(self.objects[Key])}

    def test_pull_finds_the_capsule_line(self):
        from btm import cloud
        with tempfile.TemporaryDirectory() as tmp:
            capsule = {"capsule_id": "cap-x", "error": {"type": "E", "message": "m"}}
            logs = self.FakeLogs([
                "START RequestId: abc",
                "BTM_CAPSULE " + json.dumps({"capsule_id": "cap-other"}),
                "BTM_CAPSULE " + json.dumps(capsule),
            ])
            path, got = cloud.pull("cap-x", log_group="lg", directory=tmp,
                                   logs_client=logs, s3_client=self.FakeS3({}))
            self.assertEqual(got["capsule_id"], "cap-x")
            self.assertTrue(Path(path).exists())

    def test_pull_follows_an_s3_pointer(self):
        from btm import cloud
        with tempfile.TemporaryDirectory() as tmp:
            capsule = {"capsule_id": "cap-big", "request": {"body": {}}}
            logs = self.FakeLogs(["BTM_CAPSULE " + json.dumps(
                {"capsule_id": "cap-big", "bucket": "b", "s3_key": "capsules/cap-big.json"})])
            s3 = self.FakeS3({"capsules/cap-big.json": json.dumps(capsule).encode()})
            path, got = cloud.pull("cap-big", log_group="lg", directory=tmp,
                                   logs_client=logs, s3_client=s3)
            self.assertEqual(got["capsule_id"], "cap-big")

    def test_pull_reports_a_missing_capsule(self):
        from btm import cloud
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(LookupError):
                cloud.pull("cap-nope", log_group="lg", directory=tmp,
                           logs_client=self.FakeLogs(["BTM_CAPSULE " + json.dumps({"capsule_id": "cap-x"})]),
                           s3_client=self.FakeS3({}))


class ContainerPathTests(unittest.TestCase):
    """The container path, driven through a fake finch so the plumbing is checked."""

    def test_replay_in_a_container_uses_finch_build_then_run(self):
        import os
        from btm import cli

        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "calls.log"
            fake = Path(tmp) / "finch"
            fake.write_text("#!/bin/sh\necho \"$@\" >> %s\nexit 0\n" % log)
            fake.chmod(0o755)
            old_path = os.environ["PATH"]
            old_dir = os.environ.get("BTM_CAPSULE_DIR")
            os.environ["PATH"] = "%s:%s" % (tmp, old_path)
            os.environ["BTM_CAPSULE_DIR"] = tmp
            cwd = os.getcwd()
            os.chdir(tmp)
            try:
                code = cli._in_container("cap-123")
            finally:
                os.chdir(cwd)
                os.environ["PATH"] = old_path
                if old_dir is None:
                    os.environ.pop("BTM_CAPSULE_DIR", None)
                else:
                    os.environ["BTM_CAPSULE_DIR"] = old_dir
            self.assertEqual(code, 0)
            calls = log.read_text().strip().splitlines()
            self.assertEqual(calls[0], "build -t btm-replay:local .")
            self.assertIn("run --rm", calls[1])
            self.assertIn("%s:/app/capsules" % tmp, calls[1])
            self.assertTrue(calls[1].endswith("btm-replay:local replay cap-123"))


if __name__ == "__main__":
    unittest.main()
