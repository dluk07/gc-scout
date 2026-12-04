"""fetch_boxscores.py — pull & permanently cache box scores for every completed game of
every team listed in the given teams files (needs a fresh GC_TOKEN in .env).

Usage: python fetch_boxscores.py teams.txt teams_8c.txt ...
"""
import sys
import gc_api
from main import parse_teams_file

sys.stdout.reconfigure(encoding="utf-8")
ids = []
for f in sys.argv[1:]:
    me, opps, extra, _ = parse_teams_file(f)
    ids += [me] + list(opps) + list(extra)
ids = list(dict.fromkeys(i for i in ids if i))
got = miss = cached = 0
for sid in ids:
    try:
        games = gc_api.get_games(sid)
    except gc_api.GCError as e:
        print(" !", sid, e); continue
    done = [g for g in games if g.get("game_status") == "completed" and g.get("score")]
    for g in done:
        if (gc_api.BOX / f"{g['id']}.json").exists():
            cached += 1; continue
        b = gc_api.get_boxscore(g["id"])
        if b and sid in b: got += 1
        else: miss += 1
    print(f"  {sid}: {len(done)} completed games")
print(f"fetched {got}, already cached {cached}, unavailable {miss}, teams {len(ids)}")
