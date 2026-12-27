"""Check a running RecallX from outside: python scripts/smoke_test.py https://your-address

Creates a throwaway account, adds a note, asks about it, checks the answer and its source, and deletes the account.
Needs only Python. --insecure accepts a self-signed certificate (for localhost).
"""
import argparse
import json
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("url")
parser.add_argument("--insecure", action="store_true")
args = parser.parse_args()
base, token = args.url.rstrip("/"), ""
context = ssl._create_unverified_context() if args.insecure else ssl.create_default_context()  # noqa: S323 - only on request


def call(method: str, path: str, body: dict | None = None) -> tuple[int, str, dict]:
    headers = {"Content-Type": "application/json", "User-Agent": "recallx-smoke-test"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, headers, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=180, context=context) as r:  # noqa: S310
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def check(name: str, ok: bool, detail: object = "") -> None:
    print(("ok    " if ok else "FAIL  ") + name, "" if ok else str(detail)[:500], flush=True)
    if not ok:
        sys.exit(1)


status, text, _ = call("GET", "/api/health")
check("the server and its databases answer", status == 200, (status, text))
status, text, headers = call("GET", "/")
check("the interface loads", status == 200 and 'id="root"' in text, (status, text))
check("security headers are set", "content-security-policy" in {k.lower() for k in headers}, headers)
status, _, _ = call("GET", "/api/docs")
check("API docs are hidden in production", status == 404, status)

password = secrets.token_urlsafe(24)
status, text, headers = call("POST", "/api/auth/register", {
    "email": f"smoke-{secrets.token_hex(5)}@example.com", "name": "Smoke test", "password": password})
if status == 403:
    sys.exit("Sign-up is closed (ALLOW_REGISTRATION=false), so the rest cannot be checked. Everything above is fine.")
check("an account can be created", status == 201, (status, text))
token = json.loads(text)["access_token"]
try:
    check("the session cookie is Secure and HttpOnly", all(w in headers.get("Set-Cookie", headers.get("set-cookie", "")) for w in ("Secure", "HttpOnly")), headers)
    status, text, _ = call("POST", "/api/documents/note", {
        "title": "Smoke test", "content": "# Office\n\nThe spare key for the greenhouse is kept under the blue flower pot.\n\n# Travel\n\nThe train to Pune leaves at 6:40."})
    check("a note is accepted", status in (200, 201, 202), (status, text))
    note, state = json.loads(text)["id"], ""
    for _ in range(120):
        state = json.loads(call("GET", f"/api/documents/{note}")[1])["document"]["status"]
        if state in ("ready", "failed"):
            break
        time.sleep(1)
    check("the worker reads the note", state == "ready", state)
    status, text, _ = call("POST", "/api/chat", {"message": "Where is the greenhouse key?"})
    check("the answer comes from the note", status == 200 and "flower pot" in text and "[1]" in text, (status, text[-500:]))
finally:
    status, text, _ = call("POST", "/api/account/delete", {"password": password})
check("the test account is deleted", status == 204, (status, text))
print("Everything works.")
