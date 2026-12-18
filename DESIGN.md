# DESIGN — ProofCron：带证明输出的时区感知 Cron 下一触发计算器

**赛道**：Precision（Code Olympics Winter Championship 2026）  
**文档性质**：开赛前设计规格；窗口内按本文实现，窗口前不写提交代码。  
**核查依据**：同目录 `CRITERIA.md`（brief 2026-12-17 版）。

---

## 0. 程序命名与一句话定位

| 项 | 决定 |
|---|---|
| 项目/包名 | `proofcron` |
| CLI 入口 | `python3 -m proofcron`（仓库根为包父目录，或 `src/` 布局见 §2.4） |
| 定位 | 解析 Unix 系 cron 表达式，在指定 IANA 时区下计算**严格正确**的下一触发时刻；可选 **explain**（可审计说明）与 **proof**（机器可验证的匹配见证）。 |

**为何选此题**：Precision 评委工作流是「干净 checkout → 一条命令跑测试 → 读测试 → 自带敌对输入」。Cron + DST 天然产生空、畸形、巨大、歧义四类输入；**差分 oracle**（独立暴力逐分钟扫描）与 **proof-carrying 输出** 直接把 Discipline Mastery / Innovation 变成可验证工件，而不是 README 空话。

---

## 1. 程序规格

### 1.1 CLI 总览

子命令：

| 子命令 | 作用 |
|---|---|
| `validate` | 仅解析与语义检查表达式，不计算 next |
| `next` | 从锚点开始求下一个（或第 n 个）触发时刻 |
| `explain` | 对某一候选时刻说明各字段为何匹配/为何不匹配；若请求 next 则附带「为何更早时刻不合格」 |
| `match` | 判断单一时刻是否匹配表达式（用于测试与评委手动探针） |

全局选项（所有子命令可用）：

| 选项 | 含义 | 默认 |
|---|---|---|
| `-h` / `--help` | 用法 | — |
| `-q` / `--quiet` | 抑制非错误提示（仍输出主结果或仍输出 JSON 时仅 JSON） | off |
| `--format text\|json` | 输出序列化 | `text` |
| `--version` | 打印版本与 Python 要求 | — |

**环境变量**（可选，便于脚本化；CLI 显式参数优先）：

- `PROOFCRON_TZ`：默认时区（仅当子命令未传 `--tz`）
- `PROOFCRON_DST_AMBIGUOUS=earlier\|later`：歧义时刻解析策略默认
- `PROOFCRON_DST_GAP=skip`：不存在本地时刻默认（固定为 skip，见 §1.4）

### 1.2 子命令接口细节

#### `proofcron validate EXPR`

- **参数**：`EXPR` 为一条 cron 表达式（含可选 `@` 别名）。
- **stdout**：`text` 模式下单行 `OK`；`json` 下 `{"status":"ok","fields":{...}}`（字段展开为规范化数值集合的摘要，非巨大 dump）。
- **stderr**：空（成功时）。
- **退出码**：`0` 成功；`2` 用法错误；`64` 表达式非法（`EX_USAGE`/`EX_DATAERR` 风格，见 §1.6）。

#### `proofcron next EXPR [--from ISO] [--tz ZONE] [--nth N] [--limit DURATION] [--proof]`

| 选项 | 含义 | 默认 |
|---|---|---|
| `--from` | 锚点时刻，ISO 8601；含偏移则固定该偏移，不含则配合 `--tz` 解释为本地墙钟再换算 | 当前 UTC 的 instant（实现时用 `datetime.now(timezone.utc)`，测试中可注入时钟） |
| `--tz` | IANA 时区名，如 `America/New_York` | `UTC` |
| `--nth` | 第 n 个严格晚于锚点的触发（`n>=1`） | `1` |
| `--limit` | 搜索上界：自锚点起最多向前扫多久仍无匹配则失败；语法 `4y`/`8y`/`730d` | `8y` |
| `--proof` | 在 JSON 中嵌入证明对象；text 模式附加人类可读小结 | off |

- **stdout**：
  - `text`：单行 ISO 8601 本地墙钟表示 + 括号内 `Instant UTC`（便于评委对照）。
  - `json`：`{"next":"...","instant_utc":"...","tz":"...","nth":1,"proof":{...}?}`
- **无匹配**：退出码 `65`（`EX_NO_MATCH`）；stderr 结构化错误（见 §1.6），说明已搜至 `--limit`。
- **退出码**：`0` 找到；`2` 用法；`64` 表达式/时区非法；`65` 限时内无触发；`66` 锚点/参数组合非法（如 nth=0）。

#### `proofcron explain EXPR --at ISO [--tz ZONE] [--why-not-earlier MINUTES]`

- **`--at`**：必填，待解释的候选时刻（ISO 8601）。
- **`--why-not-earlier`**：若匹配，额外检查 `(at - k minutes, at)` 内每一个分钟级候选（仅墙钟分钟粒度，与 cron 分辨率一致），列出**最晚的不匹配分钟**及原因（字段级）；上限默认 `1440` 分钟，可调；防止巨大输出时同时受 §1.5 约束。
- **stdout**：`text` 为多段说明；`json` 为字段数组 `{field, requirement, actual, matched, note}`。
- **退出码**：`0` 始终成功输出解释（即使判定不匹配）；`64` 表达式/时区/时刻非法。

#### `proofcron match EXPR --at ISO [--tz ZONE]`

- **stdout**：`text` 为 `true`/`false` 单行；`json` 为 `{"match":bool}`。
- **退出码**：`0` 成功执行判定；`64` 输入非法。

### 1.3 Cron 语法完整定义（本项目选用语义）

**表达式形态**（二选一）：

1. **五字段**：`minute hour dom month dow`（空格分隔，空白允许单个空格或制表符，首尾 trim）。
2. **六字段**：`second minute hour dom month dow`（秒字段启用；与五字段共用后五段语义）。
3. **`@alias`**：`@yearly`/`@annually`、`@monthly`、`@weekly`、`@daily`/`@midnight`、`@hourly`；等价表在 README 与解析器内常量定义。

**字段取值域**（闭区间整数，除非另述）：

| 字段 | 范围 | 特殊名 |
|---|---|---|
| second | 0–59 | — |
| minute | 0–59 | — |
| hour | 0–23 | — |
| dom | 1–31 | — |
| month | 1–12 | `JAN`–`DEC`（不区分大小写，解析为 1–12） |
| dow | 0–7 | `SUN`–`SAT`（0 与 7 均为周日；不区分大小写） |

**记号**（每字段独立）：

- `*`：全域。
- `?`：**不支持**（Quartz 专用；拒绝并报错 `unexpected '?'`，避免与 Unix 语义混淆；见 §3 敌例）。
- `a-b`：范围，要求 `a <= b`。
- `a-b/step`：从 `a` 到 `b`  inclusive，步长 `step >= 1`；若 `(b-a)` 非 step 整数倍，仍按「不超过 b」的算术序列（与 Vixie cron 一致）。
- `*/step`：等价于 `min-max/step`（min/max 取该字段全域）。
- `n,m,...`：列表；允许重复，内部规范化去重排序。
- **`L` / `W` / `#`**：**v1 不支持**（评审窗 72h 内优先保证 DST + OR 语义 + 证明正确）；README「未实现」清单明示；若时间有余量，**仅实现 `L` 于 dom**（当月最后一天）为可选增量，不得削弱测试门。

**DOM 与 DOW 组合语义（明确选用）**：

- 采用 **Vixie / POSIX 习惯**：当 **dom 与 dow 均非 `*`** 时，触发日为「**dom 匹配 ∪ dow 匹配**」（逻辑 OR，非 AND）。
- 当其中一者为 `*` 时，仅另一者约束日筛选。
- **理由**：`crontab(5)`、cronie、多数 Linux 调度器默认 OR；评委若熟悉 `man 5 crontab` 可预测；我们在 `explain` 中对 OR 分支逐条标注「因 dom」「因 dow」。

**秒字段**：

- **支持六字段**；五字段时秒视为 `0`。
- **理由**：Precision 可测边界（整分 vs 亚分）；与「逐分钟 oracle」并存时需声明秒级匹配的 oracle 扩展为逐步（§4）。

**输入规范化**：

- 字段数错误、越界、空字段、连续空格导致空 token → 精确字段索引报错。
- 整表达式字符长度上限 **512**（防巨大输入）；字段 token 数上限 **60**（防列表膨胀）。

### 1.4 时区与 DST 语义

**时区**：仅接受 IANA Time Zone Database 名称（`zoneinfo.ZoneInfo`）；拒绝固定偏移字符串如 `UTC+5`（除非未来显式扩展；v1 拒绝并提示使用 `Etc/GMT` 系列）。

**时刻表示**：

- 内部一律用 **timezone-aware UTC instant** 计算。
- 用户可见 `--from` / `next` 输出默认以 **目标时区墙钟** 表示，并附带 UTC instant。

**DST gap（本地不存在的时间）**：

- 策略名：`skip`（**唯一默认且 v1 固定**）：若 cron 落在 gap 内，该本地墙钟**不匹配**；`next` 搜索跨过 gap，**第一个存在的本地分钟**若匹配则触发。
- **理由**：与大部分真实调度器「跳转到 gap 结束后的下一有效本地时间」一致；避免虚构 wall time。
- gap 内 `match` 返回 `false`；`explain` 注明 `nonexistent_local_time`。

**DST fold（本地重复的一小时）**：

- 歧义 wall time 须显式策略，默认 **`earlier`**（折叠区段中**第一次**出现的偏移实例，即「夏令时结束前」那一遍）。
- 可选 **`later`**：第二次出现的偏移实例。
- CLI：`--dst-ambiguous earlier|later`；环境变量 `PROOFCRON_DST_AMBIGUOUS`。
- **`both`**：仅 `explain`/`match` 诊断用——`match` 在 `both` 下若两次 instant 任一匹配则 true，并在 proof 中列出两个 UTC instant；**`next` 禁止使用 `both`**（退出码 `66`），避免序列不确定。
- 往返校验：对每个候选墙钟 `(Y,M,D,h,m[,s])` 用 `datetime(..., fold=0|1)` 或 `zoneinfo` 唯一化规则生成 instant，再 `astimezone(tz)` 回去验证墙钟分量一致；不一致则丢弃该候选。

**UTC / 无 DST 时区**：歧义与 gap 永不出现；代码路径与测试仍覆盖。

### 1.5 输入与资源上限

| 资源 | 上限 | 行为 |
|---|---|---|
| 表达式长度 | 512 字符 | `64` 错误 |
| 列表项数（单字段） | 64 项 | `64` 错误 |
| `explain --why-not-earlier` 窗口 | 默认 1440 分钟，最大 10080 | 超过 max → `66` |
| `next --limit` | 默认 8y，最大 8y（评委可测 4y） | 无匹配 → `65` + 已搜索上界 |
| `next` 迭代步数（内部护栏） | 2_000_000 次候选推进 | 视为 bug 或 `65` 安全失败，stderr 建议缩小表达式或检查 OR 语义 |
| 单行 stdout（text） | 8 KiB | 超长改 JSON 或截断并 stderr 警告（JSON 模式不受此限） |

**巨大输入示例**：10_000 项列表、1 MiB 表达式 → 在解析阶段拒绝，不报 OOM。

### 1.6 错误分类与报错格式

**退出码约定**（sys.exit）：

| 码 | 名称 | 场景 |
|---|---|---|
| 0 | OK | 成功 |
| 2 | USAGE | argparse 用法 |
| 64 | DATAERR | 表达式、时区、ISO 时刻无法解析 |
| 65 | NO_MATCH | `next` 在 limit 内无触发 |
| 66 | CONFLICT | 参数冲突（`both`+`next`、`nth<1` 等） |

**stderr 格式**（机器可读优先，单行）：

```
proofcron: ERROR [<CODE>] <kind>: <message> (at <location>)
  expected: <expected>
  actual: <actual>
  hint: <optional>
```

- `<location>`：表达式为 `field <index> '<token>'` char <pos>`；ISO 为 `iso position <pos>`。
- `<CODE>`：`E_PARSE`、`E_RANGE`、`E_TZ`、`E_ISO`、`E_LIMIT`、`E_DST` 等枚举。
- **大声**：非法输入必须非零退出；禁止静默回退到 `*` 或默认「现在」。

**JSON 错误**（`--format json` 且失败）：stdout 仍为空；stderr 同上（评委脚本可只读 stderr）。可选 v1.1：失败时 stdout 输出 `{"error":{...}}` 且退出码不变——若实现，须在 README 与测试锁死一种行为；**v1 锁定 stderr-only 错误**，避免双通道竞态。

---

## 2. 架构

### 2.1 模块划分

```
proofcron/
  __init__.py          # 版本 __version__
  __main__.py          # python3 -m proofcron 入口
  cli.py               # argparse 子命令、退出码映射
  parse.py             # 词法/语法 → AST（字段级 sets 或位图）
  fields.py            # 各字段匹配谓词 + OR 日逻辑
  schedule.py          # match_instant(expr, instant, tz, opts) -> bool
  search.py            # next_fire(...) 候选推进 + DST 校验
  explain.py           # 人类/JSON 解释与 why-not-earlier
  proof.py             # 证明对象 Schema 与构造
  iso.py               # 严格 ISO 子集解析（比 fromisoformat 更可控报错）
  errors.py            # 异常类 + stderr 格式化
  tzutil.py            # 歧义/gap 工具、往返校验
```

测试包：

```
tests/
  test_parse.py
  test_fields.py
  test_dst_*.py
  test_next_golden.py
  test_diff_oracle.py      # 暴力 oracle 对照
  test_explain_proof.py
  test_cli_integration.py
  test_hostile_inputs.py   # 与 README 边界清单一一对应
  oracle/
    brute.py                 # 仅测试用：逐分钟/逐秒扫描
```

### 2.2 核心算法：`next` 非暴力但可证

**目标**：避免从锚点起纯逐分钟扫描到 8 年；仍与暴力 oracle 在测试窗口内一致。

**阶段 A — 解析缓存**：表达式 → 各字段允许值集合（位图或 frozenset），月/日考虑平年与大小月。

**阶段 B — 粗粒度推进**（按秒启用情况选分辨率）：

1. 将锚点转为 tz 下墙钟分量，**严格大于锚点**（同秒则进入下一秒/分）。
2. 在「当前年」内枚举满足 month 的月份；对每个 (month, day) 用 **dom∪dow** 谓词生成候选日（先用 dow 快速筛周，再用 dom 列表，OR 合并去重）。
3. 对每个候选日，枚举 hour/minute/(second) 组合（来自集合，可用「次值」跳点而非全笛卡尔积：按字段从左到右进位，类似 odometer）。
4. 每个组合 → `tzutil.wall_to_instant(..., ambiguous=opts)`：
   - 若 **nonexistent** → 跳过；
   - 若 **ambiguous** → 按 earlier/later 择一 instant；
5. 若 `instant > anchor` 且 `match_instant` → 候选答案；`nth` 递减至 0 返回。

**复杂度**：单次推进跳至下一允许字段值，均摊接近 O(跳数) 而非 O(分钟数)；最坏仍可能接近极限，故 `--limit` 与内部迭代护栏双保险。

**正确性锚点**：`match_instant` 与 `explain` 共用同一套 `fields.py` 谓词；DST 仅在 `tzutil` 一处解释。

### 2.3 DST 与 `zoneinfo` 往返校验

对每个 wall 候选：

```text
instant = localize(wall, tz, ambiguous_policy)
wall2 = instant.astimezone(tz).replace(tzinfo=None)  # 分量比较
assert components(wall2) == wall  # 否则该 wall 无效（gap 或策略错误）
```

- **gap**：`localize` 抛或返回空，搜索前进到 gap 结束后的最小墙钟。
- **fold**：Python 3.9+ `datetime` 的 `fold` 位与 `earlier`/`later` 映射在 `tzutil` 表驱动。

测试数据使用 **`zoneinfo`** 自带数据 + 少量手写美洲/欧洲切换用例（不依赖网络）。

### 2.4 零依赖标准库的理由与版本要求

| 要求 | 说明 |
|---|---|
| Python | **>= 3.10**（`zoneinfo` 标准库；`match` 类型注解可选） |
| 依赖 | **仅标准库**；无 `pip install` |
| 理由 | CRITERIA 鼓励干净 clone；Precision 虽允框架，但「无第三方」降低评委环境方差；`unittest` + `zoneinfo` 足够 |
| 禁止 | 运行时用 `croniter`、`dateutil`；测试也不用第三方 hypothesis（手写小规模属性 + 固定种子 `random`） |

**仓库结构**（推荐 flat src layout，便于 `python3 -m proofcron`）：

```text
proofcron-winter-2026/
  README.md
  DESIGN.md                 # 本文（可提交）
  CRITERIA.md               # 可选提交
  proofcron/                # 包
  tests/
  scripts/
    sprint_count.py         # 若关心行数自证；Precision 非必须但可放
  .gitignore
```

### 2.5 创新：Proof-Carrying 输出

**proof 对象**（JSON，`--proof`）最小 Schema：

```json
{
  "expr_normalized": "0 30 9 * * MON-FRI",
  "tz": "America/New_York",
  "anchor_utc": "...",
  "match": {
    "second": {"value": 0, "rule": "0", "ok": true},
    "minute": {"value": 30, "rule": "30", "ok": true},
    "hour": {"value": 9, "rule": "9", "ok": true},
    "dom": {"value": 12, "rule": "*", "ok": true},
    "month": {"value": 3, "rule": "*", "ok": true},
    "dow": {"value": 1, "rule": "MON-FRI", "ok": true},
    "dom_dow_or": true,
    "dom_matched": false,
    "dow_matched": true
  },
  "dst": {"kind": "standard", "ambiguous": false, "fold": 0},
  "instant_utc": "..."
}
```

评委可用 `validate` + `proof` 快速审计，无需信 README  prose。

---

## 3. Rubric 映射与评委敌对输入

### 3.1 Functionality（30）

| 评委关切 | 设计决策 | 可验证证据 |
|---|---|---|
| 声明的能力是否真能做 | 子命令 `next`/`match`/`explain`/`validate` 覆盖全链路 | `test_cli_integration.py` 端到端 |
| 边界是否如声称 | README「边界情形」表 ↔ `test_hostile_inputs.py` 同名 | 表内每行有测试方法名 |
| 复杂输入 | OR 日语义、六字段秒、@alias | `test_next_golden.py` 命名用例 |

### 3.2 Discipline Mastery（30）

| 关切 | 决策 | 证据 |
|---|---|---|
| 测试是否真约束行为 | 差分 oracle：`search.next` vs `oracle.brute` 在 90 天窗口内一致 | `test_diff_oracle.py` |
| 敌对输入 | 专用 hostile 文件 + 退出码断言 | §3.3 表 |
| 无测试的声明扣分 | README 仅列有 `@tag` 或测试名引用的特性 | PR 自检清单 |

### 3.3 Code Quality（20）

| 关切 | 决策 | 证据 |
|---|---|---|
| 结构清晰 | 解析/匹配/搜索/DST/CLI 分离 | 模块行数可控，无巨函数 |
| 错误可定位 | 统一 `errors.py` 格式 | `test_parse.py` 断言语法位置 |
| 可维护 | 纯函数优先、`match` 单源真理 | explain/proof 共用 fields |

### 3.4 Innovation（20）

| 关切 | 决策 | 证据 |
|---|---|---|
| 新意非噱头 | proof-carrying + why-not-earlier | `test_explain_proof.py` 快照 JSON keys |
| 可复现 | oracle 与主实现独立文件 | `tests/oracle/brute.py` 不 import `search.py` |
| 域内难点的诚实处理 | DST 策略显式、默认文档化 | `test_dst_*` 美洲折叠年 |

### 3.5 评委敌对输入清单（预期行为）

| 类 | 具体例子 | 预期 |
|---|---|---|
| 空 | `""`、`proofcron next` 缺 EXPR | 退出 `2` 或 `64`，stderr `E_PARSE` |
| 畸形 | `* * *`（字段不足）、`60 * * * *`、`1-5-3 * * * * *`、`@nope`、`? * * * *` | `64`，字段/字符位置 |
| 巨大 | 表达式重复 `"0,"*5000+" * * * *"`、列表 100 项合法但 101 项非法 | 解析拒绝 `64`；合法大列表在 64 项内可 |
| 歧义 | `America/New_York` `2020-11-01 01:30`（fold）、`2020-03-08 02:30`（gap）；`--dst-ambiguous later` vs `earlier` 同一墙钟不同 instant | `match`/`next` 可重复；`explain` 标明 DST；fold 两策略差 1h UTC |
| 无匹配 | `0 0 31 2 *`（2 月无 31 日）`--limit 4y` | `65`，消息含 `limit` |
| 时区 | `Not/A_Zone`、`UTC+5` | `64` `E_TZ` |
| ISO | `2026-13-40T25:99:00` | `64` `E_ISO` 位置 |
| 冲突 | `next ... --dst-ambiguous both` | `66` |

---

## 4. 测试策略

### 4.1 一条命令

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

**为何不用 pytest**：标准库 `unittest` 零安装、与 CRITERIA「干净环境」一致；避免 `requirements-dev.txt` 争议；`discover` 足够分层。

README 置顶 **Commands** 段只放此一条为「评委主路径」。

### 4.2 测试分层

| 层 | 文件 | 内容 |
|---|---|---|
| 单元 | `test_parse.py`, `test_fields.py`, `test_iso.py` | 词法、范围、列表规范化、OR 日 |
| 黄金 | `test_next_golden.py` | 手工锚点 + 表达式 → 已知 next（含 UTC、东京、纽约） |
| 差分 oracle | `test_diff_oracle.py` | 随机表达式（种子固定）、tz 限 `UTC`+`America/New_York`+`Europe/London`；窗口 60–90 天；`assert next == brute.next`；六字段时 brute 逐步 |
| DST | `test_dst_gap.py`, `test_dst_fold.py` | gap 跳过、earlier/later |
| 证明/解释 | `test_explain_proof.py` | `--proof` JSON schema 键；why-not-earlier 找到阻断字段 |
| CLI | `test_cli_integration.py` | subprocess 调 `python3 -m proofcron`，测退出码与 stderr 前缀 |
| 敌对 | `test_hostile_inputs.py` | §3.5 表逐项 |
| 属性（轻量） | `test_diff_oracle.py` 内 | 随机 expr 仅使用受支持语法子集；`nth` 1–3 |

### 4.3 覆盖目标与自证

- **行覆盖**：不追求数字炫示；**关键模块** `parse.py`、`tzutil.py`、`search.py` 人工审查 + 测试命中。
- **变异抽查**（开赛末可选）：对 `fields.py` 一条 OR 逻辑故意取反，应至少有 1 个 golden + 1 个 oracle 失败——README「自证」段描述一次粘贴命令输出。
- **声明 ↔ 测试**：README 表格列：`边界情形 ID | 行为摘要 | 测试类#方法`。

### 4.4 未处理情形（README 必写）

- 不支持 `L`/`W`/`#`/`?`
- 不支持 Quartz 七个字段与「第 n 个周五」
- 不用 Cron 表达式中的时区后缀（如 `CRON_TZ=...` 式非标准）
- dom/dow OR 而非 AND（与 Quartz 差异）
- `next` 在极端稀疏表达式上可能接近 `--limit`（举例：`0 0 29 2 1` 类）

---

## 5. 72 小时排期（JST）

**硬约束**：

- 开赛：**2026-12-19 03:05** 写第一行提交代码。
- Code Olympics 提交完毕：**2026-12-22 01:00 JST**（留 1h 缓冲；官方窗口至 03:00 但用户要求 01:00 前完稿）。
- Dark Factory 截止 12-22 02:00：与上条不冲突。
- 提交动作：公开 GitHub、README、**三选一可见方式选「短视频」**（1–3 分钟 screencast：clone → unittest → 三条 CLI 演示 explain/proof/DST；不依赖在线部署；评委主路径仍是 README）。

**谁填提交表**：用户本人（队长）在邮件/Discord 表单提交；设计阶段不代填。

### 5.1 里程碑与验收门

| 时段（JST） | 目标 | 验收门（不过门不进下段） |
|---|---|---|
| **12-19 03:05–08:00** M0 基架 | 仓库初始化、`proofcron` 包、`errors`+`parse` 五字段、CLI `validate` | 门 A：`unittest test_parse` 全绿；`sprint_count` 可选 |
| **12-19 08:00–14:00** M1 匹配 | `fields`+`schedule.match`+`match` 子命令；六字段与 @alias | 门 B：golden 10 例；hostile 畸形 50% 用例 |
| **12-19 14:00–22:00** M2 搜索 | `search.next`（UTC only）+ `next` 子命令 | 门 C：`test_diff_oracle` UTC 30 天 100 随机 expr 全过 |
| **12-20 00:00–10:00** M3 DST | `tzutil`+纽约/伦敦；歧义策略 CLI | 门 D：`test_dst_*` 全绿；oracle 含纽约 60 天 |
| **12-20 10:00–18:00** M4 解释/证明 | `explain`+`proof`+why-not-earlier | 门 E：一条 fold 用例 JSON proof 键完整 |
| **12-20 18:00–24:00** M5 整固 | CLI 退出码、§1.5 上限、README 边界表草稿 | 门 F：完整 `python3 -m unittest discover` 绿 |
| **12-21 00:00–12:00** M6 文档与敌对 | README 定稿、敌对清单 100% 对齐测试；变异抽查记录 | 门 G：无痕 clone 模拟脚本通过 |
| **12-21 12:00–20:00** M7 视频与抛光 | 录屏、修 flake、提交前 commit 清理 | 门 H：视频链接写入 README |
| **12-21 20:00–12-22 01:00** M8 提交 | 表单、队员邮箱、最终 tag/commit | 门 I：提交回执保存 |

### 5.2 风险与降级（砍功能顺序）

1. **砍** why-not-earlier 长窗口（保留默认 60 分钟内）。
2. **砍** JSON proof 人类可读附加段（保留 JSON proof）。
3. **砍** 六字段秒（保留五字段；oracle 同步降级）——*仅在门 C 多次失败时*。
4. **砍** `@alias` 部分（保留 `@daily`/`@hourly`）。
5. **绝不砍**：DST 正确性、stderr 精确定位、oracle 差分（可缩窗口到 30 天但仍须存在）。

---

## 6. 命名与 README 大纲

### 6.1 命名清单（边界情形 ID）

README「边界情形」表使用稳定 ID，与测试方法名映射：

- `B_EMPTY_EXPR`, `B_FEW_FIELDS`, `B_BAD_RANGE`, `B_LIST_OVERFLOW`
- `B_DOM_DOW_OR`, `B_FEB_31`, `B_LEAP_FEB_29`
- `B_DST_GAP_SPRING`, `B_DST_FOLD_FALL_EARLIER`, `B_DST_FOLD_FALL_LATER`
- `B_TZ_INVALID`, `B_ISO_INVALID`, `B_LIMIT_NO_MATCH`
- `B_EXPR_TOO_LONG`, `B_NTH_ZERO`, `B_AMBIGUOUS_BOTH_WITH_NEXT`

### 6.2 README 大纲

1. **标题与赛道**：Precision — ProofCron  
2. **Requirements**：Python >= 3.10  
3. **Quick start / Commands**（评委第一条命令 = unittest）  
4. **CLI 参考**：子命令表（链到 DESIGN 或自包含简表）  
5. **Cron 方言**：字段、OR 语义、不支持项  
6. **时区与 DST**：默认 `earlier`、gap `skip`、示例命令  
7. **边界情形表**：ID ↔ 行为 ↔ 测试  
8. **未实现 / 与 Quartz 差异**  
9. **设计摘要**：next 算法、oracle 差分、proof 含义  
10. **AI 工具披露**（要点）：
    - 使用了哪些工具（如 Cursor Agent、模型名若有）
    - 用于：规格草稿、测试用例生成、实现与重构；人审：DST 用例与黄金值手工核对
    - 团队能对 `tzutil.py` / `search.py` / oracle 独立性逐段说明  
11. **视频**：链接 + 30 秒内容提要  
12. **仓库布局**  
13. **提交信息**：队员与注册邮箱（占位，提交前填）

### 6.3 AI 工具披露段落要点（必填 spirit）

- 明文允许 AI；README 不写等于失分风险。  
- 写清「生成 vs 人工验证」：尤其 DST 日期与 oracle 一致性。  
- 保留 `DESIGN.md` / commit 历史体现迭代，满足「常提交」。

---

## 7. 开赛检查清单（设计冻结项）

实现者开赛时逐项确认，**不得静默变更**（变更须改 README + 测试 + 本条）：

1. dom/dow **OR** 语义  
2. DST fold 默认 **earlier**，`next` 禁止 `both`  
3. gap **skip**  
4. 六字段秒 **开启**（除非触发 §5.2 降级）  
5. 错误 **stderr 单行结构** + 退出码表  
6. 测试命令 **`python3 -m unittest discover -s tests -p 'test_*.py' -v`**  
7. `next --limit` 默认 **8y**，无匹配 **65**  
8. oracle **不 import** 主搜索模块  

---

*文档版本：2026-12-18；作者角色：参赛设计师；下一工件：窗口内仓库与代码。*