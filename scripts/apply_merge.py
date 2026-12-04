#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""apply_merge.py — 按 dedup 报告合并参考文献条目并同步正文引用。

在去重（dedup.py）与重排（renumber.py）之间执行：
  1. 读取 dedup-report.json 中的合并组，把被合并条目（loser）的正文引用
     重定向到保留条目（survivor），同一文献在正文多处引用回链到同一条目；
  2. 从文末列表中删除 loser 条目，survivor 条目文本原样保留；
  3. 写出 manuscript.merged.md 供 renumber.py 重排编号。

安全规则：
  * 参考文献存在重号（同一编号多条不同内容）时拒绝合并：不写任何稿件，
    把冲突编号写入 merge-log.json 并以退出码 1 结束——重号下按编号
    合并/删条会静默丢失条目，必须先修复编号（renumber.py --check 可定位）；
  * need_confirm=true 的组默认不合并，除非用 --approve 显式给出组序号
    （组序号即 dedup 报告 groups 数组中的 0 基下标）；
  * conflicting_dois_unmerged（题名相近但 DOI 不同）永不合并；
  * 组内成员 id 不是数字编号（BibTeX 键）时跳过该组并记入日志——
    本脚本只处理 "[n] " 数字编号列表，bib 文献库请先转成编号列表。

用法:
  python3 apply_merge.py --manuscript 稿件.md --dedup-report dedup-report.json \
      --out-dir 目录 [--approve 0,2] [--refs-heading 参考文献]
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import renumber  # noqa: E402  (MARKER_RE / split_manuscript / parse_entries / parse_marker / compress)
from dedup import analyze, numbered_fingerprint, parse_lines


def find_duplicate_numbers(entry_order, entries):
    """重号（同一编号多条不同内容）清单；parse_entries 按编号覆盖，需从
    entry_order 的重复出现检出。"""
    counts = Counter(entry_order)
    conflicts = []
    for num, count in sorted(counts.items()):
        if count > 1:
            conflicts.append({"id": num, "occurrences": count,
                              "note": "同一编号出现 %d 次，按编号覆盖会丢失 %d 条"
                                      % (count, count - 1)})
    return conflicts


def build_redirect(report, approve):
    """Return (redirect {loser_old: survivor_old}, applied, skipped)."""
    redirect, applied, skipped = {}, [], []
    for idx, group in enumerate(report.get("groups", [])):
        survivor = str(group.get("survivor", ""))
        members = [str(m["id"]) for m in group.get("members", [])]
        losers = [m for m in members if m != survivor]
        if not survivor or not losers:
            continue
        if group.get("need_confirm") and idx not in approve:
            skipped.append({"group_index": idx, "members": members,
                            "reason": "need_confirm=true，未在 --approve 中确认"})
            continue
        if not all(m.isdigit() for m in members):
            skipped.append({"group_index": idx, "members": members,
                            "reason": "成员 id 不是数字编号（疑似 BibTeX 键），跳过"})
            continue
        for loser in losers:
            redirect[int(loser)] = int(survivor)
        applied.append({"group_index": idx, "survivor": survivor,
                        "merged": losers, "basis": group.get("basis", [])})
    return redirect, applied, skipped


def resolve(redirect, n):
    """Transitively resolve loser -> survivor (defensive; groups are disjoint)."""
    seen = set()
    while n in redirect and n not in seen:
        seen.add(n)
        n = redirect[n]
    return n


def rewrite_markers(text, redirect):
    def repl(m):
        if m.group("cite") is None:
            return m.group(0)
        nums = renumber.parse_marker(m.group("cite"))
        if not nums:
            return m.group(0)
        mapped = []
        for n in nums:
            r = resolve(redirect, n)
            if r not in mapped:
                mapped.append(r)
        return renumber.compress(mapped)
    return renumber.MARKER_RE.sub(repl, text)


def check_report(report, current, applied):
    fingerprint = report.get("numbered_entries_sha256")
    if fingerprint is not None and fingerprint != numbered_fingerprint(current):
        return "去重报告对应的编号或题录文本已变化，请对当前文稿的文献表重跑去重。"
    if not applied:
        return None
    live_groups = analyze(current)["groups"]

    def signature(group):
        return (str(group.get("survivor")), tuple(sorted(group.get("basis", []))),
                group.get("need_confirm"), tuple(sorted(json.dumps(member, sort_keys=True, ensure_ascii=False)
                                                       for member in group.get("members", []))))

    available = {signature(group) for group in live_groups}
    requested = [signature(report["groups"][item["group_index"]]) for item in applied]
    if len(requested) != len(set(requested)) or any(group not in available for group in requested):
        return "当前题录无法复现报告中要执行的合并组，请重跑去重并复核。"
    return None


def main():
    ap = argparse.ArgumentParser(description="按 dedup 报告合并条目并同步正文引用")
    ap.add_argument("--manuscript", required=True)
    ap.add_argument("--dedup-report", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--approve", default="",
                    help="逗号分隔的组序号，确认合并 need_confirm 组")
    ap.add_argument("--refs-heading", default=None)
    args = ap.parse_args()

    inputs = {Path(path).resolve() for path in (args.manuscript, args.dedup_report)}
    if any((Path(args.out_dir) / name).resolve() in inputs for name in ("merge-log.json", "manuscript.merged.md")):
        ap.error("合并稿和日志路径不得覆盖输入")

    approve = {int(x) for x in args.approve.split(",") if x.strip()}
    with open(args.manuscript, encoding="utf-8-sig") as f:
        text = f.read()
    with open(args.dedup_report, encoding="utf-8") as f:
        report = json.load(f)

    redirect, applied, skipped = build_redirect(report, approve)
    if not redirect:
        print(json.dumps({"status": "nothing_to_merge", "skipped": skipped},
                         ensure_ascii=False))

    body, heading_line, refs_text, tail = renumber.split_manuscript(
        text, args.refs_heading)
    entries, entry_order = renumber.parse_entries(refs_text)

    # 重号拦截：按编号覆盖会静默丢条目，必须先修编号再合并。
    dup_conflicts = find_duplicate_numbers(entry_order, entries)
    if dup_conflicts:
        os.makedirs(args.out_dir, exist_ok=True)
        log = {
            "manuscript": os.path.abspath(args.manuscript),
            "status": "blocked_duplicate_numbers",
            "duplicate_number_conflicts": dup_conflicts,
            "action": "未执行合并、未改写稿件；请先运行 renumber.py --check 定位并修复编号，"
                      "再重新执行 dedup -> apply_merge -> renumber 流程。",
        }
        with open(os.path.join(args.out_dir, "merge-log.json"), "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=2)
        print(json.dumps({"status": "blocked",
                          "reason": "duplicate_number_conflicts",
                          "conflicts": dup_conflicts}, ensure_ascii=False))
        return 1

    report_issue = check_report(report, parse_lines(refs_text), applied)
    if report_issue:
        os.makedirs(args.out_dir, exist_ok=True)
        log = {"status": "blocked_stale_dedup_report", "reason": report_issue}
        with open(os.path.join(args.out_dir, "merge-log.json"), "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=2)
        print(json.dumps(log, ensure_ascii=False))
        return 1

    new_body = rewrite_markers(body, redirect)
    new_tail = rewrite_markers(tail, redirect)

    dropped = sorted(set(redirect) & set(entries))
    kept_lines = []
    for old in dict.fromkeys(entry_order):  # 去重号，保留首次出现
        if old in entries and old not in redirect:
            kept_lines.append("[%d] %s" % (old, entries[old]))
    new_refs = "\n".join(kept_lines)

    out_text = new_body
    if heading_line is not None:
        out_text += "\n\n" + heading_line + "\n\n" + new_refs + "\n"
    if tail:
        out_text += "\n" + new_tail + "\n"

    os.makedirs(args.out_dir, exist_ok=True)
    merged_path = os.path.join(args.out_dir, "manuscript.merged.md")
    with open(merged_path, "w", encoding="utf-8") as f:
        f.write(out_text)

    log = {
        "manuscript": os.path.abspath(args.manuscript),
        "redirect_loser_to_survivor": {str(k): v for k, v in sorted(redirect.items())},
        "applied_groups": applied,
        "skipped_groups": skipped,
        "dropped_entries": dropped,
        "merged_manuscript": os.path.abspath(merged_path),
        "next_step": "python3 renumber.py --manuscript %s --out-dir <dir>" % merged_path,
    }
    with open(os.path.join(args.out_dir, "merge-log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "merged_groups": len(applied),
                      "dropped_entries": dropped,
                      "skipped": len(skipped)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
