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
| Cloud gpt-6-luna: cost per 1,000 items (estimate at list price) | $0.16 | $0.28 |
| Cloud claude-haiku-5-5: cost per 1,000 items (estimate at list price) | $0.16 | $0.28 |
| Cloud gemini-3.5-flash-lite: cost per 1,000 items (estimate at list price) | $0.57 | $0.96 |
| Cloud: share needing no correction | not measured | not measured |

The local option's real cost is the hardware and its upkeep, not electricity. The cloud accuracy is not measured because the cloud drill has not been run (it needs an API key and an OK to spend; estimated cost in `results/cloud_estimate.json`).
