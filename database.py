"""
database.py — всё, что касается базы данных SQLite.

Здесь два уровня:
  1. Подключение: как открыть соединение с базой и когда его закрыть.
  2. SQL-запросы: функции list_notes, get_note, create_note, update_note,
     delete_note. Каждая выполняет «чистый» SQL и возвращает обычные
     Python-словари.

Почему SQL вынесен в отдельный файл?
Маршруты (notes.py) отвечают за HTTP: разбирают запрос и выбирают код ответа.
Этот файл отвечает за хранение данных. Если когда-нибудь вы перейдёте
с SQLite на PostgreSQL, менять придётся в основном этот файл, а маршруты
останутся прежними. Такое разделение называют «слоями» приложения.

Модуль sqlite3 входит в стандартную библиотеку Python, ставить его не нужно.
"""

import sqlite3
from pathlib import Path

from flask import Flask, current_app, g

# Путь к файлу со схемой. Path(__file__).parent — папка, где лежит этот файл,
# поэтому schema.sql найдётся, из какой бы папки вы ни запустили приложение.
SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# Какие колонки возвращаем клиенту. Один список для всех SELECT-запросов,
# чтобы ответ API всегда содержал одинаковый набор полей.
NOTE_COLUMNS = "id, title, content, created_at, updated_at"

# Текущее время в UTC в формате ISO 8601. Это выражение SQL, а не Python:
# SQLite вычисляет его сам в момент выполнения запроса.
SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


# ---------------------------------------------------------------------------
# 1. Подключение к базе
# ---------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    """
    Вернуть соединение с базой для текущего HTTP-запроса.

    `g` — специальный объект Flask, который «живёт» ровно один запрос.
    При первом вызове get_db() в запросе мы открываем соединение и кладём его
    в g. Повторные вызовы в том же запросе получают уже открытое соединение.
    Когда запрос закончится, Flask вызовет close_db() и соединение закроется.
    """
    if "db" not in g:
        # current_app — текущее приложение Flask, из его настроек берём путь к файлу.
        g.db = sqlite3.connect(current_app.config["DATABASE"])

        # По умолчанию sqlite3 возвращает строки как кортежи: (1, 'Заголовок', ...).
        # sqlite3.Row позволяет обращаться к колонкам по имени: row["title"],
        # и легко превращается в словарь через dict(row).
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(exception: BaseException | None = None) -> None:
    """Закрыть соединение, если оно было открыто в этом запросе."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    """Создать таблицы по описанию из schema.sql (если их ещё нет)."""
    db = get_db()
    # executescript выполняет сразу несколько SQL-команд из одной строки.
    db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def init_app(app: Flask) -> None:
    """
    Подключить базу к приложению. Вызывается один раз из create_app().

    - teardown_appcontext: Flask будет вызывать close_db после каждого запроса,
      даже если в обработчике произошла ошибка.
    - init_db: создаём таблицы сразу при старте. app_context() нужен потому,
      что get_db() использует `g` и `current_app`, а они существуют только
      внутри «контекста приложения».
    """
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()


# ---------------------------------------------------------------------------
# 2. SQL-запросы для заметок
#
# ВАЖНО про безопасность: значения от пользователя мы НИКОГДА не вставляем
# в текст SQL через f-строки или конкатенацию. Вместо этого пишем знак `?`,
# а сами значения передаём отдельным списком. sqlite3 подставит их безопасно.
#
#   Плохо:  f"SELECT * FROM notes WHERE title = '{title}'"
#           если title = "'; DROP TABLE notes; --" — таблица будет удалена
#           (это называется SQL-инъекция).
#   Хорошо: "SELECT * FROM notes WHERE title = ?", [title]
# ---------------------------------------------------------------------------

def list_notes(search: str, limit: int, offset: int) -> tuple[list[dict], int]:
    """
    Вернуть страницу заметок и общее количество найденных.

    search — строка для поиска в заголовке и тексте ("" — без фильтра).
    limit  — сколько заметок вернуть (размер страницы).
    offset — сколько заметок пропустить с начала (номер страницы * limit).

    Возвращает кортеж: (список заметок, сколько всего подходит под фильтр).
    Общее количество нужно клиенту, чтобы показать «страница 2 из 5».
    """
    db = get_db()

    # Собираем условие WHERE. Сам текст условия мы пишем сами (это не
    # пользовательский ввод), поэтому вставить его f-строкой безопасно.
    # Пользовательская строка search попадает в запрос только через `?`.
    where_sql = ""
    params: list = []
    if search:
        # LIKE '%слово%' — «содержит слово». Знак % означает «любые символы».
        # Учтите: в SQLite LIKE не различает регистр только для латиницы;
        # для кириллицы "Заметка" и "заметка" считаются разными строками.
        where_sql = "WHERE title LIKE ? OR content LIKE ?"
        pattern = f"%{search}%"
        params = [pattern, pattern]

    # COUNT(*) — сколько строк подходит под условие (без учёта limit/offset).
    total = db.execute(f"SELECT COUNT(*) FROM notes {where_sql}", params).fetchone()[0]

    # ORDER BY id DESC — сначала новые заметки.
    # LIMIT ? OFFSET ? — постраничный вывод (пагинация).
    rows = db.execute(
        f"""
        SELECT {NOTE_COLUMNS}
        FROM notes
        {where_sql}
        ORDER BY id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()

    # Каждую sqlite3.Row превращаем в обычный dict, чтобы Flask смог отдать его как JSON.
    return [dict(row) for row in rows], total


def get_note(note_id: int) -> dict | None:
    """Вернуть одну заметку по id или None, если такой нет."""
    row = get_db().execute(
        f"SELECT {NOTE_COLUMNS} FROM notes WHERE id = ?",
        [note_id],
    ).fetchone()  # fetchone() вернёт одну строку или None, если ничего не нашлось
    return dict(row) if row is not None else None


def create_note(title: str, content: str) -> dict:
    """Создать заметку и вернуть её со всеми полями (включая id и даты)."""
    db = get_db()
    cursor = db.execute(
        "INSERT INTO notes (title, content) VALUES (?, ?)",
        [title, content],
    )
    # commit() сохраняет изменения в файл. Без него INSERT/UPDATE/DELETE
    # «откатятся», когда соединение закроется.
    db.commit()

    # lastrowid — id, который база только что выдала новой строке.
    # Перечитываем заметку целиком, чтобы вернуть и created_at/updated_at,
    # которые заполнила сама база.
    return get_note(cursor.lastrowid)


def update_note(note_id: int, fields: dict) -> dict | None:
    """
    Обновить указанные поля заметки. Вернуть обновлённую заметку
    или None, если заметки с таким id нет.

    fields — словарь только с теми полями, которые нужно изменить,
    например {"title": "Новый заголовок"}. Ключи уже проверены в validation.py,
    там могут быть только "title" и "content".
    """
    # Собираем часть запроса "SET title = ?, content = ?".
    # Имена колонок берём из ключей словаря. Это безопасно только потому, что
    # validation.py пропускает лишь разрешённые имена полей. Значения при этом
    # всё равно передаются через `?`.
    set_parts = [f"{column} = ?" for column in fields]
    set_parts.append(f"updated_at = {SQL_NOW}")  # при любом изменении обновляем дату
    params = [*fields.values(), note_id]

    db = get_db()
    cursor = db.execute(
        f"UPDATE notes SET {', '.join(set_parts)} WHERE id = ?",
        params,
    )
    db.commit()

    # rowcount — сколько строк изменил запрос. 0 значит, что заметки с таким id нет.
    if cursor.rowcount == 0:
        return None
    return get_note(note_id)


def delete_note(note_id: int) -> bool:
    """Удалить заметку. Вернуть True, если она была, и False, если её не нашли."""
    db = get_db()
    cursor = db.execute("DELETE FROM notes WHERE id = ?", [note_id])
    db.commit()
    return cursor.rowcount > 0
