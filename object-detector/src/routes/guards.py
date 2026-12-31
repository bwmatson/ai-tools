"""What every request passes: the host and content type checks, and how the
errors of reading the drives are answered."""

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from src import folders


async def json_writes_only(request: Request, call_next):
    # Another site can post a form here without asking; it can't post JSON.
    content_type = request.headers.get("content-type", "")
    if request.method in ("POST", "PUT") and not content_type.startswith("application/json"):
        return JSONResponse({"detail": "send application/json"}, status_code=415)
    return await call_next(request)


async def outside_root(_: Request, __: folders.OutsideRoot):
    return JSONResponse({"detail": "that folder is not available"}, status_code=400)


async def missing(_: Request, __: OSError):
    return JSONResponse({"detail": "no such file or folder"}, status_code=404)


async def forbidden(_: Request, __: PermissionError):
    return JSONResponse({"detail": "no permission to read that folder"}, status_code=403)


def install(app: FastAPI, allowed_hosts: list[str]) -> None:
    app.middleware("http")(json_writes_only)
    # Added last, so it is the first a request meets.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.add_exception_handler(folders.OutsideRoot, outside_root)
    app.add_exception_handler(FileNotFoundError, missing)
    app.add_exception_handler(NotADirectoryError, missing)
    app.add_exception_handler(PermissionError, forbidden)
