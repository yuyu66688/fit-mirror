"""健康检查与生成图片静态访问 API。"""
"""健康检查与生成图片静态访问 API。"""
from pathlib import Path

from fastapi import APIRouter, Path as PathParam
from fastapi.responses import FileResponse

from app.core.success_response import success_response
from app.db.db_config import check_db_connection, get_db_info
from app.utils.factory import has_llm_configured

health_router = APIRouter(prefix="/api/health", tags=["health"])
images_router = APIRouter(prefix="/api/images", tags=["images"])


@health_router.get(
    "",
    summary="健康检查",
    description="检查 API 服务、MySQL 数据库连通性及 LLM 是否已配置。前端启动时可调用此接口探测后端状态。",
)
async def health():
    return success_response(data={
        "status": "ok",
        "db": await check_db_connection(),
        "db_info": get_db_info(),
        "llm_configured": has_llm_configured(),
    })


@images_router.get(
    "/{job_id}/{code}",
    summary="获取生成任务图片",
    description="根据生成任务 ID 与图片编码（如 H1、M2）返回 PNG 文件。用于运营流水线产出图访问。",
    responses={200: {"description": "图片文件"}, 404: {"description": "图片不存在"}},
)
async def get_image(
    job_id: str = PathParam(..., description="生成任务 ID"),
    code: str = PathParam(..., description="图片编码，如 H1、H2、M1"),
):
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
