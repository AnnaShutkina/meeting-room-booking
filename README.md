# Сервис бронирования переговорных

FastAPI + PostgreSQL, асинхронный SQLAlchemy, Alembic. Слои: `main.py` (HTTP-адаптеры) → `services.py` (правила) → SQLAlchemy-модели/БД. Внешний календарь изолирован в `calendar.py`.

## Запуск
Скопируйте `.env.example` в `.env`, задайте `SECRET_KEY` и выполните `docker compose up --build -d`. Swagger: http://localhost:8000/docs. Пользователи: alice/alice-secret, bob/bob-secret, admin/admin-secret.

```bash
curl http://localhost:8000/api/v1/health
```
Проверка приёмочных тестов:
```bash
BASE_URL=http://localhost:8000/api/v1 CALENDAR_STUB_URL=http://localhost:9000 pytest tests/acceptance -v
```
Расширение: оборудование переговорных; поле `equipment` при создании, фильтр `GET /resources?equipment=projector`.
