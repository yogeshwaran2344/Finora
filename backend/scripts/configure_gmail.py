"""Interactively configure Gmail SMTP without placing credentials in shell history."""
import getpass
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import subprocess
import sys
import tempfile


def configure_sender(address, password):
    address = address.strip()
    password = password.replace(" ", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", address):
        raise ValueError("Enter a valid sender email address.")
    if not re.fullmatch(r"[A-Za-z0-9]{16}", password):
        raise ValueError("Enter the 16-character Google app password.")
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(address, password)

    path = Path(__file__).resolve().parents[1] / ".env.local"
    settings = {
        "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587", "SMTP_STARTTLS": "true",
        "SMTP_FROM": f"FINORA <{address}>", "SMTP_USERNAME": address,
        "SMTP_PASSWORD": password, "DEV_MAILBOX_DIR": "",
    }
    old = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    key_pattern = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=")
    kept = [line for line in old if not ((match := key_pattern.match(line)) and match[1] in settings)]
    kept.extend(f"{key}={json.dumps(value)}" for key, value in settings.items())
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".smtp-", delete=False) as output:
            temp = Path(output.name)
            output.write("\n".join(kept) + "\n")
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    finally:
        if temp and temp.exists():
            temp.unlink()

def restart_local():
    path = Path(__file__).resolve().parents[1] / ".env.local"
    restart = path.parents[1] / ".local-run/restart_backend.py"
    if os.name == "nt" and restart.exists():
        result = subprocess.run([sys.executable, str(restart)])
        if result.returncode == 0:
            return True
    return False

def main():
    if not sys.stdin.isatty():
        sys.exit("Run this script in an interactive terminal.")
    address = input("Gmail or Google Workspace sender email: ")
    password = getpass.getpass("Google app password (hidden): ")
    try:
        configure_sender(address, password)
    except ValueError as exc:
        sys.exit(str(exc))
    except (OSError, smtplib.SMTPException) as exc:
        sys.exit(f"SMTP authentication failed ({type(exc).__name__}). No settings were saved.")
    print("SMTP authentication succeeded. Settings saved privately to backend/.env.local.")
    if restart_local():
        print("FINORA API restarted. Request a new OTP.")
    else:
        print("Restart the FINORA API, then request a new OTP.")


if __name__ == "__main__":
    main()
