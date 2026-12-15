"""Exercise the installed probe with local, synthetic Codex session records."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
THREAD = "01941f29-7c00-7000-8000-000000000001"  # 2025-01-01 UTC
OTHER = THREAD[:-1] + "2"


def event(kind, **fields):
    return {"type": "event_msg", "payload": {"type": kind, **fields}}


def active(turn="t", effort="high"):
    return [event("task_started", turn_id=turn),
            {"type": "turn_context", "payload": {"turn_id": turn, "effort": effort}}]


class ProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.root.cleanup)
        dest = Path(cls.root.name) / "skill copies"
        subprocess.run(["bash", str(ROOT / "scripts/install-skills.sh"), "--target", str(dest),
                        "--mode", "copy", "--skill", "task-implement"],
                       check=True, stdout=subprocess.DEVNULL)
        cls.script = dest / "task-implement/scripts/codex-effort.py"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = dict(os.environ, CODEX_HOME=temp.name, CODEX_THREAD_ID=THREAD)

    def session(self, *events, folder="2024/12/31", thread=THREAD, identity=None):
        path = self.home / "sessions" / folder / f"rollout-test-{thread}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"type": "session_meta", "payload": {"id": identity or thread}}
        path.write_text("".join(json.dumps(e) + "\n" for e in (meta, *events)))
        return path

    def expect(self, level="unknown"):
        result = subprocess.run([sys.executable, "-I", "-B", str(self.script)],
                                env=self.env, cwd=self.home, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (int(level == "unknown"), level + "\n", ""))

    def test_active_thread_and_turn_only(self):
        self.session(*active(effort="medium"), thread=OTHER)
        path = self.session(*active(), event("agent_message", message="private: effort=low"))
        before = path.read_bytes()
        self.expect("high")
        self.assertEqual(path.read_bytes(), before)
        self.env["CODEX_THREAD_ID"] = OTHER
        self.expect("medium")

    def test_model_switch_and_resume(self):
        self.session(*active(), event("task_complete", turn_id="t"),
                     *active("next", "xhigh"))
        self.expect("xhigh")

    def test_missing_or_wrong_turn_never_uses_previous_high(self):
        for events in ([event("task_started", turn_id="next")],
                       [active("other")[1]], [event("turn_aborted")],
                       [event("task_complete")], active("next", None), active("next", "unknown")):
            with self.subTest(events=events):
                self.session(*active(), *events)
                self.expect()

    def test_missing_or_mismatched_session(self):
        (self.home / "config.toml").write_text('model_reasoning_effort = "high"')
        self.expect()
        self.session(*active(), identity=OTHER)
        self.expect()
        self.session(*active())
        self.session(*active(), folder="2025/01/01")
        self.expect()
        for value in ("", "../other", "*", OTHER):
            self.env["CODEX_THREAD_ID"] = value
            self.expect()

    def test_damaged_transcript(self):
        for tail in (b'{"private":', b'not-json\n', b'{}\n'):
            path = self.session(*active())
            with path.open("ab") as out:
                out.write(tail)
            self.expect()


if __name__ == "__main__":
    unittest.main()
