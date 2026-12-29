"""Synthetic clients only. All fixtures live in disposable local repositories."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import fcntl
import time

ROOT = Path(__file__).resolve().parents[1]
SID = '11111111-1111-4111-8111-111111111111'
FAKE = r'''
import json,os,pathlib,re,sys,subprocess,time
P=pathlib.Path
mode=P('../mode').read_text()
prompt=sys.argv[-1]
contract=json.loads(prompt.split("TASK_LOOP ")[-1])
assert "重读" in prompt
d=contract["dispatch"]
P("../dispatch").write_text(d)
if mode=="wrong": sid=sid.replace("1","2")
if mode=="wait": time.sleep(10)
if mode=="fail": sys.exit(24)
def send(**e): print(json.dumps(e),flush=True)
codex=P(sys.argv[0]).name=="codex"
meta=dict(model="wrong" if mode=="model" else "sample",effort="medium")
if codex: send(type="thread.started",thread_id=sid,**meta)
else: send(event="init",conversation_id=sid,init=meta)
if mode=="event-error":
    if codex: send(type="turn.failed")
    else: send(event="result",result=dict(status="FAILED",conversation_id=sid))
    sys.exit()
if mode=="malformed":
    if codex: send(type="item.completed",item=None)
    else: send(event="result",result=None)
    sys.exit()
if mode=="mismatch":
    if codex: send(type="turn.completed",model="wrong")
    else: send(event="result",result=dict(status="SUCCESS",conversation_id=sid,model="wrong"))
    sys.exit()
if mode=="unterminated": sys.exit()
if mode=="failed-transfer":
    result=contract["host_result"][0]
    assert result["status"]=="failed" and result["exit"]==4 and P(result["log"]).is_file()
if mode=="diagnose":
    assert contract["feedback"]=="check adjacent case"
    assert contract["host_result"][0]["status"]=="failed"
    P("fixed").touch()
if mode=="local-host":
    answer=dict(status="needs_host_check",blocked_gate="unit",reason="permission",dispatch=d)
elif mode in ("blocked","failed-transfer"):
    answer=dict(status="needs_host_check",blocked_gate="external",reason="permission",dispatch=d)
else:
    runs=[]
    if mode=="approved":
        cmd=[sys.executable,"-I","-B","../adapter.py","host","external","--dispatch",d]
        assert "python3 -I -B scripts/adapter.py host external --dispatch "+d in prompt
        runs.append(json.loads(subprocess.check_output(cmd))["run"])
        with P("../runs").open("a") as seen: print(runs[-1],file=seen)
    elif mode=="old":
        runs.append(P("../old").read_text())
    elif mode not in ("host","host-matrix"):
        cmd=[sys.executable,"-I","-B",contract["checker"],"run","unit","--dispatch",d]
        row=json.loads(subprocess.check_output(cmd))
        runs.append(row["run"])
        P("../old").write_text(row["run"])
        with P("../runs").open("a") as seen: print(row["run"],file=seen)
        if mode=="tamper": P(row["log"]).write_text("forged\nTASK_CHECK count=2 skip=0\n")
        if mode=="lost": P(row["log"]).rename(P(row["log"]+".held"))
        if mode=="stale": P("edited").touch()
        if mode=="task": P("brief.md").write_text("new")
    answer=dict(status="done",dispatch=d,runs=runs,issues={"R1":{"outcome":"verified","check":contract["checks"][0]}})
    if mode in ("fixed","disputed","proof","bad-proof"):
        answer["issues"]["R1"]["outcome"]="disputed" if mode=="disputed" else "fixed"
        if mode in ("proof","bad-proof"):
            path=P("/tmp/task-worker-"+d+".proof")
            with path.open("w") as out:
                os.chmod(path,0o600)
                print(json.dumps(dict(dispatch=d if mode=="proof" else "a"*32,coverage="private marker",
                          issues={"R1":{"case":"test_example","red":"failing command and assertion",
                                          "green":"passing command","regression":"unit run"}})),file=out)
            answer["proof"]=str(path)
    elif mode!="no-coverage":
        P(contract["proof"]).write_text(json.dumps(dict(dispatch=d,coverage="synthetic coverage",
          issues={key:dict(basis="unit test") for key in contract["issues"]})))
    if mode=="missing": answer["runs"]=[]
    if not contract["issues"]: answer["issues"]={}
    if mode in ("matrix","diagnose","short","gap","dispute","empty","host-matrix"):
        path=P(contract["proof"])
        proof=json.loads(path.read_text())
        case=dict(entry="save",effect="one write",counterexample="drops id",adjacent="reload")
        proof["cases"]={"SAVE":case,"RETRY":case}
        if mode=="short": proof["cases"].pop("RETRY")
        if mode=="gap": proof["cases"]["SAVE"]["gap"]="pending"
        if mode=="empty": case["effect"]=" "
        if mode=="dispute": answer["issues"]["R1"]["outcome"]="disputed"
        path.write_text(json.dumps(proof))
    if mode=="omit": answer["issues"]={}
    if mode=="round": answer["dispatch"]="a"*32
reply="secret" if mode=="format" else json.dumps(answer)
if mode=="fenced": reply="\n```json\n"+reply+"\n```\n"
if mode=="omit-bad-proof": P(contract["proof"]).write_text("{}")
if mode=="omit-bad-issues": answer["issues"]={}
if mode in ("omit-runs","omit-bad-proof","omit-bad-issues"): reply=json.dumps({k:v for k,v in answer.items() if k!="runs"})
if mode=="wrong-pair": reply=json.dumps(dict(answer,dispatch="b"*32))*2
if mode=="wrong-tail": reply=json.dumps(dict(answer,dispatch="b"*32))+" secret"
if mode=="polluted": reply="```json\n"+reply+"\n``` secret"
if mode=="fenced-pair": reply="```json\n"+reply+reply+"\n```"
if mode=="narrative": reply="secret "+reply
if mode=="multiple": reply+=reply
if mode=="duplicate": reply='{"status":"secret",'+reply[1:]
if mode=="fields": reply=json.dumps(dict(dispatch=d,status="done"))
if mode=="type": reply=json.dumps(dict(answer,runs="secret"))
if mode=="event-duplicate":
    print('{"type":"secret","type":"other","event":"secret","event":"other"}')
usage=dict(input_tokens=10,cached_input_tokens=14 if mode=="bad-usage" else 4,output_tokens=6,reasoning_output_tokens=9 if mode=="bad-usage" else 2)
if mode.startswith("usage-"):
    usage.update(json.loads(P("../usage").read_text()))
if codex:
    send(type="item.completed",item=dict(type="agent_message",text=reply))
    send(type="turn.completed",usage=usage)
else:
    send(event="result",result=dict(status="SUCCESS",conversation_id=sid,response=reply,usage=usage if mode.startswith("usage-") else None))
'''


class CleanupSafety(unittest.TestCase):
    def test_cleanup_never_follows_foreign_or_swapped_log(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            fixture=Loop()
            fixture.base=fixture.root=root
            fixture.check=ROOT/"skills/task-check/scripts/task-check.py"
            fixture.env={}
            fixture.runs=set()
            foreign=root/f"task-check-other-1-{root.stat().st_ino}-aaaaaaaaaaaaaaaa.json"
            forged=root/f"task-check-test-1-{root.stat().st_ino}-bbbbbbbbbbbbbbbb.json"
            sentinel=root/"sentinel"
            sentinel.write_text("unrelated")
            for f in (foreign,forged):
                f.write_text(json.dumps(dict(log=str(sentinel))))
            # Exercise the old cleanup solely against private fixtures.
            with patch.object(Path,"glob",return_value=[foreign,forged]):
                fixture.cleanup()
            self.assertTrue(sentinel.exists())
            self.assertTrue(foreign.exists())
            self.assertTrue(forged.exists())


class Loop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base/"repo"
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.skills = self.base/"skills"
        subprocess.run(["bash", ROOT/"scripts/install-skills.sh", "--mode", "copy",
                        "--target", self.skills, "--skill", "task-implement", "--skill", "task-check"],
                       check=True, capture_output=True)
        self.worker = self.skills/"task-implement/scripts/task-worker.py"
        self.check = self.skills/"task-check/scripts/task-check.py"
        (self.root/".agents").mkdir()
        (self.root/"brief.md").write_text("R1")
        self.cfg = self.root/".agents/task-check.json"
        self.item = dict(kind="test", gate="unit", argv=["python3", "-I", "-B", "probe.py"], timeout=10)
        self.cfg.write_text(json.dumps(dict(checks=dict(unit=self.item,external=dict(kind="external",gate="integration")))))
        self.tool = self.root/"probe.py"
        self.tool.write_text("print('TASK_CHECK count=2 skip=0')")
        self.adapter = self.base/"adapter.py"
        self.adapter.write_text(f"""import runpy,sys
w=runpy.run_path({str(self.worker)!r})
if 'HOST_COMMANDS' in w:
    w['HOST_COMMANDS']['integration']='python3 -I -B scripts/adapter.py host external --dispatch'
w['HOST_GATES']['integration']={dict(self.item,gate='integration')!r}
w['HOST_GATES']['build']={dict(self.item,gate='build')!r}
w['REQUEST_GATES']['integration']='python3 -I -B adapter.py host external'
raise SystemExit(w['main']())
""")
        for name in ("codex", "agy"):
            tool = self.base/name
            tool.write_text(f"#!{sys.executable}\nsid={SID!r}\n"+FAKE)
            tool.chmod(0o700)
        self.env = dict(PATH=str(self.base)+":"+os.environ["PATH"], HOME=str(self.base))
        stat = self.root.stat()
        self.addCleanup(Path(f"/tmp/mm-worker-{stat.st_dev}-{stat.st_ino}.lock").unlink, missing_ok=True)
        self.runs=set()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        ledger=self.base/"runs"
        if ledger.exists():
            self.runs.update(ledger.read_text().splitlines())
        for rid in self.runs:
            # The runner verifies project, ownership, prefix and log inode before removal.
            subprocess.run([sys.executable,"-I","-B",self.check,"clean",rid],cwd=self.root,
                           env=self.env,capture_output=True,check=True)
        for d in getattr(self, "dispatches", set()):
            subprocess.run([sys.executable,"-I","-B", self.adapter,"clean",d],cwd=self.root,capture_output=True)

    def call(self, *args, code=0, script=None):
        p = subprocess.run([sys.executable,"-I","-B",script or self.adapter,*args],cwd=self.root,
                           env=self.env,capture_output=True,text=True,timeout=15)
        self.assertNotIn("secret",p.stdout+p.stderr)
        data=json.loads(p.stdout)
        if data.get("run") and args[0] in ("run","host"):
            self.runs.add(data["run"])
        if data.get("dispatch"):
            self.dispatches=getattr(self,"dispatches",set())|{data["dispatch"]}
        self.assertEqual(p.returncode,code,p.stdout+p.stderr)
        return data

    def invoke(self, mode="ok", *extra, client="codex", checks="unit", code=0, action="--run", issues="R1"):
        (self.base/"mode").write_text(mode)
        return self.call(client,"--model","sample","--effort","medium","--task","brief.md",
                         "--checks",checks,"--issues",issues,action,*extra,code=code)

    def test_host_binding(self):
        config=json.loads(self.cfg.read_text())
        self.tool.write_text("from pathlib import Path\nPath('../launched').touch()\nprint('TASK_CHECK count=1 skip=0')")
        for key,gate in (("alias","integration"),("external","build")):
            with self.subTest(key=key):
                config["checks"][key]=dict(kind="external",gate=gate)
                self.cfg.write_text(json.dumps(config))
                a=self.invoke("blocked",checks="external,alias",code=2)
                self.call("host",key,"--dispatch",a["dispatch"],code=2)
                self.assertFalse(Path(a["record"]+".host-"+key).exists())
                self.assertFalse((self.base/"launched").exists())

    def test_rebuild_rejects_contaminated_reply(self):
        for mode in ("multiple","wrong-pair","wrong-tail","polluted","fenced-pair","narrative","duplicate"):
            with self.subTest(mode=mode):
                row=self.invoke(mode,issues="",code=1)
                self.assertEqual(row["stage"],"parse")
                self.call("rebuild",row["dispatch"],row["candidates"][0],code=2)
                self.assertFalse(row.get("rebuildable"))

    def test_rebuild_missing_key(self):
        for mode in ("omit-runs","missing"):
            for issues in ("","R1"):
                with self.subTest(mode=mode,issues=issues):
                    row=self.invoke(mode,issues=issues,code=1)
                    self.assertTrue(row.get("rebuildable"))
                    self.assertEqual(row["reason"],"format" if mode=="omit-runs" else "missing-gates")
                    self.assertEqual(self.call("rebuild",row["dispatch"],row["candidates"][0])["status"],"done")

        for mode,reason in (("omit-bad-proof","issue-proof"),("omit-bad-issues","issues")):
            with self.subTest(mode=mode):
                row=self.invoke(mode,code=1)
                self.assertEqual(row["reason"],reason)
                self.assertFalse(row.get("rebuildable"))
                self.call("rebuild",row["dispatch"],(self.base/"old").read_text(),code=2)

    def plan(self, gate="unit"):
        (self.root/"brief.md").write_text(
            f"<!-- task-case SAVE {gate} TASK_CASE save ok -->\n"
            f"<!-- task-case RETRY {gate} TASK_CASE retry ok -->\n")
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CASE retry ok\\nTASK_CHECK count=2 skip=0')")

    def test_declared_cases_before_review(self):
        self.plan()
        for mode in ("ok","short","gap","empty","dispute"):
            with self.subTest(mode=mode):
                a=self.invoke(mode,code=1)
                self.assertNotEqual(a["status"],"done")
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CHECK count=22 skip=0')")
        self.assertEqual(self.invoke("matrix",code=1)["reason"],"missing-case")
        self.plan()
        a=self.invoke("matrix")
        self.assertEqual(a["review"],"ready")
        self.assertEqual(self.call("result",a["dispatch"])["review"],"ready")

    def test_native_actual_logs(self):
        self.plan()
        proof=dict(entry="route",effect="one write",adjacent="reload",counterexample="blind retry")
        with tempfile.NamedTemporaryFile(prefix="task-proof-",dir="/tmp",mode="w") as out:
            args=["ready","brief.md",out.name]
            json.dump(dict(cases=dict(SAVE=proof,RETRY=proof)),out)
            out.flush()
            row=self.call("run","unit",script=self.check)
            self.assertEqual(self.call(*args,row["run"])["review"],"ready")
            self.call(*args,row["run"],row["run"],code=2)
            self.tool.write_text("print('TASK_CASE save ok\\nTASK_CHECK count=2 skip=0')")
            self.call(*args,row["run"],code=2)
            row=self.call("run","unit",script=self.check)
            self.assertEqual(self.call(*args,row["run"],code=2)["reason"],"missing-case")

    def test_declared_freshness_and_unique_cases(self):
        self.plan()
        a=self.invoke("matrix")
        (self.root/"change").touch()
        self.assertNotEqual(self.call("status",a["dispatch"]).get("review"),"ready")
        with open(a["record"]+".lock","r+b") as busy:
            fcntl.flock(busy,fcntl.LOCK_EX)
            self.assertNotIn("review",self.call("status",a["dispatch"]))
        self.call("result",a["dispatch"],code=2)
        for text in ["TASK_CASE save ok", "TASK_CASE retry ok", "TASK_CASE save ok\\nTASK_CASE save ok\\nTASK_CASE retry ok"]:
            self.tool.write_text(f"print('{text}\\nTASK_CHECK count=12 skip=0')")
            self.assertEqual(self.invoke("matrix",code=1)["reason"],"missing-case")
        for line in ("<!-- task-case BAD -->","<!-- task-case SAVE unit TASK_CASE new ok -->",
                     "<!-- task-case NEW unit TASK_CASE save ok -->",
                     "<!-- task-case NEW unknown TASK_CASE new ok -->"):
            self.plan()
            with (self.root/"brief.md").open("a") as file: print(line,file=file)
            self.assertEqual(self.invoke("matrix",code=2)["reason"],"case-plan")

    def test_native_host_opt_in(self):
        self.plan("external")
        self.call("native-host","external",code=2)
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            "w['NATIVE_HOST'].add('external')\nraise SystemExit"))
        self.call("native-host","external","extra",code=2)
        receipt=self.call("native-host","external")
        self.assertIsNone(receipt["dispatch"])
        proof=dict(entry="route",effect="one write",adjacent="reload",counterexample="blind retry")
        with tempfile.NamedTemporaryFile(prefix="task-proof-",dir="/tmp",mode="w") as out:
            json.dump(dict(cases=dict(SAVE=proof,RETRY=proof)),out)
            out.flush()
            args=["ready","brief.md",out.name,receipt["run"]]
            self.assertEqual(self.call(*args)["review"],"ready")
            Path(receipt["log"]).write_text("forged")
            self.call(*args,code=2)

    def test_host_fallback_multiple(self):
        self.plan()
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_LOCAL'].update(unit={self.item!r},other={dict(self.item,gate='other')!r})\nraise SystemExit"))
        cfg=json.loads(self.cfg.read_text())
        cfg["checks"]["other"]=dict(self.item,gate="other")
        self.cfg.write_text(json.dumps(cfg))
        a=self.invoke("local-host","--host-only","unit,other",checks="unit,other",code=2)
        x,y=[self.call("host",k,"--dispatch",a["dispatch"]) for k in ("unit","other")]
        self.assertEqual(self.invoke("host-matrix","--resume",SID,"--record",a["record"],
            "--host-run",x["run"],"--host-run",y["run"],checks="unit,other")["review"],"ready")

    def test_local_host_roundtrip(self):
        self.plan()
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_LOCAL']['unit']={self.item!r}\nraise SystemExit"))
        a=self.invoke("local-host","--host-only","unit",code=2)
        cmd=("host","unit","--dispatch",a["dispatch"])
        receipt=self.call(*cmd)
        self.call(*cmd,code=2)
        b=self.invoke("host","--host-run",receipt["run"],"--resume",SID,"--record",a["record"],code=1)
        self.assertEqual(b["reason"],"case-proof")
        c=self.invoke("host-matrix","--host-run",receipt["run"],"--resume",SID,"--record",a["record"])
        self.assertEqual(c["review"],"ready")
        self.assertEqual(self.call("result",c["dispatch"])["runs"],[receipt["run"]])
        self.invoke("local-host",code=1)
        self.call("native-host","unit",code=2)
        self.invoke("local-host","--host-only","unit","--request-gate","integration",code=2)
        cfg=json.loads(self.cfg.read_text())
        cfg["checks"]["unit"]["timeout"]+=1
        self.cfg.write_text(json.dumps(cfg))
        self.invoke("local-host","--host-only","unit",code=2)

    def test_failure_feedback_to_same_worker(self):
        self.plan()
        self.tool.write_text("import pathlib,sys\nif not pathlib.Path('fixed').exists(): sys.exit(4)\n"+self.tool.read_text())
        for client in ("codex","gemini"):
            (self.root/"fixed").unlink(missing_ok=True)
            a=self.invoke("blocked",client=client,checks="external",code=2)
            bad=self.call("host","external","--dispatch",a["dispatch"],code=1)
            self.assertEqual(bad["exit"],4)
            with tempfile.NamedTemporaryFile(mode="w",prefix="task-feedback-",dir="/tmp") as f:
                json.dump(dict(dispatch=a["dispatch"],text="check adjacent case"),f)
                f.flush()
                b=self.invoke("diagnose","--resume",SID,"--record",a["record"],"--feedback",f.name,
                              "--host-run",bad["run"],client=client,checks="unit,external",code=1)
                self.assertTrue((self.root/"fixed").is_file())
                self.assertEqual(b["reason"],"missing-gates")
                c=self.invoke("blocked","--resume",SID,"--record",b["record"],client=client,checks="unit,external",code=2)
                good=self.call("host","external","--dispatch",c["dispatch"])
                done=self.invoke("matrix","--host-run",good["run"],"--resume",SID,"--record",c["record"],
                                 checks="unit,external",client=client)
                self.assertEqual(done["review"],"ready")
                self.assertNotIn(bad["run"],done["runs"])

    def test_fresh_feedback_and_review_round(self):
        self.plan()
        a=self.invoke("blocked","--review-round","2",checks="unit,external",code=2)
        with tempfile.NamedTemporaryFile(prefix="task-feedback-",dir="/tmp",mode="w") as out:
            json.dump(dict(dispatch=a["dispatch"],text="new instruction"),out)
            out.flush()
            args=["--resume",SID,"--record",a["record"],"--feedback",out.name,"--review-round","2"]
            b=self.invoke("matrix",*args)
            self.assertEqual(b["review"],"ready")
            self.assertNotIn("new instruction",Path(b["record"]).read_text())
            self.invoke("matrix","--resume",SID,"--record",b["record"],"--feedback",out.name,code=2)
            data=self.call("usage",a["dispatch"],b["dispatch"])
            self.assertEqual(data["by_review"]["2"]["dispatches"],2)

    def test_client_usage_origins(self):
        def client_usage(client,**tags):
            (self.base/"usage").write_text(json.dumps(tags))
            row=self.invoke("usage-sample",client=client)
            self.assertNotIn("secret",Path(row["record"]).read_text())
            return row["dispatch"]
        for client in ("codex","gemini"):
            if client=="gemini":
                self.assertIsNone(self.call("usage",client_usage(client))["tokens"])
            for tags in (dict(mode="cumulative",source="same"),dict(cumulative=True),
                         dict(mode="delta",source=None),dict(mode="unknown"),dict(source="same")):
                with self.subTest(client=client,tags=tags):
                    a=client_usage(client,**tags)
                    self.assertIsNone(self.call("usage",a)["tokens"])
        cumulative=[client_usage(c,mode="cumulative",source="same") for c in ("codex","gemini")]
        self.assertIsNone(self.call("usage",*cumulative)["tokens"])
        a,b=[client_usage(c,mode="delta",source="secret") for c in ("codex","gemini")]
        self.assertEqual(self.call("usage",a,a)["tokens"],16)
        with self.subTest(case="two clients"):
            self.call("usage",a,b,code=2)
        with tempfile.NamedTemporaryFile(prefix="task-usage-",suffix=".jsonl",dir="/tmp",delete=False) as stream:
            path=Path(stream.name)
        self.addCleanup(path.unlink)
        for source in ("secret",a,"other"):
            with self.subTest(case="metrics",source=source):
                data=dict(story="brief.md",role="designer",round=1,event="token_usage_record",
                          id="e1",source=source,input_tokens=1,output_tokens=2)
                path.write_text(json.dumps(data))
                row=self.call("usage",a,"--metrics",str(path),code=0 if source=="other" else 2)
                if source=="other":
                    self.assertEqual(row["tokens"],19)

    def test_terminal_contract(self):
        for client in ("codex","gemini"):
            with self.subTest(client=client):
                a=self.invoke("fenced",client=client,issues="")
                self.assertEqual(a["status"],"done")
                b=self.invoke("blocked","--resume",SID,"--record",a["record"],client=client,checks="external",code=2)
                host=self.call("host","external","--dispatch",b["dispatch"])
                c=self.invoke("host","--resume",SID,"--record",b["record"],"--host-run",host["run"],
                              client=client,checks="external")
                self.assertEqual(c["runs"],[host["run"]])
            for mode,stage in (("malformed","event"),("event-duplicate","event"),("unterminated","terminal"),
                               ("narrative","parse"),("multiple","parse"),("duplicate","parse"),
                               ("fields","fields"),("type","fields")):
                with self.subTest(client=client,mode=mode):
                    row=self.invoke(mode,client=client,issues="",code=1)
                    self.assertEqual(row["reason"],"format")
                    self.assertEqual(row.get("stage"),stage)
                    if stage=="parse":
                        self.assertTrue(row["candidates"])

    def test_busy_does_not_consume_host(self):
        self.tool.write_text("from pathlib import Path\nPath('../launch').touch()\nprint('TASK_CHECK count=1 skip=0')")
        a=self.invoke("blocked",checks="external",code=2)
        args=("host","external","--dispatch",a["dispatch"])
        lock=os.open(self.root,os.O_RDONLY)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX)
            row=self.call(*args,code=2)
            self.assertEqual((row["status"],row["reason"]),("blocked","busy"))
            self.assertFalse(Path(a["record"]+".host-external").exists())
            self.assertFalse((self.base/"launch").exists())
        finally:
            os.close(lock)
        self.assertEqual(self.call(*args)["status"],"passed")
        self.call(*args,code=2)

    def test_stale_host_and_failed_transfer(self):
        self.tool.write_text("raise SystemExit(4)")
        a=self.invoke("blocked",checks="external",code=2)
        args=("host","external","--dispatch",a["dispatch"])
        bad=self.call(*args,code=1)
        self.call(*args,code=2)
        b=self.invoke("failed-transfer","--host-run",bad["run"],"--resume",SID,"--record",a["record"],
                      checks="external",code=2)
        self.assertEqual(b["status"],"needs_host_check")
        self.tool.write_text("raise SystemExit(0)")
        self.call("host","external","--dispatch",b["dispatch"],code=2)
        self.assertFalse(Path(b["record"]+".host-external").exists())

    def test_metrics_sources(self):
        with tempfile.NamedTemporaryFile(prefix="task-usage-",suffix=".jsonl",dir="/tmp",delete=False) as stream:
            path=Path(stream.name)
        self.addCleanup(path.unlink)
        event=dict(story="brief.md",role="coordinator",round=1,event="token_usage_record",id="a",
                   input_tokens=6,cached_input_tokens=4,output_tokens=1,source="slice1",elapsed_ms=8)
        def read(*items,code=0):
            path.write_text("".join(json.dumps(x)+"\n" for x in items))
            return self.call("usage","--metrics",str(path),code=code)
        with self.subTest(role="designer"):
            result=read(event,event,dict(event,id="b",role="designer",source="slice2",round=2))
            self.assertEqual(result["tokens"],14)
            self.assertEqual(result["roles"]["designer"]["elapsed_ms"],8)
            self.assertIsNone(result["calls"])
        for patch in (dict(id="b"),dict(input_tokens=5),dict(source="slice2"),dict(mode="cumulative"),
                      dict(cumulative=True)):
            with self.subTest(patch=patch):
                read(event,dict(event,**patch),code=2)

    def test_host_requires_live_uncancelled_dispatch(self):
        marker=self.base/"launched"
        self.tool.write_text("from pathlib import Path\nPath('../launched').touch()\nprint('TASK_CHECK count=2 skip=0')")
        for cancelled in (False,True):
            with self.subTest(cancelled=cancelled):
                a=self.invoke("blocked",checks="external",code=2)
                path=Path(a["record"])
                data=json.loads(path.read_text())
                data.update(status="running",request_gate="integration")
                path.write_text(json.dumps(data))
                with Path(str(path)+".lock").open("r+b") as lock:
                    if cancelled:
                        fcntl.flock(lock,fcntl.LOCK_EX)
                        lock.write(b"cancel")
                        lock.flush()
                    p=subprocess.run([sys.executable,"-I","-B",self.adapter,"host","external","--dispatch",a["dispatch"]],
                                     cwd=self.root,env=self.env,capture_output=True)
                    if b"run=" in p.stderr:
                        self.runs.add(p.stderr.decode().strip().split("=")[1])
                    launched=marker.exists()
                    marker.unlink(missing_ok=True)
                    self.assertFalse(launched)
                    self.assertEqual(p.returncode,2)

    def test_host_term(self):
        self.tool.write_text("""import os,signal,sys,time
from pathlib import Path
def stop(*args):
    Path("../stopped").touch()
    sys.exit(143)
signal.signal(signal.SIGTERM,stop)
Path("../ready").write_text(os.environ["TASK_CHECK_SCRATCH"])
time.sleep(3)
Path("../expired").touch()
""")
        a=self.invoke("blocked",checks="external",code=2)
        cmd=[sys.executable,"-I","-B",self.adapter,"host","external","--dispatch",a["dispatch"]]
        with subprocess.Popen(cmd,cwd=self.root,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
            rid=proc.stderr.readline().decode().strip().split("=")[1]
            ready=self.base/"ready"
            for _ in range(100):
                if ready.exists(): break
                time.sleep(.03)
            scratch=Path(ready.read_text())
            proc.terminate()
            proc.wait(timeout=8)
            state=self.call("status",rid,script=self.check,code=1 if proc.returncode==1 else 0)
            self.runs.add(rid)
            self.assertTrue((self.base/"stopped").exists())
            self.assertFalse(scratch.exists())
            self.assertEqual(state["reason"],"interrupted")
            self.assertEqual(state["status"],"failed")

    def test_event_reasons(self):
        for client in ("codex","gemini"):
            for mode,reason in (("event-error","client"),("malformed","format"),("mismatch","client-identity")):
                with self.subTest(client=client,mode=mode):
                    self.assertEqual(self.invoke(mode,client=client,code=1)["reason"],reason)

    def test_initial_coverage(self):
        self.assertEqual(self.invoke("no-coverage",issues="",code=1)["reason"],"issue-proof")
        a=self.invoke(issues="")
        self.assertEqual(a["proof"],a["record"]+".proof")

    def test_issue_proof(self):
        for mode in ("fixed","disputed","bad-proof"):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke(mode,code=1)["reason"],"issue-proof")
        result=self.invoke("proof")
        self.assertNotIn("private marker",json.dumps(result))
        path=Path(result["proof"])
        self.assertEqual(path,Path(result["record"]+".proof"))
        self.call("result",result["dispatch"])
        path.write_text("edited")
        self.call("result",result["dispatch"],code=2)

    def test_candidate_runs(self):
        self.tool.write_text("print('TASK_CHECK count=1 skip=1')")
        result=self.invoke(code=1)
        self.assertEqual(result["reason"],"review-skip")
        self.assertNotIn("runs",result)
        run=result["candidates"][0]
        self.assertEqual(self.call("rebuild",result["dispatch"],run,"--review-skip",run)["status"],"done")

    def test_bad_client_subsets(self):
        a=self.invoke("bad-usage")
        usage=self.call("usage",a["dispatch"])
        self.assertIsNone(usage["cached_input_tokens"])
        self.assertIsNone(usage["reasoning_output_tokens"])
        self.assertEqual(usage["tokens"],16)

    def test_bad_usage_subsets(self):
        with tempfile.NamedTemporaryFile(prefix="task-usage-",suffix=".jsonl",dir="/tmp",delete=False) as stream:
            self.addCleanup(Path(stream.name).unlink)
            data=dict(story="brief.md",role="reviewer",round=2,event="token_usage_record",id="e1",
                      input_tokens=5,cached_input_tokens=6,output_tokens=4,reasoning_output_tokens=5)
            stream.write(json.dumps(data).encode())
        self.call("usage","--metrics",stream.name,code=2)

    def test_directions_resume_and_usage(self):
        for client in ("codex","gemini"):
            a=self.invoke(client=client)
            self.assertEqual(a["status"],"done")
            b=self.invoke("ok","--resume",SID,"--record",a["record"],client=client)
            self.assertNotEqual(a["dispatch"],b["dispatch"])
            self.assertEqual(b["session"],SID)
            self.invoke("wrong","--resume",SID,"--record",a["record"],client=client,code=1)
            data=self.call("usage",a["dispatch"],a["dispatch"],b["dispatch"])
            self.assertEqual(data["dispatches"],2)
            self.assertEqual(data["tokens"],32 if client=="codex" else None)
            self.assertEqual(data["gates"],2)

    def test_rejections(self):
        prior=self.invoke()
        for mode,reason in [("old","wrong-dispatch"),("round","wrong-dispatch"),("task","task-changed"),
                            ("omit","issues"),("missing","missing-gates"),("tamper","invalid-evidence"),
                            ("lost","invalid-evidence"),("stale","stale"),("model","client-identity"),
                            ("fail","client"),("format","format")]:
            with self.subTest(mode=mode):
                result=self.invoke(mode,code=1)
                if mode=="lost":
                    rid=(self.base/"old").read_text()
                    path=Path("/tmp/task-check."+rid)
                    Path(str(path)+".held").rename(path)
                self.assertEqual(result["reason"],reason)
        self.call("usage",str(self.cfg),code=2)
        self.call("rebuild",prior["dispatch"],code=2)

    def test_rebuild_skip(self):
        a=self.invoke("missing",code=1)
        run=a["candidates"][0]
        self.assertEqual(self.call("rebuild",a["dispatch"],run)["status"],"done")
        self.tool.write_text("print('TASK_CHECK count=1 skip=1')")
        a=self.invoke(code=1)
        self.assertEqual(a["reason"],"review-skip")
        run=a["candidates"][0]
        self.assertEqual(self.call("rebuild",a["dispatch"],run,"--review-skip",run)["status"],"done")

    def test_background(self):
        a=self.invoke("wait",action="--start")
        d=a["dispatch"]
        self.assertEqual(self.call("status",d)["status"],"running")
        self.call("clean",d,code=2)
        self.call("cancel",d)
        self.assertEqual(self.call("wait",d,code=1)["reason"],"cancelled")
        self.call("clean",d)
        self.call("status",d,code=2)
        b=self.invoke(action="--start")
        self.assertEqual(self.call("wait",b["dispatch"])["status"],"done")
        self.assertEqual(self.call("result",b["dispatch"])["status"],"done")

    def test_fixed_approval(self):
        for client in ("codex","gemini"):
            a=self.invoke("approved","--request-gate","integration",checks="external",client=client)
            self.assertEqual(a["request_gate"],"integration")
            b=self.invoke("blocked","--resume",SID,"--record",a["record"],checks="external",client=client,code=2)
            self.assertIsNone(b["request_gate"])
            self.invoke("wait","--timeout","1",client=client,code=1)

    def test_host(self):
        a=self.invoke("blocked",checks="external",code=2)
        self.assertEqual(a["status"],"needs_host_check")
        d=a["dispatch"]
        self.call("run","external","--dispatch",d,script=self.check,code=2)
        self.call("host","unit","--dispatch",d,code=2)
        row=self.call("host","external","--dispatch",d)
        b=self.invoke("host","--host-run",row["run"],"--resume",SID,"--record",a["record"],checks="external")
        self.assertEqual(b["status"],"done")

    def test_multiple_host_and_failure(self):
        cfg=json.loads(self.cfg.read_text())
        cfg["checks"]["second"]=dict(kind="external",gate="build")
        self.cfg.write_text(json.dumps(cfg))
        self.tool.write_text("raise SystemExit(4)")
        a=self.invoke("blocked",checks="external,second",code=2)
        bad=self.call("host","external","--dispatch",a["dispatch"],code=1)
        b=self.invoke("blocked","--host-run",bad["run"],"--resume",SID,"--record",a["record"],
                      checks="external,second",code=2)
        self.assertEqual(b["status"],"needs_host_check")
        self.tool.write_text("print('TASK_CHECK count=2 skip=0')")
        c=self.invoke("blocked",checks="external,second",code=2)
        runs=[self.call("host",key,"--dispatch",c["dispatch"])["run"] for key in ("external","second")]
        d=self.invoke("host","--resume",SID,"--record",c["record"],"--host-run",runs[0],
                      "--host-run",runs[1],checks="external,second")
        self.assertEqual(d["runs"],runs)
        self.call("host","second","--dispatch",c["dispatch"],code=2)

    def test_format_rebuild_and_unstarted_dispatch(self):
        self.call("run","unit","--dispatch","a"*32,script=self.check,code=2)
        a=self.invoke("format",issues="",code=1)
        self.call("rebuild",a["dispatch"],a["candidates"][0])
        a=self.invoke("format",code=1)
        self.call("rebuild",a["dispatch"],a["candidates"][0],code=2)

    def test_explicit_metrics(self):
        a=self.invoke()
        stream=tempfile.NamedTemporaryFile(prefix="task-usage-",suffix=".jsonl",dir="/tmp",delete=False)
        path=Path(stream.name)
        self.addCleanup(path.unlink)
        data=dict(story="brief.md",role="reviewer",round=2,event="token_usage_record",id="e1",
                  input_tokens=6,cached_input_tokens=3,output_tokens=4,reasoning_output_tokens=1,
                  calls=1,wait_ms=200)
        with stream:
            stream.write(((json.dumps(data)+"\n")*2+json.dumps(dict(data,id="e2",role="coordinator"))+"\n").encode())
        result=self.call("usage",a["dispatch"],"--metrics",str(path))
        self.assertEqual(result["tokens"],36)
        self.assertEqual(len(result["rounds"]),3)
        self.assertEqual(result["dispatches"],1)
        self.call("usage",a["dispatch"],"--metrics",str(self.cfg),code=2)

    def test_usage_per_role_and_round(self):
        with tempfile.NamedTemporaryFile(prefix="task-usage-",suffix=".jsonl",dir="/tmp",delete=False) as stream:
            path=Path(stream.name)
            self.addCleanup(path.unlink)
            data=dict(story="brief.md",role="reviewer",round=2,event="token_usage_record",id="e1",
                      input_tokens=5,cached_input_tokens=2,output_tokens=4,reasoning_output_tokens=1,
                      calls=1,wait_ms=200,gates=2)
            for row in (data,dict(data,id="e2"),dict(data,id="e3",round=3,wait_ms=None),
                        dict(data,id="e4",role="coordinator",input_tokens=None)):
                stream.write((json.dumps(row)+"\n").encode())
        result=self.call("usage","--metrics",str(path))
        self.assertEqual(result["gates"],8)
        self.assertIsNone(result["tokens"])
        self.assertEqual(result["roles"]["reviewer"]["tokens"],27)
        self.assertIsNone(result["roles"]["reviewer"]["wait_ms"])
        self.assertEqual(result["by_round"]["reviewer"]["2"]["tokens"],18)
        self.assertEqual(result["by_round"]["reviewer"]["2"]["calls"],2)
        self.assertIsNone(result["roles"]["coordinator"]["tokens"])
        self.assertEqual(result["dispatches"],0)

    def test_suggestions(self):
        cfg=json.loads(self.cfg.read_text())
        cfg["impact"]={"probe.py":["unit"]}
        self.cfg.write_text(json.dumps(cfg))
        self.assertEqual(self.call("suggest","probe.py",script=self.check)["checks"],["unit"])
        self.assertEqual(set(self.call("suggest","unknown",script=self.check)["checks"]),{"unit","external"})

    def test_reuse_requires_declared_inputs(self):
        self.call("run","unit",script=self.check)
        row=self.call("run","unit",script=self.check)
        self.call("run","unit","--reuse",row["run"],script=self.check,code=2)
        (self.root/".gitignore").write_text("version\n")
        v=self.root/"version"
        v.write_text("1")
        self.item["reuse_inputs"]=["version"]
        self.cfg.write_text(json.dumps(dict(checks=dict(unit=self.item))))
        a=self.call("run","unit",script=self.check)
        b=self.call("run","unit","--reuse",a["run"],script=self.check)
        self.assertEqual(b["reused_from"],a["run"])
        v.write_text("2")
        self.call("run","unit","--reuse",a["run"],script=self.check,code=2)

if __name__=="__main__":
    unittest.main()
