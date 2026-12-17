#!/usr/bin/env bash
# End to end: crash the app, get a capsule, replay the crash from the capsule alone.
set -u
cd "$(dirname "$0")/.."
export BTM_CAPSULE_DIR="${BTM_CAPSULE_DIR:-$PWD/capsules}"
mkdir -p "$BTM_CAPSULE_DIR"
PORT="${PORT:-8099}"

echo "== 1. start the demo service"
PORT=$PORT python3 -m demo.app >/tmp/btm-server.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null' EXIT
ready=""
for _ in $(seq 1 40); do
  if curl -fs "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q '"ok": *true'; then ready=1; break; fi
  sleep 0.25
done
if [ -z "$ready" ]; then echo "server did not start on port $PORT:"; cat /tmp/btm-server.log; exit 1; fi

echo
echo "== 2. a normal order"
curl -s -X POST "http://127.0.0.1:$PORT/orders" \
  -H 'content-type: application/json' -H 'authorization: Bearer real-user-token' \
  --data @demo/requests/order_ok.json; echo

echo
echo "== 3. the order that crashes it"
RESP=$(curl -s -X POST "http://127.0.0.1:$PORT/orders" \
  -H 'content-type: application/json' -H 'authorization: Bearer real-user-token' \
  --data @demo/requests/order_bad_currency.json)
echo "$RESP"
CAPSULE=$(printf '%s' "$RESP" | python3 -c 'import json,sys; print(json.load(sys.stdin)["capsule_id"])')

echo
echo "== 4. what the capsule holds"
python3 -m btm show "$CAPSULE"

echo
echo "== 5. replay it locally, from the capsule alone"
python3 -m btm replay "$CAPSULE"

echo
echo "== 6. proof the personal data never left the machine"
CAP="$BTM_CAPSULE_DIR/$CAPSULE.json"
for needle in "priya.raman@example.com" "9876543210" "Priya Raman" "real-user-token"; do
  hits=$(grep -c -- "$needle" "$CAP" || true)
  echo "  '$needle' in capsule: $hits hit(s)"
done
