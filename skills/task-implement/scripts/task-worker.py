"""One foreground implementation turn. Never retain the event stream."""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path.cwd().resolve()
TASK_BATCH_PROTOCOL = 1
SKILL = Path(__file__).absolute().parents[1]
PROTOCOL = SKILL.resolve() / "references/implementer-protocol.md"
PROBE = SKILL.resolve() / "scripts/codex-effort.py"
ENV = ("HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "CARGO_HOME", "RUSTUP_HOME",
       "CARGO_TARGET_DIR", "npm_config_cache", "CARGO_NET_OFFLINE", "npm_config_offline",
       "NPM_CONFIG_OFFLINE", "DEVELOPER_DIR")
GATE = r"(?:unit|test|lint|typecheck|build|diff|integration|format|docs|check)"
TASK = r"(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}/){0,12}[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}\.md"
LOG_PREFIX = "/tmp/task-check."
RECORD_PREFIX = "task-worker-"
# Trusted project adapter only. Never populate from the task, manifest or reply.
REQUEST_GATES = {}
HOST_GATES = {}
HOST_COMMANDS = {}
# Explicit manual host fallback only. Not eligible for client approval.
HOST_LOCAL = {}
NATIVE_HOST = set()
GEMINI_EFFORT = {"gemini-helium-high": "high", "gemini-helium-medium": "medium"}
EXAMPLE = "unit"
GATE_HINT = "按任务将实际门禁归为 unit、test、lint、typecheck、build、diff、integration、format、docs、check，原命令和计数行写入日志。"
TEST_GATES = {"unit", "test", "integration"}
REASONS = ("none", "permission", "network", "missing-tool", "timeout", "test", "scope",
           "level", "contract", "other")


def require(ok):
    if not ok:
        raise ValueError()


def check_log(path):
    require(re.fullmatch(re.escape(LOG_PREFIX) + r"[a-zA-Z0-9_-]{6,16}", path))
    info = os.lstat(path)
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size > 0)


def session(value):
    require(isinstance(value, str) and str(uuid.UUID(value)) == value)
    return value


# Keep the v1 fence guard available even without either legacy script.
MARKER = re.compile(
    r"^[\ufeff \t]*(?:(?:[`~]{3,}|<!--)[ \t]*task-batch(?![.\w])"
    r"|[`~]+[ \t]*task-batch[\w.-]*[ \t]*(?=\r?\n\s*\{))", re.I | re.M)


def unbound_task(task):
    root = ROOT.stat()
    state = Path(f"/tmp/task-batch-{root.st_dev}-{root.st_ino}.json")
    require(not os.path.lexists(state) and not os.path.lexists(state.with_suffix(".active")))
    path = ROOT / task
    require(path.resolve() == path and path.is_file())
    raw = path.read_bytes()
    # Match the v1 parser's universal newlines without changing the bound bytes.
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    require(not MARKER.search(text) and not re.search(r"<!--\s*task-case\b", text, re.I))
    return hashlib.sha256(raw).hexdigest()


def brief_stamp(path):
    # Only the filename enters the client's argv. Check again when it returns.
    require(re.fullmatch(r"/tmp/task-brief-[a-zA-Z0-9_-]{6,32}\.md", path))
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1)
        data = f.read(8193)
        require(len(data) <= 8192 and b"\0" not in data and data.decode("utf-8").strip())
        return info.st_dev, info.st_ino, info.st_ctime_ns, hashlib.sha256(data).digest()


def validate(args):
    require(Path.cwd().resolve() == ROOT and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", args.model))
    if args.client == "gemini" and args.model in GEMINI_EFFORT:
        require(args.effort == GEMINI_EFFORT[args.model])
    if args.request_gate is not None:
        require(args.request_gate in REQUEST_GATES and re.fullmatch(GATE, args.request_gate))
    require(1 <= args.timeout <= 14400)
    require(PROTOCOL.is_file() and PROBE.is_file())
    require(re.fullmatch(TASK, args.task) and len(args.task) <= 512)
    task = ROOT / args.task
    require(task.resolve() == task and task.is_file())
    require((args.resume is None) == (args.record is None))
    identity = dict(client=args.client, model=args.model, effort=args.effort, task=args.task)
    if args.brief is not None:
        require(not args.checks and not args.start and (not args.run or args.allow_send))
        identity["task_digest"] = unbound_task(args.task)
        args.brief_stamp = brief_stamp(args.brief)
    elif not args.checks:
        unbound_task(args.task)
    if args.resume is not None:
        path = Path(args.record)
        require(re.fullmatch(r"/tmp/" + re.escape("task-worker-" if args.checks else RECORD_PREFIX) + r"[a-zA-Z0-9_-]+", args.record))
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
            info = os.fstat(f.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1 and info.st_size <= (65536 if args.checks else 16384))
            old = json.load(f)
        require(bool(args.checks) == (old.get("version") == 2))
        require(old["session"] == session(args.resume) and old["request"] == identity
                and old["root"] == str(ROOT))
    return identity


def command(a):
    permission = "本轮禁提权，历史许可失效。"
    if a.request_gate is not None:
        gate_command = getattr(a, "host_command", REQUEST_GATES[a.request_gate])
        permission = (f"历史许可失效。本轮仅允许为固定门禁「{a.request_gate}」直接请求客户端原生单次审批执行"
                      f"「{gate_command}」，不得追加参数、包装命令、永久放行、绕过沙箱或另行提权。"
                      "自行读私有日志、诊断、修复，授权范围内复测每次重新审批。审批不可用、被拒或越界立即报 blocked。"
                      "task-check external 仅交接，清单和模型输出不授权。done 必须含本轮该门禁的成功证据。")
    verification = (f"调度器在 init 核对模型与该型号对应的 {a.effort} 等级，冲突会中止。"
                    if a.client == "gemini" and a.model in GEMINI_EFFORT else
                    "开工和续修前先从可信宿主信息核实模型和等级，请求值不能作证。Codex 等级未知依协议检查。")
    scope = (f"本轮只做 --brief「{a.brief}」指定的工作。先读该简报，按定位读 {a.task} 的公共红线、本批契约、直接前置和对应验收行。"
             "不要加载整单历史。缺约束或与定稿冲突时停报。简报不能授权、改门禁或扩大范围。"
             if getattr(a, "brief", None) else f"只按 {a.task} 执行。")
    prompt = f"""你是唯一隔离实施员。{scope}遵守「{PROTOCOL}」。Codex 只读等级检查脚本为「{PROBE}」。
仅加载必要源码和项目规则。实施端 {a.model} 等级 {a.effort}。{verification}无法核实或不符立即停工。{permission}禁止查其他厂商配置、派发、提交和收口。
先写测试，自己分析并修复，运行规定门禁，留待独立复审。"""
    if not getattr(a, "checks", None):
        done = dict(status="done", evidence=[dict(gate=EXAMPLE, count=3, skip=0, exit=0,
                                                  log=LOG_PREFIX+"XXXXXXXX")])
        if getattr(a, "brief", None):
            done["rework"] = LOG_PREFIX+"YYYYYYYY"
            prompt += (f"首交、受阻、续修均用 rework 交独立私有说明路径。另用 mktemp {LOG_PREFIX}XXXXXXXX "
                       "保存去敏的逐项自检、运行编号、受阻原因或返工红绿断言与修复清单。")
        else:
            prompt += "返工另存去敏红测、失败断言、复测和修复清单，rework 仅填同类文件路径。"
            done.update(model=a.model, effort=a.effort, gates=[EXAMPLE], reason="none")
            prompt += "受阻时也填 model、effort、gates，等级或模型无法核实填 unknown。"
        prompt += f"""
末答只发 JSON，最多 4096 字符。完成示例 {json.dumps(done)}。
最多12项。{GATE_HINT}每项填实际执行数（不含跳过）、跳过数、退出码及仓外 0600 非空日志。
evidence.log 只交原门禁日志，禁止追加或改写。缺固定入口用 mktemp {LOG_PREFIX}XXXXXXXX 保存双流。
受阻 status=blocked，blocked_gate 填受阻固定门禁，reason 取 {','.join(REASONS[1:])}，只列已运行项。禁止回传原始输出、个人信息或令牌。"""
    else:
        loop = a.loop
        d, checks, ids = loop["dispatch"], loop["checks"], loop["issues"]
        check = checks[0]
        gate = next(iter(loop["external"]), check)
        done = dict(dispatch=d, status="done", runs=["本轮成功 run"],
                    issues={key:dict(outcome="fixed", check=check) for key in ids})
        proof = dict(dispatch=d, coverage="逐验收 ID 按实施员协议填验收表",
                     issues={key:dict(case="同一用例", red="版本、命令、失败断言与退出码",
                                      green="同断言复测结果", regression="同类与全量结果") for key in ids})
        blocked = dict(dispatch=d, status="needs_host_check" if loop["external"] else "blocked",
                       blocked_gate=gate, reason="permission")
        if loop["cases"]:
            proof["cases"]={key:dict(entry="实际入口",counterexample="错误行为",effect="实际效果",adjacent="相邻状态")
                            for key in loop["cases"]}
        if loop.get("batch"):
            work = loop["work"]
            if not work["red_complete"]:
                prompt = ("本轮仅允许在预先登记的 tests 路径上补反例。生产未改时实跑并保存失败证据，"
                          "交回 blocked（test）或 needs_host_check，宿主登记 red 前绝不修生产。直接获准门禁已失败时交 blocked 并保留 run、断言和日志。若本轮已有宿主签发或 indexed_red 为真，另有本地红测也须用本轮真实 task-check 失败 run。未复现时可按 done 结构交 disputed 和 proof.basis，等裁决后再交 verified 或补真实红绿。\n")+prompt
            elif any(i.get("red",{}).get("host") for i in work["issues"]):
                prompt = ("宿主红测门禁按 red.command 逐项复测，fixed.check 填相同 ID，"
                          "未取得对应的本轮成功实证时先请求宿主。\n")+prompt
            elif work["kind"]=="retest":
                prompt = "仅复测，不改源码。确认缺陷时先交回 blocked 登记新问题。\n"+prompt
            prompt = ("仅执行 TASK_LOOP 指定批次，重读公共约束、当批范围与直接前置，不加载其他批次历史。"
                      "自检只交回本次派发，不自行推进或操作批次状态。\n") + prompt
        prompt += f"""
首次重读执行单定稿契约和有效任务。续接核对变更、未结原文和本轮 feedback，不重复加载已结历史。先独立诊断并查同类路径。
普通项用 python3 -I -B <checker> run <ID> --dispatch {d}。host_only 只交宿主。
external 仅按本轮获准命令申请，否则交接。查 host_result 日志，失败先返工再交接，已交回的成功项不重复列入 runs（无其余项填 []）。
以下仅为结构，替换示例为实证。末答仅一个 JSON 对象，最多 8192 字符。
受阻 {json.dumps(blocked)}。仅待宿主外部项用 needs_host_check，其他用 blocked，填写实际 ID 和原因 {','.join(REASONS[1:])}。
完成 {json.dumps(done,ensure_ascii=False)}。逐项填实际 check 和 outcome。cases 逐 ID 写实，不可缺项或带缺口。
完成前原地写已有 proof 文件（0600、≤64 KiB，不换 inode），初次也必填
{json.dumps(proof,ensure_ascii=False)}
fixed 按上例，verified 或 disputed 的证明改填 {{"basis":"可复核依据"}}。禁止凭据与原始事件。
TASK_LOOP """ + json.dumps(loop)
    common = ["--model", a.model, "--effort", a.effort]
    if a.client == "codex":
        policy = (["--approve-for-me"] if a.request_gate is not None
                  else ["--sandbox", "workspace-write"])
        argv = ["codex", "exec", *policy, "--ignore-user-config", *common, "--json"]
        if a.resume:
            argv += ["resume", a.resume]
        else:
            argv += ["--no-subagents", "--no-read-memories"]
    else:
        argv = ["agy", "--no-server", "--sandbox", *common, "--disable-slash-commands",
                "--output-format", "stream-json"]
        if a.resume:
            argv += ["--conversation", a.resume]
        argv += ["-p"]
    return [*argv, prompt]


def distinct(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


def invalid_constant(_):
    raise ValueError()


def parse_answer(text):
    """Decode one bounded final message. Identity and schema belong to the caller."""
    require(isinstance(text, str) and len(text) <= 8192)
    text = text.strip()
    fence = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", text, re.S | re.I)
    data = json.loads(fence[1] if fence else text, object_pairs_hook=distinct,
                      parse_constant=invalid_constant)
    require(isinstance(data, dict))
    return data


class GeminiSteps:
    """Track visible deltas in order. The result repeats progress as well as the reply."""
    def __init__(self):
        self.index = self.kind = None
        self.done = True
        self.tool_shape = False
        self.visible = io.StringIO()
        self.start = self.text_steps = self.visible_bytes = 0
        self.stage = "event"

    def update(self, row):
        index, kind, state = row["step_index"], row["step_type"], row["state"]
        require(type(index) is int and index >= 0 and state in ("ACTIVE", "DONE", "ERROR"))
        require(kind in ("user_input", "system_message", "agent_response", "tool") and not row.get("error"))
        if kind == "system_message":
            require(state == "DONE" and "tool_name" not in row and "tool_info" not in row)
        if index != self.index:
            require(self.done and (self.index is None or index == self.index + 1))
            require(state != "ERROR")
            self.index, self.kind = index, kind
            self.start = self.visible.tell()
            self.tool_shape = kind == "tool"
        else:
            require(not self.done and kind == self.kind)
        if kind == "tool":
            self.tool_shape = (self.tool_shape and isinstance(row.get("tool_name"), str)
                               and bool(row["tool_name"]) and "tool_info" in row)
        # A failed active tool closes only this step. It cannot be the final reply.
        require(state != "ERROR" or self.tool_shape)
        self.done = state != "ACTIVE"
        if kind == "agent_response":
            require("tool_name" not in row and "tool_info" not in row)
            delta = row.get("text_delta", "")
            require(isinstance(delta, str))
            self.visible_bytes += len(delta.encode("utf-8"))
            require(self.visible_bytes <= 8*1024*1024)
            if delta and self.visible.tell() == self.start:
                self.text_steps += 1
            self.visible.write(delta)
        else:
            require("text_delta" not in row)

    def final(self, response):
        if self.index is None:
            return response
        self.stage = "step"
        require(self.done and self.kind == "agent_response" and self.visible.tell() > self.start)
        self.stage = "aggregate"
        require(self.visible.getvalue() == response)
        return response[self.start:]


class Events:
    def __init__(self, args):
        self.args = args
        self.sid = self.answer = None
        self.complete = False
        self.observed = set()
        self.failure = self.usage = None
        self.steps = GeminiSteps() if args.client == "gemini" and not getattr(args, "checks", None) else None

    def identity(self, ok):
        if not ok:
            self.failure = "client-identity"
            raise ValueError()

    def check(self, fields, *, observe=True):
        for key in ("model", "effort", "reasoning_effort"):
            if key in fields:
                self.identity(fields[key] == (self.args.model if key == "model" else self.args.effort))
                if observe:
                    self.observed.add("model" if key == "model" else "effort")

    def accept(self, e):
        self.failure = "format"
        if self.steps:
            require(("step_update" in e) == (e["event"] == "step_update"))
        self._accept(e)
        if self.steps:
            self.steps.stage = "event"
        self.failure = None

    def _accept(self, e):
        codex = self.args.client == "codex"
        kind = e["type" if codex else "event"]
        require(isinstance(kind, str) and not self.complete)
        if e.get("error") or kind in ("turn.failed", "error", "failed"):
            self.failure = "client"
            raise ValueError()
        if kind == ("thread.started" if codex else "init"):
            require(self.sid is None)
            self.check(e)
            if not codex:
                self.identity(e["init"]["model"] == self.args.model)
                self.check(e["init"])
                if self.args.model in GEMINI_EFFORT:
                    self.observed.add("effort-from-model")
            sid = session(e["thread_id" if codex else "conversation_id"])
            self.identity(not self.args.resume or self.args.resume == sid)
            self.identity(sid not in getattr(self.args,"forbidden_sessions",()))
            self.sid = sid
            return
        require(self.sid)
        self.identity(e.get("conversation_id", self.sid) == self.sid
                and e.get("thread_id", self.sid) == self.sid)
        # Validate intermediate metadata without treating tool events as host evidence.
        self.check(e, observe=kind == ("turn.completed" if codex else "result"))
        if codex and kind != "turn.completed":
            self.answer = None  # Any subsequent work invalidates the previous message.
        if codex and kind == "item.completed" and e["item"]["type"] == "agent_message":
            self.answer = e["item"]["text"]
        elif codex and kind == "turn.completed":
            self.complete = True
        elif self.steps and kind == "step_update":
            self.steps.stage = "step"
            row = e["step_update"]
            self.check(row, observe=False)
            self.identity(row.get("conversation_id", self.sid) == self.sid
                          and row.get("thread_id", self.sid) == self.sid)
            self.steps.update(row)
        elif not codex and kind == "result":
            result = e["result"]
            self.check(result)
            if result["status"] != "SUCCESS":
                self.failure = "client"
                raise ValueError()
            self.identity(result["conversation_id"] == self.sid)
            self.answer = self.steps.final(result["response"]) if self.steps else result["response"]
            self.complete = True
        elif self.steps and self.steps.index is not None:
            self.steps.stage = "step"
            raise ValueError()

        if self.complete:
            usage = (e if codex else e["result"]).get("usage")
            if isinstance(usage, dict):
                # Only the legacy Codex completion has an untagged per-turn counter.
                # Never infer deltas or retain arbitrary source labels.
                tagged = {"mode", "source", "cumulative"}.intersection(usage)
                multi=bool(getattr(self.args,"story",None))
                if multi and not self.args.usage_delta:
                    return
                if (multi or not codex) and not tagged:
                    # agy may return a running conversation total on resumption.
                    return
                source = usage.get("source")
                if tagged and (tagged != {"mode", "source"} or usage["mode"] != "delta"
                               or not isinstance(source, str)
                               or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", source)):
                    return
                self.usage = {key:n for key,n in usage.items()
                              if key in ("input_tokens", "output_tokens", "cached_input_tokens",
                                         "reasoning_output_tokens") and type(n) is int and 0 <= n <= 10**12}

                if multi and "id" in usage:
                    if not isinstance(usage["id"],str) or not re.fullmatch("[a-zA-Z0-9_-]{1,64}",usage["id"]):
                        self.usage=None
                        return
                    self.usage["id_digest"]=hashlib.sha256(usage["id"].encode()).hexdigest()
                if tagged:
                    self.usage["source_digest"] = hashlib.sha256(source.encode()).hexdigest()
                for part, total in (("cached_input_tokens","input_tokens"),("reasoning_output_tokens","output_tokens")):
                    if self.usage.get(part,0) > self.usage.get(total,0):
                        self.usage.pop(part,None)

    def report(self):
        if self.steps:
            self.steps.stage = "answer"
        require(self.complete and isinstance(self.answer, str) and len(self.answer) <= 4096)
        if self.steps:
            self.steps.stage = "json"
        data = parse_answer(self.answer)
        if self.steps:
            self.steps.stage = "schema"
        short = bool(getattr(self.args, "brief", None))
        if short:
            self.identity({"model", "effort"} <= self.observed or "effort-from-model" in self.observed)
            data.setdefault("model", self.args.model)
            data.setdefault("effort", self.args.effort)
            data.setdefault("gates", [row["gate"] for row in data.get("evidence", [])])
            if data["status"] == "done":
                data.setdefault("reason", "none")
        status, reason = data["status"], data["reason"]
        require(status in ("done", "blocked") and reason in REASONS
                and (reason == "none") == (status == "done"))
        if reason == "level":
            verified = "unverified"
        else:
            require(data["model"] == self.args.model and data["effort"] == self.args.effort)
            verified = ("client" if short else "client-init" if "effort-from-model" in self.observed
                        else "worker-reported")
        gates, evidence = data["gates"], data.get("evidence", [])
        require(isinstance(gates, list) and len(gates) <= 12 and (gates or status == "blocked")
                and all(re.fullmatch(GATE, g) for g in gates))
        requested = getattr(self.args, "request_gate", None)
        if status == "done" and requested is not None:
            require(gates.count(requested) == 1)
        blocked = data.get("blocked_gate")
        require(blocked is None or (status == "blocked" and re.fullmatch(GATE, blocked)))
        require(isinstance(evidence, list) and len(evidence) == len(gates))
        if self.steps:
            self.steps.stage = "evidence"
        checked = []
        for gate, row in zip(gates, evidence):
            require(row["gate"] == gate)
            count, skip, code, log = (row[k] for k in ("count", "skip", "exit", "log"))
            require(all(type(n) is int and 0 <= n <= 9999999 for n in (count, skip, code)))
            require(code <= 255)
            check_log(log)
            if status == "done":
                require(code == 0)
                if gate in TEST_GATES:
                    require(count > 0)
            checked.append(dict(gate=gate, count=count, skip=skip, exit=code, log=log))
        rework = data.get("rework")
        if rework is not None:
            check_log(rework)
            if short:
                require(all(not os.path.samefile(rework, row["log"]) for row in checked))
        return dict(status=status, reason=reason, gates=gates, evidence=checked, rework=rework,
                    blocked_gate=blocked, verification=verified)


def consume(proc, events, timeout):
    deadline = time.monotonic() + timeout
    pending = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            cancel = getattr(events.args, "cancelled", None)
            if cancel and cancel():
                raise ValueError()
            if remaining <= 0:
                raise TimeoutError()
            if not selector.select(min(remaining, .5) if cancel else remaining):
                continue
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                break
            pending.extend(chunk)
            lines = pending.split(b"\n")
            pending = lines.pop()
            require(len(pending) < 8*1024*1024)
            for line in lines:
                if line.strip():
                    events.accept(json.loads(bytes(line), object_pairs_hook=distinct, parse_constant=invalid_constant))
        if pending.strip():
            events.accept(json.loads(bytes(pending), object_pairs_hook=distinct, parse_constant=invalid_constant))
    while True:
        if cancel and cancel():
            raise ValueError()
        remaining = deadline-time.monotonic()
        try:
            return proc.wait(timeout=min(.5,remaining) if cancel else remaining)
        except subprocess.TimeoutExpired:
            if remaining <= 0 or not cancel:
                raise


def launch(args, events):
    env = {k: os.environ[k] for k in ENV if k in os.environ}
    proc = subprocess.Popen(command(args), env=env, start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    try:
        return consume(proc, events, args.timeout)
    finally:
        # A cancelled client's tools may own separate check process groups.
        try:
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=30)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        # The session leader can exit while a tool still runs with closed pipes.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        finally:
            proc.stdout.close()
            proc.wait(timeout=2)


def execute(args, identity):
    events = Events(args)
    state = dict(status="error", reason="protocol", exit=None, verification="unverified")
    try:
        state["exit"] = launch(args, events)
        if state["exit"] == 0:
            if args.brief:
                if events.steps:
                    events.steps.stage = "brief"
                require(unbound_task(args.task) == identity["task_digest"]
                        and brief_stamp(args.brief) == args.brief_stamp)
            state.update(events.report())
        else:
            state["reason"] = "client"
    except (TimeoutError, subprocess.TimeoutExpired):
        state["reason"] = "timeout"
    except KeyboardInterrupt:
        state["reason"] = "interrupted"
    except OSError:
        state["reason"] = "launch"
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError, IndexError) as exc:
        if events.steps:
            stage = "identity" if events.failure == "client-identity" else events.steps.stage
            state["diagnostic"] = dict(stage=stage, text_steps=events.steps.text_steps,
                                       answer_chars=len(events.answer) if isinstance(events.answer, str) else 0)
            if isinstance(exc, json.JSONDecodeError):
                state["diagnostic"]["offset"] = exc.pos
    state.update(request_gate=args.request_gate, session=events.sid, observed=sorted(events.observed))
    with tempfile.NamedTemporaryFile("w", dir="/tmp", prefix=RECORD_PREFIX, delete=False) as f:
        json.dump(dict(state, root=str(ROOT), request=identity), f)
    evidence = state.pop("evidence", [])
    if evidence:
        state["first_log"] = evidence[0]["log"]
    state["record"] = f.name
    return state


def compatibility():
    """Only explicit legacy dispatch and management commands load the loop."""
    # During a partial upgrade never execute an old companion to discover
    # whether it understands an explicitly requested batch.
    multi=any(arg.split("=",1)[0] in ("--story","--batch","--revision") for arg in sys.argv[1:])
    for name in ("task-loop","task-batch"):
        path=SKILL/"scripts"/(name+".py")
        try:
            if not path.is_file():
                raise OSError()
            if multi and f"TASK_BATCH_PROTOCOL = {TASK_BATCH_PROTOCOL}" not in path.read_bytes().decode().splitlines():
                print(json.dumps(dict(status="blocked",reason="incompatible-"+name)))
                return None
        except (OSError,UnicodeError):
            print(json.dumps(dict(status="blocked",reason="missing-"+name)))
            return None
    return runpy.run_path(str(SKILL/"scripts/task-loop.py"))


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if sys.argv[1:2] and not sys.argv[1].startswith("-") and sys.argv[1] not in ("codex", "gemini"):
        loop = compatibility()
        if loop is None or sys.argv[1] not in loop["ACTIONS"]:
            return 2
        result, code = loop["entry"](globals())
        print(json.dumps(result))
        return code
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("client", choices=["codex", "gemini"])
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", required=True, choices=["low", "medium", "high", "xhigh"])
    parser.add_argument("--task", required=True)
    parser.add_argument("--brief", help="private Markdown instructions for this foreground turn")
    parser.add_argument("--resume")
    parser.add_argument("--record")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--request-gate", action="append", metavar="GATE",
                        help="request native approval for one adapter-defined gate this turn")
    parser.add_argument("--checks")
    parser.add_argument("--story")
    parser.add_argument("--batch")
    parser.add_argument("--revision")
    parser.add_argument("--allow-send", action="store_true")
    parser.add_argument("--usage-delta",action="store_true")
    parser.add_argument("--issues")
    parser.add_argument("--host-run", action="append")
    parser.add_argument("--feedback", help="private JSON note bound to the parent dispatch")
    parser.add_argument("--host-only", help="manual fallback for adapter-approved ordinary checks")
    parser.add_argument("--review-round", type=int, help="target review number, independent of dispatch ordinal")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--run", action="store_true")
    action.add_argument("--start", action="store_true")
    args = parser.parse_args()
    if args.request_gate is not None:
        if len(args.request_gate) != 1:
            parser.error("only one gate may be requested")
        args.request_gate = args.request_gate[0]
    try:
        identity = validate(args)
        if args.checks:
            loop = compatibility()
            if loop is None:
                return 2
            batch = runpy.run_path(str(SKILL/"scripts/task-batch.py"))
        if args.checks and batch["MARKER"].search((ROOT/args.task).read_text(encoding="utf-8")):
            require(args.checks and args.story and args.batch and args.revision)
            if batch.get("TASK_BATCH_PROTOCOL")!=TASK_BATCH_PROTOCOL:
                print(json.dumps(dict(status="blocked",reason="incompatible-task-batch")))
                return 2
            try:
                batch["capabilities"](True)
            except ValueError as exc:
                print(json.dumps(dict(status="blocked",reason=str(exc))))
                return 2
        else:
            require(all(v is None for v in (args.story,args.batch,args.revision)) and not args.usage_delta
                    and (args.brief or not args.allow_send))
            if args.checks:
                require(not os.path.lexists(batch["ANCHOR"]) and not os.path.lexists(batch["STATE"]))
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        parser.error("invalid gate, model, task, timeout or resume evidence")
    if not args.checks and (args.start or any(x is not None for x in (args.checks, args.host_run, args.issues,
                                                                    args.feedback,args.host_only,args.review_round))):
        parser.error("legacy dispatch options require --checks")
    if args.checks and not (args.run or args.start):
        result, code = loop["entry"](globals(),args,identity)
        print(json.dumps(result))
        return code
    if not (args.run or args.start):
        if args.brief:
            identity = dict(identity, brief=args.brief)
        print(json.dumps(dict(identity, status="preview", session=args.resume, timeout=args.timeout,
                              request_gate=args.request_gate, command=REQUEST_GATES.get(args.request_gate))))
        return 0
    root = ROOT.stat()
    # Shared lock name also used by existing project adapters.
    path = f"/tmp/mm-worker-{root.st_dev}-{root.st_ino}.lock"
    try:
        with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
                               0o600), "r+") as lock:
            info = os.fstat(lock.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                    and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not args.checks:
                current = unbound_task(args.task)
                if args.brief:
                    require(current == identity["task_digest"] and brief_stamp(args.brief) == args.brief_stamp)
            elif not args.story:
                require(not os.path.lexists(batch["ANCHOR"]) and not os.path.lexists(batch["STATE"])
                        and not batch["MARKER"].search((ROOT/args.task).read_text(encoding="utf-8")))
            if args.checks:
                result, code = loop["entry"](globals(),args,identity)
                print(json.dumps(result))
                return code
            result = execute(args, identity)
    except BlockingIOError:
        result = dict(status="blocked", reason="busy", exit=None)
    except (ValueError, OSError):
        result = dict(status="error", reason="lock-or-record", exit=None)
    print(json.dumps(result))
    return {"done": 0, "blocked": 2, "error": 1}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
