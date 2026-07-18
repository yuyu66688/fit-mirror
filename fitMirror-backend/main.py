"""fitMirror 后端入口：FastAPI 应用装配、路由注册与启动初始化。

启动流程：加载 .env → 注册中间件与异常处理 → 挂载静态存储目录 →
startup 时检查 MySQL、建表、后台预热向量库。
"""
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.background_init import init_manager
from app.core.failed_response_register import register_exception_handlers
from app.core.logger_handler import logger
from app.core.startup_info import log_startup_banner
from app.db.db_config import check_db_connection, get_db_info, init_db
from app.router.chat import chat_router
from app.router.generation import generation_router
from app.router.health import health_router, images_router
from app.router.metadata import metadata_router
from app.router.knowledge import knowledge_router
from app.router.openapi_tags import API_DESCRIPTION, API_TAGS
from app.router.sku import sku_router
from app.utils.path_tool import STORAGE_ROOT, ensure_storage_dirs

load_dotenv(Path(__file__).parent / ".env")

app = FastAPI(
    title="fitMirror API",
    version="0.1.0",
    description=API_DESCRIPTION,
    openapi_tags=API_TAGS,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_process_time(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    response.headers["X-Process-Time"] = str(round(time.time() - start, 4))
    return response


register_exception_handlers(app)
app.include_router(health_router)
app.include_router(sku_router)
app.include_router(generation_router)
app.include_router(chat_router)
app.include_router(knowledge_router)
app.include_router(metadata_router)
app.include_router(images_router)

storage_path = STORAGE_ROOT
if storage_path.exists():
    app.mount("/storage", StaticFiles(directory=str(storage_path)), name="storage")


@app.on_event("startup")
async def startup():
    ensure_storage_dirs()
    if not await check_db_connection():
        info = get_db_info()
        raise RuntimeError(
            f"MySQL 连接失败，请检查服务是否启动及 .env 配置: "
            f"{info['host']}:{info['port']}/{info['database']}"
        )
    await init_db()
    logger.info("MySQL initialized: %s", get_db_info())
    await init_manager.start()
    log_startup_banner()


@app.get("/", summary="API 根路径", description="返回服务名称与 Swagger 文档入口。")
async def root():
    return {"message": "fitMirror API", "docs": "/docs"}
