# Skill 安装与客户端分发

<!-- feature-id: skill-install -->
<!-- feature-title: Skill 安装与客户端分发 -->
<!-- feature-aliases: 软链接安装, junction安装, 技能安装, skill分发 -->
<!-- feature-status: active -->
<!-- feature-summary: 以单一 Git 仓库为维护源，把 16 个 skill 目录以 Windows Junction 或 macOS 符号链接安装到智能体客户端的用户级技能目录（Windows 记录 5 个、macOS 本机 7 个），保持内容零漂移。 -->
<!-- last-verified: 2026-12-11 -->
<!-- code-basis: impl-v2 sha256:43307638f6b20dae0e900fada7b6f03f58d85fd040cd06074975e6fc8bf2d2fd -->

## 快速上下文

`C:\Users\ACAI\Desktop\code\skills`（Windows 机器，2026-12-10 记录）与 `/Users/caihanbing/dev/skills`（macOS 本机，2026-12-11 实测）是同一仓库的两份检出，仓库根下 16 个 skill 目录各自包含 `SKILL.md`。安装动作把这些目录挂到智能体客户端的用户级技能目录：Windows 用 NTFS 目录联接（Junction），macOS 用 POSIX 符号链接；客户端读到同一份文件内容，修改 skill 只需改仓库。

当前状态：Windows 记录 5 个客户端目录各 16 个 Junction、坏链 0，其中 5 处 `dms-commit-msg` 坏链已重指、Codex 与 DSH 各补齐 15 个链接；macOS 本机 7 个客户端目录各 16 个符号链接、坏链 0，2026-12-11 只重指 7 处 `dms-commit-msg` 坏链，未新建或删除其它条目。

最重要约束是链接目标必须精确等于仓库内同名目录，移除动作只能删除链接本身；各客户端随包内置的 skill（Codex 的 `.system`、DSH 随 asar 分发的内置 skill）不纳入本功能。

## 目标与边界

### 目标

- 让仓库内每个 skill 在本机所有已安装的智能体客户端都能被发现。
- 保持单一维护源：链接目标唯一指向仓库目录，不保留内容副本。
- 让安装状态跟随仓库迁移，坏链可被检测并修复。
- 同一套约定覆盖 Windows 与 macOS 两种链接实现。

### 范围内

- 仓库根 16 个 skill 目录在用户级客户端技能目录中的安装、重指与补齐。
- Windows 机器记录的 5 个目录：`~/.claude/skills`、`~/.copilot/skills`、`~/.agents/skills`、`~/.codex/skills`、`~/.dsh/skills`。
- macOS 本机的 7 个目录：上述 5 个，另加 `~/.qoder-cn/skills` 与 `~/.codefree-o/.config/skills`。
- 坏链检测：读取链接目标，判断目标路径与 `SKILL.md` 是否存在。
- 安装后的一致性核验与档案维护。

### 范围外

- 各客户端随包内置的 skill：`~/.codex/skills/.system` 的 6 个目录；DSH 随 `app.asar` 分发的内置 skill（Windows 记录 5 个，macOS 本机只检索到 1 个 `SKILL.md`，数量以客户端版本为准）。
- `~/.codefree-o/.config/skills` 内 19 个非本仓库来源的真实目录（`backend-dev`、`design-*`、`srd*`、`srdcloud-*` 等）。
- Codefree IDE 的内置、插件与数字员工技能包。
- 各业务仓库自带的项目级技能目录，例如 `dms-console/.agents/skills`、`teledb-dms-client/.agents/skills`。
- skill 内容本身的编写、审查与质量门禁，以及客户端账号、凭据与配置。

### 不变量

- 链接目标等于仓库 `<name>` 目录，链接名与目录名一致。
- 链接类型跟随平台：Windows 为 Junction（NTFS reparse point），macOS 为符号链接。
- 移除链接只删除链接本身，绝不递归删除真实目录。
- 仓库是唯一源；客户端目录内不保留 skill 内容副本。
- 客户端内置 skill 目录不被改写。

## 业务行为

- 前置条件：仓库存在 `<name>/SKILL.md`；客户端技能目录可创建。
- 执行安装后，每个客户端目录出现 16 个同名条目，全部为链接，`<link>/SKILL.md` 可读。
- 客户端重启或热刷新后，skill 以其 `SKILL.md` frontmatter 的名称进入技能目录或自动发现。
- DSH 同时读取 `~/.dsh/skills`（rank 400）与 `~/.agents/skills`（rank 500），同名条目取 rank 更小者，技能目录中每个名称只出现一次。
- `grill-me/SKILL.md` 声明 `disable-model-invocation: true` 并转发到 `grilling`，因此它不出现在 DSH 的模型可调用技能目录；链接与用户显式调用路径仍然保留。
- `~/.codefree-o/.config/skills` 除 16 条仓库链接外还有 19 个真实目录，盘点时需按条目类型区分。
- 兼容性：安装不改变 skill 内容与调用名称，只改变文件系统可见性。

## 架构与代码地图

- `<name>/SKILL.md` — 每个 skill 的入口与 frontmatter，客户端通过链接读取。
- `~/.claude/skills/<name>` — Claude Code 用户级技能发现入口，链接指向仓库目录（两平台均安装）。
- `~/.copilot/skills/<name>` — GitHub Copilot 用户级技能发现入口，同上。
- `~/.agents/skills/<name>` — 通用 agents 技能目录，同时是 DSH 的 rank 500 发现根。
- `~/.codex/skills/<name>` — Codex 用户级技能目录；同级 `.system` 为内置 skill，不参与安装。
- `~/.dsh/skills/<name>` — DSH 用户级技能目录（rank 400），同名时优先于 `~/.agents/skills`。
- `~/.qoder-cn/skills/<name>` — Qoder 客户端用户级技能目录（macOS 本机存在，16 条链接）。
- `~/.codefree-o/.config/skills/<name>` — Codefree-O 用户级技能目录（macOS 本机存在，16 条仓库链接加 19 个真实目录）。
- `docs/features/index.md` — 功能档案索引，本功能条目由 `feature_docs.py sync-index` 维护。

安装流程没有仓库内脚本：Windows 侧以 PowerShell 手工执行，macOS 侧以 `ln -sfn` 手工执行；链接由文件系统保存，而不是由仓库代码生成。

## API、事件与任务

不适用：该功能没有运行时 API、事件或后台任务。跨客户端的隐式契约是目录名等于 skill 名、目录内必须存在 `SKILL.md`、链接目标唯一；这些契约由文件系统与各客户端的发现逻辑承载。

## 数据模型与迁移

- 实体：skill 目录（名称、`SKILL.md`、可选 `references/`、`agents/`、`assets/`、`scripts/`）与安装链接（Windows 为 NTFS reparse point，`LinkType=Junction`，`Substitute Name` 记录目标；macOS 为符号链接，`readlink` 返回目标）。
- 关系：一个仓库目录对应每个已安装客户端目录各一条链接（Windows 记录 5 条、macOS 本机 7 条），链接与目录同名。
- 约束：链接目标必须存在且为目录；同一客户端目录内名称唯一。
- 迁移：提交 `2cb17e2` 把 `docs/skills/dms-commit-msg/SKILL.md` 移到仓库根 `dms-commit-msg/SKILL.md` 并删除 `docs/skills/`，旧链接因此悬空；2026-12-10 在 Windows 重指 5 处，2026-12-11 在 macOS 重指 7 处，均只改链接、不复制内容。
- 本功能不涉及数据库、索引或数据版本兼容性。

## 核心流程

Windows（PowerShell 5.1）：

1. 枚举仓库根含 `SKILL.md` 的目录，得到 16 个 skill 名称。
2. 对每个客户端目录逐个名称检查：链接不存在或目标不一致则进入写入，目标已一致则跳过。
3. 目标不一致时先 `cmd /c rmdir <link>` 移除旧 junction，避免留下指向旧路径的悬空链接。
4. 执行 `New-Item -ItemType Junction -Path <link> -Target <repo>\<name>` 建立新链接。
5. 核验：确认条目属性含 `ReparsePoint`，解析 `Substitute Name` 并去掉 `\??\` 前缀，再校验目标目录与 `<link>/SKILL.md` 存在。
6. 客户端重启或热刷新后按自身发现规则加载 skill。

macOS（POSIX 工具）：

1. 枚举仓库根含 `SKILL.md` 的目录，得到 16 个 skill 名称。
2. 对每个客户端目录逐个名称比较 `readlink <dir>/<name>` 与仓库目标：相等则跳过，不等或悬空则重指。
3. 重指用 `ln -sfn <repo>/<name> <dir>/<name>`；执行前先确认 `<dir>/<name>` 是符号链接，真实目录不覆盖。
4. 核验：`[ -e <dir>/<name> ]`、`readlink` 结果等于仓库目标、`[ -f <dir>/<name>/SKILL.md ]` 三者同时成立。
5. 执行悬空扫描：遍历目录内符号链接，`[ ! -e "$link" ]` 计入坏链。
6. DSH 会热刷新技能目录；Claude Code、Codex、Copilot、Qoder 需重启会话或客户端。

## 异常与边界条件

- 仓库目录被迁移或重命名 — 旧链接目标消失，客户端能看到目录但读不到 `SKILL.md` — 重指链接；Windows 5 处、macOS 7 处（均为 `dms-commit-msg`）。
- 客户端技能目录不存在 — 先创建目录再建链接 — Windows 记录 5 个目录均已存在；macOS 本机 7 个目录均已存在。
- 目标路径已是真实目录（历史手工副本）— 直接替换有误删风险 — 先确认非链接（Windows 检查 `ReparsePoint`，macOS 用 `[ -L ]` 判定）再人工迁移；两平台本次均未遇到。
- 客户端缺整个 skill — 安装补齐 — Windows 为 Codex、DSH 各补 15 个；macOS 本次无需补齐。
- 同名 skill 在两个 DSH 发现根都有链接 — rank 400 的 `~/.dsh/skills` 优先 — 目录冗余但不产生冲突。
- `grill-me` 不在模型可调用技能目录 — 由其 frontmatter 的 `disable-model-invocation` 决定 — 不影响链接有效性。
- `~/.codefree-o/.config/skills` 混有真实目录 — 盘点按 `[ -L ]` 区分 — 只处理 16 条仓库链接。

## 并发与幂等

- 重复执行：目标一致即跳过。Windows 记录 `skipped=45`（5 个目录 × 16 条目，重指 5、新建 30）；macOS 本次 `skipped=105`（7 个目录 × 16 条目，重指 7、新建 0）。
- 写入非原子：移除与新建之间存在窗口，期间客户端可能读不到该 skill。
- 无锁：并发执行同一客户端目录会竞争同一路径，需人工串行化。
- 链接不携带内容，因此幂等判断以链接目标字符串为键，而不是内容哈希。

## 安全与权限

- Junction 与符号链接的创建都不需要管理员权限；Windows 本次在普通会话完成 30 个链接，macOS 本次在普通会话完成 7 次重指。
- 删除必须只针对链接；禁止对未校验目录执行递归删除。
- 链接把仓库文件内容暴露给客户端进程；skill 内不得存放凭据或本地敏感配置。
- 安装不访问网络，不涉及客户端账号与授权。

## 配置与依赖

- Windows：NTFS 与 PowerShell 5.1；使用 `New-Item -ItemType Junction`、`cmd /c rmdir`、`fsutil reparsepoint query`；文档工具链用 `py`（Python 3.14），Git 2.25.0 不支持 `git ls-files --sparse`。
- macOS：macOS 27.2.1（Darwin 27.2.0，arm64）；Git 2.54.0；文档工具链用 `python3`（3.8.10，pyenv shim）；使用 `ln -sfn`、`readlink`、`test`。
- 无第三方依赖、服务、环境变量开关或配置文件键。
- DSH 发现根与优先级由 `@deepseek-ai/dsh-skill-filesystem` 决定（project 100/200、user 400/500、内置 provider 独立）。

## 可观测性与运维

- 观察点：每个客户端目录应有 16 条仓库链接（`~/.codefree-o/.config/skills` 另有 19 个真实目录，总条目 35）；条目类型为 Junction 或符号链接；链接目标应等于仓库内同名目录。
- Windows 核验：`Get-Item <link>` 属性含 `ReparsePoint`；`fsutil reparsepoint query <link>` 的 `Substitute Name` 等于 `...\skills\<name>`。
- macOS 核验：`readlink <dir>/<name>` 等于 `/Users/caihanbing/dev/skills/<name>`；`[ -f <dir>/<name>/SKILL.md ]` 成立；坏链扫描 `for e in <dir>/*; do [ -L "$e" ] && [ ! -e "$e" ] && echo "$e"; done` 输出为空。
- 排障顺序：先看链接目标是否存在，再看目标内 `SKILL.md` 是否存在，最后看客户端是否重启或刷新。
- DSH 会在链接变化后热刷新技能目录；Claude Code、Codex、Copilot、Qoder 需要重启会话或客户端。
- 无日志、指标、告警、服务发布或数据迁移操作；回滚方式是删除链接或重指回原目标。

## 测试与验证

### 已执行

- 2026-12-10（Windows）安装与修复脚本：`REPOINT=5`、`created=30`、`skipped=45`、`warn=0`；覆盖 `dms-commit-msg` 重指与 Codex、DSH 补齐。
- 2026-12-10（Windows）链接核验：每个客户端 `entries=16 valid=16 broken=0`，汇总 `clients_with_broken=0`。
- 2026-12-10（Windows）DSH 技能目录热刷新：出现 `dms-commit-msg`，模型可见条目 20 个（15 个用户 skill 加 5 个内置）。
- 2026-12-11（macOS）`dms-commit-msg` 重指 7 处：修复前全部指向已删除的 `docs/skills/dms-commit-msg`，修复后指向 `/Users/caihanbing/dev/skills/dms-commit-msg` 且可解析。
- 2026-12-11（macOS）全量盘点：7 个目录坏链扫描 `broken_count=0`；Claude、Copilot、agents、Codex、DSH、Qoder-CN 各 16 条符号链接，Codefree-O 16 条链接加 19 个真实目录（共 35 条）。
- 2026-12-11（macOS）解析核验：7 个目录的 `dms-commit-msg/SKILL.md` 均可读，frontmatter `name: dms-commit-msg`。
- 2026-12-11（macOS）仓库状态：`git status --short` 为空，安装未改动仓库。
- 2026-12-11（macOS）`python3 feature_docs.py validate --repo <root> --id skill-install --mode structural` 与全量结构校验均输出 `OK`。
- 2026-12-11（macOS）`python3 feature_docs.py snapshot --repo <root>` 得到 `impl-v2 sha256:43307638…`，`validate --mode fresh` 以该基线通过。
- 2026-12-11（macOS）`python3 feature_docs.py sync-index --repo <root>` 后索引仅本功能记录行变化。

### 未执行

- Windows 机器本次无法复核：当前只有 macOS 机器，2026-12-10 的链接状态与命令输出沿用当时记录。
- Codex、Claude Code、Copilot、Qoder 客户端内的实际 skill 加载 — 本机 `codex` 不在 PATH，其余客户端未启动会话；剩余风险是不同客户端对符号链接或 Junction 的发现差异。
- Windows 记录的 `code-basis`（`60a092ce…`）在本机不可复现：剥离 4 个文件的可执行位后哈希为 `18c3f38a…`，仍与记录不同，说明该摘要与那台机器的检出内容或模式绑定。
- macOS 本机 `~/.codefree-o/.config/skills` 内 19 个真实目录的来源与升级方式未核验；它们不属于本仓库安装。

## 关键决策

### 单一维护源配合目录联接与符号链接

- **决定**：仓库根 16 个 skill 目录是唯一源，客户端目录只放链接；Windows 用 Junction，macOS 用符号链接。
- **原因**：避免同一 skill 在多处出现内容副本，修一次要同步多次。
- **取舍**：安装状态变成机器本地事实，仓库无法自证；需要核验命令兜底，且档案需区分平台。
- **证据**：两平台各目录 16/16 链接有效，安装后 `git status` 为空。

### 客户端目录按平台覆盖

- **决定**：Windows 覆盖 5 个用户级目录，macOS 覆盖 7 个（新增 `~/.qoder-cn/skills` 与 `~/.codefree-o/.config/skills`）。
- **原因**：用户要求本机与各智能体客户端都能发现仓库内 skill。
- **取舍**：DSH 与 `~/.agents/skills` 出现同名冗余，靠 rank 400 优先收敛；Codefree-O 目录混有非仓库来源真实目录，盘点需按类型区分。
- **证据**：macOS 各目录 16 条链接核验通过；Windows 记录 16 条 Junction 核验通过。

### 只重指坏链，不整体重建

- **决定**：先按目标字符串比对，仅对不一致条目替换链接。
- **原因**：整体重建会扩大删除窗口，增加误删真实目录的风险。
- **取舍**：需要额外的目标解析步骤，但写入次数远小于条目总数。
- **证据**：Windows `REPOINT=5`、`created=30`、`skipped=45`；macOS `REPOINT=7`、`skipped=105`。

### 内置 skill 不纳入安装

- **决定**：Codex 的 `.system`（6 个）与 DSH 随 asar 分发的内置 skill 保持原样。
- **原因**：它们随客户端版本分发，被链接覆盖会破坏升级与完整性校验。
- **取舍**：技能清单中会混有非仓库来源条目，需在盘点时单独标注；DSH 内置数量随版本变化。
- **证据**：安装前后 `.system` 目录仍为 6 个真实目录；macOS 侧 `app.asar` 内只检索到 1 个 `SKILL.md`（`dsh-doc`）。

### 双环境并存记录

- **决定**：档案同时保留 Windows 操作记录与 macOS 实测，命令与链接类型按平台并列，并标注记录日期。
- **原因**：两台机器共用同一仓库，安装状态属机器本地事实；单一平台描述会与另一平台事实冲突。
- **取舍**：档案变长，阅读时需先确认所在平台。
- **证据**：2026-12-10（Windows）与 2026-12-11（macOS）两次安装/修复记录及本次本机盘点。

## 已知问题与后续工作

### 安装流程没有仓库内脚本

- **影响**：安装与修复依赖手工命令（Windows PowerShell、macOS `ln`），步骤与判断散落在会话记录里。
- **当前处理**：把命令序列与判断条件写入“核心流程”和“可观测性与运维”。
- **后续动作**：在仓库增加跨平台幂等安装脚本（枚举仓库目录、比对目标、重建链接、输出核验结果），并作为本功能的可执行入口。

### `code-basis` 无法跨平台复现

- **影响**：`feature_docs.py snapshot` 依赖检出文件的可执行位与内容。Windows 记录的 `60a092ce…` 在本机无法复现：把 4 个可执行文件去掉 x 位后哈希为 `18c3f38a…`，仍与记录不同；macOS 当前为 `43307638…`。fresh 校验在另一平台会判为漂移。
- **当前处理**：本档案按 macOS 实测重算基线；Windows 侧摘要与证明保留在变更记录中。
- **后续动作**：确定唯一维护平台并在其上重算基线，或允许基线按平台分列。

### Windows 侧 Git 版本与快照工具不兼容

- **影响**：Git 2.25.0 不支持 `git ls-files --sparse`，`snapshot`、`init` 与 `validate --mode fresh` 在 Windows 上直接失败，此前用剥离 `--sparse` 的包装计算摘要。
- **当前处理**：macOS 侧 Git 2.54.0 可直接 `snapshot` 与 fresh 校验。
- **后续动作**：Windows 升级到 Git 2.35 以上后重算并复核摘要。

### 客户端实际加载未实测

- **影响**：Codex、Claude Code、Copilot、Qoder 只验证到文件系统层，未验证客户端是否把链接目录当作 skill 发现。
- **当前处理**：以 DSH 的技能目录热刷新作为链接生效证据。
- **后续动作**：客户端可用时各启动一次会话，确认技能清单中出现仓库 skill。

### `feature_docs` 在 Windows 上会破坏 CRLF 索引

- **影响**：`init` 与 `sync-index` 写入时对已有 CRLF 再转换一次换行，索引行变成双 `\r`，随后 `validate` 判定索引块不一致。
- **当前处理**：Windows 侧曾先把 `docs/features/index.md` 归一为 LF 再执行；macOS 侧换行为 LF，本次 `sync-index` 后 diff 正常。
- **后续动作**：修正写入换行处理，或在每次维护前统一索引换行。

### 其他档案中的本机安装路径已漂移

- **影响**：`docs/features/work-summary-goals.md` 记录 `~/.codefree-o/.config/skills` 为安装入口；该路径在 Windows 机器不存在，但在 macOS 本机存在且含 16 条仓库链接。
- **当前处理**：本次只在本档案记录差异，不改动其他功能档案。
- **后续动作**：核验 `work-summary-goals` 档案的可观测性段落时按平台更正或补充说明。

### `~/.codefree-o/.config/skills` 混有非仓库目录

- **影响**：该目录共 35 条，其中 19 个真实目录来自其它来源，盘点时易误判为仓库 skill 缺失或多余。
- **当前处理**：在“范围外”与“可观测性与运维”注明按 `[ -L ]` 区分。
- **后续动作**：盘点命令固定先按条目类型分组，再与仓库 skill 清单比对。

## 变更记录

### 2026-12-11 — macOS 本机重指 7 处坏链并补充双平台现状

- **状态**：已完成
- **变化**：在 macOS 本机把 7 个客户端目录中指向已删除 `docs/skills/dms-commit-msg` 的符号链接重指到 `/Users/caihanbing/dev/skills/dms-commit-msg`；档案补充 Windows 与 macOS 双平台的安装范围、命令、核验与边界，安装目录从 5 个扩为 7 个（新增 Qoder-CN、Codefree-O），并按本机实测重算 `code-basis`。
- **原因**：仓库迁移后 macOS 侧链接同样悬空；档案此前只记录 Windows 机器事实，与 macOS 本机现状冲突。
- **兼容性**：只替换链接，不复制内容、不改 skill 名称与调用方式；Codefree-O 内非仓库目录未改动；Windows 侧历史记录保留并标注平台。
- **验证**：7 处链接均指向仓库根 `dms-commit-msg` 且可读；7 个目录坏链扫描 `broken_count=0`；各目录 16 条链接（Codefree-O 另有 19 个真实目录）；`git status --short` 为空；结构校验 `OK skill-install` 与全量 `OK all feature documents`；`snapshot` 得 `impl-v2 sha256:43307638…` 且 fresh 校验通过；索引 sync 后仅本功能行变化。

### 2026-12-10 — 修复坏链并为 Codex、DSH 安装 skill（Windows）

- **状态**：已完成
- **变化**：把 5 处指向已删除 `docs/skills/dms-commit-msg` 的链接重指到仓库根 `dms-commit-msg`；为 Codex、DSH 用户级技能目录各新增 15 个 Junction，使 5 个客户端目录均为 16/16 有效；建立本功能档案并写入索引。
- **原因**：提交 `2cb17e2` 迁移 `dms-commit-msg` 并删除 `docs/skills/` 后，原有安装链接失效；Codex 与 DSH 当时只安装了少量 skill。
- **兼容性**：skill 内容、名称与调用方式不变，仅文件系统发现路径对齐仓库结构；`.system` 与 DSH 内置 skill 未受影响。
- **验证**：安装脚本输出 `REPOINT=5`、`created=30`、`skipped=45`、`warn=0`；链接核验每客户端 16/16、坏链 0；DSH 技能目录出现 `dms-commit-msg`；`git status --porcelain` 为空。
