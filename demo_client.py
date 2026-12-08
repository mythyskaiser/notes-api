"""
demo_client.py — демонстрация работы API со стороны клиента.

Скрипт проходит весь цикл CRUD и печатает каждый HTTP-запрос и ответ:
метод, адрес, код ответа, важные заголовки и тело.

Запуск:
  1. В одном терминале запустите сервер:   flask run
  2. Во втором терминале запустите скрипт: python demo_client.py

Используется только стандартная библиотека Python (urllib), чтобы было
видно, из чего состоит HTTP-запрос. В обычной работе удобнее библиотека
requests: requests.post(url, json={...}).
"""

import json
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:5000/api/notes"


def send(method: str, url: str, body: dict | None = None) -> dict | None:
    """Отправить HTTP-запрос, напечатать запрос и ответ, вернуть JSON ответа."""
    headers = {"Accept": "application/json"}  # «хочу получить ответ в JSON»
    data = None
    if body is not None:
        # Тело запроса — это байты. Превращаем словарь в JSON-строку, а её в байты.
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        # Сообщаем серверу, в каком формате тело.
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=data, headers=headers, method=method)

    print(f"\n>>> {method} {url}")
    if body is not None:
        print(f"    тело: {json.dumps(body, ensure_ascii=False)}")

    try:
        with urllib.request.urlopen(request) as response:
            status, resp_headers, raw = response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        # urllib считает коды 4xx/5xx исключением. Для API это обычные ответы,
        # поэтому просто достаём из исключения код и тело.
        status, resp_headers, raw = error.code, error.headers, error.read()

    print(f"<<< {status}")
    for name in ("Content-Type", "Location"):
        if resp_headers.get(name):
            print(f"    {name}: {resp_headers[name]}")

    if not raw:  # например, у 204 No Content тела нет
        print("    (пустое тело)")
        return None
    result = json.loads(raw)
    print("    " + json.dumps(result, ensure_ascii=False, indent=2).replace("\n", "\n    "))
    return result


def main() -> None:
    try:
        urllib.request.urlopen(BASE_URL, timeout=2)
    except urllib.error.URLError:
        print("Сервер не отвечает. Сначала запустите его командой: flask run")
        return

    # CREATE: создаём две заметки
    note = send("POST", BASE_URL, {"title": "Изучить HTTP", "content": "методы, заголовки, коды ответа"})
    send("POST", BASE_URL, {"title": "Изучить REST", "content": "ресурсы и HTTP-методы"})
    note_url = f"{BASE_URL}/{note['id']}"

    # READ: список (с поиском) и одна заметка
    send("GET", f"{BASE_URL}?search=HTTP")
    send("GET", note_url)

    # UPDATE: частичное изменение и полная замена
    send("PATCH", note_url, {"content": "методы, заголовки, коды ответа, CORS"})
    send("PUT", note_url, {"title": "HTTP изучен", "content": "готово"})

    # Ошибки: проверка данных (422) и несуществующая заметка (404)
    send("POST", BASE_URL, {"title": ""})
    send("GET", f"{BASE_URL}/999999")

    # DELETE: удаляем и убеждаемся, что заметки больше нет
    send("DELETE", note_url)
    send("GET", note_url)


if __name__ == "__main__":
    main()
