# What a monthly AI upkeep plan does: a model-retirement drill and the report the owner gets

AI vendors retire the models behind an office's assistants, sometimes with as little as 60 days' notice. This repo shows what happens when that model is replaced: the replacement is tested automatically on the office's own saved examples, a real drop in quality is caught before any staff member sees it, it is fixed, and the owner gets a one-page report in plain English.

> **Sample data.** The office ("Marlow & Finch Insurance Agency"), its volume and its staff are invented. The two assistants' test sets come from my earlier demos ([email sorting](https://github.com/rhinerad/ai-email-triage-demo), [paperwork to spreadsheet](https://github.com/rhinerad/ai-document-extractor-demo)) and are also invented. The test results are real runs of this repo's scripts.

![The drill: share of test items needing no correction before the swap, after the swap, and after the fix](docs/scoreboard.png)

**The deliverable is the report:** [docs/sample-monthly-report.pdf](docs/sample-monthly-report.pdf) (every plan) and [docs/sample-monthly-report-onprem.pdf](docs/sample-monthly-report-onprem.pdf) (on-premises plan, adds the machine itself). The drill as a timeline is in [docs/retirement-drill.md](docs/retirement-drill.md), and the status page is [docs/status.html](docs/status.html).

## Results

<!-- results:start -->
**Email sorting assistant** (frozen test set, 80 emails)

| Gate | Before (qwen2.5:1.5b) | Swap to llama3.2:1b | Fix: different model (qwen2.5:7b) |
|---|---|---|---|
| Emails sorted into the right pile (max drop 3 points) | 67.5% | 55% **FAIL** | 86.2% |
| Urgent jobs missed (must not rise above 6) | 6 | 6 | 0 |
| Draft replies that follow the office rules (max drop 5 points) | 50% | 25% **FAIL** | 95% |
| Answers the system could not read (at most 0) | 0 | 0 | 0 |
| **All gates** | pass | **FAIL** | pass |
| Seconds per item (median, processor only) | 3.2 | 4.9 | 13.0 |

Also tried first: a prompt adjustment for llama3.2:1b ([prompts/email-llama3.2_1b-fix.txt](prompts/email-llama3.2_1b-fix.txt)), written from training items only. On the 40 practice (validation) emails it left 5% needing no correction, against 42.5% for the old model, and failed the gates there, so it was never run on the test set.

**Paperwork-to-spreadsheet assistant** (frozen test set, 80 documents)

| Gate | Before (qwen2.5:1.5b) | Swap to llama3.2:1b | Fix: different model (qwen2.5:7b) |
|---|---|---|---|
| Documents with every field right (max drop 2 points) | 81.2% | 12.5% **FAIL** | 95% |
| Rows that would break the spreadsheet (at most 0) | 0 | 58 **FAIL** | 0 |
| Answers the system could not read (at most 0) | 0 | 0 | 0 |
| **All gates** | pass | **FAIL** | pass |
| Seconds per item (median, processor only) | 6.9 | 7.5 | 19.0 |

Also tried first: a prompt adjustment for llama3.2:1b ([prompts/docs-llama3.2_1b-fix.txt](prompts/docs-llama3.2_1b-fix.txt)), written from training items only. On the 32 practice (validation) documents it left 9.4% needing no correction, against 75% for the old model, and failed the gates there, so it was never run on the test set.

| | |
|---|---|
| Time from swap to detection | 8.2 minutes, no person involved |
| Time from swap to fixed setup live | 155.2 minutes |
| Email sorting assistant: extra emails needing correction in a month, had the swap gone live (estimate) | +295 (of 1,240; 40% -> 16.2% needing no correction on the test set) |
| ...of which urgent jobs missed (estimate) | +0 (urgent jobs missed did not change on the test set) |
| Paperwork-to-spreadsheet assistant: extra documents needing correction in a month, had the swap gone live (estimate) | +300 (of 400; 81.2% -> 6.2% needing no correction on the test set) |

Monthly volume is the simulated December 2026 at the volume assumptions in `office.toml` (23 working days).

**Local or cloud, per 1,000 items** (the setup now in service; cloud list prices checked 2026-12-04)

| | Email sorting assistant | Paperwork-to-spreadsheet assistant |
|---|---|---|
| Local: share needing no correction (measured) | 77.5% | 95% |
| Local: seconds per item (measured, processor only) | 13.0 | 19.0 |
| Local: electricity per 1,000 items (assumed 65 W) | $0.04 | $0.04 |
| Cloud claude-haiku-5-5, same prompts: share needing no correction (measured) | 86.2% | 100% |
| Cloud claude-haiku-5-5: seconds per item (measured, through Claude Code) | 3.6 | 2.8 |
| Cloud claude-haiku-5-5: cost per 1,000 items (measured tokens at list price) | $0.59 | $0.65 |
| Cloud gpt-6-luna: cost per 1,000 items (estimate at list price, not run) | $0.16 | $0.28 |
| Cloud gemini-3.5-flash-lite: cost per 1,000 items (estimate at list price, not run) | $0.57 | $0.96 |

The local option's real cost is the hardware and its upkeep, not electricity. The cloud row was run through the Claude Code CLI in print mode (`claude -p`) on a Claude subscription, not the raw API; its cost is the measured token count priced at the vendor's list price, including about 1,400 tokens of Claude Code overhead per call. Its seconds include starting Claude Code for each item. The other cloud models were not run.
<!-- results:end -->

The table is written by [scripts/scoreboard.py](scripts/scoreboard.py) from `results/`; every answer from every run is in `results/runs/`, and every event (each test run, gate check, swap, alert and routine check) is one line in [results/history.jsonl](results/history.jsonl).

**What this shows**

<!-- findings:start -->
- **A drop-in replacement was not safe.** Swapping qwen2.5:1.5b for llama3.2:1b, with the prompt unchanged: emails sorted into the right pile went from 67.5% to 55%; draft replies that follow the office rules went from 50% to 25%; documents with every field right went from 81.2% to 12.5%; rows that would break the spreadsheet went from 0 to 58.
- **The check caught it in 8.2 minutes, with no person involved,** while the old model was still serving the office. Had the swap gone live unnoticed, that is an estimated 295 more emails, 300 more documents a month needing correction at the sample volume (December 2026, simulated).
- **A prompt adjustment was not enough.** Rewritten instructions for llama3.2:1b, written from training items only, still failed the gates on the practice (validation) items for both assistants, so they never went near the test set.
- **The fix that passed: a different model, qwen2.5:7b, with the original prompts.** It is better than the retired model on every gate, and slower on an ordinary processor: emails needing no correction 40% -> 77.5%, 3.2 -> 13.0 seconds each; documents needing no correction 81.2% -> 95%, 6.9 -> 19.0 seconds each.
- **The cloud option, for comparison: claude-haiku-5-5 with the same prompts passed every gate** (emails needing no correction 86.2%, $0.59 per 1,000; documents needing no correction 100%, $0.65 per 1,000, run through Claude Code rather than the raw API). On these tests the cloud model scored higher and answered faster than the local setup on a processor; the local option's case is that the email and documents never leave the building.
- **From swap to a fixed setup in service: 155 minutes**, including the diagnosis on training items, the prompt adjustment that did not pass, and the larger model working through both test sets on the processor. Staff were on the old model the whole time.
<!-- findings:end -->

## Demo recording

![Recording: the swap, the red gate, the fix, the status page and the report](docs/demo.gif)

([MP4 version](docs/demo.mp4). Made by [scripts/recording.py](scripts/recording.py) from the real run's history and screenshots of the generated pages.)

## How it works

```mermaid
flowchart LR
    T["Frozen test sets<br/>80 emails, 80 documents"] --> H["Harness: run a named model<br/>and prompt, score every item"]
    G["Gates written in advance<br/>(gates.toml)"] --> C{"Every gate<br/>passes?"}
    H --> C
    C -- yes --> L["Goes live"]
    C -- no --> A["Red alert: held back,<br/>old model keeps working"]
    A --> F["Fix from training items only:<br/>prompt adjustment, else another model"]
    F --> H
    H --> HI[("results/history.jsonl")]
    R["Daily checks: model answering,<br/>folders, disk, spend, machine, backup"] --> HI
    HI --> S["Status page"]
    HI --> M["Monthly report PDF"]
```

1. **Harness** ([upkeep/harness.py](upkeep/harness.py)). One interface for both jobs: run the frozen test set against a named model and prompt, score every item against the answer key, and log the scores, seconds per item, tokens per item, measured graphics-card power and running cost per 1,000 items to `results/history.jsonl`. The two jobs' rules and scoring are copied unchanged from the earlier demos ([upkeep/tasks/](upkeep/tasks)).
2. **Gates** ([gates.toml](gates.toml)). Written in office terms: urgent jobs missed must not rise; documents fully right may not drop more than 2 points; zero rows that break the spreadsheet; every answer readable.
3. **The drill** ([scripts/drill.py](scripts/drill.py), order fixed in [drill.toml](drill.toml) before anything ran). Baseline on today's model, then the "vendor" retires it and each replacement is tried with no other change until one fails a gate. The failure is diagnosed on training items only, fixed (a prompt adjustment, else a different model), checked on the validation items, then re-tested on the frozen test set. Only a setup that passes every gate goes live.
4. **Routine checks** ([scripts/routine_checks.py](scripts/routine_checks.py), [scripts/weekly_sample.py](scripts/weekly_sample.py)). Is the model answering, are the mailbox and documents folders reachable, is there disk space, is spending inside the budget; for the on-premises plan also the graphics card's temperature, software versions and a backup that is actually read back. A weekly sheet of 20 recent items for a person to mark pass or fail ([results/spot-check/](results/spot-check)).
5. **The month and the report** ([scripts/month.py](scripts/month.py), [scripts/report.py](scripts/report.py), [scripts/status_page.py](scripts/status_page.py)). The month's volume is simulated around the assumptions in [office.toml](office.toml); the share needing no correction and the running cost come from the measured test runs of whichever setup was live that day. Retirement dates in "coming up" are read from [data/vendor_dates.toml](data/vendor_dates.toml), copied from each vendor's own deprecation page.

## Quick start

You need Python (tested on 3.12) and [Ollama](https://ollama.com). No graphics card is needed: the recorded drill ran on the processor only, the way a small office's ordinary PC would run it.

```bash
git clone https://github.com/rhinerad/ai-upkeep-demo
cd ai-upkeep-demo
pip install -r requirements.txt
python run_all.py            # results are in the repo, so this only rebuilds the report, page and chart
```

To run the whole drill again from nothing (about three hours on a processor, much less with a GPU):

```bash
ollama pull qwen2.5:1.5b && ollama pull llama3.2:1b && ollama pull granite3.3:8b && ollama pull qwen3:8b && ollama pull qwen2.5:7b
python run_all.py --fresh
```

To match the recorded run exactly, run Ollama on the processor only (`CUDA_VISIBLE_DEVICES=-1 ollama serve`) and set `UPKEEP_DEVICE=cpu`.

**The cloud comparison** (`python scripts/cloud_drill.py --compare`, with `UPKEEP_ALLOW_CLOUD=1`) runs the same frozen test sets and prompts on Claude Haiku 5.5. **It goes through the Claude Code CLI in print mode (`claude -p`) on a Claude subscription, not the raw API**, so it needs Claude Code installed and signed in, and no API key. Its cost in the table is the measured token count priced at Anthropic's list price. A cloud model *version change* drill (Gemini Flash-Lite, `--estimate` / `--run`) is also written but was not run, because it needs a Gemini API key.

`run_all.py` skips any step whose output already exists, so it can be stopped and restarted. The recording step needs ffmpeg and Playwright (it uses Playwright's Chromium, or the Edge or Chrome already installed). Settings are environment variables listed in [.env.example](.env.example); no API keys are needed.

## Limits

- **The office and its month are invented.** The volume is simulated, so "items handled" is an illustration. The quality and cost numbers per item are measured, on test sets that are themselves invented and tidier than a real inbox.
- **The test sets are small:** 80 emails and 80 documents. One email is 1.25 points, which is why the gates allow a small drop and look hardest at counts that matter (urgent jobs missed, broken rows).
- **The test sets are from a plumbing front desk and plumbing/HVAC invoices**, the two earlier demos, not from an insurance agency. The report's office is the shared made-up agency used across my demos; the point here is the upkeep process, not those two tasks.
- **The weekly spot-check is graded against the answer key** standing in for the office manager. In a real month a person at the office marks the sheet.
- **The retirement drill itself is local.** It swaps one local model for another. The cloud side is a comparison (Claude Haiku 5.5 on the same tests, run through Claude Code rather than the raw API), not a retirement drill; the Gemini version-change drill is written but not run. Claude Code adds about 1,400 tokens and a few seconds of start-up to each call, so the cloud cost and speed are slightly worse than a direct API call would be.
- **Speed was measured on a processor shared with other work** (no graphics card used), so seconds per item are a rough guide. The processor's power draw was not measured: the electricity cost uses an assumed 65 W (in [costs.toml](costs.toml)), and it is a few cents a month either way.
- **Results can differ slightly on another machine.** Temperature is 0 with a fixed seed, but GPU arithmetic is not perfectly repeatable, so a re-run can flip an item or two.
- **Saved answers have invented addresses removed.** The models sometimes make up an email address or web link (for example a company address on a real-looking domain). Any address not on example.com is replaced with `[address removed]` in `results/runs/` before saving ([upkeep/harness.py](upkeep/harness.py)); scoring happens before that.
- **Vendor dates and prices change.** They were copied from the vendors' pages on the date in [data/vendor_dates.toml](data/vendor_dates.toml) and must be re-checked each month.

## Layout

```
data/        frozen test sets (email/, docs/: train, val, test), vendor retirement dates and prices
upkeep/      the harness, gates, Ollama and GPU helpers; tasks/ holds the two jobs' rules
prompts/     the prompts each setup uses (office = tuned in the earlier demos; *-fix = this drill's fix)
scripts/     one script per step, run in order by run_all.py
results/     history.jsonl (every event), runs/ (every answer), drill/, month, spot-check, scoreboard, site card
docs/        the report PDFs, status page, drill write-up, chart and recording
*.toml       office (invented client), drill order, gates, cost assumptions
```

## License

MIT. See [LICENSE](LICENSE).
