#!/usr/bin/env python3
"""Build the AI Closed-Hours Leak Watcher n8n workflow JSON.

Premises are shut overnight (closed window 23:00-06:00, 7 hourly meter
readings in gal/hr). If the meter still flows hour after hour while the
doors are locked, something is leaking. Schedule Trigger (nightly 06:15)
+ Webhook POST /leak-check. Deterministic Code computes closed-hours
total, excess vs the premises' own baseline (median of previous 14
nights), longest run of consecutive hours above 5 gal/hr, missing count.
LEAK_LIKELY needs BOTH excess >= 50 gal AND >= 4 consecutive flowing
hours; WATCH = excess >= 20 or >= 3 consecutive flowing hours; NORMAL
otherwise; > 2 missing readings = INSUFFICIENT_DATA, never guessed,
excluded from totals. AI Agent + Groq writes owner briefs ONLY for
LEAK_LIKELY + WATCH, never changes a number, never diagnoses the source.
No Gmail/Sheets nodes. Demo fixtures verified 2026-12-12.
"""
import json
import uuid

WORKFLOW_ID = "ClosedLeakW13"
WORKFLOW_NAME = "AI Closed-Hours Leak Watcher"
WEBHOOK_PATH = "leak-check"
GROQ_CREDENTIAL_ID = "7JX1ltl0qs1xrSEY"
WEBHOOK_ID = "c3f7a1d2-8b4e-4f6a-9d2c-5e8a7b6c4d31"


def nid():
    return str(uuid.uuid4())


VALIDATE_JS = """const body = $json.body || $json;
// Schedule Trigger runs carry no batch: fall back to the demo batch so the
// nightly run is runnable as-is. In live use this is where the real meter
// readings would be loaded instead.
const DEMO_PREMISES = [
  {name: 'Cafe', baseline_gal: 8, hourly_gal: [28, 26, 27, 25, 27, 26, 27]},
  {name: 'Salon', baseline_gal: 6, hourly_gal: [1, 0, 2, 0, 1, 0, 1]},
  {name: 'Laundromat', baseline_gal: 7, hourly_gal: [12, 10, 2, 1, 1, 0, 1]},
  {name: 'Bakery', baseline_gal: 8, hourly_gal: [30, null, 29, null, 28, null, 27]},
  {name: 'Gym', baseline_gal: 10, hourly_gal: [9, 8, 9, 8, 9, 8, 9]}
];
const night_date = (body.night_date || '2026-12-13').toString().trim();
const water_rate_per_gal = (typeof body.water_rate_per_gal === 'number' && body.water_rate_per_gal > 0) ? body.water_rate_per_gal : 0.012;
const source = Array.isArray(body.premises) ? 'webhook' : 'schedule-demo';
const premises = Array.isArray(body.premises) ? body.premises : DEMO_PREMISES;
if (!premises.length) throw new Error('Invalid batch: premises must be a non-empty array');
premises.forEach(function(p, i) {
  if (!p || !p.name || typeof p.name !== 'string') throw new Error('Invalid batch: premises #' + (i + 1) + ' needs a name');
  if (typeof p.baseline_gal !== 'number') throw new Error('Invalid batch: ' + p.name + ' needs baseline_gal as a number');
  if (!Array.isArray(p.hourly_gal) || p.hourly_gal.length !== 7) throw new Error('Invalid batch: ' + p.name + ' needs exactly 7 hourly_gal readings (23:00-06:00), null for missing');
});
return [{json: {night_date, water_rate_per_gal, source, premises}}];
"""

NORMALISE_JS = """const d = $json;
const premises = d.premises.map(function(p) {
  const hourly = p.hourly_gal.map(function(v) {
    return (typeof v === 'number' && isFinite(v) && v >= 0) ? v : null;
  });
  return {
    name: p.name.toString().trim(),
    baseline_gal: p.baseline_gal,
    hourly_gal: hourly,
    missing_readings: hourly.filter(function(v) { return v === null; }).length
  };
});
return [{json: Object.assign({}, d, {premises})}];
"""

COMPUTE_JS = """const d = $json;
function r2(n) { return Math.round(n * 100) / 100; }
// Deterministic tiers. LEAK_LIKELY: excess >= 50 gal AND >= 4 consecutive
// hours above 5 gal/hr (continuous flow while closed is the leak
// signature; one spike is probably cleaning). WATCH: excess >= 20 OR
// >= 3 consecutive flowing hours. > 2 missing readings =
// INSUFFICIENT_DATA, never judged, excluded from totals even if the
// partial readings look bad. One output item per premises for the Switch.
return d.premises.map(function(p) {
  let run = 0, longest = 0, partial = 0;
  p.hourly_gal.forEach(function(v) {
    if (v !== null) partial += v;
    run = (v !== null && v > 5) ? run + 1 : 0;
    if (run > longest) longest = run;
  });
  if (p.missing_readings > 2) {
    return {json: Object.assign({}, p, {
      closed_total_gal: null, partial_total_gal: partial,
      excess_gal: null, longest_flowing_run: longest,
      excess_cost_per_night: null, tier: 'INSUFFICIENT_DATA',
      note: p.missing_readings + ' of 7 readings missing - refused to judge, excluded from totals. Staff check the meter.',
      owner_brief: null, check_list: null
    })};
  }
  const total = partial;
  const excess = Math.max(total - p.baseline_gal, 0);
  const tier = (excess >= 50 && longest >= 4) ? 'LEAK_LIKELY'
    : ((excess >= 20 || longest >= 3) ? 'WATCH' : 'NORMAL');
  return {json: Object.assign({}, p, {
    closed_total_gal: total, partial_total_gal: partial,
    excess_gal: excess, longest_flowing_run: longest,
    excess_cost_per_night: r2(excess * d.water_rate_per_gal),
    tier: tier, note: null, owner_brief: null, check_list: null
  })};
});
"""

PARSE_BRIEF_JS = """// AI Agent output {output: '<json>'} per flagged premises - recover the
// brief and re-attach it to the computed premises (matched by name). All
// numbers and the tier always come from Compute Night Flow, never the AI.
const computed = $('Compute Night Flow').all().map(function(i) { return i.json; });
function textOf(raw) {
  if (typeof raw === 'string') return raw.trim();
  if (raw && typeof raw === 'object') return (raw.output || raw.text || raw.message || '').toString().trim();
  return '';
}
let raw = textOf($json.output);
raw = raw.replace(/```json/gi, '').replace(/```/g, '').trim();
let parsed = null;
try { parsed = JSON.parse(raw); } catch (e) {
  const m = raw.match(/\\{[\\s\\S]*\\}/);
  if (m) { try { parsed = JSON.parse(m[0]); } catch (e2) { parsed = null; } }
}
const name = parsed && parsed.name ? parsed.name.toString().trim() : null;
const base = computed.find(function(p) { return p.name === name; });
if (!base) throw new Error('Owner brief parse failed: AI output did not name a computed premises: ' + raw.slice(0, 200));
const brief = parsed.owner_brief ? parsed.owner_brief.toString().trim() : '';
const checks = parsed.check_list ? parsed.check_list.toString().trim() : '';
return {json: Object.assign({}, base, {
  owner_brief: brief || (base.name + ': ' + base.excess_gal + ' excess gallons over baseline while closed, flowing ' + base.longest_flowing_run + ' hours in a row. Tier ' + base.tier + ' - check for a leak before the next closed night.'),
  check_list: checks || 'Check toilet cisterns, taps left running, water heater and visible pipework; re-read the meter after closing.'
})};
"""

RANK_JS = """const meta = $('Validate Batch').first().json;
function r2(n) { return Math.round(n * 100) / 100; }
// Merge Briefs appends flagged (with AI briefs), NORMAL and
// INSUFFICIENT_DATA branches. Dedupe by name, rank judged premises by
// excess descending, INSUFFICIENT_DATA last (excluded from totals).
const seen = {};
const premises = [];
$input.all().forEach(function(i) {
  const p = i.json;
  if (p && p.name && !seen[p.name]) { seen[p.name] = true; premises.push(p); }
});
if (!premises.length) throw new Error('Rank failed: no premises reached the report');
premises.sort(function(a, b) {
  if (a.excess_gal === null && b.excess_gal === null) return a.name.localeCompare(b.name);
  if (a.excess_gal === null) return 1;
  if (b.excess_gal === null) return -1;
  return b.excess_gal - a.excess_gal;
});
let rank = 0;
premises.forEach(function(p) { p.rank = p.excess_gal === null ? null : ++rank; });
const leaks = premises.filter(function(p) { return p.tier === 'LEAK_LIKELY'; });
const at_stake_gal = leaks.reduce(function(s, p) { return s + p.excess_gal; }, 0);
return [{json: {
  night_date: meta.night_date,
  water_rate_per_gal: meta.water_rate_per_gal,
  source: meta.source,
  premises: premises,
  ranking: premises.map(function(p) { return p.name; }),
  counts: {
    leak_likely: leaks.length,
    watch: premises.filter(function(p) { return p.tier === 'WATCH'; }).length,
    normal: premises.filter(function(p) { return p.tier === 'NORMAL'; }).length,
    insufficient_data: premises.filter(function(p) { return p.tier === 'INSUFFICIENT_DATA'; }).length
  },
  at_stake_gal_per_night: at_stake_gal,
  at_stake_gal_30_nights: at_stake_gal * 30,
  at_stake_cost_30_nights: r2(at_stake_gal * 30 * meta.water_rate_per_gal)
}}];
"""

BUILD_REPORT_JS = """const d = $json;
const rows = d.premises.map(function(p) {
  const total = p.closed_total_gal === null ? 'not judged (' + p.missing_readings + '/7 missing)' : p.closed_total_gal + ' gal';
  const excess = p.excess_gal === null ? '-' : p.excess_gal + ' gal';
  const brief = p.owner_brief ? '<br><em>' + p.owner_brief + '</em>' : (p.note ? '<br><em>' + p.note + '</em>' : '');
  const checks = p.check_list ? '<br>Check first: ' + p.check_list : '';
  return '<tr><td>' + (p.rank === null ? '-' : p.rank) + '</td><td>' + p.name + '</td><td>' + total + '</td><td>' + p.baseline_gal + ' gal</td><td>' + excess + '</td><td>' + p.longest_flowing_run + ' hrs</td><td>' + p.tier + '</td><td>' + brief + checks + '</td></tr>';
}).join('');
const html = '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Closed-Hours Leak Report - ' + d.night_date + '</title></head><body>'
  + '<h1>Closed-Hours Leak Report</h1>'
  + '<p>Night of ' + d.night_date + ' (closed 23:00-06:00) | LEAK_LIKELY: ' + d.counts.leak_likely + ' | WATCH: ' + d.counts.watch + ' | NORMAL: ' + d.counts.normal + ' | INSUFFICIENT_DATA: ' + d.counts.insufficient_data + '</p>'
  + '<p><strong>At stake: ' + d.at_stake_gal_per_night + ' excess gallons every closed night</strong> - ' + d.at_stake_gal_30_nights + ' gallons / $' + d.at_stake_cost_30_nights.toFixed(2) + ' over 30 nights at $' + d.water_rate_per_gal + '/gal if nobody acts.</p>'
  + '<table border="1" cellpadding="6"><tr><th>Rank</th><th>Premises</th><th>Closed total</th><th>Baseline</th><th>Excess</th><th>Longest flowing run</th><th>Tier</th><th>Owner brief</th></tr>' + rows + '</table>'
  + '<p><small>Deterministic maths decides: LEAK_LIKELY needs excess &gt;= 50 gal AND flow above 5 gal/hr for &gt;= 4 consecutive closed hours; WATCH is excess &gt;= 20 gal or &gt;= 3 consecutive flowing hours; more than 2 missing readings = INSUFFICIENT_DATA, never guessed, excluded from totals. AI only writes the owner brief for LEAK_LIKELY + WATCH; it never changes a number and never diagnoses where a leak is. Nothing is shut off and nobody is messaged automatically.</small></p>'
  + '</body></html>';
return [{json: Object.assign({}, d, {report_html: html})}];
"""

LOG_JS = """const d = $json;
return [{json: {
  logged: true,
  night_date: d.night_date,
  source: d.source,
  counts: d.counts,
  at_stake_gal_per_night: d.at_stake_gal_per_night,
  at_stake_cost_30_nights: d.at_stake_cost_30_nights,
  top_leak: d.premises.length && d.premises[0].excess_gal !== null ? (d.premises[0].name + ' ' + d.premises[0].excess_gal + ' gal ' + d.premises[0].tier) : 'none judged',
  summary: 'Leak check ' + d.night_date + ': ' + d.counts.leak_likely + ' LEAK_LIKELY, ' + d.counts.watch + ' WATCH, ' + d.counts.normal + ' NORMAL, ' + d.counts.insufficient_data + ' INSUFFICIENT_DATA. At stake ' + d.at_stake_gal_per_night + ' gal/night.'
}}];
"""

BRIEF_PROMPT = (
    "={{ '<context>You write a short owner brief for a small premises whose water meter flowed while it was closed overnight. The tier and every number were decided by deterministic code - you did NOT decide them and must never change or restate them differently.</context>'"
    " + '<task>Return ONLY one JSON object, no markdown, no fences, no commentary, with flat keys: name, owner_brief, check_list.</task>'"
    " + '<input>Premises: ' + $json.name + ' | Tier: ' + $json.tier + ' | Closed total: ' + $json.closed_total_gal + ' gal | Baseline: ' + $json.baseline_gal + ' gal | Excess: ' + $json.excess_gal + ' gal | Longest flowing run: ' + $json.longest_flowing_run + ' consecutive hours above 5 gal/hr | Excess cost per night: $' + $json.excess_cost_per_night + '</input>'"
    " + '<rules>name must be exactly the premises name given. owner_brief: under 55 words, what happened in plain language and what to tell a plumber. check_list: one line of generic things to check first (toilet cisterns, taps, water heater, visible pipework). Never diagnose where the leak is - meter data cannot prove toilet vs pipe vs tap. Never invent a number. Never promise savings.</rules>' }}"
)

STICKY = """## AI Closed-Hours Leak Watcher (demo - 5 premises)
The cafe was closed for seven hours. The meter never stopped. Nightly (Schedule Trigger 06:15) or on a manual batch (Webhook POST /leak-check: {night_date, water_rate_per_gal, premises:[{name, baseline_gal, hourly_gal:[7 readings 23:00-06:00, null = missing]}]}), deterministic Code computes closed total, excess vs the premises' OWN baseline, longest run of hours above 5 gal/hr, missing count. LEAK_LIKELY needs BOTH excess >= 50 gal AND >= 4 consecutive flowing hours (continuous flow = leak signature; one spike is probably cleaning). WATCH: excess >= 20 or >= 3 flowing hours. >2 missing = INSUFFICIENT_DATA, never guessed, excluded from totals. AI (Groq) writes owner briefs ONLY for LEAK_LIKELY + WATCH - never changes a number, never diagnoses the source. Ranked report + gallons at stake. Nothing shut off, nobody messaged. Schedule runs use the demo batch until a real meter source is connected."""


def switch_rule(tier):
    return {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "",
                        "typeValidation": "loose", "version": 2},
            "conditions": [{
                "id": str(uuid.uuid4()),
                "leftValue": "={{ $json.tier }}",
                "rightValue": tier,
                "operator": {"type": "string", "operation": "equals"},
            }],
            "combinator": "and",
        },
        "renameOutput": True,
        "outputKey": tier,
    }


def node(name, ntype, version, x, y, params, extra=None):
    n = {"id": nid(), "name": name, "type": ntype, "typeVersion": version,
         "position": [x, y], "parameters": params}
    if extra:
        n.update(extra)
    return n


def build():
    nodes = [
        node("README Note", "n8n-nodes-base.stickyNote", 1, 0, 0,
             {"color": 4, "content": STICKY, "height": 360, "width": 640}),
        node("Nightly Schedule (06:15)", "n8n-nodes-base.scheduleTrigger", 1.2, 0, 300,
             {"rule": {"interval": [{"field": "cronExpression",
                                     "expression": "15 6 * * *"}]}},
             {"notes": "Nightly closed-hours leak check at 06:15, just after the 23:00-06:00 closed window ends. Runs the demo batch until a real meter source is connected."}),
        node("Leak Check Webhook", "n8n-nodes-base.webhook", 2, 0, 520,
             {"httpMethod": "POST", "options": {}, "path": WEBHOOK_PATH,
              "responseMode": "responseNode"},
             {"notes": "POST a premises batch here (JSON): {night_date: '2026-12-13', water_rate_per_gal: 0.012, premises: [{name: 'Cafe', baseline_gal: 8, hourly_gal: [28,26,27,25,27,26,27]}, ...]}. hourly_gal = 7 readings 23:00-06:00, null = missing.",
              "webhookId": WEBHOOK_ID}),
        node("Validate Batch", "n8n-nodes-base.code", 2, 240, 420,
             {"jsCode": VALIDATE_JS}),
        node("Normalise Readings", "n8n-nodes-base.code", 2, 480, 420,
             {"jsCode": NORMALISE_JS}),
        node("Compute Night Flow", "n8n-nodes-base.code", 2, 720, 420,
             {"jsCode": COMPUTE_JS}),
        node("Route by Tier", "n8n-nodes-base.switch", 3.2, 960, 420,
             {"mode": "rules",
              "rules": {"values": [switch_rule("LEAK_LIKELY"), switch_rule("WATCH"),
                                   switch_rule("NORMAL"), switch_rule("INSUFFICIENT_DATA")]},
              "options": {"fallbackOutput": "extra",
                          "renameFallbackOutput": True,
                          "fallbackOutputKey": "INSUFFICIENT_DATA"}}),
        node("Flagged Premises", "n8n-nodes-base.merge", 3, 1200, 180,
             {"mode": "append", "numberInputs": 2, "options": {}}),
        node("AI Owner Brief", "@n8n/n8n-nodes-langchain.agent", 3.1, 1440, 180,
             {"promptType": "define", "text": BRIEF_PROMPT,
              "options": {"systemMessage": "You write one short owner brief and check list per flagged premises. Return ONLY the JSON object - no markdown, no fences, no extra commentary."}}),
        node("Parse Owner Brief", "n8n-nodes-base.code", 2, 1680, 180,
             {"jsCode": PARSE_BRIEF_JS, "mode": "runOnceForEachItem"}),
        node("Merge Briefs", "n8n-nodes-base.merge", 3, 1920, 420,
             {"mode": "append", "numberInputs": 3, "options": {}}),
        node("Rank Premises", "n8n-nodes-base.code", 2, 2160, 420,
             {"jsCode": RANK_JS}),
        node("Build Leak Report", "n8n-nodes-base.code", 2, 2400, 420,
             {"jsCode": BUILD_REPORT_JS}),
        node("Respond — Leak Report", "n8n-nodes-base.respondToWebhook", 1.1, 2640, 420,
             {"respondWith": "text",
              "responseBody": "={{ JSON.stringify($json) }}",
              "options": {"responseHeaders": {"entries": [
                  {"name": "Content-Type", "value": "application/json; charset=utf-8"}]}}}),
        node("Log Run Summary", "n8n-nodes-base.code", 2, 2880, 420,
             {"jsCode": LOG_JS}),
        node("Groq Chat Model", "@n8n/n8n-nodes-langchain.lmChatGroq", 1, 1440, 0,
             {"model": "openai/gpt-oss-120b",
              "options": {"temperature": 0.3, "maxTokensToSample": 8000}},
             {"credentials": {"groqApi": {"id": GROQ_CREDENTIAL_ID, "name": "Groq account"}}}),
    ]

    connections = {}
    for src, dst, inp in [
        ("Nightly Schedule (06:15)", "Validate Batch", 0),
        ("Leak Check Webhook", "Validate Batch", 0),
        ("Validate Batch", "Normalise Readings", 0),
        ("Normalise Readings", "Compute Night Flow", 0),
        ("Compute Night Flow", "Route by Tier", 0),
        ("Flagged Premises", "AI Owner Brief", 0),
        ("AI Owner Brief", "Parse Owner Brief", 0),
        ("Parse Owner Brief", "Merge Briefs", 0),
        ("Merge Briefs", "Rank Premises", 0),
        ("Rank Premises", "Build Leak Report", 0),
        ("Build Leak Report", "Respond — Leak Report", 0),
        ("Respond — Leak Report", "Log Run Summary", 0),
    ]:
        connections.setdefault(src, {"main": [[]]})
        connections[src]["main"][0].append({"index": inp, "node": dst, "type": "main"})
    # Switch: LEAK_LIKELY + WATCH -> AI branch; NORMAL + INSUFFICIENT_DATA
    # bypass AI. Fallback (index 4) also INSUFFICIENT_DATA - never judged.
    connections["Route by Tier"] = {"main": [
        [{"index": 0, "node": "Flagged Premises", "type": "main"}],
        [{"index": 1, "node": "Flagged Premises", "type": "main"}],
        [{"index": 1, "node": "Merge Briefs", "type": "main"}],
        [{"index": 2, "node": "Merge Briefs", "type": "main"}],
        [{"index": 2, "node": "Merge Briefs", "type": "main"}],
    ]}
    connections["Groq Chat Model"] = {"ai_languageModel": [
        [{"index": 0, "node": "AI Owner Brief", "type": "ai_languageModel"}],
    ]}

    return {"id": WORKFLOW_ID, "active": True, "connections": connections,
            "name": WORKFLOW_NAME, "nodes": nodes, "pinData": {},
            "settings": {"executionOrder": "v1"}}


if __name__ == "__main__":
    wf = build()
    out = "/home/hatch/workspace/projects/ai-closed-hours-leak-watcher/leak.json"
    with open(out, "w") as f:
        json.dump(wf, f, indent=1, ensure_ascii=False)
    print("wrote", out, "nodes:", len(wf["nodes"]), "id:", wf["id"])
    print("webhookId:", WEBHOOK_ID)
