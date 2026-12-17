import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.types import Update

from bot import create_dispatcher
from draw import Draw, NAMES


class BotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.draw = Draw(Path(temp.name) / "santa.sqlite3")
        self.draw.initialize()
        self.bot = Bot(token="123456:offline", session=AsyncMock())
        self.dp = create_dispatcher(self.draw, admin_id=99)

    async def send(self, text, uid=1, chat_type="private"):
        update = Update.model_validate({
            "update_id": 1,
            "message": {
                "message_id": 1,
                "date": 1700000000,
                "chat": {"type": chat_type, "id": uid},
                "from": {"id": uid, "is_bot": False, "first_name": "Test"},
                "text": text,
            },
        })
        self.bot.session.reset_mock()
        await self.dp.feed_update(self.bot, update)
        if self.bot.session.await_count == 0:
            return None
        self.bot.session.assert_awaited_once()
        return self.bot.session.await_args.args[1].text

    async def test_private_flow(self):
        self.assertIsNone(await self.send("Даня", chat_type="group"))
        self.assertIn("своё имя", await self.send("/start"))
        self.assertIn("12345", await self.send("/myid", 12345))
        self.assertIn("нет в списке", await self.send("Вася"))
        result = await self.send("Даня")
        self.assertIn("получит " + self.draw.lookup(1).recipient, result)
        self.assertEqual(result, await self.send("/start"))
        self.assertEqual(result, await self.send("Ксюша"))
        self.assertIn("уже участвовали", await self.send("Даня", 2))
        self.assertIn("1 из 11", await self.send("/status", 99))
        self.assertIn("Даня · 1", await self.send("/players", 99))

    async def test_full_draw(self):
        for uid, name in enumerate(NAMES, 1):
            await self.send(name, uid)
        self.assertIn("не осталось", await self.send("/start", 12))
        self.assertIn("не осталось", await self.send("Адам", 12))
        self.assertIn("получит", await self.send("/start", 1))

    async def test_admin_permissions_and_confirmation(self):
        await self.send("Юля")
        for cmd in ("/admin", "/status", "/players", "/undo Юля", "/reset", "/confirm_reset"):
            self.assertIn("только организатору", await self.send(cmd, 2))
        self.assertIn("Сначала", await self.send("/confirm_reset", 99))
        self.assertEqual(self.draw.players(), {"Юля": 1})
        await self.send("/undo Юля", 99)
        self.assertEqual(self.draw.players(), {})
        await self.send("Костя")
        with patch("bot.monotonic", side_effect=[100, 161]):
            await self.send("/reset", 99)
            self.assertIn("Сначала", await self.send("/confirm_reset", 99))
        await self.send("/reset", 99)
        self.assertEqual(self.draw.players(), {"Костя": 1})
        await self.send("/confirm_reset", 99)
        self.assertEqual(self.draw.players(), {})
        self.assertIn("Сначала", await self.send("/confirm_reset", 99))
