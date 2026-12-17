"""Pull a capsule back from the cloud, so it can be replayed locally.

The service side writes one log line per capsule, starting with BTM_CAPSULE:
either the capsule itself (small ones) or a pointer to S3 (large ones).
"""
from __future__ import annotations

import json
import time

from . import capsule as capsule_mod

MARKER = "BTM_CAPSULE "


def _clients(region, logs_client, s3_client):
    if logs_client is None or s3_client is None:
        import boto3  # only needed for the cloud path
        logs_client = logs_client or boto3.client("logs", region_name=region)
        s3_client = s3_client or boto3.client("s3", region_name=region)
    return logs_client, s3_client


def find_line(logs_client, log_group: str, capsule_id: str, since_hours: float = 24):
    start = int((time.time() - since_hours * 3600) * 1000)
    response = logs_client.filter_log_events(
        logGroupName=log_group, startTime=start, filterPattern=MARKER.strip()
    )
    for event in response.get("events", []):
        message = event.get("message", "")
        at = message.find(MARKER)
        if at < 0:
            continue
        try:
            payload = json.loads(message[at + len(MARKER):].strip())
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and payload.get("capsule_id") == capsule_id:
            return payload
    return None


def pull(capsule_id: str, *, log_group: str, region: str | None = None, bucket: str | None = None,
         since_hours: float = 24, directory=None, logs_client=None, s3_client=None):
    logs_client, s3_client = _clients(region, logs_client, s3_client)
    payload = find_line(logs_client, log_group, capsule_id, since_hours)
    if payload is None:
        raise LookupError("no capsule %s in %s in the last %g hours" % (capsule_id, log_group, since_hours))
    if "s3_key" in payload:
        target_bucket = bucket or payload.get("bucket")
        if not target_bucket:
            raise LookupError("capsule %s lives in S3 but no bucket was given" % capsule_id)
        body = s3_client.get_object(Bucket=target_bucket, Key=payload["s3_key"])["Body"].read()
        payload = json.loads(body)
    path = capsule_mod.save(payload, directory)
    return path, payload
