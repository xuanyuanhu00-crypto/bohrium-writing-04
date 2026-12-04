#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""renumber.py — 顺序编码制引用编号重排与一致性检查（GB/T 7714 数字编号）。

用法:
  python3 renumber.py --manuscript 稿件.md --out-dir 输出目录 [--check] [--refs-heading 参考文献]

行为:
  1. 扫描正文中所有 [n]、[n,m]、[n-m] 引用标记，按首次出现顺序赋新编号；
  2. 同步重排文末参考文献列表（[n] 前缀）；
  3. 输出 old→new 映射、正文未引用条目、正文引用但列表缺失条目；
  4. --check 模式只体检不改写，仍以 JSON 报告上述问题。

输出文件（--out-dir 下）:
  manuscript.renumbered.md   改写后稿件（check 模式不生成）
  references.renumbered.md   重排后参考文献列表（check 模式不生成）
  renumber-log.json          映射与问题清单

仅依赖标准库。编号压缩规则：3 个及以上连续编号写作 [a-b]，两个连续写作 [a,b]。
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

MARKER_RE = re.compile(
    r"^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n[\s\S]*?^ {0,3}(?P=fence)[ \t]*(?:\n|$)"
    r"|(?P<inline>`+)[^\n]*?(?P=inline)(?!`)"
    r"|(?<!\\)\[(?P<cite>\d+(?:\s*[,，\-–—]\s*\d+)*)\](?!\(|:)", re.M
)
HEADING_RE = re.compile(
    r"^\s{0,3}(?:#{1,6}\s*)?(参考文献|References|REFERENCES|Bibliography|BIBLIOGRAPHY)\s*[:：]?\s*$"
)
ENTRY_RE = re.compile(r"^\s*\[(\d+)\]\s*(.*)$")
NEXT_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+\S")


def parse_marker(inner):
    """'1,3-5' -> [1,3,4,5]"""
    nums = []
    for part in re.split(r"[,，]", inner):
        part = part.strip()
        if not part:
            continue
        rng = re.split(r"[-–—]", part)
        try:
            if len(rng) == 2:
                a, b = int(rng[0]), int(rng[1])
                nums.extend(range(a, b + 1) if a <= b else [a])
            else:
                nums.append(int(rng[0]))
        except ValueError:
            continue
    return nums


def compress(nums):
    """[1,2,3,5] -> '[1-3,5]'；两个连续编号保持 [a,b]。"""
    nums = sorted(dict.fromkeys(nums))
    out, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        if j - i >= 2:
            out.append("%d-%d" % (nums[i], nums[j]))
        else:
            out.extend(str(n) for n in nums[i : j + 1])
        i = j + 1
    return "[" + ",".join(out) + "]"


def split_manuscript(text, heading=None):
    """保留参考文献之后的非文献章节。"""
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        probe = line
        if heading:
            probe = re.sub(r"^\s{0,3}#{1,6}\s*", "", line).strip().strip("：:")
        if (probe == heading if heading else HEADING_RE.match(line)):
            level = NEXT_HEADING_RE.match(line)
            max_depth = len(level[1]) if level else 6
            end = next((i for i in range(idx + 1, len(lines))
                        if (m := NEXT_HEADING_RE.match(lines[i])) and len(m[1]) <= max_depth), len(lines))
            return "\n".join(lines[:idx]), line, "\n".join(lines[idx + 1:end]), "\n".join(lines[end:])
    return text, None, "", ""


def parse_entries(refs_text):
    """解析 [n] 开头的条目，续行并入上一条。返回 {old_num: text} 与出现顺序。"""
    entries, order, cur = {}, [], None
    for line in refs_text.splitlines():
        m = ENTRY_RE.match(line)
        if m:
            cur = int(m.group(1))
            entries[cur] = m.group(2).strip()
            order.append(cur)
        elif cur is not None and line.strip():
            entries[cur] += " " + line.strip()
    return entries, order


def main():
    ap = argparse.ArgumentParser(description="顺序编码制引用重排与检查")
    ap.add_argument("--manuscript", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--refs-heading", default=None, help="自定义参考文献节标题")
    ap.add_argument("--check", action="store_true", help="只体检不改写")
    args = ap.parse_args()

    with open(args.manuscript, encoding="utf-8-sig") as f:
        text = f.read()

    body, heading_line, refs_text, tail = split_manuscript(text, args.refs_heading)
    entries, entry_order = parse_entries(refs_text)

    mapping = {}
    nxt = [1]

    def repl(m):
        if m.group("cite") is None:
            return m.group(0)
        nums = parse_marker(m.group("cite"))
        if not nums:
            return m.group(0)
        for n in nums:
            if n not in mapping:
                mapping[n] = nxt[0]
                nxt[0] += 1
        return compress([mapping[n] for n in nums])

    new_body = MARKER_RE.sub(repl, body)
    new_tail = MARKER_RE.sub(repl, tail)

    cited = set(mapping)
    uncited = [n for n in entry_order if n not in cited]
    missing_in_refs = sorted(n for n in cited if n not in entries)
    duplicates = sorted(n for n, count in Counter(entry_order).items() if count > 1)

    # 未被引用的条目按原顺序接续编号，保留在列表中并如实报告
    for n in dict.fromkeys(uncited):
        mapping[n] = nxt[0]
        nxt[0] += 1

    log = {
        "manuscript": os.path.abspath(args.manuscript),
        "check_only": bool(args.check),
        "old_to_new": {str(k): mapping[k] for k in sorted(mapping)},
        "uncited_entries": uncited,
        "missing_in_refs": missing_in_refs,
        "duplicate_entries": duplicates,
        "out_of_sequence": (list(entry_order) != list(range(1, len(entry_order) + 1))
                            or any(n != mapping[n] for n in cited)),
        "entry_count": len(entries),
        "citation_marker_count": len(cited),
        "problems": [],
    }
    if missing_in_refs:
        log["problems"].append(
            "正文引用 %s 在参考文献列表中无对应条目" % missing_in_refs
        )
    if duplicates:
        log["problems"].append("参考文献编号重复：%s" % duplicates)
    if args.check and log["out_of_sequence"]:
        log["problems"].append("参考文献编号不连续或与正文首次出现顺序不一致")
    if uncited:
        log["problems"].append("条目 %s 未被正文引用" % uncited)

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "renumber-log.json"), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=2)

    invalid = bool(missing_in_refs or duplicates or (args.check and log["out_of_sequence"]))
    if not args.check and not invalid:
        new_refs_lines = []
        for old in sorted(mapping, key=lambda k: mapping[k]):
            if old in entries:
                new_refs_lines.append("[%d] %s" % (mapping[old], entries[old]))
        new_refs = "\n".join(new_refs_lines)

        with open(os.path.join(args.out_dir, "references.renumbered.md"), "w", encoding="utf-8") as f:
            f.write(new_refs + "\n")
        out_text = new_body
        if heading_line is not None:
            out_text += "\n\n" + heading_line + "\n\n" + new_refs + "\n"
        if tail:
            out_text += "\n" + new_tail + "\n"
        with open(os.path.join(args.out_dir, "manuscript.renumbered.md"), "w", encoding="utf-8") as f:
            f.write(out_text)

    print(json.dumps({"status": "needs_review" if invalid else "ok", "problems": log["problems"]}, ensure_ascii=False))
    return 1 if invalid else 0


if __name__ == "__main__":
    sys.exit(main())
