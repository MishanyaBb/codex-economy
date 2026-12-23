---
name: unity-check
description: Verify Unity changes with the local eco-dev wrapper for compilation, targeted tests, analyzers and console checks.
---

Use the official Unity workflow and check the actual project and Editor. Do not launch a second Editor, save dirty work, cancel existing tests or end user play sessions.

- Idle Editor, known fixture: eco-dev verify ROOT --filter InventoryTests
- Related EditMode tests by script stem: eco-dev verify ROOT --auto --file Assets/Inventory.cs. No match is reported as incomplete. Choose an explicit related fixture instead.
- For a full non-explicit EditMode suite use --auto without --file only when appropriate. For targeted PlayMode add --play-filter FixtureName. Omit all filters for compilation, analysis and console only.
- No attached Editor: eco-dev analyze ROOT [--file Assets/path.cs] uses existing Bee data only. Missing or stale data needs a normal Editor compilation.

Check exit code, coverage and skipped counts. A failed test or empty match is not a pass. For a timeout check the original operation before retrying. Report only checks performed. Inspect the first failure and matching stack locally.
