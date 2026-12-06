# OpenClaus

> 一个依靠 AI 自身判断力和品味来进化的实验：AI 自己决定改什么，另一个固定的评审按品味决定留不留。

OpenClaus 每一代让 Gemini 读取自己的提示词和设计日志，自行选择最值得改进的地方并给出新版本。固定在可信内核里的评审会把新旧两个版本盲比两次（正序、倒序各一次），两次都更喜欢新版本才保留。接着固定验证器检查语法、安全规则和测试，通过后提交到 Git，下一代在此基础上继续。

## 设计取向

- **方向由 AI 的 taste 决定。** 没有人写的任务清单，也没有外部 fitness。每一代的目标都由 AI 自己提出。
- **束缚尽量少。** 除了安全边界和一个函数契约，不限制它怎么改提示词、怎么写日志。
- **评审不进化。** 生成者可以改写自己读到的提示词，但改不了评判它的标准。评审提示词放在 `engine/model_client.py` 里。
- **品味需要记忆。** `core/journal.md` 是 AI 的设计日志，每一代都会读它，也可以随意改写。

OpenClaus 是研究原型，不是安全沙箱，见“安全说明”。

## 架构

```text
openclaus/
├── bootstrap.py              # 固定启动器：先验证，再启动控制器
├── engine/                   # 可信内核，候选不可写
│   ├── controller.py         # 每一代的流程
│   ├── model_client.py       # Gemini 客户端、生成、盲比评审（含评审提示词）
│   ├── candidate.py          # 输出解析、GOAL 解析、白名单写入、备份
│   ├── verifier.py           # 固定验证器
│   ├── runtime.py            # Git、分支、单实例锁
│   └── state.py              # 原子、按分支隔离的状态
├── core/                     # 可进化部分
│   ├── prompts.py            # 每一代读到的提示词
│   ├── journal.md            # AI 的设计日志
│   └── tests/test_*.py       # AI 可以自行添加的测试
├── tests/acceptance/         # 固定验收测试，候选不可写
├── scripts/verify.py         # 完整本地验证入口
├── backups/                  # 运行时备份，gitignored
└── logs/                     # 状态和运行记录，gitignored
```

写入白名单硬编码在 `engine/candidate.py` 中，模型输出只能写入：

```text
core/prompts.py
core/journal.md
core/tests/test_*.py
```

## 一代的执行流程

```text
检查：evolve/* 分支、工作区干净、记录 HEAD（不满足就停止，不消耗代数）
  → 重新加载已提交的 core/prompts.py
  → 生成：AI 读取全部可进化文件和最近 10 代记录，输出 GOAL 行和改动后的文件
  → 盲比评审：新旧版本各放 A/B 位置比两次，两次都选新版本才保留
  → 再次核对 HEAD 和工作区 → 备份 → 白名单写入
  → 可信验证 → Git 提交 → 下一代
```

失败的候选不会进入 Git：评审没通过就不写入；验证不通过就从备份恢复。每代的结果记录会包含 AI 提出的目标、评审意见和失败原因，下一代能在提示词里看到这些内容。

可信验证包括：

1. `engine/` 和 `core/` 全部 Python 文件的语法解析；
2. 静态规则：`core/prompts.py` 只能导入 `random`、`collections`；候选测试只能导入 `pytest`、`random`、`core.prompts`。两者都不能访问 `_` 开头的属性（`random._os` 就是 `os`）、不能用 `__` 开头的名字，也不能调用 `getattr`、`setattr`、`vars`、`type`、`eval`、`open` 等函数或访问 `gi_frame`、`f_globals` 等帧内省属性。候选测试可以用 `from core.prompts import _helper` 按名字导入私有辅助函数；
3. 契约：`build_improvement_prompt(file_contents, history)` 存在且返回字符串，在清理过敏感环境变量的独立子进程中实际调用来确认；
4. 运行候选测试和固定的 `tests/acceptance/`。

## 状态模型

`logs/state.json` 使用 schema v2，每个 generation 只保留一个最终 outcome：

```text
deployed             评审偏好 + 验证通过 + 已提交
rejected             评审没有两次都偏好新版本
no_changes           没有实际改动
verification_failed  验证失败，已从备份恢复
generation_failed    生成或评审的模型调用失败
write_failed / commit_failed
safety_stopped       候选生成期间 HEAD 或工作区被改动，记录后停止运行
```

每条记录包含 `goal`、耗时、变更文件，以及 commit、评审意见或错误信息。状态通过临时文件、`fsync` 和 `os.replace` 原子写入；切换分支时，旧状态会按分支名和时间戳归档。

## 安装

依赖 Python 3.11+ 和 Git。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item config.example.yaml config.yaml
```

编辑 `config.yaml`，设置 Gemini API Key。这个文件已被 Git 忽略。

## 本地验证

```powershell
python scripts\verify.py
```

只运行可信验证（不读取 API Key，也不修改源码）：

```powershell
python bootstrap.py --dry-run
```

## 开启一条进化线

人工开发在 `main` 上进行。完整验证通过并提交 seed 后，再创建独立的进化分支：

```powershell
git switch main
python scripts\verify.py
git tag seed-v0.9
git switch -c evolve/seed-v0.9
python bootstrap.py
```

以下情况会直接安全停止：

- 当前是 `main`、detached HEAD 或非 `evolve/*` 分支；
- tracked 或 untracked 工作区不干净（每一代开始前都会重新检查）；
- 另一个 OpenClaus 进程持有 `.openclaus.lock`；
- 候选生成期间 HEAD 或工作区发生变化。

整个运行在同一个进程里完成，Ctrl+C 即可停止。

## 配置

```yaml
gemini:
  api_key: "YOUR_GEMINI_API_KEY"
  model: "gemini-4-neon"  # Gemini 4: gemini-4-hydrogen | gemini-4-neon | gemini-4-carbon

evolution:
  max_generations: 50
  delay_between_generations: 5
  api_max_retries: 2

safety:
  max_backups: 20
  test_timeout: 60
```

默认模型是 `gemini-4-neon`，也可以换成同属 Gemini 4 的 `gemini-4-hydrogen` 或 `gemini-4-carbon`。省略 `model` 时也使用 `gemini-4-neon`。生成和评审使用同一个模型。

每一代最多调用 3 次模型：1 次生成，2 次评审。429 和常见的 5xx 错误会做有限次数的指数退避重试。

## 人工收割

进化分支只由 AI 提交。人工的工作是阅读 `core/journal.md` 和提交历史，判断 AI 形成了什么样的品味，把值得保留的部分整理回 `main`，形成新的 seed。可信内核的任何变更都只能由人工完成。

## 安全说明

静态规则和清理过的子进程环境属于纵深防护，不是 Python 安全沙箱。`core/prompts.py` 会被导入到持有 API Key 的控制器进程中；候选测试进程也没有操作系统级的网络、文件和资源限制。

因此：

- 只在专用的 `evolve/*` 分支和可恢复的开发机上运行；
- 不要给进程生产凭据、云管理员权限或敏感目录的访问权；
- 在无人值守或公网场景使用前，需要先加上容器或虚拟机隔离、只读挂载、禁网和资源限制。

## 后续路线

1. 在无网络、只读挂载的容器中执行候选代码，然后放宽可进化范围；
2. 记录模型版本、提示词哈希、token 用量和费用；
3. 用不同模型跑同一个 seed，比较它们各自形成的品味；
4. 增加 `status`、`report`、`harvest` 等实验管理命令。

## 许可

MIT
