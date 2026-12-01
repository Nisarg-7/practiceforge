from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.problems import router as problems_router
from app.api.submissions import router as submissions_router
from app.api.topics import router as topics_router
from app.api.users import router as users_router
from app.core.config import settings
from app.core.errors import http_error_handler

app = FastAPI(title="PracticeForge API", version="0.2.0")

app.add_exception_handler(StarletteHTTPException, http_error_handler) #type: ignore 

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
app.include_router(topics_router, prefix="/api/v1")
app.include_router(problems_router, prefix="/api/v1")
app.include_router(submissions_router, prefix="/api/v1")