"""
Тесты серверной части клавиатуры: сборка Rich HTML, библиотека эмодзи, маршруты сайта.
Запуск из корня проекта:  python -m unittest discover -s tests -v
"""
import asyncio
import collections
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BOT_TOKEN", "1:x")

import kb_api  # noqa: E402
import kb_library  # noqa: E402


class BuildHtml(unittest.TestCase):
    def test_nesting_and_emoji(self):
        text = "# Заголовок\nПривет мир 😀 и ещё\n> цитата\n- пункт 1\n- пункт 2\n\n1. один\n---\nконец"
        u = lambda n: len(text[:n].encode("utf-16-le")) // 2
        i, e = text.index("мир"), text.index("😀")
        marks = [{"k": "b", "s": u(i), "e": u(i) + 3},
                 {"k": "e", "s": u(e), "e": u(e) + 2, "v": "5368324170671202286"},
                 {"k": "i", "s": u(i) + 1, "e": u(i) + 8}]
        html = kb_api.build_html(text, kb_api._clean_marks(marks))
        self.assertIn("<h1>Заголовок</h1>", html)
        self.assertIn('<tg-emoji emoji-id="5368324170671202286">😀</tg-emoji>', html)
        self.assertIn("<blockquote>цитата</blockquote>", html)
        self.assertIn("<ul><li>пункт 1</li><li>пункт 2</li></ul>", html)
        self.assertIn("<ol><li>один</li></ol>", html)
        self.assertIn("<hr/>", html)
        # теги не пересекаются: каждый открытый закрыт
        for tag in ("b", "i"):
            self.assertEqual(html.count(f"<{tag}>"), html.count(f"</{tag}>"))

    def test_escaping_and_bad_marks(self):
        html = kb_api.build_html("a <b> & c", kb_api._clean_marks([
            {"k": "a", "s": 0, "e": 3, "v": "javascript:alert(1)"},   # небезопасная ссылка отбрасывается
            {"k": "zzz", "s": 0, "e": 3},
            {"k": "b", "s": 5, "e": 2},
        ]))
        self.assertNotIn("javascript", html)
        self.assertIn("a &lt;b&gt; &amp; c", html)


class Library(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = tempfile.mktemp(suffix=".db")
        kb_library.DB_PATH = self.db
        kb_library._ready = False

    async def asyncTearDown(self):
        if os.path.exists(self.db):
            os.remove(self.db)

    async def test_entities_and_roundtrip(self):
        ents = [NS(type="custom_emoji", offset=0, length=2, custom_emoji_id="111"),
                NS(type="bold", offset=3, length=4),
                NS(type="text_link", offset=8, length=3, url="https://t.me/x"),
                NS(type="mention", offset=0, length=1)]
        marks = kb_library.entities_to_marks("😀 abcd xyz", ents)
        self.assertEqual([m["k"] for m in marks], ["e", "b", "a"])
        tok = "a1b2c3d4e5f60718293a4b5c"
        await kb_library.link(tok, 42)
        self.assertEqual(await kb_library.user_for(tok), 42)
        self.assertIsNone(await kb_library.user_for("zzzzzzzzzzzzzzzzzzzz"))
        self.assertIsNone(await kb_library.user_for("bad"))
        item = await kb_library.add_item(42, "😀 abcd xyz", marks)
        items = await kb_library.list_items(42)
        self.assertEqual(items[0]["marks"][0]["v"], "111")
        await kb_library.delete_item(42, item)
        self.assertEqual(await kb_library.list_items(42), [])

    async def test_items_limit(self):
        for n in range(kb_library.ITEMS_LIMIT + 5):
            await kb_library.add_item(7, f"t{n}", [])
        self.assertEqual(len(await kb_library.list_items(7, 1000)), kb_library.ITEMS_LIMIT)


class Routes(unittest.IsolatedAsyncioTestCase):
    async def test_routes(self):
        from aiohttp.test_utils import TestClient, TestServer
        import webapp_api
        webapp_dir = os.path.abspath("webapp")
        ctx = collections.defaultdict(lambda: None)
        ctx.update(bot_token="1:x", webapp_dir=webapp_dir, bot=object())
        app = webapp_api.build_app(ctx)
        kb_api.register(app, {"bot": object(), "webapp_dir": webapp_dir})
        async with TestClient(TestServer(app)) as c:
            self.assertEqual((await c.get("/")).status, 200)
            self.assertIn("Rich Post", await (await c.get("/")).text())
            self.assertEqual((await c.get("/editor")).status, 200)
            self.assertEqual((await c.get("/app")).status, 200)
            r = await c.get("/keyboard", allow_redirects=False)
            self.assertEqual((r.status, r.headers["Location"]), (302, "/#download"))
            r = await c.post("/api/kb/draft", json={"text": "# Привет\nмир", "marks": []})
            j = await r.json()
            self.assertTrue(j["ok"])
            self.assertIsNotNone(kb_api.get_draft(j["code"]))
            self.assertEqual((await c.post("/api/kb/draft", json={"text": ""})).status, 400)
            self.assertEqual((await c.post("/api/kb/emoji_pack", json={"pack": "bad link!"})).status, 400)
            self.assertEqual((await c.post("/api/kb/emoji_info", json={"ids": ["x"]})).status, 400)
            self.assertEqual((await c.get("/api/kb/library", params={"token": "bad"})).status, 400)
            v = await c.get("/api/kb/version")
            if v.status == 200:
                self.assertTrue((await v.json())["sha256"])


if __name__ == "__main__":
    unittest.main()
