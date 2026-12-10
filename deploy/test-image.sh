#!/bin/bash
# Starts the site image against a stand-in backend and checks that pages load, the function key is added on the server,
# a key sent by a visitor is replaced, cookies are dropped, and streamed replies arrive piece by piece.
set -euo pipefail
IMAGE="$1"
trap 'kill "${BACKEND:-}" 2>/dev/null || true; docker logs gusteau-test 2>&1 | tail -20; docker rm -f gusteau-test >/dev/null 2>&1 || true' EXIT

python3 - <<'PY' &
import http.server, json, time
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        if self.path == "/api/stream":
            self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            for i in range(3):
                self.wfile.write(b"data: x\n\n"); self.wfile.flush(); time.sleep(1)
        else:
            self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"key": self.headers.get("x-functions-key"), "cookie": self.headers.get("cookie")}).encode())
http.server.ThreadingHTTPServer(("0.0.0.0", 9099), H).serve_forever()
PY
BACKEND=$!

docker run -d --name gusteau-test --add-host host.docker.internal:host-gateway -p 8085:8080 \
  -e BACKEND_ORIGIN=http://host.docker.internal:9099 -e BACKEND_FUNCTION_KEY=server-key "$IMAGE" >/dev/null
for _ in $(seq 1 20); do curl -fsS http://127.0.0.1:8085/healthz >/dev/null 2>&1 && break; sleep 1; done

curl -fsS http://127.0.0.1:8085/ | grep -q '<div id="root">'
curl -fsS http://127.0.0.1:8085/some/page | grep -q '<div id="root">'
reply=$(curl -fsS -H "x-functions-key: visitor-key" -H "Cookie: secret=1" http://127.0.0.1:8085/api/echo)
echo "$reply"
[ "$reply" = '{"key": "server-key", "cookie": null}' ]
first=$(curl -fsS -o /dev/null -w "%{time_starttransfer}" http://127.0.0.1:8085/api/stream)
echo "first streamed piece after $first s"
awk "BEGIN { exit !($first < 0.9) }"
echo "Image OK"
