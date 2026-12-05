from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from .. import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Password(BaseModel):
    password: str


class PasswordChange(BaseModel):
    current: str
    new: str


@router.get("/state")
def state(request: Request) -> dict:
    return {"setup_required": not auth.password_is_set(), "authenticated": auth.is_authenticated(request),
            "min_password_length": auth.MIN_PASSWORD_LEN}


@router.post("/setup")
def setup(body: Password, request: Request, response: Response) -> dict:
    """First-run only: set the administrator password when none exists."""
    if auth.password_is_set():
        raise HTTPException(409, "The administrator password is already set.")
    try:
        auth.set_password(body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    auth.login(body.password, request, response)
    return {"ok": True}


@router.post("/login")
def login(body: Password, request: Request, response: Response) -> dict:
    auth.login(body.password, request, response)
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    auth.logout(request, response)
    return {"ok": True}


@router.post("/password", dependencies=[Depends(auth.require_auth)])
def change_password(body: PasswordChange, request: Request, response: Response) -> dict:
    if not auth.verify_password(body.current):
        raise HTTPException(403, "Current password is incorrect.")
    try:
        auth.set_password(body.new)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    auth.login(body.new, request, response)
    return {"ok": True}
