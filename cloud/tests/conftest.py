import os
from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from testcontainers.community.postgres import PostgresContainer

os.environ["DATABASE_URL"] = "postgresql+asyncpg://stub:stub@localhost:5432/stub"
os.environ["JWT_SECRET_KEY"] = "mock_secret_key_for_testing_1234567890"
os.environ["S3_ENDPOINT_URL"] = "http://localhost:9000"
os.environ["S3_BUCKET_NAME"] = "test-bucket"
os.environ["S3_ACCESS_KEY_ID"] = "mock_access_key"
os.environ["S3_SECRET_ACCESS_KEY"] = "mock_secret_key"

from src.database import Base, get_db
from src.main import app


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer]:
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres


@pytest.fixture
async def db_engine(
    postgres_container: PostgresContainer,
) -> AsyncGenerator[AsyncEngine]:
    db_url = postgres_container.get_connection_url().replace(
        "postgresql+psycopg2://", "postgresql+asyncpg://"
    )
    engine = create_async_engine(db_url, poolclass=NullPool)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def client(db_engine: AsyncEngine) -> AsyncGenerator[AsyncClient]:
    testing_session_local = async_sessionmaker(
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        bind=db_engine,
        class_=AsyncSession,
    )

    async def override_get_db() -> AsyncGenerator[AsyncSession]:
        async with testing_session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
async def auth_client(client: AsyncClient) -> AsyncClient:
    user_payload = {"email": "testuser@example.com", "password": "strongpassword123"}
    reg_res = await client.post("/users/", json=user_payload)
    assert reg_res.status_code == 201, (
        f"Reg failed: {reg_res.status_code} {reg_res.text}"
    )

    login_res = await client.post(
        "/users/login",
        data={"username": user_payload["email"], "password": user_payload["password"]},
    )
    assert login_res.status_code == 200, (
        f"Login failed: {login_res.status_code} {login_res.text}"
    )
    token = login_res.json()["access_token"]

    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture(autouse=True)
def mock_s3_storage(monkeypatch: pytest.MonkeyPatch) -> dict[str, AsyncMock]:
    from src.storage import S3Storage

    mocks = {
        "upload_file": AsyncMock(return_value=None),
        "create_presigned_url": AsyncMock(return_value="https://s3.test"),
        "delete_file": AsyncMock(return_value=None),
    }

    monkeypatch.setattr(S3Storage, "upload_file", mocks["upload_file"])
    monkeypatch.setattr(
        S3Storage, "create_presigned_url", mocks["create_presigned_url"]
    )
    monkeypatch.setattr(S3Storage, "delete_file", mocks["delete_file"])
    return mocks


@pytest.fixture
async def uploaded_file(auth_client: AsyncClient) -> dict:
    file_payload = {"file": ("test.mp4", b"fake video content", "video/mp4")}
    response = await auth_client.post("/files/", files=file_payload)
    assert response.status_code == 200
    return response.json()
