# The model-retirement drill, December 4, 2026

*Marlow & Finch Insurance Agency is a made-up office. The test results below are real runs of this repo's scripts on the sample test sets; nothing was edited by hand. This page is written by [scripts/writeup.py](../scripts/writeup.py) from `results/`.*

## What happened, in one paragraph

The office's two assistants ran on **qwen2.5:1.5b**. In the drill, its vendor retires it. The replacement **llama3.2:1b**, with no other change, **failed the quality gates for the email sorting assistant and the paperwork-to-spreadsheet assistant**. The automatic check caught it 8 minutes after the swap started, on the test bench, while the old model was still serving the office. After a fix it passed every gate and went live 155 minutes after the swap began. Staff never handled a single item on the broken setup.

## Timeline

| Time | What happened | Who did it |
|---|---|---|
| 14:48 | Email sorting assistant on `qwen2.5:1.5b` (prompt `email-office`): passed every check | automatic check |
| 14:57 | Paperwork-to-spreadsheet assistant on `qwen2.5:1.5b` (prompt `docs-office`): passed every check | automatic check |
| 14:57 | Baseline recorded: `qwen2.5:1.5b` is the approved setup | automatic check |
| 14:57 | Vendor retires `qwen2.5:1.5b`. Replacement `llama3.2:1b` put on the test bench with no other change; the old model keeps serving the office | upkeep provider |
| 15:05 | Email sorting assistant on `llama3.2:1b` (prompt `email-office`): **failed**: emails sorted into the right pile 55% (old model: 67.5%); draft replies that follow the office rules 25% (old model: 50%) | automatic check |
| 15:16 | Paperwork-to-spreadsheet assistant on `llama3.2:1b` (prompt `docs-office`): **failed**: documents with every field right 12.5% (old model: 81.2%); rows that would break the spreadsheet 58 (old model: 0) | automatic check |
| 15:16 | **Red alert**: Email sorting assistant, Paperwork-to-spreadsheet assistant failed. The change is held back | automatic check |
| 15:35 | Mistakes of `llama3.2:1b` listed on the practice (training) emails, to plan the fix without touching the test set | automatic check |
| 16:08 | Mistakes of `llama3.2:1b` listed on the practice (training) documents, to plan the fix without touching the test set | automatic check |
| 16:21 | Practice (validation) run: `qwen2.5:1.5b` with `email-office`, 42.5% of items needing no correction | automatic check |
| 16:27 | Practice (validation) run: `llama3.2:1b` with `email-office`, 15% of items needing no correction | automatic check |
| 16:31 | Practice (validation) run: `llama3.2:1b` with `email-llama3.2_1b-fix`, 5% of items needing no correction | automatic check |
| 16:31 | Email sorting assistant on `llama3.2:1b` (prompt `email-llama3.2_1b-fix`) on the practice (validation) items: **failed**: emails sorted into the right pile 52.5% (old model: 77.5%); draft replies that follow the office rules 10% (old model: 43.3%) | automatic check |
| 16:54 | Email sorting assistant on `qwen2.5:7b` (prompt `email-office`): passed every check | automatic check |
| 16:59 | Practice (validation) run: `qwen2.5:1.5b` with `docs-office`, 75% of items needing no correction | automatic check |
| 17:03 | Practice (validation) run: `llama3.2:1b` with `docs-office`, 0% of items needing no correction | automatic check |
| 17:06 | Practice (validation) run: `llama3.2:1b` with `docs-llama3.2_1b-fix`, 9.4% of items needing no correction | automatic check |
| 17:06 | Paperwork-to-spreadsheet assistant on `llama3.2:1b` (prompt `docs-llama3.2_1b-fix`) on the practice (validation) items: **failed**: documents with every field right 9.4% (old model: 75%); rows that would break the spreadsheet 6 (old model: 0) | automatic check |
| 17:32 | Paperwork-to-spreadsheet assistant on `qwen2.5:7b` (prompt `docs-office`): passed every check | automatic check |
| 17:32 | Fixed setup goes live: Email sorting assistant on `qwen2.5:7b` with `email-office`, Paperwork-to-spreadsheet assistant on `qwen2.5:7b` with `docs-office` | upkeep provider |
| 18:54 | Email sorting assistant on `claudecode/claude-haiku-5-5` (prompt `email-office`): passed every check | automatic check |
| 18:57 | Paperwork-to-spreadsheet assistant on `claudecode/claude-haiku-5-5` (prompt `docs-office`): passed every check | automatic check |

## The fix

- **Email sorting assistant, prompt adjustment** ([prompts/email-llama3.2_1b-fix.txt](../prompts/email-llama3.2_1b-fix.txt)): We rewrote its instructions as short, plain steps with the exact sentences each reply needs, and told it never to answer junk mail. Written by looking only at mistakes on the training and validation items, never the test set. On the validation items, items needing no correction went from 15% (new model, old prompt) to 5% (new model, adjusted prompt), against 42.5% for the old model; it failed the gates there (emails sorted into the right pile 52.5% (old model: 77.5%); draft replies that follow the office rules 10% (old model: 43.3%)), so it was not tried on the test set.
- **Email sorting assistant, a different model** (`qwen2.5:7b`, original prompt): passed every gate.
- **Paperwork-to-spreadsheet assistant, prompt adjustment** ([prompts/docs-llama3.2_1b-fix.txt](../prompts/docs-llama3.2_1b-fix.txt)): We rewrote its instructions to say exactly how each column must look: plain numbers, dates as YYYY-MM-DD, and the customer being billed rather than the company at the top of the page. Written by looking only at mistakes on the training and validation items, never the test set. On the validation items, items needing no correction went from 0% (new model, old prompt) to 9.4% (new model, adjusted prompt), against 75% for the old model; it failed the gates there (documents with every field right 9.4% (old model: 75%); rows that would break the spreadsheet 6 (old model: 0)), so it was not tried on the test set.
- **Paperwork-to-spreadsheet assistant, a different model** (`qwen2.5:7b`, original prompt): passed every gate.

## Why the drill is set up this way

- **The test set is frozen.** The same 80 emails and 80 documents (from the two earlier demos) are used for every run, and no prompt or fix was written by looking at them.
- **The order of candidates was fixed before any test ran** ([drill.toml](../drill.toml)), so the regression shown was not picked after the fact.
- **The gates are written down in advance** ([gates.toml](../gates.toml)) in office terms: urgent jobs missed must not rise, documents fully right may not drop more than 2 points, no row may break the spreadsheet.
- **Nothing goes live until every gate passes.** A failed swap costs the office nothing, because the old model keeps working until the new setup is proven.

## What changed while the drill was running

Recorded here so nothing is hidden:

- The drill was started on a graphics card shared with other work, then moved to the processor only before any result was recorded, because the card was busy for hours. Every recorded run used the processor.
- After the diagnosis, one check of the adjusted prompts was run on the practice (validation) items outside this history, while the prompts were being written. It gave the same verdict as the recorded run: not good enough. Because of it, the rule "an adjusted prompt must pass the gates on the practice items before it may be run on the test set" was added to the fix step before the fix step ran. The rule only decides whether to spend a test run; it cannot make a result look better.
- Smoke tests of the harness itself also ran on practice items outside this history.
- The first cloud comparison run (Claude Haiku 5.5 through Claude Code) was thrown away: a bug in this repo cut the instructions down to their first line on Windows, so the model never saw the office rules. It was fixed (the instructions now go in a file). A second run was also thrown away because the Claude subscription hit its usage limit part-way, so most calls returned errors instead of answers; the comparison now refuses to save a run with failed calls. Only the complete third run is kept.
