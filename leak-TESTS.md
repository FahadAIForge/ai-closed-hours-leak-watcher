# AI Closed-Hours Leak Watcher — live tests

Workflow `ClosedLeakW13`, active, 16 nodes (incl. sticky + Groq model),
webhook POST `/leak-check` (tested on localhost
`http://localhost:5678/webhook/leak-check`; public tunnel
`https://chuck-jumbo-compress.ngrok-free.dev/` HTTP 200 at build time).
Built early 2026-12-13 morning per standing order; NOT published to
LinkedIn/GitHub — tonight's 21:00 PST run does that.
DB backup before import: `~/workspace/n8n-stack/database.sqlite.bak-2026-12-13-leak-watcher`.
Stack was down at start (tunnel 502, local 000); repair already running,
tunnel + local both HTTP 200 by 07:58 PST.

## Status: 5/5 PASS live (incl. AI briefs), screenshot PENDING

Screenshot not taken in this session (no live-browser access in the
build subagent) — tonight's run must take the single wide white/light
editor shot, tight-cropped 2922x1080, saved as
`~/workspace/linkedin/staged/2026-12-13-closed-hours-leak-watcher/leak-wide-1080.jpg`,
and eye-check it before publishing. Do not publish without it.

## Results (2026-12-13, PST)

| Test | Time | HTTP | Result |
|---|---|---|---|
| T5 all-normal (run first, no AI) | 08:02:23, 0.4s | 200 | PASS: Cafe total 8 excess 0 NORMAL, Salon 5/0 NORMAL, Gym 10/0 NORMAL; counts 0/0/3/0; at stake 0 gal/night. No AI branch. |
| T1 full batch | 08:02:25, 7.9s | 200 | PASS exact vs preview: Cafe 186 total, baseline 8, excess 178, run 7, LEAK_LIKELY rank 1; Gym 60/10/50 run 7 LEAK_LIKELY rank 2; Laundromat 27/7/20 run 2 WATCH rank 3; Salon 5/6/0 NORMAL rank 4; Bakery 3/7 missing INSUFFICIENT_DATA unranked, excluded. Counts 2/1/1/1. At stake 228 gal/night, 6,840 gal / $82.08 per 30 nights. AI briefs for Cafe/Gym/Laundromat, numbers correct, no source diagnosis. |
| T2 single spike | 08:03:40, 1.8s | 200 | PASS: Cafe hourly [90,2,1,1,0,1,1] total 96, excess 88, run 1 → WATCH, not LEAK_LIKELY (continuity test stops the false alarm); Salon NORMAL; at stake 0. AI brief correct ($1.06). |
| T3 missing data | 08:04:57, 1.6s | 200 | PASS: Bakery 3/7 missing → INSUFFICIENT_DATA, excluded despite partial 114 gal; Deli 2 missing, total 43, excess 33, run 4 → WATCH (judged, ≤2 missing); Salon NORMAL; at stake 0. Note: Deli AI brief phrased excess as "33 gallons of flow" (total was 43) — number is the excess, wording loose; deterministic fields exact, brief not quoted in post. |
| T4 threshold boundary | 08:06:14, 3.5s | 200 | PASS: Boundary Cafe excess exactly 50, run 4 → LEAK_LIKELY; Just-Under Gym excess 49, run 7 → WATCH. At stake 50 gal/night, 1,500 gal / $18.00 per 30 nights. AI briefs correct. |

Expected values recomputed in Python before the live run; all matched.
Rules: LEAK_LIKELY excess >= 50 AND >= 4 consecutive hours > 5 gal/hr;
WATCH excess >= 20 OR >= 3 consecutive flowing hours; > 2 missing =
INSUFFICIENT_DATA excluded from totals. Rate $0.012/gal (demo input).
Cafe excess cost $2.14/night, Laundromat $0.24/night, Gym $0.60/night.

Post text staged verbatim from PREVIEW draft (live numbers matched, no
adjustment): `post-text-leak.txt` in the staged folder and here.
