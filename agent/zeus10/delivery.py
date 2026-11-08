"""V010 delivery: put the stateless aizeus_x64.dll next to arma3_x64.exe and link <Arma 3>\\aizeus_cmd to the
command folder (file patching reads the game folder fresh from disk). Learned from the friend's v9.1 build:
no @mod / PBO / Launcher tick is needed for an extension in the game folder."""
from __future__ import annotations

import glob
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

IS_WINDOWS = os.name == "nt"
ROOT = Path(__file__).resolve().parent.parent
DLL_SRC = ROOT / "extension" / "aizeus_x64.dll"
WANT_VERSION = "AIZeusBridge 2.0"


def find_arma_root(rpt_dir: str | None = None, configured: str | None = None) -> Path | None:
    """The Arma 3 install folder: config 'arma_dir', else the exe path in the newest .rpt header, else the
    registry, else the default Steam folder."""
    if configured and Path(configured).is_dir():
        return Path(configured)
    rpt_dir = rpt_dir or str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Arma 3")
    for f in sorted(glob.glob(os.path.join(rpt_dir, "*.rpt")), key=os.path.getmtime, reverse=True)[:5]:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for _, line in zip(range(15), fh):
                    m = re.search(r'"?([A-Za-z]:\\[^"]*?\\arma3[^"\\]*\.exe)"?', line, re.I)
                    if m and Path(m.group(1)).parent.is_dir():
                        return Path(m.group(1)).parent
        except OSError:
            continue
    if IS_WINDOWS:
        try:
            import winreg
            for key in (r"SOFTWARE\WOW6432Node\Bohemia Interactive\Arma 3", r"SOFTWARE\Bohemia Interactive\Arma 3"):
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                        d = Path(winreg.QueryValueEx(k, "main")[0])
                        if d.is_dir():
                            return d
                except OSError:
                    pass
        except ImportError:
            pass
    d = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Arma 3")
    return d if d.is_dir() else None


def install_extension(root: Path | None, src: Path = DLL_SRC) -> tuple[bool, str]:
    """Copy aizeus_x64.dll into the Arma 3 folder when missing or different. Fails (with a clear message) while
    Arma is running, because Windows locks a loaded DLL."""
    if root is None:
        return False, "Arma 3 folder not found - set \"arma_dir\" in config.json (fast DLL channel off)"
    if not src.exists():
        return False, f"{src.name} missing in {src.parent} (fast DLL channel off)"
    dst = root / src.name
    want = hashlib.sha1(src.read_bytes()).hexdigest()
    try:
        if dst.exists() and hashlib.sha1(dst.read_bytes()).hexdigest() == want:
            return True, f"DLL up to date in {root}"
        shutil.copyfile(src, dst)
        return True, f"DLL installed in {root}"
    except PermissionError:
        return False, (f"could not update {src.name} - Arma is running. Quit Arma, start the agent, THEN start Arma "
                       "(BattlEye off)")
    except OSError as e:
        return False, f"could not install {src.name} ({e})"


def _is_junction(p: Path) -> bool:
    f = getattr(os.path, "isjunction", None)
    if f is not None:
        return f(p)
    try:
        return bool(os.readlink(p))
    except (OSError, ValueError):
        return False


def link_game_root(root: Path | None, target: Path | None) -> tuple[bool, str]:
    """<Arma 3>\\aizeus_cmd -> the command folder (a junction: no admin rights needed)."""
    if not IS_WINDOWS:
        return False, "game-folder link: not Windows"
    if root is None or target is None:
        return False, "game-folder link off (Arma folder or command folder unknown)"
    link = root / "aizeus_cmd"
    try:
        if _is_junction(link):
            if Path(os.path.realpath(link)) == Path(os.path.realpath(target)):
                return True, "game-folder link ready"
            os.rmdir(link)                        # removes only the link, never the files it points to
        elif link.exists():
            return False, f"{link} exists and is not a link - game-folder channel off"
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        if _is_junction(link) or link.exists():
            return True, "game-folder link ready"
        return False, f"game-folder link failed ({(r.stderr or r.stdout).strip()[:120]})"
    except OSError as e:
        return False, f"game-folder link failed ({e})"


def setup(cfg: dict, bridge) -> list[str]:
    """Run once at start. Returns lines for the console."""
    root = find_arma_root(cfg.get("rpt_dir"), cfg.get("arma_dir"))
    out = []
    ok, msg = install_extension(root)
    out.append(msg)
    r2t = ROOT / "extension" / "aizeus_r2t_x64.dll"          # V015: the AI camera (optional, separate from the bridge)
    if r2t.exists() and str((cfg.get("vision") or {}).get("r2t", "auto")).lower() != "never":   # inert unless called (/r2tprobe)
        ok3, msg3 = install_extension(root, r2t)
        out.append(("R2T camera: " + msg3) if ok3 else ("R2T camera off: " + msg3))
    ok2, msg2 = link_game_root(root, getattr(bridge, "dll_dir", None))
    out.append(msg2)
    out.append("REMINDER: untick the old @AIZeus mod in the Launcher - V010 needs only the DLL in the game folder; "
               "BattlEye must be OFF")
    return out
