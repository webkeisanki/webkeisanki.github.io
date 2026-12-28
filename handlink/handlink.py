#!/usr/bin/env python3
"""HandLink client — stateless, stdlib only.

Design contract (see ../DESIGN.md): the phone runs a resident HTTP server
at a fixed Tailscale address. This client keeps NOTHING between calls:
no daemon, no socket reuse, no session. Every command opens one fresh
HTTP connection, sends one request with the token header, prints the
result, and exits. Restart this process, switch the AI model driving it,
or move to another machine entirely — the next call works exactly the
same, because there is no connection state to lose.

Config (environment variables only; the token is never a CLI argument,
so it does not land in shell history or process lists):

  HANDLINK_URL    e.g. http://100.x.y.z:8766   (the phone's Tailscale IP)
  HANDLINK_TOKEN  the token shown on the HandLink app screen on the phone

Pairing is one-time: the token is stored on the phone and survives
reboots and in-place app updates, so set these two variables once and
keep using them as-is. There is no re-pairing step; the token only
changes if the owner explicitly regenerates it in the app.

Usage:
  python3 handlink.py status
  python3 handlink.py tree
  python3 handlink.py screenshot [out.jpg]     # default: screenshot.jpg
  python3 handlink.py tap X Y
  python3 handlink.py swipe X1 Y1 X2 Y2 [duration_ms]
  python3 handlink.py type "text to type into the focused field"
  python3 handlink.py open <package.name>
  python3 handlink.py global home|back|recents|notifications|quick_settings|power|lock|wake

Exit codes: 0 = phone answered ok:true (or the GET succeeded),
1 = phone answered an error / HTTP error, 2 = config or usage error,
3 = network error (phone unreachable — check Tailscale on both sides).
Mutating calls are never auto-retried: if the network dies mid-call the
outcome is unknown; check `status` / `tree` before repeating.
"""
import json
import os
import sys
import urllib.error
import urllib.request

TIMEOUT = 20


def config():
    url = os.environ.get("HANDLINK_URL", "").rstrip("/")
    token = os.environ.get("HANDLINK_TOKEN", "")
    if not url or not token:
        print("error: set HANDLINK_URL and HANDLINK_TOKEN environment variables",
              file=sys.stderr)
        sys.exit(2)
    return url, token


def request(method, path, payload=None):
    url, token = config()
    data = None
    headers = {"X-HandLink-Token": token}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, resp.headers.get_content_type(), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, "application/json", e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        print(f"error: cannot reach the phone ({e}). "
              "Check: phone on, HandLink running, Tailscale connected on both sides.",
              file=sys.stderr)
        sys.exit(3)


def call(method, path, payload=None):
    status, _ctype, body = request(method, path, payload)
    try:
        out = json.loads(body)
    except ValueError:
        print(f"error: HTTP {status}, non-JSON response", file=sys.stderr)
        sys.exit(1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(0 if status == 200 and out.get("ok") else 1)


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    cmd = a[0]
    if cmd == "status":
        call("GET", "/status")
    elif cmd == "tree":
        call("GET", "/tree")
    elif cmd == "screenshot":
        out_path = a[1] if len(a) > 1 else "screenshot.jpg"
        status, _ctype, body = request("GET", "/screenshot")
        if status != 200:
            print(f"error: HTTP {status}: {body[:200]!r}", file=sys.stderr)
            sys.exit(1)
        with open(out_path, "wb") as f:
            f.write(body)
        print(json.dumps({"ok": True, "saved": out_path, "bytes": len(body)}))
    elif cmd == "tap" and len(a) == 3:
        call("POST", "/tap", {"x": float(a[1]), "y": float(a[2])})
    elif cmd == "swipe" and len(a) in (5, 6):
        payload = {"x1": float(a[1]), "y1": float(a[2]),
                   "x2": float(a[3]), "y2": float(a[4])}
        if len(a) == 6:
            payload["duration_ms"] = int(a[5])
        call("POST", "/swipe", payload)
    elif cmd == "type" and len(a) == 2:
        call("POST", "/type", {"text": a[1]})
    elif cmd == "open" and len(a) == 2:
        call("POST", "/open_app", {"package": a[1]})
    elif cmd == "global" and len(a) == 2:
        call("POST", "/global", {"action": a[1]})
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
