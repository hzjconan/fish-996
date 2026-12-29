"""Opt-in task-worker protocol. Loaded with runpy from the installed worker."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import signal
import subprocess
import sys
import tempfile
import time

CHECKER = Path(__file__).resolve().parents[2]/"task-check/scripts/task-check.py"
ACTIONS = {"status", "result", "wait", "clean", "cancel", "host", "rebuild", "usage", "ready", "native-host"}
ERRORS = (OSError, TypeError, ValueError, KeyError, AttributeError, IndexError,
          RecursionError, RuntimeError, subprocess.SubprocessError)


class Invalid(ValueError):
    pass


def ensure(value, reason="invalid-request"):
    if not value:
        raise Invalid(reason)


def file(d, suffix=""):
    ensure(re.fullmatch("[a-f0-9]{32}", d))
    return Path(f"/tmp/task-worker-{d}{suffix}")


def read(d):
    with C["private"](file(d)) as stream:
        data = json.loads(stream.read(65537), object_pairs_hook=C["distinct"])
        ensure(stream.tell() <= 65536 and data["dispatch"] == d and data["version"] == 2
               and data["project"] == C["PROJECT"] and data["root"] == str(W["ROOT"]))
        return data


def store(data):
    target = file(data["dispatch"])
    with tempfile.NamedTemporaryFile("w", dir="/tmp", delete=False) as stream:
        try:
            json.dump(data, stream)
            stream.flush()
            ensure(stream.tell() <= 65536)
            os.replace(stream.name, target)
        finally:
            Path(stream.name).unlink(missing_ok=True)


def task_digest(task):
    path = W["ROOT"]/task
    ensure(re.fullmatch(W["TASK"], task) and path.resolve() == path and path.is_file(), "task-changed")
    info = path.stat()
    return [hashlib.sha256(path.read_bytes()).hexdigest(), info.st_ino, info.st_ctime_ns]


def current(row):
    ensure(task_digest(row["request"]["task"]) == row["task_version"], "task-changed")
    ensure(hashlib.sha256(C["config_bytes"]()).hexdigest() == row["manifest"], "config-changed")


def compact(row, *, verified=False):
    keys = ("dispatch", "session", "record", "status", "reason", "exit", "blocked_gate", "review","review_round",
            "verification", "observed", "request_gate", "version", "runs", "issues", "changed", "proof", "candidates", "stage", "rebuildable")
    # Even a contended poll can read an older, completed dispatch. Only expose
    # readiness on the call that actually validated the proof and all runs.
    return {k: row[k] for k in keys if k in row and (k != "review" or verified)}


def rc(row):
    return {"done":0, "needs_host_check":2, "blocked":2, "error":1, "running":0}[row["status"]]


def host_gate(key, gate):
    """Bind both directions of each registered command; host-only gates need no CLI."""
    fixed = W["HOST_GATES"][gate]
    ensure(fixed["gate"] == gate and fixed["kind"] in ("test","check"))
    suffix = " host "+key+" --dispatch"
    for name, command in W["HOST_COMMANDS"].items():
        ensure((name == gate) == command.endswith(suffix))
    return fixed


def local_gate(key, item):
    fixed = W["HOST_LOCAL"].get(key)
    ensure(item["kind"] in ("test", "check") and fixed == item, "host-policy")
    return fixed


def evidence(rid, row, *, transferred=False):
    try:
        item, code = C["query"]("result", rid)
        ensure(item.get("dispatch") == row["dispatch"] and item["started_ns"] >= row["started_ns"],
               "wrong-dispatch")
        ensure(item["status"] != "stale", "stale")
        ensure(item["status"] in ("failed", "passed"), "invalid-evidence")
        if item.get("host"):
            key = item["check"]
            if key in row.get("host_only", []):
                fixed = local_gate(key, C["config"]()[0][key])
            else:
                ensure(C["config"]()[0][key]["kind"] == "external")
                fixed = host_gate(key, item["gate"])
            ensure(fixed["kind"] == item["kind"] and item["environment"]
                   and item["environment"] == C["environment"](fixed), "stale")
        else:
            ensure(not transferred and item["environment"] and item["check"] not in row.get("host_only", []),
                   "invalid-evidence")
        return item
    except Invalid:
        raise
    except ERRORS:
        raise Invalid("invalid-evidence") from None


def declarations(task):
    """Only the frozen task may declare conditions. Never execute a marker."""
    result = {}
    task_digest(task)
    gates = C["config"]()[0]
    for line in (W["ROOT"]/task).read_text(encoding="utf-8").splitlines():
        if not re.search(r"<!--\s*task-case\b", line, re.I):
            continue
        match = re.fullmatch(
            r"<!-- task-case ([a-zA-Z0-9_-]{1,48}) ([a-z0-9-]+) ((?:MM|TASK)_CASE [\w.:-]{1,96} ok) -->",
            line.strip(), re.ASCII)
        ensure(match, "case-plan")
        key, gate, marker = match.groups()
        ensure(key not in result and len(result)<128 and gate in gates and gates[gate]["kind"] != "check"
               and [gate,marker] not in result.values(), "case-plan")
        result[key] = [gate,marker]
    return result


def validate_cases(plan, data):
    cases = data.get("cases")
    fields = {"entry","effect","counterexample","adjacent"}
    ensure(isinstance(cases,dict) and set(cases)==set(plan), "case-proof")
    for case in cases.values():
        ensure(isinstance(case,dict) and set(case)==fields
               and all(isinstance(v,str) and v.strip() for v in case.values()), "case-proof")


def verify_markers(plan, records):
    for key in {gate for gate, _ in plan.values()}:
        ensure(key in records and records[key]["kind"]=="test", "missing-gates")
        item = records[key]
        expected = {name.encode():0 for gate,name in plan.values() if gate==key}
        with C["private"](item["log"]) as log:
            ensure(os.fstat(log.fileno()).st_ino == item["inode"], "invalid-evidence")
            start = True
            digest = hashlib.sha256()
            while chunk := log.readline(65536):
                digest.update(chunk)
                marker = chunk.rstrip(b"\r\n")
                if start and marker in expected:
                    expected[marker] += 1
                start = chunk.endswith(b"\n")
            ensure(digest.hexdigest() == item["digest"], "invalid-evidence")
        ensure(all(n==1 for n in expected.values()), "missing-case")


def sidecar(path, prefix):
    ensure(re.fullmatch(r"/tmp/task-"+prefix+r"-[a-zA-Z0-9_-]{6,32}(?:\.json)?",path))
    with C["private"](path) as stream:
        data = json.loads(stream.read(65537),object_pairs_hook=C["distinct"])
        ensure(stream.tell() <= 65536 and isinstance(data,dict))
        return data


def ready(task, path, *ids):
    """Native evidence only. Dispatched results must go through assemble()."""
    plan = declarations(task)
    ensure(plan and 0 < len(ids) <= 32, "case-plan")
    data = sidecar(path,"proof")
    ensure(set(data)=={"cases"}, "case-proof")
    validate_cases(plan,data)
    records = {}
    for rid in ids:
        item, code = C["query"]("result",rid)
        key = item["check"]
        ensure(not code and item["status"]=="passed" and not item["skip"] and item["environment"]
               and item["dispatch"] is None and key not in records, "invalid-evidence")
        if item["host"]:
            ensure(key in W["NATIVE_HOST"] and item["environment"] == C["environment"](host_gate(key,item["gate"])))
        records[key]=item
    verify_markers(plan,records)
    return dict(review="ready",cases=sorted(plan),runs=list(ids))


def check_proof(row):
    """Validate the dispatch-owned sidecar without exposing its contents."""
    path = file(row["dispatch"], ".proof")
    try:
        with C["private"](path) as stream:
            stat = os.fstat(stream.fileno())
            ensure(stat.st_ino == row["proof_inode"] and stat.st_size <= 65536)
            raw = stream.read(65537)
        digest = hashlib.sha256(raw).hexdigest()
        ensure(len(raw) <= 65536 and row.get("proof_digest", digest) == digest)
        data = json.loads(raw, object_pairs_hook=C["distinct"])
        ensure(data["dispatch"] == row["dispatch"] and isinstance(data["coverage"],str)
               and data["coverage"].strip() and isinstance(data["issues"],dict)
               and set(data["issues"]) == set(row["issue_ids"]))
        for key in row["issue_ids"]:
            fields = ("case","red","green","regression") if row["issues"][key]["outcome"] == "fixed" else ("basis",)
            item = data["issues"][key]
            ensure(all(isinstance(item[k],str) and item[k].strip() for k in fields))
        if row.get("cases"):
            ensure(set(data)=={"dispatch","issues","coverage","cases"}, "case-proof")
            validate_cases(row["cases"],data)
            ensure(all(i["outcome"]!="disputed" for i in row["issues"].values()),"disputed")
        row.update(proof=str(path),proof_digest=digest)
    except Invalid as exc:
        if str(exc) in ("case-proof", "disputed"):
            raise
        raise Invalid("issue-proof") from None
    except ERRORS:
        raise Invalid("issue-proof") from None


def collect_candidates(row):
    """Identify recoverable runs only. Full validation remains in assemble."""
    with C["private"](file(row["dispatch"], ".runs")) as index:
        ensure(os.fstat(index.fileno()).st_size <= 4096)
        data = json.loads(index.read() or b"{}", object_pairs_hook=C["distinct"])
        ensure(isinstance(data,dict) and set(data) <= set(row["checks"]))
    for key,rid in data.items():
        try:
            item = evidence(rid,row)
        except Invalid:
            continue
        if item["check"] == key and item["status"] == "passed" and item["source"] == row["source"]:
            row.setdefault("candidates",[]).append(rid)


def assemble(row, runs, reviewed=()):
    current(row)
    check_proof(row)
    ensure(isinstance(runs, list) and len(runs) <= 32, "format")
    records = {}
    for rid in runs:
        item = evidence(rid, row)
        ensure(item["check"] not in records, "duplicate-gate")
        records[item["check"]] = item
    for rid in row.get("host_runs", []):
        prior = read(row["parent"])
        item = evidence(rid, prior, transferred=True)
        ensure(item["check"] not in records, "duplicate-gate")
        records[item["check"]] = item
    row["candidates"] = [x["run"] for x in records.values()
                         if x["status"] == "passed" and x["source"] == row["source"]]
    ensure(set(records) == set(row["checks"]), "missing-gates")
    ensure(all(x["status"] == "passed" for x in records.values()), "failed-gate")
    ensure(set(reviewed) == {x["run"] for x in records.values() if x["skip"]}, "review-skip")
    ensure(all(x["source"] == row["source"] for x in records.values()), "stale")
    if row.get("cases"):
        verify_markers(row["cases"],records)
        row["review"]="ready"
    row.pop("candidates",None)
    row.pop("stage",None)
    row.pop("rebuildable",None)
    row.update(status="done", reason="none", runs=[x["run"] for x in records.values()],
               evidence=[dict(x["evidence"], run=x["run"], check=x["check"]) for x in records.values()],
               skip_reviewed=list(reviewed))


def finish(row, events, code):
    ensure(code == 0, "client")
    row["stage"] = "terminal"
    ensure(events.complete and isinstance(events.answer, str) and len(events.answer) <= 8192, "format")
    ensure({"model","effort"} <= events.observed or "effort-from-model" in events.observed,
           "client-identity")
    row.update(verification="client", observed=sorted(events.observed))
    current(row)
    row["source"] = C["fingerprint"]()
    row["changed"] = row["source"] != row["baseline"]
    row["stage"] = "parse"
    try:
        answer = W["parse_answer"](events.answer)
    except (ValueError, RecursionError) as exc:
        collect_candidates(row)
        # Legacy recovery is only for an unstructured damaged reply.
        # An object, fence or fragment can assert a conflicting dispatch.
        if (not row["issue_ids"] and isinstance(exc, json.JSONDecodeError)
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", events.answer.strip())):
            check_proof(row)
            row["rebuildable"] = True
        raise Invalid("format") from None
    row["stage"] = "fields"
    ensure(isinstance(answer.get("dispatch"), str), "format")
    ensure(answer["dispatch"] == row["dispatch"], "wrong-dispatch")
    if answer.get("status") in ("needs_host_check", "blocked"):
        ensure(set(answer) == {"dispatch","status","blocked_gate","reason"}, "format")
        gate, reason = answer["blocked_gate"], answer["reason"]
        ensure(gate in row["checks"] and reason in W["REASONS"][1:], "format")
        if answer["status"] == "needs_host_check":
            ensure(gate in row["host_only"] or C["config"]()[0][gate]["kind"] == "external", "format")
        row.update(status=answer["status"], reason=reason, blocked_gate=gate)
        return
    ensure(answer.get("status") == "done" and set(answer) <= {"dispatch","status","issues","runs","proof"}
           and answer.get("proof", str(file(row["dispatch"],".proof"))) == str(file(row["dispatch"],".proof"))
           and isinstance(answer.get("runs", []), list) and len(answer.get("runs", [])) <= 32
           and all(isinstance(rid,str) and re.fullmatch("[a-f0-9]{16}",rid)
                   for rid in answer.get("runs", [])), "format")
    issues = answer.get("issues", {})
    ensure(isinstance(issues, dict) and set(issues) == set(row["issue_ids"]), "issues")
    for issue in issues.values():
        ensure(isinstance(issue, dict) and set(issue) == {"outcome", "check"}
               and issue["outcome"] in ("fixed", "verified", "disputed")
               and issue["check"] in row["checks"], "issues")
    row.update(issues=issues)
    check_proof(row)
    row["rebuildable"] = True
    try:
        ensure("runs" in answer, "format")
        assemble(row, answer["runs"])
    except ERRORS:
        collect_candidates(row)
        row["candidates"] = list(dict.fromkeys(row.get("candidates",[])))
        raise


def manage(args):
    op, d, *extra = args
    if op=="ready":
        return ready(d,*extra),0
    if op == "usage":
        return usage([d, *extra]), 0
    if op in ("host","native-host"):
        key = d
        lock = os.open(W["ROOT"], os.O_RDONLY)
        try:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return dict(status="blocked", reason="busy", exit=None), 2
            checks, prefix = C["config"]()
            item = checks[key]
            if op=="native-host":
                ensure(not extra and key in W["NATIVE_HOST"] and item["kind"]=="external")
                fixed = host_gate(key,item["gate"])
                return C["run"](key,item,prefix,host=fixed)
            ensure(len(extra)==2 and extra[0]=="--dispatch")
            d = extra[1]
            row = read(d)
            current(row)
            ensure(key in row["checks"])
            if key in row.get("host_only",[]):
                ensure(row["status"] == "needs_host_check")
                fixed = local_gate(key,item)
            else:
                ensure(item["kind"]=="external")
                fixed = host_gate(key,item["gate"])
            if row["status"] == "running":
                ensure(row["request_gate"] == item["gate"])
                C["active_dispatch"](d)
            else:
                ensure(row["status"] == "needs_host_check" and C["fingerprint"]() == row["source"])
            with C["private"](file(d,".host-"+key), os.O_CREAT | os.O_EXCL | os.O_RDWR):
                return C["run"](key, item, prefix, d, host=fixed)
        finally:
            os.close(lock)
    ensure(not extra or op == "rebuild")
    row = read(d)
    with C["private"](file(d, ".lock"), os.O_RDWR) as lock:
        if op == "cancel":
            ensure(row["status"] == "running")
            # This exact lock inode belongs to the dispatch. No PID lookup or signal.
            lock.write(b"cancel")
            lock.flush()
            return dict(dispatch=d, status="cancelling"), 0
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if op == "wait" else fcntl.LOCK_NB))
        except BlockingIOError:
            ensure(op == "status")
            return compact(row), 0
        row = read(d)
        if row["status"] == "running":
            row.update(status="error", reason="interrupted")
            store(row)
        if op == "clean":
            for key in row["checks"]:
                ensure(re.fullmatch(C["ID"], key))
                file(d,".host-"+key).unlink(missing_ok=True)
            for suffix in (".proof",".runs"):
                path=file(d,suffix)
                if os.path.lexists(path):
                    with C["private"](path) as stream:
                        ensure(os.fstat(stream.fileno()).st_ino == row[suffix[1:]+"_inode"])
                    path.unlink()
            for suffix in (".lock", ""):
                file(d, suffix).unlink(missing_ok=True)
            return dict(dispatch=d, status="cleaned"), 0
        if op == "rebuild":
            ensure(row["status"] == "error" and row.get("rebuildable") and len(extra) <= 65
                   and row["source"] == C["fingerprint"]())
            i = extra.index("--review-skip") if "--review-skip" in extra else len(extra)
            assemble(row, extra[:i], extra[i+1:])
            store(row)
        if op in ("result","wait") and row["status"] == "done":
            current(row)
            assemble(row, [rid for rid in row["runs"] if rid not in row.get("host_runs",[])], row["skip_reviewed"])
        return compact(row, verified=op in ("result","wait","rebuild")), 0 if op == "status" else rc(row)


def metrics(path, story, reserved):
    # Explicit minimal export, never read raw conversation history or configs.
    ensure(re.fullmatch(r"/tmp/task-usage-[A-Za-z0-9_-]{6,32}\.jsonl",path))
    seen, sources = {}, {}
    counters = ("input_tokens","output_tokens","cached_input_tokens","reasoning_output_tokens",
                "calls","wait_ms","elapsed_ms","gates")
    fields = {"story","event","id","role","round","mode","source",*counters}
    with C["private"](path) as stream:
        ensure(os.fstat(stream.fileno()).st_size <= 262144)
        for line in stream:
            data = json.loads(line,object_pairs_hook=C["distinct"])
            if story is None:
                story = data["story"]
                ensure(re.fullmatch(W["TASK"],story))
            ensure(data["event"] == "token_usage_record" and data["story"] == story)
            ensure(set(data) <= fields and data.get("mode","delta") == "delta")
            ensure(data["role"] in ("designer","reviewer","coordinator","implementer")
                   and type(data["round"]) is int and 1 <= data["round"] <= 1000)
            ensure(re.fullmatch("[a-zA-Z0-9_-]{1,64}",data["id"]))
            event = dict(role=data["role"],round=data["round"])
            for k in counters:
                n = data.get(k)
                ensure(n is None or type(n) is int and 0 <= n <= 10**12)
                event[k] = n
            for part,total in (("cached_input_tokens","input_tokens"),("reasoning_output_tokens","output_tokens")):
                ensure(event[part] is None or event[total] is None or event[part] <= event[total])
            key = data["id"]
            source = data.get("source", key)
            ensure(re.fullmatch("[a-zA-Z0-9_-]{1,64}", source))
            ensure(hashlib.sha256(source.encode()).hexdigest() not in reserved)
            ensure(source not in sources or sources[source] == key)
            ensure(key not in seen or seen[key] == (source,event))
            sources[source] = key
            seen[key] = source,event
            ensure(len(seen) <= 256)
    ensure(seen)
    return story, [event for _,event in seen.values()]


def usage(ids):
    path = None
    if len(ids) >= 2 and ids[-2] == "--metrics":
        path = ids[-1]
        ids = ids[:-2]
    ensure(len(ids) <= 100 and (ids or path))
    rows = [read(d) for d in dict.fromkeys(ids)]
    ensure(len({x["request"]["task"] for x in rows}) <= 1)
    rounds = []
    reserved = {hashlib.sha256(r["dispatch"].encode()).hexdigest() for r in rows}
    for r in rows:
        data = r.get("usage") or {}
        if "source_digest" in data:
            digest = data["source_digest"]
            ensure(digest not in reserved or digest == hashlib.sha256(r["dispatch"].encode()).hexdigest())
            reserved.add(digest)
        counts = {k: data.get(k) for k in ("input_tokens","output_tokens","cached_input_tokens",
                                          "reasoning_output_tokens")}
        total = None if None in (counts["input_tokens"],counts["output_tokens"]) else (
            counts["input_tokens"]+counts["output_tokens"])
        rounds.append(dict(dispatch=r["dispatch"], role="implementer", round=r.get("round",1),
                           review_round=r.get("review_round"), tokens=total,
                           calls=None, wait_ms=None, elapsed_ms=r.get("elapsed_ms"), status=r["status"],
                           gates=len(r.get("runs", [])), **counts))
    story = rows[0]["request"]["task"] if rows else None
    if path:
        story, events = metrics(path, story, reserved)
        for event in events:
            ensure(not rows or event["role"] != "implementer")
            event["tokens"] = None if None in (event["input_tokens"], event["output_tokens"]) else (
                event["input_tokens"]+event["output_tokens"])
            rounds.append(event)
    def totals(items):
        sums = {}
        for key in ("tokens","input_tokens","output_tokens","cached_input_tokens",
                    "reasoning_output_tokens","gates","calls","wait_ms","elapsed_ms"):
            values = [item.get(key) for item in items]
            sums[key] = None if None in values else sum(values)
        sums["dispatches"] = sum("dispatch" in item for item in items)
        sums["blocked"] = sum(item.get("status") in ("needs_host_check","blocked") for item in items)
        return sums

    roles = {}
    by_round = {}
    for role in sorted({entry["role"] for entry in rounds}):
        group = [entry for entry in rounds if entry["role"] == role]
        roles[role] = totals(group)
        by_round[role] = {number: totals([entry for entry in group if entry["round"] == number])
                          for number in sorted({entry["round"] for entry in group})}
    reviews = {}
    for row in rounds:
        number = row["review_round"] if "dispatch" in row else row["round"]
        reviews.setdefault(str(number) if number else "unknown",[]).append(row)
    return dict(story=story, rounds=rounds, roles=roles, by_round=by_round,
                by_review={k:totals(v) for k,v in reviews.items()}, **totals(rounds))


def prepare(a, request):
    checks = a.checks.split(",")
    issues = a.issues.split(",") if a.issues else []
    cfg = C["config"]()[0]
    ensure(len(set(checks)) == len(checks) and set(checks) <= set(cfg))
    local = a.host_only.split(",") if a.host_only is not None else []
    ensure(len(set(local))==len(local) and set(local)<=set(checks))
    for key in local:
        local_gate(key,cfg[key])
    ensure(a.review_round is None or 1<=a.review_round<=1000)
    ensure(a.feedback is None or a.resume)
    a.note=None
    ensure(len(set(issues)) == len(issues) <= 32
           and all(re.fullmatch(r"[A-Za-z0-9_-]{1,32}", i) for i in issues))
    d = secrets.token_hex(16)
    a.host_command = None
    if a.request_gate:
        matches = [k for k in checks if cfg[k]["gate"] == a.request_gate and cfg[k]["kind"] == "external"]
        ensure(len(matches) == 1 and a.request_gate in W["HOST_GATES"])
        host_gate(matches[0], a.request_gate)
        command = W["HOST_COMMANDS"][a.request_gate]
        a.host_command = command+" "+d
    row = dict(version=2, round=1, dispatch=d, record=str(file(d)), root=str(W["ROOT"]), project=C["PROJECT"],
               request=request, checks=checks, issue_ids=issues, session=a.resume,
               cases=declarations(a.task),host_only=local,review_round=a.review_round,
               status="running", reason=None, request_gate=a.request_gate,
               task_version=task_digest(a.task), manifest=hashlib.sha256(C["config_bytes"]()).hexdigest(),
               baseline=C["fingerprint"](), started_ns=time.time_ns())
    if a.resume:
        parent = a.record.split("task-worker-")[-1]
        old = read(parent)
        ensure(old["status"] != "running" and old["request"] == request and old["session"] == a.resume)
        row["parent"] = parent
        row["round"] = old.get("round",1)+1
        if a.feedback is not None:
            current(old)
            feedback = sidecar(a.feedback,"feedback")
            ensure(set(feedback)=={"dispatch","text"} and feedback["dispatch"]==parent
                   and isinstance(feedback["text"],str) and feedback["text"].strip()
                   and len(feedback["text"].encode())<=8192, "invalid-feedback")
            a.note=feedback["text"]
    if a.host_run:
        ensure(a.resume and old["status"] == "needs_host_check")
        current(old)
        ensure(len(a.host_run) <= len(checks))
        row.update(host_runs=[], host_result=[])
        for rid in a.host_run:
            item = evidence(rid, old, transferred=True)
            ensure(item["check"] in checks and item["check"] in old["checks"])
            ensure(item["gate"] != a.request_gate)
            if item["status"] == "passed":
                row["host_runs"].append(rid)
            row["host_result"].append({k:item[k] for k in ("run","check","status","log","exit","count","skip")})
    return row


def dispatch(a, request):
    row = prepare(a, request)
    d = row["dispatch"]
    if not a.run and not a.start:
        return dict(compact(row), status="preview", checks=row["checks"], issues=row["issue_ids"],
                    command=a.host_command, **request), 0
    with C["private"](file(d,".lock"), os.O_RDWR | os.O_CREAT | os.O_EXCL) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for suffix in (".proof",".runs"):
            with C["private"](file(d,suffix), os.O_CREAT | os.O_EXCL | os.O_RDWR) as stream:
                row[suffix[1:]+"_inode"] = os.fstat(stream.fileno()).st_ino
        store(row)
        if a.start:
            if os.fork():
                return compact(row), 0
            os.setsid()
            with open(os.devnull, "r+b") as dev:
                for fd in (0,1,2):
                    os.dup2(dev.fileno(), fd)
        a.loop = dict(dispatch=d, proof=str(file(d,".proof")), checker=str(CHECKER), checks=row["checks"], issues=row["issue_ids"],
                      external=row["host_only"]+[k for k,v in C["config"]()[0].items()
                                                  if k in row["checks"] and v["kind"]=="external"],
                      host_only=row["host_only"],cases=row["cases"],feedback=a.note,
                      host_result=row.get("host_result"))
        a.cancelled = lambda: os.fstat(lock.fileno()).st_size > 0
        start = time.monotonic()
        events = W["Events"](a)
        try:
            row["exit"] = W["launch"](a, events)
            ensure(not a.cancelled(), "cancelled")
            finish(row, events, row["exit"])
        except Invalid as exc:
            row.update(status="error", reason=str(exc))
        except (TimeoutError, subprocess.TimeoutExpired):
            row.update(status="error", reason="timeout")
        except (KeyboardInterrupt, SystemExit):
            row.update(status="error", reason="interrupted")
        except ERRORS as exc:
            row.update(status="error", reason=("cancelled" if a.cancelled() else
                       "launch" if isinstance(exc,OSError) else events.failure or "format"))
        if row["reason"] == "format":
            row.setdefault("stage", "event")
        else:
            row.pop("stage", None)
        row.update(session=events.sid, usage=events.usage, elapsed_ms=round((time.monotonic()-start)*1000))
        store(row)
        if a.start:
            os._exit(rc(row))
        return compact(row, verified=row["status"]=="done"), rc(row)


def entry(worker, args=None, request=None):
    global W, C
    W = worker
    try:
        C = runpy.run_path(str(CHECKER))
        ensure(C["ROOT"] == W["ROOT"])
        if args:
            return dispatch(args, request)
        return manage(sys.argv[1:])
    except ERRORS as exc:
        return dict(status="error", reason=str(exc) if isinstance(exc,Invalid) else "invalid-request"), 2
