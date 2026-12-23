#!/usr/bin/env python3
"""Games Soju users have played, for the game pages (site/mac_games.py labels them "Plays").

Reads the anonymous play counts (site-worker/stats.js, the `plays` table) as JSON on stdin and
writes site/soju-plays.json with one line per game: id, title, how many installs played it and
for how many minutes in all. A game counts once it stayed open a few minutes in all. A start
that "ran" (open for a minute) is not enough: an anti-cheat or error window stays that long too. Nothing that identifies a person or a Mac is written.
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "soju-plays.json"
MIN_MINUTES = 3   # one start that stayed open a few minutes; a crash at launch never gets here
SQL = "select game, max(title) title, count(distinct install) players, sum(minutes) minutes from plays group by game"


def games(rows):
    out = []
    for r in rows:
        if not r.get("game") or int(r.get("minutes") or 0) < MIN_MINUTES:
            continue
        out.append({"game": str(r["game"])[:120], "title": str(r.get("title") or "")[:120],
                    "players": int(r.get("players") or 0), "minutes": int(r["minutes"])})
    return sorted(out, key=lambda g: (-g["players"], -g["minutes"], g["game"]))


def parse_d1_output(text):
    idx_arr = text.find("[")
    idx_obj = text.find("{")
    if idx_obj != -1 and (idx_arr == -1 or idx_obj < idx_arr):
        try:
            payload = json.loads(text[idx_obj:])
            if isinstance(payload, dict) and "error" in payload:
                err = payload["error"]
                msg = err.get("text") if isinstance(err, dict) else str(err)
                raise RuntimeError(f"D1 query error: {msg}")
        except json.JSONDecodeError:
            pass
    if idx_arr == -1:
        raise RuntimeError("D1 query returned no JSON results array")
    return json.loads(text[idx_arr:])[0]["results"]


if __name__ == "__main__":
    if sys.argv[1:] == ["--sql"]:
        print(SQL)
        sys.exit()
    text = sys.stdin.read()
    rows = parse_d1_output(text)
    OUT.write_text(json.dumps({"games": games(rows)}, ensure_ascii=False, indent=1) + "\n")
    print(f"{OUT.name}: {len(games(rows))} games")
