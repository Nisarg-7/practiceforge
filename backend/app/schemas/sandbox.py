from pydantic import BaseModel


class SandboxHealthOut(BaseModel):
    docker_available: bool
    docker_version: str | None
    image: str
    image_present: bool
    running_sandbox_containers: int
    max_concurrent: int
    smoke_test: str | None
    ok: bool