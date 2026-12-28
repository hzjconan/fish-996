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
ACTIONS = {"status", "result", "wait", "clean", "cancel", "host", "rebuild", "usage"}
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


def compact(row):
    keys = ("dispatch", "session", "record", "status", "reason", "exit", "blocked_gate",
            "verification", "observed", "request_gate", "version", "runs", "issues", "changed", "proof", "candidates")
    return {k: row[k] for k in keys if k in row}


def rc(row):
    return {"done":0, "needs_host_check":2, "blocked":2, "error":1, "running":0}[row["status"]]


def evidence(rid, row, *, transferred=False):
    try:
        item, code = C["query"]("result", rid)
        ensure(item.get("dispatch") == row["dispatch"] and item["started_ns"] >= row["started_ns"],
               "wrong-dispatch")
        ensure(item["status"] != "stale", "stale")
        ensure(item["status"] in ("failed", "passed"), "invalid-evidence")
        if item.get("host"):
            fixed = W["HOST_GATES"][item["gate"]]
            ensure(fixed["kind"] == item["kind"] and item["environment"]
                   and item["environment"] == C["environment"](fixed), "stale")
        else:
            ensure(not transferred and item["environment"], "invalid-evidence")
        return item
    except Invalid:
        raise
    except ERRORS:
        raise Invalid("invalid-evidence") from None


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
        row.update(proof=str(path),proof_digest=digest)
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
    row.pop("candidates",None)
    row.update(status="done", reason="none", runs=[x["run"] for x in records.values()],
               evidence=[dict(x["evidence"], run=x["run"], check=x["check"]) for x in records.values()],
               skip_reviewed=list(reviewed))


def finish(row, events, code):
    ensure(code == 0, "client")
    ensure(events.complete and isinstance(events.answer, str) and len(events.answer) <= 8192, "format")
    ensure({"model","effort"} <= events.observed or "effort-from-model" in events.observed,
           "client-identity")
    row.update(verification="client", observed=sorted(events.observed))
    current(row)
    row["source"] = C["fingerprint"]()
    row["changed"] = row["source"] != row["baseline"]
    try:
        answer = json.loads(events.answer, object_pairs_hook=C["distinct"])
    except json.JSONDecodeError:
        collect_candidates(row)
        if not row["issue_ids"]:
            check_proof(row)
            row["rebuildable"] = True
        raise Invalid("format") from None
    ensure(answer["dispatch"] == row["dispatch"], "wrong-dispatch")
    if answer["status"] in ("needs_host_check", "blocked"):
        gate, reason = answer["blocked_gate"], answer["reason"]
        ensure(gate in row["checks"] and reason in W["REASONS"][1:], "format")
        if answer["status"] == "needs_host_check":
            ensure(C["config"]()[0][gate]["kind"] == "external", "format")
        row.update(status=answer["status"], reason=reason, blocked_gate=gate)
        return
    ensure(answer["status"] == "done", "format")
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
        assemble(row, answer["runs"])
    except ERRORS:
        collect_candidates(row)
        row["candidates"] = list(dict.fromkeys(row.get("candidates",[])))
        raise


def manage(args):
    op, d, *extra = args
    if op == "usage":
        return usage([d, *extra]), 0
    if op == "host":
        ensure(len(extra) == 2 and extra[0] == "--dispatch")
        key, d = d, extra[1]
        row = read(d)
        current(row)
        checks, prefix = C["config"]()
        item = checks[key]
        ensure(item["kind"] == "external" and key in row["checks"])
        ensure((row["status"] == "needs_host_check"
                and C["fingerprint"]() == row["source"]) or
               (row["status"] == "running" and row["request_gate"] == item["gate"]))
        ensure(item["gate"] in W["HOST_GATES"])
        with C["private"](file(d,".host-"+key), os.O_CREAT | os.O_EXCL | os.O_RDWR):
            lock = os.open(W["ROOT"], os.O_RDONLY)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if row["status"] == "running":
                    C["active_dispatch"](d)
                return C["run"](key, item, prefix, d, host=W["HOST_GATES"][item["gate"]])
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
        return compact(row), 0 if op == "status" else rc(row)


def metrics(path, story):
    # Explicit minimal export, never read raw conversation history or configs.
    ensure(re.fullmatch(r"/tmp/task-usage-[A-Za-z0-9_-]{6,32}\.jsonl",path))
    seen = {}
    with C["private"](path) as stream:
        ensure(os.fstat(stream.fileno()).st_size <= 262144)
        for line in stream:
            data = json.loads(line,object_pairs_hook=C["distinct"])
            if story is None:
                story = data["story"]
                ensure(re.fullmatch(W["TASK"],story))
            ensure(data["event"] == "token_usage_record" and data["story"] == story)
            ensure(data["role"] in ("reviewer","coordinator","implementer")
                   and type(data["round"]) is int and 1 <= data["round"] <= 1000)
            ensure(re.fullmatch("[a-zA-Z0-9_-]{1,64}",data["id"]))
            event = dict(role=data["role"],round=data["round"])
            for k in ("input_tokens","output_tokens","cached_input_tokens","reasoning_output_tokens",
                      "calls","wait_ms","gates"):
                n = data.get(k)
                ensure(n is None or type(n) is int and 0 <= n <= 10**12)
                event[k] = n
            for part,total in (("cached_input_tokens","input_tokens"),("reasoning_output_tokens","output_tokens")):
                ensure(event[part] is None or event[total] is None or event[part] <= event[total])
            key = data["id"]
            ensure(key not in seen or seen[key] == event)
            seen[key] = event
            ensure(len(seen) <= 256)
    ensure(seen)
    return story, list(seen.values())


def usage(ids):
    path = None
    if len(ids) >= 2 and ids[-2] == "--metrics":
        path = ids[-1]
        ids = ids[:-2]
    ensure(len(ids) <= 100 and (ids or path))
    rows = [read(d) for d in dict.fromkeys(ids)]
    ensure(len({x["request"]["task"] for x in rows}) <= 1)
    rounds = []
    for r in rows:
        data = r.get("usage") or {}
        counts = {k: data.get(k) for k in ("input_tokens","output_tokens","cached_input_tokens",
                                          "reasoning_output_tokens")}
        total = None if None in (counts["input_tokens"],counts["output_tokens"]) else (
            counts["input_tokens"]+counts["output_tokens"])
        rounds.append(dict(dispatch=r["dispatch"], role="implementer", round=r.get("round",1), tokens=total,
                           calls=None, wait_ms=None, elapsed_ms=r.get("elapsed_ms"), status=r["status"],
                           gates=len(r.get("runs", [])), **counts))
    story = rows[0]["request"]["task"] if rows else None
    if path:
        story, events = metrics(path, story)
        for event in events:
            ensure(not rows or event["role"] != "implementer")
            event["tokens"] = None if None in (event["input_tokens"], event["output_tokens"]) else (
                event["input_tokens"]+event["output_tokens"])
            rounds.append(event)
    def totals(items):
        sums = {}
        for key in ("tokens","input_tokens","output_tokens","cached_input_tokens",
                    "reasoning_output_tokens","gates","calls","wait_ms"):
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
    return dict(story=story, rounds=rounds, roles=roles, by_round=by_round, **totals(rounds))


def prepare(a, request):
    checks = a.checks.split(",")
    issues = a.issues.split(",") if a.issues else []
    cfg = C["config"]()[0]
    ensure(len(set(checks)) == len(checks) and set(checks) <= set(cfg))
    ensure(len(set(issues)) == len(issues) <= 32
           and all(re.fullmatch(r"[A-Za-z0-9_-]{1,32}", i) for i in issues))
    d = secrets.token_hex(16)
    a.host_command = None
    if a.request_gate:
        matches = [k for k in checks if cfg[k]["gate"] == a.request_gate and cfg[k]["kind"] == "external"]
        ensure(len(matches) == 1 and a.request_gate in W["HOST_GATES"])
        command = W["HOST_COMMANDS"][a.request_gate]
        ensure(command.endswith(" host "+matches[0]+" --dispatch"))
        a.host_command = command+" "+d
    row = dict(version=2, round=1, dispatch=d, record=str(file(d)), root=str(W["ROOT"]), project=C["PROJECT"],
               request=request, checks=checks, issue_ids=issues, session=a.resume,
               status="running", reason=None, request_gate=a.request_gate,
               task_version=task_digest(a.task), manifest=hashlib.sha256(C["config_bytes"]()).hexdigest(),
               baseline=C["fingerprint"](), started_ns=time.time_ns())
    if a.resume:
        parent = a.record.split("task-worker-")[-1]
        old = read(parent)
        ensure(old["status"] != "running" and old["request"] == request and old["session"] == a.resume)
        row["parent"] = parent
        row["round"] = old.get("round",1)+1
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
        row.update(session=events.sid, usage=events.usage, elapsed_ms=round((time.monotonic()-start)*1000))
        store(row)
        if a.start:
            os._exit(rc(row))
        return compact(row), rc(row)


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
