# Standings — what the data actually supports

Exploratory. Nothing here is wired to `sports-daily`; the two folders are
deliberately separate until we decide whether to bundle them. This file records
what ESPN does and does not publish, measured on **2026-08-25**, so it does not
have to be rediscovered.

```
python model.py    -> a one-line summary per tracked team, for sanity checks
```

## The availability matrix

| Sport | Division table | Playoff cut line | Playoff odds |
|---|---|---|---|
| MLB | yes, division of 5 | yes, 6 seeds | **yes — in the standings payload itself** |
| NFL | yes, division of 4 | yes, 7 seeds | yes, ESPN FPI |
| NBA | yes, division of 5 | yes, 10 seeds incl. play-in | yes, ESPN BPI |
| NHL | yes, division of 8 | yes, 8 seeds, **points** | yes, **Hockey-Reference** |
| College football | conference table only | no | yes, ESPN FPI = CFP odds |
| College basketball | conference table only | no | no probability; **projected seed** |
| College hockey | **derived from games** | no | no probability; **NPI** |
| Premier League | yes, one table of 20 | the line is a choice | no |
| MLS | yes, conference of 15 | yes, top 9 | no |

## Traps

- **The build stamp must not block a manual run.** `_last_build.txt` exists so
  the three scheduled slots do not build the same day three times. It was
  gating every event, so a change pushed after the morning build redeployed
  the *old* page and the run still went green -- which is how a fix appeared
  to ship without reaching the site. Only `schedule` consults the stamp now.
- **A page that is left open never refetches.** An installed app resumed from
  the home screen shows its last render for as long as the phone keeps it
  alive, and a desktop tab restored from the back/forward cache does the same.
  The page carries the day it was built for and reloads on `visibilitychange`
  or `pageshow` when the date has moved on or it has been hidden half an hour.
  Both hooks are needed: a bfcache restore fires no `visibilitychange`.
- **Scheduled runs can stop with no error at all.** On 2026-08-27 no run of
  any kind was created here, in sports-daily or in dynasty -- workflows still
  `active`, Actions enabled, crons untouched, and `workflow_dispatch` working.
  Check `gh run list` against `git rev-parse HEAD` rather than trusting the
  last green run.
- **This repo's default branch is `master`**, not `main`. `gh workflow run
  --ref main` fails with "No ref found".

**MLB is far richer than the other sports.** Its standings entries carry
`playoffPercent`, `wildCardPercent`, `magicNumberDivision` and
`magicNumberWildcard` directly — no FanGraphs call needed for a standings page.
Nothing else has any of these.

**College football publishes no `losses` stat.** The entry has `wins` and an
`overall` string ("8-3") and nothing else, so `stats.get("losses")` reads None
and every games-behind calculation silently collapses to nothing. Parse
`overall`.

**A college conference table is ordered by CONFERENCE record, not overall.**
Sorting or computing games-behind from the overall record puts Purdue (30-9,
13-7 in conference) below Wisconsin (24-11, 14-6) with a *smaller* number — the
column contradicts the order it sits in. Both must use the same basis.

**College payloads repeat every stat name once per split** — overall, Home,
Away, vs Division, vs Conf., vs AP Top 25. A plain dict comprehension keeps the
LAST occurrence, which is a split, not the overall figure. Take the first.

**College hockey standings are empty everywhere in ESPN** -- site API and core
API both return zero entries for every conference. They are now DERIVED in
`chockey.py` from completed game results, validated against the finished
2025-26 season: Cornell 14-6-2 in the ECAC, and every Big Ten team on exactly
the 24 games a seven-team league plays. (The first validation recorded
Michigan at 15-6-2; that was one game SHORT, and the rebuild below found it.)
Two traps in doing so: the college hockey scoreboard carries **no
conferenceId at all**, so membership has to come from the core API's group
listing; and **ESPN calls the ECAC "East Coast Athletic Conference"**, so a
name filter on "ECAC" silently matches nothing.

Conference POINTS are deliberately not derived -- the leagues weight overtime
results differently and change the rules between seasons, so a points column
would be invented rather than computed.

Sources ruled out for college hockey, all checked 2026-08-25: NCAA's data host
404s on every standings path tried; USCHO renders client side; College Hockey
News has no machine-readable standings page. The NCAA's **NPI** ranking (which
now decides tournament selection) IS reachable through a community proxy at
`ncaa-api.henrygd.me` -- Cornell showed there at #11, 22-10-1. It is a
third-party mirror, not a first-party feed; Kyle approved it on 2026-08-25 and
it is the HKY rank column.

**Name the poll on that mirror: `/rankings/icehockey-men/d1/npi`.** The bare
`/rankings/icehockey-men/d1` served NPI in August and the USCHO.com media poll
by October 2026 -- title "USCHO.com", columns RANK / "TEAM (1ST VOTES)" /
RECORD / POINTS / PREVIOUS, twenty teams. Nothing errored; the code read
"Rank" and "School", found neither, and every hockey team silently lost its
rank (selftest: 0 of 63 matched). `chockey._parse_npi()` now refuses any
payload whose `title` is not "NPI", so a swap like that empties the column
rather than passing a poll off as NPI. The named path lists all 63 D1 teams
(e.g. "Through Games Oct. 18 2026"). The mirror's other `/d1/<name>` guesses
(`uscho`, `ncaa-mens-ice-hockey-npi`) 404.

**The NPI is this season's field, so test it against this season's teams.**
2026-27 has Maryville and no Mercyhurst; checking the new NPI against the
2025-26 rows gave 62 of 63 with nothing wrong with the name matching.

**ESPN's `playoffSeed` is not a table position.** MLB seeds 1-3 are division
winners, so a 66-66 division leader is seed 3 while a 72-59 wild card is seed 5.
The NFL does the same with seeds 1-4. Ordering a ladder by seed is correct for
the *bracket* but does not answer "who is ahead of me".

**`playoffSeed` still beats sorting by points in the NHL,** because it encodes
the regulation-wins tiebreaker. Prefer the seed where a sport has one; fall
back to points or win percentage only where it is absent (college).

**The top-level `season` block does not describe the standings you got.** MLB
returned in-progress 2026 records under a `season.year` of 2027. Do not read
the season from there.

**An out-of-season league returns something misleading, not nothing.** Today
the NBA and NHL return last season's *final* table complete with clinch flags,
while college football returns an all-zero table for a season that has not
started. Neither is worth showing, and they fail differently, so an
"is this league in season" test cannot be built on emptiness alone.

**The NHL `overall` string is `"41-31-10, 92 PTS"`** and its last-ten is
`"7-2-1, 0 PTS"` — the points half of the last-ten figure is always 0. Split on
the comma.

**The power index category is named differently per sport.** The NFL and NBA
call it `projections`, college football calls it `fpi`, and college basketball
splits across `bpi`, `resume` and `tournament`. Reading only `projections`
returns nothing for both college sports, which made them look like they had no
odds at all when they always did.

**ESPN writes a near certainty as `">99.9%"`** and a long shot as `"<0.1%"`.
The comparison character has to come off before the number will parse, or the
strongest teams silently show no odds.

**NHL and MLB have no powerindex endpoint at all** — both 400. This matches
what the daily tool already found. The NHL is covered instead by
Hockey-Reference and MLB by its own standings payload, so every one of the Big
4 does have odds; the gaps are college basketball, college hockey and soccer,
and for the first two a selection metric stands in.

**Hockey-Reference serves LAST season's odds for the first weeks of a new
one.** Its playoff-probability page only switches seasons once every team has
played about ten games; until then the same address returns the previous
season's final table -- `points_remain` 0 for every team, the sixteen playoff
teams at 100%, the non-playoff teams blank, team links still pointing at
`/teams/XXX/2026.html`. Nothing on the page says it is stale. The app
recorded that table as the 2026-27 race every day from 2026-09-19 to
2026-10-18 (Detroit "absent" because it missed the 2026 playoffs); all 480
rows were deleted. Caught on 2026-10-18 by rss-feeds, which reads the same
page and checks it against the NHL's own points. `odds._current()` now
requires three quarters of the page's `points_current` to sit within two
points of ESPN's standings (two, because Hockey-Reference can lag a night
behind the morning build; the stale table misses by fifty), falling back to
"some points remain" when no standings are passed. A rejected table means no
NHL odds at all, and nothing recorded. Expect that every October.

**A local build will not byte-match the live one, and that is fine.** `cache/`
holds ESPN responses for up to three hours, so a local `site.py` can render
older standings than the workflow just fetched -- on 2026-08-26 the live page
had the Tigers at 62-70 while the local copy still said 61-70. Compare the CSS
and the structure, not the bytes, before concluding something is broken.

**Tests that assert today's standings rot.** Three failed on 2026-09-01 purely
because the calendar moved: the NFL left preseason, a college hockey record
grew as more months were cached, and the set of in-season tabs changed. Assert
the RULE, not the day: check preseason exclusion against a synthetic payload,
check a record's shape rather than its value, and derive the expected live tabs
from `season.is_live` rather than listing them. Two more went the same way on
2026-10-18: "NBA is out of season" (the opener came within ten days) and
"Michigan is NPI 1". Season detection is now checked on fixed past dates
(MLB in mid-July, the NBA in late August), and NPI by Michigan, Michigan State
and Michigan Tech each having a DIFFERENT rank, not by what the ranks are.

## Carried over from sports-daily

Same ESPN quirks apply and are already handled here: do not set a browser-style
User-Agent (403), use the `/500-dark/` logo variant on a dark background with an
`onerror` fallback, and override ESPN's team colours for the Tigers (navy) and
Michigan (blue).

## ESPN stopped accepting date ranges, September 2026

Every `scoreboard?dates=YYYYMMDD-YYYYMMDD` call now answers

```
400 {"code":400,"message":"Failed to get events endpoint."}
```

-- any league, any length (a single week fails), while a single day and no
date at all still work. Found 2026-09-18 while fixing the same thing in
k-money, where it had silently emptied a whole team out of a tab.

**Here the builds stayed green and the page stayed right** -- by luck in one
case -- which is why nobody noticed. Three things were in different states:

**`season.is_live()` survived by accident.** It already fell back to sampling
single days when the range failed -- written originally because college
basketball 404s on wide ranges. But it sampled only today, +/-3 and +/-7, and
from a Friday that skips both Thursdays: the Europa League plays Thursdays.

**`season.current_phase()` had no fallback -- broken, but LATENT.** It returned
an empty set, so every European competition would be dropped as "not in its
league phase", while the Champions League and Europa League were both
mid-phase, eighteen games each within ten days.

That did NOT change the page this season, and the first write-up (and the
commit "Survive ESPN dropping date ranges; restore the European tables") got
this wrong. Each European group is `teams: [SPURS]`, `optional: True`: its table
appears only if Tottenham is IN that competition, and in 2026-27 they are in
none -- ESPN lists zero European games for them. So the broken phase check and
the correct answer both came out as "no European table". It would have bitten
in the first season Spurs qualify, silently, which is still worth the fix; it
was not the live outage it was first called. **Check the group's own
conditions before calling a missing table a bug.**

**`chockey.py` would have broken in October.** It read the season a month at a
time with ranges; out of season, nothing called it yet.

What replaced them:

* `season._around()` fetches single days walking OUTWARD from today -- 0, -1,
  +1, -2, +2 -- EVERY day rather than a sample, and callers stop the moment they
  have an answer. An in-season league usually settles on day 0 or 1. Days are
  cached individually and shared, so `is_live()` and `current_phase()` asking
  about the same league cost nothing extra.
* `chockey.py` reads each team's own schedule (63 calls, one per D1 team) and
  keeps each game ONCE by event id, since a game between two teams appears in
  both teams' schedules.

### Three more traps the schedule endpoint brought with it

**Scores are objects, not strings.** The schedule sends
`{"value": 3.0, "displayValue": "3"}` where the scoreboard sent `"3"`. `int()` on
the dict raises, the loop catches and skips, and every record would have read
0-0-0 without a single error. `_score()` takes either shape.

**Conference tournament games are filed as REGULAR SEASON.** Cornell's 2025-26
schedule carries four ECAC playoff games at seasontype 2. Only the competition
note tells them apart -- `"ECAC - Quarterfinal"`, and, easy to miss,
`"ECAC - 1st Round"` rather than "first round". `TOURNAMENT` matches `round` for
that reason.

**Nothing marks a non-conference game between two conference members.** No
`conferenceId` on the scoreboard, no `conferenceCompetition` on the schedule. So
such a game is counted as a conference game. The old scoreboard method had the
identical blind spot. In 2025-26 it leaves six ECAC teams one game over their 22
(Yale met Dartmouth three times, once before conference play began); Cornell
played none, which is why its row verifies exactly, and the Big Ten had none.

### A tooling trap, for whoever edits this next

A patch written inline through a bash heredoc turned `r"\bround\b"` into
`r"<backspace>round<backspace>"` -- a non-raw Python string read `\b` as a
backspace character. The regex compiled, matched nothing, and the Read tool
displays the file without showing the control characters. It was caught only
because the ECAC game counts refused to move. Write patch scripts as files.

## The rankings sheet, ported (2026-09-21)

`rankings.py` replaces Kyle's rankings spreadsheet. What it took to get every
displayed cell to match, so nobody re-derives it:

**Formulas only come with the xlsx export.** CSV and gviz give values. The
xlsx (`export?format=xlsx`) has both, and openpyxl reads it -- installed
locally, NOT in the workflow; only `import_sheet.py` needs it.

**Named functions do not survive the export at all.** EPL_RESULT,
MLS_RESULT, CONCACAF_RESULT and CONCACAF_COMPETITION are Sheets named
functions; the xlsx carries the call and no definition. They were rebuilt
from what they displayed. If one ever disagrees with the sheet, ask him to
paste the definition (Data > Named functions).

**Sheets quirks the port had to copy, then undo:**

* SUM, MAX, SMALL, LARGE and COUNT skip a number stored as TEXT, but
  arithmetic coerces it. The import marks text-numbers with a leading
  apostrophe so compat mode can tell; the whole 2024 and 2023 SP+ columns
  were text.
* `""` compares GREATER than any number, and IFERROR(...,"") produces one --
  suspected in CBB's "ncaa" word, but it turned out the seed lookup there was
  positional, not by label. Check before assuming.
* One typo'd header ("2045-25") was harmless where columns matched by
  position and fatal where they matched by label (CBB_rk). Same cell, two
  behaviours.
* `IFERROR(x,)` yields a cell ISBLANK treats as blank -- NCAA_val relies on it
  to charge a school without football its basketball rank plus 100.
* VLOOKUP and COUNTIFS are case-blind; the sheet writes his teams in capitals
  (MICHIGAN, DETROIT) in some tabs and not others. Every lookup here is
  case-blind for that reason, and the capitals are how the app knows which
  rows are his.

**Input tabs are not pure input.** Four kinds of exception, all handled:
season cells that are formulas (HKY_PW fills the Ivies' missing 2020-21 with
`=AVERAGE` of the next three -- kept as text, evaluated by `Tab._formula`);
numbers typed over computed cells (HKY_FF gives Bentley a flat Prior 5 Yr of
1, CBB_seed row 185 is frozen values -- `Tab.override`); bonus rows below the
teams worth that row's column-C (or B) points per title; and NHL_div /
MLS_table giving an expansion team a prior equal to its median recent finish.

**The front tabs have layout faults the proof has to step around**, all in
`rankings_proof.py`: CFB's national list skips #21 (a gap row, but the
formula below still counts ROW-1); HKY row 21 is typed over with Alaska
Anchorage; MLS's competition column sits a row low at #33 and was never
filled below row 44; NCAA ranks nothing below the first hockey-only school.
None of these are carried into the app.

**The effect of the corrections is not small.** With SHEET_COMPAT off, Ohio
State passes Michigan in the CFB Big Ten (the SP+ text fix), the MLB and NHL
orders reshuffle (division no longer squared/x25), and the EPL gains its
European quarter.

## Filling seasons from ESPN (2026-09-21)

`fill.py` and `fill_tournaments.py` write finished seasons to
`rankings/seasons/`. Each rule below was found by re-deriving his last typed
season and diffing; all now match it exactly.

* **ESPN's past-season standings do not list a division in finishing order**
  (the 2025 AL East came back Yankees first, Blue Jays last). Sort by
  `playoffSeed`, which carries every tiebreaker.
* **His ties share a place -- except first.** Two 9-8 teams are both third;
  but a division title is won outright, so the champion is 1 and a team level
  with it is 2 (2025: Toronto 1, Yankees 2). Tied means equal win percentage,
  equal POINTS in the NHL. Big Ten baseball has no such exception: UCLA and
  Oregon were BOTH 1 in 2025, and the Outright Champion row stayed empty.
* **Playoff points are the deepest round reached**: title 30, final 15,
  semi 5, second round 3, first round 1, NBA play-in 0.5. ESPN's type code
  names the round (RD16/QTR/SEMI/FINAL) except in the NFL, where every game
  is "STD" and the note has to be read. The NBA play-in is SEASON TYPE 5, not
  3 -- asking only for the postseason misses it.
* **Tournaments are read by ESPN's season slug** ("group-stage",
  "round-of-16", "final"...), a day at a time. The College World Series is
  scored by Omaha wins: 0-2 is 3, one win 5, a bracket final lost 10.
* **The Leagues Cup's 2025 league phase earned NOTHING in his sheet**, where
  the old group stage and round of 32 earned 0.5.
* **World Cup qualifying**: reaching the final Concacaf round (the Octagonal,
  or 2026's "third-round") is 0.5 -- the "wcq" word. The 2026 tournament's new
  ROUND OF 32 has no number in his scale; it is given 3, between the group (2)
  and the round of 16 (5). He confirmed it on 2026-12-22.
* **Names**: his sheet has its own spellings -- "Ciabo", "Hamilton" for Forge
  FC, "Antigua", "USC Upstate", "Texas Christian", "Oakland" for the
  Athletics. They are aliases in the fillers, not corrections. ESPN now
  writes "LA Clippers", so "LA" expands to Los Angeles on BOTH sides.
* **A team he has no row for is added** under ESPN's place name (CWS
  newcomers, Champions Cup minnows) -- except in the Concacaf tabs, where an
  unknown team is a guest (Saudi Arabia, Qatar) or from another continent and
  is skipped.
* **Refilling after fixing an alias**: delete that tab's
  `rankings/seasons/` file first. A wrong name becomes a NEW ROW, and the
  next fill then matches the wrong row.

**The CFP ranking's ESPN type code is "cfp" (confirmed 2026-12-22).** College
football's poll is configured as `["cfp", "ap"]` -- the first that exists
wins. It was a guess until the committee's ranking came out; ESPN's rankings
payload now lists "Playoff Committee Rankings" with type `cfp`. Before the
first ranking each November the table reads the AP poll, as intended.

**The Champions box is gone (his call, 2026-12-22).** It sat at the bottom of
each History view. `rankings.py` still works out its rows (`footers`); nothing
draws them.

## ESPN's BPI drops the projected seed out of season (2026-10-29)

The CBB tab's **Seed** column comes from `projectedtournamentseed` in the
power index. In late October that field is simply absent -- the payload
carries `bpirank`, `chancewinconfortie` and the projected records, nothing
seed-shaped -- so the column is legitimately empty until the season is under
way. A selftest that asserted "the Seed column has values" therefore started
failing on its own. It now checks the plumbing against a payload of our own
and leaves the live assertion to CFB and HKY, whose numbers publish all year.

Same rule as the rest of this file: **assert what the code does with a
payload, not what ESPN happens to be serving today.**
