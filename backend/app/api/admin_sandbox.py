from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.api.deps import require_admin
from app.models.user import User
from app.sandbox.health import check_sandbox
from app.schemas.sandbox import SandboxHealthOut

router = APIRouter(prefix="/admin/sandbox", tags=["admin"])


@router.get("/health", response_model=SandboxHealthOut)
def sandbox_health(smoke: bool = False, _admin: User = Depends(require_admin)) -> SandboxHealthOut:
    """Admin only. `?smoke=true` also starts one real container (bounded by the concurrency cap)."""
    return SandboxHealthOut(**asdict(check_sandbox(smoke=smoke)))