import asyncio
import logging
import os
import sqlite3
from pathlib import Path
from time import monotonic

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject, CommandStart, ExceptionTypeFilter
from aiogram.types import ErrorEvent, Message
from aiogram.utils.token import TokenValidationError

from draw import BY_NAME, NAMES, NO_NAMES, Draw, DrawError, Pair, normalize


WELCOME = (
    "🎄 Привет! Сыграем в Тайного Санту?\n\n"
    "Напиши своё имя одним сообщением. Я выберу, кому ты даришь подарок. "
    "Сохрани имя получателя в секрете до обмена подарками! 🤫\n\n"
    "Участники игры\n" + ", ".join(NAMES) + "\n\n"
    "Участвовать можно один раз. Чтобы вспомнить, кому даришь, нажми /start."
)
ADMIN_HELP = (
    "🎅 Команды организатора\n"
    "/status — сколько имён выдано и сколько осталось\n"
    "/players — кто уже участвовал и кого ещё ждём\n"
    "/undo Даня — отменить результат дарителя Дани и освободить получателя\n"
    "/reset — начать новую игру с подтверждением\n\n"
    "После отмены предупреди участника, что старый результат больше не действует."
)


def result_text(pair: Pair) -> str:
    return (
        f"🎅 {pair.giver}, ты теперь Тайный Санта!\n\n"
        f"🎁 Твой подарок получит {pair.recipient}.\n\n"
        "Никому не рассказывай, кому ты даришь подарок 🤫"
    )


def create_dispatcher(draw: Draw, admin_id: int) -> Dispatcher:
    dp = Dispatcher()
    private = Router()
    private.message.filter(F.chat.type == ChatType.PRIVATE, F.from_user)
    dp.include_router(private)
    reset_until = 0.0

    @private.message(CommandStart())
    async def start(message: Message):
        pair = await asyncio.to_thread(draw.lookup, message.from_user.id)
        if pair:
            await message.answer(result_text(pair))
        elif len(await asyncio.to_thread(draw.players)) == len(NAMES):
            await message.answer(NO_NAMES)
        else:
            await message.answer(WELCOME)

    @private.message(Command("myid"))
    async def my_id(message: Message):
        await message.answer(f"Твой Telegram ID — {message.from_user.id}")

    @private.message(Command("admin", "status", "players", "undo", "reset", "confirm_reset"))
    async def admin(message: Message, command: CommandObject):
        nonlocal reset_until
        if not admin_id or message.from_user.id != admin_id:
            await message.answer("Эта команда доступна только организатору.")
            return

        match command.command:
            case "admin":
                await message.answer(ADMIN_HELP)
            case "status":
                count = len(await asyncio.to_thread(draw.players))
                await message.answer(
                    f"Выдано имён — {count} из {len(NAMES)}.\nОсталось — {len(NAMES) - count}."
                )
            case "players":
                players = await asyncio.to_thread(draw.players)
                joined = [f"{name} · {players[name]}" for name in NAMES if name in players]
                waiting = [name for name in NAMES if name not in players]
                await message.answer(
                    "Уже участвуют (имя и Telegram ID)\n" + ("\n".join(joined) or "Пока никто")
                    + "\n\nЕщё ждём\n" + (", ".join(waiting) or "Все на месте!")
                )
            case "undo":
                giver = BY_NAME.get(normalize(command.args or ""))
                if not giver:
                    await message.answer("Укажи имя дарителя из списка, например /undo Артём.")
                elif await asyncio.to_thread(draw.undo, giver):
                    await message.answer(
                        f"Запись удалена ({giver}). Получатель снова доступен. "
                        "Предупреди участника, что старый результат отменён."
                    )
                else:
                    await message.answer("У этого дарителя ещё нет результата.")
            case "reset":
                reset_until = monotonic() + 60
                await message.answer(
                    "⚠️ Сброс удалит все пары. Отменить это действие нельзя.\n"
                    "Для подтверждения отправь /confirm_reset в течение 60 секунд."
                )
            case "confirm_reset":
                if monotonic() >= reset_until:
                    await message.answer("Сначала запроси сброс командой /reset.")
                    return
                reset_until = 0.0
                await asyncio.to_thread(draw.reset)
                await message.answer("Все пары удалены. Можно начинать новую игру!")

    @private.message(F.text.startswith("/"))
    async def unknown_command(message: Message):
        await message.answer("Не знаю такую команду. Нажми /start, чтобы узнать правила.")

    @private.message(F.text)
    async def participate(message: Message):
        try:
            pair = await asyncio.to_thread(draw.assign, message.from_user.id, message.text)
        except DrawError as error:
            await message.answer(str(error))
            return
        await message.answer(result_text(pair))

    @private.message()
    async def need_text(message: Message):
        await message.answer("Пришли своё имя текстом. Список имён есть в /start.")

    @dp.error(ExceptionTypeFilter(sqlite3.Error))
    async def database_error(event: ErrorEvent):
        logging.error("Ошибка SQLite", exc_info=event.exception)
        if event.update.message:
            await event.update.message.answer("Не удалось открыть данные игры. Попробуй позже.")

    return dp


async def main():
    token = os.getenv("BOT_TOKEN", "").strip()
    try:
        admin_id = int(os.getenv("ADMIN_ID", "").strip() or "0")
        if admin_id < 0:
            raise ValueError
    except ValueError:
        raise SystemExit("Укажи числовой Telegram ID в ADMIN_ID.") from None
    if not admin_id:
        logging.warning("Команды организатора отключены. Узнай свой ID через /myid и задай ADMIN_ID.")

    try:
        bot = Bot(token=token)
    except TokenValidationError:
        raise SystemExit("Укажи корректный BOT_TOKEN в docker-compose.yml или .env.") from None

    draw = Draw(Path(os.getenv("DB_PATH", "data/santa.sqlite3")))
    draw.initialize()
    dp = create_dispatcher(draw, admin_id)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
