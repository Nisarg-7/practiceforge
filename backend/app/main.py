from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.admin import router as admin_router
from app.api.admin_sandbox import router as admin_sandbox_router
from app.api.admin_worker import router as admin_worker_router
from app.api.analytics import router as analytics_router
from app.api.auth import router as auth_router
from app.api.comments import router as comments_router
from app.api.explanations import router as explanations_router
from app.api.health import router as health_router
from app.api.notifications import router as notifications_router
from app.api.problems import router as problems_router
from app.api.review import router as review_router
from app.api.submissions import router as submissions_router
from app.api.topics import router as topics_router
from app.api.users import router as users_router
from app.api.ws import router as ws_router
from app.core.config import settings
from app.core.errors import http_error_handler, validation_error_handler

app = FastAPI(title="PracticeForge API", version="0.6.0-dev")

app.add_exception_handler(StarletteHTTPException, http_error_handler) #type: ignore 
app.add_exception_handler(RequestValidationError, validation_error_handler) #type: ignore


@app.middleware("http")
async def reject_nul_in_query(request: Request, call_next):
    # Security: a NUL character (%00) in a filter would crash the database driver (500 error).
    if "%00" in request.url.query:
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "BAD_REQUEST", "message": "Invalid characters in query string"}},
        )
    return await call_next(request)


# Security: only the listed frontend origins may call the API from a browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
app.include_router(admin_sandbox_router, prefix="/api/v1")
app.include_router(admin_worker_router, prefix="/api/v1")
app.include_router(topics_router, prefix="/api/v1")
app.include_router(problems_router, prefix="/api/v1")
app.include_router(submissions_router, prefix="/api/v1")
app.include_router(explanations_router, prefix="/api/v1")
app.include_router(review_router, prefix="/api/v1")
app.include_router(comments_router, prefix="/api/v1")
app.include_router(analytics_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")
app.include_router(ws_router, prefix="/api/v1")