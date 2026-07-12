from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.core.success_response import success_response
from app.db.db_config import check_db_connection, get_db_info
from app.utils.factory import has_llm_configured

health_router = APIRouter(prefix="/api/health", tags=["health"])
images_router = APIRouter(prefix="/api/images", tags=["images"])


@health_router.get("")
async def health():
    return success_response(data={
        "status": "ok",
        "db": await check_db_connection(),
        "db_info": get_db_info(),
        "llm_configured": has_llm_configured(),
    })


@images_router.get("/{job_id}/{code}")
async def get_image(job_id: str, code: str):
    from app.utils.path_tool import GENERATED_DIR, safe_filename, safe_resolve_under

    if ".." in job_id or "/" in job_id or "\\" in job_id:
        return success_response(message="not found", data=None)

    safe_code = safe_filename(code, "image")
    path = safe_resolve_under(GENERATED_DIR, job_id, f"{safe_code}.png")
    if not path or not path.is_file():
        path = safe_resolve_under(GENERATED_DIR, job_id, safe_code)
    if path and path.is_file():
        return FileResponse(path)
    return success_response(message="not found", data=None)
