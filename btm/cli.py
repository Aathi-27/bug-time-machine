"""btm: list, inspect and replay crash capsules."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

from . import capsule as capsule_mod
from . import cloud as cloud_mod
from . import replay as replay_mod


def _print_capsule(cap: dict) -> None:
    request = cap.get("request", {})
    print("capsule   %s   (%s)" % (cap["capsule_id"], cap.get("created_at", "?")))
    print("app       %s   handler %s" % (cap["app"]["name"], cap["app"]["handler"]))
    print("request   %s %s" % (request.get("method", "?"), request.get("path", "?")))
    print("body      %s" % json.dumps(request.get("body"), sort_keys=True))
    report = cap.get("scrub_report", {})
    print("scrubbed  %d field(s) %s" % (report.get("fields", 0), report.get("by_kind", {})))
    print("downstream %d recorded call(s): %s" % (
        len(cap.get("downstream", [])),
        ", ".join("%s.%s" % (c["service"], c["operation"]) for c in cap.get("downstream", [])) or "none",
    ))
    err = cap["error"]
    print("error     %s: %s" % (err["type"], err["message"]))
    for frame in err.get("frames", []):
        print("          at %s" % frame)


def cmd_list(args) -> int:
    ids = capsule_mod.list_ids()
    if not ids:
        print("no capsules yet")
        return 0
    for cid in ids:
        cap = capsule_mod.load(cid)
        print("%s  %-22s %s: %s" % (cid, cap["app"]["name"], cap["error"]["type"], cap["error"]["message"]))
    return 0


def cmd_show(args) -> int:
    _print_capsule(capsule_mod.load(args.capsule_id))
    return 0


def _in_container(capsule_id: str) -> int:
    runtime = shutil.which("finch") or shutil.which("docker")
    if not runtime:
        print("no container runtime found: install Finch (https://runfinch.com) or Docker", file=sys.stderr)
        return 3
    image = "btm-replay:local"
    build = subprocess.run([runtime, "build", "-t", image, "."], check=False)
    if build.returncode != 0:
        print("image build failed", file=sys.stderr)
        return build.returncode
    run = subprocess.run(
        [runtime, "run", "--rm", "-v", "%s:/app/capsules" % capsule_mod.capsule_dir().resolve(),
         image, "replay", capsule_id],
        check=False,
    )
    return run.returncode


def cmd_replay(args) -> int:
    if args.container:
        return _in_container(args.capsule_id)
    cap = capsule_mod.load(args.capsule_id)
    _print_capsule(cap)
    print("")
    outcome = replay_mod.replay(cap)
    if outcome.get("diverged"):
        print("DIVERGED  %s" % outcome["error"])
        print("calls used %d of %d recorded" % (outcome["calls_used"], outcome["calls_recorded"]))
        return 2
    if outcome["reproduced"]:
        print("REPRODUCED  %s" % outcome["error"])
        print("same failure, on this machine, from the capsule alone.")
        print("calls used %d of %d recorded" % (outcome["calls_used"], outcome["calls_recorded"]))
        if args.verbose:
            print(outcome.get("traceback", ""))
        return 0
    print("NOT REPRODUCED  %s" % (outcome.get("error") or outcome.get("note")))
    print("expected %s" % outcome.get("expected", "a crash"))
    return 1


def cmd_pull(args) -> int:
    path, capsule = cloud_mod.pull(
        args.capsule_id,
        log_group=args.log_group,
        region=args.region,
        bucket=args.bucket,
        since_hours=args.since_hours,
    )
    print("pulled %s from %s -> %s" % (capsule["capsule_id"], args.log_group, path))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="btm", description="Bug Time Machine: replay a crash from a capsule.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list capsules")
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="show one capsule")
    p_show.add_argument("capsule_id")
    p_show.set_defaults(func=cmd_show)

    p_replay = sub.add_parser("replay", help="replay one capsule locally")
    p_replay.add_argument("capsule_id")
    p_replay.add_argument("--container", action="store_true", help="replay inside Finch/Docker")
    p_replay.add_argument("--verbose", action="store_true", help="print the reproduced traceback")
    p_replay.set_defaults(func=cmd_replay)

    p_pull = sub.add_parser("pull", help="fetch a capsule from CloudWatch Logs / S3")
    p_pull.add_argument("capsule_id")
    p_pull.add_argument("--log-group", required=True)
    p_pull.add_argument("--region", default=None)
    p_pull.add_argument("--bucket", default=None)
    p_pull.add_argument("--since-hours", type=float, default=24)
    p_pull.set_defaults(func=cmd_pull)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
