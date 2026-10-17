#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
设置 / 修改某个门的开放日期（`releaseDate`），并**自动重算** `releaseStatus`。

## 为什么需要这个工具

`data/gates.json` 的 `releaseDate` 手工改很危险，有两个必踩的坑：

1. **`releaseStatus` 要和日期一致。** 两者是人工维护的冗余字段。
   只改日期不改状态，会出现「2026-10-22 开」却仍标 `notYetOpen`，
   门页永远显示「未更新」——不报错，只是永远不开放。
2. **改了数据必须 bump `dataVersion`**，否则 App 的热更新会认为「无变化」
   （`data_sync.dart` 是用 dataVersion 判断要不要写的）。

这个脚本把三件事一次做完：写日期 -> 按当前时间重算状态 -> bump dataVersion。

## 时间格式（重要）

`releaseDate` **不带时区后缀**，按**手机本地时间**解析
（见 `lib/util/time_util.dart` 的文件头约定）。所以中国大陆用户填
`2026-10-22T07:00` 就是本地时间早上 7 点，不需要换算成 UTC。

## 用法

    # STAR 门 10 月 22 日早 7 点
    python tools/set_release_date.py star 2026-10-22T07:00

    # 只看会改成什么
    python tools/set_release_date.py star 2026-10-22T07:00 --dry-run

    # 清掉日期（回到「未公布」）
    python tools/set_release_date.py star --clear
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

ROOT = Path(__file__).resolve().parent.parent
GATES = ROOT / "data" / "gates.json"

# 无时区的本地时间，或只有日期。小时允许一位（parseLocalDate 会补零，
# 但这里还是要求规范写法 —— 免得留下「看起来对但其实解析不了」的值）。
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?)?$")


def parse_local(raw: str) -> datetime:
    """按本地时间解析（和 App 里的 time_util.parseLocalDate 口径一致）。"""
    if len(raw) == 10:  # 只有日期
        return datetime.strptime(raw, "%Y-%m-%d")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    raise ValueError(raw)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gate", help="门的 id，例如 star")
    ap.add_argument("date", nargs="?", help="本地时间，例如 2026-10-22T07:00")
    ap.add_argument("--clear", action="store_true", help="清掉日期（回到未公布）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-bump", action="store_true", help="不 bump dataVersion")
    args = ap.parse_args()

    if not args.clear and not args.date:
        print("✗ 要么给日期，要么用 --clear")
        return 1
    if args.date and not DATE_RE.match(args.date):
        print(f"✗ 日期格式不对：{args.date!r}")
        print("  应该形如 2026-10-22T07:00（本地时间，不带时区后缀）或 2026-10-22")
        return 1

    doc = json.loads(GATES.read_text(encoding="utf-8"))
    gates = doc.get("gates") or []

    target = next((g for g in gates if g.get("id") == args.gate), None)
    if target is None:
        print(f"✗ 找不到 id={args.gate} 的门")
        print("  现有门：" + ", ".join(g.get("id", "?") for g in gates))
        return 1

    old_date = target.get("releaseDate")
    old_status = target.get("releaseStatus")

    if args.clear:
        new_date = None
        new_status = "locked" if target.get("kind") == "reward" else "notYetOpen"
    else:
        new_date = args.date
        # 状态按**当前时间**重算，不手工猜。
        # 和 App 的 isReleasedNow 同口径：日期已过 -> open，否则 notYetOpen。
        # 奖励页永远是 locked（它只在全部门通关后出现，没有「开放日期」概念）。
        if target.get("kind") == "reward":
            new_status = "locked"
        else:
            try:
                reached = parse_local(new_date) <= datetime.now()
            except ValueError:
                print(f"✗ 日期解析不了：{new_date!r}")
                return 1
            new_status = "open" if reached else "notYetOpen"

    print(f"门 {args.gate}（{target.get('name')}）")
    print(f"  releaseDate  : {old_date!r} -> {new_date!r}")
    print(f"  releaseStatus: {old_status!r} -> {new_status!r}")

    if new_status == "open":
        print("  → 日期已过，状态设为 open")
    elif new_status == "notYetOpen" and new_date:
        when = parse_local(new_date)
        left = when - datetime.now()
        print(f"  → 还没到开放时间（还有 {left.days} 天 {left.seconds // 3600} 小时）")

    if old_date == new_date and old_status == new_status:
        print("  （没有变化）")
        if not args.no_bump:
            print("  注意：仍会 bump dataVersion（因为要确保热更新推下去）")
        else:
            return 0

    if args.dry_run:
        print("\n（--dry-run，没有写入）")
        return 0

    target["releaseDate"] = new_date
    target["releaseStatus"] = new_status
    GATES.write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    print(f"\n✓ 已写入 {GATES.relative_to(ROOT)}")

    if not args.no_bump:
        # bump dataVersion：不然 App 比对新旧版本号时会认为「无变化」，
        # 热更新不下发（data_sync.dart 第二层判断）。
        import subprocess
        r = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "bump_data_version.py")],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        tail = [l for l in (r.stdout or "").splitlines() if "✓" in l or "新的" in l]
        print("\n版本号：")
        for l in tail:
            print(f"  {l.strip()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
