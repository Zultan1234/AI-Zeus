"""V027 DASHBOARD: a small web server inside the agent (http://127.0.0.1:8765). It only READS what the agent already
knows - the operation, its tasks, the plan, players, characters, objects, attachments, tokens, the voice bot - and the
chat box sends the operator's words to Zeus exactly like the console does. The game is not changed.

Routes: /  (the page)   /api/state   /api/map   /map.png   /api/feed?after=N   POST /api/chat {text}
        voice bot: GET /api/voice/next?after=N&wait=20   POST /api/voice/heard {player,text,secs}   POST /api/voice/status
"""
from __future__ import annotations

import collections
import json
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from zeus5 import runtime as rt
from zeus5.runtime import cprint
from zeus27 import tokens27

WEB = Path(__file__).resolve().parent / "web"
LINE_RX = re.compile(r"^(\d\d:\d\d:\d\d) \[(\w+)\s*\] (.*)$")
FEED_ROLES = {"CHAT", "OP", "ORDER", "DIRECTOR", "HQ", "NPC", "GM", "GAME", "WARN"}
TOWN_TYPES = {"NameVillage", "NameCity", "NameCityCapital"}


class Feed:
    """The console's lines (chat, operation, orders...) for the dashboard - taken from the console printer."""

    def __init__(self, n=400):
        self.lines = collections.deque(maxlen=n)
        self.seq = 0
        self.lock = threading.Lock()
        self.hooked = False

    def add(self, plain: str):
        m = LINE_RX.match(str(plain or ""))
        if not m or m.group(2) not in FEED_ROLES:
            return
        with self.lock:
            self.seq += 1
            self.lines.append({"id": self.seq, "t": m.group(1), "role": m.group(2).lower(), "text": m.group(3)[:600]})

    def since(self, after: int) -> list:
        with self.lock:
            return [x for x in self.lines if x["id"] > after][-150:]

    def hook(self):
        p = rt.PRINTER
        if self.hooked or p is None:
            return
        orig = p.put

        def put(coloured, plain):
            try:
                self.add(plain)
            except Exception:                              # noqa: BLE001
                pass
            return orig(coloured, plain)

        p.put = put
        self.hooked = True


def _safe(fn, default=None):
    try:
        return fn()
    except Exception as e:                                 # noqa: BLE001
        return default if default is not None else {"error": str(e)[:200]}


class State:
    """The snapshot the page polls (every 2 s). Each part is read on its own; one failing part never blanks the rest."""

    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg

    # ------------------------------------------------------------------ parts
    def op(self):
        ctl = self.ctx.get("controller")
        cur = ctl.store.current_op() if ctl is not None else None
        if not cur:
            return None
        prem = ((cur.get("contract") or {}).get("premise") or {})
        v = self.ctx.get("v022") or {}
        of = v.get("opfile")
        brief = _safe(lambda: of.briefing(), "") if of is not None else ""
        return {"id": cur["id"], "name": cur.get("name") or prem.get("name") or cur["id"], "state": cur.get("state"),
                "area": prem.get("area"), "premise": str(prem.get("premise") or "")[:600], "enemy": prem.get("enemy"),
                "briefing": str(brief or "")[:900]}

    def objectives(self):
        ctl = self.ctx.get("controller")
        cur = ctl.store.current_op() if ctl is not None else None
        if not cur:
            return []
        out = []
        sites = (cur.get("plan") or {}).get("sites") or {}
        for i, o in enumerate(ctl.store.objectives(cur["id"])):
            site = o.get("site") or {}
            out.append({"n": i + 1, "id": o["id"], "name": o["name"], "status": o["status"], "kind": o.get("kind"),
                        "optional": bool(o.get("optional")), "prereq": o.get("prereq") or [], "pos": (site.get("pos") or [])[:2],
                        "needs": (o.get("success") or {}).get("type"), "intent": str(o.get("intent") or "")[:200],
                        "lead": bool((o.get("info") or {}).get("lead")), "town": (sites.get(o["id"]) or {}).get("town", "")})
        return out

    def plan(self):
        v = self.ctx.get("v022") or {}
        plan = v.get("plan")
        evs = getattr(plan, "events", []) if plan is not None else []
        return [{"id": e.get("id"), "kind": e.get("kind"), "what": str(e.get("what") or "")[:240], "when": e.get("when"),
                 "done": bool(e.get("done")), "result": str(e.get("result") or "")[:160]} for e in evs]

    def diversions(self):
        d = self.ctx.get("diversions")
        if d is None:
            return {}
        legs = [{"to": k, "start": l.start, "target": l.target, "len": round(l.len), "marks": [round(m) for m in l.marks],
                 "fired": l.fired, "dropped": l.dropped} for k, l in (getattr(d, "legs", {}) or {}).items()]
        played = [{"card": p.get("card"), "pos": p.get("pos"), "t": p.get("t"), "text": str(p.get("text") or "")[:200]}
                  for p in getattr(d, "played", []) or []]
        return {"legs": legs, "played": played}

    def players(self):
        st = self.ctx.get("state")
        out = []
        for p in st.players() if st is not None else []:
            out.append({k: p.get(k) for k in ("name", "pos", "dir", "alive", "veh", "vehicle", "side", "hp", "dmg", "group", "inVehicle")
                        if p.get(k) is not None})
        return out

    def characters(self):
        reg = self.ctx.get("registry")
        if reg is None:
            return []
        with reg._lock:
            rows = reg.con.execute(
                "SELECT c.key, c.name, c.role, c.met, e.state, e.x, e.y, e.side, e.alive FROM characters c "
                "LEFT JOIN entities e ON e.key = c.key GROUP BY c.key ORDER BY c.rowid DESC LIMIT 60").fetchall()
        return [{"key": r[0], "name": r[1], "role": r[2], "met": bool(r[3]), "state": r[4] or "alive",
                 "dead": str(r[4] or "") in ("dead", "destroyed", "deleted", "gone") or r[8] == 0,
                 "pos": [r[5], r[6]] if r[5] is not None else None, "side": r[7]} for r in rows]

    def objects(self):
        reg = self.ctx.get("registry")
        if reg is None:
            return []
        with reg._lock:
            rows = reg.con.execute(
                "SELECT key, kind, name, side, x, y, state FROM entities WHERE kind IN "
                "('vehicle','intel','squad','objective','encounter','crate','item','composition') "
                "ORDER BY updated DESC LIMIT 250").fetchall()
        return [{"key": r[0], "kind": r[1], "name": r[2], "side": r[3], "pos": [r[4], r[5]] if r[4] is not None else None,
                 "state": r[6] or "alive"} for r in rows]

    def attachments(self):
        att = (self.ctx.get("v022") or {}).get("attachments")
        if att is None:
            return []
        with att.lock:
            return [dict(v, okey=k) for k, v in att.items.items()]

    def towns(self):
        mf = (self.ctx.get("v022") or {}).get("features")
        return [{"name": p["name"], "pos": p["pos"], "type": p.get("type")} for p in (getattr(mf, "places", []) or [])
                if p.get("type") in TOWN_TYPES]

    def game(self):
        st = self.ctx.get("state")
        if st is None:
            return {"connected": False}
        snap = st.snapshot()
        s, w = snap.get("state") or {}, snap.get("world") or {}
        hq = _safe(lambda: list(st.resolve("HQ")[:2]), [])
        return {"connected": st.ready(), "age_s": round(time.time() - getattr(st, "last_t", 0), 1) if getattr(st, "last_t", 0) else None,
                "world": w.get("worldName") or w.get("world"), "time": s.get("time") or s.get("daytime") or w.get("time"),
                "players": s.get("playerCount"), "hq": hq, "tension": snap.get("tension") or {}}

    def build(self) -> dict:
        link = self.ctx.get("voice_link")
        return {"t": time.time(), "version": "V027_SPUI", "game": _safe(self.game, {}), "op": _safe(self.op, None),
                "objectives": _safe(self.objectives, []), "plan": _safe(self.plan, []), "diversions": _safe(self.diversions, {}),
                "players": _safe(self.players, []), "characters": _safe(self.characters, []), "objects": _safe(self.objects, []),
                "attachments": _safe(self.attachments, []), "towns": _safe(self.towns, []), "tokens": tokens27.snapshot(),
                "voice": link.snapshot() if link is not None else {"up": False}}


def make_handler(ctx, cfg, state: State, feed: Feed):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):                         # quiet
            pass

        def _send(self, code, body, ctype="application/json"):
            b = body if isinstance(body, (bytes, bytearray)) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def _json(self):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                return json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                return {}

        def do_GET(self):                                  # noqa: N802
            u = urllib.parse.urlparse(self.path)
            q = dict(urllib.parse.parse_qsl(u.query))
            feed.hook()
            if u.path in ("/", "/index.html"):
                return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/state":
                return self._send(200, state.build())
            if u.path == "/api/map":
                mm = ctx.get("mapmaker")
                return self._send(200, mm.meta() if mm is not None else {"ready": False})
            if u.path == "/map.png":
                mm = ctx.get("mapmaker")
                if mm is not None and mm.world:
                    png, _ = mm.paths()
                    if png.exists():
                        return self._send(200, png.read_bytes(), "image/png")
                return self._send(404, {"error": "no map yet"})
            if u.path == "/api/feed":
                return self._send(200, feed.since(int(q.get("after") or 0)))
            if u.path == "/api/voice/next":
                link = ctx.get("voice_link")
                items = link.next(int(q.get("after") or 0), min(25.0, float(q.get("wait") or 20))) if link else []
                return self._send(200, items)
            if u.path == "/api/voice/names":                   # V028: names in play, for the bot's speech-to-text
                v28 = ctx.get("voice28")
                return self._send(200, v28.names() if v28 is not None else [])
            return self._send(404, {"error": "not found"})

        def do_POST(self):                                 # noqa: N802
            u = urllib.parse.urlparse(self.path)
            d = self._json()
            if u.path == "/api/chat":
                text = str(d.get("text") or "").strip()[:800]
                if not text:
                    return self._send(400, {"error": "empty"})
                director = ctx.get("director")
                oid = director.push_directive(f"(dashboard, the operator) {text}", "operator") if director else None
                cprint("order", f"[{oid}] dashboard: {text}")
                return self._send(200, {"ok": True, "id": oid})
            link = ctx.get("voice_link")
            if u.path == "/api/voice/heard" and link is not None:
                return self._send(200, link.heard(str(d.get("player") or ""), str(d.get("text") or ""), float(d.get("secs") or 0)))
            if u.path == "/api/voice/status" and link is not None:
                link.set_status(d)
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    return H


def start(ctx, cfg):
    c = cfg.get("v027") or {}
    port = int(c.get("dashboard_port", 8765))
    feed = Feed()
    ctx["dash_feed"] = feed
    state = State(ctx, cfg)
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx, cfg, state, feed))
    except OSError as e:
        cprint("warn", f"V027 dashboard: port {port} is busy ({e}) - set v027.dashboard_port")
        return None
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True, name="v027-dashboard").start()
    cprint("system", f"V027 dashboard: http://127.0.0.1:{port}")
    if c.get("open_browser", True):
        def _open():
            time.sleep(2)
            import webbrowser  # noqa: PLC0415
            webbrowser.open(f"http://127.0.0.1:{port}")
        threading.Thread(target=_open, daemon=True).start()
    return srv
