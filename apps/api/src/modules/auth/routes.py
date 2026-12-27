import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ...config import settings
from ...db import DbSession
from . import service
from .service import CurrentUser, current_admin, current_user

SLOWEST = 0.5  # seconds; every refused sign-in takes at least this long, so its time does not tell whether the e-mail exists
_two_at_once = ThreadPoolExecutor(2, "sign-in")  # each check needs 64 MB, and waiting ones must not fill the API's threads

router = APIRouter(prefix="/api", tags=["sign-in"])


class SignIn(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^\x00]*$")
    password: str = Field(max_length=service.MAX_PASSWORD)


class NewUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str
    role: Literal["operator", "admin"] = "operator"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str
    role: str


@router.post("/auth/sign-in")
async def sign_in(body: SignIn, request: Request, response: Response) -> UserOut:
    start = time.monotonic()
    found = await asyncio.get_running_loop().run_in_executor(_two_at_once, service.sign_in, body.email, body.password)
    if found is None:
        await asyncio.sleep(SLOWEST - (time.monotonic() - start))
        raise HTTPException(401, f"Wrong e-mail or password. After {service.MAX_WRONG} wrong passwords, sign-in is "
                                 f"locked for {service.LOCKED_FOR.seconds // 60} minutes.")
    return _enter(*found, request, response)


@router.post("/auth/demo")
async def start_demo(request: Request, response: Response) -> UserOut:
    if not settings.PUBLIC_DEMO:
        raise HTTPException(404, "Not Found")
    return _enter(*await asyncio.get_running_loop().run_in_executor(_two_at_once, service.start_demo), request, response)


def _enter(user: CurrentUser, token: str, request: Request, response: Response) -> UserOut:
    response.set_cookie(service.COOKIE, token, max_age=int(service.SESSION_LENGTH.total_seconds()), httponly=True,
                        samesite="lax", secure=request.headers["origin"].startswith("https://"))
    return UserOut.model_validate(user)


@router.post("/auth/sign-out", status_code=204)
def sign_out(request: Request, response: Response) -> None:
    service.sign_out(request.cookies.get(service.COOKIE, ""))
    response.delete_cookie(service.COOKIE)


@router.get("/auth/me")
def me(user: Annotated[CurrentUser, Depends(current_user)]) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/users", status_code=201)
def create_user(body: NewUser, admin: Annotated[CurrentUser, Depends(current_admin)], session: DbSession) -> UserOut:
    try:
        user = service.create_user(session, admin.company_id, body.email, body.password, body.role, admin)
    except service.UserRefused as error:
        raise HTTPException(422, str(error)) from error
    return UserOut.model_validate(user)
