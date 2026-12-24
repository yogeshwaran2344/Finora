"""Private, loopback-only Gmail SMTP setup for the Windows development launcher."""
import json
import secrets
import smtplib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from configure_gmail import configure_sender, restart_local

HOST = "127.0.0.1:8765"
TOKEN = secrets.token_urlsafe(32)
NONCE = secrets.token_urlsafe(18)
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="referrer" content="no-referrer"><title>FINORA email setup</title>
<style nonce="NONCE_VALUE">
body{font:16px system-ui;background:#202222;color:#eee9dc;margin:0;padding:24px}
main{max-width:460px;margin:8vh auto;background:#303433;border:1px solid #505448;border-radius:18px;padding:28px}
h1{font:32px Georgia,serif;margin:0 0 12px}p,small{color:#c2c3b5;line-height:1.5}
label{display:grid;gap:7px;margin:18px 0}input,button{font:inherit;padding:12px;border-radius:8px}
input{background:#222624;color:#eee9dc;border:1px solid #62665b}button{background:#c6ac7a;color:#202222;border:0;cursor:pointer;width:100%}
a{color:#e1c58c}#status{margin-top:16px;white-space:pre-wrap}
</style><main><h1>FINORA email setup</h1>
<p>Connect a Gmail sender to deliver registration and sign-in codes to recipients.</p>
<p>Use a Google app password. <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noreferrer">Create one at Google</a>.</p>
<form id="setup"><label>Sender Gmail address<input name="address" type="email" autocomplete="off" required></label>
<label>Google app password<input name="password" type="password" autocomplete="off" required></label>
<small>The password stays on this computer and is used for Gmail SMTP over STARTTLS.</small>
<button type="submit">Check and save</button></form><div id="status" role="status"></div></main>
<script nonce="NONCE_VALUE">
const form=document.getElementById('setup'), statusBox=document.getElementById('status');
form.addEventListener('submit',async e=>{
 e.preventDefault(); const button=form.querySelector('button'); button.disabled=true;
 statusBox.textContent='Checking Gmail and restarting FINORA…';
 try{
  const data=Object.fromEntries(new FormData(form));
  const r=await fetch('./configure',{method:'POST',headers:{'Content-Type':'application/json','X-Setup-Token':'TOKEN_VALUE'},body:JSON.stringify(data)});
  const result=await r.json(); statusBox.textContent=result.message;
  if(result.ready){form.querySelector('[name=password]').value=''; form.hidden=true;}
 }catch{statusBox.textContent='Setup could not finish. Check the local setup server.';}
 finally{button.disabled=false;}
});
</script></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
            f"default-src 'none'; script-src 'nonce-{NONCE}'; style-src 'nonce-{NONCE}'; "
            "connect-src 'self'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data.encode())

    def result(self, status, message, ready=False):
        self.reply(status, json.dumps({"message": message, "ready": ready}), "application/json")

    def do_GET(self):
        if self.headers.get("Host") != HOST or self.path != "/":
            return self.result(403, "Forbidden")
        self.reply(200, PAGE.replace("NONCE_VALUE", NONCE).replace("TOKEN_VALUE", TOKEN), "text/html; charset=utf-8")

    def do_POST(self):
        if (self.path != "/configure" or self.headers.get("Host") != HOST
            or self.headers.get("Origin") != "http://" + HOST
            or not secrets.compare_digest(self.headers.get("X-Setup-Token", ""), TOKEN)):
            return self.result(403, "Forbidden")
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024:
                return self.result(400, "Invalid request.")
            data = json.loads(self.rfile.read(length))
            configure_sender(data["address"], data["password"])
        except (ValueError, TypeError, KeyError, AttributeError):
            return self.result(400, "Check the sender address and 16-character app password.")
        except (OSError, smtplib.SMTPException):
            return self.result(400, "Gmail authentication or connection failed. Check the app password and 2-Step Verification.")
        try:
            ready = restart_local()
        except OSError:
            ready = False
        if not ready:
            return self.result(200, "Settings saved. Restart the FINORA API before requesting a code.")
        self.result(200, "SMTP configured and FINORA restarted. Request a fresh OTP on the registration page.", True)
        threading.Thread(target=self.server.shutdown, daemon=True).start()


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
