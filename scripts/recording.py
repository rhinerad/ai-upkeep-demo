"""The 90-second recording (docs/demo.mp4 and docs/demo.gif): the swap, the red gate, the fix, the status page
and the report. The terminal parts replay the real gate results from results/history.jsonl; the page shots
are screenshots of docs/status.html and the report PDF taken with a headless browser.

Needs ffmpeg on PATH, and Playwright with Chromium (pip install playwright; playwright install chromium) for
the page shots. Without Playwright the page shots are skipped.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib  # noqa: E402  (only for its bundled DejaVu fonts, so this works on any OS)
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from upkeep import config, harness  # noqa: E402
from upkeep.tasks import TASKS  # noqa: E402

W, H = 1280, 720
FONTS = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
SANS = str(FONTS / "DejaVuSans.ttf")
SANS_B = str(FONTS / "DejaVuSans-Bold.ttf")
MONO = str(FONTS / "DejaVuSansMono.ttf")
BG, TERM, FG, DIM = (246, 247, 249), (24, 26, 31), (225, 228, 234), (140, 146, 156)
GREEN, RED, AMBER, BLUE = (63, 185, 80), (248, 81, 73), (210, 153, 34), (30, 78, 140)


def font(path, size):
    return ImageFont.truetype(path, size)


def caption_frame(step, title, sub=""):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 8], fill=BLUE)
    if step:
        d.text((80, 200), step.upper(), font=font(SANS_B, 22), fill=BLUE)
    d.multiline_text((80, 240), title, font=font(SANS_B, 46), fill=(25, 25, 28), spacing=12)
    if sub:
        d.multiline_text((80, 420), sub, font=font(SANS, 24), fill=(90, 94, 102), spacing=10)
    return im


def terminal_frames(header, lines):
    """Yield (image, seconds) as the lines appear one by one, like a terminal printing them."""
    f = font(MONO, 19)
    shown = []
    for i, (text, color) in enumerate(lines):
        shown.append((text, color))
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        d.text((40, 22), header, font=font(SANS_B, 24), fill=(25, 25, 28))
        d.rounded_rectangle([30, 70, W - 30, H - 30], 10, fill=TERM)
        y = 92
        for t, c in shown[-27:]:
            d.text((52, y), t, font=f, fill=c)
            y += 22.5
        yield im, (0.55 if i < len(lines) - 1 else 2.5)


def wrap(text, n=100):
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > n:
            out.append(line)
            line = "    "
        line += ("" if not line.strip() else " ") + word
    return out + [line]


def gate_lines(ev):
    where = "practice items" if ev.get("split") == "val" else "80 frozen test items"
    rows = [(f"$ check {ev['task']} on {ev['model']}  (prompt: {ev['prompt']}, {where})", DIM)]
    for g in ev["gates"]:
        mark, color = ("PASS", GREEN) if g["passed"] else ("FAIL", RED)
        val = f"{g['now']:g}{'%' if g['unit'] == '%' else ''}"
        rows.append((f"  [{mark}] {g['label']}: {val}   (gate: {g['limit']})", color))
    rows.append((f"  => {TASKS[ev['task']].LABEL}: " + ("ALL GATES PASS" if ev["passed"] else "BLOCKED, change held back"),
                 GREEN if ev["passed"] else RED))
    rows.append(("", FG))
    return rows


def browser(p):
    """Playwright's own Chromium if installed, else the Edge or Chrome already on the machine."""
    for channel in (None, "msedge", "chrome"):
        try:
            return p.chromium.launch(channel=channel) if channel else p.chromium.launch()
        except Exception:  # noqa: BLE001
            continue
    raise RuntimeError("no Chromium-based browser found for the page shots")


def shots(tmp):
    """Screenshots of the status page and of each report PDF (rendered by the browser's PDF viewer)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright not installed: skipping page shots")
        return [], []
    status, reports = [], []
    with sync_playwright() as p:
        b = browser(p)
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        pg.goto((config.DOCS / "status.html").as_uri())
        page_h = pg.evaluate("document.body.scrollHeight")
        for i, y in enumerate(range(0, max(page_h - H + 60, 1), 560)):
            pg.evaluate(f"window.scrollTo(0, {y})")
            path = tmp / f"status{i}.png"
            pg.screenshot(path=str(path))
            status.append(path)
        for name in ("sample-monthly-report.pdf", "sample-monthly-report-onprem.pdf"):
            pg = b.new_page(viewport={"width": 1100, "height": 1500}, device_scale_factor=1)
            pg.goto((config.DOCS / name).as_uri() + "#toolbar=0&view=FitH")
            pg.wait_for_timeout(2500)
            path = tmp / (name + ".png")
            pg.screenshot(path=str(path))
            im = Image.open(path).convert("RGB")
            mask = im.point(lambda v: 255 if v >= 254 else 0).convert("L")   # the white page on the grey viewer
            box = mask.getbbox()
            if box:
                im.crop(box).save(path)
            reports.append((name, path))
        b.close()
    return status, reports


def page_frame(path, title, crop_top=0):
    src = Image.open(path).convert("RGB")
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((40, 20), title, font=font(SANS_B, 24), fill=(25, 25, 28))
    box_w, box_h = W - 60, H - 80
    scale = min(box_w / src.width, 1.0)
    s = src.resize((int(src.width * scale), int(src.height * scale)))
    s = s.crop((0, crop_top, s.width, min(s.height, crop_top + box_h)))
    im.paste(s, ((W - s.width) // 2, 66))
    return im


def main():
    hist = harness.history()
    office = config.office()
    gates_ev = [e for e in hist if e["kind"] == "gate_check"]
    base = [e for e in gates_ev if e["step"] == "baseline"]
    swap = [e for e in gates_ev if e["step"] == "swap"]
    fix = [e for e in gates_ev if e["step"] in ("fix", "fix_validation")]
    swap_ev = [e for e in hist if e["kind"] == "swap"]
    alert = [e for e in hist if e["kind"] == "alert"]
    live = [e for e in hist if e["kind"] == "change_live"]
    frames = []
    frames.append((caption_frame("", "When an AI vendor retires a model",
                                 f"A maintenance drill for {office['name']} (a made-up office)\n"
                                 "Two assistants: email sorting, and paperwork to spreadsheet."), 4))
    frames.append((caption_frame("Step 1", f"Today's setup: {base[0]['model']}",
                                 "Each assistant is tested on its own frozen set of 80 real-looking items,\n"
                                 "with pass/fail gates written down in advance."), 3.5))
    lines = []
    for e in base:
        lines += gate_lines(e)
    frames += list(terminal_frames("Step 1: baseline, today's model", lines))
    for i, sev in enumerate(swap_ev):
        frames.append((caption_frame("Step 2", f"The vendor retires {sev['from']}.\nReplacement: {sev['to']}",
                                     "Nothing else changes. The new model runs on the test bench;\n"
                                     "the old one keeps serving the office."), 3.5))
        lines = [(f"# {sev['time'][11:16]}  swap staged: {sev['from']} -> {sev['to']}", AMBER), ("", FG)]
        for e in [g for g in swap if g["model"] == sev["to"]]:
            lines += gate_lines(e)
        al = [a for a in alert if a.get("model") == sev["to"]]
        if al:
            lines.append((f"# {al[0]['time'][11:16]}  RED ALERT: change held back. No staff member saw it.", RED))
        frames += list(terminal_frames(f"Step 2: swap to {sev['to']}", lines))
    if fix:
        frames.append((caption_frame("Step 3", "Fix it, then test again",
                                     "First a prompt adjustment, checked on practice items;\n"
                                     "if not enough, a different model. Live only if every gate passes."), 3.5))
        lines = []
        for e in fix:
            lines += gate_lines(e)
        if live:
            lines.append((f"# {live[0]['time'][11:16]}  fixed setup is live: " + ", ".join(
                f"{j} on {s['model']}" for j, s in live[0]["setup"].items()), GREEN))
        frames += list(terminal_frames("Step 3: the fix", lines))
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        status, reps = shots(tmp)
        for i, path in enumerate(status):
            frames.append((page_frame(path, "The status page the office can open any time (docs/status.html)"),
                           5 if i == 0 else 3.5))
        if reps:
            frames.append((caption_frame("Step 4", "The one-page report the owner gets",
                                         "Volume, quality, what changed and why, incidents, cost, what's coming."), 3))
            for name, path in reps:
                label = "On-premises edition: adds the machine itself" if "onprem" in name else "Monthly report"
                # the standard edition top to bottom; for the on-premises edition only its lower part (the machine)
                for top in ((0, 560, 1120) if "onprem" not in name else (760,)):
                    frames.append((page_frame(path, label, crop_top=top), 5 if "onprem" not in name else 5))
        frames.append((caption_frame("", "Caught in minutes. Fixed before anyone noticed.\nReported in plain English.",
                                     "That is what the monthly plan pays for.\n"
                                     "Everything shown is generated by the scripts in this repo."), 5))
        total = sum(s for _, s in frames)
        listing = []
        for i, (im, secs) in enumerate(frames):
            p = tmp / f"f{i:04d}.png"
            im.save(p)
            listing += [f"file '{p.as_posix()}'", f"duration {secs}"]
        listing.append(f"file '{(tmp / f'f{len(frames) - 1:04d}.png').as_posix()}'")
        (tmp / "list.txt").write_text("\n".join(listing), encoding="utf-8")
        ff = shutil.which("ffmpeg")
        if not ff:
            sys.exit("ffmpeg not found")
        config.DOCS.mkdir(exist_ok=True)
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"),
                        "-vf", "fps=10,format=yuv420p", "-c:v", "libx264", "-crf", "26", "-movflags", "+faststart",
                        str(config.DOCS / "demo.mp4")], check=True)
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(config.DOCS / "demo.mp4"), "-vf",
                        "fps=4,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64[p];[b][p]paletteuse=dither=none",
                        str(config.DOCS / "demo.gif")], check=True)
    print(f"wrote docs/demo.mp4 and docs/demo.gif ({total:.0f} s)")
    json.dumps({})


if __name__ == "__main__":
    main()
