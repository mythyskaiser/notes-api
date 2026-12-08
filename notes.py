"""
notes.py — маршруты (эндпоинты) REST API для заметок.

Здесь соединяются HTTP и данные: разбираем запрос, проверяем данные,
вызываем функцию из database.py и выбираем код ответа.

Как CRUD ложится на HTTP-методы (это и есть основа REST):

    Действие   Метод   URL                  Успешный ответ
    --------   ------  -------------------  ------------------------------
    Create     POST    /api/notes           201 Created + новая заметка
    Read       GET     /api/notes           200 OK + список заметок
    Read       GET     /api/notes/<id>      200 OK + одна заметка
    Update     PUT     /api/notes/<id>      200 OK (замена целиком)
    Update     PATCH   /api/notes/<id>      200 OK (изменение части полей)
    Delete     DELETE  /api/notes/<id>      204 No Content (пустое тело)

Обратите внимание: в URL только существительные (notes), а действие
задаёт метод. Не /api/createNote или /api/deleteNote?id=5,
а POST /api/notes и DELETE /api/notes/5.
"""

from flask import Blueprint, abort, jsonify, request, url_for

import database
from errors import error_response
from validation import validate_note

# Blueprint — «модуль» маршрутов Flask. Все маршруты ниже получат префикс
# /api/notes. В app.py этот blueprint подключается к приложению.
# Когда разделов станет много (заметки, пользователи, теги), у каждого
# будет свой blueprint в своём файле.
notes_bp = Blueprint("notes", __name__, url_prefix="/api/notes")


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

def get_json_body() -> dict:
    """
    Достать JSON из тела запроса или прервать запрос с понятной ошибкой.

    abort(код, description=...) сразу прерывает обработку запроса и вызывает
    обработчик ошибок из errors.py. Это похоже на raise: код после abort
    не выполняется.
    """
    # Клиент обязан сообщить, в каком формате тело запроса.
    # Заголовок Content-Type: application/json означает «в теле JSON».
    # Если формат другой, отвечаем 415 Unsupported Media Type.
    if not request.is_json:
        abort(415, description="Ожидается заголовок Content-Type: application/json")

    # silent=True: при сломанном JSON вернуть None, а не выбросить исключение.
    # Тогда ошибку мы оформим сами.
    data = request.get_json(silent=True)

    # Тело должно быть JSON-объектом {...}, а не списком [...], числом или строкой.
    if not isinstance(data, dict):
        abort(400, description="Тело запроса должно быть корректным JSON-объектом: {...}")
    return data


def parse_int_arg(name: str, default: int, min_value: int, max_value: int | None = None) -> int:
    """
    Прочитать целое число из query-параметров URL, например ?limit=10.

    request.args — словарь параметров после знака ? в URL.
    Все значения в нём — строки, поэтому их нужно превратить в числа и проверить.
    """
    raw = request.args.get(name)
    if raw is None:  # параметр не передан, берём значение по умолчанию
        return default

    try:
        value = int(raw)
    except ValueError:
        abort(400, description=f"Параметр '{name}' должен быть целым числом")

    if value < min_value or (max_value is not None and value > max_value):
        limits = f"от {min_value}" + (f" до {max_value}" if max_value is not None else "")
        abort(400, description=f"Параметр '{name}' должен быть {limits}")
    return value


def not_found(note_id: int):
    """Прервать запрос с ошибкой 404 Not Found."""
    abort(404, description=f"Заметка с id={note_id} не найдена")


# ---------------------------------------------------------------------------
# Маршруты
#
# @notes_bp.get("/<int:note_id>") означает: «на GET-запрос по адресу
# /api/notes/<число> вызвать функцию ниже». <int:note_id> — переменная часть
# URL. Flask сам превратит её в int и передаст в функцию аргументом note_id.
# Если там не число (/api/notes/abc), Flask сразу ответит 404.
#
# Короткие декораторы .get/.post/.put/.patch/.delete — то же самое, что
# @notes_bp.route("...", methods=["GET"]) и т.д.
# ---------------------------------------------------------------------------

@notes_bp.get("")
def list_notes():
    """
    GET /api/notes — список заметок.

    Необязательные query-параметры:
      ?search=текст  — искать в заголовке и тексте
      ?limit=20      — сколько заметок вернуть (1..100)
      ?offset=0      — сколько пропустить (для перехода по страницам)

    Пример: GET /api/notes?search=flask&limit=10&offset=10 — вторая страница
    по 10 заметок, где встречается слово "flask".
    """
    search = request.args.get("search", "").strip()
    limit = parse_int_arg("limit", default=20, min_value=1, max_value=100)
    offset = parse_int_arg("offset", default=0, min_value=0)

    items, total = database.list_notes(search, limit, offset)

    # Кроме самих заметок возвращаем данные для пагинации:
    # по ним клиент поймёт, есть ли следующая страница (offset + limit < total).
    # jsonify превращает словарь в JSON-ответ с кодом 200 OK (код по умолчанию).
    return jsonify({
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    })


@notes_bp.get("/<int:note_id>")
def get_note(note_id: int):
    """GET /api/notes/<id> — одна заметка. 200 OK или 404 Not Found."""
    note = database.get_note(note_id)
    if note is None:
        not_found(note_id)
    return jsonify(note)


@notes_bp.post("")
def create_note():
    """
    POST /api/notes — создать заметку.

    Тело запроса: {"title": "Заголовок", "content": "Текст"}
    Ответ: 201 Created, в теле созданная заметка,
           а в заголовке Location — её адрес (/api/notes/<новый id>).
    """
    data = get_json_body()

    clean, errors = validate_note(data, partial=False)
    if errors:
        # 422 Unprocessable Entity: JSON корректный, но данные не прошли
        # проверку (например, пустой заголовок). Сравните с 400 Bad Request:
        # там сломан сам запрос, например JSON с синтаксической ошибкой.
        return error_response(422, "Данные не прошли проверку", errors)

    note = database.create_note(clean["title"], clean["content"])

    # url_for строит URL по имени функции-обработчика: "notes.get_note"
    # = blueprint "notes" + функция get_note. Если когда-нибудь поменять
    # адрес маршрута, url_for подстроится сам, вручную менять ничего не придётся.
    location = url_for("notes.get_note", note_id=note["id"])

    # Кортеж из трёх элементов: (тело, код ответа, дополнительные заголовки).
    return jsonify(note), 201, {"Location": location}


@notes_bp.put("/<int:note_id>")
def replace_note(note_id: int):
    """
    PUT /api/notes/<id> — заменить заметку целиком.

    Тело: {"title": "...", "content": "..."}. title обязателен.
    Если content не передан, он станет пустым: PUT означает «вот новая
    версия ресурса целиком», а не «поменяй что-то одно».

    PUT идемпотентен: если отправить один и тот же PUT 10 раз подряд,
    результат будет таким же, как после первого раза.
    """
    data = get_json_body()

    clean, errors = validate_note(data, partial=False)
    if errors:
        return error_response(422, "Данные не прошли проверку", errors)

    # Создавать заметку через PUT с произвольным id мы не разрешаем.
    # Если её нет, отвечаем 404, а создавать нужно через POST.
    note = database.update_note(note_id, clean)
    if note is None:
        not_found(note_id)
    return jsonify(note)


@notes_bp.patch("/<int:note_id>")
def update_note(note_id: int):
    """
    PATCH /api/notes/<id> — изменить только переданные поля.

    Например, тело {"title": "Новый заголовок"} поменяет только заголовок,
    а текст заметки останется прежним.
    """
    data = get_json_body()

    clean, errors = validate_note(data, partial=True)
    if errors:
        return error_response(422, "Данные не прошли проверку", errors)

    note = database.update_note(note_id, clean)
    if note is None:
        not_found(note_id)
    return jsonify(note)


@notes_bp.delete("/<int:note_id>")
def delete_note(note_id: int):
    """
    DELETE /api/notes/<id> — удалить заметку.

    Ответ 204 No Content: всё прошло успешно, но в теле ответа ничего нет.
    Возвращать удалённую заметку не нужно.
    """
    if not database.delete_note(note_id):
        not_found(note_id)
    return "", 204
