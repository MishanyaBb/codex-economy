---
name: unity-refs
description: Find direct serialized references to a Unity script, asset or GUID on disk, including scenes and prefabs when the Editor is closed.
---

Run the bundled read-only script from this skill directory, or use its absolute path. Pass the Unity project root and an asset path relative to it, a .meta path, or a GUID.

    python -B scripts/refs.py ROOT Assets/Player.cs --code Player --limit 12

Omit --code for YAML only. With --code TYPE, ast-grep also shows matching C# identifiers in local sources, including declarations and unrelated namesakes. These are candidates, not semantic proof. Pagination applies independently to each search. A match in either search returns 0 unless a search failed.

Each YAML match gives the containing YAML document ID and a one-based line number. To inspect just that record use eco-dev scene FILE --id ID. Follow m_GameObject separately. Page with --offset N. Exit 0 means a matching line, 1 means none in scope, 2 means incomplete due to errors or bad input. Check stderr for skipped entries and totals.

Coverage is direct GUID text in common Unity YAML files under Assets and embedded Packages. This misses binary assets, links, imported packages, dynamic loads and indirect references. A GUID match can refer to a different subasset. Confirm fileID when relevant. Never conclude an asset is safe to delete from these results alone.

For C# scripts also check code references when relevant. Use Serena against the actual root. Cross-check with rg or ast-grep in Assets and relevant local packages if no solution is loaded. For live state or prefab overrides use the official Unity workflow.
