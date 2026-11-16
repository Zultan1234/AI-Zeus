"""Holder knowledge (D3 §3): what HQ knows, and nothing else. HQ can be behind the world; it cannot be at odds with it.

Inflows, the complete list (anything else is rejected and journaled):
  standing      the standing brief (standing/hq_brief.json entries)
  player_report what a player said on a radio channel (attributed to the speaker, with its time)
  blue_force    the players' own positions
  released      intel the Desk released with release_intel (a named source, a fidelity)
  told          what HQ itself has said (so it does not repeat or contradict itself)

Nothing about an enemy group reaches HQ from the situation report, the census or a build: those are the GM's
knowledge, not HQ's.
"""
from __future__ import annotations

INFLOWS = ("standing", "player_report", "blue_force", "released", "told")
STALE_S = 600


class InflowRefused(ValueError):
    pass


class HQKnowledge:
    def __init__(self, rec=None):
        self.items: list = []
        self.rec = rec
        self._n = 0

    def add(self, inflow: str, now: float, topic: str = "enemy_presence", place: str = "", content: str = "",
            source: str = "", fidelity: str = "approximate", where=None) -> dict:
        if inflow not in INFLOWS:
            if self.rec is not None:
                self.rec.write("knowledge", holder="hq", refused=inflow, content=str(content)[:120])
            raise InflowRefused(f"HQ has no inflow {inflow!r}")
        self._n += 1
        item = {"id": f"k{self._n}", "inflow": inflow, "topic": topic, "place": str(place or ""), "content": str(content)[:200],
                "source": source, "fidelity": fidelity, "t": now, "where": where}
        self.items.append(item)
        del self.items[:-200]
        if self.rec is not None:
            self.rec.write("knowledge", holder="hq", **{k: v for k, v in item.items() if k != "where"})
        return item

    def lookup(self, topic: str, about: str, now: float) -> dict:
        """-> {"kind": known | reported | stale | unknown, "item": the newest matching item or None}. The absence of a
        record is always `unknown`, never a negative."""
        a = str(about or "").lower().strip()
        cands = [i for i in self.items if i["inflow"] in ("standing", "player_report", "released")
                 and (i["topic"] == topic or topic in ("other", "", None))
                 and (not a or a in i["place"].lower() or a in i["content"].lower() or not i["place"])]
        if a:
            exact = [i for i in cands if a in i["place"].lower() or a in i["content"].lower()]
            cands = exact or [i for i in cands if not i["place"] and i["inflow"] == "standing"]
        if not cands:
            return {"kind": "unknown", "item": None}
        it = max(cands, key=lambda i: i["t"])
        if it["inflow"] == "player_report":
            return {"kind": "reported", "item": it}
        if it["inflow"] != "standing" and now - it["t"] > STALE_S:
            return {"kind": "stale", "item": it}
        return {"kind": "known", "item": it}
