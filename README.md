# S3 Cloud

![Python](https://shields.io)
![FastAPI](https://shields.io)
![PostgreSQL](https://shields.io)
![S3](https://shields.io)
![uv](https://shields.io)

Учебный пет-проект асинхронного файлообменника на FastAPI, PostgreSQL и S3-совместимом хранилище (Garage).

## Что умеет

- **Авторизация:** регистрация и вход пользователей по JWT.
- **Дедупликация по SHA-256:** одинаковые файлы сохраняются в S3-бакет один раз (с защитой транзакций через `pg_advisory_xact_lock`).
- **Настройки доступа к файлу:** защита паролем (`X-File-Password`), лимит на количество скачиваний и срок жизни (TTL) с фоновой очисткой.
- **Скачивание через S3:** выдача временных подписанных ссылок (Presigned URLs) через редирект без проксирования трафика через бэкенд.

## Основные эндпоинты

| Метод    | Путь                    |       Доступ       | Описание                                                    |
| :------- | :---------------------- | :----------------: | :---------------------------------------------------------- |
| `POST`   | `/users/`               |     Публичный      | Регистрация пользователя                                    |
| `POST`   | `/users/login`          |     Публичный      | Получение JWT-токена                                        |
| `GET`    | `/users/me`             |       Токен        | Информация о текущем пользователе                           |
| `POST`   | `/files/`               |       Токен        | Загрузка файла (опционально: пароль, TTL, лимит скачиваний) |
| `GET`    | `/files/{file_id}/info` |     Публичный      | Метаданные файла                                            |
| `GET`    | `/files/{file_id}`      | Публичный / Пароль | Редирект на скачивание файла из S3                          |
| `DELETE` | `/files/{file_id}`      |       Токен        | Удаление файла владельцем                                   |

## Локальный запуск

1. **Клонируйте репозиторий и создайте `.env`:**

   ```bash
   git clone https://github.com
   cd s3_cloud/cloud
   cp .env.example .env
   ```

2. **Запустите PostgreSQL и Garage в Docker:**

   ```bash
   docker compose up -d
   ```

   <details>
   <summary>Первичная настройка бакета в чистом контейнере Garage</summary>

   ```bash
   # Узнать ID ноды
   docker exec -it garage_s3 /garage status

   # Назначить зону и выделить место
   docker exec -it garage_s3 /garage layout assign -z dc1 -c 10G <NODE_ID>
   docker exec -it garage_s3 /garage layout apply --version 1

   # Создать бакет, ключ и выдать права
   docker exec -it garage_s3 /garage bucket create cloud-files
   docker exec -it garage_s3 /garage key create cloud-app-key
   docker exec -it garage_s3 /garage bucket allow --read --write --owner cloud-files --key cloud-app-key
   ```

   </details>

3. **Установите зависимости и запустите сервер:**
   ```bash
   uv sync
   uv run app
   ```
   Swagger UI откроется по адресу `http://127.0.0`.

## Тесты и проверки

Тесты используют `testcontainers` и автоматически поднимают временный контейнер PostgreSQL:

```bash
uv run pytest -v
uv run ruff check .
uv run pyright
```
