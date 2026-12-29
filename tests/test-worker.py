"""Only synthetic executables on PATH. No client, user home or project scripts."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SID = '11111111-1111-4111-8111-111111111111'
FAKE = r'''
import json, os, pathlib, sys, time
p = pathlib.Path
assert not os.getenv("FAKE_API_KEY")
p("args").write_text(json.dumps(sys.argv))
mode = p("mode").read_text()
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
        return result

    def test_batch_cannot_use_legacy(self):
        self.install("copy")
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
            for clause in ("实施方", "只问一次", "不指定", "原生", "换 Story", "冲突", "复用", "外发", "未答"):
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
