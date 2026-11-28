import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, Header, UploadFile, Depends
from fastapi.responses import RedirectResponse
from src.auth.schemas import FileResponseSchema, StatusResponseSchema
from src.database import DbSession
from src.files.file_services import FileService
from src.router.users import CurrentUserDep

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/files", tags=["files"])


def get_file_service(db: DbSession) -> FileService:
    return FileService(db)


FileServiceDep = Annotated[FileService, Depends(get_file_service)]


# TODO Сделать фабрики как в users.py
@router.post("/")
async def create_file(
    current_user: CurrentUserDep,
    file_service: FileServiceDep,
    file: Annotated[UploadFile, File()],
    max_downloads: Annotated[int | None, Form(gt=0)] = None,
    ttl_seconds: Annotated[int | None, Form(gt=0)] = None,
    password: Annotated[str | None, Form()] = None,
) -> FileResponseSchema:
    return await file_service.register_file(
        file=file,
        max_downloads=max_downloads,
        password=password,
        owner_id=current_user.id,
        ttl_seconds=ttl_seconds,
    )


@router.get("/{file_id}")
async def download_file(
    file_id: UUID,
    file_service: FileServiceDep,
    password: Annotated[str | None, Header(alias="X-File-Password")] = None,
) -> RedirectResponse:
    presigned_url = await file_service.get_download_url(file_id, password)
    return RedirectResponse(url=presigned_url, status_code=307)


@router.get("/{file_id}/info")
async def get_file_info(
    file_id: UUID, file_service: FileServiceDep
) -> FileResponseSchema:
    return await file_service.get_single(file_id)


@router.delete("/{file_id}")
async def delete_file(
    file_id: UUID,
    current_user: CurrentUserDep,
    file_service: FileServiceDep,
    password: Annotated[str | None, Header(alias="X-File-Password")] = None,
) -> StatusResponseSchema:
    return await file_service.file_deletion(file_id, current_user.id, password)
