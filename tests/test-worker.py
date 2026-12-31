"""Only synthetic executables on PATH. No client, user home or project scripts."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SID = '11111111-1111-4111-8111-111111111111'
INITIAL, TEXT, TOOL = "user_input", "agent_response", "tool"
ACTIVE, DONE = "ACTIVE", "DONE"


def step(index, kind, delta=None, state=DONE, **extra):
    row = dict(step_index=index, step_type=kind, state=state, **extra)
    if kind == TOOL:
        row.update(tool_name="hidden", tool_info={})
    if delta is not None:
        row["text_delta"] = delta
    return row


FAKE = r'''
import json, os, pathlib, sys, time
p = pathlib.Path
assert not os.getenv("FAKE_API_KEY")
p("args").write_text(json.dumps(sys.argv))
mode = p("mode").read_text()
if mode == "stream":
    for row in json.loads(p("stream").read_text()):
        print(json.dumps(row))
    sys.exit(0)
if mode == "timeout": time.sleep(6)
if mode == "fail": sys.exit(22)
if mode == "wrong": SID = SID.replace("1","2")
meta = dict(model="sample")
if mode == "self": meta.clear()
else: meta.update(effort="low" if mode == "conflict" else "medium")
tool, final = {}, {}
if mode in ("tool-match", "tool-conflict", "terminal"):
    meta = {"model":"sample"} if p(sys.argv[0]).name == "agy" else {}
    if mode == "terminal":
        final = dict(model="sample", reasoning_effort="medium")
    else:
        tool = dict(model="sample", effort="low" if mode == "tool-conflict" else "medium")
answer = json.dumps(dict(status="done", reason="none", model="sample", effort="medium",
    gates=["unit"], evidence=[] if mode=="missing" else
    [dict(gate="unit", count=1, skip=0, exit=0, log=p("log").read_text())]))
if mode in ("compact", "zero", "edit", "move"):
    proof = json.loads(answer)["evidence"]
    if mode == "zero": proof[0]["count"] = 0
    if mode == "edit": p("brief.md").write_text("changed")
    if mode == "move":
        import re
        p(re.search(r"/tmp/task-brief-[\w-]+\.md", sys.argv[-1])[0]).write_text("changed")
    answer = json.dumps(dict(status="done", evidence=proof))
if mode in ("explain", "explain-blocked", "same-log"):
    import subprocess
    base = p(sys.argv[0]).parent
    reply = dict(status="blocked", reason="permission", blocked_gate="unit")
    if mode != "explain-blocked":
        cmd = [sys.executable, "-I", "-B", (base/"checker").read_text(), "run", "unit"]
        row = json.loads(subprocess.check_output(cmd))
        (base/"run-id").write_text(row["run"])
        reply = dict(status="done", evidence=[row["evidence"]])
    reply["rework"] = row["log"] if mode == "same-log" else (base/"report").read_text()
    answer = json.dumps(reply)
if mode == "helium":
    meta = dict(model="gemini-helium-medium")
    answer = json.dumps(dict(json.loads(answer), **meta))
if mode in ("blocked", "failed-gate"):
    reply = json.loads(answer)
    reply["evidence"][0]["exit"] = 1
    if mode == "blocked":
        reply.update(status="blocked", reason="permission", blocked_gate="unit")
    answer = json.dumps(reply)
def send(**data): print(json.dumps(data))
if p(sys.argv[0]).name == "agy":
    send(event="init", conversation_id=SID, init=meta)
    send(event="tool", detail="hidden"*50000, **tool)
    send(event="result", result=dict(status="SUCCESS", conversation_id=SID,response=answer, **final))
else:
    send(type="thread.started", thread_id=SID, **meta)
    if tool: send(type="tool.started", **tool)
    send(type="item.completed", item=dict(type="reasoning", text="hidden"*50000))
    send(type="item.completed", item=dict(type="agent_message", text=answer))
    send(type="turn.completed", **final)
'''


class Worker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base/"a project"
        self.project.mkdir()
        (self.project/"brief.md").write_text("Synthetic task")
        root = self.project.stat()
        self.addCleanup(Path(f"/tmp/mm-worker-{root.st_dev}-{root.st_ino}.lock").unlink, missing_ok=True)
        with tempfile.NamedTemporaryFile(dir="/tmp", prefix="task-check.", delete=False) as f:
            f.write(b"sample")
        self.addCleanup(Path(f.name).unlink)
        (self.project/"log").write_text(f.name)
        for name in ("codex", "agy"):
            path = self.base/name
            path.write_text(f"#!{sys.executable}\nSID={SID!r}\n" + FAKE)
            path.chmod(0o700)

    def install(self, mode):
        target = self.base/"custom skills"/mode
        rules = self.project/"AGENTS.md"
        subprocess.run(["bash", ROOT/"scripts/install-skills.sh", "--mode", mode,
                        "--target", target, "--with-rules", rules,
                        "--skill", "task-implement"], check=True, capture_output=True)
        self.skill = target/"task-implement"
        self.worker = self.skill/"scripts/task-worker.py"

    def invoke(self, client, mode="ok", *extra, run=True, reject=False):
        args = self.project/"args"
        args.unlink(missing_ok=True)
        (self.project/"mode").write_text(mode)
        cmd = [sys.executable, "-I", "-B", self.worker, client, "--model", "sample",
               "--effort", "medium", "--task", "brief.md", "--timeout", "1" if mode=="timeout" else "10", *extra]
        p = subprocess.run(cmd + (["--run"] if run else []), cwd=self.project,
                           env=dict(HOME=str(self.project), PATH=str(self.base), FAKE_API_KEY="hidden"),
                           timeout=12, capture_output=True, text=True)
        self.assertNotIn("hidden", p.stdout+p.stderr)
        self.assertLess(len(p.stdout+p.stderr), 1500)
        if reject:
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(args.exists())
            return
        self.assertTrue(p.stdout, p.stderr)
        result = json.loads(p.stdout)
        if "record" in result:
            record = Path(result["record"])
            self.addCleanup(record.unlink)
            self.assertEqual(record.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("hidden", record.read_text())
        self.assertEqual(p.returncode==0, result["status"] in ("done","preview"))
        self.assertEqual(args.exists(), run)
        return (p.returncode, result) if mode == "stream" else result

    def note(self):
        with tempfile.NamedTemporaryFile(dir="/tmp", prefix="task-brief-", suffix=".md", delete=False) as f:
            f.write(b"hidden review feedback")
        self.addCleanup(Path(f.name).unlink, missing_ok=True)
        return ["--brief", f.name]

    def brief_fixture(self):
        self.install("copy")
        self.brief = self.note()[1]
        with tempfile.NamedTemporaryFile(dir="/tmp", prefix="task-check.", delete=False) as note:
            note.write(b"Offline report")
        self.addCleanup(Path(note.name).unlink)
        self.model = "gemini-helium-medium"
        self.reply = dict(status="done", rework=note.name, evidence=[
            dict(gate="unit", count=3, skip=0, exit=0, log=(self.project/"log").read_text())])
        return json.dumps(self.reply)

    def stream(self, steps, *extra, response=None, status="SUCCESS", after=()):
        if response is None:
            response = "".join(row.get("text_delta", "") for row in steps)
        rows = [dict(event="init", conversation_id=SID, init=dict(model=self.model)),
                *(dict(event="step_update", step_update=row) for row in steps), *after,
                dict(event="result", result=dict(status=status, response=response, conversation_id=SID))]
        (self.project/"stream").write_text(json.dumps(rows))
        return self.invoke("gemini", "stream", "--model", self.model, "--brief", self.brief,
                           "--allow-send", *extra)

    def test_gemini_brief_steps_and_resume(self):
        answer = self.brief_fixture()
        steps = [step(0, INITIAL), step(1, TEXT, "hidden1234567", ACTIVE), step(1, TEXT, "!"),
                 step(2, TOOL, state=ACTIVE), step(2, TOOL, duration_seconds=1),
                 step(3, TEXT, answer[:12], ACTIVE), step(3, TEXT, answer[12:36], ACTIVE),
                 step(3, TEXT, answer[36:60], ACTIVE), step(3, TEXT, answer[60:108], ACTIVE),
                 step(3, TEXT, answer[108:120], ACTIVE),
                 step(3, TEXT, answer[120:], usage={}, duration_seconds=1)]
        code, data = self.stream(steps)
        self.assertEqual(code, 0, data)
        self.assertEqual(data["verification"], "client")
        record = json.loads(Path(data["record"]).read_text())
        self.assertEqual(record["evidence"], self.reply["evidence"])
        self.assertEqual(record["rework"], self.reply["rework"])
        blocked = json.dumps(dict(status="blocked", reason="test", rework=self.reply["rework"]))
        code, data = self.stream([step(7, TEXT, answer), step(8, TOOL), step(9, TEXT, blocked)],
                                 "--resume", SID, "--record", data["record"])
        self.assertNotEqual(code, 0)
        self.assertEqual(data["status"], "blocked", data)
        self.assertEqual(data["reason"], "test")
        self.assertIn("--conversation", json.loads((self.project/"args").read_text()))
        self.assertEqual(self.stream([], response=answer)[0], 0)
        self.assertEqual(self.stream([step(0, TEXT), step(1, TOOL), step(2, TEXT, answer)])[0], 0)
        self.assertEqual(self.stream([step(0, TEXT, "hidden"*800), step(1, TEXT, answer)])[0], 0)
        self.assertEqual(self.stream([step(0, TEXT, "进度🍉"), step(1, TEXT, answer.ljust(4096))])[0], 0)

    def test_gemini_brief_system_message_on_resume(self):
        answer = self.brief_fixture()
        code, previous = self.stream([step(0, TEXT, answer)])
        self.assertEqual(code, 0, previous)
        steps = [step(167, INITIAL), step(168, "system_message"),
                 step(169, TOOL, state=ACTIVE), step(169, TOOL),
                 step(170, TEXT, answer[:12], ACTIVE), step(170, TEXT, answer[12:])]
        code, data = self.stream(steps, "--resume", SID, "--record", previous["record"])
        self.assertEqual(code, 0, data)
        self.assertEqual((data["status"], data["session"]), ("done", SID))
        self.assertEqual(json.loads(Path(data["record"]).read_text())["evidence"], self.reply["evidence"])

    def test_gemini_brief_system_message_is_nontext(self):
        answer = self.brief_fixture()
        first, system, last = step(167, TEXT, answer), step(168, "system_message"), step(169, TEXT, answer)
        for case, rows in {
            "stale": [first, system],
            "fake-answer": [dict(system, text_delta=answer)],
            "progress": [dict(system, text_delta="hidden"), last],
            "tool-name": [dict(system, tool_name="hidden"), last],
            "tool-info": [dict(system, tool_info={}), last],
            "error": [dict(system, error="hidden"), last],
            "unfinished": [dict(system, state=ACTIVE), last],
            "gap": [first, dict(system, step_index=169), step(170, TEXT, answer)],
            "unknown": [dict(system, step_type="hidden"), last],
        }.items():
            with self.subTest(case=case):
                code, data = self.stream(rows)
                self.assertNotEqual(code, 0, data)
                self.assertEqual((data["reason"], data["diagnostic"]["stage"]), ("protocol", "step"))

    def test_gemini_brief_tool_error_recovery(self):
        answer = self.brief_fixture()
        steps = [step(477, TEXT), step(478, TOOL, state=ACTIVE), step(478, TOOL, state="ERROR"),
                 step(479, TOOL, state=ACTIVE), step(479, TOOL),
                 step(480, TEXT, answer[:12], ACTIVE), step(480, TEXT, answer[12:])]
        code, data = self.stream(steps)
        self.assertEqual(code, 0, data)
        self.assertEqual(data["status"], "done")
        self.assertEqual(json.loads(Path(data["record"]).read_text())["evidence"], self.reply["evidence"])
        blocked = json.dumps(dict(status="blocked", reason="test", rework=self.reply["rework"]))
        code, data = self.stream([step(477, TEXT, answer), steps[1],
                                  dict(steps[2], tool_info=None, error=None), step(479, TEXT, blocked)])
        self.assertNotEqual(code, 0)
        self.assertEqual((data["status"], data["reason"]), ("blocked", "test"))

    def test_gemini_brief_tool_error_rejects_invalid_recovery(self):
        answer = self.brief_fixture()
        active, failed = step(478, TOOL, state=ACTIVE), step(478, TOOL, state="ERROR")
        last = step(479, TEXT, answer)
        for case, (rows, options) in {
            "stale": ([step(477, TEXT, answer), active, failed], {}),
            "non-tool": ([step(478, TEXT, state=ACTIVE), step(478, TEXT, state="ERROR"), last], {}),
            "missing-start": ([failed, last], {}),
            "missing-start-name": ([dict(active, tool_name=None), failed, last], {}),
            "missing-name": ([active, dict(failed, tool_name=None), last], {}),
            "missing-info": ([active, {k: v for k, v in failed.items() if k != "tool_info"}, last], {}),
            "text": ([active, dict(failed, text_delta="hidden"), last], {}),
            "explicit": ([active, dict(failed, error="hidden"), last], {}),
            "empty-name": ([active, dict(failed, tool_name=""), last], {}),
            "identity": ([active, dict(failed, model="hidden"), last], {}),
            "reopened": ([active, failed, step(478, TOOL), last], {}),
            "gap": ([active, failed, step(480, TEXT, answer)], {}),
            "aggregate": ([active, failed, last], dict(response=answer+" ")),
            "status": ([active, failed, last], dict(status="FAILED")),
            "evidence": ([active, failed, step(479, TEXT, json.dumps(dict(self.reply, evidence=[])))], {}),
        }.items():
            with self.subTest(case=case):
                code, data = self.stream(rows, **options)
                self.assertNotEqual(code, 0, data)
                self.assertEqual((data["status"], data["reason"]), ("error", "protocol"))
                self.assertNotIn("first_log", data)

    def test_gemini_brief_rejects_stale_and_ambiguous_steps(self):
        answer = self.brief_fixture()
        valid = step(0, TEXT, answer)
        cases = {
            "tool-last": ([valid, step(1, TOOL)], {}),
            "work-last": ([valid], dict(after=[dict(event="tool", text="hidden")])),
            "incomplete": ([step(0, TEXT, answer, ACTIVE)], {}),
            "empty-final": ([valid, step(1, TEXT)], {}),
            "changed-type": ([step(0, TOOL, state=ACTIVE), valid], {}),
            "reopened": ([valid, step(0, TEXT, " ")], {}),
            "unfinished": ([step(0, TOOL, state=ACTIVE), step(1, TEXT, answer)], {}),
            "gap": ([step(0, TOOL), step(2, TEXT, answer)], {}),
            "reverse": ([step(1, TOOL), valid], {}),
            "bad-index": ([dict(valid, step_index=True)], {}),
            "missing-state": ([dict(step_index=0, step_type=TEXT, text_delta=answer)], {}),
            "bad-state": ([dict(valid, state="hidden")], {}),
            "wrong-case": ([dict(valid, state="done")], {}),
            "bad-type": ([dict(valid, step_type="hidden")], {}),
            "tool-text": ([step(0, TOOL, answer)], {}),
            "mixed": ([dict(valid, tool_name="hidden")], {}),
            "bad-delta": ([dict(valid, text_delta=None)], dict(response=answer)),
            "identity": ([dict(valid, model="hidden")], {}),
            "session": ([dict(valid, conversation_id="hidden")], {}),
            "failed": ([valid], dict(status="FAILED")),
            "partial": ([step(0, TEXT, answer[5:])], dict(response=answer)),
            "aggregate": ([step(0, TEXT, "hidden"), step(1, TEXT, answer)], dict(response=answer)),
            "swapped": ([valid], dict(response=answer+" ")),
            "json-across-steps": ([step(0, TEXT, answer[:6]), step(1, TEXT, answer[6:])], {}),
            "oversize": ([step(0, TEXT, answer.ljust(4097))], {}),
            "duplicate-key": ([step(0, TEXT, '{"status":"hidden",'+answer[1:])], {}),
            "trailing": ([step(0, TEXT, answer+"hidden")], {}),
            "shared-log": ([step(0, TEXT, json.dumps(dict(self.reply, rework=(self.project/"log").read_text())))], {}),
        }
        for case, (steps, options) in cases.items():
            with self.subTest(case=case):
                code, data = self.stream(steps, **options)
                self.assertNotEqual(code, 0, data)
                self.assertEqual((data["status"], data["reason"]), ("error", "protocol"))
                self.assertNotIn("first_log", data)

    def test_gemini_brief_protocol_diagnostics(self):
        answer = self.brief_fixture()
        for stage, last, options in [
            ("step", step(1, TOOL), {}),
            ("aggregate", step(1, TEXT, answer), dict(response=answer)),
            ("json", step(1, TEXT, "{hidden"), {}),
            ("evidence", step(1, TEXT, json.dumps(dict(self.reply, rework=(self.project/"log").read_text()))), {}),
        ]:
            with self.subTest(stage=stage):
                code, data = self.stream([step(0, TEXT, answer), last], **options)
                self.assertNotEqual(code, 0)
                self.assertEqual(data["reason"], "protocol")
                self.assertIn("diagnostic", data)
                diagnostic = data["diagnostic"]
                self.assertEqual(diagnostic["stage"], stage)
                self.assertEqual(diagnostic, json.loads(Path(data["record"]).read_text())["diagnostic"])
                if stage == "json":
                    self.assertEqual(diagnostic, dict(stage="json", text_steps=2, answer_chars=7, offset=1))

    def test_short_turn_without_loop(self):
        self.install("copy")
        for name in ("task-loop.py", "task-batch.py"):
            self.worker.with_name(name).unlink()
        for client in ("codex", "gemini"):
            note = self.note()
            preview = self.invoke(client, "ok", *note, run=False)
            self.assertEqual(preview["brief"], note[1])
            self.invoke(client, "compact", *note, reject=True)
            first = self.invoke(client, "compact", *note, "--allow-send")
            self.assertEqual(first["status"], "done")
            self.assertEqual(first["verification"], "client")
            prompt = json.loads((self.project/"args").read_text())[-1]
            self.assertIn(note[1], prompt)
            for value in ("hidden", "TASK_LOOP", "dispatch", "proof"):
                self.assertNotIn(value, prompt)
            resume = ["--resume", SID, "--record", first["record"]]
            next_note = self.note()
            self.invoke(client, "compact", *resume, *next_note, reject=True)
            self.invoke(client, "ok", *resume, reject=True)
            second = self.invoke(client, "compact", *resume, *next_note, "--allow-send")
            self.assertEqual(second["status"], "done")
            prompt = json.loads((self.project/"args").read_text())[-1]
            self.assertNotIn(note[1], prompt)
            self.assertIn(next_note[1], prompt)
            (self.project/"brief.md").write_text("different story")
            self.invoke(client, "compact", *resume, *note, "--allow-send", reject=True)
            (self.project/"brief.md").write_text("Synthetic task")
            old = self.invoke(client)
            self.invoke(client, "ok", *note, "--allow-send", "--record", old["record"],
                        "--resume", SID, reject=True)

    def test_short_turn_rejects_downgrade(self):
        self.install("copy")
        args = [*self.note(), "--allow-send"]
        for flag in ("--checks", "--host-run", "--story", "--feedback"):
            self.invoke("codex", "ok", *args, flag, "unit", reject=True)
        for declaration in ("# Old task\r```task-batch\r{}\r```", "<!-- task-case SAVE unit TASK_CASE saved ok -->", "<!-- TASK-CASE broken",
                            "\ufeff```task-batch", "``task-batch.v1\n{}"):
            (self.project/"brief.md").write_text(declaration)
            self.invoke("codex", "ok", *args, reject=True)
            self.invoke("codex", "ok", reject=True)
        (self.project/"brief.md").write_text("short task")
        info = self.project.stat()
        for suffix in ("active", "json"):
            state = Path(f"/tmp/task-batch-{info.st_dev}-{info.st_ino}.{suffix}")
            state.touch(exist_ok=False)
            try:
                self.invoke("gemini", "ok", *args, reject=True)
            finally:
                state.unlink()

    def test_short_turn_private_file(self):
        self.install("copy")
        flag, path = self.note()
        note = Path(path)
        def reject():
            self.invoke("codex", "ok", flag, path, "--allow-send", reject=True)
        for body in (b"a"*8193, b"", b"   ", b"\xff", b"\x00"):
            note.write_bytes(body)
            reject()
        note.write_text("test")
        note.chmod(0o644)
        reject()
        note.chmod(0o600)
        target = Path(self.note()[1])
        note.unlink()
        note.symlink_to(target)
        reject()
        note.unlink()
        os.link(target, note)
        reject()
        self.invoke("codex", "ok", flag, "brief.md", "--allow-send", reject=True)

    def test_short_turn_evidence(self):
        self.install("copy")
        args = [*self.note(), "--allow-send"]
        for mode in ("self", "tool-match", "conflict", "failed-gate", "missing", "zero", "move", "edit"):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke("codex", mode, *args)["status"], "error")
        self.assertEqual(self.invoke("gemini", "blocked", *args)["status"], "blocked")

    def test_short_turn_self_check_and_gate_log_are_independent(self):
        self.install("copy")
        checker = ROOT/"skills/task-check/scripts/task-check.py"
        (self.base/"checker").write_text(str(checker))
        for command, tool in (("git", shutil.which("git")), ("python3", sys.executable)):
            (self.base/command).symlink_to(tool)
        env = dict(HOME=str(self.project), PATH=str(self.base))
        subprocess.run(["git", "init", "-q"], cwd=self.project, env=env, check=True)
        cfg = self.project/".agents/task-check.json"
        cfg.parent.mkdir()
        unit = dict(argv=["python3", "-I", "-B", "probe.py"], gate="unit", kind="test", timeout=8)
        cfg.write_text(json.dumps(dict(checks=dict(unit=unit))))
        (self.project/"probe.py").write_text("print('TASK_CHECK count=3 skip=0')")
        def check(action, rid):
            result = subprocess.run([sys.executable, "-I", "-B", checker, action, rid],
                                    cwd=self.project, env=env, check=True, capture_output=True)
            return json.loads(result.stdout)
        resume = []
        for phase, mode in (("首交", "explain"), ("受阻", "explain-blocked"), ("续修", "explain"),
                            ("复用门禁日志", "same-log")):
            with self.subTest(phase=phase):
                with tempfile.NamedTemporaryFile(dir="/tmp", prefix="task-check.", delete=False) as note:
                    note.write(("hidden "+phase).encode())
                self.addCleanup(Path(note.name).unlink)
                (self.base/"report").write_text(note.name)
                result = self.invoke("codex", mode, *self.note(), "--allow-send", *resume)
                if mode != "explain-blocked":
                    rid = (self.base/"run-id").read_text()
                    self.addCleanup(check, "clean", rid)
                    row = check("result", rid)
                    self.assertEqual(row["status"], "passed")
                if mode == "same-log":
                    self.assertEqual(result["status"], "error")
                    continue
                record = json.loads(Path(result["record"]).read_text())
                resume = ["--resume", SID, "--record", result["record"]]
                self.assertEqual(record["status"], "blocked" if mode == "explain-blocked" else "done")
                self.assertEqual(Path(record["rework"]).read_text(), "hidden "+phase)
                self.assertEqual(record["evidence"], [] if mode == "explain-blocked" else [row["evidence"]])
                prompt = json.loads((self.project/"args").read_text())[-1]
                self.assertIn(phase, next(line for line in prompt.splitlines() if "rework" in line))

    def test_short_turn_missing_identity_never_inherits(self):
        self.install("copy")
        for client in ("codex", "gemini"):
            first = self.invoke(client, "compact", *self.note(), "--allow-send")
            self.assertEqual(first["status"], "done")
            for resume in ([], ["--resume", SID, "--record", first["record"]]):
                result = self.invoke(client, "tool-match", *self.note(), "--allow-send", *resume)
                self.assertEqual(result["status"], "error")

    def test_batch_cannot_use_legacy(self):
        import runpy
        self.install("copy")
        batch = runpy.run_path(str(self.worker.with_name("task-batch.py")))
        worker = runpy.run_path(str(self.worker))
        self.assertEqual(worker["MARKER"].pattern, batch["MARKER"].pattern)
        self.assertEqual(worker["MARKER"].flags, batch["MARKER"].flags)
        (self.project/"brief.md").write_text("```task-batch\n{}\n```\n")
        self.invoke("codex",run=False,reject=True)
        self.invoke("gemini",run=True,reject=True)

    def test_one_bounded_object(self):
        import runpy
        self.install("copy")
        parse = runpy.run_path(str(self.worker))["parse_answer"]
        for value in ('{"a":1}', '```json\r\n{"a":1}\r\n```'):
            self.assertEqual(parse(value), {"a":1})
        for value in (None, 0, "[]", "null", "a {}", "{} {}", "{}"+" "*8191,
                      '{"a":{"id":1,"id":2}}', '{"a":NaN}', '```json\n{}\n``` text'):
            with self.subTest(value=str(value)[:32]), self.assertRaises(ValueError):
                parse(value)

    def test_installed_contract(self):
        self.install("copy")
        for file in (self.project/"AGENTS.md", self.skill/"SKILL.md"):
            for clause in ("每个 Story", "首次实施或实验前确认一次实施方", "不指定", "原生", "冲突", "复用", "外发", "未答"):
                with self.subTest(file=file.name, clause=clause):
                    self.assertIn(clause, file.read_text())

    def test_install_and_resume(self):
        for mode in ("copy", "symlink"):
            self.install(mode)
            for client in ("codex","gemini"):
                self.assertEqual(self.invoke(client, run=False)["status"], "preview")
                first = self.invoke(client)
                self.assertEqual(first["status"], "done")
                extra = ["--resume", SID, "--record", first["record"]]
                self.assertEqual(self.invoke(client, "ok", *extra)["status"], "done")
                argv = json.loads((self.project/"args").read_text())
                self.assertIn("resume" if client=="codex" else "--conversation", argv)
                self.assertIn(SID, argv)
                self.assertIn(str((self.skill/"references/implementer-protocol.md").resolve()), argv[-1])
                self.assertNotIn("minimate", argv[-1].lower())
                self.assertEqual(self.invoke(client, "wrong", *extra)["status"], "error")
                (self.project/"other.md").touch()
                for pair in (["--model","other"], ["--effort","low"], ["--task","other.md"]):
                    self.invoke(client, "ok", *extra, *pair, reject=True)
                self.invoke("gemini" if client=="codex" else "codex", "ok", *extra, reject=True)
                other = self.base/"second"
                other.mkdir(exist_ok=True)
                (other/"brief.md").touch()
                self.project, original = other, self.project
                self.invoke(client, "ok", *extra, reject=True)
                self.project = original

    def test_gate_request(self):
        self.install("copy")
        request = ["--request-gate", "unit"]
        self.invoke("codex", "ok", *request, reject=True)
        adapter = self.project/"adapter.py"
        adapter.write_text(f"""import runpy
worker = runpy.run_path({str(self.worker)!r})
worker["REQUEST_GATES"]["unit"] = "bash verify.sh unit"
raise SystemExit(worker["main"]())
""")
        self.worker = adapter
        for client in ("codex", "gemini"):
            for invalid in (request*2, ["--request-gate", "unit --arg"],
                            ["--request-gate", "bash verify.sh unit"], ["--request-gate", "lint"]):
                self.invoke(client, "ok", *invalid, reject=True)
            self.assertIsNone(self.invoke(client, run=False)["command"])
            preview = self.invoke(client, "ok", *request, run=False)
            self.assertEqual(preview["request_gate"], "unit")
            self.assertEqual(preview["command"], "bash verify.sh unit")
            brief = self.note()
            short = self.invoke(client, "compact", *request, *brief, "--allow-send")
            self.assertEqual(short["status"], "done")
            recovered = self.invoke(client, "compact", *brief, "--allow-send", "--resume", SID,
                                    "--record", short["record"])
            self.assertIsNone(recovered["request_gate"])
            self.assertNotIn("bash verify.sh unit", json.loads((self.project/"args").read_text())[-1])
            first = self.invoke(client, "ok", *request)
            self.assertEqual(first["status"], "done")
            self.assertEqual(json.loads(Path(first["record"]).read_text())["request_gate"], "unit")
            argv = json.loads((self.project/"args").read_text())
            self.assertIn("bash verify.sh unit", argv[-1])
            self.assertEqual("--sandbox" in argv, client == "gemini")
            self.assertEqual("--approve-for-me" in argv, client == "codex")
            self.assertNotIn("--ignore-rules", argv)
            self.assertEqual("--ignore-user-config" in argv, client == "codex")
            resume = ["--resume", SID, "--record", first["record"]]
            resumed = self.invoke(client, "ok", *resume)
            self.assertIsNone(resumed["request_gate"])
            argv = json.loads((self.project/"args").read_text())
            self.assertNotIn("bash verify.sh unit", argv[-1])
            self.assertNotIn("--approve-for-me", argv)
            self.assertIn("禁提权", argv[-1])
            self.assertEqual(self.invoke(client, "blocked", *resume, *request)["status"], "blocked")
            self.assertEqual(self.invoke(client, "failed-gate", *request)["status"], "error")

    def test_helium_medium(self):
        self.install("copy")
        model = ["--model", "gemini-helium-medium"]
        self.invoke("gemini", "helium", *model, "--effort", "high", reject=True)
        self.assertEqual(self.invoke("gemini", "helium", *model)["verification"], "client-init")
        self.assertEqual(self.invoke("gemini", "ok", *model)["status"], "error")

    def test_observed_sources(self):
        self.install("copy")
        for client in ("codex", "gemini"):
            for mode, expected in (("tool-match", [] if client=="codex" else ["model"]),
                                   ("ok", ["effort", "model"]),
                                   ("terminal", ["effort", "model"])):
                with self.subTest(client=client, mode=mode):
                    result = self.invoke(client, mode)
                    self.assertEqual(result["status"], "done")
                    self.assertEqual(result["observed"], expected)
            with self.subTest(client=client, mode="tool-conflict"):
                self.assertEqual(self.invoke(client, "tool-conflict")["status"], "error")

    def test_fail_closed(self):
        self.install("symlink")
        for client in ("codex","gemini"):
            if client == "codex":
                result = self.invoke(client, "self")
                self.assertEqual(result["status"], "done")
                self.assertEqual(result["verification"], "worker-reported")
                self.assertEqual(result["observed"], [])
            for mode in ("timeout","missing","fail","conflict"):
                with self.subTest(client=client, mode=mode):
                    result = self.invoke(client, mode)
                    self.assertNotEqual(result["status"], "done")
                    if mode == "timeout":
                        self.assertEqual(result["reason"], "timeout")
            self.invoke(client,"ok","--task","../brief.md",reject=True)


if __name__ == "__main__":
    unittest.main()
