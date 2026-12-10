# Skill 安装与客户端分发

<!-- feature-id: skill-install -->
<!-- feature-title: Skill 安装与客户端分发 -->
<!-- feature-aliases: 软链接安装, junction安装, 技能安装, skill分发 -->
<!-- feature-status: active -->
<!-- feature-summary: 以单一 Git 仓库为维护源，把 16 个 skill 目录以 Windows 目录联接安装到 5 个智能体客户端的用户级技能目录，保持内容零漂移。 -->
<!-- last-verified: 2026-12-10 -->
<!-- code-basis: impl-v2 sha256:60a092cebf1c6612f5bfe94d46ef9d692796e6156cdf9d342e73243e2779dba5 -->

## 快速上下文

`C:\Users\ACAI\Desktop\code\skills` 是 skill 的唯一维护源，仓库根下 16 个 skill 目录各自包含 `SKILL.md`。安装动作把这 16 个目录以 Windows 目录联接（Junction）挂到 Claude Code、GitHub Copilot、通用 agents 目录、Codex 和 DSH 的用户级技能目录下；客户端读到的是同一份文件内容，因此修改 skill 只需改仓库，不需要二次同步。

当前状态：5 个客户端目录各 16 个链接全部有效，坏链 0。最近一次维护修复了 `dms-commit-msg` 因仓库迁移产生的 5 处坏链，并为 Codex、DSH 补齐各 15 个缺失链接。

最重要约束是链接目标必须精确等于仓库内同名目录，且移除动作只能删除链接本身；各客户端随包内置的 skill（Codex 的 `.system`、DSH 的 asar 内置）不纳入本功能。

## 目标与边界

### 目标

- 让仓库内每个 skill 在本机所有已安装的智能体客户端都能被发现。
- 保持单一维护源：链接目标唯一指向仓库目录，不保留内容副本。
- 让安装状态跟随仓库迁移，坏链可被检测并修复。

### 范围内

- 仓库根 16 个 skill 目录在 5 个用户级客户端技能目录中的 Junction 安装、重指与补齐。
- 坏链检测：读取 reparse point 目标，判断目标路径与 `SKILL.md` 是否存在。
- 安装后的一致性核验与档案维护。

### 范围外

- 各客户端随包内置的 skill：`~/.codex/skills/.system` 的 6 个目录、DSH 随 `app.asar` 分发的 5 个内置 skill。
- Codefree IDE 的内置、插件与数字员工技能包：本机没有用户级技能目录，不参与本机制。
- 各业务仓库自带的项目级技能目录，例如 `dms-console/.agents/skills`、`teledb-dms-client/.agents/skills`。
- skill 内容本身的编写、审查与质量门禁，以及客户端账号、凭据与配置。

### 不变量

- 链接目标等于仓库 `<name>` 目录，链接名与目录名一致。
- 移除链接只删除 reparse point，绝不递归删除真实目录。
- 仓库是唯一源；客户端目录内不保留 skill 内容副本。
- 客户端内置 skill 目录不被改写。

## 业务行为

- 前置条件：仓库存在 `<name>/SKILL.md`；客户端技能目录可创建。
- 执行安装后，每个客户端目录出现 16 个同名条目，全部为 Junction，`<link>/SKILL.md` 可读。
- 客户端重启或热刷新后，skill 以其 `SKILL.md` frontmatter 的名称进入技能目录或自动发现。
- DSH 同时读取 `~/.dsh/skills`（rank 400）与 `~/.agents/skills`（rank 500），同名条目取 rank 更小者，技能目录中每个名称只出现一次。
- `grill-me/SKILL.md` 声明 `disable-model-invocation: true` 并转发到 `grilling`，因此它不出现在 DSH 的模型可调用技能目录；链接与用户显式调用路径仍然保留。
- 兼容性：安装不改变 skill 内容与调用名称，只改变文件系统可见性。

## 架构与代码地图

- `<name>/SKILL.md` — 每个 skill 的入口与 frontmatter，客户端通过链接读取。
- `~/.claude/skills/<name>` — Claude Code 用户级技能发现入口，Junction 指向仓库目录。
- `~/.copilot/skills/<name>` — GitHub Copilot 用户级技能发现入口，同上。
- `~/.agents/skills/<name>` — 通用 agents 技能目录，同时是 DSH 的 rank 500 发现根。
- `~/.codex/skills/<name>` — Codex 用户级技能目录；同级 `.system` 为内置 skill，不参与安装。
- `~/.dsh/skills/<name>` — DSH 用户级技能目录（rank 400），同名时优先于 `~/.agents/skills`。
- `docs/features/index.md` — 功能档案索引，本功能条目由 `feature_docs.py sync-index` 维护。

安装流程目前没有仓库内脚本，操作以 PowerShell 命令手工执行；链接由 NTFS 保存，而不是由仓库代码生成。

## API、事件与任务

不适用：该功能没有运行时 API、事件或后台任务。跨客户端的隐式契约是目录名等于 skill 名、目录内必须存在 `SKILL.md`、链接目标唯一；这些契约由文件系统与各客户端的发现逻辑承载。

## 数据模型与迁移

- 实体：skill 目录（名称、`SKILL.md`、可选 `references/`、`agents/`、`assets/`、`scripts/`）与安装链接（NTFS reparse point，`LinkType=Junction`，记录 `Substitute Name` 目标路径）。
- 关系：一个仓库目录对应 5 个客户端链接，链接与目录同名。
- 约束：链接目标必须存在且为目录；同一客户端目录内名称唯一。
- 迁移：提交 `2cb17e2` 把 `docs/skills/dms-commit-msg/SKILL.md` 移到仓库根 `dms-commit-msg/SKILL.md` 并删除 `docs/skills/`，5 个旧链接因此悬空；本次只重指链接，不复制内容。
- 本功能不涉及数据库、索引或数据版本兼容性。

## 核心流程

1. 枚举仓库根含 `SKILL.md` 的目录，得到 16 个 skill 名称。
2. 对 5 个客户端目录逐个名称检查：链接不存在或目标不一致则进入写入，目标已一致则跳过。
3. 目标不一致时先 `cmd /c rmdir <link>` 移除旧 junction，避免留下指向旧路径的悬空链接。
4. 执行 `New-Item -ItemType Junction -Path <link> -Target <repo>\<name>` 建立新链接。
5. 核验：确认条目属性含 `ReparsePoint`，解析 `Substitute Name` 并去掉 `\??\` 前缀，再校验目标目录与 `<link>/SKILL.md` 存在。
6. 客户端重启或热刷新后按自身发现规则加载 skill。

## 异常与边界条件

- 仓库目录被迁移或重命名 — 旧链接目标消失，客户端能看到目录但读不到 `SKILL.md` — 重指链接；本次 5 处（`dms-commit-msg`）。
- 客户端技能目录不存在 — 先创建目录再建链接 — 本次 5 个目录均已存在。
- 目标路径已是真实目录（历史手工副本）— 直接 `rmdir` 失败或存在误删风险 — 先确认非 reparse point 再人工迁移；本次未遇到。
- 客户端缺整个 skill — 安装补齐 — 本次 Codex、DSH 各补 15 个。
- 同名 skill 在两个 DSH 发现根都有链接 — rank 400 的 `~/.dsh/skills` 优先 — 目录冗余但不产生冲突。
- `grill-me` 不在模型可调用技能目录 — 由其 frontmatter 的 `disable-model-invocation` 决定 — 不影响链接有效性。

## 并发与幂等

- 重复执行：目标一致即跳过，本次输出 `skipped=45`，不产生副本或重复条目。
- 写入非原子：`rmdir` 与 `New-Item` 之间存在窗口，期间客户端可能读不到该 skill。
- 无锁：并发执行同一客户端目录会竞争同一路径，需人工串行化。
- 链接不携带内容，因此幂等判断以链接目标字符串为键，而不是内容哈希。

## 安全与权限

- Junction 创建不需要管理员权限，本次在普通会话中完成 30 个链接。
- 删除必须只针对 reparse point；禁止对未校验目录执行递归删除。
- 链接把仓库文件内容暴露给客户端进程；skill 内不得存放凭据或本地敏感配置。
- 安装不访问网络，不涉及客户端账号与授权。

## 配置与依赖

- 运行环境：Windows NTFS 与 PowerShell 5.1；使用 `New-Item -ItemType Junction`、`cmd /c rmdir`、`fsutil reparsepoint query`。
- 无第三方依赖、服务、环境变量开关或配置文件键。
- DSH 发现根与优先级由 `@deepseek-ai/dsh-skill-filesystem` 决定（project 100/200、user 400/500、内置 provider 独立）。
- 文档工具链：`py`（Python 3.14）执行 `feature_docs.py`；`snapshot` 需要 Git 支持 `git ls-files --sparse`，本机 Git 2.25.0 不支持。

## 可观测性与运维

- 观察点：每个客户端技能目录条目数应为 16；条目属性含 `ReparsePoint`；`fsutil reparsepoint query` 输出的 `Substitute Name` 应等于 `...\skills\<name>`。
- 排障顺序：先看链接目标是否存在，再看目标内 `SKILL.md` 是否存在，最后看客户端是否重启或刷新。
- DSH 会在链接变化后热刷新技能目录；Claude Code、Codex、Copilot 需要重启会话或客户端。
- 无日志、指标、告警、服务发布或数据迁移操作；回滚方式是删除链接或重指回原目标。

## 测试与验证

### 已执行

- 安装与修复脚本（PowerShell 遍历 5 个客户端目录 × 16 个名称）— 输出 `REPOINT=5`、`created=30`、`skipped=45`、`warn=0`；覆盖修复 `dms-commit-msg` 与补齐 Codex、DSH。
- 链接核验（`Test-Path` + `fsutil reparsepoint query` 解析目标）— 每个客户端 `entries=16 valid=16 broken=0`，汇总 `clients_with_broken=0`；覆盖 5 个客户端目录全部条目。
- DSH 会话技能目录热刷新 — 出现 `dms-commit-msg`，模型可见条目 20 个（15 个用户 skill 加 5 个内置）；覆盖链接生效链路。
- `py feature_docs.py validate --repo <root> --id skill-install --mode structural` — 输出 `OK	skill-install`；覆盖元数据、标题与固定子标题顺序、结构化字段。
- `py feature_docs.py validate --repo <root> --mode structural` — 输出 `OK	all feature documents`；覆盖 7 个功能档案与索引一致性。
- `py feature_docs.py sync-index --repo <root>` — 更新 `docs/features/index.md`，`git diff` 仅新增 1 行索引记录。
- `git status --porcelain`（链接修复完成后）— 输出为空；覆盖“安装不改动仓库”的约束。

### 未执行

- Codex、Claude Code、Copilot 客户端内的实际 skill 加载 — 本机 `codex` 不在 PATH，Claude 与 Copilot 未启动会话；剩余风险是不同客户端对 Junction 的发现差异。
- `validate --mode fresh` — 本机 Git 2.25.0 缺少 `ls-files --sparse`，`snapshot` 直接失败；`code-basis` 由剥离该兼容性无操作标志的包装计算，剩余风险是换到支持 `--sparse` 的 Git 后哈希需复核。

## 关键决策

### 单一维护源配合目录联接

- **决定**：仓库根 16 个 skill 目录是唯一源，客户端目录只放 Junction。
- **原因**：避免同一 skill 在多处出现内容副本，修一次要同步多次。
- **取舍**：安装状态变成机器本地事实，仓库无法自证；需要核验命令兜底。
- **证据**：本次安装后各客户端 16/16 链接有效，且 `git status --porcelain` 为空。

### 五个客户端目录一次覆盖

- **决定**：Claude Code、Copilot、agents、Codex、DSH 的用户级技能目录都安装同名链接。
- **原因**：用户要求本机与各智能体客户端都能发现仓库内 skill。
- **取舍**：DSH 与 `~/.agents/skills` 出现同名冗余，靠 rank 400 优先收敛。
- **证据**：各目录 16 条链接核验通过；DSH 技能目录中每个名称只出现一次。

### 只重指坏链，不整体重建

- **决定**：先按目标字符串比对，仅对不一致条目 `rmdir` 后重建。
- **原因**：整体重建会扩大删除窗口，增加误删真实目录的风险。
- **取舍**：需要额外的目标解析步骤，但写入次数从 80 次降到 35 次。
- **证据**：本次 `REPOINT=5`、`created=30`、`skipped=45`。

### 内置 skill 不纳入安装

- **决定**：Codex 的 `.system`（6 个）与 DSH 的 asar 内置 skill 保持原样。
- **原因**：它们随客户端版本分发，被链接覆盖会破坏升级与完整性校验。
- **取舍**：技能清单中会混有非仓库来源条目，需在盘点时单独标注。
- **证据**：安装前后 `.system` 目录仍为 6 个真实目录；DSH 内置 5 个 skill 仍来自 `app.asar`。

## 已知问题与后续工作

### 安装流程没有仓库内脚本

- **影响**：安装与修复依赖手工 PowerShell 命令，步骤与判断散落在会话记录里。
- **当前处理**：把命令序列与判断条件写入本档案的“核心流程”和“可观测性与运维”。
- **后续动作**：在仓库增加幂等的安装脚本（枚举仓库目录、比对目标、重建链接、输出核验结果），并作为本功能的可执行入口。

### 本机 Git 版本与快照工具不兼容

- **影响**：`feature_docs.py snapshot`、`init` 与 `validate --mode fresh` 在 Git 2.25.0 上直接失败，无法原生生成或复核 `impl-v2`。
- **当前处理**：本次以只剥离 `--sparse`（对该仓库为无操作）的 Python 包装计算快照，得到 `impl-v2 sha256:60a092ce...`。
- **后续动作**：升级到 Git 2.35 以上后重新执行 `snapshot` 复核哈希，并恢复 `validate --mode fresh`。

### 客户端实际加载未实测

- **影响**：Codex、Claude Code、Copilot 只验证到文件系统层，未验证客户端是否把 Junction 目录当作 skill 发现。
- **当前处理**：以 DSH 的技能目录热刷新作为链接生效证据。
- **后续动作**：客户端可用时各启动一次会话，确认技能清单中出现仓库 skill。

### feature_docs 在 Windows 上会破坏 CRLF 索引

- **影响**：`init` 与 `sync-index` 写入时对已有 CRLF 再转换一次换行，索引行变成双 `\r`，随后 `validate` 判定索引块不一致。
- **当前处理**：本次先把 `docs/features/index.md` 归一为 LF 再执行 `sync-index`，索引 `git diff` 恢复为新增 1 行。
- **后续动作**：修正写入换行处理，或在每次维护前统一索引换行，避免误判为索引漂移。

### 其他档案中的本机安装路径已漂移

- **影响**：`docs/features/work-summary-goals.md` 记录 `~/.codefree-o/.config/skills` 为安装入口，本机该路径不存在（`~/.codefree` 仅有 `vscode` 子目录）。
- **当前处理**：本次不改动其他功能档案，仅记录差异。
- **后续动作**：核验 `work-summary-goals` 档案的可观测性段落时删除或更正该路径。

## 变更记录

### 2026-12-10 — 修复坏链并为 Codex、DSH 安装 skill

- **状态**：已完成
- **变化**：把 5 处指向已删除 `docs/skills/dms-commit-msg` 的链接重指到仓库根 `dms-commit-msg`；为 Codex、DSH 用户级技能目录各新增 15 个 Junction，使 5 个客户端目录均为 16/16 有效；建立本功能档案并写入索引。
- **原因**：提交 `2cb17e2` 迁移 `dms-commit-msg` 并删除 `docs/skills/` 后，原有安装链接失效；Codex 与 DSH 当时只安装了少量 skill。
- **兼容性**：skill 内容、名称与调用方式不变，仅文件系统发现路径对齐仓库结构；`.system` 与 DSH 内置 skill 未受影响。
- **验证**：安装脚本输出 `REPOINT=5`、`created=30`、`skipped=45`、`warn=0`；链接核验每客户端 16/16、坏链 0；DSH 技能目录出现 `dms-commit-msg`；`git status --porcelain` 为空。
