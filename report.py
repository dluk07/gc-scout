"""
report.py — render the analysis into a printable Markdown scouting report + a CSV of
the ratings table, plus a charted HTML report and a Pages index of all reports.
"""
import html
import datetime


def _rec(r):
    if not r:
        return "n/a"
    return f"{r.get('win')}-{r.get('loss')}-{r.get('tie')}"


def _fmt_margin(m):
    if m >= 0:
        return f"+{m:.1f}"
    return f"{m:.1f}"


# ---- colored stat spans (survive markdown -> HTML as inline HTML) -------------
def _signed(val, unit="", good_high=True, hi=0.8, lo=-0.8):
    """Color a signed runs-scale stat: green=good, red=bad, gray=neutral.
    good_high=True means a higher value is better (power, offense, defense, margin)."""
    if val >= hi:
        cls = "good" if good_high else "bad"
    elif val <= lo:
        cls = "bad" if good_high else "good"
    else:
        cls = "neu"
    return f"<span class='stat {cls}'>{_fmt_margin(val)}{unit}</span>"


def _pct(p):
    """Color a win probability: green > 55%, red < 45%, gray between."""
    cls = "good" if p >= 0.55 else ("bad" if p <= 0.45 else "neu")
    return f"<span class='stat {cls}'>{p*100:.0f}%</span>"


def _sos(val):
    """Color strength-of-schedule: amber = tough slate, blue = soft slate."""
    cls = "tough" if val >= 0.4 else ("soft" if val <= -0.4 else "neu")
    return f"<span class='stat {cls}'>{_fmt_margin(val)}</span>"


def _label_span(word):
    """Color a strong/weak prep label."""
    cls = {"very strong": "good", "strong": "good",
           "weak": "bad", "very weak": "bad"}.get(word, "neu")
    return f"<span class='stat {cls}'>{word}</span>"


def _scouting_card(s):
    rec = _rec(s["api_record"]) if s["api_record"] else f"{s['w']}-{s['l']}-{s['t']}"
    return (
        f"### {s['display']}\n"
        f"- Record: **{rec}**  (win% {s['win_pct']*100:.0f}%, last5 {s['last5']})\n"
        f"- Power rating (Massey): {_signed(s['massey'], ' runs')}  ·  Elo {s['elo']:.0f}\n"
        f"- Offense: {_signed(s['off'], ' runs')} adj  ·  {s['rs_pg']:.1f} runs scored/game\n"
        f"- Defense: {_signed(s['def'], ' runs')} adj  ·  {s['ra_pg']:.1f} runs allowed/game\n"
        f"- Strength of schedule: {_sos(s['sos'])} (avg opponent rating)\n"
        f"- Avg margin: {_signed(s['avg_margin'], ' runs')} over {s['gp']} games\n"
    )


def _common_table(common, summ):
    if not common:
        return "_No common opponents found in the collected data._\n"
    rows = ["| Common opponent | Your result(s) | Their result(s) | Edge |",
            "|---|---|---|---|"]
    # sort by how much it favors "me"
    def avg(xs):
        return sum(xs) / len(xs)
    for team, d in sorted(common.items(), key=lambda kv: avg(kv[1]["me"]) - avg(kv[1]["opp"]), reverse=True):
        me_avg, opp_avg = avg(d["me"]), avg(d["opp"])
        disp = summ.get(team, {}).get("display", team)
        edge = me_avg - opp_avg
        me_s = ", ".join(_fmt_margin(x) for x in d["me"])
        opp_s = ", ".join(_fmt_margin(x) for x in d["opp"])
        rows.append(f"| {disp} | {me_s} | {opp_s} | {_fmt_margin(edge)} |")
    return "\n".join(rows) + "\n"


def render_markdown(data, result, me_name, opp_names, title="GameChanger Scouting Report"):
    summ = result["summary"]
    me = summ.get(me_name, {})
    lines = []
    lines.append(f"# {title}")
    lines.append(f"_Generated {datetime.datetime.now():%Y-%m-%d %H:%M} · "
                 f"{len(data['games'])} games across {len(data['teams'])} teams · "
                 f"all games treated as neutral-site_\n")

    # Your team stats — top of page
    lines.append("## Your team\n")
    lines.append(_scouting_card(me))

    # Interactive matchup explorer — the primary projection tool (picker + JS in HTML render)
    lines.append("## Matchup explorer\n")
    lines.append("_Pick an opponent from the tournament field to get the projection, what to "
                 "prepare for, common opponents, and their last 5 games — computed instantly._\n")
    lines.append("[[MATCHUP_EXPLORER]]")

    # Visual charts (replaced with Chart.js canvases in the HTML render)
    lines.append("\n## Power rankings & matchup map\n")
    lines.append("[[POWER_CHART]]")
    lines.append("\n_Offense vs. defense — top-right = strong both sides; "
                 "bottom-left = beatable both sides. Your team is highlighted._\n")
    lines.append("[[OFFDEF_CHART]]")

    # SoS leaderboard among seeds — "#" renumbers on sort; opponent highlight is set
    # dynamically by the explorer dropdown (each row carries data-cn for the JS to target)
    pinned = {cn for cn, t in data["teams"].items() if t.get("pinned")}
    seeds = [(cn, s) for cn, s in summ.items() if s["is_seed"] or cn in pinned]
    seeds.sort(key=lambda kv: kv[1]["sos"], reverse=True)
    lines.append("## Strength of schedule (seed teams)\n")
    lines.append("| # | Team | SoS | Power | Offense | Defense | Record |")
    lines.append("|---|---|---|---|---|---|---|")
    for i, (cn, s) in enumerate(seeds, 1):
        you = " data-you" if cn == me_name else ""
        rank = f"<span class='rowmeta' data-cn='{cn}'{you}></span>{i}"
        team = (f"**{s['display']}** <span class='youbadge'>you</span>"
                if cn == me_name else s['display'])
        if cn in pinned:
            team += f" <small>(no GC page; {s['gp']} games)</small>"
        rec = _rec(s["api_record"]) if s["api_record"] else f"{s['w']}-{s['l']}-{s['t']}"
        lines.append(f"| {rank} | {team} | {_sos(s['sos'])} | "
                     f"{_signed(s['massey'])} | {_signed(s['off'])} | "
                     f"{_signed(s['def'])} | {rec} |")

    # Glossary
    lines.append(_glossary())

    # Caveats
    lines.append("\n## Notes & caveats\n")
    lines.append(
        "- Ratings come from a Massey least-squares model on game margins (ridge "
        "regularization, no home-field adjustment); Elo is a chronological cross-check.\n"
        "- Games GameChanger marks as **scrimmages** are excluded (if either team flagged "
        "it), so records match each team's official GameChanger record.\n"
        "- Offense/Defense ratings are a separate opponent-adjusted least-squares split, so "
        "facing weak teams inflates raw runs but not the adjusted numbers.\n"
        "- Only **seed teams** (ids you passed) have full schedules; other teams appear "
        "only via games against the seeds, so their ratings are based on partial data.\n"
        "- Youth results are noisy and team-name matching across feeds is fuzzy — treat "
        "projections as directional. Confidence reflects common-opponent count + head-to-head.\n"
        "- To deepen strength-of-schedule, add more team ids as seeds (see the unresolved "
        "opponents listed by `main.py`).\n"
    )
    return "\n".join(lines) + "\n"


def _glossary():
    return (
        "\n## Glossary\n"
        "| Term | What it means |\n"
        "|---|---|\n"
        "| **Power rating (Massey)** | Overall strength in runs vs. an average team in this pool. "
        "+3 ≈ three runs better than average. Solved by least-squares over every game margin. |\n"
        "| **Elo** | Independent strength score (starts at 1500) updated game-by-game; "
        "a cross-check on Massey. Higher = stronger; ~100 pts ≈ a meaningful gap. |\n"
        "| **Offense (adj)** | Opponent-adjusted runs scored vs. average. +1.5 means they score ~1.5 "
        "runs more than a typical team would against the *same* defenses. |\n"
        "| **Defense (adj)** | Opponent-adjusted runs *prevented* vs. average. **Positive = good defense** "
        "(they allow fewer runs than a typical team would vs. the same offenses). |\n"
        "| **runs scored/allowed per game** | Raw, unadjusted averages — easy to read but flattered or "
        "punished by schedule strength. |\n"
        "| **Strength of schedule (SoS)** | Average power rating of the opponents a team has faced. "
        "Amber = tough slate, blue = soft slate. |\n"
        "| **Projected runs / win prob** | Expected final margin and win chance for your matchup, blending "
        "the rating gap, common opponents, and any head-to-head. |\n"
        "| **Common opponents** | Teams both you and the opponent have played; comparing your margins vs. "
        "theirs controls for schedule. |\n"
        "| **Head-to-head (h2h)** | Games you've played against that opponent directly. |\n"
        "| **Confidence** | How much data backs the projection (common-opponent count + h2h + games played). |\n"
    )


def render_csv(result):
    rows = ["team,record,win_pct,avg_margin,massey,elo,off_adj,def_adj,rs_pg,ra_pg,sos,is_seed"]
    for s in sorted(result["summary"].values(), key=lambda s: s["massey"], reverse=True):
        rec = _rec(s["api_record"])
        rows.append(f"\"{s['display']}\",{rec},{s['win_pct']:.3f},{s['avg_margin']:.2f},"
                    f"{s['massey']:.2f},{s['elo']:.0f},{s['off']:.2f},{s['def']:.2f},"
                    f"{s['rs_pg']:.2f},{s['ra_pg']:.2f},{s['sos']:.2f},{s['is_seed']}")
    return "\n".join(rows) + "\n"


_CSS = """
:root { color-scheme: light; }
body { font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
       max-width: 860px; margin: 2rem auto; padding: 0 1.2rem; line-height: 1.5;
       color: #1a1a1a; background: #fff; }
h1 { border-bottom: 3px solid #ff6b00; padding-bottom: .3rem; }
h2 { margin-top: 1.8rem; border-bottom: 1px solid #ddd; padding-bottom: .2rem; }
h3 { margin-top: 1.2rem; color: #c2410c; }
em { color: #666; }
table { border-collapse: collapse; width: 100%; margin: .6rem 0 1.2rem; font-size: .93rem; }
.tbl { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.tbl table { white-space: nowrap; }
tr.thin td { opacity: .55; }
tr.thin td.bo-cell { opacity: 1; }
.bo-help { font-size: .88rem; color: #555; margin: .6rem 0 .2rem; }
.bo-reset { font-size: .82rem; padding: .2rem .55rem; margin-left: .3rem; border: 1px solid #ccc;
            border-radius: 6px; background: #fff; color: inherit; }
td.bo-cell { padding: .15rem .25rem; white-space: nowrap; }
.bo-n { width: 2rem; height: 2.3rem; text-align: center; font-size: 16px; border: 1px solid #bbb;
        border-radius: 5px; vertical-align: middle; padding: 0; margin-right: .15rem; }
.bo-arr { display: inline-flex; flex-direction: column; vertical-align: middle; gap: 1px; }
.bo-arr button { font-size: .6rem; width: 1.7rem; height: 1.12rem; padding: 0; line-height: 1;
                 border: 1px solid #ccc; border-radius: 4px; background: #f6f6f6; color: #444;
                 touch-action: manipulation; }
/* keep the hitter's name visible while scrolling the stats sideways */
table.bo td:nth-child(2), table.bo th:nth-child(2) { position: sticky; left: 0; background: #fff; z-index: 1; }
table.bo tr:nth-child(even) td:nth-child(2) { background: #fafafa; }
.mx select { max-width: 100%; }
th, td { border: 1px solid #ddd; padding: .4rem .6rem; text-align: left; }
th { background: #fff3e8; }
tr:nth-child(even) td { background: #faf7f4; }
tr.you td { background: #fff3d6; box-shadow: inset 3px 0 0 #ff6b00; font-weight: 600; }
tr.opp td { background: #e3f6f2; box-shadow: inset 3px 0 0 #0d9488; }
.youbadge { background: #ff6b00; color: #fff; font-size: .72rem; font-weight: 700;
            padding: .03rem .42rem; border-radius: 10px; vertical-align: middle; margin-left: .35rem; }
.oppbadge { background: #0d9488; color: #fff; font-size: .72rem; font-weight: 700;
            padding: .03rem .42rem; border-radius: 10px; vertical-align: middle; margin-left: .35rem; }
code { background: #f2f2f2; padding: .1rem .3rem; border-radius: 3px; }
ul { padding-left: 1.2rem; }
.team { text-decoration: underline; text-underline-offset: 3px; text-decoration-thickness: 2px; }
.stat { font-weight: 700; font-variant-numeric: tabular-nums; }
.stat.good  { color: #15803d; }   /* green  — strong / favorable */
.stat.bad   { color: #b91c1c; }   /* red    — weak / unfavorable */
.stat.neu   { color: #555; }      /* gray   — middle of the pack  */
.stat.tough { color: #c2410c; }   /* amber  — hard schedule       */
.stat.soft  { color: #0369a1; }   /* blue   — soft schedule       */
.chart-wrap { margin: 1rem 0 1.6rem; padding: .8rem 1rem; border: 1px solid #eee;
              border-radius: 8px; background: #fff; }
.chart-wrap canvas { max-width: 100%; }
.replist { list-style: none; padding-left: 0; }
.replist li { padding: .55rem .2rem; border-bottom: 1px solid #eee; display: flex;
              flex-wrap: wrap; align-items: baseline; gap: .2rem .8rem; }
.replist a { font-weight: 600; font-size: 1.05rem; text-decoration: none; color: #c2410c; }
.replist a:hover { text-decoration: underline; }
.gen { color: #888; font-size: .85rem; }
th.sortcol { cursor: pointer; user-select: none; white-space: nowrap; }
th.sortcol:hover { background: #ffe6cf; }
table.bo th.sortcol { padding-right: .5rem; }
th .arrow { font-size: .8em; color: #ff6b00; }
.mx { border: 1px solid #e3c9b0; border-radius: 8px; padding: .9rem 1.1rem;
      margin: 1rem 0 1.6rem; background: #fffaf5; }
.mx label { font-weight: 600; }
.mx select { font-size: 1rem; padding: .3rem .5rem; margin-left: .4rem; border-radius: 6px;
             border: 1px solid #ccc; background: #fff; color: inherit; }
.mx .proj { font-size: 1.08rem; margin: .8rem 0 .3rem; }
.mx .sig { color: #666; font-size: .9rem; }
.mx h3 { margin-top: 1rem; }
.mx h4 { margin: 1rem 0 .2rem; }
"""


def _short(name, n=16):
    return name if len(name) <= n else name[: n - 1] + "…"


# category colors shared by both charts
_C_ME, _C_OPP, _C_OTHER = "#ff6b00", "#0d9488", "#9ca3af"


def _chart_data(result, me_name, opp_names, pinned=()):
    """Data for the power-ranking bar + offense/defense scatter over the seed teams.
    Carries canon ids so the matchup dropdown can recolor/repartition them live."""
    summ = result["summary"]
    # seeds + pageless teams named in the teams file (e.g. Redhawks via an alias)
    seeds = [(cn, s) for cn, s in summ.items() if s["is_seed"] or cn in pinned]

    # power ranking: strongest at top
    seeds_by_power = sorted(seeds, key=lambda kv: kv[1]["massey"], reverse=True)
    power = {
        "labels": [_short(s["display"], 20) for _, s in seeds_by_power],
        "values": [round(s["massey"], 2) for _, s in seeds_by_power],
        "canon": [cn for cn, _ in seeds_by_power],
    }

    # offense (x) vs defense (y) points; me kept separate, the rest partitioned in JS
    me_point, others = None, []
    for cn, s in seeds:
        pt = {"cn": cn, "x": round(s["off"], 2), "y": round(s["def"], 2),
              "label": _short(s["display"], 18)}
        if cn == me_name:
            me_point = pt
        else:
            others.append(pt)
    return {"me": me_name, "default": next((o for o in opp_names if o), ""),
            "power": power, "mePoint": me_point, "others": others,
            "cMe": _C_ME, "cOpp": _C_OPP, "cOther": _C_OTHER}


# plain JS (no Python interpolation) — PC is injected as a const just above it.
# Exposes window.gcUpdateCharts(sel) so the matchup dropdown can recolor both charts.
_CHARTS_JS = """
(function () {
  var dark = false;   // reports are always light-themed for readability
  var grid = dark ? '#3a3a3a' : '#e3e3e3';
  var tick = dark ? '#d7dee8' : '#444';
  Chart.register(ChartDataLabels);

  function colorsFor(sel) {
    return PC.power.canon.map(function (cn) {
      return cn === PC.me ? PC.cMe : (cn === sel ? PC.cOpp : PC.cOther);
    });
  }
  var powerChart = new Chart(document.getElementById('powerChart'), {
    type: 'bar',
    data: { labels: PC.power.labels,
      datasets: [{ label: 'Power (runs vs avg)', data: PC.power.values,
        backgroundColor: colorsFor(PC.default), borderRadius: 4 }] },
    options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false,
      layout: { padding: { left: 6, right: 34 } },
      plugins: { legend: { display: false },
        title: { display: true, text: 'Power rankings (Massey, runs vs. average)', color: tick },
        datalabels: { anchor: 'end', align: 'end', color: tick,
          formatter: function (v) { return (v >= 0 ? '+' : '') + v.toFixed(1); } } },
      scales: { x: { grid: { color: grid }, ticks: { color: tick },
          title: { display: true, text: 'runs vs. average', color: tick } },
        // one fixed-height row per team (wrapper height set in Python) and never
        // skip labels, so every name lines up with its bar on narrow phones
        y: { grid: { display: false },
             ticks: { color: tick, autoSkip: false, font: { size: 11 } } } } }
  });

  function mkPts(arr, c, label, r) {
    return { label: label, data: arr, backgroundColor: c,
             pointRadius: r || 7, pointHoverRadius: (r || 7) + 2 };
  }
  function offdefDatasets(sel) {
    var selPt = null, rest = [];
    PC.others.forEach(function (p) { if (p.cn === sel) selPt = p; else rest.push(p); });
    var ds = [ mkPts([PC.mePoint], PC.cMe, 'You'), mkPts(rest, PC.cOther, 'Other teams') ];
    if (selPt) ds.push(mkPts([selPt], PC.cOpp, 'Selected opponent', 9));
    return ds;
  }
  var quad = { id: 'quad', beforeDraw: function (c) {
    var ctx = c.ctx, a = c.chartArea, sc = c.scales;
    var x0 = sc.x.getPixelForValue(0), y0 = sc.y.getPixelForValue(0);
    ctx.save(); ctx.strokeStyle = dark ? '#555' : '#bbb'; ctx.setLineDash([5, 4]);
    ctx.beginPath(); ctx.moveTo(x0, a.top); ctx.lineTo(x0, a.bottom);
    ctx.moveTo(a.left, y0); ctx.lineTo(a.right, y0); ctx.stroke(); ctx.restore();
  } };
  var offDefChart = new Chart(document.getElementById('offDefChart'), {
    type: 'scatter',
    data: { datasets: offdefDatasets(PC.default) },
    plugins: [quad],
    options: { responsive: true,
      plugins: { legend: { labels: { color: tick } },
        title: { display: true, text: 'Offense vs. Defense (top-right = strong both sides)', color: tick },
        datalabels: { align: 'right', offset: 6, color: tick, font: { size: 10 },
          formatter: function (v, ctx) { return ctx.dataset.data[ctx.dataIndex].label; } },
        tooltip: { callbacks: { label: function (c) { return c.raw.label + ': off ' + c.raw.x + ', def ' + c.raw.y; } } } },
      scales: {
        x: { grid: { color: grid }, ticks: { color: tick },
          title: { display: true, text: 'Offense  \\u2192  scores more', color: tick } },
        y: { grid: { color: grid }, ticks: { color: tick },
          title: { display: true, text: 'Defense  \\u2192  allows fewer', color: tick } } } }
  });

  window.gcUpdateCharts = function (sel) {
    powerChart.data.datasets[0].backgroundColor = colorsFor(sel);
    powerChart.update();
    offDefChart.data.datasets = offdefDatasets(sel);
    offDefChart.update();
  };
})();
"""


def _charts_html(result, me_name, opp_names, pinned=()):
    import json
    d = _chart_data(result, me_name, opp_names, pinned)
    h = 26 * len(d["power"]["labels"]) + 90
    power_canvas = (f"<div class='chart-wrap'><div style='position:relative;height:{h}px'>"
                    "<canvas id='powerChart'></canvas></div></div>")
    offdef_canvas = "<div class='chart-wrap'><canvas id='offDefChart' height='340'></canvas></div>"
    script = (
        '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>'
        '<script src="https://cdn.jsdelivr.net/npm/chartjs-plugin-datalabels@2.2.0/dist/'
        'chartjs-plugin-datalabels.min.js"></script>'
        '<script>\nconst PC = ' + json.dumps(d) + ';\n' + _CHARTS_JS + '\n</script>')
    return power_canvas, offdef_canvas, script


# ---------------------------------------------------------------- matchup explorer
def _explorer_data(result, data, me_name, opp_names):
    """Compact JSON payload so the page can recompute a projection for ANY team
    client-side. Ratings are global (independent of opponent choice), so we only
    need the per-team ratings + the games graph to reproduce project() in JS."""
    summ = result["summary"]
    od = result["off_def"]
    teams = {}
    for cn, s in summ.items():
        teams[cn] = {
            "d": s["display"], "seed": 1 if s["is_seed"] else 0,
            "gp": s["gp"], "wp": round(s["win_pct"], 3), "am": round(s["avg_margin"], 2),
            "ma": round(s["massey"], 2), "elo": round(s["elo"]),
            "off": round(s["off"], 2), "def": round(s["def"], 2),
            "rs": round(s["rs_pg"], 1), "ra": round(s["ra_pg"], 1),
            "sos": round(s["sos"], 2), "l5": s["last5"],
            "rec": _rec(s["api_record"]) if s["api_record"] else f"{s['w']}-{s['l']}-{s['t']}",
        }
    games = [[g["a"], g["b"], g["a_score"], g["b_score"], g.get("date", "")]
             for g in data["games"]
             if g["a"] and g["b"] and not g["a"].startswith("tbd")
             and not g["b"].startswith("tbd")
             and g["a_score"] is not None and g["b_score"] is not None]
    for cn, t in data["teams"].items():
        if t.get("pinned") and cn in teams:
            teams[cn]["pin"] = 1
    pl = result.get("players") or {"teams": {}, "field": {}}
    for cn, b in pl["teams"].items():
        if cn in teams:
            teams[cn]["pl"] = {"g": b["games"], "t": b["team"],
                               "h": b["hitters"], "p": b["pitchers"]}
    default = next((o for o in opp_names if o), "")
    return {"me": me_name, "mu": round(od["mu"], 3), "sigma": 3.6,
            "def0": default, "teams": teams, "games": games, "field": pl["field"]}


# plain JS (no Python interpolation) — GC is injected as a const just above it
_EXPLORER_JS = """
(function () {
  const T = GC.teams, G = GC.games, ME = GC.me, MU = GC.mu, SIGMA = GC.sigma;
  // locate the SoS table once so picking an opponent can highlight its row
  var sosTable = null;
  document.querySelectorAll("table").forEach(function (t) {
    if (t.tHead && Array.prototype.some.call(t.tHead.rows[0].cells, function (th) {
      return /^(SoS|Power|Offense|Defense)$/i.test(th.textContent.trim());
    })) sosTable = t;
  });
  function highlightOpp(cn) {
    if (!sosTable) return;
    var rows = sosTable.tBodies[0].rows;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (r.classList.contains("you")) continue;   // never touch your own row
      var sel = r.getAttribute("data-cn") === cn;
      r.classList.toggle("opp", sel);
      var cell = r.cells[1], badge = cell ? cell.querySelector(".oppbadge") : null;
      if (sel && cell && !badge) {
        var b = document.createElement("span");
        b.className = "oppbadge"; b.textContent = "next opp";
        cell.appendChild(b);
      } else if (!sel && badge) {
        badge.remove();
      }
    }
  }
  function esc(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
  function disp(cn){ return esc((T[cn] && T[cn].d) || cn); }
  function fmtM(x){ return (x >= 0 ? '+' : '') + x.toFixed(1); }
  function signed(x, unit, goodHigh){
    unit = unit || ''; if (goodHigh === undefined) goodHigh = true;
    var cls = (x >= 0.8) ? (goodHigh ? 'good' : 'bad')
            : (x <= -0.8) ? (goodHigh ? 'bad' : 'good') : 'neu';
    return "<span class='stat " + cls + "'>" + fmtM(x) + unit + "</span>";
  }
  function pct(p){ var c = p >= 0.55 ? 'good' : (p <= 0.45 ? 'bad' : 'neu');
    return "<span class='stat " + c + "'>" + Math.round(p * 100) + "%</span>"; }
  function sosSpan(x){ var c = x >= 0.4 ? 'tough' : (x <= -0.4 ? 'soft' : 'neu');
    return "<span class='stat " + c + "'>" + fmtM(x) + "</span>"; }
  function label(x){ return x >= 2 ? 'very strong' : x >= 0.8 ? 'strong'
    : x > -0.8 ? 'average' : x > -2 ? 'weak' : 'very weak'; }
  function labelSpan(w){ var c = (w === 'very strong' || w === 'strong') ? 'good'
    : (w === 'weak' || w === 'very weak') ? 'bad' : 'neu';
    return "<span class='stat " + c + "'>" + w + "</span>"; }
  function mean(a){ return a.reduce(function (s, x){ return s + x; }, 0) / a.length; }

  function commonOpps(me, opp){
    var res = {};
    G.forEach(function (g){
      [[g[0], g[1], g[2], g[3]], [g[1], g[0], g[3], g[2]]].forEach(function (p){
        var who = p[0], other = p[1], s = p[2], o = p[3];
        if (who === me) { (res[other] = res[other] || {me: [], opp: []}).me.push(s - o); }
        if (who === opp) { (res[other] = res[other] || {me: [], opp: []}).opp.push(s - o); }
      });
    });
    var common = {};
    Object.keys(res).forEach(function (t){
      if (t === me || t === opp) return;
      if (res[t].me.length && res[t].opp.length) common[t] = res[t];
    });
    return common;
  }
  function h2h(me, opp){
    var out = [];
    G.forEach(function (g){
      if (g[0] === me && g[1] === opp) out.push(g[2] - g[3]);
      else if (g[0] === opp && g[1] === me) out.push(g[3] - g[2]);
    });
    return out;
  }
  function project(opp){
    var me = ME;
    var mm = T[me].ma - T[opp].ma;
    var common = commonOpps(me, opp);
    var edges = Object.keys(common).map(function (t){ return mean(common[t].me) - mean(common[t].opp); });
    var cm = edges.length ? mean(edges) : null;
    var hh = h2h(me, opp);
    var hm = hh.length ? mean(hh) : null;
    var wMass = 1, wCom = Math.min(edges.length, 8) / 8 * 1.5, wH = Math.min(hh.length, 3) * 0.8;
    var num = mm * wMass, den = wMass;
    if (cm !== null) { num += cm * wCom; den += wCom; }
    if (hm !== null) { num += hm * wH; den += wH; }
    var blended = num / den;
    var winp = 1 / (1 + Math.exp(-blended / SIGMA));
    var cc = Object.keys(common).length;
    var confScore = cc + (hh.length ? 2 : 0) + Math.min(T[opp].gp, 6) / 6;
    var conf = confScore >= 5 ? 'moderate' : (confScore >= 3 ? 'low-moderate' : 'low');
    var expRs = Math.max(0, MU + T[me].off - T[opp].def);
    var expRa = Math.max(0, MU + T[opp].off - T[me].def);
    return {mm: mm, cm: cm, hm: hm, blended: blended, winp: winp, cc: cc, conf: conf,
            common: common, h2h: hh, expRs: expRs, expRa: expRa};
  }
  function card(cn){
    var s = T[cn];
    return "<h3>" + disp(cn) + "</h3><ul>"
      + "<li>Record: <b>" + esc(s.rec) + "</b> (win% " + Math.round(s.wp * 100) + "%, last5 " + esc(s.l5) + ")</li>"
      + "<li>Power (Massey): " + signed(s.ma, ' runs') + " &middot; Elo " + s.elo + "</li>"
      + "<li>Offense: " + signed(s.off, ' runs') + " adj &middot; " + s.rs.toFixed(1) + " runs scored/game</li>"
      + "<li>Defense: " + signed(s.def, ' runs') + " adj &middot; " + s.ra.toFixed(1) + " runs allowed/game</li>"
      + "<li>Strength of schedule: " + sosSpan(s.sos) + " &middot; Avg margin: " + signed(s.am, ' runs') + " over " + s.gp + " games</li>"
      + "</ul>";
  }
  function commonTable(common){
    var keys = Object.keys(common);
    if (!keys.length) return "<p><em>No common opponents found in the data.</em></p>";
    keys.sort(function (a, b){
      return (mean(common[b].me) - mean(common[b].opp)) - (mean(common[a].me) - mean(common[a].opp));
    });
    var rows = "<div class='tbl'><table><thead><tr><th>Common opponent</th><th>Your result(s)</th>"
      + "<th>Their result(s)</th><th>Edge</th></tr></thead><tbody>";
    keys.forEach(function (t){
      var d = common[t], edge = mean(d.me) - mean(d.opp);
      rows += "<tr><td>" + disp(t) + "</td><td>" + d.me.map(fmtM).join(', ')
        + "</td><td>" + d.opp.map(fmtM).join(', ') + "</td><td>" + signed(edge) + "</td></tr>";
    });
    return rows + "</tbody></table></div>";
  }
  function last5Table(opp){
    var gs = [];
    G.forEach(function (g){
      var date = g[4] || "";
      if (g[0] === opp) gs.push({date: date, other: g[1], ts: g[2], os: g[3]});
      else if (g[1] === opp) gs.push({date: date, other: g[0], ts: g[3], os: g[2]});
    });
    gs.sort(function (a, b){ return a.date < b.date ? 1 : (a.date > b.date ? -1 : 0); });
    gs = gs.slice(0, 5);
    if (!gs.length) return "<p><em>No recent games in the data.</em></p>";
    var rows = "<div class='tbl'><table><thead><tr><th>Date</th><th>Opponent</th><th>Score</th>"
      + "<th>Result</th></tr></thead><tbody>";
    gs.forEach(function (g){
      var res = g.ts > g.os ? "W" : (g.ts < g.os ? "L" : "T");
      var cls = res === "W" ? "good" : (res === "L" ? "bad" : "neu");
      rows += "<tr><td>" + esc(g.date || "—") + "</td><td>" + disp(g.other) + "</td><td>"
        + g.ts + "&ndash;" + g.os + "</td><td><span class='stat " + cls + "'>" + res + "</span></td></tr>";
    });
    return rows + "</tbody></table></div>";
  }
  var FIELD = GC.field || {};
  function rate(x){ return x == null ? "&mdash;" : Math.round(x * 100) + "%"; }
  function avg3(x){ return x == null ? "&mdash;" : x.toFixed(3).replace(/^0/, ""); }
  function vsField(x, f, goodHigh){
    if (x == null || f == null) return "";
    var d = x - f, cls = Math.abs(d) < 0.04 ? 'neu' : ((d > 0) === goodHigh ? 'good' : 'bad');
    return " <span class='stat " + cls + "'>(" + (d >= 0 ? "+" : "") + Math.round(d * 100) + " vs avg)</span>";
  }
  function tendencies(cn){
    var pl = T[cn].pl; if (!pl) return "";
    var t = pl.t, out = [];
    out.push("hitters bat <b>" + avg3(t.avg) + "</b> / OBP <b>" + avg3(t.obp) + "</b>" + vsField(t.obp, FIELD.obp, true));
    out.push("strike out in <b>" + rate(t.kb) + "</b> of PAs" + vsField(t.kb, FIELD.kb, false));
    out.push("pitchers strike out <b>" + rate(t.kp) + "</b> of batters" + vsField(t.kp, FIELD.kp, true));
    if (FIELD.bbp != null && FIELD.bbp >= 0.03)
      out.push("pitchers walk <b>" + rate(t.bbp) + "</b>" + vsField(t.bbp, FIELD.bbp, false));
    if (t.sbg != null) {
      var dsb = FIELD.sbg == null ? null : t.sbg - FIELD.sbg;
      out.push("<b>" + t.sbg + "</b> steals/game" + (dsb == null ? "" : " <span class='stat "
        + (Math.abs(dsb) < 1 ? 'neu' : (dsb > 0 ? 'good' : 'bad')) + "'>(" + (dsb >= 0 ? "+" : "")
        + dsb.toFixed(1) + " vs avg)</span>"));
    }
    return "<p class='sig'>From " + pl.g + " box score" + (pl.g === 1 ? "" : "s") + ": " + out.join(" &middot; ") + "</p>";
  }
  function jersey(p){ return (p.n ? "#" + esc(p.n) + " " : "") + esc(p.f); }
  // ---- manual batting order (per team, saved in this browser) ----
  function pkey(p){ return p.n ? "#" + p.n : "@" + p.f; }
  function storeKey(cn){ return "gc-bo:" + location.pathname + ":" + cn; }
  function loadOrder(cn){
    try { return JSON.parse(localStorage.getItem(storeKey(cn)) || "{}") || {}; } catch (e) { return {}; }
  }
  function saveOrder(tbl){
    var o = {};
    Array.prototype.forEach.call(tbl.tBodies[0].rows, function (r){
      var v = parseInt(r.querySelector('.bo-n').value, 10);
      if (v > 0) o[r.getAttribute('data-k')] = v;
    });
    try { localStorage.setItem(storeKey(tbl.getAttribute('data-cn')), JSON.stringify(o)); } catch (e) {}
  }
  function sortByOrder(tbl){
    // numbered hitters first (by number), then everyone else in OPS order
    var body = tbl.tBodies[0], rows = Array.prototype.slice.call(body.rows);
    rows.sort(function (a, b){
      var x = parseInt(a.querySelector('.bo-n').value, 10), y = parseInt(b.querySelector('.bo-n').value, 10);
      x = x > 0 ? x : 1e6; y = y > 0 ? y : 1e6;
      return x !== y ? x - y : (+a.getAttribute('data-i')) - (+b.getAttribute('data-i'));
    });
    rows.forEach(function (r){ body.appendChild(r); });
  }
  function markSort(tbl, col, dir){
    Array.prototype.forEach.call(tbl.tHead.rows[0].cells, function (th, i){
      var a = th.querySelector('.arrow'); if (a) a.remove();
      if (i === col) {
        var s = document.createElement('span'); s.className = 'arrow';
        s.textContent = dir === 'asc' ? ' ▲' : ' ▼'; th.appendChild(s);
      }
    });
    tbl.setAttribute('data-sort', col); tbl.setAttribute('data-dir', dir);
  }
  function cellVal(r, col){
    if (col === 1) return +r.getAttribute('data-n');                   // jersey number
    var n = parseFloat((r.cells[col].textContent || '').replace(/[^0-9.+-]/g, ''));
    return isNaN(n) ? -Infinity : n;
  }
  function sortByCol(tbl, col, dir){
    var body = tbl.tBodies[0], rows = Array.prototype.slice.call(body.rows);
    rows.sort(function (a, b){
      var d = cellVal(a, col) - cellVal(b, col);
      if (!d) d = (+a.getAttribute('data-i')) - (+b.getAttribute('data-i'));
      else if (dir === 'desc') d = -d;
      return d;
    });
    rows.forEach(function (r){ body.appendChild(r); });
    markSort(tbl, col, dir);
  }
  function showBatOrder(tbl){ sortByOrder(tbl); markSort(tbl, 0, 'asc'); }
  function hasOrder(tbl){
    return Array.prototype.some.call(tbl.querySelectorAll('.bo-n'), function (i){ return parseInt(i.value, 10) > 0; });
  }
  function renumber(tbl){
    Array.prototype.forEach.call(tbl.tBodies[0].rows, function (r, i){ r.querySelector('.bo-n').value = i + 1; });
  }
  function wireOrder(root){
    root.querySelectorAll('table.bo').forEach(function (t){
      if (hasOrder(t)) showBatOrder(t); else { sortByOrder(t); markSort(t, 6, 'desc'); }
    });
    if (root.getAttribute('data-bo')) return;   // listeners attached once
    root.setAttribute('data-bo', '1');
    root.addEventListener('change', function (e){
      if (!e.target.classList.contains('bo-n')) return;
      var tbl = e.target.closest('table.bo'), me = e.target;
      var n = parseInt(me.value, 10);
      me.value = n > 0 ? n : "";
      // "insert here": if that spot is taken, push that hitter and everyone after down one
      if (n > 0) {
        var inputs = Array.prototype.filter.call(tbl.querySelectorAll('.bo-n'), function (i){ return i !== me; });
        var taken = inputs.some(function (i){ return parseInt(i.value, 10) === n; });
        if (taken) inputs.forEach(function (i){
          var v = parseInt(i.value, 10);
          if (v >= n) i.value = v + 1;
        });
      }
      showBatOrder(tbl); saveOrder(tbl);
    });
    root.addEventListener('keydown', function (e){
      if (e.key === 'Enter' && e.target.classList.contains('bo-n')) e.target.blur();
    });
    root.addEventListener('click', function (e){
      var t = e.target;
      var th = t.closest && t.closest('table.bo th.sortcol');
      if (th) {
        var tb0 = th.closest('table.bo'), col = +th.getAttribute('data-col');
        if (col === 0) { showBatOrder(tb0); return; }
        var cur = +tb0.getAttribute('data-sort'), cd = tb0.getAttribute('data-dir');
        // first tap: best first (low-first for SO and names); second tap flips
        var first = (col === 1 || col === 10) ? 'asc' : 'desc';
        sortByCol(tb0, col, cur === col ? (cd === 'desc' ? 'asc' : 'desc') : first);
        return;
      }
      if (t.classList.contains('bo-reset')) {
        var tb = root.querySelector('table.bo');
        if (!tb) return;
        try { localStorage.removeItem(storeKey(tb.getAttribute('data-cn'))); } catch (err) {}
        tb.querySelectorAll('.bo-n').forEach(function (i){ i.value = ""; });
        sortByCol(tb, 6, 'desc');
        return;
      }
      if (!t.classList.contains('bo-up') && !t.classList.contains('bo-dn')) return;
      var row = t.closest('tr'), tbl = t.closest('table.bo'), body = tbl.tBodies[0];
      if (+tbl.getAttribute('data-sort') !== 0) {   // sorted by a stat: start from batting order
        if (!hasOrder(tbl)) renumber(tbl);
        showBatOrder(tbl);
      }
      if (t.classList.contains('bo-up') && row.previousElementSibling) body.insertBefore(row, row.previousElementSibling);
      else if (t.classList.contains('bo-dn') && row.nextElementSibling) body.insertBefore(row.nextElementSibling, row);
      renumber(tbl); saveOrder(tbl);
    });
  }
  function playersHtml(cn){
    var pl = T[cn].pl;
    if (!pl) return "<p><em>No box scores available for this team yet.</em></p>";
    if (!pl.h.length && !pl.p.length)
      return "<p><em>GameChanger has " + pl.g + " box score" + (pl.g === 1 ? "" : "s")
        + " for this team, but their scorer only entered final scores (no at-bats or pitching), "
        + "so there are no player stats.</em></p>";
    var h = tendencies(cn);
    if (pl.h.length) {
      var saved = loadOrder(cn);
      h += "<p class='bo-help'>Know their batting order? Type each hitter's spot (1, 2, 3&hellip;) "
        + "or tap &#9650;&#9660; to move rows. Tap a column header to sort by that stat; tap "
        + "<b>Bat</b> to return to the batting order. Saved on this device. "
        + "<button type='button' class='bo-reset' data-cn='" + esc(cn) + "'>Clear batting order</button></p>";
      var heads = ["Bat", "Hitter", "G", "PA", "AVG", "OBP", "OPS", "XBH", "R", "RBI", "SO", "SB"];
      h += "<div class='tbl'><table class='bo' data-cn='" + esc(cn) + "'><thead><tr>"
        + heads.map(function (t, i){ return "<th class='sortcol' data-col='" + i + "' title='Tap to sort'>" + t + "</th>"; }).join("")
        + "</tr></thead><tbody>";
      pl.h.forEach(function (p, i){
        var k = pkey(p), v = saved[k] || "";
        h += "<tr data-k='" + esc(k) + "' data-i='" + i + "' data-n='" + (parseInt(p.n, 10) || 999) + "'" + (p.pa < 5 ? " class='thin' title='fewer than 5 plate appearances'" : "") + ">"
          + "<td class='bo-cell'><input class='bo-n' type='text' inputmode='numeric' pattern='[0-9]*' maxlength='2' value='" + v + "' aria-label='batting order spot'>"
          + "<span class='bo-arr'><button type='button' class='bo-up' aria-label='move up'>&#9650;</button>"
          + "<button type='button' class='bo-dn' aria-label='move down'>&#9660;</button></span></td>"
          + "<td>" + jersey(p) + "</td><td>" + p.g + "</td><td>" + p.pa + "</td><td>" + avg3(p.avg)
          + "</td><td>" + avg3(p.obp) + "</td><td><b>" + avg3(p.ops) + "</b></td><td>" + p.xb + "</td><td>"
          + p.r + "</td><td>" + p.rbi + "</td><td>" + p.so + "</td><td>" + p.sb + "</td></tr>";
      });
      h += "</tbody></table></div>";
    }
    if (pl.p.length) {
      h += "<div class='tbl'><table><thead><tr><th>Pitchers (by innings)</th><th>APP</th><th>IP</th><th>ERA</th><th>WHIP</th>"
        + "<th>K%</th><th>BB</th><th>SO</th><th>H</th><th>R</th></tr></thead><tbody>";
      pl.p.forEach(function (p){
        h += "<tr" + (parseFloat(p.ip) < 2 ? " class='thin' title='under 2 innings'" : "") + "><td>" + jersey(p) + "</td><td>" + p.app + "</td><td>" + p.ip + "</td><td>" + p.era.toFixed(2)
          + "</td><td><b>" + p.whip.toFixed(2) + "</b></td><td>" + rate(p.k) + "</td><td>" + p.bb + "</td><td>"
          + p.so + "</td><td>" + p.h + "</td><td>" + p.r + "</td></tr>";
      });
      h += "</tbody></table></div>";
    } else {
      h += "<p><em>No pitching recorded.</em></p>";
    }
    return h;
  }
  function render(opp){
    var p = project(opp);
    var verdict = p.blended > 0 ? 'you favored' : 'opponent favored';
    var h = "";
    h += "<p class='proj'><b>vs <span class='team'>" + disp(opp) + "</span></b> &mdash; projected "
      + signed(p.blended, ' runs') + " (" + verdict + "), win prob " + pct(p.winp)
      + " &middot; confidence: <em>" + p.conf + "</em></p>";
    h += "<p><b>Prepare for:</b> their offense is " + labelSpan(label(T[opp].off)) + " ("
      + signed(T[opp].off) + " adj) &mdash; likely to score ~<b>" + Math.round(p.expRa) + "</b> on you; "
      + "their defense is " + labelSpan(label(T[opp].def)) + " (" + signed(T[opp].def)
      + " adj) &mdash; you should put up ~<b>" + Math.round(p.expRs) + "</b>.</p>";
    h += "<p class='sig'>signals: rating gap " + fmtM(p.mm)
      + (p.cm !== null ? " &middot; common-opp " + fmtM(p.cm) : "")
      + (p.hm !== null ? " &middot; head-to-head " + fmtM(p.hm) : "")
      + " (" + p.cc + " common opponents)</p>";
    h += card(opp);
    h += "<h4>Common opponents vs you</h4>" + commonTable(p.common);
    h += "<h4>" + disp(opp) + " &mdash; players</h4>" + playersHtml(opp);
    h += "<h4>" + disp(opp) + " &mdash; last 5 games</h4>" + last5Table(opp);
    var out = document.getElementById('mx-out');
    out.innerHTML = h;
    wireOrder(out);
    highlightOpp(opp);
    if (window.gcUpdateCharts) window.gcUpdateCharts(opp);
  }
  var sel = document.getElementById('mx-pick');
  if (!sel) return;
  Object.keys(T).filter(function (cn){
      return cn !== ME && (T[cn].seed || T[cn].pin); })
    .sort(function (a, b){ return T[a].d.localeCompare(T[b].d); })
    .forEach(function (cn){
      var o = document.createElement('option');
      o.value = cn; o.textContent = T[cn].d + (T[cn].seed ? "" : " (no GC page)");
      sel.appendChild(o);
    });
  sel.addEventListener('change', function (){ if (sel.value) render(sel.value); });
  if (sel.options.length) {
    var d0 = GC.def0;
    var has = Array.prototype.some.call(sel.options, function (o){ return o.value === d0; });
    sel.value = has ? d0 : sel.options[0].value;
    render(sel.value);
  }
})();
"""


def _explorer_html(result, data, me_name, opp_names):
    import json
    payload = json.dumps(_explorer_data(result, data, me_name, opp_names))
    container = ("<div class='mx'><label for='mx-pick'>Pick your next opponent:</label>"
                 "<select id='mx-pick'></select>"
                 "<div id='mx-out'></div></div>")
    script = "<script>\nconst GC = " + payload + ";\n" + _EXPLORER_JS + "\n</script>"
    return container, script


_SORT_SCRIPT = """
<script>
(function () {
  function num(cell) {
    var n = parseFloat((cell.textContent || "").replace(/[^0-9.+-]/g, ""));
    return isNaN(n) ? null : n;
  }
  function sortTable(tbl, col, th) {
    var body = tbl.tBodies[0];
    var rows = Array.prototype.slice.call(body.rows);
    var numeric = rows.every(function (r) {
      var c = r.cells[col]; return !c || c.textContent.trim() === "" || num(c) !== null;
    });
    var dir = th.getAttribute("data-dir") === "desc" ? "asc" : "desc";
    var heads = tbl.tHead.rows[0].cells;
    for (var h = 0; h < heads.length; h++) {
      heads[h].removeAttribute("data-dir");
      var old = heads[h].querySelector(".arrow"); if (old) old.remove();
    }
    th.setAttribute("data-dir", dir);
    var arrow = document.createElement("span");
    arrow.className = "arrow";
    arrow.textContent = dir === "asc" ? " \\u25B2" : " \\u25BC";
    th.appendChild(arrow);
    rows.sort(function (a, b) {
      var ca = a.cells[col], cb = b.cells[col], cmp;
      if (numeric) {
        var na = num(ca), nb = num(cb);
        na = na === null ? -Infinity : na; nb = nb === null ? -Infinity : nb;
        cmp = na - nb;
      } else {
        cmp = (ca.textContent || "").trim().localeCompare((cb.textContent || "").trim());
      }
      return dir === "asc" ? cmp : -cmp;
    });
    rows.forEach(function (r) { body.appendChild(r); });
    renumber(tbl);
  }
  function renumber(tbl) {
    var heads = tbl.tHead.rows[0].cells, rc = -1;
    for (var i = 0; i < heads.length; i++) {
      if (heads[i].textContent.trim() === "#") { rc = i; break; }
    }
    if (rc < 0) return;
    var rows = tbl.tBodies[0].rows;
    for (var r = 0; r < rows.length; r++) {
      if (rows[r].cells[rc]) rows[r].cells[rc].textContent = (r + 1);
    }
  }
  document.querySelectorAll("table").forEach(function (tbl) {
    if (!tbl.tHead) return;
    var heads = Array.prototype.slice.call(tbl.tHead.rows[0].cells);
    var isSoS = heads.some(function (th) {
      return /^(SoS|Power|Offense|Defense)$/i.test(th.textContent.trim());
    });
    if (!isSoS) return;
    heads.forEach(function (th, i) {
      if (th.textContent.trim() === "#") return;   // rank column isn't sortable
      th.classList.add("sortcol");
      th.title = "Click to sort";
      th.addEventListener("click", function () { sortTable(tbl, i, th); });
    });
    renumber(tbl);
  });
})();
</script>
"""


def render_html(md_text, result, me_name, opp_names, data=None, title="GC Scouting Report"):
    import re
    import markdown
    body = markdown.markdown(md_text, extensions=["tables", "sane_lists"])
    # tag each SoS row with its canon id (data-cn) so the explorer can highlight the
    # picked opponent; your team's row gets a static class='you'
    def _promote(m):
        cls = " class='you'" if m.group(2) else ""
        return f"<tr data-cn='{m.group(1)}'{cls}><td>"
    body = re.sub(r"<tr>\s*<td><span class='rowmeta' data-cn='([^']*)'( data-you)?></span>",
                  _promote, body)
    pinned = {cn for cn, t in (data or {}).get("teams", {}).items() if t.get("pinned")}
    body = body.replace("<table>", "<div class='tbl'><table>").replace("</table>", "</table></div>")
    power_canvas, offdef_canvas, script = _charts_html(result, me_name, opp_names, pinned)
    # markdown wraps a lone sentinel line in <p>…</p>; swap those for the canvases
    body = body.replace("<p>[[POWER_CHART]]</p>", power_canvas)
    body = body.replace("<p>[[OFFDEF_CHART]]</p>", offdef_canvas)
    # interactive matchup explorer (needs the games graph from `data`)
    explorer_script = ""
    if data is not None:
        container, explorer_script = _explorer_html(result, data, me_name, opp_names)
        body = body.replace("<p>[[MATCHUP_EXPLORER]]</p>", container)
    else:
        body = body.replace("<p>[[MATCHUP_EXPLORER]]</p>", "")
    return (f"<!doctype html><html><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<title>{html.escape(title)}</title><style>{_CSS}</style></head>"
            f"<body>{body}{script}{explorer_script}{_SORT_SCRIPT}</body></html>")


def render_index(entries, heading="Scouting Reports"):
    """Landing page for GitHub Pages listing every published report (newest first).
    entries: list of {slug, title, generated}."""
    items = []
    for e in entries:
        items.append(
            f"<li><a href='r/{html.escape(e['slug'])}.html'>{html.escape(e['title'])}</a>"
            f"<span class='gen'>generated {html.escape(e.get('generated',''))}</span></li>")
    listing = ("<ul class='replist'>" + "".join(items) + "</ul>") if items \
        else "<p><em>No reports published yet.</em></p>"
    body = (f"<h1>{html.escape(heading)}</h1>"
            f"<p>Youth softball scouting reports generated from public GameChanger data. "
            f"Newest first.</p>{listing}")
    return (f"<!doctype html><html><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<title>{html.escape(heading)}</title><style>{_CSS}</style></head>"
            f"<body>{body}</body></html>")
