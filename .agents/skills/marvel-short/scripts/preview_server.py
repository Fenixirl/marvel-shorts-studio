#!/usr/bin/env python3
import argparse
import functools
import http.server
import os
import socketserver


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Marvel Short Preview</title>
<style>
  body { margin:0; background:#0b0b0d; color:#fff; font-family:system-ui,sans-serif;
         display:flex; flex-direction:column; align-items:center; justify-content:center;
         min-height:100vh; padding:16px; box-sizing:border-box; }
  video { max-height:78vh; max-width:100%; border-radius:14px; background:#000;
          box-shadow:0 12px 40px rgba(0,0,0,.7); }
  a.btn { margin-top:16px; padding:12px 24px; border-radius:999px; background:#e62429;
          color:#fff; text-decoration:none; font-weight:700; font-size:15px; }
</style>
</head>
<body>
  <video src="final_short.mp4" controls autoplay loop playsinline></video>
  <a class="btn" href="final_short.mp4" download="marvel_short.mp4">Download MP4</a>
</body>
</html>
"""


class ReusableThreadingTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dir", default="work")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args()

    os.makedirs(args.dir, exist_ok=True)
    with open(os.path.join(args.dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(HTML)

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=args.dir)
    with ReusableThreadingTCPServer(("0.0.0.0", args.port), handler) as httpd:
        print(f"Preview running at http://localhost:{args.port}")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
