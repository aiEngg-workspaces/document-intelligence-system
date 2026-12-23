"""Protection for a public app: who are you, how fast are you going, and how much have we spent today?"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from ..db import Database
from ..domain import User


class NotAllowed(PermissionError):
    pass


class TooFast(RuntimeError):
    pass


class BudgetSpent(RuntimeError):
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


class RateLimiter:
    """A token bucket per user, in one SQL statement, so two servers cannot both spend the last token.

    Postgres is fine at this size. When every request costs you a write you can feel, move it to Redis.
    """

    def __init__(self, db: Database, per_minute: int):
        self.db, self.per_minute = db, per_minute

    def spend(self, key: str) -> None:
        with self.db.system() as tx:
            row = tx.one(
                """
                insert into buckets as b (key, tokens, updated_at) values (%(k)s, %(max)s - 1, now())
                on conflict (key) do update set
                    tokens = least(%(max)s, b.tokens + extract(epoch from now() - b.updated_at) * %(max)s / 60.0) - 1,
                    updated_at = now()
                where least(%(max)s, b.tokens + extract(epoch from now() - b.updated_at) * %(max)s / 60.0) >= 1
                returning tokens
                """, k=key, max=float(self.per_minute))
        if row is None:
            raise TooFast("Too many questions. Please wait a few seconds")


class Budget:
    """A hard stop for model spend per day. AWS budget alerts arrive hours late; this one is immediate."""

    def __init__(self, db: Database, daily_usd: float):
        self.db, self.daily_usd = db, daily_usd

    def spent_today(self) -> float:
        with self.db.system() as tx:
            row = tx.one("select usd from spend where day = current_date")
        return row["usd"] if row else 0.0

    def check(self) -> None:
        if self.spent_today() >= self.daily_usd:
            raise BudgetSpent("The daily AI budget is used up. Search still works; answers are back tomorrow")

    def add(self, usd: float) -> None:
        if usd > 0:
            with self.db.system() as tx:
                tx.all("insert into spend as s (day, usd) values (current_date, %(u)s) "
                       "on conflict (day) do update set usd = s.usd + excluded.usd", u=usd)
