from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import auth, users
from app.bootstrap import Container
from app.config import Settings
from app.domain.users import (
    DomainError,
    DuplicateEmail,
    Forbidden,
    InvalidVerification,
    NotFound,
    TooSoon,
    Unauthorized,
)

STATUS = {
    DuplicateEmail: 409,
    Unauthorized: 401,
    Forbidden: 403,
    NotFound: 404,
    TooSoon: 429,
    InvalidVerification: 400,
}


def create_app(settings: Settings | None = None):
    @asynccontextmanager
    async def lifespan(app):
        container = Container(settings or Settings())
        app.state.container = container
        try:
            yield
        finally:
            await container.engine.dispose()

    app = FastAPI(title="Coffee Shop API", version="2.0.0", lifespan=lifespan)
    app.include_router(auth.router)
    app.include_router(users.router)

    @app.exception_handler(DomainError)
    async def domain_error(request, exc):
        headers = (
            {"WWW-Authenticate": "Bearer"} if isinstance(exc, Unauthorized) else {}
        )
        return JSONResponse(
            {"detail": str(exc)}, status_code=STATUS[type(exc)], headers=headers
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Never echo raw credentials in error responses.
        return JSONResponse(
            {
                "detail": [
                    {k: e[k] for k in ("loc", "type", "msg")} for e in exc.errors()
                ]
            },
            status_code=422,
        )

    return app


app = create_app()
