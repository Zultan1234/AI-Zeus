"""The ONLY modules of `gm` allowed to import V020 code (zeus5 ... zeus18, zeus_v020) - D1 §7 route C.

Rules (tests_gm/test_structure.py ST-1 and ST-11):
  * a wrapper exposes pure data and pure functions, or a read-only reader;
  * importing a wrapper and calling its pure functions opens no network connection and writes no file;
  * V020's `Bridge` is never constructed (its constructor deletes command files and rewrites inbox.sqf);
  * no V020 tool method (`t_*`) and no `tools.run(...)` is ever called.
"""
