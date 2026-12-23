# Unity

Use official Unity skills and the actual root. Check ProjectSettings/ProjectVersion.txt and Packages/manifest.json. Pin Editor calls with --project-path ROOT. Never start a second Editor for that root, force an upgrade, save unrelated edits or stop user Play sessions. For new Unity 6+ projects needing Editor automation, install missing Pipeline only when project rules allow via unity pipeline install --project-path ROOT --no-skill. Preserve installed versions. Skip installation for diagnostics and read-only tasks. Older Editors use supported native tests, logs and offline tools.

Prefer unity commands --grep TERM. For CLI 1.4 schemas use unity commands --format json --compact --path GROUP and extract only needed fields locally. Prefer markdownUrl when unity docs --url returns one. For transactional batches or live Method Reload read ~/.codex/profiles/unity-live.md first.

- For project orientation use $unity-map. Activate Serena for C# references and cross-check with ast-grep and rg under Assets and relevant local packages if the solution is missing or incomplete.
- For serialized links use $unity-refs. For YAML names use eco-dev scene FILE --name TEXT then --id ID, paging with --offset and --limit. This is not a full hierarchy. Use Editor for binaries, overrides, ambiguous references and live state.
- Verify each coherent change with $unity-check. Without an attached Editor use eco-dev analyze ROOT on recent Bee data and mention its limits. Check serialized links and visuals after scene changes. Test behavior in the appropriate mode. Use $unity-log for large logs. Keep originals, report the first actionable error and actual checks. Fix in-scope failures and retest.
