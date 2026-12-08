"""Load test: simulated Anganwadi workers doing the daily pattern (today list, child card, measurement).

    locust -f scripts/loadtest/locustfile.py --headless -u 200 -r 20 -t 90s --host http://127.0.0.1:8000
"""

import random
import uuid

from locust import HttpUser, between, task

V1 = "/api/v1"


class Worker(HttpUser):
    wait_time = between(5, 15)   # a person reading the screen between taps

    def on_start(self) -> None:
        self.awc = f"AWC-{random.randint(1, 20):02d}"
        user = f"aww-{self.awc[-2:]}"
        r = self.client.post(f"{V1}/auth/demo-login", json={"user_id": user, "pin": "1234"}, name="login")
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        roster = self.client.get(f"{V1}/awc/{self.awc}/children", name="roster").json()
        self.children = [c["child"]["id"] for c in roster["children"]]

    @task(5)
    def today(self) -> None:
        self.client.get(f"{V1}/awc/{self.awc}/today", name="today")

    @task(4)
    def child(self) -> None:
        self.client.get(f"{V1}/children/{random.choice(self.children)}", name="child card")

    @task(1)
    def measure(self) -> None:
        body = {"client_id": f"load-{uuid.uuid4().hex}", "muac_mm": random.randint(126, 150), "source": "keypad"}
        self.client.post(f"{V1}/children/{random.choice(self.children)}/measurements", json=body, name="measurement")
