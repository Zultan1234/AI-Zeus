"""V027_SPUI wiring on top of V026: the dashboard (zeus27/dash27.py + web/index.html), the map drawn from the game
(mapgen27.py), the token tally (tokens27.py), the voice link for Voice Agent V003 (voice27.py) and the prompt changes
for voice. Nothing in the game changes."""
from __future__ import annotations

from zeus5.runtime import cprint
from zeus26.app26 import Brain26
from zeus27 import dash27, mapgen27, tokens27, voice27

V027_RULES = """

V027 - VOICE (these override anything above):
- HQ radio lines and NPC lines are ALSO SPOKEN ALOUD in TeamSpeak. Keep them to ONE short sentence (12 words or less);
  only the first sentence or two are voiced, so put the key fact first. Never read out lists.
- Zeus (gm_say) is NEVER spoken: talking with Zeus is text only. Zeus text may be a short narrative line.
- Players may talk by voice. Their words reach HQ or an NPC as normal chat; names can be misheard - be kind about it.
- Facts about players heard in their voice chatter are kept with remember_player: use them now and then to surprise them.
"""
CHAT_VOICE = {
    "hq": "\nVOICE: your answer is spoken on the radio. One short sentence, 12 words or less, key fact first. No lists.",
    "npc": "\nVOICE: you are heard out loud. One short sentence, 12 words or less, in character.",
    "soldier": "\nVOICE: you are heard out loud. One short sentence, 12 words or less.",
    "zeus": "\nTEXT ONLY: Zeus is never spoken. Short.",
    "gm": "\nTEXT ONLY: Zeus is never spoken. Short.",
}


class Brain27(Brain26):
    def system(self):
        return super().system() + V027_RULES


def _chat_rules():
    import zeus_v020 as z  # noqa: PLC0415
    C = z.ChatAgent
    if getattr(C, "_v027", False):
        return
    orig = C.extra_rules

    def extra_rules(self, role):
        return orig(self, role) + CHAT_VOICE.get(role, "")

    C.extra_rules, C._v027 = extra_rules, True


def setup(ctx, cfg):
    tokens27.install()
    _chat_rules()
    voice27.install(ctx, cfg)
    import zeus_v020 as z  # noqa: PLC0415
    mapgen27.start(ctx, z.ROOT)
    dash27.start(ctx, cfg)
    cprint("system", "V027_SPUI: dashboard + map + token tally + voice link (Voice Agent V003); Zeus stays text only")
