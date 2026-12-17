# 更新日志 (Changelog)

每次改动代码、工作流 (workflow)、流程或文档时，在最上面加一条：日期、改了什么、为什么改。
Newest first. Every change to code, workflows, process or docs adds an entry here.

## 2026-12-17

- 文档：新增 [docs/WORKFLOW.md](docs/WORKFLOW.md)，记录十步 SOP、质量底线（CPM ≤ $30 是灵活参考，不是硬性门槛）、工具分工、工作流和密钥名。
- 文档：README 中英文版加「当前状态」和全部工作流、命令；中文版补齐 Criteria 表格和「新增数据源」两节。
- 规则：`CLAUDE.md` 要求每次改动都同时更新 WORKFLOW.md 和本文件；新分支要从最新 main 开出，并通过 actionlint。
- 检查：新增 `tests/test_docs.py`，文档漏写命令或工作流时测试失败。
- 安全：`.gitignore` 加上 `client_secret*.json` 和私钥文件 `*_priv.pem`，防止误提交。
- 修复（campaign 分支，不在 main）：21 个分支上的工作流文件修好，GitHub 测试全部通过。
  - 11 个分支上 `daily-search.yml` 的 12 行缩进错误（同 main #17），这是每次推送都出现红色失败的原因。
  - 旧版 `run-command.yml` 和一次性工作流的检查器 (actionlint / shellcheck) 报错。
  - 只读的搜索/查信工作流写回结果时加重试，避免两次运行写同一个文件时冲突（12-16 disc17 失败的原因）。

## 2026-12-16

- 每日搜索定时按要求暂停，手动运行仍可用 (#21)。
- 新增只读工作流 List today's creators，在日志里列出 7 分以上的博主 (#20)。
- 新增工作流检查 (actionlint) 和测试，坏的工作流在 PR 阶段就会失败 (#19)。
- 修复：`-v` 要放在子命令前面；曾开启每日定时 (#18)。

## 2026-12-15

- 修复 `daily-search.yml` 12 行缩进错误的重复 GOOGLE_* 配置 (#17)。

## 2026-12-11

- 从 creators@ 和 partnerships@ 两个邮箱发信，按周逐步提高发信上限（预热 warm-up）(#16)。

## 2026-11-24

- X 定向规则、ICP 匹配、更完整的 X 博主数据；新增 `archive-candidates` 和 `criteria-import` 命令 (#12)。
- X 报价：price_post / price_thread / price_quote 三列，有任一报价就进 Leader 审批视图，隐藏工具专用列 (#11)。
- Leader 审批：leader_review 下拉框（待审 / 通过 / 不要）、leader_note、两个筛选视图 (#10)。

## 2026-11-23

- Run a command 工作流加入 approve (#8)；README 去掉早期开发提示 (#9)。
- 发信地址从密钥读取；新增 `test-email` (#7)。
- 扩展搜索词时带上今天日期，避免搜到过时年份 (#6)。
- 第 1–5 步：表格和搜索、打分和开场白、找邮箱和验证、审批/发信/查回信/跟进、Slack 机器人 (#1–#5)。
- YouTube / Instagram / TikTok 搜索，EasyKOL 数据源；Google OAuth 登录；Run a command 工作流；CLAUDE.md。

## 2026-11-22

- 创建仓库。
