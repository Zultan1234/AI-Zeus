"""V027_SPUI offline tests [SIM]: dashboard state + HTTP, voice link routing, token tally, the map renderer."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fake27  # noqa: E402
from zeus27 import dash27, mapgen27, tokens27, voice27  # noqa: E402


class Tools:
    def __init__(self, near=""):
        self.calls = []
        self.near = near

    def run(self, name, args, who="x"):
        self.calls.append((name, args, who))
        if name == "npc_say":
            return "Kostas Vlachos (N33) said it; heard by 1 player(s)"
        if name == "radio":
            return "delivered on side radio"
        return "ok"

    def _q(self, expr, spawn=False, timeout=None):
        return self.near


class Chat:
    def __init__(self):
        self.got = []

    def push(self, who, text, channel):
        self.got.append((who, text, channel))


class Client:
    def __init__(self):
        self.calls = 0

    def json_call(self, model, system, payload, max_tokens, temperature=None):
        self.calls += 1
        return {"facts": ["hates the long drives", "jokes about goats"]}, {"input_tokens": 90, "output_tokens": 20}


def make_link(near=""):
    c = fake27.ctx()
    c["tools"] = Tools(near)
    c["chat"] = Chat()
    c["client"] = Client()
    link = voice27.install(c, {"v027": {"chatter_words": 12, "ts_names": {"Mahdi | 1st": "mahdi"}}})
    return c, link


class TestVoiceLink(unittest.TestCase):
    def test_voice_cut(self):
        self.assertEqual(voice27.voice_cut("Copy your last. Proceed to the docks, find Kostas, and report back when you have the case, out.", 8),
                         "Copy your last.")
        self.assertLessEqual(len(voice27.voice_cut("one two three four five six seven eight nine ten", 5).split()), 5)

    def test_hq_and_npc_lines_are_voiced_zeus_is_not(self):
        c, link = make_link()
        c["tools"].run("radio", {"message": "Phantom, Overlord. Proceed to the docks, out.", "urgent": True}, "chat:hq")
        c["tools"].run("npc_say", {"npc": "N33", "message": "The case went into the fish warehouse!"}, "chat:npc")
        c["tools"].run("gm_say", {"message": "Zeus watches."}, "chat:zeus")
        items = link.next(0, 0)
        self.assertEqual([i["kind"] for i in items], ["command", "npc"])
        self.assertEqual(items[0]["mood"], "urgent")
        self.assertEqual(items[1]["speaker"], "Kostas Vlachos")
        self.assertEqual(items[1]["npc"], "N33")
        self.assertIn("nervous", items[1]["persona"])

    def test_npc_nobody_hears_is_not_voiced(self):
        c, link = make_link()
        link.on_tool("npc_say", {"message": "hi"}, "Kostas Vlachos (N33) said it; heard by 0 player(s)")
        self.assertEqual(link.next(0, 0), [])

    def test_routes(self):
        c, link = make_link()
        self.assertEqual(link.heard("Mahdi | 1st", "Overlord, Phantom, we're at the van")["route"], "hq")
        self.assertEqual(c["chat"].got[-1], ("mahdi", "Overlord, Phantom, we're at the van", "side"))
        self.assertEqual(link.heard("mahdi", "Zeus give me a tank")["route"], "zeus_ignored")
        c2, link2 = make_link(near="N33")
        self.assertEqual(link2.heard("mahdi", "Where did they take the case?")["route"], "npc N33")
        self.assertEqual(c2["chat"].got[-1][2], "direct")

    def test_chatter_becomes_a_portfolio(self):
        c, link = make_link()
        link.heard("mahdi", "man I hate these long drives every single time")
        link.heard("mahdi", "and why are there always goats on the road honestly")
        time.sleep(0.3)
        facts = [a for n, a, w in c["tools"].calls if n == "remember_player"]
        self.assertEqual(len(facts), 2)
        self.assertEqual(facts[0]["player"], "mahdi")
        self.assertEqual(c["client"].calls, 1)

    def test_long_poll_wakes_up(self):
        c, link = make_link()
        got = []
        th = threading.Thread(target=lambda: got.extend(link.next(0, 5)))
        th.start()
        time.sleep(0.2)
        link.publish("command", "Overlord", "Copy.")
        th.join(3)
        self.assertEqual(len(got), 1)


class TestTokens(unittest.TestCase):
    def test_tally_and_router_wrap(self):
        from zeus8 import models
        before = tokens27.snapshot()["calls"]

        class R(models.Router):
            def __init__(self):
                pass

            def _resolve(self, model):
                class C:
                    def create(self, *a):
                        return {"content": [], "usage": {"input_tokens": 1000, "output_tokens": 50, "cache_read_input_tokens": 800}}

                    def json_call(self, *a):
                        return {}, {"input_tokens": 300, "output_tokens": 20}
                return {"model": "deepseek-flash", "temperature": None}, C()
        tokens27.install()
        r = R()
        r.create("role:hq", 100, "s", [], [])
        r.json_call("role:voicefilter", "s", {}, 100)
        s = tokens27.snapshot()
        self.assertEqual(s["calls"] - before, 2)
        self.assertIn("role:hq", s["by_role"])
        self.assertGreater(s["by_role"]["role:hq"]["usd"], 0)


class TestDashboard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c, link = make_link()
        c["mapmaker"] = None
        cls.ctx = c
        cls.srv = dash27.start(c, {"v027": {"dashboard_port": 0, "open_browser": False}})
        cls.port = cls.srv.server_address[1]
        c["director"] = type("D", (), {"push_directive": lambda self, t, w="operator": cls.orders.append((t, w)) or "D1"})()
        cls.orders = []

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
            return r.read(), r.headers.get("Content-Type")

    def post(self, path, d):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=json.dumps(d).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def test_page_and_state(self):
        html, ct = self.get("/")
        self.assertIn(b"Command Dashboard", html)
        self.assertIn("text/html", ct)
        s = json.loads(self.get("/api/state")[0])
        self.assertEqual(s["op"]["name"], "Operation Lost Parcel")
        self.assertEqual([o["status"] for o in s["objectives"]], ["done", "active", "pending", "pending"])
        self.assertEqual({c["name"]: c["dead"] for c in s["characters"]}, {"Kostas Vlachos": False, "Benny Marsh": True})
        self.assertEqual(s["attachments"][0]["vehicle"], "Offroad")
        self.assertNotIn("factory", [t["name"] for t in s["towns"]])
        self.assertEqual(s["diversions"]["legs"][0]["to"], "O2")
        self.assertIn("tokens", s)
        self.assertFalse(s["voice"]["up"])

    def test_chat_goes_to_zeus_as_the_operator(self):
        r = self.post("/api/chat", {"text": "Can we change the next objective to Neochori?"})
        self.assertTrue(r["ok"])
        self.assertIn("Neochori", self.orders[-1][0])
        self.assertEqual(self.orders[-1][1], "operator")

    def test_voice_bot_endpoints(self):
        self.post("/api/voice/status", {"version": "V003", "ts_connected": True})
        s = json.loads(self.get("/api/state")[0])
        self.assertTrue(s["voice"]["up"])
        r = self.post("/api/voice/heard", {"player": "mahdi", "text": "Overlord, we found the van", "secs": 1.5})
        self.assertEqual(r["route"], "hq")
        self.ctx["voice_link"].publish("command", "Overlord", "Copy, out.")
        items = json.loads(self.get("/api/voice/next?after=0&wait=1")[0])
        self.assertEqual(items[-1]["text"], "Copy, out.")

    def test_feed(self):
        self.ctx["dash_feed"].add("06:40:13 [HQ      ] Copy your last, out.")
        self.ctx["dash_feed"].add("06:40:14 [HB      ] heartbeat")
        f = json.loads(self.get("/api/feed?after=0")[0])
        self.assertEqual([x["role"] for x in f], ["hq"])


class TestMap(unittest.TestCase):
    def test_render(self):
        img = mapgen27.render_image(fake27.island(120), fake27.roads(), fake27.SIZE, px=512)
        self.assertEqual(img.size, (512, 512))
        px = img.load()
        self.assertGreater(px[5, 5][2], px[5, 5][0])          # sea is blue in the corner
        r, g, b = px[280, 230]
        self.assertGreater(r + g, 300)                        # land is light


class TestAgent(unittest.TestCase):
    def test_install(self):
        os.environ.pop("LOCALAPPDATA", None)
        import zeus_v027
        zeus_v027.install()
        import zeus_v020 as z
        from zeus5 import runtime as rt
        from zeus8.models import Router
        cfg = rt.load_config(rt.ROOT / "config.json")
        tmp = Path(tempfile.mkdtemp())
        cfg["mission_dir"] = str(tmp)
        for k in ("db_path", "world_db", "trace_path", "wishlist_path"):
            cfg[k] = str(tmp / (k + ".x"))
        cfg["operations"]["db"] = str(tmp / "ops.db")
        cfg["v022"]["operation_file"] = str(tmp / "operation.json")
        cfg["v026"]["ambience"] = False
        cfg["v027"].update({"dashboard_port": 0, "open_browser": False})
        ctx = z.build(cfg, Router(cfg, {}, rt._SECRETS, rt.cprint))
        self.assertEqual(type(ctx["director"]).__name__, "Brain27")
        self.assertIn("NEVER spoken", ctx["director"].system())
        self.assertIsNotNone(ctx.get("voice_link"))
        self.assertIn("VOICE:", ctx["chat"].extra_rules("hq"))
        self.assertIn("TEXT ONLY", ctx["chat"].extra_rules("zeus"))


if __name__ == "__main__":
    unittest.main()
