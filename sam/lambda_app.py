"""The demo service as a Lambda function: same handler, capture wrapper, capsule to logs/S3."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from btm.capture import CapturedError, capture_call  # noqa: E402
from btm.cloud import MARKER  # noqa: E402
from demo.clients import PricingClient  # noqa: E402
from demo.handler import handle_order  # noqa: E402

APP = "demo-orders"
HANDLER_REF = "demo.handler:handle_order"
BUCKET = os.environ.get("CAPSULE_BUCKET", "")
THRESHOLD = int(os.environ.get("CAPSULE_THRESHOLD_BYTES", "4096"))


def _response(status, payload):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }


def emit(capsule, s3_client=None):
    """One line per capsule. Small ones inline, large ones in S3 with a pointer."""
    body = json.dumps(capsule, sort_keys=True)
    if len(body.encode("utf-8")) > THRESHOLD and BUCKET:
        if s3_client is None:
            import boto3
            s3_client = boto3.client("s3")
        key = "capsules/%s.json" % capsule["capsule_id"]
        s3_client.put_object(Bucket=BUCKET, Key=key, Body=body.encode("utf-8"),
                             ContentType="application/json")
        print(MARKER + json.dumps({"capsule_id": capsule["capsule_id"], "bucket": BUCKET, "s3_key": key}),
              flush=True)
        return {"capsule_id": capsule["capsule_id"], "bucket": BUCKET, "s3_key": key}
    print(MARKER + body, flush=True)
    return capsule


def handler(event, context):
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "invalid json"})

    request = {
        "method": (event.get("requestContext") or {}).get("http", {}).get("method", "POST"),
        "path": event.get("rawPath", "/orders"),
        "headers": {k.lower(): v for k, v in (event.get("headers") or {}).items()},
        "body": body,
    }
    try:
        result = capture_call(handle_order, request, app=APP, handler_ref=HANDLER_REF,
                              clients={"pricing": PricingClient()})
    except CapturedError as captured:
        emit(captured.capsule)
        capsule_id = captured.capsule_id
        return _response(500, {
            "error": "%s: %s" % (type(captured.original).__name__, captured.original),
            "capsule_id": capsule_id,
            "replay_with": "btm pull %s --log-group $LOG_GROUP && btm replay %s" % (capsule_id, capsule_id),
        })
    return _response(200, result)
