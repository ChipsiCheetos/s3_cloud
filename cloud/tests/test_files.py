from unittest.mock import AsyncMock

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_file_success(auth_client: AsyncClient) -> None:
    file_payload = {"file": ("test.mp4", b"fake video content", "video/mp4")}
    response = await auth_client.post("/files/", files=file_payload)
    assert response.status_code == 200
    data = response.json()
    expected_keys = {
        "id",
        "original_name",
        "checksum",
        "size_bytes",
        "mime_type",
        "expires_at",
        "created_at",
        "max_downloads",
        "download_count",
        "owner_id",
    }
    assert expected_keys.issubset(data.keys())
    assert data["is_password_protected"] is False


@pytest.mark.asyncio
async def test_file_deduplication(
    auth_client: AsyncClient, mock_s3_storage: dict[str, AsyncMock]
) -> None:
    content = b"identical file content for sha256 deduplication"
    res1 = await auth_client.post(
        "/files/", files={"file": ("first.txt", content, "text/plain")}
    )
    res2 = await auth_client.post(
        "/files/", files={"file": ("second.txt", content, "text/plain")}
    )

    assert res1.status_code == 200
    assert res2.status_code == 200
    assert res1.json()["checksum"] == res2.json()["checksum"]
    assert mock_s3_storage["upload_file"].await_count == 1


@pytest.mark.asyncio
async def test_get_download_url_success(
    client: AsyncClient, uploaded_file: dict
) -> None:
    response = await client.get(f"/files/{uploaded_file['id']}")
    assert response.status_code == 307
    assert response.headers["location"] == "https://s3.test"


@pytest.mark.asyncio
async def test_download_with_password_and_limit(auth_client: AsyncClient) -> None:
    res = await auth_client.post(
        "/files/",
        files={"file": ("secret.txt", b"top secret", "text/plain")},
        data={"password": "my_secret_password", "max_downloads": 1},
    )
    assert res.status_code == 200
    file_id = res.json()["id"]
    assert res.json()["is_password_protected"] is True

    no_pass = await auth_client.get(f"/files/{file_id}")
    assert no_pass.status_code == 401

    wrong_pass = await auth_client.get(
        f"/files/{file_id}", headers={"X-File-Password": "wrong"}
    )
    assert wrong_pass.status_code == 401

    ok_download = await auth_client.get(
        f"/files/{file_id}", headers={"X-File-Password": "my_secret_password"}
    )
    assert ok_download.status_code == 307

    limit_exceeded = await auth_client.get(
        f"/files/{file_id}", headers={"X-File-Password": "my_secret_password"}
    )
    assert limit_exceeded.status_code == 403


@pytest.mark.asyncio
async def test_delete_file_forbidden_for_other_user(
    client: AsyncClient, uploaded_file: dict
) -> None:
    other_user = {"email": "attacker@example.com", "password": "strongpassword123"}
    await client.post("/users/", json=other_user)
    login = await client.post(
        "/users/login",
        data={"username": other_user["email"], "password": other_user["password"]},
    )
    token = login.json()["access_token"]

    res = await client.delete(
        f"/files/{uploaded_file['id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_delete_file_success(
    auth_client: AsyncClient, uploaded_file: dict
) -> None:
    response = await auth_client.delete(f"/files/{uploaded_file['id']}")
    assert response.status_code == 200
    get_response = await auth_client.get(f"/files/{uploaded_file['id']}")
    assert get_response.status_code == 404
