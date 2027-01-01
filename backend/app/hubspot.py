"""Single-account staging CRM. The adapter accepts no names, URLs or emails from requests."""

from hashlib import sha256
from pathlib import Path

import httpx

from app.providers import CRMResult


def read_key(path):
    raw = Path(path).read_text(encoding="utf-8-sig").strip()
    key = raw.removeprefix("HUBSPOT_SERVICE_KEY=").strip().strip("'").strip('"')
    if not key.isascii() or not key.isprintable() or " " in key or len(key) < 24 or "=" in key:
        raise ValueError("Invalid staging service key file")
    return key


class HubSpot:
    name = "HubSpot"
    base = "/crm/v3/objects/contacts"

    def __init__(self, business, key, transport=None):
        self.business = business
        self._key = key
        self._transport = transport

    def client(self):
        return httpx.Client(
            base_url="https://api.hubapi.com",
            trust_env=False,
            headers={"Authorization": "Bearer " + self._key},
            timeout=5,
            follow_redirects=False,
            transport=self._transport,
        )

    def email(self, action):
        if action.business != self.business or action.action != "crm" or not action.source_event:
            raise ValueError("Wrong business or missing receipt")
        token = sha256(f"{self.business}/{action.source_event}".encode()).hexdigest()[:32]
        return f"leadrelay-{token}@example.com"

    @staticmethod
    def failure(response):
        if response.status_code == 429:
            delay = response.headers.get("Retry-After", "")
            return CRMResult(retry_after=int(delay) if delay.isdecimal() and len(delay) < 9 else 60)
        if response.status_code >= 500 or response.status_code in (408, 409, 423):
            return CRMResult(retry_after=5)
        return CRMResult()

    def lookup(self, client, email):
        return client.get(
            f"{self.base}/{email}",
            params={"idProperty": "email", "properties": "email,firstname,lastname"},
        )

    @staticmethod
    def verified(record, email):
        p = record.get("properties") or {}
        return (
            p.get("email") == email
            and p.get("firstname") == "LeadRelay"
            and p.get("lastname") in ("Pilot", "Pilot Verified")
            and str(record.get("id", "")).isdigit()
        )

    def upsert(self, action, attempt):
        email = self.email(action)
        submitted = action.lookup_only
        with self.client() as client:
            try:
                found = self.lookup(client, email)
                if found.status_code == 200:
                    data = found.json()
                    return (
                        CRMResult(external_id=str(data["id"]))
                        if self.verified(data, email)
                        else CRMResult()
                    )
                if submitted:
                    return CRMResult(
                        retry_after=self.failure(found).retry_after or 5, uncertain=True
                    )
                if found.status_code != 404:
                    return self.failure(found)
                # Provider-enforced email upsert remains idempotent across DB rollback.
                props = {"email": email, "firstname": "LeadRelay", "lastname": "Pilot"}
                try:
                    submitted = True
                    response = client.post(
                        self.base + "/batch/upsert",
                        json={
                            "inputs": [{"idProperty": "email", "id": email, "properties": props}]
                        },
                    )
                    if response.status_code == 429 or (
                        400 <= response.status_code < 500
                        and response.status_code not in (408, 409, 423)
                    ):
                        return self.failure(response)
                except httpx.TransportError:
                    pass
                # A timeout, conflict or batch acknowledgement alone proves nothing.
                check = self.lookup(client, email)
                if check.status_code == 200:
                    data = check.json()
                    return (
                        CRMResult(external_id=str(data["id"]))
                        if self.verified(data, email)
                        else CRMResult()
                    )
                return CRMResult(retry_after=self.failure(check).retry_after or 5, uncertain=True)
            except (httpx.HTTPError, ValueError):
                return CRMResult(retry_after=5, uncertain=submitted)

    def verify_update(self, action, external_id):
        """Only update the marked fixture after verifying both identity and ownership."""
        email = self.email(action)
        with self.client() as client:
            match = self.lookup(client, email)
            if (
                match.status_code != 200
                or not self.verified(match.json(), email)
                or match.json()["id"] != external_id
            ):
                return False
            response = client.patch(
                f"{self.base}/{external_id}", json={"properties": {"lastname": "Pilot Verified"}}
            )
            return response.status_code == 200 and response.json().get("id") == external_id

    def search(self, action, external_id):
        email = self.email(action)
        with self.client() as client:
            response = client.post(
                self.base + "/search",
                json={
                    "filterGroups": [
                        {"filters": [{"propertyName": "email", "operator": "EQ", "value": email}]}
                    ],
                    "properties": ["firstname", "lastname", "email"],
                    "limit": 2,
                },
            )
            if response.status_code != 200:
                return False
            data = response.json()
            if data.get("total") != 1:
                return False
            result = data["results"][0]
            return (
                self.verified(result, email)
                and result["id"] == external_id
                and result["properties"]["lastname"] == "Pilot Verified"
            )
