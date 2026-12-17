"""Replay a capsule locally: same handler, recorded downstream answers, no cloud."""
from __future__ import annotations

import copy
import importlib
import traceback
from typing import Any


class ReplayDivergence(Exception):
    """The handler asked for something the capsule never recorded."""


class ReplayClient:
    """Hands back recorded responses in the order they were recorded."""

    def __init__(self, calls: list[dict]) -> None:
        self.calls = calls
        self.cursor = 0

    def client(self, service: str) -> "ReplayService":
        return ReplayService(self, service)

    def next_for(self, service: str, operation: str) -> Any:
        if self.cursor >= len(self.calls):
            raise ReplayDivergence(
                "handler called %s.%s but the capsule has only %d recorded calls"
                % (service, operation, len(self.calls))
            )
        entry = self.calls[self.cursor]
        if entry["service"] != service or entry["operation"] != operation:
            raise ReplayDivergence(
                "call %d diverged: capsule has %s.%s, handler asked for %s.%s"
                % (self.cursor + 1, entry["service"], entry["operation"], service, operation)
            )
        self.cursor += 1
        if not entry.get("ok", True):
            error = entry.get("error", {})
            # Rebuild the recorded exception type so the replay fails the same way.
            exc_type = type(error.get("type", "DownstreamError"), (RuntimeError,), {})
            raise exc_type(error.get("message", ""))
        return copy.deepcopy(entry.get("response"))


class ReplayService:
    def __init__(self, client: ReplayClient, service: str) -> None:
        self._client = client
        self._service = service

    def __getattr__(self, name: str) -> Any:
        def call(*args, **kwargs):
            return self._client.next_for(self._service, name)

        return call


def load_handler(ref: str):
    module_name, _, attr = ref.partition(":")
    module = importlib.import_module(module_name)
    return getattr(module, attr)


def replay(capsule: dict) -> dict:
    handler = load_handler(capsule["replay"]["handler"])
    recorded = capsule.get("downstream", [])
    client = ReplayClient(recorded)
    ctx = {
        "clients": {name: client.client(name) for name in sorted({c["service"] for c in recorded})},
        "env": {name: None for name in capsule.get("env", {}).get("names", [])},
        "replay": True,
    }
    try:
        result = handler(capsule["request"], ctx)
    except ReplayDivergence as exc:
        return {"reproduced": False, "diverged": True, "error": str(exc),
                "calls_used": client.cursor, "calls_recorded": len(recorded)}
    except BaseException as exc:
        expected = capsule["error"]
        same = type(exc).__name__ == expected["type"] and str(exc) == expected["message"]
        return {
            "reproduced": same,
            "diverged": False,
            "error": "%s: %s" % (type(exc).__name__, exc),
            "expected": "%s: %s" % (expected["type"], expected["message"]),
            "calls_used": client.cursor,
            "calls_recorded": len(recorded),
            "traceback": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
        }
    return {"reproduced": False, "diverged": False, "error": None,
            "note": "handler returned %r instead of crashing" % (result,),
            "calls_used": client.cursor, "calls_recorded": len(recorded)}
