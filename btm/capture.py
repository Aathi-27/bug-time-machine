"""Record what a request did, and write a capsule when it crashes."""
from __future__ import annotations

import copy
import os
import platform
import sys
import traceback
from typing import Any, Callable

from . import capsule as capsule_mod


class CapturedError(Exception):
    """The handler crashed; a capsule was written. Carries the original error."""

    def __init__(self, original: BaseException, capsule: dict, path):
        super().__init__(str(original))
        self.original = original
        self.capsule = capsule
        self.path = path

    @property
    def capsule_id(self) -> str:
        return self.capsule["capsule_id"]


class Recorder:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def wrap(self, service: str, inner: Any) -> "RecordingProxy":
        return RecordingProxy(self, service, inner)


class RecordingProxy:
    """Passes calls through to a real client and records what came back."""

    def __init__(self, recorder: Recorder, service: str, inner: Any) -> None:
        self._recorder = recorder
        self._service = service
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def call(*args, **kwargs):
            entry = {
                "call": len(self._recorder.calls) + 1,
                "service": self._service,
                "operation": name,
                "params": {"args": list(args), "kwargs": dict(kwargs)},
            }
            try:
                response = attr(*args, **kwargs)
            except BaseException as exc:  # a failed downstream call is part of the story
                entry.update({"ok": False, "error": {"type": type(exc).__name__, "message": str(exc)}})
                self._recorder.calls.append(entry)
                raise
            entry.update({"ok": True, "response": response})
            self._recorder.calls.append(entry)
            return response

        return call


def _frames(exc: BaseException) -> list[str]:
    out = []
    for frame in traceback.extract_tb(exc.__traceback__):
        if "/btm/" in frame.filename:
            continue
        out.append("%s:%d in %s" % (os.path.basename(frame.filename), frame.lineno, frame.name))
    return out


def capture_call(
    handler: Callable[[dict, dict], Any],
    request: dict,
    *,
    app: str,
    handler_ref: str,
    clients: dict[str, Any] | None = None,
    directory=None,
    git_commit: str | None = None,
) -> Any:
    """Run handler(request, ctx). On a crash, write a capsule and raise CapturedError."""
    recorder = Recorder()
    wrapped = {name: recorder.wrap(name, client) for name, client in (clients or {}).items()}
    ctx = {"clients": wrapped, "env": {name: None for name in os.environ}}
    try:
        return handler(request, ctx)
    except BaseException as exc:
        scrubber = capsule_mod.Scrubber()
        capsule = {
            "version": capsule_mod.CAPSULE_VERSION,
            "capsule_id": capsule_mod.new_id(),
            "created_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()),
            "app": {"name": app, "handler": handler_ref, "git_commit": git_commit},
            "runtime": {"python": sys.version.split()[0], "platform": platform.platform()},
            "request": scrubber.scrub(copy.deepcopy(request)),
            "env": {"names": sorted(os.environ), "values": "not recorded"},
            "downstream": scrubber.scrub(copy.deepcopy(recorder.calls)),
            "error": {
                "type": type(exc).__name__,
                "message": str(exc),
                "frames": _frames(exc),
                "traceback": "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            },
            "replay": {"handler": handler_ref, "downstream": "recorded"},
            "scrub_report": scrubber.report(),
        }
        path = capsule_mod.save(capsule, directory)
        raise CapturedError(exc, capsule, path) from exc
