"""
Тесты «своих ботов» для клавиатуры: подключение, вебхук, /start с пояснением, инлайн через бота пользователя.
Запуск из корня проекта:  python -m unittest discover -s tests -v
"""
import collections
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BOT_TOKEN", "1:x")

from aiogram import Bot  # noqa: E402
from aiogram.types import InlineQuery, Message, Update, User  # noqa: E402

import kb_api  # noqa: E402
import kb_bots  # noqa: E402
import kb_library  # noqa: E402

CUSTOM_TOKEN = "123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghij"
DEVICE = "a1b2c3d4e5f60718293a4b5c"


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = tempfile.mktemp(suffix=".db")
        for mod in (kb_library, kb_bots):
            mod.DB_PATH = self.db
        kb_library._ready = False
        kb_bots._db_ready = False
        kb_bots._bots.clear()
        self.addCleanup(lambda: os.path.exists(self.db) and os.remove(self.db))
        p = patch.object(kb_bots, "PUBLIC_URL", "https://example.up.railway.app")
        p.start()
        self.addCleanup(p.stop)
        self.get_me = patch.object(Bot, "get_me", AsyncMock(return_value=NS(id=555, username="my_kb_bot")))
        self.set_wh = patch.object(Bot, "set_webhook", AsyncMock(return_value=True))
        self.del_wh = patch.object(Bot, "delete_webhook", AsyncMock(return_value=True))
        self.mocks = [self.get_me.start(), self.set_wh.start(), self.del_wh.start()]
        for m in (self.get_me, self.set_wh, self.del_wh):
            self.addCleanup(m.stop)


class Connect(Base):
    async def test_connect_status_disconnect(self):
        res = await kb_bots.connect(DEVICE, CUSTOM_TOKEN)
        self.assertEqual(res["username"], "my_kb_bot")
        self.assertEqual(await kb_bots.status(DEVICE), "my_kb_bot")
        kwargs = self.mocks[1].call_args.kwargs
        self.assertEqual(kwargs["url"], "https://example.up.railway.app/kbbot/555")
        self.assertIn("inline_query", kwargs["allowed_updates"])
        self.assertTrue(kwargs["secret_token"])
        self.assertEqual(await kb_bots.disconnect(DEVICE), 1)
        self.assertIsNone(await kb_bots.status(DEVICE))
        self.assertTrue(self.mocks[2].called)

    async def test_validation(self):
        for bad, code in (("not a token", "bad_bot_token"), ("", "bad_bot_token")):
            with self.assertRaises(kb_bots.BotError) as cm:
                await kb_bots.connect(DEVICE, bad)
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(kb_bots.BotError) as cm:
            await kb_bots.connect("short", CUSTOM_TOKEN)
        self.assertEqual(cm.exception.code, "bad_token")
        with patch.object(kb_bots, "BOT_TOKEN", CUSTOM_TOKEN):
            with self.assertRaises(kb_bots.BotError) as cm:
                await kb_bots.connect(DEVICE, CUSTOM_TOKEN)
            self.assertEqual(cm.exception.code, "main_bot")
        with patch.object(kb_bots, "PUBLIC_URL", "http://insecure"):
            with self.assertRaises(kb_bots.BotError) as cm:
                await kb_bots.connect(DEVICE, CUSTOM_TOKEN)
            self.assertEqual(cm.exception.code, "no_public_url")

    async def test_limit_per_device(self):
        for n in range(kb_bots.MAX_BOTS_PER_DEVICE):
            self.get_me.stop(); self.get_me = patch.object(Bot, "get_me", AsyncMock(return_value=NS(id=600 + n, username=f"b{n}")))
            self.get_me.start()
            await kb_bots.connect(DEVICE, CUSTOM_TOKEN)
        self.get_me.stop(); self.get_me = patch.object(Bot, "get_me", AsyncMock(return_value=NS(id=999, username="extra")))
        self.get_me.start()
        with self.assertRaises(kb_bots.BotError) as cm:
            await kb_bots.connect(DEVICE, CUSTOM_TOKEN)
        self.assertEqual(cm.exception.code, "too_many_bots")
        self.get_me.stop()

    async def test_token_encryption(self):
        from cryptography.fernet import Fernet
        with patch.dict(os.environ, {"KB_BOT_KEY": Fernet.generate_key().decode()}):
            stored = kb_bots._enc(CUSTOM_TOKEN)
            self.assertTrue(stored.startswith("enc:"))
            self.assertNotIn(CUSTOM_TOKEN, stored)
            self.assertEqual(kb_bots._dec(stored), CUSTOM_TOKEN)
        self.assertEqual(kb_bots._dec(CUSTOM_TOKEN), CUSTOM_TOKEN)


class Dispatching(Base):
    def _bot(self):
        return Bot(token=CUSTOM_TOKEN)

    def _message_update(self, text):
        return {"update_id": 1, "message": {"message_id": 1, "date": 1700000000, "chat": {"id": 9, "type": "private"},
                                            "from": {"id": 9, "is_bot": False, "first_name": "u"}, "text": text,
                                            "entities": [{"type": "bot_command", "offset": 0, "length": 6}]}}

    async def test_start_notice(self):
        with patch.object(Message, "answer", AsyncMock()) as answer:
            await kb_bots.ensure_dispatcher().feed_raw_update(self._bot(), self._message_update("/start"))
        answer.assert_awaited_once()
        self.assertEqual(answer.await_args.args[0], "Этот бот используется для клавиатуры @infoaboutqq")

    async def test_start_with_link_connects_and_has_notice(self):
        with patch.object(Message, "answer", AsyncMock()) as answer:
            await kb_bots.ensure_dispatcher().feed_raw_update(self._bot(), self._message_update(f"/start kb_{DEVICE}"))
        self.assertTrue(answer.await_args.args[0].startswith("Этот бот используется для клавиатуры @infoaboutqq"))
        self.assertEqual(await kb_library.is_linked(9), True)

    async def test_inline_draft_through_custom_bot(self):
        code = kb_api.store_draft("<p>Привет</p>", "Привет")
        upd = {"update_id": 2, "inline_query": {"id": "q1", "from": {"id": 9, "is_bot": False, "first_name": "u"}, "query": code, "offset": ""}}
        import handlers.inline as inline
        with patch.object(inline, "_answer", AsyncMock()) as answer:
            await kb_bots.ensure_dispatcher().feed_raw_update(self._bot(), upd)
        answer.assert_awaited_once()
        bot_used, qid, results = answer.await_args.args[:3]
        self.assertEqual(bot_used.token, CUSTOM_TOKEN)           # ответ уходит от имени бота пользователя
        self.assertEqual(results[0]["input_message_content"]["rich_message"]["html"], "<p>Привет</p>")


class Webhook(Base):
    async def test_webhook_security_and_routing(self):
        from aiohttp.test_utils import TestClient, TestServer
        import webapp_api
        webapp_dir = os.path.abspath("webapp")
        ctx = collections.defaultdict(lambda: None)
        ctx.update(bot_token="1:x", webapp_dir=webapp_dir, bot=object())
        app = webapp_api.build_app(ctx)
        kb_api.register(app, {"bot": object(), "webapp_dir": webapp_dir})
        async with TestClient(TestServer(app)) as c:
            self.assertEqual((await c.post("/kbbot/777", json={})).status, 404)          # бот не подключён
            r = await c.post("/api/kb/custom_bot", json={"token": DEVICE, "bot_token": "garbage"})
            self.assertEqual((r.status, (await r.json())["error"]), (400, "bad_bot_token"))
            r = await c.post("/api/kb/custom_bot", json={"token": DEVICE, "bot_token": CUSTOM_TOKEN})
            self.assertEqual((await r.json())["username"], "my_kb_bot")
            r = await c.get("/api/kb/custom_bot", params={"token": DEVICE})
            self.assertEqual((await r.json())["username"], "my_kb_bot")
            self.assertEqual((await c.post("/kbbot/555", json={})).status, 403)           # нет секрета
            self.assertEqual((await c.post("/kbbot/555", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"})).status, 403)
            secret = self.mocks[1].call_args.kwargs["secret_token"]
            with patch("aiogram.Dispatcher.feed_raw_update", AsyncMock()) as feed:
                r = await c.post("/kbbot/555", json={"update_id": 3}, headers={"X-Telegram-Bot-Api-Secret-Token": secret})
                self.assertEqual(r.status, 200)
                feed.assert_awaited_once()
            r = await c.post("/api/kb/custom_bot_remove", json={"token": DEVICE})
            self.assertEqual((await r.json())["removed"], 1)
            self.assertEqual((await c.post("/kbbot/555", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": secret})).status, 404)


if __name__ == "__main__":
    unittest.main()


class MainBotStillWorks(Base):
    async def test_main_dispatcher_handles_link_and_inline(self):
        from bot_instance import bot, dp
        import handlers  # noqa: F401  (регистрирует хендлеры в основном диспетчере)
        import handlers.inline as inline
        upd = {"update_id": 1, "message": {"message_id": 1, "date": 1700000000, "chat": {"id": 9, "type": "private"},
                                           "from": {"id": 9, "is_bot": False, "first_name": "u"}, "text": f"/start kb_{DEVICE}",
                                           "entities": [{"type": "bot_command", "offset": 0, "length": 6}]}}
        with patch.object(Message, "answer", AsyncMock()) as answer:
            await dp.feed_raw_update(bot, upd)
        self.assertTrue(answer.await_args.args[0].startswith("Этот бот используется для клавиатуры @infoaboutqq"))
        code = kb_api.store_draft("<p>Привет</p>", "Привет")
        q = {"update_id": 2, "inline_query": {"id": "q", "from": {"id": 9, "is_bot": False, "first_name": "u"}, "query": code, "offset": ""}}
        with patch.object(inline, "_answer", AsyncMock()) as ans, patch.object(inline, "_subscribed", AsyncMock(return_value=True)):
            await dp.feed_raw_update(bot, q)
        self.assertEqual(ans.await_args.args[0].token, bot.token)     # основной бот отвечает от своего токена
