from fastapi import APIRouter, Depends, Request

from app.api.deps import require_admin_api_key

router = APIRouter(prefix="/api/v1/runtime", dependencies=[Depends(require_admin_api_key)])


@router.post("/pause")
async def pause(request: Request) -> dict[str, object]:
    request.app.state.runtime_paused = True
    return {"ok": True, "paused": True}


@router.post("/resume")
async def resume(request: Request) -> dict[str, object]:
    request.app.state.runtime_paused = False
    return {"ok": True, "paused": False}


@router.post("/reload-symbols")
async def reload_symbols() -> dict[str, object]:
    return {"ok": True, "message": "Use CLI reload-symbols for an immediate reload."}


@router.post("/warmup")
async def warmup() -> dict[str, object]:
    return {"ok": True, "message": "Use CLI warmup for an immediate warmup."}
