# AI Closed-Hours Leak Watcher

The cafe was closed for seven hours. The meter never stopped.

An n8n workflow that reads each premises' hourly water-meter readings for
the closed window (23:00–06:00, 7 readings), compares the night against
that premises' own normal closed-hours baseline, and flags a leak
signature before the bill arrives.

- Schedule Trigger nightly 06:15 + Webhook POST `/leak-check`
  (`{night_date, water_rate_per_gal, premises: [{name, baseline_gal, hourly_gal: [7 readings, null = missing]}]}`)
- Deterministic Code decides: LEAK_LIKELY needs excess >= 50 gal AND
  flow above 5 gal/hr for >= 4 consecutive closed hours; WATCH = excess
  >= 20 gal or >= 3 consecutive flowing hours; NORMAL otherwise;
  > 2 missing readings = INSUFFICIENT_DATA, never guessed, excluded
  from totals.
- AI Agent + Groq (`openai/gpt-oss-120b`) writes owner briefs only for
  LEAK_LIKELY + WATCH. It never changes a number and never diagnoses
  where a leak is. Nothing is shut off, nobody is messaged.
- Output: ranked leak report + gallons/cost at stake over 30 nights.
  No Gmail/Sheets nodes.

Demo night: Cafe excess 178 gal LEAK_LIKELY, Gym 50 LEAK_LIKELY,
Laundromat 20 WATCH (short spike), Salon 0 NORMAL, Bakery
INSUFFICIENT_DATA (3/7 missing). At stake 228 gal/night — 6,840 gal /
$82.08 per 30 nights at the demo rate $0.012/gal.

Files: `build-leak.py` (builds `leak.json`), `leak.json` (workflow,
id `ClosedLeakW13`, 16 nodes), `leak-TESTS.md` (5/5 live tests),
`tests/` payloads + responses, `run-leak-tests.sh`, `post-text-leak.txt`.
