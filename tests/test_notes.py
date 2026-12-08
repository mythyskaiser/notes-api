"""
Тесты REST API заметок.

Запуск (из папки проекта):
    pytest            # все тесты
    pytest -v         # подробно: имя каждого теста и результат

Каждый тест устроен по схеме «подготовка → действие → проверка»:
  1. создать нужные данные;
  2. отправить запрос;
  3. проверить код ответа, заголовки и JSON (assert).

client.post(url, json={...}) сам превращает словарь в JSON
и ставит заголовок Content-Type: application/json.
"""


# ---------------------------------------------------------------------------
# CREATE — POST /api/notes
# ---------------------------------------------------------------------------

def test_create_note_returns_201_and_location(client):
    response = client.post("/api/notes", json={"title": "Купить молоко", "content": "2 литра"})

    assert response.status_code == 201
    note = response.get_json()
    assert note["id"] == 1
    assert note["title"] == "Купить молоко"
    assert note["content"] == "2 литра"
    # Даты заполняет сама база.
    assert note["created_at"].endswith("Z")
    assert note["updated_at"] == note["created_at"]
    # Заголовок Location указывает адрес новой заметки.
    assert response.headers["Location"] == "/api/notes/1"


def test_create_note_without_content_uses_empty_string(client):
    response = client.post("/api/notes", json={"title": "Только заголовок"})

    assert response.status_code == 201
    assert response.get_json()["content"] == ""


def test_create_note_strips_title(client):
    response = client.post("/api/notes", json={"title": "   С пробелами   "})

    assert response.get_json()["title"] == "С пробелами"


def test_create_note_validation_errors_return_422(client):
    response = client.post("/api/notes", json={"title": "", "content": 123, "tittle": "опечатка"})

    assert response.status_code == 422
    error = response.get_json()["error"]
    assert error["status"] == 422
    # По каждому полю — своё сообщение.
    assert set(error["details"]) == {"title", "content", "tittle"}


def test_create_note_without_title_returns_422(client):
    response = client.post("/api/notes", json={"content": "Без заголовка"})

    assert response.status_code == 422
    assert response.get_json()["error"]["details"]["title"] == "Обязательное поле"


def test_create_note_with_too_long_title_returns_422(client):
    response = client.post("/api/notes", json={"title": "x" * 201})

    assert response.status_code == 422


def test_create_note_with_broken_json_returns_400(client):
    # Отправляем «сломанный» JSON вручную: data=строка, content_type=JSON.
    response = client.post("/api/notes", data="{title: oops", content_type="application/json")

    assert response.status_code == 400
    assert response.is_json  # даже ошибка приходит в формате JSON


def test_create_note_with_json_array_returns_400(client):
    response = client.post("/api/notes", json=["не", "объект"])

    assert response.status_code == 400


def test_create_note_without_json_content_type_returns_415(client):
    # Обычная HTML-форма вместо JSON.
    response = client.post("/api/notes", data={"title": "Форма"})

    assert response.status_code == 415


# ---------------------------------------------------------------------------
# READ — GET /api/notes и GET /api/notes/<id>
# ---------------------------------------------------------------------------

def test_get_note(client, create_note):
    created = create_note("Заметка", "Текст")

    response = client.get(f"/api/notes/{created['id']}")

    assert response.status_code == 200
    assert response.get_json() == created


def test_get_missing_note_returns_404(client):
    response = client.get("/api/notes/999")

    assert response.status_code == 404
    assert response.get_json() == {
        "error": {"status": 404, "message": "Заметка с id=999 не найдена"}
    }


def test_get_note_with_non_numeric_id_returns_404(client):
    # <int:note_id> в маршруте не совпадёт со строкой "abc".
    assert client.get("/api/notes/abc").status_code == 404


def test_list_notes_empty(client):
    response = client.get("/api/notes")

    assert response.status_code == 200
    assert response.get_json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_list_notes_newest_first(client, create_note):
    create_note("Первая")
    create_note("Вторая")

    items = client.get("/api/notes").get_json()["items"]

    assert [note["title"] for note in items] == ["Вторая", "Первая"]


def test_list_notes_pagination(client, create_note):
    for i in range(1, 6):  # заметки 1..5
        create_note(f"Заметка {i}")

    data = client.get("/api/notes?limit=2&offset=2").get_json()

    assert data["total"] == 5  # всего заметок, без учёта limit/offset
    assert [note["title"] for note in data["items"]] == ["Заметка 3", "Заметка 2"]


def test_list_notes_search(client, create_note):
    create_note("Изучить Flask", "роутинг и blueprints")
    create_note("Купить хлеб", "в магазине у дома")
    create_note("SQL", "почитать про LIKE и Flask")

    data = client.get("/api/notes?search=Flask").get_json()

    # Нашлись заметки, где "Flask" есть в заголовке ИЛИ в тексте.
    assert data["total"] == 2
    assert {note["title"] for note in data["items"]} == {"Изучить Flask", "SQL"}


def test_list_notes_invalid_limit_returns_400(client):
    assert client.get("/api/notes?limit=abc").status_code == 400
    assert client.get("/api/notes?limit=0").status_code == 400
    assert client.get("/api/notes?limit=101").status_code == 400
    assert client.get("/api/notes?offset=-1").status_code == 400


# ---------------------------------------------------------------------------
# UPDATE — PUT и PATCH /api/notes/<id>
# ---------------------------------------------------------------------------

def test_put_replaces_whole_note(client, create_note):
    note = create_note("Старый заголовок", "Старый текст")

    response = client.put(f"/api/notes/{note['id']}", json={"title": "Новый заголовок"})

    assert response.status_code == 200
    updated = response.get_json()
    assert updated["title"] == "Новый заголовок"
    # PUT заменяет заметку целиком: content не передали — он стал пустым.
    assert updated["content"] == ""
    assert updated["created_at"] == note["created_at"]  # дата создания не меняется


def test_put_requires_title(client, create_note):
    note = create_note()

    response = client.put(f"/api/notes/{note['id']}", json={"content": "Без заголовка"})

    assert response.status_code == 422


def test_patch_changes_only_given_fields(client, create_note):
    note = create_note("Заголовок", "Текст, который должен остаться")

    response = client.patch(f"/api/notes/{note['id']}", json={"title": "Новый заголовок"})

    assert response.status_code == 200
    updated = response.get_json()
    assert updated["title"] == "Новый заголовок"
    # PATCH меняет только переданные поля — текст остался прежним.
    assert updated["content"] == "Текст, который должен остаться"


def test_patch_with_empty_body_returns_422(client, create_note):
    note = create_note()

    response = client.patch(f"/api/notes/{note['id']}", json={})

    assert response.status_code == 422
    assert "body" in response.get_json()["error"]["details"]


def test_update_missing_note_returns_404(client):
    assert client.put("/api/notes/999", json={"title": "x"}).status_code == 404
    assert client.patch("/api/notes/999", json={"title": "x"}).status_code == 404


# ---------------------------------------------------------------------------
# DELETE — DELETE /api/notes/<id>
# ---------------------------------------------------------------------------

def test_delete_note(client, create_note):
    note = create_note()

    response = client.delete(f"/api/notes/{note['id']}")

    assert response.status_code == 204
    assert response.data == b""  # 204 No Content — тело пустое
    # После удаления заметки больше нет.
    assert client.get(f"/api/notes/{note['id']}").status_code == 404


def test_delete_missing_note_returns_404(client):
    assert client.delete("/api/notes/999").status_code == 404


# ---------------------------------------------------------------------------
# Общее поведение API: методы, CORS, защита от SQL-инъекций
# ---------------------------------------------------------------------------

def test_wrong_method_returns_405_with_allow_header(client):
    # DELETE на весь список не поддерживается — только на конкретную заметку.
    response = client.delete("/api/notes")

    assert response.status_code == 405
    assert response.is_json
    # Заголовок Allow подсказывает, какие методы здесь разрешены.
    assert "GET" in response.headers["Allow"]
    assert "POST" in response.headers["Allow"]


def test_cors_headers_on_regular_response(client):
    response = client.get("/api/notes", headers={"Origin": "http://localhost:3000"})

    assert response.headers["Access-Control-Allow-Origin"] == "*"


def test_cors_preflight_request(client):
    # Так браузер спрашивает перед PATCH-запросом с JSON с другого сайта.
    response = client.options(
        "/api/notes/1",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "*"
    assert "PATCH" in response.headers["Access-Control-Allow-Methods"]
    assert "Content-Type" in response.headers["Access-Control-Allow-Headers"]


def test_sql_injection_is_stored_as_plain_text(client, create_note):
    # Если бы SQL собирался через f-строку, такой заголовок мог бы удалить таблицу.
    # С параметрами `?` он сохраняется как обычный текст.
    evil = "'); DROP TABLE notes; --"
    create_note(evil)

    data = client.get("/api/notes", query_string={"search": evil}).get_json()

    assert data["total"] == 1
    assert data["items"][0]["title"] == evil
