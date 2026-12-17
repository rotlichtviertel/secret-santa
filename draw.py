import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


NAMES = (
    "Даня", "Ксюша", "Костя", "Артём", "Адам", "Гриша",
    "Ярик", "Платон", "Ростик", "Юля", "Настя",
)
NO_NAMES = "Все имена уже выданы. Свободных имён не осталось."


def normalize(text: str) -> str:
    return text.strip().casefold().replace("ё", "е")


BY_NAME = {normalize(name): name for name in NAMES}


@dataclass(frozen=True)
class Pair:
    giver: str
    recipient: str


class DrawError(Exception):
    """Сообщение, которое можно показать участнику."""


def choose_recipient(giver: str, remaining: set[str], available: set[str]) -> str:
    candidates = available - {giver}
    # При двух дарителях оставляем последнему имя, отличное от его собственного.
    # При трёх и более у каждого после хода ещё будет минимум один вариант.
    if len(remaining) == 2:
        (last_giver,) = remaining - {giver}
        if last_giver in available:
            return last_giver
    if not candidates:
        raise DrawError("Нет подходящего получателя. Обратись к организатору.")
    return secrets.choice(tuple(candidates))


class Draw:
    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS assignments (
                    user_id INTEGER PRIMARY KEY,
                    giver TEXT NOT NULL UNIQUE,
                    recipient TEXT NOT NULL UNIQUE,
                    CHECK (giver <> recipient)
                )
            """)

    def lookup(self, user_id: int) -> Pair | None:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT giver, recipient FROM assignments WHERE user_id = ?", (user_id,)
            ).fetchone()
            return Pair(*row) if row else None

    def assign(self, user_id: int, text: str) -> Pair:
        with closing(sqlite3.connect(self.path)) as db, db:
            # Блокируем запись до чтения, чтобы два запроса не выбрали одно имя.
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT user_id, giver, recipient FROM assignments").fetchall()
            for uid, giver, recipient in rows:
                if uid == user_id:
                    return Pair(giver, recipient)

            remaining = set(NAMES) - {row[1] for row in rows}
            available = set(NAMES) - {row[2] for row in rows}
            if not available:
                raise DrawError(NO_NAMES)
            giver = BY_NAME.get(normalize(text))
            if not giver:
                raise DrawError("Такого имени нет в списке. Напиши своё имя как в /start.")
            if giver not in remaining:
                raise DrawError(
                    "Под этим именем уже участвовали. Если это твоё имя, "
                    "обратись к организатору."
                )

            recipient = choose_recipient(giver, remaining, available)
            db.execute(
                "INSERT INTO assignments (user_id, giver, recipient) VALUES (?, ?, ?)",
                (user_id, giver, recipient),
            )
            return Pair(giver, recipient)

    def players(self) -> dict[str, int]:
        with closing(sqlite3.connect(self.path)) as db:
            return dict(db.execute("SELECT giver, user_id FROM assignments"))

    def undo(self, giver: str) -> bool:
        with closing(sqlite3.connect(self.path)) as db, db:
            result = db.execute("DELETE FROM assignments WHERE giver = ?", (giver,))
            return result.rowcount == 1

    def reset(self) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM assignments")
