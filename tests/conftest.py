"""
conftest.py — общие «фикстуры» для тестов pytest.

Фикстура — это функция, которая готовит что-то для теста. Тест получает
результат фикстуры, просто указав её имя в аргументах:

    def test_something(client):   # pytest сам вызовет фикстуру client()
        ...

Файл conftest.py pytest находит и подключает автоматически.
"""

import pytest

from app import create_app


@pytest.fixture
def app(tmp_path):
    """
    Приложение с отдельной временной базой для каждого теста.

    tmp_path — встроенная фикстура pytest: уникальная временная папка,
    которую pytest потом удалит сам. Каждый тест начинает с пустой базой,
    поэтому тесты не зависят друг от друга и от вашей настоящей notes.db.
    """
    return create_app({
        "TESTING": True,  # режим тестирования: ошибки видны в тестах полностью
        "DATABASE": str(tmp_path / "test.db"),
    })


@pytest.fixture
def client(app):
    """
    Тестовый клиент: отправляет запросы в приложение без запуска сервера.

    client.get("/api/notes") работает как настоящий HTTP-запрос,
    только без сети, поэтому тесты выполняются быстро.
    """
    return app.test_client()


@pytest.fixture
def create_note(client):
    """
    Вспомогательная фикстура: создать заметку одной строкой.

    Использование в тесте:  note = create_note("Заголовок", "Текст")
    """
    def _create(title="Тестовая заметка", content="Текст заметки"):
        response = client.post("/api/notes", json={"title": title, "content": content})
        assert response.status_code == 201
        return response.get_json()

    return _create
