"""Smoke test of a running API (local or deployed). Standard library only.

    python scripts/smoke_test.py http://127.0.0.1:8000
"""

import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
failed: list[str] = []


def call(path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
    headers = {"content-type": "application/json", "user-agent": "smoke-test"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:   # a sleeping free instance can take a while
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, {}


def check(name: str, ok: bool) -> None:
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        failed.append(name)


def login(user: str) -> str:
    return call("/api/v1/auth/demo-login", {"user_id": user, "pin": "1234"})[1]["access_token"]


def main() -> None:
    start = time.time()
    check("health", call("/health")[0] == 200)
    check("ready (seeded, model loaded)", call("/ready")[1].get("ready") is True)
    aww = login("aww-07")
    status, today = call("/api/v1/awc/AWC-07/today", token=aww)
    names = [i["child"]["name_en"] for i in today.get("items", [])]
    check("today list: Priya then Aarav", status == 200 and names[:2] == ["Priya", "Aarav"])
    check("child card", call("/api/v1/children/PS-07-0002", token=aww)[0] == 200)
    check("other centre is forbidden", call("/api/v1/children/PS-15-0001", token=aww)[0] == 403)
    status, answer = call("/api/v1/assistant/ask", {"question": "क्यों?", "kind": "why", "child_id": "PS-07-0002"}, aww)
    check("assistant answers with a citation", status == 200 and bool(answer.get("citations")))
    check("sector dashboard", call("/api/v1/sectors/SEC-3/dashboard", token=login("sup-sec3"))[0] == 200)
    check("evidence bundle", len(call("/api/v1/evidence")[1].get("criteria", {})) == 6)
    check("impact simulator", "averted_per_1000_children_year" in call("/api/v1/impact/simulate")[1])
    print(f"{'FAILED: ' + ', '.join(failed) if failed else 'all checks passed'} ({time.time() - start:.1f} s)")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
