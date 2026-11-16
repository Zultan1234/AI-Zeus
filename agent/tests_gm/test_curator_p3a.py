"""[SIM] Moved from V020P tests/test_curator_p3a.py. P3a shadow Zeus without a model: world state, assessor (phase, features, stand-down, drought), desk
(check-in schedule, triggers, vetoes, decision records), host markers, report and review list.
Every test drives a scripted timeline; nothing here touches the game."""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
HERE = Path(__file__).resolve().parent

from gm import config as cconfig  # noqa: E402
from gm.app import Session  # noqa: E402
from gm.assess.assessor import Assessor  # noqa: E402
from gm.desk.desk import Desk  # noqa: E402
from gm.core.journal import Journal, read  # noqa: E402
from gm.console.report import build  # noqa: E402
from gm.sense.sensing import Sensing  # noqa: E402
from gm.world.state import World  # noqa: E402

BASE = [15193, 17347]
E2 = {"id": "2:7", "name": "E2", "side": "EAST", "alive": 4, "pos": [17243, 18042], "knows": 0, "seen": 0,
      "beh": "SAFE", "cm": "YELLOW", "spd": "LIMITED", "wps": 6}
E1 = {"id": "2:5", "name": "E1", "side": "EAST", "alive": 7, "pos": [17868, 18148], "knows": 0, "seen": 0}


def cfg():
    return cconfig.load(Path("/nonexistent.json"))


def player(pos, speed=0, vehicle="", air=False, upright=1.0, name="mahdi", alive=True):
    return {"name": name, "side": "WEST", "pos": list(pos), "speed": speed, "vehicle": vehicle, "air": air,
            "upright": upright, "alive": alive, "damage": 0, "stance": "STAND"}


class Sim:
    """A scripted session: situation reports every 10 s, events when the script says so."""

    def __init__(self, mind=None, control=None):
        self.t = 1000.0
        self.c = cfg()
        self.w = World()
        self.a = Assessor(self.c, self.t)
        self.d = Desk(self.c, self.t, mind=mind, control=control)
        self.decisions = []
        self.last = None

    def report(self, players, groups=(E1, E2)):
        self.w.observe({"type": "situation", "data": {"seq": 1, "epoch": "E1", "time": 0, "players": players,
                                                      "groups": [dict(g) for g in groups]}}, self.t)
        return self.step()

    def event(self, ty, **data):
        self.w.observe({"type": "event", "event": ty, "data": data}, self.t)

    def step(self):
        self.last = self.a.assess(self.w, self.t)
        self.decisions += self.d.tick(self.last, self.w, self.t)
        return self.last

    def run(self, seconds, players, groups=(E1, E2), every=10):
        end = self.t + seconds
        while self.t < end:
            self.t += every
            self.report(players, groups)
        return self.last


class TestPhases(unittest.TestCase):
    def test_staging_at_base_and_movement_away(self):
        s = Sim()
        self.assertEqual(s.report([player(BASE)])["phase"], "staging")
        a = s.run(30, [player([16000, 17700], speed=40, vehicle="B_MRAP_01_F")])
        self.assertEqual(a["phase"], "movement")
        self.assertEqual(a["features"]["in_vehicle"], 1)
        self.assertEqual(a["features"]["mean_speed_kmh"], 40)

    def test_contact_recovery_then_movement(self):
        s = Sim()
        far = [player([17700, 18100], speed=0)]
        s.report(far)
        s.t += 5
        s.event("player_hit", player="mahdi", by="", byPlayer=False, damage=0.3, dist=90, **{"from": "west"})
        a = s.step()
        self.assertEqual(a["phase"], "contact")
        s.run(30, far)
        self.assertEqual(s.last["phase"], "contact")                     # decay 45 s not yet over
        s.run(30, far)
        self.assertEqual(s.last["phase"], "recovery")
        s.run(100, far)
        self.assertEqual(s.last["phase"], "recovery")                    # floor passed but nobody moved
        a = s.run(20, [player([17760, 18200], speed=12)])
        self.assertEqual(a["phase"], "movement")

    def test_hostile_awareness_is_contact(self):
        s = Sim()
        aware = dict(E1, knows=2.4)
        a = s.report([player([17700, 18100])], groups=(aware, E2))
        self.assertEqual(a["phase"], "contact")
        self.assertIn("E1", a["features"]["aware_groups"])

    def test_shots_without_hostiles_near_are_not_contact(self):
        s = Sim()
        s.report([player(BASE)])
        s.event("shots", player="mahdi", shots=10, weapons=["MX"])
        a = s.step()
        self.assertEqual(a["phase"], "staging")
        self.assertEqual(a["features"]["shots_no_hostile_60s"], 10)

    def test_shots_with_hostiles_near_are_contact(self):
        s = Sim()
        s.report([player([17800, 18100])])
        s.event("shots", player="mahdi", shots=3, weapons=["MX"])
        self.assertEqual(s.step()["phase"], "contact")

    def test_belief_split_near_base_edge(self):
        s = Sim()
        a = s.report([player([BASE[0] + 390, BASE[1]])])
        self.assertEqual(a["belief"]["staging"], 0.5)
        self.assertEqual(a["belief"]["movement"], 0.5)


class TestFoundInGame20261115(unittest.TestCase):
    """The four misreadings of the first solo shadow session (journal session_20261115_170121_829cc5)."""

    def test_no_data_is_unknown_not_movement(self):
        s = Sim()
        s.t += 10
        self.assertEqual(s.step()["phase"], "unknown")

    def test_helicopter_over_base_is_not_staging(self):
        s = Sim()
        a = s.report([player([15139, 17208], speed=204, vehicle="B_Heli_Light_01_F", air=True)])
        self.assertEqual(a["phase"], "movement")

    def test_own_crash_is_not_contact(self):
        s = Sim()
        s.report([player(BASE)])
        s.event("killed", name="MH-9 Hummingbird", weapon="MH-9 Hummingbird", kind="vehicle", byPlayer=True,
                text="mahdi destroyed MH-9 Hummingbird with MH-9 Hummingbird, 1 m")
        s.event("killed", name="mahdi", weapon="", kind="man", byPlayer=True, by="", player=True, side="WEST",
                text="mahdi died")
        a = s.step()
        self.assertEqual(a["phase"], "staging")
        self.assertEqual(a["features"]["casualties_5min"], 1)          # still a casualty

    def test_killed_by_enemy_and_killing_enemies_are_contact(self):
        s = Sim()
        s.report([player([17300, 18000])])
        s.event("killed", name="Vadim Zhukov", weapon="MX", kind="man", byPlayer=True, side="EAST")
        self.assertEqual(s.step()["phase"], "contact")
        s2 = Sim()
        s2.report([player([16000, 17700])])
        s2.event("killed", name="mahdi", weapon="AK-74M", kind="man", byPlayer=False, by="Aleksander Pushkin",
                 player=True, side="WEST")
        self.assertEqual(s2.step()["phase"], "contact")

    def test_flying_is_not_a_stunt_but_a_car_jump_is(self):
        s = Sim()
        heli = player([16000, 17700], speed=180, vehicle="B_Heli_Light_01_F", air=True)
        heli["vkind"] = "air"
        s.run(40, [heli])
        self.assertIsNone(s.last["standdown"])
        car = player([16000, 17700], speed=80, vehicle="B_MRAP_01_F", air=True)
        car["vkind"] = "land"
        s.run(20, [car])
        self.assertEqual(s.last["standdown"]["source"], "detector")


class TestStandDownAndDrought(unittest.TestCase):
    def test_detector_on_stunts_and_release(self):
        s = Sim()
        s.report([player([16000, 17700], speed=60, vehicle="B_MRAP_01_F")])
        s.run(20, [player([16000, 17700], speed=70, vehicle="B_MRAP_01_F", air=True)])
        self.assertEqual(s.last["standdown"]["source"], "detector")
        self.assertIn("standdown_start", [d["trigger"] for d in s.decisions])
        s.run(50, [player([16100, 17700], speed=50, vehicle="B_MRAP_01_F")])
        self.assertIsNotNone(s.last["standdown"])                         # release needs 60 s without signs
        s.run(20, [player([16100, 17700], speed=50, vehicle="B_MRAP_01_F")])
        self.assertIsNone(s.last["standdown"])
        self.assertIn("standdown_end", [d["trigger"] for d in s.decisions])

    def test_one_airborne_report_is_not_enough(self):
        s = Sim()
        s.report([player([16000, 17700], speed=70, vehicle="B_MRAP_01_F", air=True)])
        self.assertIsNone(s.last["standdown"])

    def test_host_marker_fun_and_funend(self):
        s = Sim()
        s.report([player([16000, 17700])])
        s.a.host_marker("fun", s.t)
        self.assertEqual(s.step()["standdown"]["source"], "host marker")
        s.t += 100
        s.a.host_marker("funend", s.t)
        s.run(30, [player([16000, 17700])])
        self.assertIsNotNone(s.last["standdown"])                         # decays for 60 s after /funend
        s.run(40, [player([16000, 17700])])
        self.assertIsNone(s.last["standdown"])

    def test_leaving_base_resets_the_quiet_clock(self):
        """Found in a demo run: ten minutes at base then driving out triggered a drought at once."""
        s = Sim()
        s.run(600, [player(BASE)])
        s.run(60, [player([16000, 17700], speed=40, vehicle="B_MRAP_01_F")])
        self.assertFalse(s.last["drought"])
        self.assertLess(s.last["features"]["since_event_s"], 70)
        self.assertNotIn("drought", [d["trigger"] for d in s.decisions])
        s.run(260, [player([16000, 17700], speed=40, vehicle="B_MRAP_01_F")])
        self.assertTrue(s.last["drought"])

    def test_drought_once_after_five_quiet_minutes_in_movement(self):
        s = Sim()
        s.run(320, [player([16000, 17700], speed=30, vehicle="B_MRAP_01_F")])
        self.assertTrue(s.last["drought"])
        self.assertEqual([d["trigger"] for d in s.decisions].count("drought"), 1)


class TestCheckIns(unittest.TestCase):
    def test_schedule_staging_300_movement_120_none_in_contact(self):
        s = Sim()
        s.run(310, [player(BASE)])
        staging = [d for d in s.decisions if d["trigger"] == "checkin"]
        self.assertEqual(len(staging), 1)
        self.assertEqual(staging[0]["phase"], "staging")
        n = len(s.decisions)
        s.run(250, [player([16000, 17700], speed=30, vehicle="B_MRAP_01_F")])
        moving = [d for d in s.decisions[n:] if d["trigger"] == "checkin"]
        self.assertEqual(len(moving), 2)
        for d in moving:
            self.assertEqual(d["outcome"], "HOLD")
            self.assertIn("no_model_yet", d["reason"])
            self.assertTrue(d["shadow"])
        n = len(s.decisions)
        for _ in range(12):                                               # two minutes of contact
            s.t += 10
            s.event("player_hit", player="mahdi", by="", byPlayer=False, damage=0.1, dist=80, **{"from": "w"})
            s.report([player([17700, 18100])])
        self.assertEqual([d for d in s.decisions[n:] if d["trigger"].startswith("checkin")], [])

    def test_one_checkin_60_s_after_contact_ends(self):
        s = Sim()
        s.report([player([17700, 18100])])
        s.event("player_hit", player="mahdi", by="", byPlayer=False, damage=0.1, dist=80, **{"from": "w"})
        s.step()
        s.run(160, [player([17700, 18100])])
        after = [d for d in s.decisions if d["trigger"] == "checkin_after_contact"]
        self.assertEqual(len(after), 1)
        self.assertEqual(after[0]["phase"], "recovery")
        self.assertIn(1, after[0]["vetoes"])

    def test_stale_data_holds(self):
        s = Sim()
        s.report([player([16000, 17700], speed=30, vehicle="B_MRAP_01_F")])
        s.t += 200                                                        # no reports for 200 s
        s.step()                                                          # phase becomes unknown
        self.assertEqual(s.last["phase"], "unknown")
        self.assertEqual(s.decisions[-1]["trigger"], "no_data")
        self.assertEqual(s.decisions[-1]["reason"], "no fresh situation report from the mission")
        s.t += 300
        s.step()
        self.assertEqual([d["trigger"] for d in s.decisions].count("no_data"), 1)   # recorded once, no check-ins

    def test_urgent_casualties(self):
        s = Sim()
        names = ["a", "b"]
        s.report([player([17700, 18100], name=n) for n in names])
        s.event("killed", name="a", byPlayer=False)
        s.t += 5
        s.event("killed", name="b", byPlayer=False)
        s.step()
        self.assertIn("urgent_casualties", [d["trigger"] for d in s.decisions])


class TestDeskWithAMind(unittest.TestCase):
    def test_pending_then_finish_caps_the_requested_gap(self):
        s = Sim(mind=True)
        s.run(130, [player([16000, 17700], speed=30, vehicle="B_MRAP_01_F")])
        pend = [d for d in s.decisions if d["outcome"] == "PENDING"]
        self.assertEqual(len(pend), 1)
        res = {"decided_by": "mind", "final": {"read": "quiet", "decision": "HOLD", "intents": [], "prepared": [],
                                                "hold": {"reason": "nothing", "next_look_s": 999}, "standdown": None}}
        fin = s.d.finish(pend[0], res, s.last, s.w, s.t)
        self.assertEqual(fin["outcome"], "HOLD")
        self.assertEqual(fin["next_checkin_in_s"], 360)                  # 999 asked, capped at 360 in movement
        self.assertIsNone(s.d.in_flight)


class Control:
    def __init__(self, v):
        self.v = v

    def verdict(self, now=None):
        return (self.v, [])


class TestVetoes(unittest.TestCase):
    def setUp(self):
        self.s = Sim(control=Control("ISOLATED (every observable item)"))

    def test_recovery_blocks_hostile_order_toward_players(self):
        s = self.s
        s.report([player([17700, 18100])])
        s.event("player_hit", player="mahdi", by="", byPlayer=False, damage=0.1, dist=80, **{"from": "w"})
        s.step()
        s.run(60, [player([17700, 18100])])
        r = s.d.check({"verb": "move_group", "group": "E2", "toward_players": True, "rung": 2}, s.last, s.w, s.t)
        self.assertIn(1, [x["veto"] for x in r])

    def test_standdown_blocks_rung_2(self):
        s = self.s
        s.report([player([16000, 17700])])
        s.a.host_marker("fun", s.t)
        a = s.step()
        self.assertIn(2, [x["veto"] for x in s.d.check({"verb": "move_group", "group": "E2", "rung": 2}, a, s.w, s.t)])
        self.assertEqual(s.d.check({"verb": "note", "rung": 1, "perceivable": False}, a, s.w, s.t), [])

    def test_contact_blocks_unsolicited_line_but_not_a_reply(self):
        s = self.s
        a = s.report([player([17700, 18100])], groups=(dict(E1, knows=3), E2))
        self.assertIn(3, [x["veto"] for x in s.d.check({"verb": "speak"}, a, s.w, s.t)])
        self.assertNotIn(3, [x["veto"] for x in s.d.check({"verb": "speak", "reply": True}, a, s.w, s.t)])

    def test_not_isolated_blocks_world_actions(self):
        s = Sim(control=Control("NOT ISOLATED"))
        a = s.report([player([16000, 17700])])
        self.assertIn(5, [x["veto"] for x in s.d.check({"verb": "move_group", "group": "E2"}, a, s.w, s.t)])

    def test_spawn_near_player_and_unknown_group(self):
        s = self.s
        a = s.report([player(BASE)])
        self.assertIn(6, [x["veto"] for x in s.d.check({"verb": "spawn_vehicle", "pos": [BASE[0] + 50, BASE[1]]}, a, s.w, s.t)])
        self.assertEqual([x["veto"] for x in s.d.check({"verb": "move_group", "group": "E9"}, a, s.w, s.t)], [0])


class TestSensingSituation(unittest.TestCase):
    def test_situation_and_tension_lines(self):
        sens = Sensing()
        data = {"seq": 3, "epoch": "E1", "time": 40, "players": [player(BASE)], "groups": [E2]}
        js = json.dumps(data)
        o = sens.feed(f"AIZP_SITUATION 3 0 1 {js}")[0]
        self.assertEqual(o["type"], "situation")
        self.assertEqual(o["data"]["groups"][0]["name"], "E2")
        t = sens.feed('AIZEUS_TENSION 0 1 {"label":"calm","closeHostiles":0}')[0]
        self.assertEqual(t["type"], "tension")


class TestSessionAndReport(unittest.TestCase):
    def test_session_markers_journal_and_review_list(self):
        with tempfile.TemporaryDirectory() as td:
            clock = [5000.0]
            j = Journal(Path(td), "C1-abcdef")
            ses = Session(cfg(), j, clock=lambda: clock[0])
            for i in range(40):                                          # 400 s: staging, then a drive
                clock[0] += 10
                p = player(BASE) if i < 20 else player([16000, 17700], speed=40, vehicle="B_MRAP_01_F")
                data = {"seq": i, "epoch": "E1", "time": i * 10, "players": [p], "groups": [E1, E2]}
                ses.feed(f"AIZP_SITUATION {i} 0 1 {json.dumps(data)}")
            self.assertIn("marked fun", ses.command("/fun MRAP jumps"))
            clock[0] += 10
            ses.think(clock[0], journal_it=True)
            self.assertIn("host marker", ses.command("/phase"))
            self.assertIn("D", ses.command("/decisions"))
            ses.command("/funend")
            j.close()
            recs = read(j.path)
            kinds = {r["kind"] for r in recs}
            self.assertTrue({"assessment", "decision", "host_marker"} <= kinds)
            text, rows = build(j.path)
            self.assertIn("## Time per phase", text)
            self.assertIn("staging", text)
            kinds = {r["kind"] for r in rows}
            self.assertTrue({"phase_check", "missed_opportunity", "near_marker"} <= kinds, kinds)
            self.assertTrue(all(r["rating (good/acceptable/bad/unsafe)"] in ("", "(right/wrong)") for r in rows))
            # the CSV the owner opens
            from gm.console import report
            out = Path(td) / "out.csv"
            with open(out, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
            self.assertGreater(len(out.read_text(encoding="utf-8-sig").splitlines()), 5)
            del report

    def test_quiet_stretch_listed_not_failed(self):
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td), "C1-abcdef")
            t = 1000.0
            for s in range(0, 500, 10):
                j.write("assessment", phase="movement", belief={}, features={"since_event_s": s}, standdown=None,
                        drought=s >= 300, evidence=[], data_age_s=1)
                j._fh.flush()
            j.close()
            text, rows = build(j.path)
            self.assertIn("Quiet stretches over 6 minutes (listed for review, not failures)", text)
            self.assertIn("quiet_period", {r["kind"] for r in rows})
            del t


class TestStillCannotSend(unittest.TestCase):
    def test_new_modules_have_no_sending_path(self):
        # V021: the files V020P's world.py, assess.py, desk.py, report.py and app.py became
        files = [ROOT / "gm" / "app.py", ROOT / "gm" / "console" / "report.py", ROOT / "gm" / "console" / "review.py"] + \
            [ROOT / "gm" / "world" / n for n in ("state.py", "model.py", "places.py")] + \
            [f for d in ("assess", "desk") for f in sorted((ROOT / "gm" / d).glob("*.py"))]
        for f in files:
            name = f"{f.parent.name}/{f.name}"
            src = f.read_text(encoding="utf-8")
            for bad in ("Bridge", ".send(", ".query(", "handrun", "urllib", "socket.", "run_sqf"):
                self.assertNotIn(bad, src.split('"""', 2)[-1], f"{name}: {bad}")


if __name__ == "__main__":
    unittest.main()
