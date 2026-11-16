"""Census comparison (moved from V020P curator/control.py, unchanged).

WP4 adds the classes of D3 §4 (baseline, gm, run, unattributed) and attribution to gated actions. Until then every
group, unit or vehicle that appears, and every change of waypoints, is reported as unattributed, as in V020P.
"""
from __future__ import annotations


def diff_census(a: dict, b: dict) -> list:
    """Compare two censuses of the same epoch. Deaths and units leaving are notes; anything appearing is reported."""
    out = []
    ga = {g.get("id"): g for g in (a.get("groups") or []) if isinstance(g, dict)}
    gb = {g.get("id"): g for g in (b.get("groups") or []) if isinstance(g, dict)}
    for gid, g in gb.items():
        if gid not in ga:
            out.append({"kind": "group_appeared", "group": gid,
                        "text": f"new group {gid} '{g.get('name', '')}' ({g.get('side')}, {g.get('alive')} alive, key {g.get('key') or '-'})"})
            continue
        ua, ub = set(ga[gid].get("units") or []), set(g.get("units") or [])
        if ub - ua:
            out.append({"kind": "units_added", "group": gid, "units": sorted(ub - ua),
                        "text": f"group {gid} '{g.get('name', '')}' gained unit(s) {', '.join(sorted(ub - ua))} (added or replaced)"})
        if ua - ub:
            out.append({"kind": "units_gone", "group": gid, "units": sorted(ua - ub),
                        "text": f"group {gid} lost unit(s) {', '.join(sorted(ua - ub))} (dead or deleted)"})
        if int(g.get("wps") or 0) != int(ga[gid].get("wps") or 0) or g.get("play") != ga[gid].get("play"):
            out.append({"kind": "orders_changed", "group": gid,
                        "text": f"group {gid} '{g.get('name', '')}' waypoints {ga[gid].get('wps')} -> {g.get('wps')}, play '{ga[gid].get('play')}' -> '{g.get('play')}'"})
    for gid in ga:
        if gid not in gb:
            out.append({"kind": "group_gone", "group": gid, "text": f"group {gid} gone (all dead or deleted)"})
    va = {v[0] for v in (a.get("vehicles") or []) if isinstance(v, list) and v}
    for v in (b.get("vehicles") or []):
        if isinstance(v, list) and v and v[0] not in va:
            out.append({"kind": "vehicle_appeared", "vehicle": v[0],
                        "text": f"new vehicle {v[0]} ({v[1] if len(v) > 1 else '?'})"})
    return out
