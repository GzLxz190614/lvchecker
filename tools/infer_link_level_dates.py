#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
根据日服（Asia）的 Link LEVEL 缓和日期，推断国服对应日期。

## 思路

日服给了每个档的开放日期，国服只公布了第一档（V）。两种可能的推断方式：

1. **按「间隔天数」平移**：日服 V→IV 隔 4 天，那国服也隔 4 天。
2. **按「星期几」对齐**：日服各档都落在某些固定星期几上，国服保持同样对齐。

方法 2 更可靠 —— 如果两套日期在星期几上完全一致，那基本可以确定运营
是按「固定星期几」排的，而不只是数天数。本脚本把两种都算出来对比。

## 用法

    python tools/infer_link_level_dates.py 2026-10-22
"""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

# 日服（Asia）Link LEVEL 缓和日期，由用户提供
ASIA = [
    ("V",   date(2025, 12, 18)),
    ("IV",  date(2025, 12, 22)),
    ("III", date(2025, 12, 25)),
    ("II",  date(2025, 12, 29)),
    ("I",   date(2026, 1, 1)),
]

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def wd(d: date) -> str:
    return WEEKDAY_CN[d.weekday()]


def weekday_of(d: date) -> int:
    """weekday 数字（0=周一）。定义在使用之前。"""
    return d.weekday()


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    anchor = datetime.strptime(sys.argv[1], "%Y-%m-%d").date()
    print(f"国服第一档（V）锚点：{anchor}  {wd(anchor)}")
    print()

    # ---- 日服间隔 ----
    print("=" * 72)
    print("日服（Asia）原始日期与间隔")
    print("=" * 72)
    print(f"  {'档':<4} {'日期':<12} {'星期':<5} 距上一档")
    for i, (lv, d) in enumerate(ASIA):
        gap = "" if i == 0 else f"{(d - ASIA[i - 1][1]).days} 天"
        print(f"  {lv:<4} {d.isoformat():<12} {wd(d):<5} {gap}")

    gaps = [(ASIA[i][1] - ASIA[i - 1][1]).days for i in range(1, len(ASIA))]
    print()
    print(f"  间隔序列：{gaps}")
    print(f"  合计跨度：{(ASIA[-1][1] - ASIA[0][1]).days} 天")

    # ---- 方法 1：按间隔平移 ----
    print()
    print("=" * 72)
    print("推断方法 1 —— 按「间隔天数」从国服锚点平移")
    print("=" * 72)
    by_gap = [(ASIA[0][0], anchor)]
    cur = anchor
    for (lv, _), g in zip(ASIA[1:], gaps):
        cur = cur + timedelta(days=g)
        by_gap.append((lv, cur))

    print(f"  {'档':<4} {'日期':<12} {'星期':<5}")
    for lv, d in by_gap:
        print(f"  {lv:<4} {d.isoformat():<12} {wd(d):<5}")

    # ---- 方法 2：按星期几对齐 ----
    print()
    print("=" * 72)
    print("推断方法 2 —— 保持星期间隔（日服相邻档差几个星期）")
    print("=" * 72)
    # 日服各档相对 V 的星期偏移（以周为单位 + 天数余数）
    base = ASIA[0][1]
    offsets = [(ASIA[i][1] - base).days for i in range(len(ASIA))]
    print(f"  日服相对 V 的天数偏移：{offsets}")

    # 计算每档是「几个完整星期 + 余几天」
    weeks = []
    for off in offsets:
        weeks.append((off // 7, off % 7))
    print(f"  折算成（周数, 余天）：{weeks}")

    by_weekday = [(ASIA[0][0], anchor)]
    for (lv, _), (w, r) in zip(ASIA[1:], weeks[1:]):
        by_weekday.append((lv, anchor + timedelta(weeks=w, days=r)))

    print(f"  {'档':<4} {'日期':<12} {'星期':<5} 与日服星期是否相同")
    for (lv, d), (_, orig) in zip(by_weekday, ASIA):
        same = "✓ 相同" if weekday_of(d) == weekday_of(orig) else "✗ 不同"
        print(f"  {lv:<4} {d.isoformat():<12} {wd(d):<5} {same}")

    # ---- 一致性检验 ----
    print()
    print("=" * 72)
    print("结论")
    print("=" * 72)

    # 日服自身的星期分布
    print("  日服各档星期：" + "  ".join(f"{lv}={wd(d)}" for lv, d in ASIA))

    consistent = all(weekday_of(d) == weekday_of(o) for (_, d), (_, o) in zip(by_gap, ASIA))
    if consistent:
        print("  ✓ 按间隔平移后，**星期几与日服完全一致**")
        print("    -> 说明运营是按固定星期几排的，两种方法给出同一套日期，推断可靠")
    else:
        print("  ✗ 按间隔平移后星期几与日服不一致 —— 需要进一步确认")
        print("    两种方法的结果如下：")
        for (lv, a), (_, b) in zip(by_gap, by_weekday):
            flag = "" if a == b else "  ← 两法不同"
            print(f"      {lv:<4} 间隔法={a}  星期法={b}{flag}")

    same_both = all(a == b for (_, a), (_, b) in zip(by_gap, by_weekday))
    if same_both:
        print("  ✓ 两种方法结果完全相同")

    print()
    print("  最终建议的国服日期：")
    for lv, d in by_gap:
        # 拼成和 data/*.json 一致的写法：YYYY-MM-DDTHH:MM（无时区后缀）
        iso = d.strftime("%Y-%m-%d") + "T07:00"
        print(f"    {lv:<4} {iso:<22} ({wd(d)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
