"""Loopback-only inbox for explicitly captured development mail."""
import argparse
import html
import re
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", required=True)
    parser.add_argument("--port", type=int, default=8025)
    parser.add_argument("--app-url", default="http://localhost:5173")
    args = parser.parse_args()
    directory = Path(args.directory).resolve()
    origin = args.app_url.rstrip("/")
    if urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("The development inbox requires a loopback application URL")

    class Inbox(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.headers.get("Host") not in (f"localhost:{args.port}", f"127.0.0.1:{args.port}"):
                self.send_error(403)
                return
            if self.path != "/":
                self.send_error(404)
                return
            cards = []
            for path in sorted(directory.glob("*.eml"), key=lambda p: p.stat().st_mtime, reverse=True)[:100]:
                try:
                    if path.stat().st_size > 65536:
                        continue
                    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
                    body = message.get_body(preferencelist=("plain",))
                    content = body.get_content() if body else message.get_content()
                    links = re.findall(r"https?://[^\s<>]+", content)
                    safe_links = [link for link in links if link.startswith(origin + "/")
                                  and urlsplit(link).path in ("/verify", "/reset", "/invite")]
                    buttons = "".join(f'<p><a href="{html.escape(link, quote=True)}">Open secure link</a></p>'
                                      for link in safe_links)
                    cards.append(f"<article><h2>{html.escape(str(message['Subject']))}</h2>"
                                 f"<p>To: {html.escape(str(message['To']))}</p>{buttons}"
                                 f"<pre>{html.escape(content)}</pre></article>")
                except (OSError, ValueError, UnicodeError):
                    continue
            page = ("<!doctype html><meta charset=utf-8><meta name=referrer content=no-referrer>"
                    "<title>FINORA development inbox</title><style>"
                    "body{font:16px system-ui;max-width:760px;margin:40px auto;padding:0 16px;color:#203442}"
                    "article{border:1px solid #ccd7d8;border-radius:12px;padding:18px;margin:16px 0}"
                    "h2{font-size:18px}pre{white-space:pre-wrap;overflow-wrap:anywhere}a{color:#08765e}"
                    "</style><h1>FINORA development inbox</h1>"
                    "<p>Local capture only. No email is sent to external inboxes. <a href='/'>Refresh</a></p>"
                    + ("".join(cards) or "<p>No messages yet.</p>")).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(page)

    ThreadingHTTPServer(("127.0.0.1", args.port), Inbox).serve_forever()


if __name__ == "__main__":
    main()
