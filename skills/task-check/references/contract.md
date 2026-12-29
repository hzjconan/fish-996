# 可信项目清单

`.agents/task-check.json` 示例。项目脚本和工具链必须经过审查，命令会以调用者权限执行。没有安全沙箱、常驻服务、自动安装或授权标志。配置可以调用任意项目代码，修改配置或脚本后须重新审查。不可把 run、脚本路径、解释器或容器列为免审命令。

```json
{
  "checks": {
    "unit": {"kind":"test","gate":"unit","timeout":180,"argv":["python3","-I","-B","scripts/unit.py"]},
    "diff": {"kind":"check","gate":"diff","timeout":30,"argv":["git","diff","--check"]},
    "integration": {"kind":"external","gate":"integration"}
  }
}
```

- 最多 32 项，ID 为小写字母开头的短横线、小写字母和数字，最多 48 字符。gate 对应已安装 worker 的固定名，最多两个空格分隔的单词。测试门禁必须配 test。配置标明实际测试范围，禁止冒用门禁名。
- timeout 为 1–14400 整秒。argv 最多 32 个非空参数，每段限英文、数字、点、下划线和短横线，相对路径禁越界与软链。首项为可信 PATH 上的程序名。按数组执行，不拼接命令。测试包装脚本只在完整通过后将唯一汇总 `TASK_CHECK count=12 skip=1` 单独写在日志末行。count 是实际执行数，不含跳过，须大于 0。两数最多七位。check 仅看退出码，计数 0 不表示执行过测试。
- external 没有 argv。run 仅给固定 check、gate 与 external-host。把 ID 交给另行授权的宿主，按其独立可信策略绑定仓库、源码版本、实际脚本、隔离目标和固定命令。宿主审核后手动执行并回传证据，无法验证时保持 blocked。不可执行模型提交的命令或让宿主从可变项目配置推导权限。
- 仅转发 PATH、HOME、TMPDIR、LANG、LC_ALL、CARGO_HOME、RUSTUP_HOME、CARGO_TARGET_DIR、npm_config_cache、DEVELOPER_DIR。准备可信无凭据的目录，HOME 仍可被工具访问。子进程另获 TASK_CHECK_STREAM=1 和本次专用的 TASK_CHECK_SCRATCH 目录，标准输出和错误共用可读写私有文件。敏感夹具置于该目录，入口在命令退出和超时后统一回收，保留系统 TMPDIR。敏感内容仍可能落日志，按项目要求脱敏。同项目 run 和 clean 共用仓根目录排他锁，仅限本入口。超时或中断先向独立进程组发 TERM，等待主进程退出最多 30 秒，再强杀同组残留，主动脱组、强杀入口或机器中断可能遗留进程与 running 记录，需宿主先核实处理。
- POSIX 本地文件系统，Python 3.9+ 和 Git。指纹采集 HEAD、索引、非忽略的未跟踪与已跟踪路径元数据及配置内容。执行前后及查询通过记录时核对，无法保证原子快照，未覆盖忽略文件、子模块内部、外部依赖、工具环境、软链目标或元数据未变的改写。运行中有编辑、依赖变化或跨轮疑问时重新执行。记录、日志和命令同属当前用户，不能证明同用户没有篡改。
- 记录在 /tmp/task-check-项目标识-运行编号.json，日志默认 /tmp/task-check.运行编号。可用顶层 log_prefix 对齐已有项目的固定前缀，限小写字母开头、短横线、小写字母和数字，以 -check 结尾。两文件均 0600。用 clean 逐个清理，禁止通配删除。读取和清理均要核对项目、编号、当前配置的日志前缀和文件身份。清单缺失、非法或前缀已变时先保留现场，人工核实后再处理。

## 双向回传

Codex 协调、Gemini 实施时，实施员运行 unit 后以 `result` 的 evidence 原样作为末答 evidence 数组的一项，gates 同序填 unit。Gemini 协调、Codex 实施时同样可以运行 diff。下面用 Python 示意两边已有的末答对象如何装入结果。

```python
assert result["status"] == "passed"
row = result["evidence"]
answer["gates"].append(row["gate"])
answer["evidence"].append(row)
```

保留原模型、等级、会话、退出码和返工协议。未执行的 external 用 blocked、reason=permission 和 blocked_gate 回报。已失败项目按原协议记录真实失败码与原因，禁止把零计数改填为成功。worker 仍只检查既有字段、日志元数据和测试计数。协调端从日志后缀取得编号，独立查 result、原始计数、源码和完整门禁。私有记录与手填证据同样需要核验。

## 派发、影响建议和复用

`run unit --dispatch <32位小写十六进制编号>` 只接受当前项目中持锁运行的新版派发、清单和指定 ID。成功或失败保留运行编号。新版由调度程序核对 result 的项目、门禁、任务轮次、配置、指纹、时间、文件身份、日志摘要及真实计数。旧版记录保留查询和清理。external 始终只交接，静态宿主适配器独立执行。当前用户与工具链仍是信任边界，文件校验不能防止同用户恶意重写全部证据。

可选顶层 `"impact":{"src/":["unit"],"README.md":["diff"]}`。执行 `suggest src/a.py README.md` 传入已核实的变更相对路径；目录规则以斜杠结尾。任一路径未知或未给路径返回全量，建议不授予执行权限。送审前仍须在最终版本跑全套。

同版本的封闭检查可以声明 `"reuse_inputs":["toolchain.version","vendor.lock"]`，仅列仓内非敏感普通文件。审核者须确定该项不依赖未声明的忽略文件、子模块、外部可变状态或隐含工具。可用 `run unit --reuse RUN`，带派发时须另传同轮 `--dispatch`。显式复用核对命令、项目指纹、执行环境白名单摘要、系统、程序文件身份和额外输入元数据，保留原编号和 reused_from。缺声明、变更或无法确认时拒绝复用，改用不带 --reuse 的命令实跑。不能以复用替代最终门禁。环境不闭合时不要声明此项。

派发运行前须确认轮次仍持锁且没有取消标记。普通门禁成功后在派发器创建的私有索引中记录本 ID 最近一次有效 run，供人工核查漏交和跳过项。程序重整时仍独立查询原记录。

普通检查只有在适配器显式登记完整固定定义、当次声明 host_only 且独立获准后才可由宿主接手。task-check run 不执行 external 或派发内指定的 host_only。外部回执须由可信适配器再核对固定映射与环境。带验收条件时用独立的 TASK_CASE 或 MM_CASE 通过行关联真实效果，仅看总数不能证明每个子条件执行。
