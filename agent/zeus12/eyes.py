"""V012 EYES: what the agents may believe about the world.

* Eyes (thread): every few seconds one mission call (AIZ12_fnc_sitreps) gives a true SITREP per player - where he is,
  his vehicle seat, what he looks at, who can see him and whom he can see, health/ammo, what he is doing, and the
  vehicles around him (EMPTY ones are "parked", never enemies).
* Journal: the combat lines from the mission (kills with weapon / range / headshot / whether the victim saw it,
  players hit and from where, players' shooting) - so Zeus and HQ can see HOW the players fight.
* TruthGate: lines the chat roles write are checked against those facts before they are sent: no "enemy behind you"
  without a real enemy there, no "wheels down / on the ground" for a helicopter in the air, no "AA team is down" while
  it is alive. A refused line comes back to the model with the reason (it then rewrites it).
* ambient_gate: a "gut feeling" danger hint is allowed only when a real enemy the player hasn't seen is within 150 m,
  and at most once every 10 minutes; otherwise mood only, or nothing.
"""
from __future__ import annotations

import re
import threading
import time
from collections import deque

COMPASS8 = ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"]


class Journal:
    def __init__(self, maxlen=120):
        self._lock = threading.Lock()
        self.lines: deque = deque(maxlen=maxlen)

    def add(self, text, kind="combat", player=""):
        if not text:
            return
        with self._lock:
            self.lines.append({"t": time.time(), "text": str(text)[:220], "kind": kind, "player": player})

    def recent(self, seconds=300, n=8, player=None) -> list:
        now = time.time()
        with self._lock:
            out = [x for x in self.lines if now - x["t"] <= seconds and (player is None or player in x["text"] or x.get("player") == player)]
        return out[-n:]

    def render(self, seconds=300, n=8, player=None) -> str:
        rows = self.recent(seconds, n, player)
        now = time.time()
        return "\n".join(f"  {int(now - r['t'])} s ago: {r['text']}" for r in rows) or "  (nothing yet)"


def render_sitrep(s: dict, enemies=True) -> str:
    """One compact paragraph per player (the truth the agents work from)."""
    if not isinstance(s, dict) or not s.get("ok"):
        return ""
    where = s.get("where", "?")
    veh = f"{s.get('role')} of {s['vehicle']}" if s.get("vehicle") else "on foot"
    inside = f", inside {s.get('building') or 'a building'}" if s.get("indoors") else ""
    out = [f"{s.get('player')}: {where} ({s.get('ground', '?')}{inside}), {veh}, {s.get('stance', '')}, {s.get('activity', '')}; "
           f"{s.get('health')}, ammo {s.get('ammo')}; facing {s.get('facing')}, looking at {s.get('looksAt')}"]
    if enemies:
        ens = s.get("enemies") or []
        if ens:
            seen = [e for e in ens if e.get("heSees") or e.get("known")]
            hidden = [e for e in ens if not (e.get("heSees") or e.get("known"))]
            if seen:
                out.append("  enemies he knows of: " + "; ".join(f"{e.get('what')} {e.get('dist')} m {e.get('dir')}"
                                                                 + (" (sees him)" if e.get("seesHim") else "") for e in seen[:5]))
            if hidden:
                out.append(f"  enemies he does NOT know of: {len(hidden)} (nearest {hidden[0].get('dist')} m {hidden[0].get('dir')}"
                           + (", it sees him" if hidden[0].get("seesHim") else "") + ")")
        else:
            out.append("  no enemies within 800 m")
    vs = s.get("vehicles") or []
    if vs:
        out.append("  vehicles near: " + "; ".join(f"{v.get('key')} {v.get('name')} {v.get('dist')} m ({v.get('status')}"
                                                     + ("" if v.get("landed", True) else ", AIRBORNE") + ")" for v in vs[:5]))
    if s.get("recent"):
        out.append("  his last moments: " + " | ".join(str(x) for x in s["recent"][-3:]))
    return "\n".join(out)


def player_view(s: dict) -> dict:
    """What a CHAT role may know about one player's surroundings: enemies only as he knows them, no numbers."""
    if not isinstance(s, dict) or not s.get("ok"):
        return {}
    known = [e for e in (s.get("enemies") or []) if e.get("heSees") or e.get("known")]
    return {"where": s.get("where"), "indoors": s.get("indoors"), "vehicle": s.get("vehicle"), "role": s.get("role"),
            "activity": s.get("activity"), "health": s.get("health"), "ammo": s.get("ammo"), "facing": s.get("facing"),
            "looks_at": s.get("looksAt"),
            "enemies_he_knows": [f"{'a vehicle' if e.get('what') != 'man' else 'someone'} {'close' if e.get('dist', 999) < 100 else 'near' if e.get('dist', 999) < 300 else 'further out'} to the {e.get('dir')}"
                                 for e in known[:4]] or "none",
            "shot_at_by_unseen": any(e.get("seesHim") and not (e.get("heSees") or e.get("known")) for e in s.get("enemies") or []),
            "vehicles_near": [f"{v.get('name')} ({v.get('status')})" for v in (s.get("vehicles") or [])[:4]],
            "recent": (s.get("recent") or [])[-2:]}


class Eyes(threading.Thread):
    """Keeps the latest sitreps (one mission call every `every` seconds while the mission is up)."""

    def __init__(self, ctx, cfg, log=None, every=8.0):
        super().__init__(daemon=True, name="eyes")
        self.ctx, self.cfg, self.log = ctx, cfg, log or (lambda *a: None)
        self.every = float((cfg.get("eyes") or {}).get("every_s", every))
        self._lock = threading.Lock()
        self.sit: dict = {}
        self.t = 0.0
        self._stop = threading.Event()
        self.fails = 0

    def stop(self):
        self._stop.set()

    def refresh(self) -> dict:
        b = self.ctx.get("bridge")
        if b is None:
            return {}
        r = b.query("call AIZ12_fnc_sitreps", timeout=8)
        if isinstance(r, dict) and r.get("ok"):
            with self._lock:
                self.sit = {p.get("player"): p for p in r.get("players") or [] if isinstance(p, dict) and p.get("ok")}
                self.t = time.time()
            self.fails = 0
        else:
            self.fails += 1
        return self.sit

    def get(self, name=None, max_age=12.0):
        if time.time() - self.t > max_age:
            try:
                self.refresh()
            except Exception:  # noqa: BLE001
                pass
        with self._lock:
            if name is None:
                return dict(self.sit)
            if name in self.sit:
                return self.sit[name]
            low = str(name).lower()
            return next((v for k, v in self.sit.items() if str(k).lower() == low), {})

    def text(self, max_players=6) -> str:
        sit = self.get()
        return "\n".join(render_sitrep(s) for s in list(sit.values())[:max_players]) or "(no sitrep yet)"

    def run(self):
        while not self._stop.is_set():
            st = self.ctx.get("state")
            try:
                if st is None or st.ready():
                    self.refresh()
            except Exception as e:  # noqa: BLE001
                self.fails += 1
                if self.fails in (3, 30):
                    self.log("warn", f"eyes: {e}")
            self._stop.wait(self.every)


# ===================================================================== truth gate
ENEMY_CLAIM = re.compile(r"\b(enem(?:y|ies)|hostiles?|tango|contact|someone|somebody|movement|creeping|sniper|shooter|boots)\b[^.!?]{0,40}"
                         r"\b(behind|left|right|front|close|near|around|next to|on you|your (?:six|flank|rear))\b", re.I)
BRUSH = re.compile(r"\b(something|someone)\s+(moves?|shifts?|rustles?|stirs?)\b|\bin the (brush|bushes|treeline)\b", re.I)
LANDED_CLAIM = re.compile(r"\b(wheels?[- ]down|skids? (?:are )?(?:on the )?(?:ground|deck)|on the (?:ground|deck)|has landed|landed|set(?:s)? down|touched down)\b", re.I)
DEAD_CLAIM = re.compile(r"\b([A-Za-z][\w-]+)(?:\s+(?:team|group|squad|sentries|crew|site))?(?:'s|\s+is|\s+are|\s+was|\s+were)?\s+"
                        r"(?:down|dead|neutrali[sz]ed|eliminated|destroyed|taken out|wiped out)\b", re.I)
AIR_WORDS = re.compile(r"\b(bird|helo|heli(?:copter)?|chopper|ghost ?hawk|little ?bird|hawk \d-\d|huey|black ?hawk|pilot|ride)\b", re.I)


class TruthGate:
    """Checks a line against the eyes before it reaches the players. check() -> None (fine) or a reason."""

    def __init__(self, ctx, cfg):
        self.ctx, self.cfg = ctx, cfg

    def _eyes(self):
        return self.ctx.get("eyes")

    def _transports_airborne(self) -> list:
        """Helicopters on an active transport that are NOT on the ground right now."""
        out = []
        eyes = self._eyes()
        if eyes is None:
            return out
        for s in (eyes.get() or {}).values():
            for v in s.get("vehicles") or []:
                if v.get("landed") is False:
                    out.append(v.get("name"))
        st = self.ctx.get("state")
        if st is not None:
            with st._lock:
                for tr in list(getattr(st, "transports", {}).values()):
                    if tr.get("air", True) and (tr.get("stage") == "hovering" or "NOT on the ground" in str(tr.get("note", ""))):
                        out.append(tr.get("name") or "the helicopter")
        return out

    def check(self, role: str, text: str, player: str = "") -> str | None:
        if not text or self._eyes() is None:
            return None
        if not self.cfg.get("features", {}).get("truth_gate", True):
            return None
        eyes = self._eyes()
        sits = eyes.get() or {}
        if not sits:
            return None
        targets = [sits.get(player)] if player and sits.get(player) else list(sits.values())
        # 1. enemies close to a player
        if ENEMY_CLAIM.search(text) or (role in ("ambient", "gm", "zeus") and BRUSH.search(text)):
            near = [e for s in targets for e in (s.get("enemies") or []) if e.get("dist", 9999) <= 300]
            if not near:
                return ("REFUSED by the truth check: there is NO enemy within 300 m of "
                        + (player or "the players") + " right now (live sitrep). Don't invent threats - say something true or hold.")
        # 2. a helicopter "on the ground" while it is airborne
        if LANDED_CLAIM.search(text) and AIR_WORDS.search(text):
            air = self._transports_airborne()
            if air:
                return (f"REFUSED by the truth check: {', '.join(dict.fromkeys(a for a in air if a))} is NOT on the ground yet (it is hovering / "
                        f"still landing). Say it is setting down / coming in to land, not that it landed.")
        # 3. a named group / team "down" while the registry has it alive
        reg = self.ctx.get("registry")
        if reg is not None:
            for m in DEAD_CLAIM.finditer(text):
                name = m.group(1).strip()
                if len(name) < 3 or name.lower() in ("it", "he", "she", "they", "we", "you", "one", "who", "that", "this", "bird", "engine", "wheels", "skids", "put", "stand", "slow", "lie", "get", "keep", "head", "heads", "stay"):
                    continue
                try:
                    hits = reg.lookup(name)
                except Exception:  # noqa: BLE001
                    hits = []
                for h in hits[:2]:
                    stt = str(h.get("state") or h.get("status") or "").lower()
                    alive = h.get("alive")
                    if stt in ("alive", "active") or (isinstance(alive, (int, float)) and alive > 0 and stt not in ("dead", "destroyed", "gone")):
                        return (f"REFUSED by the truth check: the registry has {h.get('name') or name} ({h.get('key', '')}) still ALIVE. "
                                f"Don't call it down until the game says so.")
        return None


def ambient_gate(sit: dict, last_danger_t: float, now: float | None = None, gap_s: float = 600) -> str:
    """-> 'danger:<dir>' (a real unseen enemy within 150 m and the gap is over), 'mood', or 'none'."""
    now = time.time() if now is None else now
    if not isinstance(sit, dict) or not sit.get("ok"):
        return "none"
    unseen = [e for e in sit.get("enemies") or [] if e.get("dist", 9999) <= 150 and not (e.get("heSees") or e.get("known"))]
    if unseen and now - last_danger_t >= gap_s:
        return "danger:" + str(unseen[0].get("dir") or "")
    if any(e.get("dist", 9999) <= 300 for e in sit.get("enemies") or []):
        return "none"                                    # close to a fight: no mood lines either
    return "mood"
