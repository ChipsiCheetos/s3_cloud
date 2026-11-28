import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from src.config import setup_logging
from src.database import async_session_maker, init_model
from src.files.file_services import FileService
from src.router.files import router as files_router
from src.router.users import router as user_router

setup_logging()
logger = logging.getLogger(__name__)


async def cleanup_worker() -> None:
    batch_size = 100
    await asyncio.sleep(10)

    while True:
        deleted_count = 0
        try:
            async with async_session_maker() as session:
                service = FileService(db=session)
                deleted_count = await service.delete_expired_files(
                    batch_size=batch_size
                )
                if deleted_count > 0:
                    logger.info("Deleted %s expired files", deleted_count)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Cleanup error")

        sleep_seconds = 1 if deleted_count >= batch_size else 60
        await asyncio.sleep(sleep_seconds)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    await init_model()
    task = asyncio.create_task(cleanup_worker())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(lifespan=lifespan)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(files_router)
app.include_router(user_router)


def start_app() -> None:
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True, app_dir="src")


if __name__ == "__main__":
    start_app()
