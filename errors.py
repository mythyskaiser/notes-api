"""
errors.py — единый формат ошибок в JSON.

По умолчанию Flask отвечает на ошибки HTML-страницей вида
"<h1>Not Found</h1>". Для API это неудобно: клиент (фронтенд, мобильное
приложение, другой сервис) ждёт JSON. Поэтому все ошибки мы отдаём
в одинаковом виде:

    {
      "error": {
        "status": 404,
        "message": "Заметка с id=5 не найдена"
      }
    }

Если ошибок валидации несколько, добавляется поле "details":

    {
      "error": {
        "status": 422,
        "message": "Данные не прошли проверку",
        "details": {"title": "Обязательное поле"}
      }
    }

Один формат для всех ошибок — признак хорошего API: клиенту достаточно
одного обработчика ошибок на все случаи.
"""

from flask import Flask, Response, jsonify
from werkzeug.exceptions import HTTPException


def error_response(status: int, message: str, details: dict | None = None) -> Response:
    """
    Собрать JSON-ответ с ошибкой.

    jsonify превращает словарь в JSON-ответ и ставит заголовок
    Content-Type: application/json. Код ответа по умолчанию 200,
    поэтому меняем его на нужный.
    """
    body: dict = {"error": {"status": status, "message": message}}
    if details:
        body["error"]["details"] = details

    response = jsonify(body)
    response.status_code = status
    return response


def register_error_handlers(app: Flask) -> None:
    """Подключить обработчики ошибок к приложению (вызывается из create_app)."""

    # HTTPException — базовый класс всех HTTP-ошибок в Flask/Werkzeug:
    # NotFound (404), MethodNotAllowed (405), BadRequest (400) и т.д.
    # Сюда же попадают ошибки, которые мы вызываем сами через abort(404, ...).
    # Если где-то в коде случится непредвиденное исключение (баг), Flask
    # превратит его в InternalServerError (500), и оно тоже придёт сюда.
    # Исключение — режим отладки (--debug): тогда Flask показывает трассировку
    # ошибки, чтобы её было удобнее искать.
    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        # error.code — код ответа (404, 405...), error.description — текст ошибки.
        # Текст мы задаём сами, например abort(404, description="Заметка не найдена").
        response = error_response(error.code, error.description)

        # У некоторых ошибок есть важные служебные заголовки. Например, ответ
        # 405 Method Not Allowed по стандарту HTTP должен содержать заголовок
        # Allow со списком разрешённых методов: "Allow: GET, POST".
        # Переносим такие заголовки в наш ответ. Content-Type не трогаем:
        # у нас JSON, а стандартный ответ Flask был бы HTML.
        for name, value in error.get_headers():
            if name.lower() != "content-type":
                response.headers[name] = value
        return response
