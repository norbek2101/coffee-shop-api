from fastapi import APIRouter

from app.api.dependencies import AuthService, Current
from app.api.schemas import Login, Pair, Refresh, Signup, Verification

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/signup",
    status_code=201,
    response_model=Pair,
    summary="Register an account",
    description="Create a pending user, queue an email code and issue a token pair for verification.",
)
async def signup(body: Signup, auth: AuthService):
    return await auth.signup(
        body.email, body.password.get_secret_value(), body.first_name, body.last_name
    )


@router.post(
    "/login",
    response_model=Pair,
    summary="Sign in",
    description="Exchange credentials for an access token and a single-use refresh token. Pending users can verify their email.",
)
async def login(body: Login, auth: AuthService):
    return await auth.login(body.email, body.password.get_secret_value())


@router.post(
    "/refresh",
    response_model=Pair,
    summary="Rotate a refresh token",
    description="Consume the refresh token once and return a new access and refresh token pair.",
)
async def refresh(body: Refresh, auth: AuthService):
    return await auth.refresh(body.refresh_token.get_secret_value())


@router.post(
    "/verify",
    status_code=204,
    summary="Verify email",
    description="Confirm the signed-in account with its six-digit code. Each code allows five attempts and lasts up to 24 hours.",
)
async def verify(body: Verification, auth: AuthService, actor: Current):
    await auth.verify(actor, body.code)


@router.post(
    "/resend-verification",
    status_code=202,
    summary="Request another code",
    description="Replace the verification code for a pending account. Wait at least one minute between requests.",
)
async def resend(auth: AuthService, actor: Current):
    await auth.resend(actor)
    return {"message": "Verification queued"}
