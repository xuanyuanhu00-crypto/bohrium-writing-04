# -*- coding: utf-8 -*-
"""writing-04 全流程回归：dedup -> apply_merge -> renumber。

覆盖任务要求的验收点：
  * 首次引用顺序决定新编号；
  * 相同 DOI / 同题名（预印本-正式版）合并后，正文两处引用回链到同一条目；
  * 同题名不同 DOI 的两条保持分开，正文编号互不混同；
  * 范围引用 [2-4] 展开后正确重排并压缩；
  * 参考文献之后的附录引用同步编号；
  * 反例：悬空引用 [9] 与重号条目都必须检出且不改写稿件。

运行：python -m pytest tests/ -v   （仅依赖标准库）
"""
import json
import os
import re
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

from w04_fixture import build_manuscript, extract_refs  # noqa: E402


def run_script(name, *argv):
    cmd = [sys.executable, os.path.join(SCRIPTS, name)] + [str(a) for a in argv]
    return subprocess.run(cmd, capture_output=True, text=True)


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def full_flow(tmp_path, **fixture_kw):
    """跑完整 dedup -> apply_merge -> renumber 流程，返回各步产物路径。"""
    ms = build_manuscript(tmp_path / "manuscript.md", **fixture_kw)
    refs = extract_refs(ms, tmp_path / "refs.txt")
    work = tmp_path / "work"

    p1 = run_script("dedup.py", refs, "--out", tmp_path / "dedup-report.json")
    assert p1.returncode == 0, p1.stderr

    p2 = run_script("apply_merge.py", "--manuscript", ms,
                    "--dedup-report", tmp_path / "dedup-report.json",
                    "--out-dir", work)
    assert p2.returncode == 0, p2.stderr

    p3 = run_script("renumber.py", "--manuscript", work / "manuscript.merged.md",
                    "--out-dir", work)
    return {"dedup": load_json(tmp_path / "dedup-report.json"),
            "merge": load_json(work / "merge-log.json"),
            "renumber": load_json(work / "renumber-log.json"),
            "procs": (p1, p2, p3), "work": work}


def test_full_flow_correct_case(tmp_path):
    r = full_flow(tmp_path)
    p1, p2, p3 = r["procs"]
    assert p3.returncode == 0, p3.stdout

    # --- 合并：预印本 [5] 并入正式版 [6]，保留正式版 ---
    assert r["merge"]["redirect_loser_to_survivor"] == {"5": 6}
    assert r["merge"]["dropped_entries"] == [5]

    # --- 同题名不同 DOI 保持分开 ---
    conflict_ids = [{c["a"], c["b"]} for c in
                    r["dedup"]["conflicting_dois_unmerged"]]
    assert {"7", "8"} in conflict_ids
    for g in r["dedup"]["groups"]:
        ids = {m["id"] for m in g["members"]}
        assert ids != {"7", "8"}, "不同 DOI 的条目不得合并"

    # --- 旧→新映射：首次出现顺序 3,1,2,4,6,8,7 ---
    m = {int(k): v for k, v in r["renumber"]["old_to_new"].items()}
    assert (m[3], m[1], m[2], m[4], m[6], m[8], m[7]) == (1, 2, 3, 4, 5, 6, 7)
    assert 5 not in m, "被合并的 loser 不应出现在映射中"

    final = (r["work"] / "manuscript.renumbered.md").read_text(encoding="utf-8")
    refs_final = (r["work"] / "references.renumbered.md").read_text(
        encoding="utf-8")

    # --- 正文编号同步：预印本与正式版两处引用回链到同一条目 ---
    assert "预印本结果[5]与其正式发表版本[6]" not in final
    assert re.search(r"预印本结果\[5\]与其正式发表版本\[5\]", final), \
        "两处引用必须回链到同一新编号"

    # --- 范围引用展开后重排压缩：正文 [2-4] 旧号 -> 新号 {3,1,4}；
    #     按规则仅 3 个及以上连续编号压缩为 [a-b]，故为 [1,3,4] ---
    assert re.search(r"综述性比较见\[1,3,4\]", final)

    # --- 同题名不同 DOI：两个新编号不同，条目各自保留 ---
    assert re.search(r"不同工作的一篇\[6\]与另一篇\[7\]", final)
    assert len(re.findall(r"Quantum dots for photovoltaics", refs_final)) == 2

    # --- 合并后列表只剩 7 条，预印本条目已移除 ---
    assert "arxiv.org/abs/2403.01234" not in refs_final
    assert len(re.findall(r"^\[\d+\]", refs_final, re.M)) == 7

    # --- 附录（参考文献之后）引用同步 ---
    appendix = final.split("## 附录", 1)[1]
    assert "[2]" not in appendix and "[6]" not in appendix
    assert re.search(r"实验细节\[3\]", appendix)
    assert re.search(r"正式版本\[5\]", appendix)

    # --- 终检：成品自身 --check 应通过 ---
    p4 = run_script("renumber.py", "--manuscript",
                    r["work"] / "manuscript.renumbered.md",
                    "--out-dir", tmp_path / "recheck", "--check")
    assert p4.returncode == 0, p4.stdout


def test_dangling_citation_detected_and_not_rewritten(tmp_path):
    ms = build_manuscript(tmp_path / "m.md", dangling=True)
    work = tmp_path / "work"
    p = run_script("renumber.py", "--manuscript", ms, "--out-dir", work)
    assert p.returncode == 1
    log = load_json(work / "renumber-log.json")
    assert log["missing_in_refs"] == [9]
    assert not (work / "manuscript.renumbered.md").exists(), \
        "存在悬空引用时不得改写稿件"


def test_duplicate_entry_numbers_detected(tmp_path):
    ms = build_manuscript(tmp_path / "m.md", duplicate_numbers=True)
    work = tmp_path / "work"
    p = run_script("renumber.py", "--manuscript", ms, "--out-dir", work)
    assert p.returncode == 1
    log = load_json(work / "renumber-log.json")
    assert log["duplicate_entries"] == [3]
    assert not (work / "manuscript.renumbered.md").exists()


def test_duplicate_numbers_block_full_flow(tmp_path):
    """重号（同号不同条目）必须在 dedup 报告、apply_merge 拦截、renumber 检出
    三处都被记录，且任何一步不得改写稿件丢条目。"""
    ms = build_manuscript(tmp_path / "m.md", duplicate_numbers=True)
    refs = extract_refs(ms, tmp_path / "refs.txt")

    # 1) dedup 必须报告编号冲突（而非把它当作可合并重复或静默忽略）
    p1 = run_script("dedup.py", refs, "--out", tmp_path / "dedup-report.json")
    assert p1.returncode == 0, p1.stderr
    report = load_json(tmp_path / "dedup-report.json")
    assert report["duplicate_number_conflicts"], \
        "dedup 必须报告 duplicate_number_conflicts"
    assert report["duplicate_number_conflicts"][0]["id"] == "3"

    # 2) apply_merge 必须拦截：退出码 1、日志记录冲突、不写 merged 稿件
    work = tmp_path / "work"
    p2 = run_script("apply_merge.py", "--manuscript", ms,
                    "--dedup-report", tmp_path / "dedup-report.json",
                    "--out-dir", work)
    assert p2.returncode == 1, p2.stdout
    log = load_json(work / "merge-log.json")
    assert log["status"] == "blocked_duplicate_numbers"
    assert not (work / "manuscript.merged.md").exists(), \
        "重号未修复时不得写出合并稿（历史上此步会静默丢失第一条 [3]）"

    # 3) renumber 对同一稿件必须检出重号且不改写
    p3 = run_script("renumber.py", "--manuscript", ms, "--out-dir", work)
    assert p3.returncode == 1
    rn = load_json(work / "renumber-log.json")
    assert rn["duplicate_entries"] == [3]
    assert not (work / "manuscript.renumbered.md").exists()

    # 原稿件保持完整：两条 [3] 都还在
    original = ms.read_text(encoding="utf-8")
    assert original.count("\n[3] ") == 2 or original.startswith("[3]"), \
        "稿件内容不得被流程改动"


def test_correct_flow_reports_no_duplicate_conflicts(tmp_path):
    """正常稿件的重号拦截不得误触发，dedup 报告为空列表，全流程照常通过。"""
    r = full_flow(tmp_path)
    p1, p2, p3 = r["procs"]
    assert p1.returncode == 0 and p2.returncode == 0 and p3.returncode == 0
    assert r["dedup"]["duplicate_number_conflicts"] == []


def test_need_confirm_group_not_merged_without_approval(tmp_path):
    """dedup 的 need_confirm 组在未经 --approve 时不得被 apply_merge 合并。"""
    ms = build_manuscript(tmp_path / "manuscript.md")
    refs = extract_refs(ms, tmp_path / "refs.txt")
    report = {"groups": [{"survivor": "2",
                          "members": [{"id": "2"}, {"id": "4"}],
                          "basis": ["fuzzy_surname_year"],
                          "need_confirm": True}],
              "conflicting_dois_unmerged": []}
    rep_path = tmp_path / "dedup-report.json"
    rep_path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    work = tmp_path / "work"
    p = run_script("apply_merge.py", "--manuscript", ms,
                   "--dedup-report", rep_path, "--out-dir", work)
    assert p.returncode == 0
    log = load_json(work / "merge-log.json")
    assert log["redirect_loser_to_survivor"] == {}
    assert log["skipped_groups"], "need_confirm 组必须挂起并记录"
def test_crossref_snapshot_separates_doi_resolution_metadata_and_version(tmp_path):
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts" / "verify.py"
    refs, snapshot, report = (tmp_path / name for name in ("refs.md", "crossref.json", "verify.json"))
    refs.write_text("[1] Smith. Stable intervals for comparison[J]. Correct Journal, 2024. DOI: 10.1234/article\n"
                    "[2] Smith. Stable intervals for comparison[J]. Wrong Journal, 2024. DOI: 10.1234/article\n"
                    "[3] DOI: 10.1234/article\n", encoding="utf-8")
    snapshot.write_text(json.dumps({"10.1234/article": {
        "DOI": "10.1234/article", "title": ["Stable intervals for comparison"],
        "container-title": ["Correct Journal"], "published-online": {"date-parts": [[2024]]},
        "relation": {"has-preprint": [{"id-type": "doi", "id": "10.1234/preprint"}]},
    }}), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(script), str(refs), "--crossref-records", str(snapshot), "--out", str(report)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    rows = json.loads(report.read_text(encoding="utf-8"))["results"]
    assert [row["status"] for row in rows] == ["verified", "metadata_mismatch", "doi_resolves_unchecked"]
    assert rows[1]["checks"]["container"] == "mismatch"
    assert rows[0]["version_links"] == [{"relation": "has-preprint", "doi": "10.1234/preprint"}]
    assert rows[0]["metadata_source"] == "crossref_snapshot"


def test_stale_dedup_report_cannot_redirect_a_reference_after_its_number_is_reused(tmp_path):
    draft = tmp_path / "draft.md"
    refs = tmp_path / "refs.md"
    report = tmp_path / "dedup.json"
    study = "Wang L. Effect of heating temperature[J]. Materials, 2024. DOI: 10.1234/temperature."
    refs.write_text(f"[1] {study}\n[2] {study}\n", encoding="utf-8")
    assert run_script("dedup.py", refs, "--out", report).returncode == 0
    source = (f"# 正文\n\n讨论压力[2]。讨论温度[1]。\n\n## 参考文献\n[1] {study}\n"
              "[2] Chen J. Effect of pressure[J]. Materials, 2025. DOI: 10.1234/pressure.\n")
    draft.write_text(source, encoding="utf-8")
    out = tmp_path / "out"
    failure = run_script("apply_merge.py", "--manuscript", draft, "--dedup-report", report, "--out-dir", out)
    assert failure.returncode == 1, failure.stderr
    assert load_json(out / "merge-log.json")["status"] == "blocked_stale_dedup_report"
    assert not (out / "manuscript.merged.md").exists()
    assert draft.read_text(encoding="utf-8") == source
    legacy = load_json(report)
    del legacy["numbered_entries_sha256"]
    report.write_text(json.dumps(legacy), encoding="utf-8")
    assert run_script("apply_merge.py", "--manuscript", draft, "--dedup-report", report, "--out-dir", out).returncode == 1
def test_final_markdown_evidence_uses_current_bibliography_and_actual_source(tmp_path):
    from pathlib import Path
    import json
    import subprocess
    import sys

    script = Path(__file__).resolve().parents[1] / "scripts" / "audit_manuscript.py"
    manuscript, ledger, report = (tmp_path / name for name in ("draft.md", "ledger.json", "report.json"))
    manuscript.write_text("A reported a value[1].\n\n## References\n\n[1] Study A. DOI: 10.1000/a\n"
                          "\n## Appendix\n\nThe value was checked[1].\n", encoding="utf-8")
    source = tmp_path / "paper.txt"
    source.write_text("DOI: 10.1000/\na\nThe value was measured with a comparator.\n", encoding="utf-8")
    args = [sys.executable, str(script), "--manuscript", str(manuscript), "--output", str(report)]
    subprocess.run(args, check=True)
    points = json.loads(report.read_text(encoding="utf-8"))["citations"]
    assert [point["line"] for point in points] == [1, 9]
    rows = [{**point, "claim": point["text_before_marker"], "decision": "supported", "source": source.name,
             "start_line": 3, "end_line": 3, "quote": "The value was measured with a comparator."} for point in points]
    command = [*args, "--ledger", str(ledger), "--sources", str(tmp_path)]
    ledger.write_text(json.dumps(rows), encoding="utf-8")
    subprocess.run(command, check=True)
    source.write_text("DOI: 10.1000/\nb\nThe value was measured with a comparator.\n", encoding="utf-8")
    assert subprocess.run(command).returncode == 1
    assert "cited DOI" in json.loads(report.read_text(encoding="utf-8"))["citations"][0]["issue"]
