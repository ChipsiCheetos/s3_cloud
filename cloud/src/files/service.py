import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, UploadFile
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from src.auth.security import PasswordService
from src.config import settings
from src.database import get_db
from src.files.schemas import FileResponseSchema, StatusResponseSchema
from src.models import File
from src.storage import S3Storage


class FileService:
    def __init__(self, db: Annotated[AsyncSession, Depends(get_db)]) -> None:
        self.db = db
        self.storage = S3Storage()
        self.password_service = PasswordService()

    async def _force_delete_record(self, file_record: File) -> None:
        file_hash = file_record.sha256

        await self.db.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(file_hash, 0)))
        )

        await self.db.delete(file_record)
        await self.db.flush()

        count_stmt = select(func.count(File.id)).where(File.sha256 == file_hash)
        result = await self.db.execute(count_stmt)
        remaining_references = result.scalar_one_or_none()

        if remaining_references == 0:
            await self.storage.delete_file(file_hash)

    async def _calculate_hash_and_size(self, file: UploadFile) -> tuple[str, int]:
        sha256_hash = hashlib.sha256()
        size_bytes = 0
        while chunk := await file.read(settings.FILE_CHUNK_SIZE):
            await asyncio.to_thread(sha256_hash.update, chunk)
            size_bytes += len(chunk)
        await file.seek(0)
        return sha256_hash.hexdigest(), size_bytes

    async def register_file(
        self,
        file: UploadFile,
        max_downloads: int | None,
        password: str | None,
        owner_id: UUID,
        ttl_seconds: int | None = None,
    ) -> FileResponseSchema:
        file_hash, size_bytes = await self._calculate_hash_and_size(file)

        await self.db.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(file_hash, 0)))
        )

        statement = select(File).where(File.sha256 == file_hash)
        result = await self.db.execute(statement)
        existing_file = result.scalars().first()

        uploaded_to_s3 = False
        if not existing_file:
            file_bytes = await file.read()
            await self.storage.upload_file(file_bytes, file_hash)
            uploaded_to_s3 = True

        expires_at = (
            datetime.now(UTC) + timedelta(seconds=ttl_seconds)
            if ttl_seconds is not None
            else None
        )

        new_file_record = File(
            original_name=file.filename or "unnamed",
            sha256=file_hash,
            size_bytes=size_bytes,
            mime_type=file.content_type or "application/octet-stream",
            max_downloads=max_downloads,
            password_hash=await self.password_service.get_password_hash(password)
            if password
            else None,
            owner_id=owner_id,
            expires_at=expires_at,
        )

        self.db.add(new_file_record)
        try:
            await self.db.commit()
            await self.db.refresh(new_file_record)
        except Exception:
            await self.db.rollback()
            if uploaded_to_s3:
                await self.storage.delete_file(file_hash)
            raise
        return FileResponseSchema.model_validate(new_file_record)

    async def get_download_url(self, file_id: UUID, password: str | None = None) -> str:
        statement = select(File).where(File.id == file_id)
        result = await self.db.execute(statement)
        file_record = result.scalars().first()

        if file_record is None:
            raise HTTPException(status_code=404, detail="File not found")

        if file_record.expires_at and file_record.expires_at <= datetime.now(UTC):
            raise HTTPException(status_code=404, detail="File has expired")

        if file_record.is_password_protected and (
            not password
            or not await self.password_service.verify_password(
                password, file_record.password_hash
            )
        ):
            raise HTTPException(status_code=401, detail="invalid password")

        if file_record.max_downloads is not None:
            dec_statement = (
                update(File)
                .where(
                    File.id == file_id,
                    File.download_count < File.max_downloads,
                )
                .values(download_count=File.download_count + 1)
                .returning(File.sha256, File.original_name)
            )
            row = (await self.db.execute(dec_statement)).first()
            if row is None:
                raise HTTPException(status_code=403, detail="Download limit reached")
            await self.db.commit()
            object_key, original_name = row.sha256, row.original_name
        else:
            object_key, original_name = file_record.sha256, file_record.original_name

        presigned_url = await self.storage.create_presigned_url(
            object_key=object_key,
            filename=original_name,
            expiration=60,
        )

        if presigned_url is None:
            raise HTTPException(
                status_code=502, detail="Unable to generate download link"
            )
        return presigned_url

    async def get_single(self, file_id: UUID) -> FileResponseSchema:
        statement = select(File).where(File.id == file_id)
        result = await self.db.execute(statement)
        file_search = result.scalar_one_or_none()

        if file_search is None:
            raise HTTPException(status_code=404, detail="File not found")

        if file_search.expires_at and file_search.expires_at <= datetime.now(UTC):
            raise HTTPException(status_code=404, detail="File has expired")

        return FileResponseSchema.model_validate(file_search)

    async def file_deletion(
        self, file_id: UUID, owner_id: UUID, password: str | None = None
    ) -> StatusResponseSchema:
        statement = select(File).where(File.id == file_id)
        result = await self.db.execute(statement)
        file_record = result.scalars().first()

        if file_record is None:
            raise HTTPException(status_code=404, detail="File not found")

        if file_record.owner_id != owner_id:
            raise HTTPException(status_code=403, detail="Not enough permissions")

        if file_record.is_password_protected and (
            not password
            or not await self.password_service.verify_password(
                password, file_record.password_hash
            )
        ):
            raise HTTPException(status_code=401, detail="invalid password")

        await self._force_delete_record(file_record)
        await self.db.commit()
        return StatusResponseSchema(status="deleted")

    async def delete_expired_files(self, batch_size: int = 100) -> int:
        now = datetime.now(UTC)
        statement = (
            select(File)
            .where(File.expires_at.is_not(None))
            .where(File.expires_at <= now)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        result = await self.db.execute(statement)
        expired_files = result.scalars().all()

        for file_record in expired_files:
            await self._force_delete_record(file_record)

        await self.db.commit()
        return len(expired_files)
