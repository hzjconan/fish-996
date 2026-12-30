"""Offline contract and lifecycle tests, with synthetic project data only."""
import fcntl
import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BATCH = ROOT/"skills/task-implement/scripts/task-batch.py"
OLD = ROOT/"tests/fixtures/delivery/short.md"


def step(key, deps, own, joint=()):
    return dict(id=key, needs=deps, goal="deliver "+key, scope=["src/"+key], contracts=["C1"],
                owns=[own], joint=list(joint), checks=[], risk="low", checkpoint=None)


def sample():
    return dict(version=1, contracts=["C1"], acceptance={"a":[], "b":[], "g":[]},
                batches=[step("A", [], "a"), step("B", ["A"], "b", ["a"])],
                final=["g"], checks=[], pause=[])


def render(data):
    return "# Delivery\n```task-batch\n"+json.dumps(data)+"\n```\n"


def proof(manual=(), cases=(), runs=()):
    row = dict(entry="lookup",effect="returned value",counterexample="empty",adjacent="reload")
    return dict(manual={k:dict(row,reference="ref-"+k,authorized=True) for k in manual},
                cases={k:dict(row) for k in cases},runs=list(runs))


class Plans(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.task = self.root/"docs/handoffs/test-handoff.md"
        self.task.parent.mkdir(parents=True)

    def cli(self, *args, error=None):
        before = sorted(self.root.rglob("*"))
        p = subprocess.run([sys.executable, "-I", "-B", BATCH, "inspect", *args],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(before, sorted(self.root.rglob("*")))
        self.assertEqual(p.returncode, 2 if error else 0, (p.stdout,p.stderr))
        if error:
            self.assertEqual(p.stderr.strip(), error)
            self.assertFalse(p.stdout)
        else:
            return json.loads(p.stdout)

    def inspect(self, data, *args, error=None):
        self.task.write_text(data if isinstance(data,str) else render(data))
        return self.cli(str(self.task.relative_to(self.root)), *args, error=error)

    def test_single(self):
        self.assertEqual(self.cli(), {"mode":"single"})
        self.assertEqual(self.inspect(OLD.read_text()), {"mode":"single"})
        self.assertEqual(self.inspect("# 高风险权限缺陷，独立复审"), {"mode":"single"})

    def test_c1_06_examples(self):
        for text in ("```\ntask-batch.py inspect work.md\n```", "run ``task-batch.py inspect work.md``"):
            with self.subTest(text=text):
                self.assertEqual(self.inspect(text),{"mode":"single"})

    def test_r3_broken_header(self):
        raw = (BATCH.parents[1]/"references/batches.md").read_text()
        self.assertEqual(self.inspect(raw)["mode"],"multi")
        for header in ("``task-batch","```task-batch.v2","`task-batch","~~~task-batch.v1"):
            with self.subTest(header=header):
                bad = raw.replace("```task-batch",header,1)
                self.inspect(bad,error="batch-plan")
                self.inspect(render(sample())+bad,error="batch-plan")

    def test_r3_plain_examples(self):
        for old in ("``task-batch.py inspect work.md``", "``task-batch``",
                    "```sh\ntask-batch.py inspect work.md\n```", "```\ntask-batch.py inspect work.md\n```"):
            with self.subTest(old=old):
                self.assertEqual(self.inspect(old),{"mode":"single"})

    def test_r1_03_bom(self):
        data=sample()
        raw=render(data).split("\n",1)[1]
        self.assertEqual(self.inspect("\ufeff"+raw),dict(mode="multi",plan=data))
        self.inspect("\ufeff"+raw,"--main",error="mode-conflict")
        self.inspect("\ufeff"+raw.replace("task-batch","task-batch.v2"),error="batch-plan")
        self.assertEqual(self.inspect("\ufeff"+OLD.read_text()),{"mode":"single"})

    def test_main_conflict(self):
        self.inspect(sample(), "--main", error="mode-conflict")

    def test_stable_ownership(self):
        s = sample()
        self.assertEqual(self.inspect(s), dict(mode="multi", plan=s))
        self.assertEqual(self.inspect(s), self.inspect(s))

    def test_bad_plans(self):
        for field, value in [("version",2), ("version",True), ("pause",["C"]),
                             ("batches",[]), ("final",[]), ("final",["a","g"]),
                             ("checks",["unreviewed"]), ("command","echo"),
                             ("acceptance",{"a":[], "b":[], "g":["missing"]})]:
            with self.subTest(field=field,value=value):
                self.inspect(dict(sample(), **{field:value}),error="batch-plan")
        for index, field, value in [(0,"needs",["B"]), (1,"needs",["B"]), (1,"needs",["X"]),
                                    (1,"id","A"),(1,"id"," "), (1,"owns",["b","a"]),
                                    (0,"joint",["b"]), (0,"contracts",["C2"]), (1,"goal",""),
                                    (0,"scope",[]), (1,"checks",["echo x"])]:
            with self.subTest(field=field,value=value):
                s = sample()
                s["batches"][index][field] = value
                if index==0 and field=="needs":
                    self.inspect(s,error="batch-plan")  # cycle
                    s["batches"][1]["needs"] = []  # reversed edge only
                self.inspect(s,error="batch-plan")

    def test_broken_declaration(self):
        s = render(sample())
        for raw in (s+s, s[:-4], s.replace("task-batch","TASK-BATCH"),
                    s.replace('"a": []','"a": [],"a":[]'), s.replace('"owns"', '"other"'),
                    s.replace('```task-batch', '```task-batch v2'), s.replace("1,", "NaN,")):
            with self.subTest(raw=raw):
                self.inspect(raw,error="batch-plan")

    def test_case_binding(self):
        cfg = self.root/".agents/task-check.json"
        cfg.parent.mkdir()
        cfg.write_text(json.dumps({"checks":{"unit":{"kind":"test","gate":"unit",
                                                        "timeout":5,"argv":["true"]}}}))
        s = sample()
        s["acceptance"]["a"] = ["X"]
        s["batches"][0]["checks"] = ["unit"]
        s["batches"][1]["checks"] = ["unit"]
        case = "<!-- task-case X unit TASK_CASE x ok -->\n"
        self.assertEqual(self.inspect(case+render(s))["plan"], s)
        self.inspect(render(s), error="batch-plan")
        self.inspect(case+case+render(s), error="batch-plan")
        self.inspect(case+render(sample()), error="batch-plan")
        s["batches"][1]["checks"] = []
        self.inspect(case+render(s), error="batch-plan")


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.task = "work.md"
        self.plan = sample()
        self.plan["acceptance"]["c"] = []
        self.plan["batches"].append(step("C",["B"],"c"))
        self.git("init","-q")
        self.git("commit","--allow-empty","-qm","init")
        self.entry = self.root/"api.py"
        self.entry.write_text("def lookup(): pass\n")
        info = self.root.stat()
        self.lock = Path(f"/tmp/mm-worker-{info.st_dev}-{info.st_ino}.lock")
        self.record = Path(f"/tmp/task-batch-{info.st_dev}-{info.st_ino}.json")
        self.runs_for_cleanup = []
        self.addCleanup(self.cleanup_runs)
        self.anchor = self.record.with_suffix(".active")
        self.assertFalse(self.anchor.exists())
        self.addCleanup(self.anchor.unlink, missing_ok=True)
        self.assertFalse(self.record.exists())
        self.addCleanup(self.record.unlink, missing_ok=True)
        if not self.lock.exists():
            self.addCleanup(self.lock.unlink, missing_ok=True)

    def git(self, *args):
        subprocess.run(["git","-c","user.name=fixture","-c","user.email=test@example.invalid",*args],
                       cwd=self.root, check=True, capture_output=True)

    def call(self, *args, body=None, error=None):
        p = subprocess.run([sys.executable,"-I","-B",getattr(self,"batch_script",BATCH),*args],cwd=self.root,
                           input=json.dumps(body), text=True, capture_output=True)
        self.assertEqual(p.returncode, 2 if error else 0, (p.stdout,p.stderr))
        if error:
            self.assertEqual(p.stderr.strip(),error)
            self.assertFalse(p.stdout)
        else:
            return json.loads(p.stdout)

    def begin(self, auto=True, replacements=()):
        self.auto = auto
        self.target = dict(channel="native",client="fixture",model="test-model",effort="medium")
        (self.root/self.task).write_text(getattr(self,"markers","")+render(self.plan))
        self.current = self.call("start",self.task)
        self.assertEqual(self.current["phase"],"pending")
        self.assertEqual(self.record.stat().st_mode & 0o777,0o600)

        self.act("strategy",default=self.target,overrides={},replace=list(replacements))

    def token(self):
        return self.current["story"],self.current["revision"]

    def act(self, op, error=None, **fields):
        if op=="repair" and not error and self.current["phase"] in ("pending","awaiting-review"):
            self.act("register",finding=self.finding(fields["issue"],fields["batch"]),basis="confirmed")
        if op=="verify" and fields.get("evidence") in ("host1","host"):
            batch=self.current["batch"]
            due=next(b for b in self.plan["batches"] if b["id"]==batch)
            fields["evidence"]=proof(due["owns"]+due["joint"])
        result = self.call("apply",*self.token(), body=dict(op=op,**fields),error=error)
        if not error and op!="clean":
            self.current = result
            if self.auto and op=="next":
                return self.native()
        return result

    def report(self, **changes):
        summary = dict(entry="api.py",symbol="lookup",counterexample="empty_input",
                       evidence=["E1"],gaps=[],impact=["C1"])
        return dict(batch=self.current["batch"],dispatch=self.current["dispatch"],
                    summary=dict(summary,**changes))

    def finish(self, name):
        self.assertEqual(self.current["batch"],name)
        self.act("deliver",**self.report())
        self.assertEqual(self.current["phase"],"reported")
        self.act("next",error="phase")
        self.act("verify",dispatch=self.current["dispatch"],evidence="host1")

    def test_pause_and_continue(self):
        self.begin()
        self.act("pause",after="B")
        self.act("next")
        self.finish("A")
        self.act("next")
        self.finish("B")
        self.assertEqual(self.current["phase"],"paused")
        self.assertEqual(self.current["count"],2)
        self.act("next",error="phase")
        self.act("continue")
        self.act("continue",error="phase")
        self.act("next")
        self.act("next",error="phase")
        self.assertEqual(self.current["count"],3)
        self.finish("C")
        self.assertEqual(self.current["phase"],"awaiting-review")
        self.act("next",error="phase")

    def test_late_pause_interrupt_cancel(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("next")
        self.act("pause",after="A")
        self.finish("B")
        self.assertEqual(self.current["phase"],"paused")
        self.act("continue")
        self.act("next")
        self.act("stop")
        self.act("continue",error="phase")
        self.act("cancel",error="writer-unknown")
        self.act("stopped",dispatch=self.current["dispatch"])
        self.act("cancel")
        self.act("next",error="phase")
        old = self.token()
        self.act("clean")
        self.assertFalse(self.record.exists())
        self.begin()
        self.assertNotEqual(old[0],self.current["story"])
        self.call("apply",*old,body={"op":"clean"},error="stale-story")
        self.assertTrue(self.record.exists())

    def test_blocked_and_forged(self):
        self.begin()
        self.act("next")
        self.act("deliver",error="wrong-dispatch",**dict(self.report(),batch="B"))
        self.act("verify",dispatch=self.current["dispatch"],evidence="fake",error="phase")
        self.act("block",dispatch=self.current["dispatch"])
        self.act("next",error="phase")
        self.assertEqual(self.current["count"],1)

    def test_stale_lock_replacement(self):
        self.begin()
        self.call("start",self.task,error="story-active")
        old = self.token()
        with self.lock.open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.act("next",error="busy")
        self.act("next")
        self.call("apply",*old,body={"op":"cancel"},error="stale-story")
        self.assertEqual(self.call("show",*self.token()),self.current)
        twin = self.root/"twin"
        os.link(self.record,twin)
        self.act("next",error="invalid-record")
        twin.unlink()
        self.record.write_bytes(self.record.read_bytes())
        self.act("next",error="stale-story")
        self.record.unlink()
        self.act("next",error="missing-record")

    def test_atomic_abort(self):
        self.begin()
        prior = self.record.read_bytes()
        code = """import runpy,sys,os
from unittest.mock import patch
target = sys.argv.pop(1)
with patch.object(os,'replace',side_effect=OSError('interrupted')):
    runpy.run_path(target,run_name='__main__')
"""
        p = subprocess.run([sys.executable,"-I","-B","-c",code,BATCH,"apply",*self.token()],
                           cwd=self.root,input='{"op":"next"}',capture_output=True,text=True)
        self.assertEqual(p.returncode,2,p.stderr)
        self.assertEqual(self.record.read_bytes(),prior)
        self.assertEqual(self.call("show",*self.token()),self.current)
        self.act("next")

    def test_bounded_handoff(self):
        self.plan["batches"][2]["needs"]=["A"]
        self.begin()
        self.act("next")
        self.act("deliver",error="summary",**self.report(log="SECRET"*1000))
        self.act("deliver",error="summary",**self.report(entry="missing"))
        self.act("deliver",error="summary",**self.report(symbol="absent"))
        self.finish("A")
        self.act("next")
        self.finish("B")
        self.act("next")
        self.assertEqual(set(self.current["dependencies"]),{"A"})
        self.assertEqual(self.current["dependencies"]["A"]["summary"]["symbol"],"lookup")
        self.assertNotIn("SECRET",self.record.read_text())

    def test_dependency_changed(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.entry.write_text("def changed(): pass\n")
        self.act("next",error="source-changed")

    def test_frozen_version(self):
        self.begin()
        (self.root/self.task).write_text(render(self.plan))
        self.act("next",error="task-changed")


    def test_shared_entry_active(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("next")
        previous = self.current["dependencies"]
        self.entry.write_text("def lookup(): return 42\n")
        self.assertEqual(self.call("show",*self.token())["dependencies"],previous)
        self.act("stop")
        self.assertEqual(self.current["phase"],"stopping")


    def native(self, node=None, fresh=True, error=None, **changes):
        observed = dict(self.target, node=node or "agent-"+self.current["batch"],
                        session="session-"+(node or self.current["batch"]), clean=fresh,
                        resumable=True, available=True, authorized=True)
        return self.act("native",dispatch=self.current["dispatch"],error=error,
                        observed=dict(observed,**changes))

    def test_native_host(self):
        self.begin(auto=False)
        self.act("next")
        self.act("deliver",error="phase",**self.report())
        first = self.native()
        self.act("block",dispatch=first["dispatch"])
        self.act("retry",dispatch=first["dispatch"])
        self.native(node="other",fresh=False,error="session")
        again = self.native(fresh=False)
        self.assertEqual(first["owner"],again["owner"])
        self.assertNotEqual(first["dispatch"],again["dispatch"])
        self.finish("A")
        self.act("release",batch="A",node="agent-A",restorable=True)
        self.act("next")
        self.native(node="agent-A",error="session")
        self.native(session="session-A",error="session")
        b = self.native()
        self.assertNotEqual(first["owner"],b["owner"])
        self.entry.write_text("def lookup(): return 100\n")
        self.finish("B")
        self.act("repair",batch="A",issue="R1")
        final = self.native(fresh=False)
        self.assertEqual(first["owner"],final["owner"])
        self.assertEqual(final["delta"]["issue"],"R1")
        self.assertIn("api.py",final["delta"]["changed"])
        self.assertNotEqual(final["delta"]["from"],final["delta"]["to"])
        self.assertNotIn("agent-B",json.dumps(final))

    def test_authority_and_slot(self):
        self.begin(auto=False)
        self.act("next")
        for update,reason in [({"available":False},"capacity"),({"authorized":False},"authorization"),
                              ({"effort":"low"},"identity"),({"model":"different"},"identity"),
                              ({"clean":False},"session"),({"channel":"external"},"identity")]:
            self.native(error=reason,**update)
        first = self.native(resumable=False)
        self.act("release",batch="A",node="agent-A",restorable=True,error="phase")
        self.act("block",dispatch=first["dispatch"])
        self.act("release",batch="A",node="agent-A",restorable=True,error="not-restorable")
        self.act("retry",dispatch=first["dispatch"])
        self.native(node="replacement",error="session")
        self.act("replace",batch="A",node="agent-A",stopped=True,error="replacement")
        self.act("revoke")
        self.native(fresh=False,error="authorization")

    def test_explicit_replacement(self):
        self.begin(auto=False, replacements=["A"])
        self.act("next")
        first = self.native()
        self.act("host",dispatch=first["dispatch"])
        self.act("retry",dispatch=first["dispatch"])
        self.act("replace",batch="A",node="agent-A",stopped=False,error="replacement")
        self.act("replace",batch="A",node="agent-A",stopped=True)
        self.native(error="session")
        actual = self.native(node="new")
        self.assertNotEqual(first["owner"],actual["owner"])
        self.assertEqual(json.loads(self.record.read_text())["retired"][0]["node"],"agent-A")


    def test_retry_shared_entry(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("next")
        handoff = self.current["dependencies"]
        self.entry.write_text("def lookup(): return 45\n")
        self.act("host", dispatch=self.current["dispatch"])
        self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=False)
        self.assertEqual(self.current["dependencies"],handoff)
        self.act("block",dispatch=self.current["dispatch"])
        self.entry.write_text("def lookup(): return 46\n")
        self.act("retry",dispatch=self.current["dispatch"],error="source-changed")


    def late_boundary(self, action):
        self.begin(auto=False)
        self.act("next")
        self.native()
        self.finish("A")
        self.act("next")
        if action:
            self.native()
            self.act(action,dispatch=self.current["dispatch"])
        self.act("pause",after="A")
        self.assertEqual(self.current["phase"],"paused")
        if action:
            self.act("retry",dispatch=self.current["dispatch"],error="phase")
        else:
            self.assertNotIn("B",json.loads(self.record.read_text())["owners"])
            self.native(error="phase")
        self.act("continue")
        if action:
            self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=not action)

    def test_c1_01_reserved(self):
        self.late_boundary(None)

    def test_c1_01_blocked(self):
        self.late_boundary("block")

    def test_c1_01_host(self):
        self.late_boundary("host")

    def test_c1_02_lost(self):
        self.begin()
        self.act("next")
        story = self.current["story"]
        self.record.unlink()
        self.call("show",*self.token(),error="missing-record")
        self.call("start",self.task,error="story-active")
        self.call("abandon","0"*32,body={"stopped":True},error="stale-story")
        self.call("abandon",story,body={"stopped":False},error="writer-unknown")
        self.call("start",self.task,error="story-active")
        self.call("abandon",story,body={"stopped":True})
        self.begin()
        self.assertNotEqual(story,self.current["story"])

    def test_c1_03_return(self):
        self.begin()
        owner = self.act("next")["owner"]
        report = self.report()
        self.act("deliver",**report)
        self.act("return",dispatch=report["dispatch"],issue="evidence-1")
        self.act("next",error="phase")
        self.act("retry",dispatch=report["dispatch"])
        self.assertNotEqual(self.current["dispatch"],report["dispatch"])
        self.native(node="other",fresh=False,error="session")
        self.assertEqual(self.native(fresh=False)["owner"],owner)
        self.assertEqual(self.current["delta"]["issue"],"evidence-1")
        self.act("deliver",**report,error="wrong-dispatch")
        self.finish("A")
        self.assertEqual(self.current["batch"],"B")
        self.assertEqual(json.loads(self.record.read_text())["history"][0]["returned"],"evidence-1")

    def repair_retry(self, replace):
        self.begin(replacements=["A"])
        self.act("next")
        self.finish("A")
        self.act("next")
        self.entry.write_text("def lookup(): return 200\n")
        self.finish("B")
        self.act("repair",batch="A",issue="R1")
        original = self.native(fresh=False)["delta"]
        self.entry.write_text("def lookup(): return 201\n")
        self.act("host",dispatch=self.current["dispatch"])
        self.act("retry",dispatch=self.current["dispatch"])
        if replace:
            self.act("replace",batch="A",node="agent-A",stopped=True)
            self.native(node="new")
        else:
            self.native(fresh=False)
        self.assertIn("delta",self.current)
        delta = self.current["delta"]
        self.assertEqual(delta["issue"],"R1")
        self.assertEqual(delta["from"],original["from"])
        self.assertNotEqual(delta["to"],original["to"])
        self.assertIn("api.py",delta["changed"])

    def test_c1_04_retry(self):
        self.repair_retry(False)

    def test_c1_04_replace(self):
        self.repair_retry(True)

    def test_c1_05_dense(self):
        names = ["B"+str(i) for i in range(64)]
        self.plan.update(acceptance={k:[] for k in names},final=[],
                         batches=[step(k,names[:i],k) for i,k in enumerate(names)])
        self.begin(auto=False)
        # Exercise the real private records and transactions. Git metadata is
        # constant in this capacity test, so compute that fingerprint once.
        code = """
import sys,runpy
m = runpy.run_path(sys.argv[1])
tx = m['transaction']
current = m['source']()
tx.__globals__['source'] = lambda:current
args = tuple(sys.argv[2:])
def send(op,**args0):
    global args
    r = tx('apply',None,args,dict(op=op,**args0))
    if op!='clean':
        args = (r['story'],r['revision'])
    return r
for n in range(64):
    row = send('next')
    dispatch, key = row['dispatch'],row['batch']
    bound = send('native',dispatch=dispatch,observed=dict(row['target'],node=key,session=key,
                 clean=True,authorized=True,available=True,resumable=True))
    assert len(bound['dependencies'])==n
    send('deliver',batch=key,dispatch=dispatch,summary=dict(entry='api.py',symbol='lookup',
         counterexample='empty_input',evidence=['E1'],gaps=[],impact=['C1']))
    manual = dict(entry='lookup',effect='ok',counterexample='empty',adjacent='read',reference='host',authorized=True)
    result = send('verify',dispatch=dispatch,evidence=dict(manual={key:manual},cases={},runs=[]))
assert result['phase']=='awaiting-review'
send('cancel')
assert send('clean')=={'phase':'cleaned'}
"""
        p = subprocess.run([sys.executable,"-I","-B","-c",code,BATCH,*self.token()],
                           cwd=self.root,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertFalse(self.record.exists())

    def test_c1_frozen_stop(self):
        self.begin()
        self.act("next")
        (self.root/self.task).write_text("replaced")
        self.act("stop")
        self.act("stopped",dispatch=self.current["dispatch"])
        self.act("continue",error="task-changed")
        self.act("cancel")
        self.act("clean")
        self.assertFalse(self.record.exists())


    def test_c1_04_new_difference(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("repair",batch="A",issue="R2")
        self.native(fresh=False)
        self.entry.write_text("def lookup(): return 321\n")
        self.act("host",dispatch=self.current["dispatch"])
        self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=False)
        self.assertIn("api.py",self.current["delta"]["changed"])

    def test_c1_05_safety_space(self):
        self.begin()
        self.act("next")
        code = """
import sys,runpy
m = runpy.run_path(sys.argv[1])
tx = m['transaction']
tx.__globals__['LIMIT'] = m['STATE'].stat().st_size + 8192
args = tuple(sys.argv[2:])
def send(op,**fields):
    global args
    r = tx('apply',None,args,dict(op=op,**fields))
    if op!='clean':
        args = (r['story'],r['revision'])
    return r
try:
    send('pause',after='B')
except ValueError as e:
    assert str(e)=='record-full'
else:
    raise AssertionError('expected normal write to exceed reserved space')
r = send('stop')
send('stopped',dispatch=r['dispatch'])
send('cancel')
assert send('clean')=={'phase':'cleaned'}
"""
        p = subprocess.run([sys.executable,"-I","-B","-c",code,BATCH,*self.token()],
                           cwd=self.root,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertFalse(self.anchor.exists())


    def begin_repair(self):
        self.begin()
        for key in ("A","B"):
            self.act("next")
            self.finish(key)
        self.act("repair",batch="A",issue="R3")

    def assert_late(self):
        self.assertEqual(self.current["phase"],"paused")
        self.assertEqual(self.current["paused_after"],"B")
        self.act("next",error="phase")
        self.native(fresh=False,error="phase")
        self.act("retry",dispatch=self.current["dispatch"],error="phase")
        self.act("continue")
        self.act("continue",error="phase")

    def test_r3_reserved(self):
        self.begin_repair()
        self.act("pause",after="B")
        self.assert_late()
        self.native(fresh=False)
        self.finish("A")
        self.assertEqual(self.current["phase"],"pending")
        self.assertEqual(self.act("next")["batch"],"C")

    def test_r3_retry(self):
        self.begin_repair()
        self.native(fresh=False)
        self.act("host",dispatch=self.current["dispatch"])
        self.act("pause",after="A")
        self.assert_late()
        self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=False)
        self.act("pause",after="B")
        self.act("block",dispatch=self.current["dispatch"])
        self.assert_late()
        self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=False)
        self.finish("A")
        self.assertEqual(self.current["phase"],"pending")

    def test_r3_running_repair(self):
        self.begin_repair()
        self.native(fresh=False)
        self.act("pause",after="B")
        self.assertEqual(self.current["phase"],"running")
        self.act("deliver",**self.report())
        self.assertEqual(self.current["phase"],"reported")
        self.act("next",error="phase")
        self.act("return",dispatch=self.current["dispatch"],issue="R3-return")
        self.assert_late()
        self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=False)
        self.act("deliver",**self.report())
        self.act("pause",after="B")
        self.assertEqual(self.current["phase"],"reported")
        self.act("verify",dispatch=self.current["dispatch"],evidence="host")
        self.assert_late()
        self.assertEqual(self.current["batch"],"C")
        self.assertEqual(self.current["phase"],"pending")

    def test_r3_running_verify(self):
        self.begin_repair()
        self.native(fresh=False)
        self.act("pause",after="B")
        self.finish("A")
        self.assert_late()
        self.assertEqual(self.act("next")["batch"],"C")

    def test_r3_future_and_consumed(self):
        self.plan["pause"] = ["A"]
        self.begin()
        self.act("next")
        self.finish("A")
        self.assertEqual(self.current["phase"],"paused")
        self.act("continue")
        self.act("next")
        self.finish("B")
        self.act("repair",batch="A",issue="R4")
        self.act("pause",after="C")
        self.native(fresh=False)
        self.finish("A")
        self.assertEqual(self.current["phase"],"pending")
        self.act("next")
        self.finish("C")
        self.assertEqual(self.current["phase"],"paused")
        self.assertEqual(self.current["paused_after"],"C")


    def test_f05_manual_and_final(self):
        self.begin()
        self.act("next")
        self.act("deliver",**self.report())
        d = self.current["dispatch"]
        self.act("verify",dispatch=d,evidence="unchecked",error="proof")
        self.act("verify",dispatch=d,evidence=proof(),error="manual-proof")
        denied=proof(["a"])
        denied["manual"]["a"]["authorized"]=False
        self.act("verify",dispatch=d,evidence=denied,error="manual-proof")
        self.act("verify",dispatch=d,evidence=proof(["a"]))
        self.act("final-start",error="phase")
        self.act("next")
        self.finish("B")
        self.act("next")
        self.finish("C")
        self.act("final-start")
        d = self.current["dispatch"]
        self.act("final",dispatch=d,evidence=proof(["a","b","c"]),error="manual-proof")
        self.act("final",dispatch=d,evidence=proof(["a","b","c","g"]))
        self.assertEqual(self.current["phase"],"review-pending")
        self.assertEqual(self.current["verification"],"manual")
        self.assertNotIn("review",self.current)

    def test_f05_gaps(self):
        self.begin()
        self.act("next")
        self.act("deliver",**self.report(gaps=["unverified"]))
        self.act("verify",dispatch=self.current["dispatch"],evidence=proof(["a"]),error="gaps")

    def cleanup_runs(self):
        for rid in list(self.runs_for_cleanup):
            self.checker("clean",rid)

    def checker(self, *args, code=0):
        checker = ROOT/"skills/task-check/scripts/task-check.py"
        p = subprocess.run([sys.executable,"-I","-B",checker,*args],cwd=self.root,
                           text=True,capture_output=True)
        row=json.loads(p.stdout)
        if "run" in row and args[0]=="run":
            self.runs_for_cleanup.append(row["run"])
        if args[0]=="clean" and p.returncode==0 and args[1] in self.runs_for_cleanup:
            self.runs_for_cleanup.remove(args[1])
        self.assertEqual(p.returncode,code,(p.stdout,p.stderr))
        return row

    def native_gate(self, key="unit",code=0):
        return self.checker("run",key,"--story",self.current["story"],
                            "--dispatch",self.current["dispatch"],code=code)

    def use_cases(self):
        self.plan=sample()
        self.plan["acceptance"]={"a":["ONE"],"b":["TWO"],"g":["ALL"]}
        self.plan["checks"]=["unit"]
        for b in self.plan["batches"]:
            b["checks"]=["unit"]
        cfg=self.root/".agents/task-check.json"
        cfg.parent.mkdir()
        gate=dict(kind="test",gate="unit",argv=["python3","-I","-B","probe.py"],timeout=10)
        cfg.write_text(json.dumps(dict(checks={"unit":gate,"other":dict(gate,gate="other")})))
        (self.root/"probe.py").write_text("print('TASK_CASE one ok\\nTASK_CHECK count=1 skip=0')")
        self.markers="".join(f"<!-- task-case {k} unit TASK_CASE {k.lower()} ok -->\n"
                             for k in ("ONE","TWO","ALL"))
        self.begin()
        self.act("next")

    def test_f05_native_and_history(self):
        self.use_cases()
        d = self.current["dispatch"]
        self.native_gate("other",code=2)
        unbound=self.checker("run","unit")
        first=self.native_gate()
        self.act("deliver",**self.report())
        self.act("verify",dispatch=d,evidence=proof(cases=["ONE"],runs=[unbound["run"]]),error="gate-proof")
        self.act("verify",dispatch=d,evidence=proof(runs=[first["run"]]),error="case-proof")
        self.act("verify",dispatch=d,evidence=proof(cases=["ONE"],runs=[first["run"]]))
        self.act("next")
        d = self.current["dispatch"]
        (self.root/"probe.py").write_text("print('TASK_CASE one ok\\nTASK_CASE two ok\\nTASK_CASE all ok\\nTASK_CHECK count=3 skip=0')")
        self.assertEqual(self.checker("result",first["run"],code=1)["status"],"stale")
        second=self.native_gate()
        self.act("deliver",**self.report())
        self.act("verify",dispatch=d,evidence=proof(cases=["TWO"],runs=[second["run"]]),error="case-proof")
        self.act("verify",dispatch=d,evidence=proof(cases=["ONE","TWO"],runs=[first["run"]]),error="gate-proof")
        self.act("verify",dispatch=d,evidence=proof(cases=["ONE","TWO"],runs=[second["run"]]))
        history=self.call("history",*self.token(),"A")
        self.assertEqual(history["kind"],"historical")
        self.assertEqual(history["checks"]["unit"]["run"],first["run"])
        self.assertNotIn("review",history)
        self.act("final-start")
        d=self.current["dispatch"]
        full=["ONE","TWO","ALL"]
        self.act("final",dispatch=d,evidence=proof(cases=full,runs=[second["run"]]),error="gate-proof")
        final=self.native_gate()
        self.act("final",dispatch=d,evidence=proof(cases=full,runs=[final["run"]]))
        self.assertEqual(self.current["phase"],"review-pending")
        self.assertEqual(self.call("show",*self.token())["phase"],"review-pending")
        self.checker("clean",final["run"],code=2)
        Path(final["log"]).write_text("invalid")
        self.call("show",*self.token(),error="gate-proof")
        self.act("stop")
        self.act("continue",error="gate-proof")
        self.act("final-retry",error="phase")
        self.act("continue-final",authorized=False,error="authorization")
        self.act("continue-final",authorized=True)
        self.assertEqual(self.current["phase"],"final-checks")
        self.assertNotIn("verification",self.current)
        self.assertNotEqual(self.current["dispatch"],d)
        again=self.native_gate()
        self.act("final",dispatch=self.current["dispatch"],evidence=proof(cases=full,runs=[again["run"]]))
        self.assertEqual(self.current["phase"],"review-pending")

    def test_f05_log_record_skip(self):
        self.use_cases()
        d=self.current["dispatch"]
        target=self.root/"probe.py"
        for output in ("TASK_CASE one ok\\nTASK_CHECK count=1 skip=1",
                       "TASK_CASE one ok\\nTASK_CASE one ok\\nTASK_CHECK count=2 skip=0"):
            target.write_text("print('"+output+"')")
            test=self.native_gate()
            self.act("deliver",**self.report())
            self.act("verify",dispatch=d,evidence=proof(cases=["ONE"],runs=[test["run"]]),error="gate-proof")
            self.act("return",dispatch=d,issue="repeat")
            self.act("retry",dispatch=d)
            self.native(fresh=False)
            d=self.current["dispatch"]
        target.write_text("print('TASK_CASE one ok\\nTASK_CHECK count=1 skip=0')")
        bad_log=self.native_gate()
        bad_record=self.native_gate()
        self.act("deliver",**self.report())
        Path(bad_log["log"]).write_text("tampered")
        path=Path("/tmp/task-check-"+bad_record["project"]+"-"+bad_record["run"]+".json")
        path.write_bytes(path.read_bytes())
        for bad in (bad_log,bad_record):
            self.act("verify",dispatch=d,evidence=proof(cases=["ONE"],runs=[bad["run"]]),error="gate-proof")


    def manual_final(self, submit=True):
        self.begin()
        for name in ("A","B","C"):
            self.act("next")
            self.finish(name)
        self.act("final-start")
        if submit:
            self.act("final",dispatch=self.current["dispatch"],evidence=proof(["a","b","c","g"]))

    def test_c2_02_continue_source(self):
        self.manual_final()
        self.entry.write_text("def lookup(): return 12\n")
        self.act("stop")
        self.act("continue",error="source-changed")
        self.act("cancel")
        self.act("clean")

    def test_c2_02_pause_final(self):
        self.manual_final(False)
        d = self.current["dispatch"]
        self.act("pause",after="A")
        self.assertEqual(self.current["phase"],"paused")
        self.act("final",dispatch=d,evidence=proof(["a","b","c","g"]),error="phase")
        self.act("continue")
        self.act("final",dispatch=d,evidence=proof(["a","b","c","g"]))
        self.act("pause",after="A")
        self.assertEqual(self.current["phase"],"paused")
        self.assertNotIn("verification",self.current)
        self.act("continue")
        self.assertEqual(self.current["phase"],"review-pending")

    def test_c2_02_revoke(self):
        self.manual_final()
        self.act("revoke")
        self.assertNotEqual(self.current["phase"],"review-pending")
        self.assertNotIn("verification",self.current)
        self.act("cancel")
        self.act("clean")

    def test_c2_06_trace(self):
        self.use_cases()
        first=self.native_gate()
        self.act("deliver",**self.report())
        self.act("verify",dispatch=self.current["dispatch"],evidence=proof(cases=["ONE"],runs=[first["run"]]))
        self.entry.write_text("def lookup(): return 1\n")
        historical=self.call("history",*self.token(),"A")
        self.assertEqual(historical.get("assertions",{}).get("cases"),proof(cases=["ONE"])["cases"])
        self.assertEqual(self.checker("result",first["run"],code=1)["status"],"stale")

    def test_c2_06_manual_trace(self):
        self.begin()
        self.act("next")
        self.finish("A")
        history=self.call("history",*self.token(),"A")
        self.assertEqual(history.get("assertions",{}).get("manual"),proof(["a"])["manual"])

    def test_c2_06_clean_active(self):
        self.use_cases()
        first=self.native_gate()
        self.act("deliver",**self.report())
        self.act("verify",dispatch=self.current["dispatch"],evidence=proof(cases=["ONE"],runs=[first["run"]]))
        self.checker("clean",first["run"],code=2)
        self.assertTrue(Path(first["log"]).exists())
        self.act("cancel")
        self.act("clean")
        self.checker("clean",first["run"])
        self.assertFalse(Path(first["log"]).exists())


    def test_c2r3_09_resume_full(self):
        self.manual_final()
        old = self.current["dispatch"]
        self.act("stop")
        self.act("continue-final",authorized=True)
        self.assertEqual(self.current["phase"],"final-checks")
        self.assertNotEqual(self.current["dispatch"],old)
        self.act("final",dispatch=old,evidence=proof(["a","b","c","g"]),error="phase")

    def test_c2r3_09_recovery_limits(self):
        self.manual_final()
        self.act("continue-final",authorized=True,error="phase")
        self.act("pause",after="B")
        self.act("revoke")
        self.act("continue-final",authorized=True,error="authorization")
        self.act("cancel")
        self.act("clean")

    def test_c2r3_09_source(self):
        self.manual_final()
        self.act("stop")
        self.entry.write_text("def lookup(): return 3\n")
        self.act("continue-final",authorized=True,error="source-changed")


    def finding(self, key, owner, *, logic=False, root=None, severity="must", cause="missed", affected=()):
        return dict(id=key, root=root or key, owner=owner, first=owner, text="issue "+key,
                    logic=logic, severity=severity, cause=cause, evidence="observed",
                    affected=list(affected))

    def review(self, who="reviewer", error=None, **updates):
        identity=dict(node=who,session="review-"+who,effort="high",readonly=True,clean=True)
        return self.act("review-start",error=error,reviewer=dict(identity,**updates))

    def conclude(self,*findings,confirmed=(),error=None):
        return self.act("review-finish",review=self.current["reviewing"]["id"],
                        six={k:"checked "+k for k in ("wiring","resources","boundaries","tests","evidence","readonly")},
                        findings=list(findings),confirmed={key:"review proof" for key in confirmed},error=error)

    def decide(self,key):
        self.act("rule",issue=key,decision="repair",basis="verified failure")

    def final_again(self):
        self.act("final-start")
        self.act("final",dispatch=self.current["dispatch"],evidence=proof(["a","b","c","g"]))

    def test_f06_reject_unrecorded(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("repair",batch="A",issue="invented",error="unassigned")

    def test_f06_joint_and_final(self):
        for b in self.plan["batches"][:2]:
            b["checkpoint"]="P"
        self.plan["pause"]=["A","B"]
        self.begin()
        self.act("next")
        self.finish("A")
        self.assertEqual(self.current["phase"],"paused")
        self.act("continue")
        self.act("next")
        self.finish("B")
        self.assertEqual(self.current["phase"],"checkpoint")
        self.act("next",error="phase")
        self.review("agent-A",error="reviewer")
        self.review(effort="medium",error="reviewer")
        self.review("point")
        self.assertEqual(self.current["reviewing"]["scope"],["A","B"])
        self.conclude()
        self.assertEqual(self.current["phase"],"paused")
        self.act("continue")
        self.act("next")
        self.finish("C")
        self.final_again()
        self.review("point",error="reviewer")
        self.review(clean=False,error="reviewer")
        self.review("fresh")
        self.assertEqual(self.current["reviewing"]["scope"],["A","B","C"])
        self.assertEqual(self.current["reviewing"]["round"],1)
        self.act("review-finish",review=self.current["reviewing"]["id"],six={},findings=[],confirmed={},error="review-proof")
        self.conclude()
        self.assertEqual(self.current["phase"],"acceptance")
        self.act("accept",confirmed=False,reference="manual",error="confirmation")
        self.act("accept",confirmed=True,reference="user")
        self.assertEqual(self.current["phase"],"accepted")
        self.act("clean")
        self.assertFalse(self.anchor.exists())

    def test_f06_repair_and_retest(self):
        self.plan["batches"][2]["needs"]=["A"]
        self.manual_final()
        self.review()
        self.conclude(self.finding("CALL","C",cause="introduced"),self.finding("API","A",logic=True,affected=["B","C"]))
        self.decide("CALL")
        self.act("repair",batch="C",issue="CALL",error="unresolved")
        self.decide("API")
        self.act("repair",batch="C",issue="CALL",error="route")
        self.act("repair",batch="A",issue="API")
        self.native(fresh=False)
        d=self.current["dispatch"]
        self.act("deliver",**self.report(),error="missing-red")
        self.act("red",dispatch=d,issue="API",case="test_api",command="unit",assertion="expected 1",
                 exit=1,evidence="red1",untouched=True)
        self.entry.write_text("def lookup(): return 1\n")
        self.act("deliver",**self.report())
        self.act("verify",dispatch=d,evidence=proof(["a"]),error="missing-green")
        self.act("green",dispatch=d,issue="API",case="wrong",command="unit",exit=0,
                 evidence="green",regression="suite",error="green")
        self.act("green",dispatch=d,issue="API",case="test_api",command="unit",exit=0,
                 evidence="green",regression="suite")
        self.act("verify",dispatch=d,evidence=proof(["a"]))
        self.assertEqual(self.current["queue"],{"B":"retest","C":"repair"})
        self.act("retest",batch="B")
        self.native(fresh=False)
        self.finish("B")
        self.act("repair",batch="C",issue="CALL")
        self.native(fresh=False)
        self.finish("C")
        self.assertEqual(self.current["phase"],"awaiting-review")
        self.review(error="phase")
        self.final_again()
        self.review("fresh2")
        self.conclude(error="review-proof")
        self.conclude(confirmed=["CALL","API"])
        state=json.loads(self.record.read_text())
        self.assertEqual(state["phase"],"acceptance")
        self.assertEqual(state["findings"]["CALL"]["cause"],"introduced")
        self.assertEqual(state["findings"]["API"]["green"]["case"],"test_api")
        self.assertEqual(state["findings"]["API"]["red"]["assertion"],"expected 1")
        self.assertEqual(state["history"][state["deliveries"]["B"]]["dependencies"]["A"],state["deliveries"]["A"])

    def test_f06_checkpoint_limit(self):
        self.plan["batches"][0]["checkpoint"]="CP"
        self.begin()
        self.act("next")
        self.finish("A")
        self.review("point")
        self.conclude(self.finding("first","A"))
        self.decide("first")
        self.act("repair",batch="A",issue="first")
        self.native(fresh=False)
        self.act("host",dispatch=self.current["dispatch"])
        self.act("retry",dispatch=self.current["dispatch"])
        self.native(fresh=False)
        self.finish("A")
        self.assertEqual(self.current["phase"],"checkpoint")
        self.review("second")
        self.assertEqual(self.current["reviewing"]["round"],2)
        self.conclude(self.finding("second","A"),confirmed=["first"])
        self.assertEqual(self.current["phase"],"halted")
        self.act("next",error="phase")
        self.review(error="phase")

    def test_f06_formal_limit(self):
        self.manual_final()
        for n in range(1,6):
            self.review("r"+str(n))
            self.assertEqual(self.current["reviewing"]["round"],n)
            key="M"+str(n)
            self.conclude(self.finding(key,"C"),confirmed=["M"+str(n-1)] if n>1 else [])
            if n<5:
                self.decide(key)
                self.act("repair",batch="C",issue=key)
                self.native(fresh=False)
                self.finish("C")
                self.final_again()
        self.assertEqual(self.current["phase"],"halted")
        self.assertEqual(self.current["reason"],"round-limit")

    def test_f06_same_blocker(self):
        self.manual_final()
        self.review()
        self.conclude(self.finding("OLD","C",severity="blocker"))
        self.decide("OLD")
        self.act("repair",batch="C",issue="OLD")
        self.native(fresh=False)
        self.finish("C")
        self.final_again()
        self.act("stop")
        self.act("continue")
        self.review("another")
        self.conclude(self.finding("NEW","C",severity="blocker",root="OLD",cause="incomplete"),confirmed=["OLD"])
        self.assertEqual(self.current["phase"],"halted")
        self.assertEqual(self.current["reason"],"repeat-blocker")

    def test_f06_review_snapshot(self):
        self.manual_final()
        self.review()
        self.entry.write_text("def lookup(): return 8\n")
        self.conclude(error="source-changed")
        self.act("revoke")
        self.conclude(error="authorization")

    def test_f06_formal_after_passed_checkpoint(self):
        self.plan["batches"][0]["checkpoint"]="CP"
        self.begin()
        self.act("next")
        self.finish("A")
        self.review("cp")
        self.conclude()
        for key in ("B","C"):
            self.act("next")
            self.finish(key)
        self.final_again()
        self.review("formal")
        self.conclude(self.finding("miss","A"))
        self.decide("miss")
        self.act("repair",batch="A",issue="miss")
        self.native(fresh=False)
        self.finish("A")
        self.assertEqual(self.current["phase"],"awaiting-review")
        self.final_again()
        self.review("formal2")
        self.conclude(self.finding("new","C",cause="introduced"),confirmed=["miss"])
        self.assertEqual(self.current["rounds"],{"checkpoint:CP":1,"formal":2})


    def test_f06_more_cascade(self):
        self.plan["contracts"]=["C1","C2","C3"]
        for i,b in enumerate(self.plan["batches"]):
            b["contracts"]=["C"+str(i+1)]
        self.begin()
        for i,name in enumerate(("A","B","C")):
            self.act("next")
            self.act("deliver",**self.report(impact=["C"+str(i+1)]))
            self.act("verify",dispatch=self.current["dispatch"],evidence="host")
        self.act("register",finding=self.finding("fix","A"),basis="host")
        self.act("repair",batch="A",issue="fix")
        self.native(fresh=False)
        self.entry.write_text("def lookup(): return 55\n")
        self.finish("A")
        self.assertEqual(self.current["queue"],{"B":"retest","C":"retest"})
        self.act("retest",batch="C",error="route")
        self.act("retest",batch="B")
        self.native(fresh=False)
        self.act("block",dispatch=self.current["dispatch"])
        self.act("escalate",dispatch=self.current["dispatch"],finding=self.finding("caller","B"),basis="miss")
        self.assertEqual(self.current["queue"],{"B":"repair","C":"retest"})
        self.act("repair",batch="B",issue="caller")
        self.native(fresh=False)
        self.act("deliver",**self.report(impact=["C2"]))
        self.act("verify",dispatch=self.current["dispatch"],evidence="host")
        self.act("retest",batch="C")
        self.native(fresh=False)
        self.act("deliver",**self.report(impact=["C3"]))
        self.act("verify",dispatch=self.current["dispatch"],evidence="host")
        self.final_again()

    def test_f06_more_resume_reviewer(self):
        self.manual_final()
        self.review()
        self.conclude(self.finding("doc","C"))
        self.act("rule",issue="doc",decision="dismiss",basis="documented")
        self.final_again()
        self.review(clean=False)
        self.conclude(confirmed=["doc"])
        self.assertEqual(self.current["phase"],"acceptance")

    def test_f06_more_prefinal(self):
        self.manual_final()
        d=self.current["dispatch"]
        self.act("register",finding=self.finding("Q","C"),basis="host")
        self.act("repair",batch="C",issue="Q")
        self.native(fresh=False)
        self.finish("C")
        self.review(error="phase")
        self.final_again()
        self.assertNotEqual(d,self.current["dispatch"])

    def test_f06_more_late_red(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("register",finding=self.finding("logic","A",logic=True),basis="confirmed")
        self.act("repair",batch="A",issue="logic")
        self.native(fresh=False)
        self.entry.write_text("def lookup(): return 56\n")
        self.act("red",dispatch=self.current["dispatch"],issue="logic",case="test",command="unit",
                 assertion="wrong",exit=1,evidence="E",untouched=True,error="red")

    def test_f06_more_terminal(self):
        self.manual_final()
        self.review()
        self.conclude()
        self.act("accept",confirmed=True,reference="explicit-user")
        self.act("cancel",error="terminal")
        self.act("clean")


    def test_f06_guard_nonentry(self):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("register",finding=self.finding("fix","A",logic=True),basis="confirmed")
        self.act("repair",batch="A",issue="fix")
        self.native(fresh=False)
        (self.root/"other.py").write_text("already fixed")
        self.act("red",dispatch=self.current["dispatch"],issue="fix",case="test_one",command="unit",
                 assertion="expected 1",exit=1,evidence="red",untouched=True,error="red")

    def test_f06_guard_test_only(self):
        self.begin()
        self.act("next")
        self.finish("A")
        reason=dict(self.finding("fix","A",logic=True),tests=["test_api.py"])
        self.act("register",finding=reason,basis="confirmed")
        self.act("repair",batch="A",issue="fix")
        self.native(fresh=False)
        (self.root/"test_api.py").write_text("assert False")
        self.act("red",dispatch=self.current["dispatch"],issue="fix",case="test_one",command="unit",
                 assertion="expected 1",exit=1,evidence="red",untouched=True)

    def test_f06_guard_retest_edit(self):
        self.begin()
        for name in ("A","B"):
            self.act("next")
            self.finish(name)
        issue=self.finding("fix","A",affected=["B"])
        self.act("register",finding=issue,basis="host")
        self.act("repair",batch="A",issue="fix")
        self.native(fresh=False)
        self.finish("A")
        self.act("retest",batch="B")
        self.native(fresh=False)
        self.entry.write_text("def lookup(): return 2\n")
        self.act("deliver",**self.report())
        self.act("verify",dispatch=self.current["dispatch"],evidence="host",error="retest-changed")


    def test_f06_acceptance_recheck(self):
        self.manual_final()
        self.review()
        self.conclude()
        self.act("stop")
        self.act("continue-final",authorized=True)
        self.assertEqual(self.current["phase"],"final-checks")
        self.act("final",dispatch=self.current["dispatch"],evidence=proof(["a","b","c","g"]))
        self.review("another")
        self.assertEqual(self.current["reviewing"]["round"],2)
        self.conclude()
        self.act("accept",confirmed=True,reference="user")

    def test_f06_acceptance_gate_revoke(self):
        self.manual_final()
        self.review()
        self.conclude()
        self.act("revoke")
        self.act("accept",confirmed=True,reference="user",error="authorization")


    def test_c3_01_failed_final_repair(self):
        self.manual_final(False)
        old = self.current["dispatch"]
        self.act("final",dispatch=old,evidence=proof(["a","b","c"]),error="manual-proof")
        self.act("register",finding=self.finding("final-defect","A",logic=True),basis="failed combination")
        self.act("repair",batch="A",issue="final-defect")
        self.native(fresh=False)
        d=self.current["dispatch"]
        self.act("red",dispatch=d,issue="final-defect",case="test_final",command="unit",assertion="expected one",
                 evidence="red",exit=1,untouched=True)
        self.entry.write_text("def lookup(): return 1\n")
        self.act("deliver",**self.report())
        self.act("green",dispatch=d,issue="final-defect",case="test_final",command="unit",
                 evidence="green",exit=0,regression="unit and integration")
        self.act("verify",dispatch=d,evidence="host")
        self.assertEqual(self.current["queue"],{"B":"retest","C":"retest"})
        for key in ("B","C"):
            self.act("retest",batch=key)
            self.native(fresh=False)
            self.finish(key)
        self.final_again()
        self.assertNotEqual(old,self.current["dispatch"])
        self.assertEqual(json.loads(self.record.read_text())["findings"]["final-defect"]["final_dispatch"],old)

    def native_objection(self,decision):
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("register",finding=self.finding("R","A",logic=True),basis="review")
        self.act("repair",batch="A",issue="R")
        self.native(fresh=False)
        d=self.current["dispatch"]
        self.act("dispute",dispatch=d,issue="R",basis="actual input already handled")
        self.act("retry",dispatch=d,error="unresolved")
        self.act("adjudicate",issue="R",text="matching existing path",decision=decision,basis="host replay")
        self.act("retry",dispatch=d)
        self.native(fresh=False)
        d=self.current["dispatch"]
        if decision=="dismiss":
            self.act("deliver",**self.report())
            self.act("verify",dispatch=d,evidence="host",error="missing-verification")
            self.act("verified",dispatch=d,issue="R",basis="replayed unchanged")
            self.act("verify",dispatch=d,evidence="host")
        else:
            self.act("deliver",**self.report(),error="missing-red")
            self.act("red",dispatch=d,issue="R",case="test",command="unit",assertion="missing",
                     exit=1,evidence="red",untouched=True)
            self.entry.write_text("def lookup(): return 9\n")
            self.act("deliver",**self.report())
            self.act("verify",dispatch=d,evidence="host",error="missing-green")
            self.act("green",dispatch=d,issue="R",case="test",command="unit",exit=0,
                     evidence="green",regression="suite")
            self.act("verify",dispatch=d,evidence="host")
        self.assertEqual(self.current["batch"],"B")

    def test_c3_02_native_dismiss(self):
        self.native_objection("dismiss")

    def test_c3_02_native_uphold(self):
        self.native_objection("repair")

    def test_c3_03_initial_upstream(self):
        self.begin()
        self.act("next")
        self.finish("A")
        first=self.act("next")
        previous=first["dependencies"]["A"]["version"]
        self.act("block",dispatch=first["dispatch"])
        self.act("escalate",dispatch=first["dispatch"],finding=self.finding("provider","A"),basis="provider")
        self.act("repair",batch="A",issue="provider")
        self.native(fresh=False)
        self.entry.write_text("def lookup(): return 9\n")
        self.act("pause",after="A")
        self.assertEqual(self.current["phase"],"running")
        self.finish("A")
        self.assertEqual(self.current["phase"],"paused")
        self.act("continue")
        self.auto=False
        self.act("next")
        self.native(node="wrong",fresh=False,error="session")
        latest=self.native(fresh=False)
        self.assertEqual(latest["owner"],first["owner"])
        self.assertNotEqual(latest["dependencies"]["A"]["version"],previous)
        self.assertEqual(json.loads(self.record.read_text())["history"][-1]["parent"],first["dispatch"])
        self.finish("B")

    def test_c3_05_round_proofs(self):
        self.manual_final()
        prior=self.current["dispatch"]
        self.act("final-retry")
        first=self.current["dispatch"]
        self.act("final",dispatch=first,evidence=proof(["a","b","c","g"]))
        self.review()
        self.conclude(self.finding("R","C"))
        self.decide("R")
        self.act("repair",batch="C",issue="R")
        self.native(fresh=False)
        self.finish("C")
        self.act("final-start")
        second=self.current["dispatch"]
        evidence=proof(["a","b","c","g"])
        evidence["manual"]["g"]["reference"]="new-proof"
        self.act("final",dispatch=second,evidence=evidence)
        self.review("judge2")
        self.conclude(confirmed=["R"])
        rounds=json.loads(self.record.read_text())["reviews"]["formal"]
        self.assertEqual([r.get("final_dispatch") for r in rounds],[first,second])
        for d in (prior,first,second):
            saved=self.call("history-final",*self.token(),d)
            self.assertEqual(saved["dispatch"],d)
            self.assertEqual(saved["kind"],"historical")
            self.assertEqual(saved["manual"]["g"],"new-proof" if d==second else "ref-g")


    def test_c3_01_actual_combined_gate(self):
        self.use_cases()
        (self.root/"probe.py").write_text("from pathlib import Path\n"
            "print('TASK_CASE one ok\\nTASK_CASE two ok\\nTASK_CASE all ok\\nTASK_CHECK count=3 skip=0')\n"
            "if Path('.git/combined').exists(): raise SystemExit(4)")
        for key,cases in (("A",["ONE"]),("B",["ONE","TWO"])):
            if key=="B": self.act("next")
            gate=self.native_gate()
            self.act("deliver",**self.report())
            self.act("verify",dispatch=self.current["dispatch"],evidence=proof(cases=cases,runs=[gate["run"]]))
        self.act("final-start")
        original=self.current["dispatch"]
        (self.root/".git/combined").touch()
        failed=self.native_gate(code=1)
        self.assertEqual(failed["exit"],4)
        self.act("final",dispatch=original,evidence=proof(cases=["ONE","TWO","ALL"],runs=[failed["run"]]),
                 error="gate-proof")
        self.act("register",finding=dict(self.finding("bad","A",logic=True),evidence=failed["run"]),basis="failure")
        self.assertEqual(self.current["queue"],{"A":"repair"})
        self.assertEqual(json.loads(self.record.read_text())["findings"]["bad"]["final_dispatch"],original)


    def test_c3r_09_native_retry(self):
        self.begin(replacements=["B"])
        self.act("next")
        self.finish("A")
        first=self.act("next")
        (self.root/"partial").write_text("B")
        self.act("block",dispatch=first["dispatch"])
        self.act("retry",dispatch=first["dispatch"])
        second=self.native(fresh=False)
        self.act("host",dispatch=second["dispatch"])
        self.act("retry",dispatch=second["dispatch"])
        self.act("replace",batch="B",node="agent-B",stopped=True)
        latest=self.native(node="replacement")
        self.act("block",dispatch=latest["dispatch"])
        self.act("escalate",dispatch=latest["dispatch"],finding=self.finding("R","A"),basis="fault",error="phase")
        self.act("retry",dispatch=latest["dispatch"])
        self.native(node="replacement",fresh=False)
        self.finish("B")


    def installed(self,mode="copy",skills=("task-implement","task-review-loop"),global_install=False):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name).resolve()
        target=home/".codex/skills" if global_install else home/"custom skills"
        cmd=["bash",ROOT/"scripts/install-skills.sh","--target","codex-global" if global_install else target,
             "--mode",mode]
        for name in skills:
            cmd.extend(["--skill",name])
        subprocess.run(cmd,env=dict(os.environ,HOME=str(home)),cwd=self.root,check=True,capture_output=True)
        self.batch_script=target/"task-implement/scripts/task-batch.py"
        self.assertTrue(self.batch_script.is_file())
        self.assertEqual((target/"task-implement").is_symlink(),mode=="symlink")
        self.assertTrue((target/"task-implement/references/batches.md").is_file())
        return target

    def installed_checks(self):
        cfg=self.root/".agents/task-check.json"
        cfg.parent.mkdir()
        cfg.write_text(json.dumps({"checks":{"unit":{"kind":"test","gate":"unit",
                       "argv":["python3","-I","-B","probe.py"],"timeout":10}}}))
        (self.root/"probe.py").write_text("print('TASK_CHECK count=1 skip=0')")

    def test_f08_partial_symlink(self):
        self.installed("symlink",("task-implement",))
        (self.root/self.task).write_text(render(sample()))
        self.call("start",self.task,error="missing-review-skill")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def test_f08_partial_checker(self):
        self.installed("symlink",global_install=True)
        (self.root/self.task).write_text(render(sample()))
        self.installed_checks()
        self.call("start",self.task,error="missing-task-check")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def test_f08_stale_checker(self):
        target=self.installed(skills=("task-implement","task-review-loop","task-check"))
        self.installed_checks()
        (self.root/self.task).write_text(render(sample()))
        checker=target/"task-check/scripts/task-check.py"
        checker.write_text(checker.read_text().replace("TASK_BATCH_PROTOCOL = 1","TASK_BATCH_PROTOCOL = 0"))
        self.call("start",self.task,error="incompatible-task-check")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def test_f08_no_manifest(self):
        self.installed(global_install=True)
        self.call("capabilities","--external",error="missing-manifest")
        self.assertEqual(self.call("capabilities"),dict(protocol=1,channel="native",checker=False))
        self.assertFalse(self.record.exists() or self.anchor.exists())
        (self.root/self.task).write_text(render(sample()))
        self.current=self.call("start",self.task)
        target=dict(channel="external",client="codex",model="sample",effort="medium")
        self.act("strategy",default=target,overrides={},replace=[],error="missing-manifest")

    def test_f08_missing_before_external(self):
        target=self.installed(skills=("task-implement","task-review-loop","task-check"))
        self.installed_checks()
        self.begin(auto=False)
        (target/"task-check/scripts/task-check.py").unlink()
        args=["--model","sample","--effort","medium","--task",self.task,"--checks","unit",
              "--story",self.current["story"],"--batch","A","--revision",self.current["revision"]]
        p=subprocess.run([sys.executable,"-I","-B",self.batch_script.with_name("task-worker.py"),"codex",*args],
                         cwd=self.root,capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
        self.assertEqual(json.loads(p.stdout)["reason"],"missing-task-check")

    def test_legacy_external_protocol_required(self):
        target = self.installed(skills=("task-implement", "task-review-loop", "task-check"))
        self.installed_checks()
        (target/"task-implement/references/legacy-external.md").unlink()
        self.call("capabilities", "--external", error="missing-legacy-external-protocol")

    def test_f08_missing_loop(self):
        target=self.installed()
        (target/"task-implement/scripts/task-loop.py").unlink()
        (self.root/self.task).write_text(render(sample()))
        self.call("start",self.task,error="missing-task-loop")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def test_f08_global_gates(self):
        target=self.installed("symlink",("task-implement","task-review-loop","task-check"),global_install=True)
        self.installed_checks()
        self.assertEqual(self.call("capabilities","--external"),dict(protocol=1,channel="external",checker=True))
        self.plan["batches"][0]["checks"]=["unit"]
        self.begin()
        self.act("next")
        d=self.current["dispatch"]
        p=subprocess.run([sys.executable,"-I","-B",target/"task-check/scripts/task-check.py",
                          "run","unit","--story",self.current["story"],"--dispatch",d],
                         cwd=self.root,check=True,capture_output=True,text=True)
        gate=json.loads(p.stdout)
        self.runs_for_cleanup.append(gate["run"])
        self.act("deliver",**self.report())
        self.act("verify",dispatch=d,evidence=proof(["a"],runs=[gate["run"]]))
        self.assertEqual(self.call("history",*self.token(),"A")["checks"]["unit"]["run"],gate["run"])

    def test_readme_single(self):
        self.installed(skills=("task-implement",))
        (self.root/self.task).write_bytes(OLD.read_bytes())
        self.assertEqual(self.call("inspect",self.task),{"mode":"single"})
        self.entry.write_text("def lookup(value): return value or 'default'\n")
        self.check_labels("assert lookup('')=='default' and lookup('x')=='x'")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def check_labels(self,assertion,exit_code=0):
        check="import runpy\nlookup=runpy.run_path('api.py')['lookup']\n"+assertion
        p=subprocess.run([sys.executable,"-I","-B","-c",check],cwd=self.root,capture_output=True,text=True)
        self.assertEqual(p.returncode,exit_code,p.stderr)
        if exit_code:
            self.assertIn("AssertionError",p.stderr)

    def test_readme_multi(self):
        target=self.installed("symlink")
        example=(target/"task-implement/references/batches.md").read_text().split("```task-batch\n",1)[1]
        self.plan=json.loads(example.split("\n```",1)[0])
        self.begin()
        self.act("pause",after="B")
        a=self.act("next")
        self.entry.write_text("def lookup(value): return value or 'default'\n")
        self.check_labels("assert lookup('')=='default' and lookup('x')=='x'")
        self.finish("A")
        self.assertEqual(self.current["phase"],"pending")
        b=self.act("next")
        self.assertNotEqual(a["owner"]["session"],b["owner"]["session"])
        self.assertEqual(b["dependencies"]["A"]["summary"]["entry"],"api.py")
        (self.root/"export.py").write_text("import runpy\nlookup=runpy.run_path('api.py')['lookup']\n"
                                           "assert lookup('')=='default'\n")
        def export():
            subprocess.run([sys.executable,"-I","-B","export.py"],cwd=self.root,check=True,capture_output=True)
        export()
        def finish_export():
            self.act("deliver",**self.report(entry="export.py",symbol="lookup"))
            self.act("verify",dispatch=self.current["dispatch"],evidence="host")
        finish_export()
        self.review("point")
        self.conclude()
        self.assertEqual(self.current["phase"],"paused")
        self.act("next",error="phase")
        self.assertEqual(self.call("show",*self.token()),self.current)
        self.act("continue")
        self.act("register",finding=self.finding("R1","A",logic=True),basis="blank labels")
        self.act("repair",batch="A",issue="R1")
        self.assertEqual(self.native(fresh=False)["owner"],a["owner"])
        d=self.current["dispatch"]
        test="assert lookup('  ')=='default'"
        self.check_labels(test,1)
        self.act("red",dispatch=d,issue="R1",case="blank",command="label",assertion=test,exit=1,
                 evidence="fixture-red",untouched=True)
        self.entry.write_text("def lookup(value): return value if value.strip() else 'default'\n")
        self.check_labels(test)
        self.act("deliver",**self.report())
        self.act("green",dispatch=d,issue="R1",case="blank",command="label",exit=0,
                 evidence="fixture-green",regression="export")
        self.act("verify",dispatch=d,evidence="host")
        self.act("retest",batch="B")
        self.assertEqual(self.native(fresh=False)["owner"],b["owner"])
        export()
        finish_export()
        self.assertEqual(self.call("history",*self.token(),"B")["kind"],"historical")
        self.act("final-start")
        self.check_labels(test+"\nassert lookup('')=='default' and lookup('x')=='x'")
        export()
        self.act("final",dispatch=self.current["dispatch"],evidence=proof(["a","b","g"]))
        self.assertEqual(self.current["verification"],"manual")
        self.review("point",error="reviewer")
        self.review("fresh")
        self.conclude(confirmed=["R1"])
        self.act("accept",confirmed=True,reference="synthetic-only")
        self.act("clean")
        self.assertFalse(self.record.exists() or self.anchor.exists())


    def test_f08_missing_protocol(self):
        target=self.installed()
        (target/"task-implement/references/isolation.md").unlink()
        (self.root/self.task).write_text(render(sample()))
        self.call("start",self.task,error="missing-isolation-protocol")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def test_f08_lost_after_next(self):
        target=self.installed()
        self.begin(auto=False)
        self.act("next")
        (target/"task-review-loop/scripts/review-state.sh").unlink()
        self.native(error="missing-review-skill")
        self.assertEqual(self.call("show",*self.token())["phase"],"reserved")
        self.act("cancel")
        self.act("clean")

    def test_f08_inspect_missing_checker(self):
        self.installed("symlink")
        self.installed_checks()
        (self.root/self.task).write_bytes(OLD.read_bytes())
        self.assertEqual(self.call("inspect",self.task),{"mode":"single"})
        (self.root/self.task).write_text(render(sample()))
        self.call("inspect",self.task,error="missing-task-check")
        self.assertFalse(self.record.exists() or self.anchor.exists())

    def test_f08_checker_alone(self):
        self.installed_checks()
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        subprocess.run(["bash",ROOT/"scripts/install-skills.sh","--target",tmp.name,
                        "--skill","task-check"],check=True,capture_output=True)
        checker=Path(tmp.name)/"task-check/scripts/task-check.py"
        p=subprocess.run([sys.executable,"-I","-B",checker,"run","unit","--story","a"*32,"--dispatch","d"*32],
                         cwd=self.root,capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
        self.assertEqual(json.loads(p.stdout)["reason"],"missing-task-implement")
        self.assertFalse(self.record.exists() or self.anchor.exists())



    def test_f08_old_loop_never_loaded(self):
        target=self.installed(skills=("task-implement","task-review-loop","task-check"))
        self.installed_checks()
        self.begin(auto=False)
        loop=target/"task-implement/scripts/task-loop.py"
        loop.write_text("from pathlib import Path\nPath('loaded-old-loop').touch()\n")
        args=["--model","sample","--effort","medium","--task",self.task,"--checks","unit",
              "--story="+self.current["story"],"--batch","A","--revision",self.current["revision"]]
        p=subprocess.run([sys.executable,"-I","-B",self.batch_script.with_name("task-worker.py"),"codex",*args],
                         cwd=self.root,capture_output=True,text=True)
        self.assertFalse((self.root/"loaded-old-loop").exists())
        self.assertEqual(p.returncode,2)
        self.assertEqual(json.loads(p.stdout)["reason"],"incompatible-task-loop")


    def shared_batches(self,checkpoint=False,final=False):
        if len(self.plan["batches"])>2:
            self.plan["batches"][2]["needs"]=["A"]
        if checkpoint:
            self.plan["batches"][1]["checkpoint"]="CP"
        self.begin()
        self.act("next")
        self.finish("A")
        self.act("next")
        self.extend_entry("b")
        self.finish("B")
        if final:
            self.act("refresh")
            self.repeat_current("A")
            self.repeat_current("B")
            self.act("next")
            self.extend_entry("c")
            self.finish("C")

    def extend_entry(self,symbol):
        with self.entry.open("a") as out:
            out.write("def "+symbol+"(): return 1\n")

    def repeat_current(self,key):
        self.act("retest",batch=key)
        self.native(fresh=False)
        self.finish(key)

    def test_r1_04_refresh_repair(self):
        self.shared_batches()
        self.act("register",finding=self.finding("B1","B"),basis="wrong caller")
        self.act("repair",batch="B",issue="B1",error="dependency")
        self.act("refresh")
        self.assertEqual(self.current["queue"],{"A":"retest","B":"repair"})
        self.act("repair",batch="B",issue="B1",error="route")
        self.repeat_current("A")
        self.act("repair",batch="B",issue="B1")
        original=self.native(fresh=False)
        self.assertEqual(original["dependencies"]["A"]["entry_version"],
                         json.loads(self.record.read_text())["history"][-2]["entry_version"])
        self.extend_entry("extra")
        self.finish("B")
        self.repeat_current("A")
        self.assertEqual(self.current["phase"],"pending")
        self.assertEqual(self.current["batch"],"C")
        self.act("next")
        self.finish("C")
        self.final_again()

    def test_r1_04_refresh_checkpoint(self):
        self.shared_batches(checkpoint=True)
        self.act("pause",after="B")
        self.assertEqual(self.current["phase"],"checkpoint")
        self.act("refresh")
        self.repeat_current("A")
        self.repeat_current("B")
        self.assertEqual(self.current["phase"],"checkpoint")
        self.review("cp")
        self.conclude()
        self.assertEqual(self.current["phase"],"paused")
        self.act("refresh",error="phase")
        self.act("continue")
        self.act("next")
        self.finish("C")
        self.final_again()
        self.review("full")
        self.conclude(self.finding("B2","B"))
        self.decide("B2")
        self.act("repair",batch="B",issue="B2")
        self.native(fresh=False)
        self.extend_entry("later")
        self.finish("B")
        self.repeat_current("A")
        self.repeat_current("C")
        self.final_again()
        self.assertEqual(self.current["rounds"],{"checkpoint:CP":1,"formal":1})

    def test_r1_04_refresh_stale(self):
        self.shared_batches()
        self.extend_entry("not_authorized")
        self.act("refresh",error="source-changed")
        self.assertEqual(self.current["phase"],"pending")

    def test_r1_04_refresh_last(self):
        self.shared_batches(final=True)
        self.act("final-start",error="dependency")
        self.act("refresh")
        self.assertEqual(self.current["queue"],{"A":"retest","B":"retest","C":"retest"})
        for key in "ABC":
            self.repeat_current(key)
        self.final_again()

    def test_r1_04_revoke(self):
        self.shared_batches()
        self.act("revoke")
        self.act("refresh",error="authorization")


    def test_r1_04_final_stale_provider(self):
        self.plan=sample()
        self.shared_batches()
        self.act("final-start",error="dependency")
        self.assertEqual(self.current["stale_entries"],["A"])
        self.act("refresh")
        self.repeat_current("A")
        self.repeat_current("B")
        self.act("final-start")
        self.act("final",dispatch=self.current["dispatch"],evidence=proof(["a","b","g"]))

    def test_r1_04_repair_diagnosis(self):
        self.shared_batches()
        self.act("register",finding=self.finding("B1","B"),basis="defect")
        self.act("repair",batch="B",issue="B1",error="dependency")
        self.assertEqual(self.call("show",*self.token()).get("stale_entries"),["A"])


    def test_r1_04_extra_checkpoint(self):
        self.shared_batches(checkpoint=True)
        self.review("cp",error="dependency")
        self.act("refresh")
        self.repeat_current("A")
        self.repeat_current("B")
        self.review("cp")
        self.conclude()
        self.assertEqual(self.current["rounds"],{"checkpoint:CP":1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
