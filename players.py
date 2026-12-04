"""players.py — per-team player leaderboards (top hitters / top pitchers) from box scores.

Box scores are signed-in only, so gc_api.get_boxscore() keeps the raw responses under
cache/box/ (gitignored). Here each one is reduced to a compact line set and stored in
boxscores.json (committed, like game_types.json) so token-less runs — e.g. the GitHub
Action — still build the leaderboards. Only first name + jersey number are kept.

A box score holds BOTH teams: the requesting seed (keyed by its shortId) and the
opponent (keyed by a team UUID). That lets us build a profile for a team we have no
GameChanger page for (e.g. Redhawks 8U Red) purely from its games against seeds.
"""
import json
from pathlib import Path

import gc_api

STORE = Path(__file__).parent / "boxscores.json"
BAT_KEYS = ["AB", "R", "H", "RBI", "BB", "SO", "2B", "3B", "HR", "TB", "SB", "HBP"]
PIT_KEYS = ["OUTS", "H", "R", "ER", "BB", "SO", "#P", "BF"]


def _load_store():
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _compact(raw):
    """raw box score -> {teamKey: {"p": {pid: [num, first]}, "b": {pid: [...]},
    "x": {pid: [...]}}}  (b = batting per BAT_KEYS, x = pitching per PIT_KEYS)."""
    out = {}
    for key, t in raw.items():
        if not isinstance(t, dict) or "groups" not in t:
            continue
        ppl = {p["id"]: [p.get("number") or "", (p.get("first_name") or "").strip()]
               for p in t.get("players", [])}
        bat, pit = {}, {}
        for g in t["groups"]:
            extra = {}
            for e in g.get("extra", []):
                for s in e.get("stats", []):
                    extra.setdefault(s["player_id"], {})[e["stat_name"]] = s.get("value") or 0
            for row in g.get("stats", []):
                pid, st = row["player_id"], dict(row.get("stats") or {})
                st.update(extra.get(pid, {}))
                if g["category"] == "lineup":
                    bat[pid] = [st.get(k, 0) or 0 for k in BAT_KEYS]
                elif g["category"] == "pitching":
                    st["OUTS"] = round((st.get("IP") or 0) * 3)
                    pit[pid] = [st.get(k, 0) or 0 for k in PIT_KEYS]
        out[key] = {"p": ppl, "b": bat, "x": pit}
    return out


def sync(game_ids, fetch=True):
    """Make sure boxscores.json has every game in game_ids that we can get. Uses the raw
    cache first, then the API if a GC_TOKEN is set. Returns the store."""
    store = _load_store()
    changed = False
    for gid in dict.fromkeys(game_ids):
        if not gid or gid in store:
            continue
        try:
            raw = gc_api.get_boxscore(gid, fetch=fetch)
        except gc_api.GCError as e:
            print(f"  ! box scores: {e}")
            fetch = False
            raw = gc_api.get_boxscore(gid, fetch=False)
        if raw:
            store[gid] = _compact(raw)
            changed = True
    if changed:
        STORE.write_text(json.dumps(store, separators=(",", ":"), sort_keys=True),
                         encoding="utf-8")
    return store


def leaderboards(data, store):
    """Aggregate player lines per team node over the deduped games in
    data["all_games"] (scrimmages included — unlike the ratings). Each physical game is counted once per team, preferring the box
    score from the team's OWN feed (its scorer knows its roster best); otherwise the
    opposing seed's scorer's copy is used — that's how non-seed teams (no GameChanger
    page) get a profile. Players are keyed by jersey number (player ids are per-scorer),
    falling back to first name when a scorer left the number blank."""
    from collections import Counter
    gid_sid = data.get("gid_sid", {})
    sid_cn = {t["short_id"]: cn for cn, t in data["teams"].items() if t.get("short_id")}
    teams = {}

    def side_for(cn, source_ids):
        """(box side for team cn, own_feed?) or (None, False)"""
        fallback = None
        for gid in source_ids:
            box, sid = store.get(gid), gid_sid.get(gid)
            if not box or sid not in box:
                continue
            if sid_cn.get(sid) == cn:
                return box[sid], True
            others = [k for k in box if k != sid]
            if fallback is None and len(others) == 1:
                fallback = box[others[0]]
        return fallback, False

    for g in data.get("all_games", data["games"]):
        for cn in (g["a"], g["b"]):
            side, _own = side_for(cn, g.get("source_ids") or [])
            if not side:
                continue
            t = teams.setdefault(cn, {"games": 0, "bat": {}, "pit": {}, "names": {}, "bg": Counter()})
            t["games"] += 1
            def key(pid):
                num, first = side["p"].get(pid, ["", ""])
                k = ("#" + num) if num else ("@" + first.lower())
                t["names"].setdefault(k, Counter())[(num, first)] += 1
                return k
            for pid, row in side["b"].items():
                k = key(pid)
                acc = t["bat"].setdefault(k, [0] * len(BAT_KEYS))
                for i, v in enumerate(row):
                    acc[i] += v
                t["bg"][k] += 1
            for pid, row in side["x"].items():
                k = key(pid)
                acc = t["pit"].setdefault(k, [0] * (len(PIT_KEYS) + 1))
                for i, v in enumerate(row):
                    acc[i] += v
                acc[-1] += 1   # appearances

    out = {}
    for cn, t in teams.items():
        who = {k: c.most_common(1)[0][0] for k, c in t["names"].items()}
        hitters, pitchers = [], []
        for pid, r in t["bat"].items():
            s = dict(zip(BAT_KEYS, r))
            pa = s["AB"] + s["BB"] + s["HBP"]
            if pa < 1:
                continue
            avg = s["H"] / s["AB"] if s["AB"] else 0
            obp = (s["H"] + s["BB"] + s["HBP"]) / pa
            slg = s["TB"] / s["AB"] if s["AB"] else 0
            num, first = who.get(pid, ["", "?"])
            hitters.append({"n": num, "f": first, "g": t["bg"][pid], "pa": pa,
                            "ab": s["AB"], "h": s["H"], "xb": s["2B"] + s["3B"] + s["HR"],
                            "hr": s["HR"], "r": s["R"], "rbi": s["RBI"], "bb": s["BB"],
                            "so": s["SO"], "sb": s["SB"], "avg": round(avg, 3),
                            "obp": round(obp, 3), "ops": round(obp + slg, 3)})
        for pid, r in t["pit"].items():
            s = dict(zip(PIT_KEYS + ["APP"], r))
            outs = s["OUTS"]
            if outs < 1:
                continue
            ip = outs / 3
            bf = s["BF"] or (outs + s["H"] + s["BB"])
            num, first = who.get(pid, ["", "?"])
            pitchers.append({"n": num, "f": first, "app": s["APP"],
                             "ip": f"{outs // 3}.{outs % 3}", "h": s["H"], "r": s["R"],
                             "er": s["ER"], "bb": s["BB"], "so": s["SO"],
                             "era": round(s["ER"] * 6 / ip, 2),   # 6-inning games
                             "whip": round((s["H"] + s["BB"]) / ip, 2),
                             "k": round(s["SO"] / bf, 3) if bf else 0,
                             "w": round(s["BB"] / bf, 3) if bf else 0,
                             "_outs": outs})
        hitters.sort(key=lambda p: (p["ops"], p["pa"]), reverse=True)
        # pitchers: most innings first (who you'll actually see in the circle)
        pitchers.sort(key=lambda p: (p["_outs"], -p["whip"]), reverse=True)
        for p in pitchers:
            del p["_outs"]
        B = [sum(r[i] for r in t["bat"].values()) for i in range(len(BAT_KEYS))]
        P = [sum(r[i] for r in t["pit"].values()) for i in range(len(PIT_KEYS))]
        b, x = dict(zip(BAT_KEYS, B)), dict(zip(PIT_KEYS, P))
        pa = b["AB"] + b["BB"] + b["HBP"]
        bf = x["BF"] or (x["OUTS"] + x["H"] + x["BB"])
        team = {
            "avg": round(b["H"] / b["AB"], 3) if b["AB"] else None,
            "obp": round((b["H"] + b["BB"] + b["HBP"]) / pa, 3) if pa else None,
            "kb": round(b["SO"] / pa, 3) if pa else None,        # their hitters' K rate
            "bbp": round(x["BB"] / bf, 3) if bf else None,       # their pitchers' walk rate
            "kp": round(x["SO"] / bf, 3) if bf else None,        # their pitchers' K rate
            "sbg": round(b["SB"] / t["games"], 1) if t["games"] else None,
        }
        out[cn] = {"games": t["games"], "team": team, "hitters": hitters, "pitchers": pitchers}
    return out


def field_averages(boards):
    """League-wide (all teams with box data) averages of the team rates, for context."""
    keys = ["avg", "obp", "kb", "bbp", "kp", "sbg"]
    out = {}
    real = [b for b in boards.values() if b["hitters"]]   # skip score-only teams
    for k in keys:
        vals = [b["team"][k] for b in real if b["team"].get(k) is not None]
        out[k] = round(sum(vals) / len(vals), 3) if vals else None
    return out


def build(data, fetch=True):
    """Sync box scores for every game in data and return (boards, field averages)."""
    games = data.get("all_games", data["games"])
    ids = [gid for g in games for gid in (g.get("source_ids") or [])]
    store = sync(ids, fetch=fetch)
    boards = leaderboards(data, store)
    have = sum(1 for g in games if any(i in store for i in g.get("source_ids") or []))
    print(f"[players] box scores for {have}/{len(games)} games (incl. scrimmages); "
          f"player stats for {len(boards)} teams")
    return {"teams": boards, "field": field_averages(boards)}
