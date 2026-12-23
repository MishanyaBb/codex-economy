---
name: unity-log
description: Summarize large Unity build logs, compiler failures, exceptions or only newly appended log entries without flooding context.
---

Run eco-dev log FILE --limit 6. Read the exit status and build outcome independently. Status 0 means no detected errors, 1 means an error or a failed/cancelled build, 2 means invalid input or a stale cursor. Unknown build outcome never proves success. Source logs are unchanged.

Before a repeatable operation capture $mark = eco-dev log FILE --mark and check success. Afterwards run eco-dev log FILE --since $mark. For rotated or truncated files recheck the current file. Prefer console cursors for a running Editor. Filter exact raw lines locally when diagnosis needs missing details. Do not use RTK summaries as success criteria or expose secrets.
