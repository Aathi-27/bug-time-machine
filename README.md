# Bug Time Machine

A crash report tells you a request failed. It does not tell you what the request was, what the service answered on the way, or how to make it happen again. So the bug lives on a machine nobody can reach, and "works on my machine" wins by default.

Bug Time Machine captures a **replay capsule** at the moment a request crashes, with the personal data stripped out, and replays that exact failure on your laptop with one command.

```
$ btm replay cap-20261217T065809Z-c4c7cc
REPRODUCED  UnknownCurrency: unsupported currency 'XYZ'
same failure, on this machine, from the capsule alone.
```

## What a capsule holds

- the request: method, path, headers and body, with identity fields replaced by stable tokens
- every downstream call the request made and the answer it got, in order
- the environment variable **names** (never values)
- the exception: type, message, the frames outside the library, and the traceback
- a scrub report: how many fields were replaced, by kind

A capsule is one JSON file. It is small enough to attach to a ticket.

## The scrubbing rule

1. **By key.** A field whose name says it holds identity (`name`, `email`, `phone`, `address`, `card`, `token`, `password`, `cookie`, `session`, ...) is replaced whole, whatever it contains.
2. **By value.** Everywhere else, free text is scanned and only the personal spans are replaced, so the words that caused the bug survive.

Replacements are stable tokens derived from the value (`<email:3875d1>`), so two equal values get the same token and logic that compares them behaves the same in a replay. The same email appearing in a body field and inside a note becomes the same token.

Known limit: a personal name typed inside free text, with no email, phone, card or token near it, is not detected. Structured fields are covered; prose is best effort.

## Run it

No dependencies, Python 3.10+.

```
git clone <this repo> && cd bug-time-machine
./demo/run_demo.sh
```

That starts a small order service, sends a normal order, sends one that crashes it, shows the capsule, replays the crash from the capsule alone, and greps the capsule for the personal data that went in.

By hand:

```
PORT=8099 python3 -m demo.app &
curl -s -X POST localhost:8099/orders -H 'content-type: application/json' \
  --data @demo/requests/order_bad_currency.json
python3 -m btm list
python3 -m btm show <capsule-id>
python3 -m btm replay <capsule-id> --verbose
```

Replay inside a container, so the crash comes back on a machine that has nothing installed:

```
finch build -t btm-replay:local .
finch run --rm -v "$PWD/capsules:/app/capsules" btm-replay:local replay <capsule-id>
```

`btm replay <id> --container` does the same thing and picks `finch` if it is on the path, `docker` otherwise.

## Pulling a capsule back from the cloud

When the capture wrapper runs on a deployed service, it prints one line per capsule: `BTM_CAPSULE <json>` for small ones, `BTM_CAPSULE {"capsule_id": ..., "s3_key": ...}` for large ones. Fetch it and replay it:

```
btm pull <capsule-id> --log-group /aws/lambda/btm-orders --region ap-south-1
btm replay <capsule-id>
```

`btm pull` scans the log group for the marker, follows the S3 pointer when there is one, and writes the capsule into your local `capsules/` directory. From there it is the same replay as the local demo.

## Use it in your own handler

```python
from btm.capture import CapturedError, capture_call

try:
    result = capture_call(
        handle_order,                      # your handler: (request, ctx) -> response
        request,                           # {"method", "path", "headers", "body"}
        app="orders",
        handler_ref="demo.handler:handle_order",   # how replay finds it again
        clients={"pricing": PricingClient()},      # anything it calls out to
    )
except CapturedError as captured:
    log.warning("capsule %s written", captured.capsule_id)
    raise
```

`ctx["clients"]` is what the handler is allowed to talk to. On the live path those are real clients, wrapped by a recorder; on replay they are the recorded answers, in order. A call the capsule never saw raises `ReplayDivergence` instead of quietly reaching the network.

## How replay works

1. Load the capsule.
2. Import the handler named in `replay.handler`.
3. Give it the scrubbed request and a client that hands back the recorded responses in order.
4. Compare the exception with the recorded one: same type and message means the crash is reproduced.

If the handler returns instead of crashing, the fix worked: the capsule is a regression test you did not have to write.

## Tests

```
python3 -m unittest discover -s tests -v
```

Fourteen tests cover the scrubber (allowlisted values survive, personal data does not, tokens are stable), capture (a capsule is written, no personal data reaches the file, success writes nothing), replay (the same failure comes back, a changed handler diverges, a fixed handler stops crashing), and the cloud pull (the marker line is found, an S3 pointer is followed, a missing capsule says so).

## Where AWS fits

The capture and replay core is pure Python, so it runs anywhere and costs nothing. The AWS half is what makes it useful on a real service, and it is deliberately small:

- **CloudWatch Logs** holds the capsule on the service side, keyed by request id, with a short retention.
- **S3** holds the larger capsules, with a pointer in the log line.
- **Lambda** is where the capture wrapper sits, as a layer.
- **SAM CLI** builds and runs the function locally; **Finch** gives replay a container to run in, so the crash comes back on a laptop that has nothing installed.
- **CloudWatch alarm** on errors can print the exact `btm replay` command for a fresh capsule.

The Lambda's function URL uses `AWS_IAM` auth: only a caller with SigV4 credentials from that account can invoke it, so the endpoint is not a public surface. For the demo that means `aws lambda invoke` with his own credentials, or a signed `curl --aws-sigv4` request, rather than a plain POST to a URL anyone could find.

Local replay needs no AWS account at all. That is the point: the expensive part (the environment) stops being the thing you have to reproduce.
