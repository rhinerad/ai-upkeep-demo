"""The status page: one static HTML file built from results/history.jsonl. Green, amber or red per check.

Output: docs/status.html (open it in a browser; no server needed)
"""
import html
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402

COLOR = {"green": "#1a7f37", "amber": "#b26a00", "red": "#c62828"}
WORD = {"green": "OK", "amber": "Watch", "red": "Problem"}


def badge(status):
    return f'<span class="b" style="background:{COLOR[status]}">{WORD[status]}</span>'


def fmt_time(t):
    return t[:16].replace("T", " ")


def main():
    hist = harness.history()
    office = config.office()
    month = json.loads((config.RESULTS / "month.json").read_text(encoding="utf-8"))
    # latest result of each routine/machine check
    latest = {}
    for e in hist:
        if e["kind"] == "check":
            latest[(e["group"], e["check"])] = e
    # gates: the latest gate check per job, plus the drill's gate checks in order
    gate_rows = [e for e in hist if e["kind"] == "gate_check"]
    live = {}
    for e in hist:
        if e["kind"] == "change_live" and e.get("passed"):
            live = e["setup"]
        elif e["kind"] == "approved" and e.get("passed") and not live:
            live = {j: {"model": e["model"], "prompt": p} for j, p in e["prompts"].items()}
    worst = "green"
    for e in latest.values():
        if e["status"] == "red" or (e["status"] == "amber" and worst == "green"):
            worst = e["status"]
    p = []
    p.append(f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI assistant status - {html.escape(office['name'])} (sample)</title>
<style>
body{{font-family:Segoe UI,Helvetica,Arial,sans-serif;margin:0;background:#f6f7f9;color:#1d1d1f}}
main{{max-width:880px;margin:0 auto;padding:28px 20px 60px}}
h1{{font-size:24px;margin:0 0 4px}} h2{{font-size:17px;margin:30px 0 10px}}
.sub{{color:#555;font-size:14px}} .card{{background:#fff;border:1px solid #e2e4e8;border-radius:8px;padding:6px 16px}}
table{{width:100%;border-collapse:collapse;font-size:14px}} td,th{{padding:8px 6px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
td.t{{white-space:nowrap;color:#444}}
th{{color:#555;font-weight:600;font-size:12.5px;text-transform:uppercase;letter-spacing:.03em}}
tr:last-child td{{border-bottom:0}}
.b{{display:inline-block;color:#fff;border-radius:4px;padding:2px 8px;font-size:12px;font-weight:600;min-width:52px;text-align:center}}
.big{{font-size:20px;font-weight:600;margin:14px 0}} .note{{font-size:12.5px;color:#666;margin-top:24px}}
code{{font-size:12.5px}}
</style></head><body><main>
<h1>AI assistant status</h1>
<div class="sub">{html.escape(office['name'])} &middot; sample office, invented data &middot; built from
<code>results/history.jsonl</code> &middot; last event {fmt_time(hist[-1]['time'])}</div>
<div class="big">{badge(worst)} &nbsp;Overall: {'all checks passing' if worst == 'green' else 'needs attention'}</div>
<h2>What is running now</h2><div class="card"><table><tr><th>Assistant</th><th>Model</th><th>Prompt</th></tr>""")
    for j, s in live.items():
        p.append(f"<tr><td>{TASKS[j].LABEL}</td><td><code>{html.escape(s['model'])}</code></td>"
                 f"<td><code>{html.escape(s['prompt'])}</code></td></tr>")
    p.append("</table></div>")
    for group, title in (("routine", "Daily checks"), ("machine", "On-premises machine")):
        p.append(f"<h2>{title}</h2><div class='card'><table><tr><th></th><th>Check</th><th>Result</th><th>When</th></tr>")
        for (g, name), e in latest.items():
            if g == group:
                p.append(f"<tr><td>{badge(e['status'])}</td><td>{html.escape(name)}</td>"
                         f"<td>{html.escape(e['detail'])}</td><td class='t'>{fmt_time(e['time'])}</td></tr>")
        p.append("</table></div>")
    p.append("<h2>Quality gates, every test run</h2><div class='card'><table><tr><th></th><th>When</th>"
             "<th>Assistant</th><th>Model and prompt</th><th>Gates</th></tr>")
    for e in gate_rows:
        failed = [g for g in e["gates"] if not g["passed"]]
        pc = lambda g: "%" if g["unit"] == "%" else ""  # noqa: E731
        detail = "all passed" if not failed else "; ".join(
            f"{g['label']}: {g['now']:g}{pc(g)} (old model: {g['baseline']:g}{pc(g)})" for g in failed)
        p.append(f"<tr><td>{badge('green' if e['passed'] else 'red')}</td><td class='t'>{fmt_time(e['time'])}</td>"
                 f"<td>{TASKS[e['task']].LABEL}{' <i>(practice items)</i>' if e.get('split') == 'val' else ''}"
                 f"</td><td><code>{html.escape(e['model'])}</code><br>"
                 f"<code>{html.escape(e['prompt'])}</code></td><td>{html.escape(detail)}</td></tr>")
    p.append("</table></div>")
    p.append("<h2>Model changes</h2><div class='card'><table><tr><th>When</th><th>What happened</th></tr>")
    for e in hist:
        if e["kind"] == "swap":
            txt = f"Replacement <code>{html.escape(e['to'])}</code> staged on the test bench (old model still live)"
        elif e["kind"] == "alert":
            txt = f"{badge('red')} Gate failed for {', '.join(TASKS[j].LABEL for j in e.get('failed_jobs', [])) or 'the fix'}: change held back"
        elif e["kind"] == "swap_verified":
            txt = f"{badge('green')} <code>{html.escape(e['model'])}</code> passed every gate"
        elif e["kind"] == "change_live":
            txt = f"{badge('green')} Fixed setup passed every gate and went live: " + ", ".join(
                f"{TASKS[j].LABEL} on <code>{html.escape(s['model'])}</code>" for j, s in e["setup"].items())
        elif e["kind"] == "approved":
            txt = f"Approved setup: <code>{html.escape(e['model'])}</code>"
        else:
            continue
        p.append(f"<tr><td class='t'>{fmt_time(e['time'])}</td><td>{txt}</td></tr>")
    p.append(f"""</table></div>
<p class="note">Sample page for a made-up office. The check results are real runs of this repo's scripts; the
monthly volume in the report ({month['period']}) is simulated. Green = OK, amber = watch, red = act now.</p>
</main></body></html>""")
    config.DOCS.mkdir(exist_ok=True)
    (config.DOCS / "status.html").write_text("\n".join(p), encoding="utf-8", newline="\n")
    print("wrote docs/status.html")


if __name__ == "__main__":
    main()
