"""Only synthetic Git worktrees and local tools."""
import fcntl
import json
import runpy
from types import SimpleNamespace
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT/"skills/task-check/scripts/task-check.py"
OK = "print('TASK_CHECK count=3 skip=2')"


class Runner(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base/"a project"
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.cfg = self.root/".agents/task-check.json"
        self.cfg.parent.mkdir()
        self.tool = self.root/"probe.py"
        self.tool.write_text(OK)
        self.entry = dict(argv=["python3", "-I", "-B", "probe.py"], timeout=8,
                          gate="unit", kind="test")
        self.config = {"checks": {"unit": self.entry}}
        self.save()

    def save(self):
        self.cfg.write_text(json.dumps(self.config))

    def call(self, *args, code=0, cwd=None, script=SCRIPT):
        p = subprocess.run([sys.executable, "-I", "-B", script, *args], cwd=cwd or self.root,
                           env=dict(os.environ, FAKE_API_TOKEN="secret", PYTHONPATH="sensitive"),
                           capture_output=True, text=True, timeout=15)

        self.assertRegex(p.stderr, r"^(?:run=[a-f0-9]{16}\n)?$")
        self.assertLess(len(p.stdout), 10000)
        self.assertNotIn("secret", p.stdout)
        data = json.loads(p.stdout)
        if args[0] == "run" and data.get("run"):
            self.addCleanup(self.clean, data["run"])
        self.assertEqual(p.returncode, code, p.stdout+p.stderr)
        return data

    def clean(self, rid):
        subprocess.run([sys.executable, "-I", "-B", SCRIPT, "clean", rid], cwd=self.root,
                       stdout=subprocess.DEVNULL, check=False)

    def declared(self):
        src = self.root/"src"
        src.mkdir()
        (src/"example.py").write_text("old")
        self.tool.write_text("print('TASK_CHECK count=3 skip=0')")
        self.config["inputs"] = {"unit":["probe.py","src/"]}
        self.save()
        return src

    def test_reuse_tracks_contents_without_upgrading_result(self):
        src = self.declared()
        row = self.call("run", "unit")
        rid = row["run"]
        (self.root/"unrelated").touch()
        self.assertEqual(self.call("result", rid, code=1)["status"], "stale")
        proof = self.call("reuse", "unit", rid)
        self.assertEqual((proof["run"], proof["check"], proof["requested"], proof["count"],
                          proof["scope"], proof["status"]), (rid,"unit","unit",3,"inputs","reusable"))
        self.assertNotIn("evidence", proof)
        self.assertEqual(self.call("result", rid, code=1)["status"], "stale")
        self.call("reuse", "unit", rid, "--dispatch", "a"*32, code=2)
        example = src/"example.py"
        example.write_text("new")
        self.call("reuse", "unit", rid, code=2)
        example.write_text("old")
        self.call("reuse", "unit", rid)
        example.chmod(0o700)
        self.call("reuse", "unit", rid, code=2)
        example.unlink()
        self.call("reuse", "unit", rid, code=2)
        example.write_text("old")
        (src/"added").touch()
        self.call("reuse", "unit", rid, code=2)
        (src/"added").unlink()
        self.tool.write_text("pass")
        self.call("reuse", "unit", rid, code=2)

    def test_reuse_requires_complete_input_tree(self):
        src = self.declared()
        (self.root/".gitignore").write_text("ignored\n")
        rid = self.call("run", "unit")["run"]
        (src/"ignored").touch()
        self.call("reuse", "unit", rid, code=2)
        self.call("reuse", "unit", self.call("run", "unit")["run"], code=2)
        (src/"ignored").unlink()
        (src/"link").symlink_to(self.tool)
        self.call("reuse", "unit", rid, code=2)
        (src/"link").unlink()
        (src/"example.py").unlink()
        self.call("reuse", "unit", rid, code=2)
        self.config["inputs"] = {"unit":["missing"]}
        self.save()
        self.call("reuse", "unit", self.call("run", "unit")["run"], code=2)
        self.config["inputs"] = {"unit":[".gitignore"]}
        self.save()
        self.call("reuse", "unit", self.call("run", "unit")["run"], code=2)

    def test_reuse_rejects_invalid_declarations(self):
        self.config["checks"]["host"] = dict(kind="external", gate="integration")
        for options in ({"inputs":{"host":["probe.py"]}}, {"inputs":{"bad":["probe.py"]}},
                        {"covers":{"unit":["unit"]}}, {"covers":{"unit":["host"]}},
                        {"covers":{"host":["unit"]}}, {"covers":{"unit":["bad"]}},
                        {"inputs":{"unit":[]}}, {"inputs":{"unit":["src//"]}},
                        {"inputs":{"unit":[".git/config"]}}, {"inputs":{"unit":["../file"]}},
                        {"inputs":{"unit":["/tmp"]}}, {"inputs":{"unit":["probe.py","probe.py"]}}):
            self.cfg.write_text(json.dumps(dict(self.config, **options)))
            self.call("list", code=2)

    def test_reuse_binds_runner_configuration_and_environment(self):
        self.declared()
        script = self.base/"runner.py"
        shutil.copyfile(SCRIPT, script)
        rid = self.call("run", "unit", script=script)["run"]
        self.call("reuse", "unit", rid, script=script)
        script.write_text(script.read_text()+"\n# changed")
        self.call("reuse", "unit", rid, code=2, script=script)
        shutil.copyfile(SCRIPT, script)
        from unittest.mock import patch
        with patch.dict(os.environ, LANG="test-change"):
            self.call("reuse", "unit", rid, code=2, script=script)
        self.entry["timeout"] += 1
        self.save()
        self.call("reuse", "unit", rid, code=2, script=script)

    def test_reuse_rechecks_child_tools_and_declared_inputs(self):
        from unittest.mock import patch
        src = self.declared()
        binary = self.base/"test-tool"
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o700)
        self.config["checks"]["lint"] = dict(kind="check", gate="lint", timeout=2, argv=[binary.name])
        self.config["covers"] = {"unit":["lint"]}
        self.config["inputs"]["lint"] = ["lint.cfg"]
        dep = self.root/"lint.cfg"
        dep.write_text("a")
        self.save()
        with patch.dict(os.environ, PATH=str(self.base)+":"+os.environ["PATH"]):
            rid = self.call("run", "unit")["run"]
            (self.root/"unrelated").touch()
            self.call("reuse", "lint", rid)
            dep.write_text("b")
            self.call("reuse", "lint", rid, code=2)
            dep.write_text("a")
            self.call("reuse", "lint", rid)
            binary.write_text("#!/bin/sh\nexit 1\n")
            self.call("reuse", "lint", rid, code=2)
            os.link(self.tool, src/"alias")
            self.assertNotIn("binding", self.call("run", "unit"))

    def test_reuse_refuses_inputs_invalidated_by_the_command(self):
        self.declared()
        (self.root/".gitignore").write_text("ignored\n")
        self.tool.write_text("open('src/ignored','w').close()\nprint('TASK_CHECK count=3 skip=0')")
        row = self.call("run", "unit")
        self.assertNotIn("binding", row)
        self.call("reuse", "unit", row["run"], code=2)

    def test_reuse_refuses_failure_skip_and_empty(self):
        self.declared()
        for script, code in [(OK,0),("pass",1),("raise SystemExit(1)",1)]:
            self.tool.write_text(script)
            rid = self.call("run", "unit", code=code)["run"]
            self.call("reuse", "unit", rid, code=2)

    def test_reuse_source_only_and_damaged_evidence(self):
        self.tool.write_text("print('TASK_CHECK count=3 skip=0')")
        row = self.call("run", "unit")
        rid = row["run"]
        self.assertEqual(self.call("reuse", "unit", rid)["scope"], "source")
        path = Path(f"/tmp/task-check-{row['project']}-{rid}.json")
        original = path.read_bytes()
        for changes in (dict(dispatch="e"*32), dict(host=True), dict(elapsed_ms=123456789)):
            path.write_text(json.dumps(dict(json.loads(original), **changes)))
            self.call("reuse", "unit", rid, code=2)
        old = json.loads(original)
        old.pop("binding")
        path.write_text(json.dumps(old))
        self.call("result", rid)
        self.call("reuse", "unit", rid, code=2)
        path.write_bytes(original)
        log = Path(row["log"])
        saved = log.read_bytes()
        log.write_bytes(b"tamper\n"+saved)
        self.call("reuse", "unit", rid, code=2)
        log.write_bytes(saved)
        (self.root/"unrelated").touch()
        self.call("reuse", "unit", rid, code=2)

    def test_reuse_requires_direct_reviewed_coverage_and_real_test_counts(self):
        self.config["checks"].update(full=dict(self.entry, gate="full"),
                                     lint=dict(self.entry, gate="lint", kind="check"))
        self.config["covers"] = {"full":["unit","lint"]}
        self.save()
        self.tool.write_text("print('TASK_CHECK count=3 skip=0')")
        rid = self.call("run", "full")["run"]
        lint = self.call("reuse", "lint", rid)
        self.assertEqual((lint["check"], lint["requested"], lint["count"]), ("full","lint",0))
        self.call("reuse", "unit", rid, code=2)
        self.call("reuse", "full", self.call("run", "unit")["run"], code=2)
        marker = "print('TASK_COVER unit count=2 skip=0')\n"
        for bad in (marker*2, marker.replace("2","4"), marker.replace("2","0"),
                    marker.replace("skip=0","skip=1"),marker.replace("unit","another")):
            self.tool.write_text(bad+"print('TASK_CHECK count=3 skip=0')")
            self.call("reuse", "unit", self.call("run", "full")["run"], code=2)
        self.tool.write_text(marker+"print('TASK_CHECK count=3 skip=0')")
        rid = self.call("run", "full")["run"]
        self.assertEqual(self.call("reuse", "unit", rid)["count"], 2)
        self.config["inputs"] = {"full":["probe.py"],"unit":["probe.py"],"lint":["probe.py"]}
        self.save()
        rid = self.call("run", "full")["run"]
        (self.root/"unrelated").touch()
        self.assertEqual(self.call("reuse", "unit", rid)["scope"], "inputs")

    def test_install_and_fallback(self):
        for mode in ("copy", "symlink"):
            target = self.base/mode
            subprocess.run(["bash", ROOT/"scripts/install-skills.sh", "--target", target,
                            "--skill", "task-check", "--mode", mode], check=True, capture_output=True)
            script = target/"task-check/scripts/task-check.py"
            self.assertEqual(list(target.iterdir()), [target/"task-check"])
            self.assertIn("unit", self.call("list", script=script)["checks"])
            self.call("run", "unit", script=script)
        self.cfg.unlink()
        self.addCleanup(self.save)
        self.assertEqual(self.call("list", code=2)["reason"], "use-project-entry")
        self.call("run", "unit", cwd=self.base, code=2)

    def test_batch_missing_story_does_not_run(self):
        self.tool.write_text("open('ran','w').close()")
        self.call("run","unit","--story","a"*32,"--dispatch","d"*32,code=2)
        self.call("run","unit","--story","a"*32,code=2)
        self.assertFalse((self.root/"ran").exists())

    def test_private_and_current(self):
        self.tool.write_text("import os,sys\nassert 'FAKE_API_TOKEN' not in os.environ and 'PYTHONPATH' not in os.environ\n"
                             "print('secret'*10000)\nprint('diagnostic', file=sys.stderr)\n"+OK)
        result = self.call("run", "unit")
        rid = result["run"]
        log = Path(result["log"])
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        self.assertIn("diagnostic", log.read_text())
        self.assertIn("secret", log.read_text())
        self.assertEqual(self.call("result", rid)["evidence"],
                         dict(gate="unit", count=3, skip=2, exit=0, log=str(log)))
        other = self.base/"other"
        shutil.copytree(self.root, other)
        for cmd in ("status", "result", "clean"):
            self.call(cmd, rid, code=2, cwd=other)
        self.tool.write_text("pass")
        self.assertEqual(self.call("result", rid, code=1)["status"], "stale")
        self.call("clean", rid)
        self.assertFalse(log.exists())
        self.call("status", rid, code=2)

    def test_malformed_and_privilege(self):
        for patch in [dict(argv=[]), dict(argv=["../tool"]), dict(argv=["a", "../wrong"]),
                      dict(argv=["sh", "-c", "id"]), dict(timeout=True), dict(timeout=0),
                      dict(timeout=20000), dict(extra=True), dict(kind="other"), dict(gate="../bad")]:
            self.config["checks"]["unit"] = dict(self.entry, **patch)
            self.save()
            self.call("list", code=2)
        self.cfg.write_text('{"checks":{},"checks":{}}')
        self.call("list", code=2)
        self.config["checks"] = {"smoke": dict(kind="external", gate="smoke db")}
        self.save()
        self.assertEqual(self.call("run", "smoke", code=2)["reason"], "external-host")
        self.call("run", "smoke", "--authorized", code=2)
        self.call("run", "../bad", code=2)
        self.call("clean", "../bad", code=2)
        moved = self.base/"config"
        self.cfg.rename(moved)
        self.cfg.symlink_to(moved)
        self.call("list", code=2)

    def test_failures(self):
        for script, rc, reason in [("pass", 0, "counts"), ("print('TASK_CHECK count=0 skip=3')", 0, "counts"),
                                   (OK+"\nraise SystemExit(19)", 19, "command"),
                                   (OK+"\nopen('edited','w').close()", 0, "source-changed")]:
            self.tool.write_text(script)
            row = self.call("run", "unit", code=1)
            self.assertEqual((row["exit"], row["reason"]), (rc, reason))
            self.assertNotIn("evidence", row)
        self.entry.update(argv=["nonexistent-tool-349271"], kind="check", gate="lint")
        self.save()
        self.assertEqual(self.call("run", "unit", code=1)["reason"], "missing-tool")

    def test_timeout_offers_cleanup(self):
        self.entry["timeout"]=1
        self.save()
        marker=self.base/"cleaned"
        self.tool.write_text(f"""import signal,time,sys
from pathlib import Path
def stop(*args):
    Path({str(marker)!r}).touch()
    sys.exit(143)
signal.signal(signal.SIGTERM,stop)
time.sleep(20)
""")
        row=self.call("run","unit",code=1)
        self.assertTrue(row["timeout"])
        self.assertTrue(marker.exists())

    def test_timeout_and_busy(self):
        self.entry["timeout"] = 2
        self.save()
        lock = self.base/"held"
        self.tool.write_text(f"""import os, time, fcntl
if not os.fork():
    with open({str(lock)!r}, 'w') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        time.sleep(20)
time.sleep(20)
""")
        with subprocess.Popen([sys.executable, "-I", "-B", SCRIPT, "run", "unit"], cwd=self.root,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            import time
            for _ in range(100):
                if lock.exists() or proc.poll() is not None:
                    break
                time.sleep(.03)
            self.assertTrue(lock.exists())
            self.assertEqual(self.call("run", "unit", code=2)["reason"], "busy")
            active = self.call("status", proc.stderr.readline().strip().split("=")[1])
            self.assertEqual(active["status"], "running")
            self.call("clean", active["run"], code=2)
            row = json.loads(proc.communicate(timeout=5)[0])
            self.addCleanup(self.clean, row["run"])
            self.assertTrue(row["timeout"])
            self.assertEqual(proc.returncode, 1)
            with lock.open() as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_existing_worker_accepts_export(self):
        worker = runpy.run_path(str(ROOT/"skills/task-implement/scripts/task-worker.py"))
        proof = self.call("run", "unit")["evidence"]
        for client in ("codex", "gemini"):
            events = worker["Events"](SimpleNamespace(client=client, model="sample", effort="medium"))
            events.complete = True
            for count in (3, 0):
                events.answer = json.dumps(dict(status="done", model="sample", effort="medium",
                                                reason="none", gates=["unit"],
                                                evidence=[dict(proof, count=count)]))
                if count:
                    self.assertEqual(events.report()["evidence"], [proof])
                else:
                    self.assertRaises(ValueError, events.report)

    def test_record_swap_and_new_source(self):
        row = self.call("run", "unit")
        record = Path(f"/tmp/task-check-{row['project']}-{row['run']}.json")
        original = record.read_bytes()
        try:
            fake = json.loads(original)
            fake["log"] = str(self.tool)
            record.write_text(json.dumps(fake))
            self.call("clean", row["run"], code=2)
            self.assertEqual(self.tool.read_text(), OK)
        finally:
            record.write_bytes(original)
        (self.root/"untracked").touch()
        self.assertEqual(self.call("status", row["run"], code=1)["status"], "stale")

    def test_swapped_configuration_is_not_read(self):
        row = self.call("run", "unit")
        replacement = self.base/"out-of-tree"
        replacement.write_text("invalid")
        self.cfg.unlink()
        self.cfg.symlink_to(replacement)
        self.addCleanup(self.save)
        self.addCleanup(self.cfg.unlink)
        self.call("result", row["run"], code=2)

    def test_bare_symlink(self):
        other = self.base/"out-of-tree"
        self.tool.rename(other)
        self.tool.symlink_to(other)
        self.call("list", code=2)
        self.call("run", "unit", code=2)

    def test_clean_forged_prefix(self):
        self.config["log_prefix"] = "project-check"
        self.save()
        row = self.call("run", "unit")
        rid = row["run"]
        state = Path(f"/tmp/task-check-{row['project']}-{rid}.json")
        original = state.read_bytes()
        other = Path(f"/tmp/other-check.{rid}")
        other.touch(mode=0o600, exist_ok=False)
        try:
            other.write_text("unrelated")
            state.write_text(json.dumps(dict(json.loads(original), log=str(other), inode=other.stat().st_ino)))
            p = subprocess.run([sys.executable, "-I", "-B", SCRIPT, "clean", rid], cwd=self.root,
                               capture_output=True)
            self.assertTrue(other.exists(), "removed unrelated private file")
            self.assertEqual(p.returncode, 2)
            self.assertTrue(state.exists())
        finally:
            other.unlink(missing_ok=True)
            state.touch(mode=0o600, exist_ok=True)
            state.write_bytes(original)

    def test_duplicate_counts(self):
        self.tool.write_text("print('TASK_CHECK count=0 skip=3')\n"+OK)
        self.assertEqual(self.call("run", "unit", code=1)["reason"], "counts")

    def test_partial_trailing_line(self):
        suffix = "TASK_CHECK count=3 skip=2\n".ljust(256, "\n")
        self.tool.write_text(f"print('x'*100000 + {suffix!r}, end='')")
        self.assertEqual(self.call("run", "unit", code=1)["reason"], "counts")

    def test_log_swap(self):
        row = self.call("run", "unit")
        log = Path(row["log"])
        original = log.with_suffix(log.suffix+".saved")
        log.rename(original)
        try:
            log.symlink_to(self.tool)
            for cmd in ("result", "clean"):
                self.call(cmd, row["run"], code=2)
            self.assertEqual(self.tool.read_text(), OK)
        finally:
            log.unlink(missing_ok=True)
            original.rename(log)


if __name__ == "__main__":
    unittest.main()
