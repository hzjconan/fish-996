"""Synthetic clients only. All fixtures live in disposable local repositories."""
import json
import runpy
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
if mode in ("wrong","usage-next"): sid=sid.replace("1","2")
if mode in ("bad-B","challenge-B"):
    sid=sid.replace("1","2")
    mode="plain-dispute" if mode=="challenge-B" else "omit-bad-proof"
if mode=="edited-B": P("partial").touch(); mode="blocked-B"
if mode=="edited-short": P("partial").touch(); mode="short-dispute"
immediate=mode=="immediate-proof"
if immediate: P("fixed").touch(); mode="proof"
external_proof=mode=="external-proof"
if external_proof: mode="proof"
second_proof=mode=="second-proof"
if second_proof: mode="proof"
if mode=="other-B": sid=sid.replace("1","2"); mode="other-issue"
if mode=="blocked-B": sid=sid.replace("1","2"); mode="ordinary-blocked"
if mode=="usage-edit": P("update").write_text("repair")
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
if mode=="approval-missing":
    cmd=[sys.executable,"-I","-B","../adapter.py","host","external","--dispatch",d]
    result=subprocess.run(cmd,capture_output=True,text=True)
    assert result.returncode==2 and json.loads(result.stdout)["status"]=="blocked"
    mode="blocked"
if mode=="edit-dispute": P("production").write_text("edit"); mode="plain-dispute"
if mode=="cross-fix":
    assert contract["work"]["red_complete"]
    P("changed").write_text("fix")
    mode="proof"
if mode in ("prehost","prehost-repeat"):
    for i in range(3 if mode=="prehost-repeat" else 1):
        if i==1: P("../fail").touch()
        cmd=[sys.executable,"-I","-B",contract["checker"],"run","unit","--dispatch",d]
        ran=subprocess.run(cmd,capture_output=True)
        assert ran.returncode==(1 if i==1 else 0)
        with P("../runs").open("a") as seen: print(json.loads(ran.stdout)["run"],file=seen)
        if i==1: P("../fail").unlink()
    mode="blocked"
if mode=="target-unit": P("target").touch(); mode="local-host"
if mode=="fix-unit": P("fixed").touch(); mode="local-host"
if mode in ("direct-red","direct-mixed","direct-mislabel","direct-format"):
    cmd=[sys.executable,"-I","-B","../adapter.py","host","external","--dispatch",d]
    ret=subprocess.run(cmd,capture_output=True)
    assert ret.returncode==1
    failed=json.loads(ret.stdout)
    with P("../runs").open("a") as seen: print(failed["run"],file=seen)
    P("../failed").write_text(ret.stdout.decode())
    if mode=="direct-mixed":
        cmd=[sys.executable,"-I","-B",contract["checker"],"run","unit","--dispatch",d]
        local=subprocess.run(cmd,capture_output=True)
        assert local.returncode==1
        with P("../runs").open("a") as seen: print(json.loads(local.stdout)["run"],file=seen)
        P("../local").write_text(local.stdout.decode())
    answer=dict(status="blocked",blocked_gate="unit" if mode=="direct-mislabel" else "external",
                reason="test",dispatch=d)
    if mode=="direct-format": answer["extra"]="invalid"
elif mode=="fix-transfer":
    P("fixed").touch()
    answer=dict(status="needs_host_check",blocked_gate="external",reason="permission",dispatch=d)
elif mode=="need-second":
    answer=dict(status="needs_host_check",blocked_gate="second",reason="permission",dispatch=d)
elif mode=="fix-second":
    P("fixed").touch()
    answer=dict(status="needs_host_check",blocked_gate="second",reason="permission",dispatch=d)
elif mode=="ordinary-blocked":
    answer=dict(status="blocked",blocked_gate="unit",reason="permission",dispatch=d)
elif mode=="local-host":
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
    elif mode=="unit-proof": mode="proof"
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
    if immediate:
        cmd=[sys.executable,"-I","-B","../adapter.py","host","external","--dispatch",d]
        runs.append(json.loads(subprocess.check_output(cmd))["run"])
        with P("../runs").open("a") as seen: print(runs[-1],file=seen)
        answer["issues"]["R1"]["check"]="external"
    if external_proof: answer["issues"]["R1"]["check"]="external"
    if second_proof: answer["issues"]["R1"]["check"]="second"
    if mode=="scoped":
        assert set(contract["cases"])=={"SAVE"}
        proof=json.loads(P(contract["proof"]).read_text())
        proof["cases"]={"SAVE":dict(entry="save",effect="write",counterexample="missing",adjacent="read")}
        P(contract["proof"]).write_text(json.dumps(proof))
    if mode=="other-issue": answer["issues"]["R2"]=answer["issues"].pop("R1")
    if mode=="plain-dispute": answer["issues"]["R1"]["outcome"]="disputed"
    if mode=="missing": answer["runs"]=[]
    if not contract["issues"]: answer["issues"]={}
    if mode in ("matrix","diagnose","short","short-dispute","gap","dispute","empty","host-matrix"):
        path=P(contract["proof"])
        proof=json.loads(path.read_text())
        case=dict(entry="save",effect="one write",counterexample="drops id",adjacent="reload")
        proof["cases"]={"SAVE":case,"RETRY":case}
        if mode in ("short","short-dispute"): proof["cases"].pop("RETRY")
        if mode=="gap": proof["cases"]["SAVE"]["gap"]="pending"
        if mode=="empty": case["effect"]=" "
        if mode in ("dispute","short-dispute"): answer["issues"]["R1"]["outcome"]="disputed"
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
        if data.get("run") and args[0] in ("run","host","native-host"):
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

class BatchWorkers(unittest.TestCase):
    """Exercise the installed task-worker, adapter and task-batch with the same fake clients."""
    setUp = Loop.setUp
    cleanup = Loop.cleanup
    call = Loop.call

    def state(self, action, *args, body=None, error=None):
        p = subprocess.run([sys.executable,"-I","-B",self.worker.with_name("task-batch.py"),action,*args],
                           cwd=self.root,env=self.env,input=json.dumps(body),capture_output=True,text=True)
        self.assertEqual(p.returncode,2 if error else 0,(p.stdout,p.stderr))
        if error:
            self.assertEqual(p.stderr.strip(),error)
        else:
            self.current = json.loads(p.stdout)
            return self.current

    def act(self, op, error=None, **fields):
        if op=="verify" and fields.get("evidence")=="host":
            fields["evidence"]=self.proof(["a"])
        return self.state("apply",self.current["story"],self.current["revision"],
                          body=dict(op=op,**fields),error=error)

    def begin(self, checks="unit", client="codex"):
        if not (self.skills/"task-review-loop").exists():
            subprocess.run(["bash",ROOT/"scripts/install-skills.sh","--mode","copy","--target",self.skills,
                            "--skill","task-review-loop"],check=True,capture_output=True)
        shared = runpy.run_path(str(ROOT/"tests/test-batch.py"))
        self.proof = shared["proof"]
        plan = shared["sample"]()
        plan["acceptance"]=getattr(self,"acceptance",plan["acceptance"])
        for b in plan["batches"]:
            b["checks"] = checks.split(",")
        if getattr(self,"mixed",False):
            plan["batches"][1].update(checks=getattr(self,"second_checks",["unit"]),joint=[])
        (self.root/"brief.md").write_text(getattr(self,"markers","")+shared["render"](plan))
        info = self.root.stat()
        self.record=Path(f"/tmp/task-batch-{info.st_dev}-{info.st_ino}.json")
        for path in (self.record,self.record.with_suffix(".active")):
            self.assertFalse(path.exists())
            self.addCleanup(path.unlink,missing_ok=True)
        target=dict(channel="external",client=client,model="sample",effort="medium")
        self.state("start","brief.md")
        override = dict(target,client="gemini")
        if getattr(self,"mixed",False):
            override.update(channel="native",client="fixture")
        if hasattr(self,"routes"):
            native = dict(target,channel="native",client="fixture")
            if self.routes[0]=="n": target=native
            if self.routes[1]=="n": override=native
        self.act("strategy",default=target,overrides={"B":override},replace=[])
        self.act("next")

    def dispatch(self, mode="ok", *extra, client="codex", checks="unit", action="--run",
                 code=0, batch=None, story=None, revision=None, previous=None, send=True):
        (self.base/"mode").write_text(mode)
        args=[client,"--model","sample","--effort","medium","--task","brief.md","--checks",checks,
              "--story",story or self.current["story"],"--batch",batch or self.current["batch"],
              "--revision",revision or self.current["revision"],*extra]
        if previous:
            args.extend(["--resume",previous["session"],"--record",previous["record"]])
        if action:
            args.append(action)
            if send:
                args.append("--allow-send")
        result=self.call(*args,code=code)
        if result.get("record") and action and result.get("revision"):
            self.current["revision"]=result["revision"]
        return result

    def collect(self, row, error=None):
        summary = dict(entry="probe.py",symbol="print",counterexample="missing_count",
                       evidence=["E1"],gaps=[],impact=["C1"]) if row["status"]=="done" else None
        return self.act("collect",dispatch=row["dispatch"],summary=summary,error=error)

    def test_batch_rejects_downgrade(self):
        self.begin()
        (self.base/"mode").write_text("ok")
        for args in ([],["--checks","unit"]):
            with self.subTest(args=args):
                p=subprocess.run([sys.executable,"-I","-B",self.adapter,"codex","--model","sample",
                                  "--effort","medium","--task","brief.md",*args],
                                 cwd=self.root,env=self.env,capture_output=True)
                self.assertEqual(p.returncode,2,p.stdout)

    def test_batch_directions(self):
        self.begin()
        before = self.record.read_bytes()
        preview = self.dispatch(action=None)
        self.assertEqual(preview["batch"],"A")
        self.assertEqual(preview["revision"],self.current["revision"])
        self.assertEqual(preview["channel"],"external")
        self.assertEqual(preview["dependencies"],{})
        self.assertTrue(preview["requires_send"])
        self.dispatch(send=False,code=2)
        self.assertEqual(before,self.record.read_bytes())
        self.assertFalse((self.base/"dispatch").exists())
        first = self.dispatch()
        self.assertEqual(first["dispatch"],self.current["dispatch"])
        self.call("clean",first["dispatch"],code=2)
        self.collect(first)
        self.assertEqual(self.current["phase"],"reported")
        self.act("verify",dispatch=first["dispatch"],evidence="host")
        self.act("next")
        preview = self.dispatch(client="gemini",action=None)
        self.assertIn("A",preview["dependencies"])
        second = self.dispatch("wrong",client="gemini",action="--start")
        result = self.call("wait",second["dispatch"])
        self.assertNotEqual(first["session"],result["session"])
        self.assertEqual(result["status"],"done")
        self.collect(result)
        self.assertEqual(self.current["phase"],"reported")

    def test_batch_wrong_identity(self):
        self.begin("unit,external")
        for fields in (dict(batch="B"),dict(story="f"*32),dict(client="gemini"),
                       dict(revision="0"*64),dict(checks="unit")):
            with self.subTest(fields=fields):
                self.dispatch(code=2,**dict({"checks":"unit,external"},**fields))
        self.assertFalse((self.base/"dispatch").exists())
        row=self.dispatch("model",checks="unit,external",code=1)
        self.assertEqual(row["reason"],"client-identity")
        self.collect(row)
        self.assertEqual(self.current["phase"],"blocked")
        self.act("retry",dispatch=row["dispatch"],error="session")

    def test_batch_host_and_parent(self):
        self.begin("external",client="gemini")
        a=self.dispatch("blocked",client="gemini",checks="external",code=2)
        self.collect(a)
        self.assertEqual(self.current["phase"],"waiting-host")
        rid=self.call("host","external","--dispatch",a["dispatch"])["run"]
        self.call("host","external","--dispatch",a["dispatch"],code=2)
        self.act("retry",dispatch=a["dispatch"])
        self.dispatch("host",client="gemini",checks="external",code=2)
        self.dispatch("host",client="gemini",checks="external",previous=a,code=2)
        b=self.dispatch("host","--host-run",rid,client="gemini",checks="external",previous=a)
        self.assertEqual(b["runs"],[rid])
        self.collect(b)
        self.act("return",dispatch=b["dispatch"],issue="E2")
        self.act("retry",dispatch=b["dispatch"])
        self.dispatch("host","--host-run",rid,client="gemini",checks="external",previous=a,code=2)
        self.dispatch("host",client="gemini",checks="external",previous=a,code=2)
        self.dispatch("approved","--request-gate","integration",client="gemini",checks="external",previous=b)

    def test_batch_failed_host(self):
        self.tool.write_text("raise SystemExit(4)")
        self.begin("external")
        a=self.dispatch("blocked",checks="external",code=2)
        self.collect(a)
        rid=self.call("host","external","--dispatch",a["dispatch"],code=1)["run"]
        self.act("retry",dispatch=a["dispatch"])
        b=self.dispatch("failed-transfer","--host-run",rid,previous=a,checks="external",code=2)
        self.assertEqual(b["status"],"needs_host_check")
        self.assertEqual(b["session"],a["session"])
        self.collect(b)

    def test_batch_busy_cancel(self):
        self.begin()
        st=self.root.stat()
        with Path(f"/tmp/mm-worker-{st.st_dev}-{st.st_ino}.lock").open("rb") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.assertEqual(self.dispatch(code=2)["reason"],"busy")
        a=self.dispatch("wait",action="--start")
        self.call("cancel",a["dispatch"])
        result=self.call("wait",a["dispatch"],code=1)
        self.assertEqual(result["reason"],"cancelled")
        self.collect(result)
        self.assertEqual(self.current["phase"],"blocked")
        self.act("next",error="phase")

    def test_batch_seal(self):
        self.begin()
        row=self.dispatch()
        p=Path(row["record"])
        p.write_bytes(p.read_bytes())
        self.collect(row,error="worker-changed")

    def test_batch_reject_session_reuse(self):
        self.begin()
        first=self.dispatch()
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence="host")
        self.act("next")
        row=self.dispatch(client="gemini",code=1)
        self.assertEqual(row["reason"],"client-identity")


    def test_batch_result_replacement(self):
        self.begin()
        row=self.dispatch()
        p=Path(row["record"])
        p.write_bytes(p.read_bytes())
        self.call("result",row["dispatch"],code=2)
        self.call("wait",row["dispatch"],code=2)

    def test_batch_paused_host_only(self):
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_LOCAL']['unit']={self.item!r}\nraise SystemExit"))
        self.begin()
        a=self.dispatch("local-host","--host-only","unit",code=2)
        self.act("pause",after="A")
        self.collect(a)
        rid=self.call("host","unit","--dispatch",a["dispatch"])["run"]
        self.act("retry",dispatch=a["dispatch"])
        self.dispatch("host","--host-run",rid,previous=a,revision=a["revision"],code=2)
        result=self.dispatch("host","--host-run",rid,previous=a)
        self.collect(result)
        self.act("verify",dispatch=result["dispatch"],evidence="host")
        self.assertEqual(self.current["phase"],"paused")

    def test_batch_stale_before_launch(self):
        self.begin()
        original = (self.root/"brief.md").read_text()
        (self.root/"brief.md").write_text(original)
        self.dispatch(code=2)
        self.assertFalse((self.base/"dispatch").exists())

    def test_batch_transfer_rejects_replaced_parent(self):
        self.begin("external")
        row=self.dispatch("blocked",checks="external",code=2)
        self.collect(row)
        rid=self.call("host","external","--dispatch",row["dispatch"])["run"]
        self.act("retry",dispatch=row["dispatch"])
        p=Path(row["record"])
        p.write_bytes(p.read_bytes())
        self.dispatch("host","--host-run",rid,checks="external",previous=row,code=2)
        self.assertEqual((self.base/"dispatch").read_text(),row["dispatch"])


    def test_f05_scoped_cross(self):
        self.markers = "<!-- task-case SAVE unit TASK_CASE save ok -->\n<!-- task-case RETRY unit TASK_CASE retry ok -->\n"
        self.acceptance = {"a":["SAVE"],"b":["RETRY"],"g":[]}
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CHECK count=1 skip=0')")
        self.begin()
        first=self.dispatch("scoped")
        self.assertEqual(first["review"],"batch")
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence=self.proof())
        self.act("next")
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CASE retry ok\\nTASK_CHECK count=2 skip=0')")
        # A source change after reservation cannot be hidden by the new check.
        self.dispatch("wrong",client="gemini",code=2)

    def test_f05_external_tamper(self):
        self.begin()
        first=self.dispatch()
        self.collect(first)
        Path(first["proof"]).write_text("{}")
        self.act("verify",dispatch=first["dispatch"],evidence=self.proof(["a"]),error="gate-proof")

    def test_f05_mixed_final(self):
        self.mixed_final()

    def mixed_final(self, fault=None):
        self.mixed=True
        self.begin("external")
        first=self.dispatch("approved","--request-gate","integration",checks="external")
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence=self.proof(["a"]))
        self.act("next")
        self.act("native",dispatch=self.current["dispatch"],observed=dict(
            channel="native",client="fixture",model="sample",effort="medium",node="N",
            session="native",clean=True,resumable=True,available=True,authorized=True))
        d=self.current["dispatch"]
        story=self.current["story"]
        unit=self.call("run","unit","--story",story,"--dispatch",d,script=self.check)
        self.act("deliver",batch="B",dispatch=d,summary=dict(entry="probe.py",symbol="print",
                 counterexample="missing",evidence=["E2"],gaps=[],impact=["C1"]))
        self.act("verify",dispatch=d,evidence=self.proof(["b"],runs=[unit["run"]]))
        self.act("final-start")
        final=self.current["dispatch"]
        args=("--story",story,"--dispatch",final)
        if fault=="empty":
            self.call("host","external",*args,"--origin","",code=2)
            return
        self.call("native-host","external",*args,code=2)
        self.call("host","external",*args,"--origin",d,code=2)
        if fault=="absent":
            tool=self.absent_tool()
            denied=self.call("host","external",*args,"--origin",first["dispatch"],code=2)
            self.assertEqual(denied["status"],"blocked")
            self.assertNotIn("run",denied)
            self.install_fixture(tool)
        ext=self.call("host","external",*args,"--origin",first["dispatch"])
        if fault=="lost-claim":
            claim=Path("/tmp/task-check-"+ext["project"]+"-"+final+".host-external")
            held=claim.with_suffix(".held")
            claim.rename(held)
            try:
                self.call("host","external",*args,"--origin",first["dispatch"],code=2)
            finally:
                claim.unlink(missing_ok=True)
                held.rename(claim)
            return
        self.call("host","external",*args,"--origin",first["dispatch"],code=2)
        local=self.call("run","unit",*args,script=self.check)
        self.act("final",dispatch=final,evidence=self.proof(["a","b","g"],
                 runs=[first["runs"][0],local["run"]]),error="gate-proof")
        if fault=="replace":
            prior=Path(first["record"])
            prior.write_bytes(prior.read_bytes())
            self.act("final",dispatch=final,evidence=self.proof(["a","b","g"],runs=[ext["run"],local["run"]]),error="gate-proof")
            return
        self.act("final",dispatch=final,evidence=self.proof(["a","b","g"],runs=[ext["run"],local["run"]]))
        self.assertEqual(self.current["phase"],"review-pending")

    def test_f05_legacy_ready_cannot_bypass(self):
        self.markers="<!-- task-case SAVE unit TASK_CASE save ok -->\n"
        self.acceptance={"a":["SAVE"],"b":[],"g":[]}
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CHECK count=1 skip=0')")
        self.begin()
        evidence=self.call("run","unit",script=self.check)
        with tempfile.NamedTemporaryFile(prefix="task-proof-",dir="/tmp",mode="w") as out:
            json.dump({"cases":self.proof(cases=["SAVE"])["cases"]},out)
            out.flush()
            self.assertEqual(self.call("ready","brief.md",out.name,evidence["run"],code=2)["reason"],"batch-required")
            (self.root/"brief.md").write_text(self.markers)
            unbound=self.call("run","unit",script=self.check)
            self.assertEqual(self.call("ready","brief.md",out.name,unbound["run"],code=2)["reason"],"batch-required")


    def test_c2_01_empty_native(self):
        self.mixed=True
        self.second_checks=["external"]
        self.begin("external")
        first=self.dispatch("approved","--request-gate","integration",checks="external")
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence=self.proof(["a"]))
        self.act("next")
        self.act("native",dispatch=self.current["dispatch"],observed=dict(
            channel="native",client="fixture",model="sample",effort="medium",node="N",
            session="native",clean=True,resumable=True,available=True,authorized=True))
        args=("--story",self.current["story"],"--dispatch",self.current["dispatch"])
        self.call("host","external",*args,"--origin","",code=2)
        self.call("host","external",*args,"--origin",first["dispatch"],code=2)

    def test_c2_01_empty_final(self):
        self.mixed_final("empty")

    def test_c2_01_replaced_origin(self):
        self.mixed_final("replace")

    def test_c2_03_host_source(self):
        self.begin("external")
        row=self.dispatch("blocked",checks="external",code=2)
        (self.root/"new").touch()
        self.collect(row,error="source-changed")

    def test_c2_03_blocked_source(self):
        self.begin()
        row=self.dispatch("ordinary-blocked",code=2)
        (self.root/"new").touch()
        self.collect(row,error="source-changed")

    def test_c2_03_error_source(self):
        self.begin()
        row=self.dispatch("format",code=1)
        (self.root/"new").touch()
        self.collect(row,error="source-changed")

    def test_c2_04_disputed(self):
        self.markers="<!-- task-case SAVE unit TASK_CASE save ok -->\n<!-- task-case RETRY unit TASK_CASE retry ok -->\n"
        self.acceptance={"a":["SAVE","RETRY"],"b":[],"g":[]}
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CASE retry ok\\nTASK_CHECK count=2 skip=0')")
        self.begin()
        row=self.dispatch("dispute","--issues","R1",code=1)
        self.collect(row)
        self.act("retry",dispatch=row["dispatch"],error="unresolved")
        self.assertIn("R1",json.loads(self.record.read_text())["issues"])

    def test_c2_04_manual_dispute(self):
        self.begin()
        row=self.dispatch("dispute","--issues","R1")
        self.collect(row)
        self.act("verify",dispatch=row["dispatch"],evidence=self.proof(["a"]),error="gate-proof")
        self.act("return",dispatch=row["dispatch"],issue="R2")
        self.act("retry",dispatch=row["dispatch"],error="unresolved")
        self.assertIn("R1",json.loads(self.record.read_text())["issues"])

    def test_c2_05_late_cancel(self):
        self.late_cancel()

    def late_cancel(self,swap=False):
        # The fixture blocks only the already-installed copy, after finish()
        # completed its evidence queries and immediately before terminal commit.
        loop=self.worker.with_name("task-loop.py")
        hook = "            finish(row, events, row[\"exit\"])"
        self.assertEqual(loop.read_text().count(hook),1)
        loop.write_text(loop.read_text().replace(hook,hook+"""
            Path('../verified').touch()
            deadline = time.monotonic()+10
            while not Path('../release').exists() and time.monotonic()<deadline:
                time.sleep(.01)
"""))
        self.begin()
        row=self.dispatch(action="--start")
        d=row["dispatch"]
        try:
            deadline=time.monotonic()+10
            while not (self.base/"verified").exists() and time.monotonic()<deadline:
                time.sleep(.01)
            self.assertTrue((self.base/"verified").exists())
            if swap:
                lock=Path(row["record"]+".lock")
                old=lock.with_suffix(".held")
                lock.rename(old)
                try:
                    lock.touch(mode=0o600)
                    with self.subTest(signal="cancel"):
                        self.call("cancel",d,code=2)
                    self.assertEqual(lock.read_bytes(),b"")
                finally:
                    (self.base/"release").touch()
                    with old.open("rb") as original:
                        fcntl.flock(original,fcntl.LOCK_EX)
                    saved=json.loads(Path(row["record"]).read_text())
                    lock.unlink()
                    old.rename(lock)
                    self.assertEqual(saved["status"],"error")
                    self.assertNotIn("review",saved)
                return
            self.assertEqual(self.call("cancel",d)["status"],"cancelling")
        finally:
            (self.base/"release").touch()
        cancelled=self.call("wait",d,code=1)
        self.assertEqual(cancelled["reason"],"cancelled")
        self.assertNotIn("review",cancelled)
        self.collect(cancelled)
        self.assertEqual(self.current["phase"],"blocked")
        self.call("cancel",d,code=2)

    def test_c2_06_clean_cross(self):
        self.begin()
        first=self.dispatch()
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence=self.proof(["a"]))
        self.call("clean",first["runs"][0],script=self.check,code=2)
        self.call("result",first["dispatch"])

    def test_c2_07_capability(self):
        self.begin("external")
        original=self.adapter.read_text()
        for changed in ("w['HOST_GATES'].clear()",
                        "w['HOST_COMMANDS']['integration']='wrong'",
                        "w['HOST_GATES']['integration']['gate']='bad'"):
            self.adapter.write_text(original.replace("raise SystemExit",changed+"\nraise SystemExit"))
            with self.subTest(changed=changed):
                self.dispatch("blocked",checks="external",action=None,code=2)
                self.dispatch("blocked",checks="external",code=2)
                self.assertFalse((self.base/"dispatch").exists())
        self.adapter.write_text(original.replace("raise SystemExit","w['HOST_COMMANDS'].clear()\nraise SystemExit"))
        preview=self.dispatch("blocked",checks="external",action=None)
        self.assertEqual(preview.get("external"),["external"])
        self.assertEqual(preview.get("host_only"),[])

    def test_c2_07_local_preview(self):
        self.begin()
        self.dispatch("local-host","--host-only","unit",action=None,code=2)
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_LOCAL']['unit']={self.item!r}\nraise SystemExit"))
        self.assertEqual(self.dispatch("local-host","--host-only","unit",action=None).get("host_only"),["unit"])

    def test_c2_08_all_host_results(self):
        self.all_host_results()

    def all_host_results(self,fault=None):
        cfg=json.loads(self.cfg.read_text())
        cfg["checks"]["second"]=dict(kind="external",gate="build")
        self.cfg.write_text(json.dumps(cfg))
        failed=dict(self.item,gate="build",argv=["python3","-I","-B","fail.py"])
        (self.root/"fail.py").write_text("raise SystemExit(4)")
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_GATES']['build']={failed!r}\nraise SystemExit"))
        both="external,second"
        self.begin(both)
        a=self.dispatch("blocked",checks=both,code=2)
        self.collect(a)
        x=self.call("host","external","--dispatch",a["dispatch"])["run"]
        y=self.call("host","second","--dispatch",a["dispatch"],code=1)["run"]
        if fault:
            path=Path(a["record"]+".host-second")
            if fault in ("resume","swap"):
                self.act("retry",dispatch=a["dispatch"])
            saved=path.with_suffix(".held")
            path.rename(saved)
            try:
                if fault=="replay":
                    self.call("host","second","--dispatch",a["dispatch"],code=2)
                elif fault=="retry":
                    self.act("retry",dispatch=a["dispatch"],error="host-result")
                elif fault=="swap":
                    path.touch(mode=0o600)
                    path.write_bytes(saved.read_bytes())
                    self.dispatch("blocked","--host-run",x,"--host-run",y,previous=a,checks=both,action=None,code=2)
                else:
                    self.dispatch("blocked","--host-run",x,previous=a,checks=both,action=None,code=2)
            finally:
                path.unlink(missing_ok=True)
                saved.rename(path)
            return
        self.act("retry",dispatch=a["dispatch"])
        self.dispatch("blocked","--host-run",x,previous=a,checks=both,action=None,code=2)
        self.dispatch("blocked","--host-run",x,"--host-run",x,previous=a,checks=both,action=None,code=2)
        b=self.dispatch("blocked","--host-run",x,"--host-run",y,previous=a,checks=both,code=2)
        data=json.loads(Path(b["record"]).read_text())
        self.assertEqual([r["status"] for r in data["host_result"]],["passed","failed"])


    def test_c2_08_busy_not_issued(self):
        cfg=json.loads(self.cfg.read_text())
        cfg["checks"]["second"]=dict(kind="external",gate="build")
        self.cfg.write_text(json.dumps(cfg))
        checks="external,second"
        self.begin(checks)
        row=self.dispatch("blocked",checks=checks,code=2)
        self.collect(row)
        receipt=self.call("host","external","--dispatch",row["dispatch"])
        lock=os.open(self.root,os.O_RDONLY)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX)
            busy=self.call("host","second","--dispatch",row["dispatch"],code=2)
            self.assertEqual(busy["reason"],"busy")
        finally:
            os.close(lock)
        self.act("retry",dispatch=row["dispatch"])
        self.assertEqual(self.dispatch("blocked","--host-run",receipt["run"],previous=row,
                                       checks=checks,action=None)["status"],"preview")


    def test_c2r3_05_swap_cancel(self):
        self.late_cancel(swap=True)

    def test_c2r3_05_drop_before_collect(self):
        self.begin()
        row=self.dispatch()
        lock=Path(row["record"]+".lock")
        held=lock.with_suffix(".held")
        lock.rename(held)
        try:
            self.collect(row,error="worker-changed")
        finally:
            held.rename(lock)

    def test_c2r3_07_external_kind(self):
        self.markers="<!-- task-case SAVE external TASK_CASE save ok -->\n"
        self.acceptance={"a":["SAVE"],"b":[],"g":[]}
        self.begin("external")
        original=self.adapter.read_text()
        self.adapter.write_text(original.replace("raise SystemExit",
            "w['HOST_GATES']['integration']['kind']='check'\nraise SystemExit"))
        for action in (None,"--run"):
            with self.subTest(action=action):
                self.dispatch("blocked",checks="external",action=action,code=2)
                self.assertFalse((self.base/"dispatch").exists())
        self.adapter.write_text(original)
        self.assertEqual(self.dispatch("blocked",checks="external",action=None)["external"],["external"])

    def test_c2r3_07_plain_check(self):
        self.begin("external")
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            "w['HOST_GATES']['integration']['kind']='check'\nraise SystemExit"))
        self.assertEqual(self.dispatch("blocked",checks="external",action=None)["external"],["external"])

    def test_c2r3_08_missing_replay(self):
        self.all_host_results("replay")

    def test_c2r3_08_missing_resume(self):
        self.all_host_results("resume")

    def test_c2r3_08_swapped_resume(self):
        self.all_host_results("swap")

    def test_c2r3_08_missing_retry(self):
        self.all_host_results("retry")

    def test_c2r3_08_index_integrity(self):
        self.begin("external")
        first=self.dispatch("blocked",checks="external",code=2)
        self.collect(first)
        d=first["dispatch"]
        path=Path(first["record"]+".issued")
        held=path.with_suffix(".held")
        path.rename(held)
        try:
            self.call("host","external","--dispatch",d,code=2)
            path.touch(mode=0o600)
            path.write_bytes(held.read_bytes())
            self.call("host","external","--dispatch",d,code=2)
            self.act("retry",dispatch=d,error="host-result")
        finally:
            path.unlink(missing_ok=True)
            held.rename(path)
        self.assertEqual(self.call("host","external","--dispatch",d)["status"],"passed")

    def test_c2r3_08_final_replay(self):
        self.mixed_final("lost-claim")


    def requested_host(self, *, fail=False, unrelated=False, local=False):
        if fail:
            self.tool.write_text("raise SystemExit(4)")
        gate = "unit" if local else "external"
        checks = gate
        extra = []
        if local:
            self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
                f"w['HOST_LOCAL']['unit']={self.item!r}\nraise SystemExit"))
            extra = ["--host-only",gate]
        if unrelated:
            cfg=json.loads(self.cfg.read_text())
            cfg["checks"]["second"]=dict(kind="external",gate="build")
            self.cfg.write_text(json.dumps(cfg))
            checks += ",second"
        self.begin(checks)
        first = self.dispatch("local-host" if local else "blocked",*extra,checks=checks,code=2)
        self.collect(first)
        d = first["dispatch"]
        self.assertEqual(first["blocked_gate"],gate)
        self.assertEqual(self.current["phase"],"waiting-host")
        transfers = []
        if unrelated:
            y=self.call("host","second","--dispatch",d)
            transfers=["--host-run",y["run"]]
        before = self.record.read_bytes()
        token = self.current.copy()
        lock=os.open(self.root,os.O_RDONLY)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.assertEqual(self.call("host",gate,"--dispatch",d,code=2)["reason"],"busy")
        finally:
            os.close(lock)
        self.assertFalse(Path(first["record"]+".host-"+gate).exists())
        self.act("retry",dispatch=d,error="host-result")
        self.assertEqual(self.record.read_bytes(),before)
        self.assertEqual(self.state("show",token["story"],token["revision"]),token)
        receipt=self.call("host",gate,"--dispatch",d,code=1 if fail else 0)
        self.act("retry",dispatch=d)
        self.assertNotEqual(d,self.current["dispatch"])
        result=self.dispatch("failed-transfer" if fail else "host","--host-run",receipt["run"],
                             *transfers,previous=first,checks=checks,code=2 if fail else 0)
        self.assertEqual(result["session"],first["session"])
        self.assertEqual(result["status"],"needs_host_check" if fail else "done")
        self.collect(result)
        self.assertEqual(self.current["phase"],"waiting-host" if fail else "reported")

    def test_c2r4_10_busy_success(self):
        self.requested_host()

    def test_c2r4_10_busy_failure(self):
        self.requested_host(fail=True)

    def test_c2r4_10_only_other(self):
        self.requested_host(unrelated=True)

    def test_c2r4_10_local(self):
        self.requested_host(local=True)

    def test_c2r4_10_missing_evidence(self):
        self.begin("external")
        row=self.dispatch("blocked",checks="external",code=2)
        self.collect(row)
        d=row["dispatch"]
        receipt=self.call("host","external","--dispatch",d)
        log=Path(receipt["log"])
        held=log.with_name(log.name+".held")
        log.rename(held)
        try:
            self.act("retry",dispatch=d,error="host-result")
            self.assertEqual(self.current["phase"],"waiting-host")
        finally:
            held.rename(log)
        self.act("retry",dispatch=d)

    def test_c2r4_10_ordinary(self):
        self.begin()
        row=self.dispatch("ordinary-blocked",code=2)
        self.collect(row)
        self.act("retry",dispatch=row["dispatch"])
        result=self.dispatch(previous=row)
        self.assertEqual(result["status"],"done")
        self.assertEqual(result["session"],row["session"])


    def absent_tool(self,local=False):
        name="fixture-no-tool-996"
        if local:
            item=dict(self.item,argv=[name])
            config=json.loads(self.cfg.read_text())
            config["checks"]["unit"]=item
            self.cfg.write_text(json.dumps(config))
            extra=f"w['HOST_LOCAL']['unit']={item!r}"
        else:
            extra=f"w['HOST_GATES']['integration']['argv']=[{name!r}]"
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",extra+"\nraise SystemExit"))
        return self.base/name

    def install_fixture(self,path,exit_code=0):
        path.write_text("#!/bin/sh\necho 'TASK_CHECK count=1 skip=0'\nexit "+str(exit_code)+"\n")
        path.chmod(0o700)

    def missing_then_recover(self, local=False, legacy=False):
        tool=self.absent_tool(local)
        key="unit" if local else "external"
        extra=["--host-only","unit"] if local else []
        if legacy:
            first=Loop.invoke(self,"blocked",checks=key,code=2,issues="")
        else:
            self.begin(key)
            first=self.dispatch("local-host" if local else "blocked",*extra,checks=key,code=2)
            self.collect(first)
        d=first["dispatch"]
        marker=Path(first["record"]+".host-"+key)
        index=Path(first["record"]+".issued")
        before=index.read_bytes() if not legacy else None
        with self.subTest(state="missing"):
            result=self.call("host",key,"--dispatch",d,code=2)
            self.assertEqual(result["status"],"blocked")
            self.assertNotIn("run",result)
        if not legacy:
            with self.subTest(state="preserved"):
                self.act("retry",dispatch=d,error="host-result")
                self.assertEqual(self.current["phase"],"waiting-host")
                self.assertEqual(index.read_bytes(),before)
        self.assertFalse(marker.exists())
        self.install_fixture(tool)
        receipt=self.call("host",key,"--dispatch",d)
        self.call("host",key,"--dispatch",d,code=2)
        if legacy:
            result=Loop.invoke(self,"host","--host-run",receipt["run"],"--resume",SID,
                               "--record",first["record"],checks=key,issues="")
        else:
            self.act("retry",dispatch=d)
            result=self.dispatch("host","--host-run",receipt["run"],previous=first,checks=key)
        self.assertEqual(result["status"],"done")
        self.assertEqual(result["session"],first["session"])

    def test_c2r5_11_external(self):
        self.missing_then_recover()

    def test_c2r5_11_host_only(self):
        self.missing_then_recover(local=True)

    def test_c2r5_11_legacy(self):
        self.missing_then_recover(legacy=True)

    def test_c2r5_11_native(self):
        self.mixed=True
        self.second_checks=["external"]
        self.begin("external")
        first=self.dispatch("approved","--request-gate","integration",checks="external")
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence=self.proof(["a"]))
        self.act("next")
        self.act("native",dispatch=self.current["dispatch"],observed=dict(
            channel="native",client="fixture",model="sample",effort="medium",node="N",
            session="native",clean=True,resumable=True,available=True,authorized=True))
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
                                "w['NATIVE_HOST'].add('external')\nraise SystemExit"))
        tool=self.absent_tool()
        args=("native-host","external","--story",self.current["story"],"--dispatch",self.current["dispatch"])
        self.assertEqual(self.call(*args,code=2)["status"],"blocked")
        self.install_fixture(tool)
        run=self.call(*args)
        self.runs.add(run["run"])
        self.assertEqual(run["status"],"passed")

    def test_c2r5_11_final(self):
        self.mixed_final("absent")

    def test_c2r5_11_failed_127(self):
        tool=self.absent_tool()
        self.install_fixture(tool,127)
        self.begin("external")
        first=self.dispatch("blocked",checks="external",code=2)
        self.collect(first)
        d=first["dispatch"]
        receipt=self.call("host","external","--dispatch",d,code=1)
        self.assertEqual((receipt["reason"],receipt["exit"]),("command",127))
        self.call("host","external","--dispatch",d,code=2)
        self.act("retry",dispatch=d)
        result=self.dispatch("blocked","--host-run",receipt["run"],previous=first,checks="external",code=2)
        transferred=json.loads(Path(result["record"]).read_text())["host_result"]
        self.assertEqual([(r["status"],r["exit"]) for r in transferred],[("failed",127)])

    def test_c2r5_11_clock(self):
        self.adapter.write_text("import time\nnow=time.time_ns\nif __import__('sys').argv[1]=='codex': time.time_ns=lambda: now()+10**13\n"+self.adapter.read_text())
        self.begin("external")
        first=self.dispatch("blocked",checks="external",code=2)
        self.collect(first)
        with self.subTest(state="before-dispatch"):
            self.call("host","external","--dispatch",first["dispatch"],code=2)
        self.act("retry",dispatch=first["dispatch"],error="host-result")

    def test_c2r5_11_kind_drift(self):
        self.markers="<!-- task-case SAVE external TASK_CASE save ok -->\n"
        self.acceptance={"a":["SAVE"],"b":[],"g":[]}
        self.begin("external")
        row=self.dispatch("blocked",checks="external",code=2)
        self.collect(row)
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            "w['HOST_GATES']['integration']['kind']='check'\nraise SystemExit"))
        self.call("host","external","--dispatch",row["dispatch"],code=2)
        self.assertFalse(Path(row["record"]+".host-external").exists())


    def test_c2r5_11_live_approval_missing(self):
        tool=self.absent_tool()
        self.begin("external")
        first=self.dispatch("approval-missing","--request-gate","integration",checks="external",code=2)
        self.assertEqual(first["status"],"needs_host_check")
        self.assertFalse(Path(first["record"]+".host-external").exists())
        self.collect(first)
        self.install_fixture(tool)
        rid=self.call("host","external","--dispatch",first["dispatch"])["run"]
        self.act("retry",dispatch=first["dispatch"])
        second=self.dispatch("host","--host-run",rid,previous=first,checks="external")
        self.assertIsNone(second["request_gate"])
        self.assertEqual(second["session"],first["session"])

    def test_c2r5_11_host_environment_drift(self):
        tool=self.absent_tool()
        self.install_fixture(tool,4)
        self.begin("external")
        first=self.dispatch("blocked",checks="external",code=2)
        self.collect(first)
        d=first["dispatch"]
        tool.chmod(0o600)
        denied=self.call("host","external","--dispatch",d,code=2)
        self.assertEqual(denied["status"],"blocked")
        tool.chmod(0o700)
        self.call("host","external","--dispatch",d,code=1)
        self.install_fixture(tool)
        self.act("retry",dispatch=d,error="host-result")
        self.call("host","external","--dispatch",d,code=2)

    def test_c2r5_11_gate_input(self):
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            "w['HOST_GATES']['integration']['reuse_inputs']=['required.txt']\nraise SystemExit"))
        self.begin("external")
        first=self.dispatch("blocked",checks="external",code=2)
        self.collect(first)
        denied=self.call("host","external","--dispatch",first["dispatch"],code=2)
        self.assertEqual(denied["status"],"blocked")
        self.assertFalse(Path(first["record"]+".host-external").exists())


    def test_f06_dispute(self):
        self.begin()
        row=self.dispatch("dispute","--issues","R1")
        self.collect(row)
        self.act("return",dispatch=row["dispatch"],issue="R1")
        self.act("adjudicate",issue="R1",text="case disputed",decision="dismiss",basis="host proof")
        self.act("retry",dispatch=row["dispatch"])
        self.dispatch(previous=row,action=None,code=2)
        result=self.dispatch("ok","--issues","R1",previous=row)
        self.collect(result)
        self.act("verify",dispatch=result["dispatch"],evidence=self.proof(["a"]))
        state=json.loads(self.record.read_text())
        self.assertEqual(state["rulings"]["R1"]["basis"],"host proof")
        self.assertEqual(self.current["batch"],"B")

    def test_f06_dispute_repair(self):
        self.begin()
        row=self.dispatch("dispute","--issues","R1")
        self.collect(row)
        self.act("return",dispatch=row["dispatch"],issue="R1")
        self.act("adjudicate",issue="R1",text="issue",decision="repair",basis="confirmed")
        self.act("retry",dispatch=row["dispatch"])
        result=self.dispatch("ok","--issues","R1",previous=row)
        self.collect(result)
        self.act("verify",dispatch=result["dispatch"],evidence=self.proof(["a"]),error="gate-proof")

    def test_f06_cross_red(self):
        self.begin()
        row=self.dispatch()
        self.collect(row)
        self.act("verify",dispatch=row["dispatch"],evidence="host")
        finding=dict(id="R1",root="R1",text="logic failure",owner="A",first="A",severity="must",
                     affected=[],cause="missed",evidence="host",logic=True)
        self.act("register",finding=finding,basis="confirmed")
        self.act("repair",batch="A",issue="R1")
        self.dispatch(previous=row,action=None,code=2)
        blocked=self.dispatch("ordinary-blocked","--issues","R1",previous=row,code=2)
        self.collect(blocked)
        d=blocked["dispatch"]
        self.act("red",dispatch=d,issue="R1",case="test_example",command="unit",
                 assertion="expected one",exit=1,evidence="red",untouched=True)
        self.act("retry",dispatch=d)
        result=self.dispatch("cross-fix","--issues","R1",previous=blocked)
        self.collect(result)
        d=result["dispatch"]
        self.act("green",dispatch=d,issue="R1",case="test_example",command="unit",exit=0,
                 evidence="green",regression="suite")
        self.act("verify",dispatch=d,evidence="host")
        self.assertEqual(self.current["batch"],"B")
        self.assertEqual(result["session"],row["session"])


    def usage_args(self, *dispatches):
        args=["usage","--story",self.current["story"],"--revision",self.current["revision"]]
        for d in dispatches:
            args.extend(["--dispatch",d])
        return args

    def exported(self,*events):
        with tempfile.NamedTemporaryFile(prefix="task-usage-",suffix=".jsonl",dir="/tmp",mode="w",
                                         delete=False) as out:
            path=Path(out.name)
            self.addCleanup(path.unlink,missing_ok=True)
            for event in events:
                print(json.dumps(event),file=out)
        return ["--metrics",str(path)]

    def native_turn(self, key, resume=False):
        d=self.current["dispatch"]
        self.act("native",dispatch=d,observed=dict(channel="native",client="fixture",model="sample",
                 effort="medium",node="node-"+key,session="session-"+key,clean=not resume,
                 resumable=True,available=True,authorized=True))
        return d

    def complete_native(self, key):
        d=self.current["dispatch"]
        run=self.call("run","unit","--story",self.current["story"],"--dispatch",d,script=self.check)
        self.act("deliver",batch=key,dispatch=d,summary=dict(entry="probe.py",symbol="print",
                 counterexample="missing",evidence=["E2"],gaps=[],impact=["C1"]))
        self.act("verify",dispatch=d,evidence=self.proof(["a"] if key=="A" else ["a","b"],runs=[run["run"]]))

    def usage_pair(self):
        self.routes="ne"
        self.begin()
        d=self.native_turn("A")
        self.complete_native("A")
        self.act("next")
        (self.base/"usage").write_text(json.dumps(dict(mode="delta",source="external2",id="cross2")))
        row=self.dispatch("usage-sample","--usage-delta",client="gemini")
        self.collect(row)
        self.act("verify",dispatch=row["dispatch"],evidence=self.proof(["a","b"]))
        event=dict(story=self.current["story"],event="token_usage_record",id="native1",role="implementer",
                   mode="delta",source="part-one",channel="native",batch="A",dispatch=d,stage="implementation",
                   round=1,input_tokens=5,output_tokens=3,cached_input_tokens=2,reasoning_output_tokens=1,
                   start_ms=100,end_ms=115,elapsed_ms=15,wait_ms=5,handoff_ms=3,gates=1,gate_ms=2)
        return d,row,event

    def test_f07_mixed_usage(self):
        d,row,event=self.usage_pair()
        args=self.usage_args(d,row["dispatch"])
        common=dict(event,role="coordinator",batch=None,dispatch=None,id="coord",source="common",
                    stage="coordination",input_tokens=4,output_tokens=1,start_ms=105,end_ms=120)
        result=self.call(*args,*self.exported(event,event,common))
        self.assertEqual(result["story"],self.current["story"])
        self.assertEqual(result["selected"]["tokens"],29)
        self.assertEqual(result["selected"]["cached_input_tokens"],8)
        self.assertEqual(result["selected"]["reasoning_output_tokens"],4)
        self.assertIsNone(result["selected"]["calls"])
        self.assertEqual(result["coverage"]["unselected"],0)
        self.assertNotIn("wall_ms",result)
        self.assertEqual(len(result["groups"]),3)
        self.assertEqual({(g["channel"],g["batch"]) for g in result["groups"]},
                         {("native","A"),("external","B"),("native",None)})
        self.assertEqual(next(g for g in result["groups"] if g["batch"]=="A")["handoff_ms"],3)
        self.assertNotIn("part-one",json.dumps(result))

    def test_f07_duplicates_and_unknowns(self):
        d,row,event=self.usage_pair()
        args=self.usage_args(d,row["dispatch"])
        for bad in (dict(event,source="external2"), dict(event,id="cross2"),
                    dict(event,story="a"*32), dict(event,batch="B"),
                    dict(event,dispatch=row["dispatch"],batch="B",channel="external"),
                    dict(event,round=2), dict(event,stage="repair")):
            with self.subTest(bad=bad):
                self.call(*args,*self.exported(bad),code=2)
        self.call(*args,*self.exported(event,dict(event,id="other")),code=2)
        self.call(*args,*self.exported(event,dict(event,source="other")),code=2)
        for unknown in (dict(event,mode="cumulative"),dict(event,input_tokens=None),
                        {k:v for k,v in event.items() if k!="mode"}):
            result=self.call(*args,*self.exported(unknown))
            self.assertIsNone(result["selected"]["tokens"])
        self.call(*self.usage_args(),code=2)
        self.call(*self.usage_args("0"*32),code=2)
        self.assertIsNone(self.call(*self.usage_args(d))["selected"]["tokens"])
        record=Path(row["record"])
        held=record.with_suffix(".held")
        record.rename(held)
        try:
            partial=self.call(*self.usage_args(d),*self.exported(event))
            self.assertEqual(partial["selected"]["tokens"],8)
            self.assertEqual(partial["coverage"]["unselected"],1)
            self.call(*args,code=2)
        finally:
            held.rename(record)

    def test_f07_legacy_rejects_batch(self):
        self.begin()
        row=self.dispatch()
        self.call("usage",row["dispatch"],code=2)
        self.assertIsNone(json.loads(Path(row["record"]).read_text())["usage"])
        self.collect(row)
        self.call(*self.usage_args(row["dispatch"]),code=2)

    def test_f07_unknown_client(self):
        self.begin()
        row=self.dispatch("ok","--usage-delta")
        self.collect(row)
        self.assertIsNone(self.call(*self.usage_args(row["dispatch"]))["selected"]["tokens"])

    def test_f07_duplicate_clients(self):
        self.begin()
        (self.base/"usage").write_text(json.dumps(dict(mode="delta",source="same")))
        first=self.dispatch("usage-sample","--usage-delta")
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence="host")
        self.act("next")
        second=self.dispatch("usage-next","--usage-delta",client="gemini")
        self.collect(second)
        self.call(*self.usage_args(first["dispatch"],second["dispatch"]),code=2)

    def journey(self,routes):
        subprocess.run(["bash",ROOT/"scripts/install-skills.sh","--mode","copy","--target",self.skills,
                        "--skill","task-review-loop"],check=True,capture_output=True)
        self.routes=routes
        self.begin()
        self.act("pause",after="A")
        records={}
        turns=[]
        for i,key in enumerate(("A","B","A","B")):
            if i==1:
                self.assertEqual(self.current["phase"],"paused")
                self.act("next",error="phase")
                self.act("continue")
                self.act("next")
            elif i==2:
                finding=dict(id="R1",root="R1",text="integration",owner="A",first="A",severity="must",
                             affected=["B"],cause="missed",evidence="host",logic=False)
                self.act("register",finding=finding,basis="confirmed")
                self.act("repair",batch="A",issue="R1")
            elif i==3:
                self.assertEqual(self.current["queue"],{"B":"retest"})
                self.act("retest",batch="B")
            turns.append(self.current["dispatch"])
            if routes[i%2]=="n":
                self.native_turn(key,resume=i>=2)
                if i==2:
                    (self.root/"update").write_text("repair")
                self.complete_native(key)
            else:
                previous=records.get(key)
                (self.base/"usage").write_text(json.dumps(dict(mode="delta",source="event-"+str(i))))
                mode="usage-next" if key=="B" else "usage-edit" if i==2 else "usage-sample"
                extra=["--issues","R1"] if i==2 else []
                result=self.dispatch(mode,"--usage-delta",*extra,client="codex" if key=="A" else "gemini",
                                     previous=previous)
                if previous:
                    self.assertEqual(result["session"],previous["session"])
                records[key]=result
                self.collect(result)
                self.act("verify",dispatch=result["dispatch"],
                         evidence=self.proof(["a"] if key=="A" else ["a","b"]))
        self.act("final-start")
        d=self.current["dispatch"]
        run=self.call("run","unit","--story",self.current["story"],"--dispatch",d,script=self.check)
        self.act("final",dispatch=d,evidence=self.proof(["a","b","g"],runs=[run["run"]]))
        self.act("review-start",reviewer=dict(node="judge",session="r1",readonly=True,effort="high",clean=True))
        review=self.current["reviewing"]["id"]
        self.act("review-finish",review=review,confirmed={"R1":"fix verified"},findings=[],
                 six={key:"inspected" for key in ("wiring","resources","boundaries","tests","evidence","readonly")})
        self.act("accept",confirmed=True,reference="user-acceptance")
        event=dict(story=self.current["story"],event="token_usage_record",id="review1",role="reviewer",
                   mode="delta",source="formal1",channel="native",batch=None,dispatch=review,
                   stage="formal",round=1,input_tokens=1,output_tokens=2)
        metrics=self.call(*self.usage_args(*turns),*self.exported(event))
        self.assertEqual({g["stage"] for g in metrics["groups"]},{"implementation","repair","retest","formal"})
        self.assertEqual(metrics["defects"]["coordinator"]["missed"],1)
        self.assertEqual(metrics["coverage"]["dispatches"],4)
        self.act("clean")
        self.assertFalse(self.record.exists())
        self.assertFalse(self.record.with_suffix(".active").exists())
        ledger=self.base/"runs"
        if ledger.exists():
            self.runs.update(ledger.read_text().splitlines())
            ledger.unlink()
        for rid in list(self.runs):
            receipt=self.call("result",rid,script=self.check,code=0 if rid==run["run"] else
                              (1 if self._stale(rid) else 0))
            self.call("clean",rid,script=self.check)
            self.runs.remove(rid)
            self.assertFalse(Path(receipt["log"]).exists())
        for turn in reversed(turns):
            if Path("/tmp/task-worker-"+turn).exists():
                self.call("clean",turn)
                self.dispatches.discard(turn)
                self.assertFalse(list(Path("/tmp").glob("task-worker-"+turn+"*")))

    def _stale(self,rid):
        p=subprocess.run([sys.executable,"-I","-B",self.check,"result",rid],cwd=self.root,
                         env=self.env,capture_output=True)
        return json.loads(p.stdout)["status"]=="stale"

    def test_f07_native_story(self):
        self.journey("nn")

    def test_f07_cross_story(self):
        self.journey("ee")

    def test_f07_mixed_story(self):
        self.journey("en")


    def test_f07_more_host_origin(self):
        self.begin("external")
        first=self.dispatch("blocked","--usage-delta",checks="external",code=2)
        self.collect(first)
        rid=self.call("host","external","--dispatch",first["dispatch"])["run"]
        self.act("retry",dispatch=first["dispatch"])
        child=self.dispatch("host","--usage-delta","--host-run",rid,previous=first,checks="external")
        self.collect(child)
        result=self.call(*self.usage_args(first["dispatch"],child["dispatch"]))
        by_stage={g["stage"]:g for g in result["groups"]}
        self.assertEqual(by_stage["implementation"]["gates"],1)
        self.assertEqual(by_stage["host-return"]["gates"],0)
        self.assertEqual(result["selected"]["gates"],1)

    def test_f07_more_unselected_defect(self):
        self.routes="nn"
        self.begin()
        first=self.native_turn("A")
        self.complete_native("A")
        finding=dict(id="R1",root="R1",text="integration",owner="A",first="A",severity="must",
                     affected=[],cause="missed",evidence="host",logic=False)
        self.act("register",finding=finding,basis="confirmed")
        self.act("repair",batch="A",issue="R1")
        second=self.native_turn("A",resume=True)
        self.complete_native("A")
        self.assertEqual(self.call(*self.usage_args(first))["defects"],{})
        self.assertEqual(self.call(*self.usage_args(second))["defects"],{"coordinator":{"missed":1}})

    def test_f07_more_pre_review(self):
        self.begin()
        first=self.dispatch("ok","--usage-delta")
        self.collect(first)
        self.act("return",dispatch=first["dispatch"],issue="E1")
        self.act("retry",dispatch=first["dispatch"])
        preview=self.dispatch(previous=first,action=None)
        self.assertFalse(preview["usage_authorized"])
        second=self.dispatch("ok","--usage-delta",previous=first)
        self.collect(second)
        report=self.call(*self.usage_args(first["dispatch"],second["dispatch"]))
        self.assertEqual([(g["stage"],g["round"]) for g in report["groups"]],
                         [("implementation",1),("pre-review",2)])
        self.assertIsNone(report["selected"]["tokens"])

    def test_f07_more_cross_id(self):
        self.begin()
        (self.base/"usage").write_text(json.dumps(dict(mode="delta",source="origin-A",id="same")))
        first=self.dispatch("usage-sample","--usage-delta")
        self.collect(first)
        self.act("verify",dispatch=first["dispatch"],evidence="host")
        self.act("next")
        (self.base/"usage").write_text(json.dumps(dict(mode="delta",source="origin-B",id="same")))
        second=self.dispatch("usage-next","--usage-delta",client="gemini")
        self.collect(second)
        self.call(*self.usage_args(first["dispatch"],second["dispatch"]),code=2)


    def test_f07_public_only(self):
        self.begin()
        row=self.dispatch()
        self.collect(row)
        data=dict(event="token_usage_record",story=self.current["story"],source="design-one",id="D1",
                  batch=None,dispatch=None,stage="design",role="designer",channel="native",round=1,
                  input_tokens=3,output_tokens=4,mode="delta")
        private=Path(row["record"])
        held=private.with_suffix(".held")
        private.rename(held)
        try:
            result=self.call(*self.usage_args(),*self.exported(data))
            self.assertEqual(result["selected"]["tokens"],7)
            self.assertEqual(result["coverage"]["unselected"],1)
            self.assertEqual(result["coverage"]["dispatches"],0)
            self.call(*self.usage_args(),*self.exported(dict(data,role="implementer")),code=2)
        finally:
            held.rename(private)


    def c3_issue(self,logic=True):
        return dict(id="R1",root="R1",text="upstream",owner="A",first="A",severity="must",
                    affected=[],cause="missed",evidence="host",logic=logic)

    def c3_first(self):
        self.begin()
        row=self.dispatch()
        self.collect(row)
        self.act("verify",dispatch=row["dispatch"],evidence="host")
        return row

    def test_c3_02_disputed(self):
        a=self.c3_first()
        self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        result=self.dispatch("plain-dispute","--issues","R1",previous=a)
        self.collect(result)
        self.assertEqual(self.current["phase"],"blocked")
        self.act("retry",dispatch=result["dispatch"],error="unresolved")
        self.act("adjudicate",issue="R1",text="existing unit",basis="replay",decision="dismiss")
        self.act("retry",dispatch=result["dispatch"])
        child=self.dispatch("ok","--issues","R1",previous=result)
        self.collect(child)
        self.act("verify",dispatch=child["dispatch"],evidence="host")
        self.assertEqual(self.current["batch"],"B")

    def test_c3_03_initial_transfer(self):
        a=self.c3_first()
        self.act("next")
        b=self.dispatch("blocked-B",client="gemini",code=2)
        self.collect(b)
        self.act("escalate",dispatch=b["dispatch"],finding=self.c3_issue(False),basis="dependency")
        self.act("repair",batch="A",issue="R1")
        fixed=self.dispatch("ok","--issues","R1",previous=a)
        self.collect(fixed)
        self.act("verify",dispatch=fixed["dispatch"],evidence="host")
        self.act("next")
        self.dispatch("wrong",client="gemini",action=None,code=2)
        child=self.dispatch("wrong",client="gemini",previous=b)
        self.assertEqual(child["session"],b["session"])
        self.assertEqual(json.loads(Path(child["record"]).read_text())["parent"],b["dispatch"])
        self.collect(child)
        self.act("verify",dispatch=child["dispatch"],evidence=self.proof(["a","b"]))

    def multi_red(self,both):
        cfg=json.loads(self.cfg.read_text())
        cfg["checks"]["second"]=dict(kind="external",gate="build")
        self.cfg.write_text(json.dumps(cfg))
        for gate in (["integration","build"] if both else ["build"]):
            failed=dict(self.item,gate=gate,argv=["python3","-I","-B",gate+".py"])
            (self.root/(gate+".py")).write_text("from pathlib import Path\nif Path('fixed').exists():\n"
                " print('TASK_CHECK count=1 skip=0')\nelse:\n"
                f" print('target {gate}')\n raise SystemExit(4)")
            self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
                f"w['HOST_GATES'][{gate!r}]={failed!r}\nraise SystemExit"))
        a=self.c3_first()
        self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        result=self.dispatch("blocked","--issues","R1",previous=a,checks="unit,external,second",code=2)
        self.collect(result)
        d=result["dispatch"]
        runs={}
        for k in (["second","external"] if both else ["external","second"]):
            runs[k]=self.call("host",k,"--dispatch",d,code=1 if both or k=="second" else 0)["run"]
        event=dict(dispatch=d,issue="R1",case="test_example",command="second",
                   assertion="target build",exit=4,untouched=True)
        for bad in ("0"*16,runs["external"]):
            self.act("red",**event,evidence=bad,error="red")
        self.act("red",**dict(event,assertion="unrelated"),evidence=runs["second"],error="red")
        self.act("red",**event,evidence=runs["second"])
        self.act("retry",dispatch=d)
        return result,runs

    def test_c3_04_secondary(self):
        self.multi_red(False)

    def test_c3_04_same_exit(self):
        self.multi_red(True)

    def mixed_usage(self,mode,total):
        self.begin("unit,external")
        first=self.dispatch(mode,"--usage-delta",checks="unit,external",code=2)
        self.collect(first)
        rid=self.call("host","external","--dispatch",first["dispatch"])["run"]
        self.act("retry",dispatch=first["dispatch"])
        child=self.dispatch("ok","--usage-delta","--host-run",rid,previous=first,checks="unit,external")
        self.collect(child)
        result=self.call(*self.usage_args(first["dispatch"],child["dispatch"]))
        by_stage={g["stage"]:g for g in result["groups"]}
        self.assertEqual(by_stage["implementation"]["gates"],total)
        self.assertEqual(by_stage["host-return"]["gates"],1)
        self.assertEqual(result["selected"]["gates"],total+1)

    def test_c3_06_mixed(self):
        self.mixed_usage("prehost",2)

    def test_c3_06_multiple_failed(self):
        self.tool.write_text("from pathlib import Path\nprint('TASK_CHECK count=2 skip=0')\n"
                             "if Path('../fail').exists(): raise SystemExit(4)")
        self.mixed_usage("prehost-repeat",4)

    def test_c3_07_baseline_v2(self):
        # Layout captured using 5bafb67 task-loop + ordinary-blocked.
        # Substitute only this fixture's repo/dispatch metadata and sidecar inodes.
        first=Loop.invoke(self,"ordinary-blocked",issues="",code=2)
        path=Path(first["record"])
        actual=json.loads(path.read_text())
        legacy=dict(version=2,round=1,request=dict(client="codex",model="sample",effort="medium",task="brief.md"),
                    checks=["unit"],issue_ids=[],session=SID,cases={},host_only=[],review_round=None,
                    status="blocked",reason="permission",request_gate=None,exit=0,verification="client",
                    observed=["effort","model"],changed=False,blocked_gate="unit",
                    usage=dict(input_tokens=10,cached_input_tokens=4,output_tokens=6,reasoning_output_tokens=2),
                    elapsed_ms=2842)
        for key in ("dispatch","record","root","project","task_version","manifest","baseline","started_ns",
                    "proof_inode","runs_inode","source"):
            legacy[key]=actual[key]
        path.write_text(json.dumps(legacy))
        self.assertNotIn("lock_identity",legacy)
        d=legacy["dispatch"]
        self.assertEqual(self.call("status",d)["status"],"blocked")
        child=Loop.invoke(self,"ok","--resume",SID,"--record",str(path),issues="")
        self.assertEqual(child["session"],SID)
        self.assertEqual(self.call("usage",d,child["dispatch"])["tokens"],32)
        self.call("clean",child["dispatch"])
        self.call("clean",d)
        for suffix in ("",".proof",".runs",".lock"):
            self.assertFalse(Path(str(path)+suffix).exists())

    def test_c3_more_auto_objection(self):
        self.markers="<!-- task-case SAVE unit TASK_CASE save ok -->\n<!-- task-case RETRY unit TASK_CASE retry ok -->\n"
        self.acceptance={"a":["SAVE","RETRY"],"b":[],"g":[]}
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CASE retry ok\\nTASK_CHECK count=2 skip=0')")
        self.begin()
        a=self.dispatch("matrix")
        self.collect(a)
        self.act("verify",dispatch=a["dispatch"],evidence=self.proof())
        self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        error=self.dispatch("dispute","--issues","R1",previous=a,code=1)
        self.collect(error)
        self.assertEqual(self.current["phase"],"blocked")
        self.act("adjudicate",issue="R1",text="existing unit",basis="replay",decision="dismiss")
        self.assertEqual(json.loads(self.record.read_text())["rulings"]["R1"]["objection"],"unit test")
        self.act("retry",dispatch=error["dispatch"])
        child=self.dispatch("matrix","--issues","R1",previous=error)
        self.collect(child)
        self.act("verify",dispatch=child["dispatch"],evidence=self.proof())

    def test_c3_more_lost_gate_count(self):
        self.begin("unit,external")
        row=self.dispatch("prehost","--usage-delta",checks="unit,external",code=2)
        self.collect(row)
        self.call("host","external","--dispatch",row["dispatch"])
        index=Path(row["record"]+".issued")
        ledger=json.loads(index.read_text())
        self.assertEqual(len(ledger.pop("local")),1)
        index.write_text(json.dumps(ledger))
        self.assertIsNone(self.call(*self.usage_args(row["dispatch"]))["selected"]["gates"])

    def test_c3_more_early_edit(self):
        a=self.c3_first()
        self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        result=self.dispatch("edit-dispute","--issues","R1",previous=a)
        self.collect(result,error="ruling")
        self.assertEqual(json.loads(self.record.read_text())["phase"],"running")

    def r3_objection(self,mode):
        self.markers="<!-- task-case SAVE unit TASK_CASE save ok -->\n<!-- task-case RETRY unit TASK_CASE retry ok -->\n"
        self.acceptance={"a":["SAVE","RETRY"],"b":[],"g":[]}
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CASE retry ok\\nTASK_CHECK count=2 skip=0')")
        self.begin()
        a=self.dispatch("matrix")
        self.collect(a)
        self.act("verify",dispatch=a["dispatch"],evidence=self.proof())
        self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        return self.dispatch(mode,"--issues","R1",previous=a,code=1)

    def test_c3r_08_invalid_dispute(self):
        bad=self.r3_objection("short-dispute")
        self.assertEqual(bad["reason"],"case-proof")
        self.assertNotIn("proof_digest",json.loads(Path(bad["record"]).read_text()))
        self.collect(bad)
        self.assertEqual(self.current["phase"],"blocked")
        self.act("adjudicate",issue="R1",text="d",decision="dismiss",basis="replay",error="ruling")
        self.act("retry",dispatch=bad["dispatch"])
        self.dispatch(previous=bad,action=None,code=2)
        self.dispatch("dispute","--issues","R1",action=None,code=2)
        objection=self.dispatch("dispute","--issues","R1",previous=bad,code=1)
        self.collect(objection)
        self.act("retry",dispatch=objection["dispatch"],error="unresolved")
        self.act("adjudicate",issue="R1",text="d",decision="dismiss",basis="replay")
        self.act("retry",dispatch=objection["dispatch"])
        latest=self.dispatch("matrix","--issues","R1",previous=objection)
        self.collect(latest)
        self.act("verify",dispatch=latest["dispatch"],evidence=self.proof())

    def test_c3r_08_sealed_tamper(self):
        error=self.r3_objection("dispute")
        self.assertEqual(error["reason"],"disputed")
        Path(error["record"]+".proof").write_text("{}")
        self.collect(error,error="gate-proof")

    def test_c3r_08_post_collect(self):
        error=self.r3_objection("dispute")
        self.collect(error)
        Path(error["record"]+".proof").write_text("{}")
        self.act("adjudicate",issue="R1",text="d",decision="dismiss",basis="replay",error="gate-proof")

    def test_c3r_08_edit_format(self):
        bad=self.r3_objection("edited-short")
        self.assertEqual(bad["reason"],"case-proof")
        self.collect(bad,error="ruling")

    def test_c3r_09_cross_retry(self):
        self.c3_first()
        self.act("next")
        first=self.dispatch("edited-B",client="gemini",code=2)
        self.collect(first)
        self.act("retry",dispatch=first["dispatch"])
        b=self.dispatch("blocked-B",client="gemini",previous=first,code=2)
        self.collect(b)
        self.act("escalate",dispatch=b["dispatch"],finding=self.c3_issue(False),basis="dependency",error="phase")
        self.act("retry",dispatch=b["dispatch"])
        self.assertEqual(self.dispatch("wrong",client="gemini",previous=b)["session"],b["session"])

    def red_blocked(self):
        previous,runs=self.multi_red(False)
        b=self.dispatch("ordinary-blocked","--issues","R1","--host-run",runs["external"],
                        "--host-run",runs["second"],checks="unit,external,second",previous=previous,code=2)
        self.collect(b)
        self.act("retry",dispatch=b["dispatch"])
        return b

    def test_c3r_10_preview_omission(self):
        b=self.red_blocked()
        self.dispatch("cross-fix","--issues","R1",previous=b,action=None,code=2)
        self.dispatch("cross-fix","--issues","R1",previous=b,code=2)
        self.assertFalse((self.root/"changed").exists())
        preview=self.dispatch("ok","--issues","R1",previous=b,action=None,checks="unit,second")
        self.assertIn("second",preview["required"]["checks"])

    def green_transfer(self,wrong=False):
        b=self.red_blocked()
        host=self.dispatch("fix-second","--issues","R1",previous=b,checks="unit,second",code=2)
        self.collect(host)
        passed=self.call("host","second","--dispatch",host["dispatch"])
        self.act("retry",dispatch=host["dispatch"])
        child=self.dispatch("proof" if wrong else "second-proof","--issues","R1","--host-run",passed["run"],
                            previous=host,checks="unit,second")
        self.collect(child)
        return host,passed,child

    def green_event(self,child,rid):
        return dict(dispatch=child["dispatch"],issue="R1",case="test_example",command="second",
                    exit=0,evidence=rid,regression="suite")

    def test_c3r_10_wrong_gate(self):
        _,passed,child=self.green_transfer(True)
        self.act("green",**self.green_event(child,passed["run"]),error="green")
        self.act("verify",dispatch=child["dispatch"],evidence="host",error="missing-green")

    def test_c3r_10_wrong_run(self):
        _,passed,child=self.green_transfer()
        self.act("green",**self.green_event(child,"0"*16),error="green")
        self.act("green",**self.green_event(child,(self.base/"old").read_text()),error="green")
        self.act("green",**self.green_event(child,passed["run"]))
        self.act("verify",dispatch=child["dispatch"],evidence="host")

    def test_c3r_10_parent_tamper(self):
        host,passed,child=self.green_transfer()
        self.act("green",**self.green_event(child,passed["run"]))
        path=Path(host["record"]+".host-second")
        old=path.read_bytes()
        path.write_bytes(old)
        self.act("verify",dispatch=child["dispatch"],evidence="host",error="gate-proof")

    def test_c3r_10_current_gate(self):
        failed=dict(self.item,gate="integration",argv=["python3","-I","-B","integration.py"])
        (self.root/"integration.py").write_text("from pathlib import Path\nif Path('fixed').exists():\n"
            " print('TASK_CHECK count=1 skip=0')\nelse:\n print('target integration')\n raise SystemExit(4)")
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_GATES']['integration']={failed!r}\nraise SystemExit"))
        a=self.c3_first()
        self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        checks="unit,external"
        report=self.dispatch("blocked","--issues","R1",previous=a,checks=checks,code=2)
        self.collect(report)
        d=report["dispatch"]
        red=self.call("host","external","--dispatch",d,code=1)["run"]
        self.act("red",dispatch=d,issue="R1",case="test_example",command="external",assertion="target integration",
                 exit=4,evidence=red,untouched=True)
        self.act("retry",dispatch=d)
        blocked=self.dispatch("ordinary-blocked","--issues","R1","--host-run",red,checks=checks,previous=report,code=2)
        self.collect(blocked)
        self.act("retry",dispatch=blocked["dispatch"])
        child=self.dispatch("immediate-proof","--issues","R1","--request-gate","integration",checks=checks,previous=blocked)
        self.collect(child)
        run=json.loads(Path(child["record"]+".issued").read_text())["hosts"]["external"][0]
        event=dict(self.green_event(child,run),command="external")
        self.act("green",**dict(event,evidence=red),error="green")
        self.act("green",**event)
        self.act("verify",dispatch=child["dispatch"],evidence="host")

    def host_only_repair(self):
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_LOCAL']['unit']={self.item!r}\nraise SystemExit"))
        self.tool.write_text("from pathlib import Path\n"
            "if Path('target').exists() and not Path('fixed').exists():\n"
            " print('expected value')\n raise SystemExit(4)\nprint('TASK_CHECK count=1 skip=0')")
        a=self.c3_first()
        self.act("register",finding=dict(self.c3_issue(),tests=["target"]),basis="confirmed")
        self.act("repair",batch="A",issue="R1")
        more=["--issues","R1","--host-only","unit"]
        waiting=self.dispatch("target-unit",*more,previous=a,code=2)
        self.collect(waiting)
        d=waiting["dispatch"]
        red=self.call("host","unit","--dispatch",d,code=1)["run"]
        self.act("red",dispatch=d,issue="R1",case="test_example",command="unit",assertion="expected value",
                 exit=4,evidence=red,untouched=True)
        self.act("retry",dispatch=d)
        self.dispatch("proof","--issues","R1","--host-run",red,previous=waiting,action=None,code=2)
        waiting=self.dispatch("fix-unit",*more,"--host-run",red,previous=waiting,code=2)
        self.collect(waiting)
        d=waiting["dispatch"]
        green=self.call("host","unit","--dispatch",d)["run"]
        self.act("retry",dispatch=d)
        child=self.dispatch("unit-proof",*more,"--host-run",green,previous=waiting)
        self.collect(child)
        self.act("green",**dict(self.green_event(child,green),command="unit"))
        self.act("verify",dispatch=child["dispatch"],evidence="host")

        return child

    def test_c3r_more_host_only(self):
        self.host_only_repair()

    def test_c3r_more_unsealed_initial(self):
        self.begin()
        first=self.dispatch("omit-bad-proof","--issues","R1",code=1)
        self.collect(first)
        self.act("retry",dispatch=first["dispatch"])
        self.dispatch(previous=first,action=None,code=2)
        blocked=self.dispatch("ordinary-blocked","--issues","R1",previous=first,code=2)
        self.collect(blocked)
        self.act("retry",dispatch=blocked["dispatch"])
        self.dispatch(previous=blocked,action=None,code=2)
        corrected=self.dispatch("ok","--issues","R1",previous=blocked)
        self.collect(corrected)
        self.act("verify",dispatch=corrected["dispatch"],evidence="host")

    def suspended_issues(self,valid):
        a=self.c3_first()
        self.act("next")
        b=self.dispatch("challenge-B" if valid else "bad-B","--issues","R1",client="gemini",code=0 if valid else 1)
        self.collect(b)
        if valid:
            self.act("return",dispatch=b["dispatch"],issue="more")
            self.act("adjudicate",issue="R1",text="existing path",decision="dismiss",basis="proof")
        self.act("escalate",dispatch=b["dispatch"],finding=dict(self.c3_issue(False),id="R2",root="R2"),basis="caller")
        self.act("repair",batch="A",issue="R2")
        fixed=self.dispatch("other-issue","--issues","R2",previous=a)
        self.collect(fixed)
        self.act("verify",dispatch=fixed["dispatch"],evidence="host")
        self.act("next")
        self.dispatch("wrong",client="gemini",previous=b,action=None,code=2)
        child=self.dispatch("wrong","--issues","R1",client="gemini",previous=b)
        self.collect(child)
        self.act("verify",dispatch=child["dispatch"],evidence=self.proof(["a","b"]))

    def test_c3r_suspend_correction(self):
        self.suspended_issues(False)

    def test_c3r_suspend_ruling(self):
        self.suspended_issues(True)

    def direct_failure(self,mode="direct-red",timeout=False,signal_exit=False):
        failed=dict(self.item,gate="integration",argv=["python3","-I","-B","integration.py"],
                    timeout=1 if timeout else 10)
        (self.root/"integration.py").write_text("from pathlib import Path\nif Path('fixed').exists():\n"
            " print('TASK_CHECK count=1 skip=0')\nelse:\n print('target integration',flush=True)\n"
            +(" import time; time.sleep(10)" if timeout else
              " import signal; signal.raise_signal(signal.SIGTERM)" if signal_exit else " raise SystemExit(4)"))
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_GATES']['integration']={failed!r}\nraise SystemExit"))
        if mode=="direct-mixed":
            self.tool.write_text("from pathlib import Path\nif Path('../failed').exists():\n"
                                 " print('target unit')\n raise SystemExit(3)\nprint('TASK_CHECK count=1 skip=0')")
            subprocess.run(["bash",ROOT/"scripts/install-skills.sh","--mode","copy","--target",self.skills,
                            "--skill","task-review-loop"],check=True,capture_output=True)
        a=self.c3_first()
        if mode=="direct-mixed":
            self.act("next")
            b=self.dispatch("wrong",client="gemini")
            self.collect(b)
            self.act("verify",dispatch=b["dispatch"],evidence=self.proof(["a","b"]))
            self.act("final-start")
            d=self.current["dispatch"]
            run=self.call("run","unit","--story",self.current["story"],"--dispatch",d,script=self.check)
            self.act("final",dispatch=d,evidence=self.proof(["a","b","g"],runs=[run["run"]]))
            self.act("review-start",reviewer=dict(node="judge",session="r1",readonly=True,effort="high",clean=True))
            self.act("review-finish",review=self.current["reviewing"]["id"],confirmed={},
                     findings=[self.c3_issue(),dict(self.c3_issue(),id="R2",root="R2",text="local")],
                     six={key:"inspected" for key in ("wiring","resources","boundaries","tests","evidence","readonly")})
            for key in ("R1","R2"):
                self.act("rule",issue=key,decision="repair",basis="review")
        else:
            self.act("register",finding=self.c3_issue(),basis="review")
        self.act("repair",batch="A",issue="R1")
        ids="R1,R2" if mode=="direct-mixed" else "R1"
        report=self.dispatch(mode,"--issues",ids,"--request-gate","integration",previous=a,
                             checks="unit,external",code=1 if mode=="direct-format" else 2)
        self.collect(report)
        self.assertEqual(self.current["phase"],"blocked")
        failed=json.loads((self.base/"failed").read_text())
        d=report["dispatch"]
        event=dict(dispatch=d,issue="R1",case="test_example",command="external",assertion="target integration",
                   exit=failed["exit"],evidence=failed["run"],untouched=True)
        return report,failed,event

    def test_c3r4_direct_to_direct(self):
        first,failed,event=self.direct_failure()
        self.act("red",**event)
        self.act("retry",dispatch=first["dispatch"])
        self.dispatch("cross-fix","--issues","R1",previous=first,action=None,code=2)
        self.dispatch("cross-fix","--issues","R1",previous=first,code=2)
        child=self.dispatch("immediate-proof","--issues","R1","--request-gate","integration",
                            checks="unit,external",previous=first)
        self.collect(child)
        run=json.loads(Path(child["record"]+".issued").read_text())["hosts"]["external"][0]
        green=dict(self.green_event(child,run),command="external")
        self.act("green",**dict(green,evidence=failed["run"]),error="green")
        self.act("green",**green)
        self.act("verify",dispatch=child["dispatch"],evidence="host")

    def test_c3r4_direct_to_transfer(self):
        first,failed,event=self.direct_failure("direct-mislabel")
        self.act("red",**event)
        self.act("retry",dispatch=first["dispatch"])
        host=self.dispatch("fix-transfer","--issues","R1",checks="unit,external",previous=first,code=2)
        self.collect(host)
        run=self.call("host","external","--dispatch",host["dispatch"])["run"]
        self.act("retry",dispatch=host["dispatch"])
        child=self.dispatch("external-proof","--issues","R1","--host-run",run,previous=host,checks="unit,external")
        self.collect(child)
        green=dict(self.green_event(child,run),command="external")
        self.act("green",**dict(green,evidence="text"),error="green")
        self.act("green",**green)
        self.act("verify",dispatch=child["dispatch"],evidence="host")

    def bad_direct(self,**change):
        _,_,event=self.direct_failure()
        self.act("red",**dict(event,**change),error="red")
        self.act("red",**event)

    def test_c3r4_wrong_run(self):
        self.bad_direct(evidence="0"*16)

    def test_c3r4_wrong_exit(self):
        self.bad_direct(exit=5)

    def test_c3r4_wrong_key(self):
        self.bad_direct(command="unit")

    def test_c3r4_local_text(self):
        self.bad_direct(command="unit",evidence="note")

    def test_c3r4_manual_text(self):
        self.bad_direct(command="manual",evidence="note")

    def test_c3r4_wrong_assertion(self):
        self.bad_direct(assertion="not in log")

    def test_c3r4_direct_missing(self):
        _,failed,event=self.direct_failure()
        log=Path(failed["log"])
        held=Path(str(log)+".held")
        log.rename(held)
        try:
            self.act("red",**event,error="host-result")
        finally:
            held.rename(log)
        self.act("red",**event)

    def test_c3r4_signal(self):
        _,failed,event=self.direct_failure(signal_exit=True)
        self.assertLess(failed["exit"],0)
        self.act("red",**event,error="red")

    def test_c3r4_direct_timeout(self):
        _,failed,event=self.direct_failure(timeout=True)
        self.assertTrue(failed["timeout"])
        self.act("red",**event,error="red")

    def test_c3r4_direct_bad_format(self):
        first,_,event=self.direct_failure("direct-format")
        self.act("red",**dict(event,evidence="not a run"),error="red")
        self.act("red",**event)
        self.act("retry",dispatch=first["dispatch"])
        self.assertIn("external",self.current["required"]["checks"])

    def test_c3r4_direct_before_retry(self):
        first,_,event=self.direct_failure()
        self.act("retry",dispatch=first["dispatch"])
        second=self.dispatch("ordinary-blocked","--issues","R1",previous=first,code=2)
        self.collect(second)
        event["dispatch"]=second["dispatch"]
        self.act("red",**dict(event,command="unit",evidence="text"),error="red")
        self.act("red",**event,error="red")
        self.act("retry",dispatch=second["dispatch"])
        fresh=self.dispatch("direct-red","--issues","R1","--request-gate","integration",previous=second,
                            checks="unit,external",code=2)
        self.collect(fresh)
        event["dispatch"]=fresh["dispatch"]
        self.act("red",**event,error="red")
        event["evidence"]=json.loads((self.base/"failed").read_text())["run"]
        self.act("red",**event)

    def test_c3r4_direct_mixed(self):
        _,failed,event=self.direct_failure("direct-mixed")
        local=json.loads((self.base/"local").read_text())
        self.act("red",**event)
        other=dict(event,issue="R2",command="unit",exit=3,assertion="target unit",evidence=local["run"])
        self.act("red",**dict(other,evidence=failed["run"]),error="red")
        self.act("red",**dict(other,evidence="free text"),error="red")
        self.act("red",**other)
        claims=json.loads(self.record.read_text())["findings"]
        self.assertTrue(claims["R1"]["red"]["host"])
        self.assertFalse(claims["R2"]["red"].get("host"))

    def regression_delivery(self):
        _,passed,child=self.green_transfer()
        self.act("green",**self.green_event(child,passed["run"]))
        self.act("verify",dispatch=child["dispatch"],evidence="host")
        self.act("next")
        b=self.dispatch("wrong",client="gemini")
        self.collect(b)
        self.act("verify",dispatch=b["dispatch"],evidence=self.proof(["a","b"]))
        return child,b

    def final_regression(self,origin,previous=None):
        d=self.current["dispatch"]
        story=self.current["story"]
        args=["--story",story,"--dispatch",d]
        unit=self.call("run","unit",*args,script=self.check)
        self.act("final",dispatch=d,evidence=self.proof(["a","b","g"],runs=[unit["run"]]),error="gate-proof")
        if previous:
            self.act("final",dispatch=d,evidence=self.proof(["a","b","g"],runs=[unit["run"],previous]),error="gate-proof")
        self.call("host","second",*args,"--origin","a"*32,code=2)
        host=self.call("host","second",*args,"--origin",origin)
        self.act("final",dispatch=d,evidence=self.proof(["a","b","g"],runs=[unit["run"],host["run"]]))
        return host["run"]

    def test_r1_01_final(self):
        a,b=self.regression_delivery()
        self.act("final-start")
        first=self.final_regression(a["dispatch"])
        self.act("final-retry")
        self.assertEqual(self.current["required"]["checks"],["second","unit"])
        self.assertNotEqual(self.final_regression(a["dispatch"],first),first)

    def test_r1_01_retest(self):
        a,b=self.regression_delivery()
        finding=dict(self.c3_issue(False),owner="B",first="B",id="R2",root="R2",affected=["A"])
        self.act("register",finding=finding,basis="retest provider")
        self.act("repair",batch="B",issue="R2")
        done=self.dispatch("other-B","--issues","R2",client="gemini",previous=b)
        self.collect(done)
        self.act("verify",dispatch=done["dispatch"],evidence=self.proof(["a","b"]))
        self.act("retest",batch="A")
        self.dispatch(previous=a,action=None,code=2)
        wait=self.dispatch("need-second",previous=a,checks="unit,second",code=2)
        self.collect(wait)
        run=self.call("host","second","--dispatch",wait["dispatch"])["run"]
        self.act("retry",dispatch=wait["dispatch"])
        ok=self.dispatch("ok","--host-run",run,previous=wait,checks="unit,second")
        self.collect(ok)
        self.act("verify",dispatch=ok["dispatch"],evidence="host")
        self.act("final-start")
        self.call("host","second","--story",self.current["story"],"--dispatch",self.current["dispatch"],
                  "--origin",a["dispatch"],code=2)
        self.final_regression(ok["dispatch"])

    def test_r1_01_host_only_final(self):
        a=self.host_only_repair()
        self.act("next")
        b=self.dispatch("wrong",client="gemini")
        self.collect(b)
        self.act("verify",dispatch=b["dispatch"],evidence=self.proof(["a","b"]))
        self.act("final-start")
        args=["--story",self.current["story"],"--dispatch",self.current["dispatch"]]
        self.call("run","unit",*args,script=self.check,code=2)
        host=self.call("host","unit",*args,"--origin",a["dispatch"])
        self.act("final",dispatch=self.current["dispatch"],evidence=self.proof(["a","b","g"],runs=[host["run"]]))

    def parent_child(self):
        self.mixed=True
        self.begin("external")
        parent=self.dispatch("blocked",checks="external",code=2)
        self.collect(parent)
        receipt=self.call("host","external","--dispatch",parent["dispatch"])
        self.act("retry",dispatch=parent["dispatch"])
        child=self.dispatch("host","--host-run",receipt["run"],previous=parent,checks="external")
        self.collect(child)
        return parent,child

    def broken_transfer(self,suffix):
        parent,child=self.parent_child()
        path=Path(parent["record"]+suffix)
        held=path.with_suffix(".held")
        if suffix==".issued":
            path.rename(held)
        else:
            path.write_bytes(path.read_bytes())
        try:
            for action in ("result","wait"):
                with self.subTest(action=action):
                    self.call(action,child["dispatch"],code=2)
            self.act("verify",dispatch=child["dispatch"],evidence="host",error="gate-proof")
        finally:
            if held.exists(): held.rename(path)

    def test_r1_02_replaced_claim(self):
        self.broken_transfer(".host-external")

    def test_r1_02_missing_index(self):
        self.broken_transfer(".issued")

    def test_r1_02_changed_parent(self):
        self.broken_transfer("")

    def test_r1_02_final_origin(self):
        parent,child=self.parent_child()
        self.act("verify",dispatch=child["dispatch"],evidence="host")
        self.act("next")
        self.native_turn("B")
        (self.root/"extra").touch()
        d=self.current["dispatch"]
        run=self.call("run","unit","--story",self.current["story"],"--dispatch",d,script=self.check)
        self.act("deliver",batch="B",dispatch=d,summary=dict(entry="probe.py",symbol="print",
                 counterexample="missing",evidence=["E2"],gaps=[],impact=["C1"]))
        self.act("verify",dispatch=d,evidence=self.proof(["b"],runs=[run["run"]]))
        self.act("final-start")
        d=self.current["dispatch"]
        args=["--story",self.current["story"],"--dispatch",d]
        host=self.call("host","external",*args,"--origin",child["dispatch"])
        unit=self.call("run","unit",*args,script=self.check)
        path=Path(parent["record"]+".host-external")
        path.write_bytes(path.read_bytes())
        self.act("final",dispatch=d,evidence=self.proof(["a","b","g"],runs=[host["run"],unit["run"]]),
                 error="gate-proof")

    def test_r1_03_bom_dispatch(self):
        shared=runpy.run_path(str(ROOT/"tests/test-batch.py"))
        path=self.root/"brief.md"
        path.write_text("\ufeff"+shared["render"](shared["sample"]()).split("\n",1)[1])
        for extra in ([],["--checks","unit"]):
            with self.subTest(extra=extra):
                p=subprocess.run([sys.executable,"-I","-B",self.adapter,"codex","--task","brief.md",
                                  "--model","sample","--effort","medium",*extra],cwd=self.root,env=self.env,
                                 text=True,capture_output=True)
                self.assertEqual(p.returncode,2,p.stdout)
        path.write_text("\ufeff# legacy")
        self.assertEqual(self.call("codex","--task","brief.md","--model","sample","--effort","medium")["status"],"preview")

    def test_r1_03_bom_ready(self):
        shared=runpy.run_path(str(ROOT/"tests/test-batch.py"))
        plan=shared["sample"]()
        plan["acceptance"]["a"]=["SAVE"]
        plan["batches"][0]["checks"]=["unit"]
        (self.root/"brief.md").write_text("\ufeff"+shared["render"](plan).split("\n",1)[1]+
                                          "<!-- task-case SAVE unit TASK_CASE save ok -->\n")
        self.tool.write_text("print('TASK_CASE save ok\\nTASK_CHECK count=1 skip=0')")
        gate=self.call("run","unit",script=self.check)
        with tempfile.NamedTemporaryFile(prefix="task-proof-",dir="/tmp",mode="w") as out:
            json.dump({"cases":shared["proof"](cases=["SAVE"])["cases"]},out)
            out.flush()
            self.assertEqual(self.call("ready","brief.md",out.name,gate["run"],code=2)["reason"],"batch-required")

    def switch_policy(self):
        changed=dict(self.item,kind="check",gate="build")
        self.adapter.write_text(self.adapter.read_text().replace("raise SystemExit",
            f"w['HOST_GATES']['build']={changed!r}\nraise SystemExit"))

    def test_r1_01_extra_policy(self):
        a,_=self.regression_delivery()
        self.act("final-start")
        d=self.current["dispatch"]
        args=["--story",self.current["story"],"--dispatch",d,"--origin",a["dispatch"]]
        saved=self.adapter.read_text()
        self.switch_policy()
        self.call("host","second",*args,code=2)
        self.adapter.write_text(saved)
        self.assertEqual(self.call("host","second",*args)["status"],"passed")

    def test_r1_01_extra_preview(self):
        a,_=self.regression_delivery()
        self.act("register",finding=dict(self.c3_issue(False),id="R3",root="R3"),basis="review")
        self.act("repair",batch="A",issue="R3")
        self.switch_policy()
        self.dispatch("ok","--issues","R3",checks="unit,second",previous=a,action=None,code=2)

    def test_r1_02_extra_index(self):
        parent,child=self.parent_child()
        path=Path(parent["record"]+".issued")
        path.write_bytes(path.read_bytes())
        self.call("result",child["dispatch"],code=2)
        self.act("verify",dispatch=child["dispatch"],evidence="host",error="gate-proof")

if __name__=="__main__":
    unittest.main()
