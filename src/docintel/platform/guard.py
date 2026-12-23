"""Who is asking? The most important question in a system that serves more than one company."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from ..domain import User


class NotAllowed(PermissionError):
    pass


# ---- sign-in: a small signed token. In a real product this is Cognito, Auth0 or your company's SSO. ----
def make_token(user: User, secret: str, hours: int = 12) -> str:
    body = base64.urlsafe_b64encode(json.dumps({**user.model_dump(), "exp": int(time.time()) + hours * 3600}).encode()).decode()
    return f"{body}.{hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()}"


def read_token(token: str, secret: str) -> User:
    body, _, signature = token.partition(".")
    if not hmac.compare_digest(signature, hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()):
        raise NotAllowed("Please sign in")
    data = json.loads(base64.urlsafe_b64decode(body))
    if data.pop("exp") < time.time():
        raise NotAllowed("Your session has ended. Please sign in again")
    return User(**data)


