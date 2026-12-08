"""
app.py — точка входа: здесь создаётся и настраивается Flask-приложение.

Запуск (из папки проекта, с активированным виртуальным окружением):

    flask run --debug        # Flask сам найдёт app.py и функцию create_app
    # или
    python app.py

После запуска API доступен по адресу http://127.0.0.1:5000

Как устроен проект:
    app.py         — создание приложения, настройки, CORS   (вы здесь)
    notes.py       — маршруты /api/notes (HTTP-слой)
    validation.py  — проверка входящих данных
    database.py    — подключение к SQLite и SQL-запросы
    errors.py      — ошибки в формате JSON
    schema.sql     — структура таблицы в базе
"""

import os
from pathlib import Path

from flask import Flask, current_app, jsonify

import database
from errors import register_error_handlers
from notes import notes_bp

# Папка проекта: здесь по умолчанию будет лежать файл базы notes.db.
BASE_DIR = Path(__file__).parent


def create_app(test_config: dict | None = None) -> Flask:
    """
    Создать и настроить приложение. Такую функцию называют «фабрикой приложения».

    Почему фабрика, а не просто `app = Flask(__name__)` в начале файла?
    Так можно создать несколько независимых приложений с разными настройками.
    Тесты (tests/conftest.py) этим пользуются: для каждого теста создаётся
    своё приложение с отдельной временной базой, и тесты не мешают друг другу.

    test_config — настройки, которые перекрывают обычные (используется в тестах).
    """
    # __name__ подсказывает Flask, где находится приложение.
    app = Flask(__name__)

    # --- Настройки ---------------------------------------------------------
    # os.environ.get("ИМЯ", значение_по_умолчанию) читает переменную окружения.
    # Так настройки можно менять без правки кода:
    #   NOTES_DB_PATH=/tmp/other.db flask run
    app.config.from_mapping(
        # Путь к файлу базы SQLite. Если файла нет, SQLite создаст его сам.
        DATABASE=os.environ.get("NOTES_DB_PATH", str(BASE_DIR / "notes.db")),
        # С каких сайтов браузеру разрешено обращаться к API (см. add_cors_headers).
        # "*" — с любых. В настоящем проекте здесь указывают адрес своего
        # фронтенда, например "https://my-notes-app.com".
        CORS_ALLOWED_ORIGIN=os.environ.get("CORS_ALLOWED_ORIGIN", "*"),
    )
    if test_config:
        app.config.update(test_config)

    # --- Формат JSON -------------------------------------------------------
    # ensure_ascii=False: кириллица в ответах останется кириллицей,
    # а не превратится в "Зам...".
    app.json.ensure_ascii = False
    # sort_keys=False: поля в ответе идут в том порядке, в каком они есть
    # в словаре (id, title, content...), а не по алфавиту.
    app.json.sort_keys = False

    # --- Подключаем части приложения ---------------------------------------
    database.init_app(app)          # база: закрытие соединений + создание таблиц
    register_error_handlers(app)    # ошибки в JSON вместо HTML
    app.register_blueprint(notes_bp)  # маршруты /api/notes/...
    app.after_request(add_cors_headers)  # CORS-заголовки к каждому ответу

    # --- Главная страница --------------------------------------------------
    # Небольшая подсказка, если открыть http://127.0.0.1:5000/ в браузере.
    @app.get("/")
    def index():
        return jsonify({
            "service": "notes-api",
            "endpoints": {
                "GET /api/notes": "список заметок (?search=, ?limit=, ?offset=)",
                "POST /api/notes": "создать заметку",
                "GET /api/notes/<id>": "получить заметку",
                "PUT /api/notes/<id>": "заменить заметку целиком",
                "PATCH /api/notes/<id>": "изменить часть полей",
                "DELETE /api/notes/<id>": "удалить заметку",
            },
        })

    return app


def add_cors_headers(response):
    """
    Добавить CORS-заголовки к каждому ответу.

    Что такое CORS (Cross-Origin Resource Sharing):
    Браузер по умолчанию не даёт JavaScript со страницы одного сайта
    (например, http://localhost:3000, где работает фронтенд) читать ответы
    с другого «источника» (origin), например нашего API на
    http://127.0.0.1:5000. Это защита пользователей, она называется
    Same-Origin Policy. Origin — это схема + домен + порт вместе.

    Чтобы браузер разрешил такой запрос, сервер должен явно ответить
    заголовками «я разрешаю»:
      Access-Control-Allow-Origin  — каким сайтам можно обращаться;
      Access-Control-Allow-Methods — какие методы можно использовать;
      Access-Control-Allow-Headers — какие заголовки можно присылать.

    Для «непростых» запросов (PUT, PATCH, DELETE или POST с JSON) браузер
    сначала сам отправляет предварительный запрос (preflight) методом OPTIONS:
    «можно ли?». Flask отвечает на OPTIONS автоматически, а эта функция
    добавляет к ответу нужные заголовки.

    ВАЖНО: CORS — правило только для браузеров. curl, Postman, Python
    и другие серверы его не проверяют.

    В реальных проектах обычно ставят готовое расширение flask-cors.
    Здесь CORS сделан вручную, чтобы было видно, что внутри это просто
    несколько заголовков.

    after_request: Flask вызывает эту функцию после каждого обработчика
    (и для ошибок тоже) и передаёт ей готовый ответ, который можно дополнить.
    """
    response.headers["Access-Control-Allow-Origin"] = current_app.config["CORS_ALLOWED_ORIGIN"]
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    # Браузер может запомнить ответ на preflight на 10 минут (600 секунд)
    # и не спрашивать перед каждым запросом.
    response.headers["Access-Control-Max-Age"] = "600"
    return response


# Этот блок выполняется, только если запустить файл напрямую: python app.py
# При импорте (например, из тестов) он не выполняется.
if __name__ == "__main__":
    # debug=True: сервер перезапускается при изменении кода и показывает
    # подробные ошибки. Только для разработки, не для продакшена!
    create_app().run(debug=True)
