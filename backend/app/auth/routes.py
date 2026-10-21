"""/api/v1/auth endpoints and the ``current_user`` dependency that protects the rest of the API."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.auth.service import AuthResult, AuthService, GoogleRequest, Issued, LoginRequest, SignupRequest, UserPublic
from app.core.errors import AppError, ErrorCode

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "pw_refresh"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "planwright"


def _svc(request: Request) -> AuthService:
    return request.app.state.auth


def _client(request: Request) -> tuple[str | None, str | None]:
    return request.headers.get("user-agent"), request.client.host if request.client else None


def auth_rate_limit(request: Request) -> None:
    host = request.client.host if request.client else "anon"
    request.app.state.limiter.check(f"auth:{host}:{request.url.path}", request.app.state.settings.auth_rate_limit_per_minute)


def require_csrf_header(request: Request) -> None:
    """Cookie-authenticated endpoints need a custom header, which cross-site forms cannot send (CORS preflight)."""
    if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        raise AppError(ErrorCode.UNAUTHENTICATED, "Missing request header.", 403)


async def current_user(request: Request) -> UserPublic:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise AppError(ErrorCode.UNAUTHENTICATED, "Please sign in.", 401)
    return await _svc(request).current_user(token.strip())


def _respond(request: Request, response: Response, issued: Issued) -> AuthResult:
    s = request.app.state.settings
    response.set_cookie(REFRESH_COOKIE, issued.refresh_token, max_age=s.refresh_token_days * 86400, httponly=True,
                        secure=s.cookie_secure, samesite="strict", path=f"{s.api_prefix}/auth")
    response.headers["Cache-Control"] = "no-store"
    return issued.result


def _clear(request: Request, response: Response) -> None:
    s = request.app.state.settings
    response.delete_cookie(REFRESH_COOKIE, path=f"{s.api_prefix}/auth", secure=s.cookie_secure, httponly=True,
                           samesite="strict")


@router.post("/signup", response_model=AuthResult, status_code=201, dependencies=[Depends(auth_rate_limit)])
async def signup(body: SignupRequest, request: Request, response: Response) -> AuthResult:
    return _respond(request, response, await _svc(request).signup(body, *_client(request)))


@router.post("/login", response_model=AuthResult, dependencies=[Depends(auth_rate_limit)])
async def login(body: LoginRequest, request: Request, response: Response) -> AuthResult:
    return _respond(request, response, await _svc(request).login(body, *_client(request)))


@router.post("/google", response_model=AuthResult, dependencies=[Depends(auth_rate_limit)])
async def google(body: GoogleRequest, request: Request, response: Response) -> AuthResult:
    return _respond(request, response, await _svc(request).google(body, *_client(request)))


@router.post("/refresh", response_model=AuthResult, dependencies=[Depends(require_csrf_header)])
async def refresh(request: Request, response: Response) -> AuthResult:
    issued = await _svc(request).refresh(request.cookies.get(REFRESH_COOKIE), *_client(request))
    return _respond(request, response, issued)


@router.post("/logout", status_code=204, dependencies=[Depends(require_csrf_header)])
async def logout(request: Request, response: Response) -> Response:
    await _svc(request).logout(request.cookies.get(REFRESH_COOKIE))
    out = Response(status_code=204)
    _clear(request, out)
    return out


@router.post("/logout-all", status_code=204)
async def logout_all(request: Request, user: UserPublic = Depends(current_user)) -> Response:
    await _svc(request).logout_everywhere(user.id)
    out = Response(status_code=204)
    _clear(request, out)
    return out


@router.get("/me", response_model=UserPublic)
async def me(user: UserPublic = Depends(current_user)) -> UserPublic:
    return user
