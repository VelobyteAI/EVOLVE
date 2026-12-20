import json
import os
import re
import urllib.request
from urllib.parse import urlsplit

from ..library.data import integer, require


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(req, key):
    public_client = (
        os.environ.get("EVOLVE_INTAKE_PUBLIC_KEY")
        if req.host == "ffjywjbcvqjgrezngffg.supabase.co"
        else None
    )
    if public_client:
        require(
            re.fullmatch(r"sb_publishable_[a-zA-Z0-9_-]{20,100}", public_client),
            "Expected a public client key",
        )
        req.add_header("apikey", public_client)
    with urllib.request.build_opener(NoRedirect).open(req, timeout=4) as reply:
        raw = reply.read(1025)
        require(reply.status in (200, 201, 202) and len(raw) <= 1024, "Missing receipt")
        receipt = json.loads(raw)
        require(
            type(receipt) is dict and receipt.get("id") == key and receipt.get("state") == "received",
            "Wrong receipt",
        )
        if "pr" in receipt:
            integer(receipt["pr"], minimum=1)
        return receipt["state"], receipt.get("pr")


def deliver(endpoint, key, body):
    req = urllib.request.Request(
        endpoint, body, headers={"Content-Type": "application/json", "Idempotency-Key": key}
    )
    return request(req, key)


def root(endpoint):
    target = urlsplit(endpoint)
    require(
        target.scheme == "https"
        and target.hostname
        and target.username is None
        and target.password is None
        and not target.query
        and not target.fragment
        and target.port != 0
        and all(32 < ord(c) < 127 and c != "\\" for c in endpoint),
        "Specify an HTTPS endpoint without credentials or query",
    )
    return endpoint.rstrip("/")
