"""python -m quantbridge [screen|brief|serve|export|tool]"""

import argparse
import sys
import sqlite3
from datetime import datetime
from .decision_brief import summarize_snapshot, screen_value
from .replay import replay
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .screen import TOOL, screen
from .feed import SLOTS

DOCS = Path(__file__).resolve().parent.parent / "docs"


class Handler(BaseHTTPRequestHandler):
    def send(self, data, code=200, mime="application/json"):
        payload = (
            data
            if isinstance(data, bytes)
            else json.dumps(data, allow_nan=False).encode()
        )
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        files = {
            "/style.css": ("style.css", "text/css"),
            "/app.js": ("app.js", "text/javascript"),
            "/": ("index.html", "text/html"),
            "/replay.js": ("replay.js", "text/javascript"),
        }
        if self.path == "/tool":
            self.send(TOOL)
        elif self.path in files:
            name, mime = files[self.path]
            self.send((DOCS / name).read_bytes(), mime=mime)
        else:
            self.send({"error": "Not found"}, 404)

    def do_POST(self):
        if self.path != "/screen":
            return self.send({"error": "Not found"}, 404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError("Expected 1 to 4096 bytes")
            result = screen(json.loads(self.rfile.read(length)))
        except BlockingIOError:
            return self.send({"error": "Busy"}, 503)
        except (TypeError, ValueError, OverflowError, RecursionError) as exc:
            return self.send({"error": str(exc)}, 400)
        self.send(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=["screen", "brief", "serve", "export", "tool"],
        default="screen",
        nargs="?",
    )
    parser.add_argument("--params", default="{}", help="JSON tool arguments")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--where", nargs=3, action="append", metavar=("FIELD", "OP", "VALUE")
    )
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--as-of", type=datetime.fromisoformat)
    args = parser.parse_args()
    if (args.data_dir or args.as_of or args.where) and args.action != "screen":
        parser.error("Local input options require screen")
    if args.action == "brief":
        print(json.dumps(summarize_snapshot(json.load(sys.stdin)), indent=2))
        return
    if args.action == "serve":
        with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
            print(f"Open http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
    elif args.action == "export":
        frames = [replay(i) for i in range(1, SLOTS + 1)]
        output = json.dumps(frames, separators=(",", ":"), allow_nan=False)
        (DOCS / "replay.js").write_bytes(("const frames=" + output + ";\n").encode())
    elif args.action == "tool":
        print(json.dumps(TOOL, indent=2))
    else:
        try:
            params = json.loads(args.params)
            if args.where:
                params["conditions"] = [
                    dict(field=f, op=o, value=screen_value(f, v))
                    for f, o, v in args.where
                ]
            print(
                json.dumps(
                    screen(params, folder=args.data_dir, now=args.as_of), indent=2
                )
            )
        except (TypeError, ValueError, OverflowError, sqlite3.Error, OSError) as exc:
            parser.error(str(exc))


if __name__ == "__main__":
    main()
