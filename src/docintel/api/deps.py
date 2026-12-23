"""Shared pieces for the routes: the wired-up app, and who is calling."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException

from ..container import App, get_app
from ..domain import User
from ..platform.guard import NotAllowed, read_token

Wired = Annotated[App, Depends(get_app)]


def current_user(app: Wired, authorization: Annotated[str, Header()] = "") -> User:
    try:
        return read_token(authorization.removeprefix("Bearer "), app.settings.auth_secret)
    except NotAllowed as e:
        raise HTTPException(401, str(e)) from e
    except Exception as e:
        raise HTTPException(401, "Please sign in") from e


def reviewer(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "reviewer":
        raise HTTPException(403, "Only a reviewer can do this")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
Reviewer = Annotated[User, Depends(reviewer)]
