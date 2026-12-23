"""Локальная статистика Codex по записям token_usage_record. Нужен Python 3.10+."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path


def events(home, start, end, issues):
    """Используем первичные записи по ответам, без повторных снимков token_count."""
    seen = set()
    for folder in ("sessions", "archived_sessions"):
        for path in (home / folder).rglob("*.jsonl"):
            model, effort, role, turn = "?", "?", "main", None
            session = path.stem
            records = False
            snapshots = False
            try:
                if path.stat().st_mtime < start.timestamp():
                    continue
                with path.open("rb") as stream:
                    for raw in stream:
                        head = raw[:240]
                        if b'"token_count"' in head:
                            snapshots = True
                        if not any(tag in head for tag in (b'"session_meta"', b'"turn_context"', b'"token_usage_record"')):
                            continue
                        try:
                            row = json.loads(raw)
                            tag, p = row["type"], row["payload"]
                            if tag == "session_meta":
                                session = p.get("id") or p.get("session_id") or session
                                if p.get("parent_thread_id") or "subagent" in str(p.get("source", "")):
                                    role = "sub"
                                continue
                            if tag == "turn_context":
                                model = p.get("model") or "?"
                                effort = p.get("effort") or "?"
                                turn = row["timestamp"]
                                continue
                            if tag != "token_usage_record":
                                continue
                            records = True
                            dt = local_time(row["timestamp"])
                            if not start <= dt < end:
                                continue
                            u = p["usage"]
                            inp = int(u["input_tokens"])
                            cache = int(u.get("cached_input_tokens", 0))
                            out = int(u["output_tokens"])
                            reasoning = int(u.get("reasoning_output_tokens", 0))
                            if not (0 <= cache <= inp and 0 <= reasoning <= out):
                                raise ValueError
                            current = p.get("model") or model
                            if current == "codex-auto-review":
                                continue
                            key = p.get("response_id") or (session, row["timestamp"], inp, cache, out)
                            if key in seen:
                                continue
                            seen.add(key)
                            if u.get("total_tokens", inp + out) != inp + out:
                                issues["сумма отличается от счётчика"] += 1
                            if inp + out:
                                yield (dt, session, local_time(turn) if turn else dt, role, current, effort,
                                       Counter(n=1, fresh=inp-cache, cache=cache, out=out, reason=reasoning,
                                               large=int(inp >= 100000), total=inp+out))
                        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                            issues["неполная или неизвестная запись"] += 1
                if snapshots and not records:
                    issues["пропущен файл старого формата без token_usage_record"] += 1
            except OSError:
                issues["не удалось прочитать файл"] += 1


def local_time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def summarize(home, start, end):
    issues, total = Counter(), Counter()
    days, models, turns, chats = [defaultdict(Counter) for _ in range(4)]
    for dt, sid, turn, role, model, effort, stats in events(home, start, end, issues):
        for group in (total, days[str(dt.date())], models[f"{model} {effort} {role}"],
                      turns[(sid, turn, model, effort, role)], chats[sid]):
            group.update(stats)
    return total, days, models, turns, chats, issues


def table(name, pairs):
    print(f"\n{name:<31} {'Шаги':>5} {'Новый вход':>12} {'Кэш':>13} {'Выход':>10} {'Рассужд.*':>9} {'≥100k':>6} {'Сумма':>13}")
    for label, stats in pairs:
        nums = " ".join(f"{stats[k]:>{width},}".replace(",", " ") for k, width in
                        zip(("n","fresh","cache","out","reason","large","total"), (5,12,13,10,9,6,13)))
        print(f"{label:<31} {nums}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7, help="календарные дни, включая сегодняшний")
    ap.add_argument("--since", type=local_time, help="локальная дата или дата и время в формате ISO, включительно")
    ap.add_argument("--until", type=local_time, help="локальная дата или дата и время в формате ISO, не включая границу")
    ap.add_argument("--top", type=int, default=5, help="сколько крупных задач показать")
    args = ap.parse_args()
    end = args.until or datetime.now()
    start = args.since or (end - timedelta(microseconds=1)).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=args.days-1)
    if start >= end or args.days < 1 or args.top < 0:
        ap.error("Проверьте даты, --days и --top")
    home = Path(os.getenv("CODEX_HOME") or Path.home()/".codex")
    if not any((home / name).is_dir() for name in ("sessions", "archived_sessions")):
        ap.error("Не найден каталог локальных сессий Codex")
    total, days, models, turns, chats, issues = summarize(home, start, end)
    print(f"Локальное время с {start:%Y-%m-%d %H:%M} до {end:%Y-%m-%d %H:%M} (правая граница исключена)")
    print("Счётчики локальных сессий Codex. По ним нельзя определить остаток лимита Plus или стоимость.")
    if total:
        table("Дни", [*sorted(days.items()), ("Итого", total)])
        table("Модель, усилие и роль", sorted(models.items(), key=lambda x: -x[1]["total"]))
        if args.top:
            ids = {s:i for i,s in enumerate(sorted(chats, key=lambda k:-chats[k]["total"]),1)}
            top = sorted(turns.items(), key=lambda x: -x[1]["total"])[:args.top]
            table("Чат и начало задачи", [(f"#{ids[s]} {t:%d.%m %H:%M} {eff} {role}", v)
                                         for (s,t,_,eff,role),v in top])
        shares = sorted((v["total"] for v in chats.values()), reverse=True)
        print(f"\nЧатов с учётом агентов {len(chats)}. Крупнейший по объёму токенов — {100*shares[0]/total['total']:.1f}% суммы.")
        if len(shares) > 3:
            print(f"На три крупнейших чата пришлось {100*sum(shares[:3])/total['total']:.1f}% суммы.")
        print(f"Кэш составил {100*total['cache']/max(total['fresh']+total['cache'],1):.1f}% входа.")
        print("Шаг — отдельная запись расхода модели. ≥100k — шаги с входом от 100 000 токенов.")
        print("* Рассуждения уже включены в выход. Сумма = новый вход + кэш + выход. sub — дочерний агент.")
        print("Автопроверки codex-auto-review исключены. Задачи упорядочены по сумме, без поправки на тарифы.")
    else:
        print("Нет данных за этот период.")
    for issue, count in issues.items():
        print(f"Предупреждение — {issue} ({count})", file=sys.stderr)
    return 0 if total and not issues else 1


if __name__ == "__main__":
    if sys.stdout.encoding.lower().replace("-", "") not in ("utf8", "utf8sig"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
