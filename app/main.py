from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import auth, users
from app.db import engine


@asynccontextmanager
async def lifespan(app):
    yield
    await engine.dispose()


app = FastAPI(title="Coffee Shop API", version="1.0.0", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(users.router)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo passwords or tokens in validation responses.
    return JSONResponse(
        status_code=422,
        content={
            "detail": [{k: e[k] for k in ("loc", "msg", "type")} for e in exc.errors()]
        },
    )
