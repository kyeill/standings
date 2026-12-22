"""Check the back end actually does what it claims.

Most of this cannot be seen by looking at the page: the trend needs a week of
history to exist, the season test needs a preseason league to reject, and the
games-behind maths is only obviously right if you check it against ESPN's own
published column. So check it here.

    python selftest.py

Anything that needs the network is marked LIVE and will fail if ESPN is down;
everything else is arithmetic and runs offline.
"""

import datetime
import os
import shutil
import sys
import tempfile

import build
import chockey
import fetch
import history
import model
import odds
import season

PASS, FAIL = [], []


def check(name, got, want, note=""):
    ok = got == want
    (PASS if ok else FAIL).append(name)
    print("  %-4s %-52s %s" % ("ok" if ok else "FAIL", name,
                               "" if ok else "got %r, want %r %s" % (got, want, note)))


def near(name, got, want, tol=0.01):
    ok = got is not None and abs(got - want) <= tol
    (PASS if ok else FAIL).append(name)
    print("  %-4s %-52s %s" % ("ok" if ok else "FAIL", name,
                               "" if ok else "got %r, want %r" % (got, want)))


print("record parsing")
# College football publishes wins but NO losses -- the bug that silently
# collapsed every games-behind number until it was found.
check("cfb: losses come from the overall string",
      model.win_loss({"wins": "8", "overall": "8-3"}), (8.0, 3.0))
check("hockey: ignores the PTS suffix",
      model.win_loss({"overall": "41-31-10, 92 PTS"}), (41.0, 31.0))
check("conference basis reads vs. Conf.",
      model.win_loss({"wins": "30", "losses": "9", "vs. Conf.": "13-7"},
                     basis="conference"), (13.0, 7.0))
check("conference basis falls back when absent",
      model.win_loss({"wins": "30", "losses": "9"}, basis="conference"), (30.0, 9.0))

print("\ngames behind")
a = {"wins": "61", "losses": "70"}          # Tigers
b = {"wins": "68", "losses": "63"}          # White Sox, division leader
near("Tigers are 7 back of the White Sox", model.gap(a, b, model.GAMES), 7.0)
near("leader is 0 back of itself", model.gap(b, b, model.GAMES), 0.0)
near("ahead reads negative", model.gap(b, a, model.GAMES), -7.0)
near("points sports subtract points",
     model.gap({"points": "92"}, {"points": "113"}, model.POINTS), 21.0)

print("\nordering")
rows = [{"team": "Purdue", "stats": {"overall": "30-9", "vs. Conf.": "13-7"}},
        {"team": "Wisconsin", "stats": {"overall": "24-11", "vs. Conf.": "14-6"}}]
order = [r["team"] for r in model._order(rows, model.GAMES, "conference")]
check("conference table sorts on conference record", order, ["Wisconsin", "Purdue"])
order2 = [r["team"] for r in model._order(rows, model.GAMES, "overall")]
check("overall basis sorts the other way", order2, ["Purdue", "Wisconsin"])

print("\ntrend (the part that needs a week of history)")
real = history.HISTORY
tmp = tempfile.mkdtemp()
try:
    history.HISTORY = tmp
    today = datetime.date(2026, 9, 10)
    history.record("test", {"Detroit Lions": 55.0}, today - datetime.timedelta(days=7))
    history.record("test", {"Detroit Lions": 68.0}, today)
    prev, delta = history.trend("test", "Detroit Lions", 68.0, today)
    near("reading from 7 days ago is found", prev, 55.0)
    near("delta is the rise", delta, 13.0)
    check("a team with no history returns nothing",
          history.trend("test", "Nobody", 50.0, today), (None, None))
    # 20 days is outside the 5-10 day window and must not be used
    history.record("test", {"Old Team": 10.0}, today - datetime.timedelta(days=20))
    check("a reading far outside the window is ignored",
          history.previous("test", "Old Team", today), None)
    # recording twice in a day must not duplicate the row
    history.record("test", {"Detroit Lions": 99.0}, today)
    series = history.read("test")["Detroit Lions"]
    check("one row per team per day", len([d for d, _ in series if d == today]), 1)
finally:
    history.HISTORY = real
    shutil.rmtree(tmp, ignore_errors=True)

print("\nseason detection  [LIVE]")
today = datetime.date.today()
# Fixed dates, not today: "the NBA is out of season" was true when written and
# failed once the October opener came within the ten-day window. Mid-July is
# the middle of the MLB season; late August is the NBA's dead weeks, after the
# summer leagues and before preseason.
check("MLB is in season in mid-July",
      season.is_live("baseball/mlb", datetime.date(2026, 7, 15)), True)
check("NBA is out of season in late August",
      season.is_live("basketball/nba", datetime.date(2026, 8, 25)), False)

# Preseason must never count, or the app shows meaningless exhibition records.
# Tested against a synthetic payload rather than a real league, because which
# leagues are in preseason changes with the calendar.
_real_get = fetch.get
def _fake(events):
    return lambda *a, **k: {"events": events}
try:
    fetch.get = _fake([{"season": {"type": 1, "slug": "preseason"}}])
    check("a slate of only preseason games is not in season",
          season.is_live("football/nfl", today), False)
    fetch.get = _fake([{"season": {"type": 2, "slug": "regular-season"}}])
    check("a real game puts a league in season",
          season.is_live("football/nfl", today), True)
    fetch.get = _fake([{"season": {"type": 1, "slug": "preseason"}},
                       {"season": {"type": 2, "slug": "regular-season"}}])
    check("one real game among preseason is enough",
          season.is_live("football/nfl", today), True)
    fetch.get = _fake([{"season": {"type": 2, "slug": "fifa.friendly"}}])
    check("a friendly does not count", season.is_live("soccer/eng.1", today), False)

    # ESPN stopped accepting date RANGES on the scoreboard in September 2026 --
    # any league, any length, 400 "Failed to get events endpoint". Every call
    # must now be a single day, walked outward from today.
    asked = []
    def _record(url, params=None, **k):
        asked.append((params or {}).get("dates"))
        return {"events": []}
    fetch.get = _record
    season.is_live("soccer/uefa.europa", datetime.date(2026, 9, 18))
    check("no call asks for a date range",
          [d for d in asked if d and "-" in d], [])
    check("the walk starts at today", asked[0], "20260918")
    check("and goes nearest first", asked[1:3], ["20260917", "20260919"])
    # The old fallback sampled today, +/-3 and +/-7. From a Friday that misses
    # the Europa League's Thursdays at -1 and +6, and it missed them.
    check("every day of the window is checked when nothing is found",
          len(asked), 2 * season.WINDOW_DAYS + 1)

    # current_phase() had NO fallback when ranges broke, returned an empty set,
    # and every European table was dropped as "not in its league phase" while
    # the Champions League and Europa League were both mid-phase.
    fetch.get = _fake([{"season": {"type": 2, "slug": "league-phase"}}])
    check("the league phase is found from single days",
          season.current_phase("soccer/uefa.champions", today), {"league-phase"})
finally:
    fetch.get = _real_get

print("\ncollege hockey parsing  [offline]")
# The team schedule sends a score as {"value": 3.0, "displayValue": "3"}; the
# scoreboard sent "3". int() on the dict raises, the loop skips it, and every
# record in the table would silently read 0-0-0.
check("a schedule-shaped score parses",
      chockey._score({"score": {"value": 4.0, "displayValue": "4"}}), 4)
check("a scoreboard-shaped score still parses", chockey._score({"score": "2"}), 2)
# ESPN files conference TOURNAMENT games under the regular season, so only the
# note tells them apart -- and it writes "1st Round", not "first round".
for note in ("ECAC - 1st Round", "ECAC - Quarterfinal", "ECAC - Semifinal",
             "Big Ten - Championship", "Big Ten - Opening Round"):
    check("a tournament game is recognised: %s" % note,
          bool(chockey.TOURNAMENT.search(note)), True)
check("an ordinary game with no note is not",
      bool(chockey.TOURNAMENT.search("")), False)

print("\ncollege hockey derivation  [LIVE]")
rows = chockey.standings(datetime.date(2026, 4, 20))
check("all D1 teams present", len(rows), 63)
ecac = [r for r in rows if "East Coast" in r["conference"]]
b1g = [r for r in rows if r["conference"].startswith("Big Ten")]
check("ECAC has 12 teams", len(ecac), 12)
check("Big Ten has 7 teams", len(b1g), 7)
cornell = next((r for r in rows if "Cornell" in r["team"]), None)
check("Cornell is found", bool(cornell), True)
# Verified against the finished 2025-26 season. The ranged-scoreboard method
# this replaced had Michigan at 15-6-2, one game short of the 24 a seven-team
# Big Ten plays; every Big Ten team now lands on exactly 24.
if cornell:
    check("Cornell's 2025-26 ECAC record", cornell["stats"]["vs. Conf."], "14-6-2")
michigan = next((r for r in rows if r["team"] == "Michigan Wolverines"), None)
if michigan:
    check("Michigan's 2025-26 Big Ten record",
          michigan["stats"]["vs. Conf."], "16-6-2")
check("every Big Ten team plays the full 24",
      sorted({r["stats"]["wins"] + r["stats"]["losses"] + r["stats"]["ties"]
              for r in b1g}), [24])
# Tournament games excluded: nobody may exceed 22 + 1. The +1 is the known
# limit -- ESPN marks nothing that separates a non-conference game between two
# ECAC members, so such a game is counted, as it always was.
check("no ECAC record carries a playoff game",
      max(r["stats"]["wins"] + r["stats"]["losses"] + r["stats"]["ties"]
          for r in ecac) <= 23, True)
if cornell:
    import re as _re
    check("Cornell has a W-L-T conference record",
          bool(_re.fullmatch(r"\d+-\d+-\d+", cornell["stats"]["vs. Conf."])), True)
# NPI is THIS season's ranking, so match it against this season's teams. The
# 2025-26 rows above stopped fitting in Oct 2026: Mercyhurst is in them and not
# in the new NPI, which lists Maryville instead -- 62 of 63, and no name bug.
now = chockey.standings(datetime.date.today())
check("every team playing this season matched an NPI rank",
      all(r.get("npi") for r in now), True)
mich = next((r for r in now if r["team"] == "Michigan Wolverines"), None)
mstate = next((r for r in now if "Michigan State" in r["team"]), None)
mtech = next((r for r in now if "Michigan Tech" in r["team"]), None)
# The ranks themselves move every week; that Michigan has one does not.
check("Michigan has an NPI rank", bool(mich and mich["npi"]), True)
# The trap: a substring match would give Michigan State and Michigan Tech
# Michigan's rank.
check("Michigan State and Michigan Tech have their own ranks",
      len({mich and mich["npi"], mstate and mstate["npi"],
           mtech and mtech["npi"]} - {None}), 3)
# Oct 2026: the mirror's unnamed rankings path started serving the USCHO poll,
# whose rank column would otherwise have been read as NPI for twenty teams.
check("a USCHO poll payload is not read as NPI",
      chockey._parse_npi({"title": "USCHO.com", "data": [
          {"RANK": "1", "TEAM (1ST VOTES)": "Denver (33)"}]}), {})
check("an NPI payload is read",
      chockey._parse_npi({"title": "NPI", "data": [
          {"Rank": "2", "School": "Michigan St."}]}), {"michigan state": 2})

print("\nodds sources  [LIVE]")
nfl = odds.for_league("nfl")
nba = odds.for_league("nba")
nhl_rows = fetch.rows("hockey/nhl", level=2)
nhl = odds.for_league("nhl", nhl_rows)
check("NFL odds available", len(nfl) >= 30, True)
check("NBA odds available", len(nba) >= 30, True)
# Hockey-Reference serves last season's final table until every team has
# played ~10 games, so in October "no odds" is the right answer. What must
# never happen is odds coming back from a table whose points disagree with
# ESPN's -- that recorded last season's playoff teams at 100% in Oct 2026.
# The three offline checks below hold that rule; this one only asks that a
# current table, when there is one, covers the league.
check("NHL odds: a full current table, or none (Hockey-Reference)",
      len(nhl) == 0 or len(nhl) >= 16, True)
_espn = [{"team": "Detroit Red Wings", "stats": {"points": "14"}},
         {"team": "Boston Bruins", "stats": {"points": "12"}},
         {"team": "Utah Mammoth", "stats": {"points": "9"}},
         {"team": "St. Louis Blues", "stats": {"points": "7"}}]
check("last season's final table is rejected",
      odds._current({"detroit red wings": 92, "boston bruins": 100,
                     "utah mammoth": 92, "st. louis blues": 86}, [0] * 4, _espn),
      False)
check("this season's table is accepted, a night behind",
      odds._current({"detroit red wings": 12, "boston bruins": 12,
                     "utah mammoth": 9, "st. louis blues": 7}, [140] * 4, _espn),
      True)
check("with no standings, all-zero points remaining is rejected",
      odds._current({}, [0] * 32, None), False)
check("lookup matches a full name against a short label",
      odds.lookup({"tigers": 3.2}, "Detroit Tigers"), 3.2)
check("lookup matches the other direction",
      odds.lookup({"detroit lions": 68.0}, "Lions"), 68.0)
check("lookup returns nothing for an unknown team",
      odds.lookup({"tigers": 3.2}, "Arsenal"), None)

print("\ntab order")
import leagues
check("tabs are in the order he asked for",
      [t["label"] for t in leagues.TABS],
      ["CFB", "CBB", "HKY", "EPL", "NFL", "MLB", "NBA", "NHL", "MLS"])
check("college splits by sport, both schools on each tab",
      [g["label"] for g in leagues.TABS[0]["groups"]], ["Big Ten", "Ivy League"])
check("HKY is COLLEGE hockey, and derived",
      all(g.get("derived") for g in leagues.TABS[2]["groups"]), True)
check("Europe sits on the EPL tab",
      [g["key"] for g in leagues.TABS[3]["groups"]],
      ["epl", "ucl", "uel", "uecl"])

print("\nper-team columns  [LIVE]")
for key, label in (("cfb", "CFP"), ("cbb", "Seed"), ("hky", "NPI")):
    tab = next(t for t in leagues.TABS if t["key"] == key)
    built = build.table(tab["groups"][0], datetime.date.today())
    check("%s carries a %s column" % (key.upper(), label),
          built["column"]["label"], label)
# CFB and HKY publish their number all year. College basketball's does NOT:
# ESPN drops projectedtournamentseed from the BPI out of season (checked
# 2026-10-29, when the payload had bpirank and nothing seed-shaped), so an
# empty Seed column in October is right, and asserting otherwise only rots.
for key in ("cfb", "hky"):
    tab = next(t for t in leagues.TABS if t["key"] == key)
    built = build.table(tab["groups"][0], datetime.date.today())
    check("%s column has values" % key.upper(),
          sum(1 for r in built["rows"] if r["extra"] is not None) > 0, True)
# The plumbing itself is checked against a payload of our own, so it holds
# whatever ESPN is publishing today.
_real_pi = fetch.power_index
try:
    fetch.power_index = lambda *a, **k: {
        "Michigan Wolverines": {"projectedtournamentseed": 3}}
    cbb_group = next(t for t in leagues.TABS if t["key"] == "cbb")["groups"][0]
    spec, extra = build._extra_column(cbb_group, [])
    check("the Seed column reads ESPN's field when it is there",
          extra.get("Michigan Wolverines"), 3)
finally:
    fetch.power_index = _real_pi
# The BPI ranks only 50 teams nationally, so most of a conference is
# legitimately blank -- that must not be mistaken for a failure.
cbb = build.table(next(t for t in leagues.TABS if t["key"] == "cbb")["groups"][0],
                  datetime.date.today())
check("a team outside the BPI top 50 is blank, not zero",
      any(r["extra"] is None for r in cbb["rows"]), True)

print("\nodds beside my team's name")
mlbg = next(t for t in leagues.TABS if t["key"] == "mlb")["groups"][0]
tc = build.tracker(mlbg, datetime.date.today(), record=False)[0]
noted = [(sec["kind"], r["team"]) for sec in tc["sections"]
         for r in sec["rows"] if r.get("odds_note") is not None]
check("the figure appears exactly once", len(noted), 1)
check("the Tigers are not leading, so it sits in the wild-card race",
      noted and noted[0][0], "wildcard")
check("it is my team that carries it", noted and noted[0][1], "Detroit Tigers")
# ESPN writes a near certainty as ">99.9%", which does not parse as a number
# and silently blanked the strongest teams.
nfl = next(t for t in leagues.TABS if t["key"] == "nfl")["groups"][0]
lions = build.tracker(nfl, datetime.date.today(), record=False)[0]
lead_noted = [sec["kind"] for sec in lions["sections"]
              for r in sec["rows"] if r.get("odds_note") is not None]
# Assert the RULE, not today's standings: this test hard-coded "the Lions lead
# the NFC North", which stopped being true the moment they lost a game.
check("the note follows whether the team leads its division",
      lead_noted,
      ["division"] if lions["leads_division"] else ["wildcard"])
check("no tracker table has an odds column any more",
      all(sec.get("column") is None for sec in tc["sections"]), True)
check("the wild-card label is capitalised",
      tc["sections"][1]["label"], "Wild Card Race")
# The Cavaliers share the Pistons' conference table, so their card is never
# drawn -- their odds have to be moved onto the table that is.
nbag = next(t for t in leagues.TABS if t["key"] == "nba")["groups"][0]
nba_cards = build.tracker(nbag, datetime.date.today(), record=False)
drawn = next(c for c in nba_cards if c["show_table"])
teams_noted = {r["team"] for sec in drawn["sections"] for r in sec["rows"]
               if r.get("odds_note") is not None}
check("both tracked NBA teams show odds on the one table",
      teams_noted, {"Detroit Pistons", "Cleveland Cavaliers"})

print("\nindex column")
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("sitebuild", "site.py")
sitebuild = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(sitebuild)
idx_rows = [{"gb": 0.0}, {"gb": 4.0}, {"gb": 4.0}, {"gb": 4.0}, {"gb": 5.0}]
check("ties share a position and leave the rest blank",
      sitebuild.index_cells(idx_rows), ["1", "2", "", "", "5"])
check("soccer blanks clubs level on points too",
      sitebuild.index_cells([{"gb": 0.0}, {"gb": 0.0}, {"gb": 1.0}]),
      ["1", "", "3"])
check("a missing gap does not crash the index",
      sitebuild.index_cells([{"gb": None}, {"gb": None}]), ["1", ""])
check("a points sport prints no unit in the cell",
      sitebuild.record_of({"points": 113, "record": "53-22-7"}, leagues.POINTS),
      "113")

print("\ngap formatting")
# Games behind always carries one decimal so the column lines up; points
# behind stays whole, because hockey deals in whole points.
check("a whole number of games gains a decimal",
      sitebuild.fmt(7.0, leagues.GAMES), "7.0")
check("a half game keeps its decimal", sitebuild.fmt(2.5, leagues.GAMES), "2.5")
check("points behind stays whole", sitebuild.fmt(13.0, leagues.POINTS), "13")
check("ahead of the cut line reads with a plus and a decimal",
      "+9.0" in sitebuild.behind(-9.0, leagues.GAMES), True)
check("level still reads as a dash",
      "-" in sitebuild.behind(0.0, leagues.GAMES), True)

print("\nteam names")
check("a trailing FC is dropped", sitebuild.club_name("Atlanta United FC"),
      "Atlanta United")
# Only FC and AFC come off. CF and SC stay, so these keep theirs.
check("a trailing CF stays", sitebuild.club_name("Inter Miami CF"),
      "Inter Miami CF")
check("a trailing SC stays", sitebuild.club_name("Nashville SC"),
      "Nashville SC")
check("AFC Bournemouth is just Bournemouth",
      sitebuild.club_name("AFC Bournemouth"), "Bournemouth")
# A LEADING FC is part of the name, unlike a trailing one.
check("FC Dallas keeps its FC", sitebuild.club_name("FC Dallas"), "FC Dallas")
# Stripping must never leave a bare city name.
check("Charlotte FC keeps its FC", sitebuild.club_name("Charlotte FC"),
      "Charlotte FC")
check("Toronto FC keeps its FC", sitebuild.club_name("Toronto FC"),
      "Toronto FC")
check("three words can afford to lose the FC",
      sitebuild.club_name("San Diego FC"), "San Diego")
# Two clubs the suffix rule cannot get right, named explicitly.
check("Orlando loses its SC by name",
      sitebuild.club_name("Orlando City SC"), "Orlando City")
check("but Nashville keeps its SC, or it is a bare city",
      sitebuild.club_name("Nashville SC"), "Nashville SC")
check("the Red Bulls are not filed by sponsor",
      sitebuild.club_name("Red Bull New York"), "New York Red Bulls")
check("accents are stripped", sitebuild.plain_text("Montréal"), "Montreal")
check("college splits into school and nickname",
      sitebuild.college_parts({"team": "Michigan Wolverines",
                               "location": "Michigan"}),
      ("Michigan", " Wolverines"))
check("a team whose name is just the school has no nickname",
      sitebuild.college_parts({"team": "Michigan", "location": "Michigan"}),
      ("Michigan", ""))

print("\ncolumn counts")
# The Ivy tables have no metric of their own -- FCS has no FPI odds and the
# BPI ranks only 50 teams -- so they came out a column narrower than the Big
# Ten table above them, and the numbers shifted halfway down the page.
_data = build.build_all(include_offseason=True)
for _tab in _data["tabs"]:
    if len(_tab["tables"]) > 1:
        check("%s tables all carry the same columns" % _tab["label"],
              len({bool(t.get("column")) for t in _tab["tables"]}), 1)

print("\ncrest variants")
import json as _json
try:
    with open("logo-overrides.json", encoding="utf-8") as fh:
        overrides = _json.load(fh)
except OSError:
    overrides = {}
check("the measured override list exists", len(overrides) > 0, True)
# ESPN's -dark crest is a flat white silhouette for these, so they keep the
# default variant. Regenerate with `python logos.py --write`.
check("the Tigers keep their default crest",
      "/500-dark/" in overrides.get("Detroit Tigers", "/500-dark/"), False)
check("a team whose dark crest has colour is not overridden",
      "Cleveland Guardians" in overrides, False)
check("crest() honours an override",
      "/500-dark/" in sitebuild.crest({"team": "Detroit Tigers",
                                       "logo": "https://x/500/det.png"}), False)
check("crest() uses the dark variant otherwise",
      "/500-dark/" in sitebuild.crest({"team": "Nobody",
                                       "logo": "https://x/500/nob.png"}), True)

print("\nend to end  [LIVE]")
data = build.build_all(include_offseason=False)
live = sorted(t["label"] for t in data["tabs"] if t["live"])
expected = sorted({tab["label"] for tab in leagues.TABS
                   for g in tab["groups"]
                   if season.is_live(g["path"], datetime.date.today())})
check("the live tabs are exactly those with games on", live, expected)
check("at least one tab is live", bool(live), True)
shown = [t for t in data["tabs"] if t["cards"] or t["tables"]]
check("out-of-season tabs carry no content",
      all(not t["cards"] and not t["tables"]
          for t in data["tabs"] if not t["live"]), True)
mlb = next(t for t in data["tabs"] if t["key"] == "mlb")
# Baseball has no card out of season, so there is nothing to read then.
if not mlb["cards"]:
    check("MLB has no card only when it is out of season", mlb["live"], False)
else:
    card = mlb["cards"][0]
    check("MLB card is the Tigers", card["team"], "Detroit Tigers")
    check("MLB card has odds", card["odds"] is not None, True)
    check("MLB card knows its cut-line gap", card["cut"] is not None, True)

    print("\nsections")
    kinds = [s["kind"] for s in card["sections"]]
    check("MLB shows division then wild card", kinds, ["division", "wildcard"])
    div = card["sections"][0]
    wc = card["sections"][1]
    check("division holds only the division", len(div["rows"]), 5)
    check("division has no cut line", div["cut"], None)
    check("wild card is cut after three", wc["cut"], 3)
    # A division leader holds an automatic berth and is not chasing a wild card,
    # so it must not appear in the wild-card field.
    leaders = {r["team"] for r in div["rows"]}
    top = div["rows"][0]["team"]
    check("the division leader is absent from the wild-card race",
          top in {r["team"] for r in wc["rows"]}, False)
    check("the wild-card field is smaller than the league",
          len(wc["rows"]) < 15, True)
    # The wild-card column is measured from the LAST spot, so the team holding it
    # reads zero and everyone above it is negative.
    check("the team on the cut line is the reference",
          abs(wc["rows"][wc["cut"] - 1]["gb"] or 0) < 0.01, True)
    check("teams above the line are ahead of it", wc["rows"][0]["gb"] < 0, True)
    check("teams below the line are behind it", wc["rows"][wc["cut"]]["gb"] > 0, True)
nba = next(t for t in leagues.TABS if t["key"] == "nba")
check("NBA is configured for one conference table",
      nba["groups"][0]["sections"], ["conference"])


print("\ncollege tiebreaks (offline)")
# His order for a tie on conference record: poll rank, then the metric
# column, then the non-conference record.
_rows = [
    {"team": "C", "conf_record": "5-1", "record": "8-2", "poll": None, "extra": 40.0},
    {"team": "B", "conf_record": "5-1", "record": "8-2", "poll": 9, "extra": 10.0},
    {"team": "A", "conf_record": "5-1", "record": "10-1", "poll": None, "extra": 60.0},
    {"team": "D", "conf_record": "5-1", "record": "10-1", "poll": None, "extra": 40.0},
    {"team": "E", "conf_record": "6-0", "record": "6-4", "poll": None, "extra": None},
]
check("conference record first, then rank, odds, non-conference record",
      [r["team"] for r in sorted(_rows, key=lambda r: build._college_key(r, "high"))],
      ["E", "B", "A", "D", "C"])
check("a projected seed breaks ties the other way (lower is better)",
      [r["team"] for r in sorted(_rows[:3], key=lambda r: build._college_key(r, "low"))],
      ["B", "C", "A"])

print("\nhistorical rankings (offline)")
import rankings
import rankings_proof

# Faults and all, the port must reproduce every cell the sheet displayed.
for name, bad, report in rankings_proof.checks():
    check("rankings: %s matches the sheet" % name, bad, 0,
          "; ".join(report[:3]))

# The corrections, each against the rule it restores.
rankings.SHEET_COMPAT = False
check("a number typed as text counts as that number",
      rankings.Tab("CFB_SP+").cell(2, 8), 111.0)
check("CBB_seed's '2045-25' header reads as 2024-25",
      "2024-25" in rankings.Tab("CBB_seed").seasons(), True)
check("MLB and NHL weigh division at a quarter, like everyone else",
      (rankings.PRO["MLB"]["div_weight"], rankings.PRO["NHL"]["div_weight"]),
      (0.25, 0.25))
cbb_nat = [r[1] for r in rankings.cbb()["sections"][2]["rows"]]
check("a repeated row is ranked once", len(cbb_nat), len(set(cbb_nat)))
mls_ = rankings.mls()
check("every MLS club appears in one conference table",
      sum(len(s["rows"]) for s in mls_["sections"][:2]), 30)
eng = rankings.epl()["sections"][0]["rows"]
check("the Premier League table is twenty clubs", len(eng), 20)
check("a Premier League season reads as a word or a place",
      all(isinstance(w, str) for r in eng for w in r[7:]), True)
# Filled seasons: laid in front of the sheet's, and never seen by the proof.
_tmp = tempfile.mkdtemp()
_old_seasons = rankings.SEASONS
try:
    rankings.SEASONS = _tmp
    with open(os.path.join(_tmp, "NFL_div.csv"), "w", encoding="utf-8") as fh:
        fh.write("season,name,value\n2030-31,Dallas,1\n2030-31,DETROIT,2\n")
    t = rankings.Tab("NFL_div")
    check("a filled season comes first", t.seasons()[0], "2030-31")
    check("its values land on the right rows (case-blind)",
          (rankings._cell_by(t, "Dallas", "2030-31"),
           rankings._cell_by(t, "Detroit", "2030-31")), (1.0, 2.0))
    check("the sheet's own seasons follow it", t.seasons()[1], "2025-26")
    rankings.SHEET_COMPAT = True
    check("compat mode ignores filled seasons",
          rankings.Tab("NFL_div").seasons()[0], "2025-26")
    rankings.SHEET_COMPAT = False
finally:
    rankings.SEASONS = _old_seasons
    shutil.rmtree(_tmp, ignore_errors=True)

import fill
check("his names map to ESPN's (NY Giants, LA Clippers, Oakland)",
      sorted(fill.matcher(["NY Giants", "LA Clippers", "Oakland"], [
          {"id": "1", "location": "New York", "displayDisplay": "", "displayName": "New York Giants"},
          {"id": "2", "location": "New York", "displayName": "New York Jets"},
          {"id": "3", "location": "LA", "displayName": "LA Clippers"},
          {"id": "4", "location": "Athletics", "displayName": "Athletics"}]).items()),
      [("1", "NY Giants"), ("3", "LA Clippers"), ("4", "Oakland")])

check("HKY_PW's missing 2020-21 is the average of the next three",
      round(rankings.Tab("HKY_PW").cell(21, 12), 4), round((3 + 11 + 3) / 3, 4))


print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
if FAIL:
    print("failed: %s" % ", ".join(FAIL))
sys.exit(1 if FAIL else 0)
