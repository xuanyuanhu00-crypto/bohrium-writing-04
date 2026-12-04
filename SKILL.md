---
name: reference-citation-manager
description: 中文学术稿件的参考文献与引用管理。当任务涉及在稿件中插入或定位引用、顺序编码制编号重排与交叉引用同步、重复文献条目合并、BibTeX/RIS/CNKI 导出格式向 GB/T 7714—2015 的转换、参考文献真实性与元数据核验、正文论断与所引文献逐句一致性检查时使用。Trigger on citation insertion/positioning, numeric citation renumbering, bibliography deduplication, GB/T 7714 or APA format conversion, DOI/Crossref verification, and claim–citation consistency checks.
---

# 参考文献与引用管理

## 一、适用范围与能力边界

本 Skill 面向**顺序编码制（数字上标/方括号）学术稿件**的引用整理，覆盖五类动作，可单独或组合执行：

1. **引用插入与定位**：识别需要来源支撑的论断句，把引用插到被支撑的那句话之后（而非段末或图注旁），处理一句多引与多句一引。
2. **编号更新**：插入、删除、调序后按正文首次出现顺序重排编号，同步文末列表序号，保证连续、无重号。
3. **文献去重**：合并同一文献的中英文题名、预印本与正式版、不同数据库导出重复，给出可解释合并判据；同作者同年不同文献不误合并。
4. **格式转换**：BibTeX、RIS 或纯文本条目 → GB/T 7714—2015 著录格式，保留 DOI、卷期页、文献类型标识。
5. **来源核验与一致性**：DOI 解析核验条目真实性与元数据；逐句判定正文论断与所引文献是否对应，标记证据不足的句子。

不适用范围：著者—出版年制（APA/Harvard）正文体例的完整重排仅作有限支持；无法联网时核验降级为离线检查并如实标注。

## 二、运行契约（必须遵守）

- **输入**：`/input/task.md`（含任务要求与 `output_contract` 字段定义）、`/input/case.json`（含 `case_id`）以及案例随附的稿件、文献库、PDF 原文等。先读实际文件，**不得凭文件名或领域标签臆测内容**。
- **工作区**：一切中间文件写入 `/app/work`；先把原始稿件与文献库**原样复制**到 `/app/work/snapshot/` 作为回溯快照。
- **最终产物**：写入 `/app/output/`，至少包含：
  - `result.json`：含 `case_id` 及 `output_contract` 声明的**全部原始字段**，字段名与契约保持一致；
  - 可继续编辑的稿件成品（与输入同格式，Markdown/Word/LaTeX 均可编辑）；
  - 同步后的参考文献列表；
  - `fact-source-mapping.md`：事实、数字、引用与来源/修改记录的逐条映射；
  - 若产出 Office 类文件，附真实渲染的 PDF/PNG 预览。
- **预算**：64 次模型请求、900 秒。**开始后先写一版诚实的部分结果（result.json 骨架 + 已完成部分），再逐步改进**，避免超时无产出。
- **诚实标注**：材料缺失、无法判断、运行失败分别说明；不编造文献条目、DOI、核验结果或软件状态。

## 三、工具脚本（仅依赖 Python 3 标准库）

设 Skill 安装目录为 `$SKILL_DIR`（通常为 `/skills/weekly-skill`，以 SKILL.md 实际所在目录为准）。所有脚本 `python3` 直接运行，`--help` 查看参数。

| 脚本 | 用途 | 关键输出 |
|-|-|-|
| `scripts/renumber.py` | 按首次出现顺序重排 `[n]` 编号并同步文末列表；`--check` 仅体检不改写 | 改写稿、重排列表、`renumber-log.json`（old→new 映射、未引用条目、缺失条目） |
| `scripts/dedup.py` | 文献去重：DOI 精确 → 规范化题名精确 → 同姓同年模糊匹配；题名相近但 DOI 不同的条目拒绝合并并记入 `conflicting_dois_unmerged` | `dedup-report.json`：合并组、判据、推荐保留条目、需人工确认对 |
| `scripts/apply_merge.py` | 按 dedup 报告执行合并：被合并条目的正文引用重定向到保留条目（同一条目回链），文末列表删重；`need_confirm` 组须 `--approve` 显式确认；检测到重号（同一编号多条不同内容）时拒绝合并并以退出码 1 结束，不改写稿件 | `manuscript.merged.md` + `merge-log.json`（loser→survivor 映射、挂起组、重号拦截记录） |
| `scripts/format_gbt7714.py` | BibTeX/RIS → GB/T 7714—2015 著录条目 | 格式化条目文件 + 字段缺失警告 |
| `scripts/verify.py` | 经 Crossref 逐项比较 DOI、题名、年份和载体，记录明确登记的版本关系 | `verify-report.json`，含题录检查结果、来源和版本关系 |

规则文档（执行前先读对应一篇）：

- `references/insertion-rules.md` — 论断句识别特征与插入位置规则；
- `references/dedup-rules.md` — 去重判据、合并优先级与禁合并情形；
- `references/gbt7714-templates.md` — GB/T 7714—2015 各类型著录模板与标点规则；
- `references/verification-checklist.md` — 逐句一致性核对清单与标注约定。

## 四、标准流程

### 阶段 0：契约与材料确认
1. 读 `/input/task.md` 与 `/input/case.json`，记录 `case_id`、要求的动作子集、目标规范、`output_contract` 字段列表。
2. 列出全部输入文件，复制快照至 `/app/work/snapshot/`。PDF 用 pdftotext/平台解析工具读取，不假设其内容。
3. 在 `/app/output/result.json` 写入骨架（`case_id`、`status:"in_progress"`、output_contract 各字段占位）。

### 阶段 1：体检（不改写）
```bash
python3 $SKILL_DIR/scripts/renumber.py --check --manuscript <稿件> --out-dir /app/work/check
python3 $SKILL_DIR/scripts/dedup.py <文献库文件> --out /app/work/check/dedup-report.json
```
记录：编号是否乱序/断号/重号、未引用条目、缺失条目、疑似重复组。
**重号拦截**：参考文献出现"同一编号多条不同内容"时，`dedup.py` 报告的
`duplicate_number_conflicts` 列出冲突条目，`renumber.py --check` 以非零退出；
此状态下**禁止**执行合并或重排改写——按编号覆盖会静默丢失条目。
先在稿件中人工修复编号，再重新体检。

### 阶段 2：按任务执行
- 先核对任务点名的引文、重复项和格式。把每处关键论断绑定到能支持它的原句与页段；另记录 DOI、题名和版本的身份核对。仅拿到题录时标明核对范围，保留正文支持待确认项。
- **插入/定位**：依 `insertion-rules.md` 逐句扫描论断句（含具体数字、比较级、"表明/证明/优于"、方法引述等特征），将 `[n]` 插入被支撑句末尾标点之前；一句多引用 `[1,3]` 或 `[1-3]`；同一文献支撑多句时多处标注。插入来源必须来自给定文献库；库中无合适来源时在句末标注 `【待确认：该论断在文献库中无可用来源】`，**不编造条目**。
- **重排**：运行 `renumber.py`（非 check 模式），产出改写稿、新列表与映射日志。
- 初检 `--check` 的退出码 1 表示有缺项、重号或首次出现顺序错误。先按日志修复。重号或悬空引用未处理时，重排命令只写报告，保留原稿继续核对。
- **去重**：依 `dedup.py` 报告与 `dedup-rules.md` 判定合并组，每组在修改记录中写明合并判据（doi_exact / title_exact / fuzzy_surname_year）与保留理由；`need_confirm=true` 的对保持两条并标注待人工确认。判定后用 `apply_merge.py` 执行合并：被合并条目的正文引用全部重定向到保留条目（同一文献多处引用回链同一条目），文末列表删重；`need_confirm` 组只在 `--approve` 显式给出组序号时才合并。**合并后必须重跑 `renumber.py`**，使正文编号与列表按首次出现顺序重排。
- `conflicting_dois_unmerged` 单独列出题名相近但 DOI 不同的条目，`apply_merge.py` 永不合并它们。核对版本与原始来源，挂起未确认的合并，保留各自的正文引用。
- 用当前稿件的编号文献表产生合并报告。装配时复核题录指纹和每个拟执行的合并组；如果中途换过文献、改过编号或报告与文献表无法复现，日志会拦截并要求重跑去重。合并成功后再重排，在最终稿核对正文和附录的实际引用去向。
- **转换**：`format_gbt7714.py` 生成条目；对照 `gbt7714-templates.md` 人工复核类型标识、卷期页、DOI、中英文作者格式；字段缺失按模板规则处理并在日志注明。
- **核验**：`verify.py` 在线核验。`doi_resolves_unchecked` 表示 DOI 能解析且本地题名未能提取，需要补核；`metadata_mismatch` 和 `metadata_incomplete` 逐项回看题录。`network_unavailable` 时保留未核验状态，可用 `--crossref-records` 复跑已有的登记记录快照，注明是快照。若显示 `version_links`，先查清稿件实际引用的是哪一版本，保留不同 DOI 的版本关系。正文的论断仍须回到被引版本的具体位置核实。

### 阶段 3：正文—文献一致性核对
依 `verification-checklist.md` 对每个引用点逐句判定：论断主题与被引文献主题、结论是否匹配；不匹配或证据不足的句子在稿件中以 `【来源不足：…】` 标注，并写入 result.json 的 uncertainty。

### 阶段 4：产出与自查
1. 写出最终稿件、参考文献列表、`fact-source-mapping.md`（每处引用点：正文句子 → 条目编号 → 匹配依据；每处改动：改前 → 改后 → 理由）。
2. 更新 `result.json`：`status` 取 `success / partial / failed`，`partial` 必须写明未完成项与原因；附 `change_records`、`uncertainty`、`sources`。
3. 终检：重跑 `renumber.py --check` 应无断号重号；`dedup.py` 应无确定重复组；所有 `【待确认】` 均已进入 uncertainty。
4. Markdown 成稿如要求逐项论断核验，运行 `scripts/audit_manuscript.py --manuscript <成稿> --output <引用位置.json>`，再逐处核对原文。复跑时加 `--ledger <证据数组.json> --sources <可回查的UTF-8源文本目录>`。引用位置、文末条目身份和引文必须一起通过。`decision: supported` 由阅读原文的判断填入。词句出现本身不足以说明语义支持，材料仅有题录时保留待核。

## 五、异常处理

| 异常 | 处置 |
|-|-|
| 文献库字段缺失（无年份/刊名/页码） | 按模板保留可得字段，日志注明缺失字段，不补造 |
| DOI 解析失败 / 无网络 | 状态记 `network_unavailable` 或 `doi_not_found`，降级离线检查，不声称已核验 |
| 条目歧义（疑似但不确定重复） | 保留两条 + `need_confirm` 标注，不强行合并 |
| 参考文献重号（同号多条不同内容） | dedup 记入 `duplicate_number_conflicts`，apply_merge 拦截退出；先修编号再继续流程 |
| 编号冲突（正文引号超出列表范围） | 记入 `missing_in_refs`，稿件中标注 `【待确认：引用 [n] 无对应条目】` |
| 稿件格式不支持（加密 PDF、损坏文件） | result.json 记 `failed`/`partial`，说明具体文件与错误 |
| 材料不足以下笔 | 保留原文，标注缺口，不新增材料外事实 |

## 六、最小调用示例

见 `examples/`：`example-input.md`（乱序引用 + 重复条目的稿件）、`example-refs.bib`（文献库）、`example-output.md`（整理后成品，**仅为接口示意，非正式案例结果**）。复现：

```bash
python3 $SKILL_DIR/scripts/renumber.py --manuscript examples/example-input.md --out-dir /tmp/demo
python3 $SKILL_DIR/scripts/dedup.py examples/example-refs.bib --out /tmp/demo/dedup.json
python3 $SKILL_DIR/scripts/format_gbt7714.py examples/example-refs.bib --out /tmp/demo/refs.md
```
