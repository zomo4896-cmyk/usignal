from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health(request: Request) -> dict[str, object]:
    return await request.app.state.health_service.snapshot(
        request.app.state.settings.telegram_dry_run
    )
