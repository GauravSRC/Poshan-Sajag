"""Run the locust test against a local API and write docs/evidence/loadtest.json (+ a served copy).

    python scripts/loadtest/run.py [--users 200] [--seconds 90] [--host http://127.0.0.1:8000]
"""

import argparse
import csv
import json
import math
import os
import platform
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UP_AWCS = 189_373
# Capacity assumptions (shown in the report).
REQUESTS_PER_AWC_PER_DAY = 60
PEAK_WINDOW_HOURS = 3
PEAK_FACTOR = 2.0
UTILISATION = 0.5


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=200)
    ap.add_argument("--seconds", type=int, default=90)
    ap.add_argument("--host", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp())
    subprocess.run([sys.executable, "-m", "locust", "-f", str(Path(__file__).with_name("locustfile.py")), "--headless",
                    "-u", str(a.users), "-r", "20", "-t", f"{a.seconds}s", "--host", a.host, "--csv", str(tmp / "lt"),
                    "--only-summary"], check=False)
    rows = list(csv.DictReader((tmp / "lt_stats.csv").open(encoding="utf-8")))

    def view(r: dict[str, str]) -> dict[str, float | int | str]:
        return {"name": r["Name"], "requests": int(r["Request Count"]), "failures": int(r["Failure Count"]),
                "p50_ms": float(r["50%"]), "p95_ms": float(r["95%"]), "rps": round(float(r["Requests/s"]), 2)}

    total = view(next(r for r in rows if r["Name"] == "Aggregated"))
    metrics = json.load(urllib.request.urlopen(f"{a.host}/metrics", timeout=10))
    peak_rps = UP_AWCS * REQUESTS_PER_AWC_PER_DAY / (PEAK_WINDOW_HOURS * 3600) * PEAK_FACTOR
    report = {
        "synthetic": True,
        "setup": {"users": a.users, "seconds": a.seconds, "server": "1 uvicorn process, SQLite", "load_generator":
                  "same machine as the server", "machine": f"{platform.system()} {platform.machine()}, "
                  f"{os.cpu_count()} logical CPUs", "think_time_s": "5-15"},
        "total": total,
        "endpoints": [view(r) for r in rows if r["Name"] != "Aggregated"],
        "server_after": {k: metrics.get(k) for k in ("rss_mb", "peak_rss_mb")},
        "capacity_estimate": {
            "awcs": UP_AWCS,
            "assumptions": {"requests_per_awc_per_day": REQUESTS_PER_AWC_PER_DAY, "peak_window_hours": PEAK_WINDOW_HOURS,
                            "peak_factor": PEAK_FACTOR, "target_utilisation": UTILISATION,
                            "rps_per_instance": total["rps"],
                            "caveat": "rps_per_instance is the throughput observed at this load, not a saturation "
                                      "limit; production would use Postgres and several processes"},
            "peak_requests_per_second": round(peak_rps),
            "instances": math.ceil(peak_rps / (total["rps"] * UTILISATION)) if total["rps"] else None,
        },
    }
    text = json.dumps(report, indent=1) + "\n"
    for out in (ROOT / "docs" / "evidence" / "loadtest.json", ROOT / "backend" / "artifacts" / "evidence" / "loadtest.json"):
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"total": total, "server": report["server_after"], "capacity": report["capacity_estimate"]["instances"]}))


if __name__ == "__main__":
    main()
