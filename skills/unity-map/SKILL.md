---
name: unity-map
description: Orient in a Unity project or find changed C# types, assemblies, scenes, prefabs and direct serialized dependencies across files.
---

Run eco-dev map ROOT --limit 12, optionally --find TypeOrPath or --changes. Every run updates the external per-root index. Changes are relative to the last run, not Git. Page with --offset. Use --refresh for restored files with unchanged sizes and timestamps. For an individual asset use $unity-refs.

Scan scope is Assets and embedded Packages, excluding links, hidden folders and generated data. Type names, base classes, assembly references and test attributes are hints. Direct GUID links cover indexed text formats only. Check semantic references and live Editor data before consequential decisions. Read only relevant private notes under eco-dev memory ROOT for gameplay systems, decisions and known issues. Never infer safe deletion or complete test coverage.
