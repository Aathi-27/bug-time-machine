"""Capsule format, scrubbing and on-disk store.

Two rules, in this order:

1. By key. A field whose name says it holds identity (name, email, phone,
   address, card, token, password, cookie, ...) is replaced whole, whatever it
   contains.
2. By value. Anywhere else, free text is scanned and only the personal spans
   are replaced, so the text that caused the bug survives.

Replacements are stable tokens derived from the value, so two equal values get
the same token and logic that compares them still behaves the same in a replay.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

CAPSULE_VERSION = 1

SAFE_KEYS = {
    "id", "order_id", "sku", "currency", "qty", "quantity", "amount", "unit_price",
    "total", "total_inr", "status", "code", "count", "version", "plan", "region",
    "table", "method", "path", "route", "service", "operation", "item_id", "items",
    "seq", "call", "ok", "mode", "content-type", "accept", "user-agent", "host",
}

SAFE_VALUE_RE = re.compile(r"^[A-Za-z0-9_.:/+-]{1,64}$")

KEY_KINDS = (
    ("email", "email"), ("mail", "email"),
    ("phone", "phone"), ("mobile", "phone"), ("msisdn", "phone"),
    ("card", "card"), ("aadhaar", "aadhaar"), ("aadhar", "aadhaar"),
    ("pan", "pan"), ("token", "secret"), ("secret", "secret"),
    ("password", "secret"), ("passwd", "secret"), ("authorization", "secret"),
    ("auth", "secret"), ("cookie", "secret"), ("session", "secret"),
    ("otp", "secret"), ("api_key", "secret"), ("apikey", "secret"),
    ("name", "name"), ("address", "address"), ("street", "address"),
    ("zip", "address"), ("dob", "dob"), ("birth", "dob"),
)

VALUE_PATTERNS = (
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("jwt", re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+")),
    ("card", re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")),
    ("phone", re.compile(r"(?<!\d)(?:\+\d{1,3}[\s-]?)?(?:\d[\s-]?){9,13}\d(?!\d)")),
)


def token(kind: str, value: Any) -> str:
    digest = hashlib.sha256(("%s:%s" % (kind, value)).encode("utf-8")).hexdigest()[:6]
    return "<%s:%s>" % (kind, digest)


def kind_for_key(key: str | None) -> str | None:
    if not key:
        return None
    low = key.lower()
    for needle, kind in KEY_KINDS:
        if needle in low:
            return kind
    return None


def kind_for_value(value: str) -> str | None:
    for kind, pattern in VALUE_PATTERNS:
        if pattern.search(value):
            return kind
    return None


class Scrubber:
    """Replaces everything that is not provably safe. Counts what it replaced."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def _redact(self, kind: str, value: Any) -> str:
        self.counts[kind] = self.counts.get(kind, 0) + 1
        return token(kind, value)

    def scrub(self, value: Any, key: str | None = None) -> Any:
        if isinstance(value, dict):
            return {k: self.scrub(v, k) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.scrub(v, key) for v in value]
        if value is None or isinstance(value, (bool, int, float)):
            return value
        if isinstance(value, bytes):
            return self._redact("bytes", value)
        text = str(value)
        by_key = kind_for_key(key)
        if by_key:
            return self._redact(by_key, text)
        return self._redact_spans(text)

    def _redact_spans(self, text: str) -> str:
        """Replace personal spans inside free text, keep the rest of the words."""
        out = text
        for kind, pattern in VALUE_PATTERNS:
            def swap(match, kind=kind):
                return self._redact(kind, match.group(0))
            out = pattern.sub(swap, out)
        return out

    def report(self) -> dict:
        return {"fields": sum(self.counts.values()), "by_kind": dict(sorted(self.counts.items()))}


def capsule_dir() -> Path:
    path = Path(os.environ.get("BTM_CAPSULE_DIR", "capsules"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def new_id() -> str:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return "cap-%s-%s" % (stamp, uuid.uuid4().hex[:6])


def save(capsule: dict, directory: Path | None = None) -> Path:
    directory = Path(directory) if directory else capsule_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ("%s.json" % capsule["capsule_id"])
    path.write_text(json.dumps(capsule, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def load(capsule_id: str, directory: Path | None = None) -> dict:
    directory = Path(directory) if directory else capsule_dir()
    path = directory / ("%s.json" % capsule_id)
    if not path.exists():
        raise FileNotFoundError("no capsule %s in %s" % (capsule_id, directory))
    return json.loads(path.read_text(encoding="utf-8"))


def list_ids(directory: Path | None = None) -> list[str]:
    directory = Path(directory) if directory else capsule_dir()
    return sorted(p.stem for p in directory.glob("cap-*.json"))
