"""One Meta test sender, one consenting recipient. No template or retry code."""

import re
from dataclasses import dataclass, field

import httpx

TEXT = "LeadRelay test: your fictional inquiry was received. Reply STOP to end this test."
BUSINESS = "whatsapp-sandbox"


@dataclass(frozen=True, repr=False)
class WhatsApp:
    phone_id: str
    waba_id: str
    to: str
    token: str
    transport: httpx.BaseTransport | None = field(default=None)

    def __post_init__(self):
        if not (
            re.fullmatch(r"[1-9][0-9]{7,14}", self.to)
            and all(re.fullmatch(r"[0-9]{5,24}", v) for v in (self.phone_id, self.waba_id))
            and len(self.token) >= 24
            and self.to not in (self.phone_id, self.waba_id)
        ):
            raise ValueError("Check Meta test configuration")

    def send(self, action):
        if action.business != BUSINESS or action.action != "initial" or action.lookup_only:
            raise ValueError("Only the initial sandbox reply is allowed")
        try:
            with httpx.Client(
                transport=self.transport, timeout=10, trust_env=False, follow_redirects=False
            ) as client:
                response = client.post(
                    f"https://graph.facebook.com/v27.0/{self.phone_id}/messages",
                    headers={"Authorization": "Bearer " + self.token},
                    json={
                        "messaging_product": "whatsapp",
                        "to": self.to,
                        "type": "text",
                        "text": {"body": TEXT, "preview_url": False},
                        "biz_opaque_callback_data": action.lead_id,
                    },
                )
                if 400 <= response.status_code < 500 and response.status_code != 408:
                    raise Rejected
                if response.is_success:
                    uid = response.json()["messages"][0]["id"]
                    if isinstance(uid, str) and uid.startswith("wamid.") and len(uid) <= 128:
                        return uid
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            pass
        return None

    def lookup(self, action):
        # Delivery evidence comes only from signed status events.
        return None


class Rejected(Exception):
    pass
