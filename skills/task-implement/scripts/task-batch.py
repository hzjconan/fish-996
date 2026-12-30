"""Read-only plan inspection and shared validation for opt-in batch handoffs."""
import argparse
import fcntl
import hashlib
import os
import secrets
import stat
import subprocess
import tempfile
import json
from pathlib import Path
import re
import runpy
import sys


ROOT = Path.cwd().resolve()
# Keep the logical installation root: resolving a per-skill symlink first
# would borrow uninstalled companions from the distribution checkout.
TASK_BATCH_PROTOCOL = 1
SKILLS = Path(__file__).absolute().parents[2]
CHECKER = SKILLS/"task-check/scripts/task-check.py"
REVIEW = SKILLS/"task-review-loop"
TASK = r"(?:[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}/){0,12}[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,119}\.md"
ID = r"[a-zA-Z0-9_-]{1,48}"
# An abbreviated fence or version suffix followed by a JSON object is a
# damaged declaration. Ordinary shell and inline examples remain legacy.
MARKER = re.compile(
    r"^[\ufeff \t]*(?:(?:[`~]{3,}|<!--)[ \t]*task-batch(?![.\w])"
    r"|[`~]+[ \t]*task-batch[\w.-]*[ \t]*(?=\r?\n\s*\{))", re.I | re.M)
CASE = re.compile(r"<!-- task-case ("+ID+r") ([a-z0-9-]+) ((?:MM|TASK)_CASE [\w.:-]{1,96} ok) -->", re.ASCII)


def require(ok, reason="batch-plan"):
    if not ok:
        raise ValueError(reason)


def distinct(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def identifier(value):
    return isinstance(value, str) and bool(re.fullmatch(ID, value))


def ids(values, *, required=False):
    require(isinstance(values, list) and (values or not required)
            and all(map(identifier, values)) and len(values) == len(set(values)))
    return set(values)


def label(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= len(value) <= 512 and value.isprintable()


def cases(text, gates):
    result = {}
    for line in text.splitlines():
        if re.search(r"<!--\s*task-case\b", line, re.I):
            match = CASE.fullmatch(line.strip())
            require(match)
            key, gate, marker = match.groups()
            require(key not in result and len(result) < 128 and gate in gates
                    and gates[gate]["kind"] != "check" and [gate, marker] not in result.values())
            result[key] = [gate, marker]
    return result


def validate(data, declarations, gates):
    require(isinstance(data, dict) and set(data) == {
        "version", "contracts", "acceptance", "batches", "final", "checks", "pause"})
    require(type(data["version"]) is int and data["version"] == 1)
    contracts = ids(data["contracts"], required=True)
    acceptance = data["acceptance"]
    require(isinstance(acceptance, dict) and 1 <= len(acceptance) <= 256 and all(map(identifier, acceptance)))
    bound = set()
    for mapped in acceptance.values():
        keys = ids(mapped)
        require(not bound.intersection(keys))
        bound.update(keys)
    require(bound == declarations.keys())

    def check_required(row, items):
        checks = ids(row["checks"])
        require(checks <= gates.keys())
        require(all(declarations[key][0] in checks for item in items for key in acceptance[item]))

    batches = data["batches"]
    require(isinstance(batches, list) and 2 <= len(batches) <= 64)
    seen, owned, points = set(), set(), set()
    previous = None
    for row in batches:
        require(isinstance(row, dict) and set(row) == {
            "id", "needs", "goal", "scope", "contracts", "owns", "joint", "checks", "risk", "checkpoint"})
        key = row["id"]
        # Every edge points to an earlier row. This also excludes cycles and self-dependencies.
        require(identifier(key) and key not in seen and ids(row["needs"]) <= seen)
        seen.add(key)
        require(label(row["goal"]) and isinstance(row["scope"], list) and row["scope"]
                and all(map(label, row["scope"])) and ids(row["contracts"], required=True) <= contracts)
        require(row["risk"] in ("low", "medium", "high"))
        point = row["checkpoint"]
        if point is not None:
            require(identifier(point) and (point == previous or point not in points))
            points.add(point)
        previous = point
        own, joint = ids(row["owns"], required=True), ids(row["joint"])
        require(own <= acceptance.keys() and own.isdisjoint(owned) and joint <= owned)
        check_required(row, own | joint)
        owned.update(own)
    final = ids(data["final"])
    require(owned.isdisjoint(final) and owned | final == acceptance.keys())
    check_required(data, final)
    require(ids(data["pause"]) <= seen)


def parse(text, gates=None):
    """No declaration means legacy, without consulting a checker or creating state."""
    if not MARKER.search(text):
        return None
    try:
        require(len(MARKER.findall(text)) == 1)
        lines = text.removeprefix("\ufeff").splitlines()
        start = lines.index("```task-batch") + 1
        stop = lines.index("```", start)
        raw = "\n".join(lines[start:stop])
        require(len(raw.encode()) <= 65536)
        data = json.loads(raw, object_pairs_hook=distinct)
        if gates is None:
            manifest = ROOT/".agents/task-check.json"
            gates = runpy.run_path(str(CHECKER))["config"]()[0] if manifest.exists() or manifest.is_symlink() else {}
        validate(data, cases(text, gates), gates)
        return data
    except (ValueError, TypeError, KeyError, RecursionError, OSError):
        raise ValueError("batch-plan") from None


def read_plan(task, gates=None):
    path = ROOT/task
    require(re.fullmatch(TASK, task) and path.resolve() == path and path.is_file(), "task-changed")
    text=path.read_text(encoding="utf-8")
    if gates is None and MARKER.search(text) and os.path.lexists(ROOT/".agents/task-check.json"):
        component(CHECKER,"task-check",f"TASK_BATCH_PROTOCOL = {TASK_BATCH_PROTOCOL}")
    return parse(text, gates)


HERE = ROOT.stat()
PROJECT = f"{HERE.st_dev}-{HERE.st_ino}"
LOCK = Path(f"/tmp/mm-worker-{PROJECT}.lock")
STATE = Path(f"/tmp/task-batch-{PROJECT}.json")
ANCHOR = STATE.with_suffix(".active")
LIMIT = 1024 * 1024
SAFETY = {"stop","stopped","cancel","clean","revoke"}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def private(path, create=False):
    flags = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_RDWR | os.O_CREAT if create else os.O_RDONLY)
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_uid == os.getuid() and info.st_nlink == 1, "invalid-record")
        return os.fdopen(fd, "r+b" if create else "rb")
    except BaseException:
        os.close(fd)
        raise


def load():
    with private(STATE) as stream:
        info = os.fstat(stream.fileno())
        raw = stream.read(LIMIT + 1)
        require(len(raw) <= LIMIT, "invalid-record")
        revision = digest(raw + f":{info.st_ino}:{info.st_ctime_ns}".encode())
        data = json.loads(raw, object_pairs_hook=distinct)
        require(data["root"] == str(ROOT) and data["project"] == PROJECT and data["schema"] == 1,
                "invalid-record")
        return data, revision


def anchor(story):
    with private(ANCHOR) as handle:
        require(handle.read(33)==story.encode(), "stale-story")


def abandon(story, event):
    # Missing records never establish that a writer has stopped.
    with private(LOCK,create=True) as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        require(not os.path.lexists(STATE), "story-active")
        anchor(story)
        require(event=={"stopped":True} and event["stopped"] is True, "writer-unknown")
        ANCHOR.unlink()
        return {"phase":"abandoned"}


def compare(expected):
    if expected is None:
        require(not os.path.lexists(STATE) and not os.path.lexists(ANCHOR), "story-active")
    else:
        try:
            row, token = load()
            anchor(row["story"])
        except FileNotFoundError:
            raise ValueError("missing-record") from None
        require((row["story"], token) == expected, "stale-story")
        return row


def save(row, expected, safety=False):
    raw = json.dumps(row, separators=(",",":")).encode()
    require(len(raw) <= (LIMIT if safety else LIMIT - 8192), "record-full")
    with tempfile.NamedTemporaryFile(dir=STATE.parent, prefix=STATE.name+".", delete=False) as tmp:
        try:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
            compare(expected)
            if expected is None:
                # Persist the reservation first. An interrupted creation fails closed.
                flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
                with os.fdopen(os.open(ANCHOR,flags,0o600),"wb") as handle:
                    handle.write(row["story"].encode())
                    handle.flush()
                    os.fsync(handle.fileno())
            os.replace(tmp.name, STATE)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return load()[1]


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, timeout=15).stdout


def project_root():
    require(git("rev-parse","--show-prefix") == b"\n", "project-root")


def source(exclude=()):
    project_root()
    h = hashlib.sha256(git("rev-parse","--revs-only","HEAD"))
    h.update(git("ls-files","--stage","-z"))
    for name in git("ls-files","--cached","--others","--exclude-standard","-z").split(b"\0"):
        if name and os.fsdecode(name) not in exclude:
            h.update(name+b"\0")
            try:
                st = os.lstat(name)
            except FileNotFoundError:
                h.update(b"deleted")
            else:
                h.update(str((st.st_ino,st.st_mode,st.st_size,st.st_mtime_ns,st.st_ctime_ns)).encode())
    return h.hexdigest()


def version(path):
    require(path.resolve() == path and path.is_file(), "task-changed")
    info = path.stat()
    return [digest(path.read_bytes()), info.st_ino, info.st_ctime_ns]


def binding(task):
    require(re.fullmatch(TASK,task), "task-changed")
    cfg = ROOT/".agents/task-check.json"
    return [version(ROOT/task), version(cfg) if os.path.lexists(cfg) else None]


def frozen(row):
    require(binding(row["task"]) == row["binding"], "task-changed")


def component(path,name,version=None):
    require(path.is_file() and path.stat().st_size>0,"missing-"+name)
    if version:
        require(version in path.read_text(encoding="utf-8").splitlines(),"incompatible-"+name)


def capabilities(external=False):
    """Read-only install check. Runtime permissions and identities are separate."""
    project_root()
    implement=SKILLS/"task-implement"
    marker=f"TASK_BATCH_PROTOCOL = {TASK_BATCH_PROTOCOL}"

    component(implement/"references/batches.md","batch-protocol","# 批次计划 v1")
    component(implement/"references/implementer-protocol.md","implementer-protocol")
    component(implement/"references/isolation.md","isolation-protocol")
    component(implement/"scripts/codex-effort.py","effort-probe")
    component(implement/"scripts/task-loop.py","task-loop",marker)
    component(REVIEW/"scripts/review-state.sh","review-skill")
    component(REVIEW/"SKILL.md","review-skill","<!-- fish-996:batch-protocol=1 -->")
    component(REVIEW/"references/reviewer-protocol.md","review-protocol")
    component(REVIEW/"references/checklists.md","review-checklists")
    manifest=os.path.lexists(ROOT/".agents/task-check.json")
    if external:
        require(manifest,"missing-manifest")
        component(implement/"scripts/task-worker.py","task-worker",marker)
        component(implement/"references/external-worker.md","external-protocol")
        component(implement/"references/legacy-external.md","legacy-external-protocol")
    if manifest:
        component(CHECKER,"task-check",marker)
        try:
            runpy.run_path(str(CHECKER))["config"]()
        except (OSError,KeyError,TypeError,ValueError,SyntaxError) as exc:
            raise ValueError("invalid-manifest") from exc
    return dict(protocol=TASK_BATCH_PROTOCOL,channel="external" if external else "native",checker=manifest)


def start(task):
    before = binding(task)
    if MARKER.search((ROOT/task).read_text(encoding="utf-8")):
        capabilities()
    plan = read_plan(task)
    require(plan, "single-task")
    cfg = runpy.run_path(str(CHECKER))["config"]()[0] if before[1] else {}
    declarations = cases((ROOT/task).read_text(encoding="utf-8"),cfg)
    return dict(schema=1, cases=declarations, story=secrets.token_hex(16), project=PROJECT, root=str(ROOT),
                task=task, binding=before, plan=plan, phase="pending", pause=list(plan["pause"]),
                index=0, history=[], deliveries={}, source=source(), reviews={}, issues={},
                queue={},findings={},finding_history=[],rulings={},confirm=[],bindings={})


def step(row):
    return row["plan"]["batches"][row["index"]]


def entry_version(summary):
    require(isinstance(summary,dict) and set(summary) == {
        "entry","symbol","counterexample","evidence","gaps","impact"}, "summary")
    name, symbol = summary["entry"], summary["symbol"]
    require(isinstance(name,str) and re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*",name)
            and len(name)<=240 and identifier(symbol) and identifier(summary["counterexample"]), "summary")
    for key in ("evidence","gaps","impact"):
        values = summary[key]
        require(isinstance(values,list) and len(values)<=16 and (values or key=="gaps")
                and all(map(identifier,values)) and len(values)==len(set(values)), "summary")
    path = ROOT/name
    require(path.resolve()==path and path.is_file() and path.stat().st_size <= 2**22, "summary")
    raw = path.read_bytes()
    require(re.search(rb"(?<!\w)"+re.escape(symbol.encode())+rb"(?!\w)",raw), "summary")
    return digest(raw)


def dependencies(row):
    refs = {}
    for key in step(row)["needs"]:
        require(key in row["deliveries"], "dependency")
        index = row["deliveries"][key]
        item = row["history"][index]
        require(item["batch"]==key and item.get("verified")
                and entry_version(item["summary"]) == item["entry_version"], "dependency")
        refs[key] = index
    return refs


def handoff(row, refs):
    result = {}
    for key,index in refs.items():
        item = row["history"][index]
        result[key] = {k:item[k] for k in ("summary","version","entry_version","contracts")}
    return result


def active(row):
    return row["history"][-1]


def valid_target(value):
    return (isinstance(value,dict) and set(value)=={"channel","client","model","effort"}
            and value["channel"] in ("native","external")
            and all(isinstance(v,str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}",v) for v in value.values()))


def strategy(row, event):
    require(row["phase"]=="pending" and not row["history"] and "strategy" not in row, "phase")
    keys = {b["id"] for b in row["plan"]["batches"]}
    overrides = event["overrides"]
    require(valid_target(event["default"]) and isinstance(overrides,dict)
            and overrides.keys()<=keys and all(map(valid_target,overrides.values()))
            and ids(event["replace"])<=keys, "strategy")
    targets={key:overrides.get(key,event["default"]) for key in keys}
    if any(t["channel"]=="external" for t in targets.values()):
        capabilities(True)
    row.update(strategy=targets,
               replace=event["replace"], owners={}, retired=[], released=[], revoked=False)


def authorized(row):
    require(row.get("strategy") and not row["revoked"], "authorization")


def carry_issues(item,previous):
    # A retry or an upstream detour changes the dispatch, not the obligation
    # to correct an invalid response or answer an adjudicated issue.
    for name in ("required_issues","rulings"):
        if name in previous:
            item[name]=list(previous[name])


def reserve(row, previous=None, issue=None):
    require(row["phase"] == "pending" and not row["issues"], "phase")
    authorized(row)
    require(source()==row["source"], "source-changed")
    key = step(row)["id"]
    capabilities(row["strategy"][key]["channel"]=="external")
    deps = previous["dependencies"] if previous and not issue else dependencies(row)
    item = dict(batch=key, dispatch=secrets.token_hex(16), entered=row["source"],
                dependencies=deps)
    if previous:
        item["retry"] = not issue
        item["parent"] = previous["dispatch"]
        if not issue:
            # A stopped writer's changes remain its responsibility across all
            # retries, including host returns and explicitly replaced owners.
            item["edited"] = previous.get("edited",False) or item["entered"]!=previous["entered"]
            carry_issues(item,previous)
            if "work" in previous:
                item["work"] = previous["work"]
        if not issue and "delta" in previous:
            delta = item["delta"] = dict(previous["delta"],to=item["entered"])
            if delta["from"]!=delta["to"] and not delta["changed"]:
                delivered = row["history"][row["deliveries"][key]]
                delta["changed"] = [delivered["summary"]["entry"]]
        if issue:
            old = previous["version"]
            # Only expose paths to re-read, never another session's messages.
            offset = next(i for i,h in enumerate(row["history"]) if h["dispatch"]==item["parent"])
            entries = {h["summary"]["entry"] for h in row["history"][offset+1:] if "summary" in h}
            entries.add(previous["summary"]["entry"])
            item["delta"] = {"from":old,"to":item["entered"],"issue":issue,
                             "changed":sorted(entries) if old!=item["entered"] else []}
    if row.get("return_phase") in ("checkpoint","awaiting-review"):
        stage="checkpoint:"+row["point"] if row["return_phase"]=="checkpoint" else "formal"
        if row["reviews"].get(stage):
            item.update(review_stage=stage,review_round=len(row["reviews"][stage]))
    row["history"].append(item)
    row["phase"] = "reserved"


def bind_native(row, observed):
    require(row["phase"]=="reserved","phase")
    authorized(row)
    capabilities()
    item = active(row)
    key = item["batch"]
    target = row["strategy"][key]
    require(isinstance(observed,dict) and set(observed)==set(target)|{
        "node","session","clean","resumable","available","authorized"}, "identity")
    require(observed["authorized"] is True, "authorization")
    require(observed["available"] is True, "capacity")
    require(observed["channel"]=="native" and all(observed[k]==v for k,v in target.items())
            and identifier(observed["node"]) and identifier(observed["session"])
            and type(observed["resumable"]) is bool, "identity")
    require(all({observed["node"],observed["session"]}.isdisjoint({p["node"],p["session"]})
                for p in reviewers(row)),"reviewer")
    old = row["owners"].get(key)
    if old:
        require(observed["clean"] is False and all(observed[k]==old[k] for k in ("node","session")), "session")
    else:
        require(observed["clean"] is True and all(observed["node"]!=p["node"] and observed["session"]!=p["session"]
                for p in [*row["owners"].values(),*row["retired"]]), "session")
    require(item["entered"]==source() and (item.get("retry") or dependencies(row)==item["dependencies"]), "source-changed")
    owner = dict(target,node=observed["node"],session=observed["session"])
    row["owners"][key] = dict(owner,resumable=observed["resumable"])
    if key in row["released"]:
        row["released"].remove(key)
    item["owner"] = owner
    row["phase"] = "running"


def manage_node(row, event):
    key = event["batch"]
    old = row["owners"].get(key)
    require(old and old["node"]==event["node"], "session")
    if event["op"]=="release":
        require(row["phase"] not in ("running","stopping","cancelled") and key not in row["released"], "phase")
        require(old["resumable"] and event["restorable"] is True, "not-restorable")
        row["released"].append(key)
    else:
        authorized(row)
        require(row["phase"]=="reserved" and key==active(row)["batch"] and key in row["replace"]
                and event["stopped"] is True, "replacement")
        row["retired"].append(dict(row["owners"].pop(key),batch=key))


def resume(row, event):
    require(not row["issues"],"unresolved")
    if event["op"]=="retry":
        require(row["phase"] in ("blocked","waiting-host"), "phase")
        previous = active(row)
        require("external" not in previous or "owner" in previous,"session")
        if "work" in previous and not work_details(row)["red_complete"]:
            require(source(previous["work"]["tests"])==previous["work"]["production_before"],"ruling")
        if "external" in previous:
            record = sealed_worker(previous)
            if record["status"]=="needs_host_check" or (
                    "work" in previous and not work_details(row)["red_complete"]
                    and host_index(record)["hosts"]):
                results=require_host_results(record)
                if "work" in previous and any(r["status"]=="failed" for r in results.values()):
                    # Keep diagnosing in the same session. An intervening retry
                    # must not turn an actual gate failure into a text claim.
                    previous["work"]["indexed_red"]=True
        row.update(phase="pending",source=previous["stopped_at"])
        reserve(row, previous)
        if "external" in previous and record["status"]=="needs_host_check":
            active(row)["parent_index"]=issuance_stamp(record)
    else:
        route(row,event)


def progress(row):
    # A repair moves the working cursor, never the normal completion frontier.
    return row.get("return_index",row["index"])


def pause_if_late(row):
    if row.pop("late",False):
        row.update(phase="paused",resume=row["phase"],
                   paused_after=row["plan"]["batches"][progress(row)-1]["id"])


def boundary(row):
    key = step(row)["id"]
    row["index"] = row.pop("return_index",row["index"]+1)
    row["phase"] = "pending" if row["index"] < len(row["plan"]["batches"]) else "awaiting-review"
    if key in row["pause"]:
        row["pause"].remove(key)
        row["late"] = True
    pause_if_late(row)


def host_reds(row):
    for key in active(row).get("work",{}).get("issues",[]):
        red=row["findings"][key].get("red",{})
        if red.get("host"):
            yield red


def regressions(row,key):
    """Only the latest verified delivery sets a batch's standing host obligations."""
    index=row["deliveries"].get(key)
    return row["history"][index].get("regressions",{}) if index is not None else {}


def policy_digest(policy):
    return digest(json.dumps(policy,sort_keys=True,separators=(",",":")).encode())


def receipt_policy(checker,rid):
    with private(checker["stamp_file"](rid)) as seal:
        data=json.loads(seal.read(65537),object_pairs_hook=distinct)
    require(data["stamp"]==checker["stamp"](rid) and data["policy"],"gate-proof")
    return policy_digest(data["policy"])


def regression_policy(row,gate,owner=None):
    owners=row["deliveries"] if owner is None else [owner]
    hashes={regressions(row,b)[gate]["policy"] for b in owners if gate in regressions(row,b)}
    if owner is not None and active(row)["batch"]==owner:
        hashes.update(r["policy"] for r in host_reds(row) if r["command"]==gate)
    require(len(hashes)<=1,"host-policy")
    return next(iter(hashes),None)


def regression_origins(row,gate):
    return [row["history"][index]["dispatch"] for key,index in row["deliveries"].items()
            if gate in regressions(row,key)]


def requirements(row, final=False):
    plan = row["plan"]
    acceptance = plan["acceptance"]
    if final:
        due = set(acceptance)
        checks = set(plan["checks"]).union(*(b["checks"] for b in plan["batches"]))
        for key in row["deliveries"]:
            checks.update(regressions(row,key))
    else:
        current = step(row)
        due = set(current["owns"]+current["joint"])
        checks = set(current["checks"]).union(regressions(row,current["id"]))
        checks.update(red["command"] for red in host_reds(row))
        for prior in plan["batches"]:
            if prior["id"] in current["needs"] and set(prior["contracts"]).intersection(current["contracts"]):
                due.update(k for k in prior["owns"] if acceptance[k])
    automatic = {case for k in due for case in acceptance[k]}
    checks.update(row["cases"][case][0] for case in automatic)
    need=dict(checks=sorted(checks), manual=sorted(k for k in due if not acceptance[k]),
              cases={k:row["cases"][k] for k in sorted(automatic)})
    if final:
        need["host_origins"]={key:ids for key in sorted(checks) if (ids:=regression_origins(row,key))}
    return need


def origin_worker(row, key, origin):
    require(isinstance(origin,str) and re.fullmatch(r"[a-f0-9]{32}",origin),"origin")
    prior = next((row["history"][i] for i in row["deliveries"].values()
                  if row["history"][i]["dispatch"]==origin),None)
    require(prior and "external" in prior and key in prior["verified"]["checks"]
            and prior["verified"]["checks"][key]["host"], "origin")
    record = sealed_worker(prior)
    receipt=prior["verified"]["checks"][key]
    require(record["story"]==row["story"] and record["status"]=="done"
            and receipt["run"] in record["runs"], "origin")
    issuer=transfer_parent(record,row) if receipt["run"] in record.get("host_runs",[]) else record
    require(issuer["dispatch"]==receipt["dispatch"]
            and host_index(issuer)["hosts"][key][0]==receipt["run"],"origin")


def gate_scope(story, dispatch, key, origin=None):
    row,_ = load()
    anchor(row["story"])
    frozen(row)
    authorized(row)
    require(row["story"]==story,"wrong-story")
    final = row["phase"]=="final-checks"
    if final:
        require(row["final_dispatch"]==dispatch and source()==row["source"],"wrong-dispatch")
        origins=regression_origins(row,key)
        require(not origins or origin in origins,"origin")
        context = dict(story=story,batch=None,channel="final")
        if origin is not None:
            origin_worker(row,key,origin)
            context["origin"] = origin
            if origins:
                context["regression_policy"]=regression_policy(row,key)
    else:
        require(row["phase"]=="running" and active(row)["dispatch"]==dispatch
                and active(row)["owner"]["channel"]=="native" and origin is None,"wrong-dispatch")
        context = dict(story=story,batch=active(row)["batch"],channel="native")
    need = requirements(row,final)
    require(key in need["checks"],"missing-gates")
    context["requires_test"] = any(gate==key for gate,_ in need["cases"].values())
    return context


def manual_rows(data, expected):
    require(isinstance(data,dict) and set(data)==set(expected),"manual-proof")
    fields = {"entry","effect","counterexample","adjacent","reference","authorized"}
    for line in data.values():
        require(isinstance(line,dict) and set(line)==fields and line["authorized"] is True
                and all(label(line[k]) for k in fields-{"authorized"}),"manual-proof")


def attest(row,event,final=False):
    authorized(row)
    need = requirements(row,final)
    evidence = event["evidence"]
    require(isinstance(evidence,dict) and set(evidence)=={"manual","cases","runs"}
            and isinstance(evidence["runs"],list),"proof")
    manual_rows(evidence["manual"],need["manual"])
    item = None if final else active(row)
    cross = item and "external" in item
    runs = evidence["runs"]
    supplied = evidence["cases"]
    target = "final" if final else "external" if cross else "native"
    external = None
    loop = runpy.run_path(str(Path(__file__).with_name("task-loop.py")))
    try:
        if cross:
            require(not runs and supplied=={},"gate-proof")
            external = sealed_worker(item)
            if external.get("host_result"):
                transfer_parent(external,row)
            require(external["status"]=="done" and external["cases"]==need["cases"]
                    and all(i["outcome"]!="disputed" for i in external["issues"].values()),"gate-proof")
            for key in item.get("rulings",[]):
                expected="fixed" if row["rulings"][key]["decision"]=="repair" else "verified"
                require(external["issues"][key]["outcome"]==expected,"gate-proof")
            runs = external["runs"]
            supplied = sealed_proof(external).get("cases",{})
            for key in item.get("work",{}).get("issues",[]):
                issue=row["findings"][key]
                green=issue.get("green",{})
                if issue.get("red",{}).get("host") and green.get("dispatch")==item["dispatch"]:
                    host_green(row,external,issue,green)
        loop["validate_cases"](need["cases"],dict(cases=supplied))
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise ValueError("gate-proof" if cross else "case-proof") from exc
    records = {}
    try:
        require(len(runs)<=32 and len(runs)==len(set(runs)),"gate-proof")
        if runs or need["checks"]:
            checker = runpy.run_path(str(CHECKER))
            for rid in runs:
                record,code = checker["query"]("result",rid)
                key = record["check"]
                transferred = external and rid in external.get("host_runs",[])
                expected = external["parent"] if transferred else event["dispatch"]
                meta = record["batch"]
                require(not code and record["status"]=="passed" and not record["skip"]
                        and record["environment"] and key not in records and record["dispatch"]==expected
                        and meta["story"]==row["story"] and meta["channel"]==target
                        and meta["batch"]==(None if final else item["batch"]),"gate-proof")
                if final and key in need["host_origins"]:
                    require(meta.get("origin") in need["host_origins"][key],"gate-proof")
                policy=regression_policy(row,key,None if final else item["batch"])
                if policy:
                    require(record["host"] and receipt_policy(checker,rid)==policy,"gate-proof")
                if "origin" in meta:
                    require(final and record["host"] and meta.get("route")=="external","gate-proof")
                    origin_worker(row,key,meta["origin"])
                elif record["host"] and not cross:
                    require(meta.get("route")=="native","gate-proof")
                if transferred:
                    require(record["host"],"gate-proof")
                records[key] = record
            require(set(need["checks"])<=records.keys() and
                    set(records)==set(external["checks"] if cross else need["checks"]),"gate-proof")
            loop["verify_markers"].__globals__["C"] = checker
            loop["verify_markers"](need["cases"],records)
    except (OSError,ValueError,KeyError,TypeError,IndexError,subprocess.SubprocessError) as exc:
        raise ValueError("gate-proof") from exc
    snapshot = dict(kind="historical",source=source(),dispatch=event["dispatch"],channel=target,
                    checks={k:{f:v[f] for f in ("run","digest","host","count","source","dispatch","batch")}
                            for k,v in records.items()},cases=sorted(supplied),
                    manual={k:v["reference"] for k,v in evidence["manual"].items()},
                    assertions=dict(cases=supplied,manual=evidence["manual"]),
                    proof=digest(json.dumps([evidence,supplied],sort_keys=True).encode()))
    require(snapshot["source"]==(row["source"] if final else item["version"]), "source-changed")
    return snapshot


def new_final(row):
    # A new attempt invalidates live proof, not the evidence reviewed earlier.
    if "final" in row:
        previous=row.pop("final")
        row.setdefault("final_history",{})[previous["dispatch"]]=previous
    row.pop("final_evidence",None)
    row.update(phase="final-checks",final_dispatch=secrets.token_hex(16))


def final_verification(row,event):
    authorized(row)
    require(not row["issues"] and source()==row["source"], "source-changed")
    if event["op"] in ("final-retry","continue-final"):
        if event["op"]=="continue-final":
            require(event["authorized"] is True,"authorization")
            require(row["phase"]=="paused" and row.get("resume") in ("final-checks","review-pending","acceptance"),"phase")
            row.pop("resume")
        else:
            require(row["phase"] in ("final-checks","review-pending","acceptance"),"phase")
        new_final(row)
    elif event["op"]=="final-start":
        require(row["phase"]=="awaiting-review" and len(row["deliveries"])==len(row["plan"]["batches"]),"phase")
        require(not row["queue"],"unresolved")
        require(not stale_entries(row),"dependency")
        for batch,index in row["deliveries"].items():
            item = row["history"][index]
            require(item.get("verified") and not item["summary"]["gaps"],"gaps")
            require(all(row["deliveries"].get(k)==n for k,n in row["bindings"][batch].items()),"dependency")
        new_final(row)
    else:
        require(row["phase"]=="final-checks" and row["final_dispatch"]==event["dispatch"],"phase")
        result = attest(row,event,True)
        row.update(phase="review-pending",final=result,final_evidence=event["evidence"])


def current_final(row):
    require(source()==row["source"],"source-changed")
    event = dict(dispatch=row["final_dispatch"],evidence=row["final_evidence"])
    require(attest(row,event,True)==row["final"],"gate-proof")


def verify(row, event):
    item = active(row)
    require(source()==item["version"] and entry_version(item["summary"])==item["entry_version"],
            "source-changed")
    require(not row["issues"],"gate-proof")
    require(not item["summary"]["gaps"],"gaps")
    item["verified"] = attest(row,event)
    # Preserve the route even when the issue is later re-opened or replaced.
    gates=dict(regressions(row,item["batch"]))
    for red in host_reds(row):
        gates[red["command"]]={"host_only":red["host_only"],"policy":red["policy"]}
    if gates:
        item["regressions"]=gates
    row["deliveries"][item["batch"]] = len(row["history"])-1
    row["bindings"][item["batch"]] = dict(item["dependencies"])
    row["source"] = item["version"]
    if "work" in item:
        return close_work(row,item)
    point = step(row)["checkpoint"]
    following = row["plan"]["batches"][row["index"]+1:row["index"]+2]
    if point and (not following or following[0]["checkpoint"] != point):
        row.update(phase="checkpoint",point=point)
    else:
        boundary(row)


def worker_file(dispatch, suffix=""):
    require(re.fullmatch(r"[a-f0-9]{32}",dispatch), "wrong-dispatch")
    return Path(f"/tmp/task-worker-{dispatch}{suffix}")


def worker_read(dispatch):
    with private(worker_file(dispatch)) as handle:
        info = os.fstat(handle.fileno())
        raw = handle.read(65537)
        require(len(raw)<=65536, "worker-changed")
        stamp = digest(raw+f":{info.st_ino}:{info.st_ctime_ns}".encode())
        return json.loads(raw,object_pairs_hook=distinct),stamp


def valid_lock(record, opened=None):
    # A pathname is not a cancellation capability. Check both the dispatch
    # descriptor and the current owner-only single-link file.
    expected = record.get("lock_identity")
    if expected is None:
        return "story" not in record  # pre-batch v2 records
    try:
        with private(worker_file(record["dispatch"],".lock")) as live:
            for handle in (live,opened):
                if handle is not None:
                    info = os.fstat(handle.fileno())
                    if info.st_nlink!=1 or [info.st_dev,info.st_ino]!=expected:
                        return False
        return True
    except (OSError,ValueError):
        return False


def host_index(record):
    d = record["dispatch"]
    try:
        with private(worker_file(d,".issued")) as handle:
            raw = handle.read(32769)
            require(len(raw)<=32768 and os.fstat(handle.fileno()).st_ino==record["issued_inode"])
            data = json.loads(raw,object_pairs_hook=distinct)
        hosts = data["hosts"]
        require(data["dispatch"]==d and isinstance(hosts,dict) and hosts.keys()<=set(record["checks"]))
        for key in record["checks"]:
            require(re.fullmatch(r"[a-z][a-z0-9-]{0,47}",key))
            path = worker_file(d,".host-"+key)
            require((key in hosts)==os.path.lexists(path))
            if key in hosts:
                with private(path) as receipt:
                    info = os.fstat(receipt.fileno())
                    rid = receipt.read(17).decode("ascii")
                    require(re.fullmatch("[a-f0-9]{16}",rid)
                            and hosts[key]==[rid,info.st_ino,info.st_ctime_ns])
        return data
    except (ValueError,OSError,KeyError,TypeError,RecursionError) as exc:
        raise ValueError("host-result") from exc


def require_host_results(record):
    """Validate actual issuance, regardless of the client's stop label."""
    issued = host_index(record)["hosts"]
    if record["status"]=="needs_host_check":
        require(record["blocked_gate"] in issued, "host-result")
    results={}
    try:
        checker = runpy.run_path(str(CHECKER))
        require(len({claim[0] for claim in issued.values()})==len(issued))
        for key,(rid,_,_) in issued.items():
            item,_ = checker["query"]("result",rid)
            checker["validate_host_result"](record,key,item)
            results[key]=item
        return results
    except (KeyError,TypeError,OSError,ValueError,RecursionError,subprocess.SubprocessError) as exc:
        raise ValueError("host-result") from exc


def sealed_proof(record):
    try:
        with private(worker_file(record["dispatch"],".proof")) as handle:
            raw=handle.read(65537)
            require(len(raw)<=65536 and os.fstat(handle.fileno()).st_ino==record["proof_inode"]
                    and digest(raw)==record["proof_digest"])
            return json.loads(raw,object_pairs_hook=distinct)
    except (OSError,KeyError,ValueError,TypeError) as exc:
        raise ValueError("gate-proof") from exc


def sealed_worker(item):
    d = item["dispatch"]
    record, stamp = worker_read(d)
    require(valid_lock(record) and record.get("lock_identity")==item["external"]["lock_identity"]
            and record.get("issued_inode")==item["external"]["issued_inode"],"worker-changed")
    with private(worker_file(d,".seal")) as seal:
        require(os.fstat(seal.fileno()).st_ino==item["external"]["seal_inode"]
                and seal.read(65)==stamp.encode(), "worker-changed")
    require(record["dispatch"]==d and record["batch"]==item["batch"] and record["status"]!="running",
            "wrong-dispatch")
    host_index(record)
    if record.get("proof_digest") and any(i["outcome"]=="disputed" for i in record.get("issues",{}).values()):
        sealed_proof(record)
    return record


def issuance_stamp(record):
    data=host_index(record)
    info=worker_file(record["dispatch"],".issued").stat()
    require(info.st_ino==record["issued_inode"],"host-result")
    return digest(json.dumps([data,info.st_ino,info.st_ctime_ns],sort_keys=True).encode())


def transfer_parent(result,row=None):
    """Bind all returned host results to the sealed parent and frozen issuance.

    This establishes provenance only. Revalidation of live gates is separate:
    later batches can legitimately make historical results stale.
    """
    if row is None:
        row,_=load()
        anchor(row["story"])
        frozen(row)
    require(row["story"]==result["story"] and row["task"]==result["request"]["task"],"host-result")
    child=next((h for h in row["history"] if h["dispatch"]==result["dispatch"]),None)
    require(child and child["batch"]==result["batch"] and child.get("parent")==result["parent"]
            and child["external"]["seal_inode"]==result["seal_inode"],"host-result")
    item=next((h for h in row["history"] if h["dispatch"]==child["parent"]),None)
    require(item and item["batch"]==child["batch"],"host-result")
    prior=sealed_worker(item)
    require(prior["status"]=="needs_host_check" and prior["story"]==row["story"]
            and prior["request"]==result["request"] and prior["session"]==result["session"]
            and child.get("parent_index")==issuance_stamp(prior),"host-result")
    issued={key:claim[0] for key,claim in host_index(prior)["hosts"].items()}
    sent=result["host_result"]
    require(len(sent)==len(issued) and issued=={x["check"]:x["run"] for x in sent}
            and prior["blocked_gate"] in issued
            and result["host_runs"]==[x["run"] for x in sent if x["status"]=="passed"],"host-result")
    return prior


def external_plan(a, checks):
    row = compare((a.story,a.revision))
    frozen(row)
    authorized(row)
    require(row["phase"]=="reserved" and row["task"]==a.task and step(row)["id"]==a.batch,"batch-state")
    target = dict(channel="external",client=a.client,model=a.model,effort=a.effort)
    require(row["strategy"][a.batch]==target,"identity")
    item = active(row)
    require(item["entered"]==source() and (item.get("retry") or dependencies(row)==item["dependencies"]),
            "source-changed")
    require(set(requirements(row)["checks"])<=set(checks), "missing-gates")
    local=set(a.host_only.split(",")) if a.host_only else set()
    require(all(red["command"] in local for red in host_reds(row) if red["host_only"])
            and all(key in local for key,rule in regressions(row,a.batch).items() if rule["host_only"]),"missing-gates")
    require(not os.path.lexists(worker_file(item["dispatch"],".lock")), "already-started")
    if "parent" in item:
        previous = next(i for i in row["history"] if i["dispatch"]==item["parent"])
        old = sealed_worker(previous)
        require(old["story"]==a.story and old["batch"]==a.batch and old["session"]
                and a.resume==old["session"] and a.record==old["record"]
                and row["owners"][a.batch]["session"]==a.resume,"session")
        if old["status"]=="needs_host_check":
            require(item.get("parent_index")==issuance_stamp(old) and a.host_run
                    and len(a.host_run)==len(set(a.host_run)), "host-result")
    else:
        require(not a.resume and a.batch not in row["owners"], "session")
    return row


def external_begin(row, record, revision):
    # Caller holds the project worker lock. Never try to acquire it twice.
    item = active(row)
    require(item["dispatch"]==record["dispatch"] and item["entered"]==source(), "source-changed")
    frozen(row)
    require(valid_lock(record),"worker-changed")
    item["external"] = {k:record[k] for k in ("seal_inode","lock_identity","issued_inode","usage_authorized")}
    row["phase"] = "running"
    return save(row,(row["story"],revision))


def external_host(record):
    row,_ = load()
    anchor(row["story"])
    frozen(row)
    authorized(row)
    require(valid_lock(record) and row["story"]==record["story"] and active(row)["dispatch"]==record["dispatch"]
            and row["phase"] in ("running","waiting-host"),"wrong-dispatch")
    if record["status"]!="running":
        require(sealed_worker(active(row))==record, "worker-changed")
    return row


def collect(row,event):
    item = active(row)
    require(row["phase"]=="running" and "external" in item, "phase")
    result = sealed_worker(item)
    require(result["story"]==row["story"] and result["request"]["task"]==row["task"],"wrong-dispatch")
    status = result["status"]
    require(status in ("done","blocked","needs_host_check","error"), "worker-changed")
    require(result["batch_source"]==source(),"source-changed")
    if not work_details(row)["red_complete"]:
        require(source(item["work"]["tests"])==item["work"]["production_before"],"ruling")
    # An invalid first submission is not a sealed objection. Remember the
    # requested IDs for the original session without opening an adjudication.
    if status=="error" and not result.get("proof_digest") and result["issue_ids"]:
        item["required_issues"]=result["issue_ids"]
    disputed=[key for key,outcome in result.get("issues",{}).items() if outcome["outcome"]=="disputed"]
    if disputed and result.get("proof_digest"):
        proof=sealed_proof(result)
        for key in disputed:
            row["issues"][key]=dict(batch=item["batch"],dispatch=item["dispatch"],status="disputed",
                                    basis=proof["issues"][key]["basis"][:512])
    if status!="error" or (result.get("verification")=="client" and result["reason"]!="client-identity"):
        owner = dict(row["strategy"][item["batch"]],node=item["dispatch"],session=result["session"])
        old = row["owners"].get(item["batch"])
        require(result.get("verification")=="client" and owner["session"] and
                (old["session"]==owner["session"] if old else all(
                    x["session"]!=owner["session"] for x in [*row["owners"].values(),*row["retired"]])),
                "session")
        item["owner"] = row["owners"][item["batch"]] = old or owner
    item["worker_status"] = status
    objections=set(item.get("work",{}).get("issues",[])).intersection(row["issues"])
    if status=="done" and objections and not work_details(row)["red_complete"]:
        # A reasoned challenge is a stop, never a delivery without red proof.
        item["stopped_at"]=result["batch_source"]
        row["phase"]="blocked"
        pause_if_late(row)
    elif status=="done":
        report(row,event["summary"])
        require(item["version"]==result["batch_source"],"source-changed")
    else:
        require(event["summary"] is None,"summary")
        item["stopped_at"] = result["batch_source"]
        row["phase"] = "waiting-host" if status=="needs_host_check" else "blocked"
        pause_if_late(row)


def report(row, summary):
    require(work_details(row)["red_complete"],"missing-red")
    entry = entry_version(summary)
    require(set(summary["impact"]) <= set(step(row)["contracts"]), "summary")
    active(row).update(summary=summary, entry_version=entry, version=source(), contracts=step(row)["contracts"])
    row["phase"] = "reported"


REVIEW_FIELDS = {
    "review-start":{"reviewer"}, "review-finish":{"review","six","findings","confirmed"},
    "register":{"finding","basis"}, "escalate":{"dispatch","finding","basis"}, "rule":{"issue","decision","basis"},
    "adjudicate":{"issue","decision","text","basis"},
    "dispute":{"dispatch","issue","basis"}, "verified":{"dispatch","issue","basis"},
    "red":{"dispatch","issue","case","command","assertion","exit","evidence","untouched"},
    "green":{"dispatch","issue","case","command","exit","evidence","regression"},
    "accept":{"confirmed","reference"}}


def review_snapshot():
    script = REVIEW/"scripts/review-state.sh"
    require(script.is_file(), "missing-review-skill")
    state = subprocess.run(["bash",str(script)],check=True,capture_output=True,timeout=90).stdout.strip()
    require(re.fullmatch(rb"STATE=(?:[a-f0-9]{40}|[a-f0-9]{64})",state),"snapshot")
    return state.decode()


def reviewers(row):
    return [r["reviewer"] for rounds in row["reviews"].values() for r in rounds]


def review_start(row,who):
    require(row["phase"] in ("checkpoint","review-pending") and not row["issues"] and not row["queue"],"phase")
    formal = row["phase"]=="review-pending"
    stage = "formal" if formal else "checkpoint:"+row["point"]
    past = row["reviews"].setdefault(stage,[])
    require(len(past)<(5 if formal else 2),"round-limit")
    # Use full review every round. A fresh identity cannot inherit observations.
    require(isinstance(who,dict) and set(who)=={"node","session","effort","readonly","clean"}
            and identifier(who["node"]) and identifier(who["session"]) and who["effort"]=="high"
            and who["readonly"] is True and type(who["clean"]) is bool,"reviewer")
    pair = {who["node"],who["session"]}
    same = past and all(who[k]==past[-1]["reviewer"][k] for k in ("node","session"))
    if not same:
        require(who["clean"] and all(pair.isdisjoint({p["node"],p["session"]}) for p in
                [*row["owners"].values(),*row["retired"],*reviewers(row)]),"reviewer")
    require(source()==row["source"],"source-changed")
    if formal:
        current_final(row)
    batches=row["plan"]["batches"]
    scope={b["id"] for b in batches if formal or b["checkpoint"]==row["point"]}
    for b in reversed(batches):
        if b["id"] in scope:
            scope.update(b["needs"])
    require(scope<=row["deliveries"].keys() and scope.isdisjoint(stale_entries(row)),"dependency")
    row.update(phase="reviewing",reviewing=dict(id=secrets.token_hex(16),stage=stage,
               reviewer=who,round=len(past)+1,mode="full",source=row["source"],before=review_snapshot(),
               scope=[b["id"] for b in batches if b["id"] in scope],pending=sorted(row["confirm"])))
    if formal:
        row["reviewing"].update(final_dispatch=row["final_dispatch"],final_proof=row["final"]["proof"])


def finding(row,data,stage):
    require(isinstance(data,dict) and set(data)-{"tests"}=={"id","root","text","owner","first","severity",
            "cause","logic","affected","evidence"},"finding")
    key=data["id"]
    require(identifier(key) and len(key)<=32 and identifier(data["root"]) and label(data["text"])
            and data["owner"] in row["deliveries"] and (data["first"] is None or data["first"] in row["deliveries"])
            and data["severity"] in ("must","blocker") and type(data["logic"]) is bool
            and data["cause"] in ("missed","incomplete","introduced","evidence","unknown")
            and ids(data["affected"])<=row["deliveries"].keys() and label(data["evidence"]),"finding")
    tests=data.get("tests",[])
    require(isinstance(tests,list) and len(tests)<=32 and all(
            label(p) and not Path(p).is_absolute() and (ROOT/p).resolve()==ROOT/p
            and not set(Path(p).parts).intersection({".git",".."})
            and p not in (row["task"],".agents/task-check.json")
            and p!=row["history"][row["deliveries"][data["owner"]]]["summary"]["entry"]
            for p in tests),"tests")
    original=row["findings"].get(key)
    if original:
        require(original["root"]==data["root"] and original["owner"]==data["owner"]
                and original["text"]==data["text"],"finding")
        row["finding_history"].append(original)
    row["findings"][key]=dict(data,stage=stage,source=row["source"])
    row["issues"][key]=dict(status="pending",batch=data["owner"])


def after_corrections(row):
    if row["issues"]:
        row["phase"]="decision"
    elif row["queue"]:
        row["phase"]="correction"
    else:
        row["phase"]=row.pop("return_phase")
    pause_if_late(row)


def rule(row,key,decision,basis):
    require(key in row["issues"] and row["issues"][key]["status"]=="pending"
            and decision in ("repair","dismiss") and label(basis),"ruling")
    item=row["findings"][key]
    item.update(decision=decision,basis=basis)
    if decision=="repair":
        job=row["queue"].setdefault(item["owner"],dict(kind="repair",issues=[]))
        job["kind"]="repair"
        job["issues"].append(key)
    row["issues"].pop(key)
    row["confirm"].append(key)
    after_corrections(row)


def review_finish(row,event):
    require(row["phase"]=="reviewing" and row["reviewing"]["id"]==event["review"],"phase")
    review=row["reviewing"]
    require(source()==review["source"]==row["source"],"source-changed")
    stage=review["stage"]
    formal=stage=="formal"
    if formal:
        current_final(row)
    six=event["six"]
    confirmed=event["confirmed"]
    findings=event["findings"]
    require(isinstance(six,dict) and set(six)=={"wiring","resources","boundaries","tests","evidence","readonly"}
            and all(map(label,six.values())) and isinstance(confirmed,dict) and set(confirmed)==set(review["pending"])
            and all(map(label,confirmed.values())) and isinstance(findings,list) and len(findings)<=32,"review-proof")
    for item in findings:
        finding(row,item,stage)
    require(len(findings)==len({f["id"] for f in findings}),"finding")
    after=review_snapshot()
    require(after==review["before"] and source()==row["source"],"snapshot")
    review.update(after=after,six=six,confirmed=confirmed,findings=findings)
    row.pop("reviewing")
    history=row["reviews"][stage]
    def blockers(items):
        return {(k,f[k]) for f in items if f["severity"]=="blocker" for k in ("id","root","text")}
    repeated=bool(history) and blockers(history[-1]["findings"]).intersection(blockers(findings))
    history.append(review)
    row["confirm"]=[]
    if findings:
        if repeated or len(history)>=(5 if formal else 2):
            row.update(phase="halted",reason="repeat-blocker" if repeated else "round-limit")
            return
        row.update(phase="decision",return_phase="awaiting-review" if formal else "checkpoint")
        pause_if_late(row)
    elif formal:
        row["phase"]="acceptance"
        pause_if_late(row)
    else:
        row.pop("point")
        boundary(row)


def work_details(row):
    item=active(row)
    job=item.get("work",{})
    assignments=[row["findings"][key] for key in job.get("issues",[])]
    dismissed={key for key in item.get("rulings",[]) if row["rulings"][key]["decision"]=="dismiss"}
    return dict(kind=job.get("kind","implementation"),indexed_red=job.get("indexed_red",False),
                required_issues=item.get("required_issues",[]),issues=[{
                k:v for k,v in f.items() if k in ("id","text","owner","basis","affected","logic","red","tests")}
                for f in assignments],red_complete=all(not f["logic"] or "red" in f or f["id"] in dismissed for f in assignments),
                rulings={k:row["rulings"][k] for k in item.get("rulings",[])})


def test_versions(issue):
    return {name:version(ROOT/name)[0] for name in issue.get("tests",[]) if (ROOT/name).is_file()}


def log_contains(log, assertion):
    # Skip the logged argv and bound memory even on long output lines.
    while part:=log.readline(65536):
        if part.endswith(b"\n"):
            break
    tail=b""
    while chunk:=log.read(65536):
        if assertion in tail+chunk:
            return True
        tail=chunk[-len(assertion):]
    return False


def issued_gate(row,dispatch,key,rid):
    owner=next((h for h in row["history"] if h["dispatch"]==dispatch),None)
    require(owner and owner["batch"]==active(row)["batch"])
    record=sealed_worker(owner)
    receipt=host_index(record)["hosts"].get(key)
    require(record["story"]==row["story"] and receipt and receipt[0]==rid)
    checker=runpy.run_path(str(CHECKER))
    check=checker["query"]("result",rid)[0]
    checker["validate_host_result"](record,key,check)
    return check


def host_green(row,result,issue,event):
    """Recheck both issued receipts at green registration and at delivery."""
    red=issue["red"]
    key=red["command"]
    rid=event["evidence"]
    require(result["status"]=="done" and result["issues"][issue["id"]]["check"]==key
            and rid in result["runs"] and test_versions(issue)==red["tests"])
    dispatch=result["dispatch"]
    if rid in result.get("host_runs",[]):
        dispatch=result["parent"]
        require(dispatch==active(row)["parent"])
    old=issued_gate(row,red["dispatch"],key,red["evidence"])
    current=issued_gate(row,dispatch,key,rid)
    require(old["status"]=="failed" and old["digest"]==red["log_digest"]
            and current["environment"]==old["environment"] and current["source"]==result["source"]
            and current["status"]=="passed" and not current["skip"])


def cross_red(job,event):
    """A host receipt can never be replaced with a free-form assertion."""
    record=sealed_worker(job)
    issued=require_host_results(record)
    key,rid=event["command"],event["evidence"]
    checker=runpy.run_path(str(CHECKER))
    try:
        if key in issued:
            check=issued[key]
            require(check["run"]==rid)
        else:
            # With both local and host failures, use the local run itself
            # to distinguish an independent failure from a relabelled one.
            local=checker["config"]()[0].get(key)
            require(key not in record["host_only"] and (not local or local["kind"]!="external"))
            indexed=job["work"].get("indexed_red") or bool(issued)
            if not indexed and not re.fullmatch("[a-f0-9]{16}",rid):
                return {}
            require(local and key in record["checks"])
            check=checker["query"]("result",rid)[0]
            require(not check["host"] and check["check"]==key and check["dispatch"]==job["dispatch"]
                    and check["started_ns"]>=record["started_ns"] and check["source"]==record["source"]
                    and check["batch"]==dict(story=record["story"],batch=job["batch"],channel="external")
                    and check["environment"] and check["environment"]==checker["environment"](local))
        require(check["status"]=="failed" and check["reason"]=="command" and not check["timeout"]
                and check["exit"]==event["exit"]>0)  # negative means killed by signal
        with private(Path(check["log"])) as log:
            require(os.fstat(log.fileno()).st_ino==check["inode"]
                    and log_contains(log,event["assertion"].encode())
                    and checker["digest_log"](log)==check["digest"])
        receipt=dict(host=check["host"],host_only=key in record["host_only"],log_digest=check["digest"])
        if check["host"]:
            receipt["policy"]=receipt_policy(checker,rid)
        return receipt
    except (KeyError,TypeError,OSError,ValueError,RecursionError,subprocess.SubprocessError) as exc:
        raise ValueError("red") from exc


def red_green(row,event):
    job=active(row)
    key=event["issue"]
    require(event["dispatch"]==job["dispatch"] and key in job.get("work",{}).get("issues",[])
            and row["findings"][key]["logic"],"wrong-dispatch")
    issue=row["findings"][key]
    require(all(label(event[k]) for k in ("command","case","evidence")) and type(event["exit"]) is int,"proof")
    if event["op"]=="red":
        require("red" not in issue and row["phase"] in ("running","blocked","waiting-host")
                and ("external" not in job or row["phase"]!="running")
                and event["untouched"] is True and label(event["assertion"]) and event["exit"]!=0,"red")
        original=row["history"][row["deliveries"][job["batch"]]]
        require(entry_version(original["summary"])==job["work"]["entry_before"]
                and source(job["work"]["tests"])==job["work"]["production_before"],"red")
        if row["phase"]!="running":
            require(source()==job["stopped_at"],"source-changed")
        receipt=cross_red(job,event) if "external" in job else {}
        issue["red"]=dict(event,version=source(),tests=test_versions(issue),**receipt)
    else:
        require(row["phase"]=="reported" and "red" in issue and label(event["regression"])
                and event["case"]==issue["red"]["case"] and event["command"]==issue["red"]["command"]
                and event["exit"]==0 and source()==job["version"]!=issue["red"]["version"],"green")
        if "external" in job:
            result=sealed_worker(job)
            require(result["issues"][key]["outcome"]=="fixed"
                    and sealed_proof(result)["issues"][key]["case"]==event["case"],"green")
            if issue["red"].get("host"):
                try:
                    host_green(row,result,issue,event)
                except (ValueError,KeyError,OSError,TypeError,subprocess.SubprocessError) as exc:
                    raise ValueError("green") from exc
        issue["green"]=dict(event,version=job["version"],tests=test_versions(issue))


def review_event(row,event):
    authorized(row)
    op=event["op"]
    require(set(event)=={"op",*REVIEW_FIELDS[op]},"event")
    if op=="review-start":
        review_start(row,event["reviewer"])
    elif op=="review-finish":
        review_finish(row,event)
    elif op in ("register","escalate"):
        require(not row["issues"] and source()==row["source"],"source-changed")
        if op=="escalate":
            current=active(row)
            require(row["phase"]=="blocked" and event["dispatch"]==current["dispatch"]
                    and "owner" in current and not current.get("edited")
                    and current["stopped_at"]==current["entered"],"phase")
            if "external" in current:
                sealed_worker(current)
            retest="work" in current
            require(not retest or current["work"]["kind"]=="retest","phase")
            prior={b["id"] for b in row["plan"]["batches"][:row["index"]+int(retest)]}
            require(event["finding"]["owner"] in prior,"route")
            if retest:
                row["queue"][current["batch"]]["parent"]=current["dispatch"]
                row["index"]=row.pop("return_index")
            else:
                require(not row["queue"] and "suspended" not in row,"phase")
                row.update(suspended=dict(index=len(row["history"])-1,issue=event["finding"]["id"]),
                           return_phase="pending")
        else:
            require(row["phase"] in ("pending","awaiting-review","final-checks","review-pending","acceptance")
                    and not row["queue"],"phase")
            row["return_phase"]="pending" if row["phase"]=="pending" else "awaiting-review"
        finding(row,event["finding"],"coordinator")
        if row["phase"] in ("final-checks","review-pending","acceptance"):
            row["findings"][event["finding"]["id"]]["final_dispatch"]=row["final_dispatch"]
        rule(row,event["finding"]["id"],"repair",event["basis"])
    elif op=="rule":
        require(row["phase"]=="decision","phase")
        rule(row,event["issue"],event["decision"],event["basis"])
    elif op in ("dispute","verified"):
        item=active(row)
        key=event["issue"]
        require("external" not in item and item["dispatch"]==event["dispatch"]
                and key in item.get("work",{}).get("issues",[]) and label(event["basis"]),"ruling")
        if op=="dispute":
            require(row["phase"] in ("running","blocked") and key not in row["issues"]
                    and source(item["work"]["tests"])==item["work"]["production_before"],"ruling")
            row["issues"][key]=dict(batch=item["batch"],dispatch=item["dispatch"],
                                    status="disputed",basis=event["basis"])
            item["stopped_at"]=source()
            row["phase"]="blocked"
            pause_if_late(row)
        else:
            require(row["phase"]=="reported" and key in item.get("rulings",[])
                    and row["rulings"][key]["decision"]=="dismiss" and source()==item["version"],"ruling")
            row["findings"][key]["verified"]=dict(event,version=item["version"])
    elif op=="adjudicate":
        key=event["issue"]
        dispute=row["issues"].get(key)
        require(row["phase"] in ("reported","blocked") and dispute and dispute["status"]=="disputed"
                and event["decision"] in ("dismiss","repair") and label(event["text"]) and label(event["basis"]),"ruling")
        if "external" in active(row):
            require(sealed_worker(active(row))["dispatch"]==dispute["dispatch"],"wrong-dispatch")
        if key in row["rulings"]:
            row.setdefault("ruling_history",[]).append(row["rulings"][key])
        row["rulings"][key]=dict(event,dispatch=dispute["dispatch"],objection=dispute.get("basis"))
        row["issues"].pop(key)
        active(row).setdefault("rulings",[]).append(key)
        if key not in row["confirm"]:
            row["confirm"].append(key)
    elif op in ("red","green"):
        red_green(row,event)
    elif op=="accept":
        require(row["phase"]=="acceptance" and event["confirmed"] is True and label(event["reference"]),"confirmation")
        current_final(row)
        row.update(phase="accepted",confirmation=event["reference"])


REFRESHABLE = ("pending","checkpoint","awaiting-review","correction")


def stale_entries(row):
    """Compare only delivered entry points. Never advance the source baseline."""
    stale=[]
    for key,index in row["deliveries"].items():
        delivered=row["history"][index]
        try:
            if entry_version(delivered["summary"])==delivered["entry_version"]:
                continue
        except (OSError,ValueError):
            pass
        stale.append(key)
    return stale


def refresh(row):
    authorized(row)
    require(row["phase"] in REFRESHABLE and not row["issues"],"phase")
    require(source()==row["source"],"source-changed")
    dirty=set(stale_entries(row))
    require(dirty,"dependency")
    # Plan order is topological. Recheck all affected delivered consumers once
    # and preserve any already assigned repair, parent and review destination.
    for batch in row["plan"]["batches"]:
        key=batch["id"]
        if key in row["deliveries"] and (key in dirty or dirty.intersection(batch["needs"])):
            dirty.add(key)
            row["queue"].setdefault(key,dict(kind="retest",issues=[]))
    if row["phase"]!="correction":
        row.update(return_phase=row["phase"],phase="correction")
    require(source()==row["source"],"source-changed")


def route(row,event):
    key=event["batch"]
    require(row["phase"]=="correction" and key in row["queue"],"unassigned")
    first=next(b["id"] for b in row["plan"]["batches"] if b["id"] in row["queue"])
    job=row["queue"][key]
    require(first==key and job["kind"]==event["op"] and (event["op"]=="retest"
            or event["issue"] in job["issues"]),"route")
    row["return_index"]=row["index"]
    row["index"]=next(i for i,b in enumerate(row["plan"]["batches"]) if b["id"]==key)
    row["phase"]="pending"
    previous=row["history"][row["deliveries"][key]]
    reserve(row,previous,event.get("issue","retest"))
    if "parent" in job:
        active(row)["parent"]=job["parent"]
        prior=next(h for h in row["history"] if h["dispatch"]==job["parent"])
        carry_issues(active(row),prior)
    tests=sorted({p for k in job["issues"] for p in row["findings"][k].get("tests",[])})
    active(row)["work"]=dict(job,entry_before=entry_version(previous["summary"]),
                             tests=tests,production_before=source(tests))


def close_work(row,item):
    key=item["batch"]
    job=row["queue"].pop(key)
    for issue_id in job["issues"]:
        issue=row["findings"][issue_id]
        dismissed=issue_id in item.get("rulings",[]) and row["rulings"][issue_id]["decision"]=="dismiss"
        if dismissed and "external" not in item:
            require(issue.get("verified",{}).get("dispatch")==item["dispatch"],"missing-verification")
        require(dismissed or not issue["logic"] or issue.get("green",{}).get("dispatch")==item["dispatch"],"missing-green")
        issue["delivery"]=item["dispatch"]
    changed=item["version"]!=item["entered"] or item.get("edited",False)
    require(job["kind"]!="retest" or not changed,"retest-changed")
    index=row.pop("return_index")
    row["index"]=index
    affected={b for i in job["issues"] for b in row["findings"][i]["affected"]}
    if changed:
        affected.add(key)
        affected.update(b["id"] for b in row["plan"]["batches"]
                        if set(b["contracts"]).intersection(item["summary"]["impact"]))
    for batch in row["plan"]["batches"]:
        target=batch["id"]
        if target not in row["deliveries"] or target==key:
            continue
        downstream=row["bindings"][target]
        if target in affected or affected.intersection(downstream):
            affected.add(target)
            row["queue"].setdefault(target,dict(kind="retest",issues=[]))
        elif key in downstream:
            # Keep the actual receipt intact and refresh only the live binding.
            downstream[key]=row["deliveries"][key]
    after_corrections(row)


def update(row, event):
    op, phase = event["op"], row["phase"]
    require(phase not in ("accepted","cancelled") or op=="clean","phase" if phase=="cancelled" else "terminal")
    if op in REVIEW_FIELDS:
        return review_event(row,event)
    fields = {"continue-final":("authorized",),"final-start":(),"final-retry":(),"final":("dispatch","evidence"),"collect":("dispatch","summary"),
              "strategy":("default","overrides","replace"), "native":("dispatch","observed"),
              "return":("dispatch","issue"), "retry":("dispatch",), "repair":("batch","issue"), "retest":("batch",), "revoke":(),
              "release":("batch","node","restorable"), "replace":("batch","node","stopped"),
              "refresh":(), "next":(), "pause":("after",), "continue":(), "stop":(), "stopped":("dispatch",),
              "cancel":(), "clean":(), "deliver":("batch","dispatch","summary"),
              "verify":("dispatch","evidence"), "block":("dispatch",), "host":("dispatch",)}
    require(op in fields and set(event)=={"op",*fields[op]}, "event")
    if op in ("final-start","final-retry","continue-final","final"):
        return final_verification(row,event)
    if "dispatch" in event:
        require(row["history"] and active(row)["dispatch"]==event["dispatch"]
                and event.get("batch",active(row)["batch"])==active(row)["batch"], "wrong-dispatch")
    if op in ("deliver","block","host"):
        require("external" not in active(row),"phase")
    if op=="collect":
        collect(row,event)
    elif op=="strategy":
        strategy(row,event)
    elif op=="native":
        bind_native(row,event["observed"])
    elif op in ("retry","repair","retest"):
        resume(row,event)
    elif op in ("release","replace"):
        manage_node(row,event)
    elif op=="revoke":
        require("strategy" in row and phase!="cancelled","phase")
        row["revoked"] = True
        if phase in ("final-checks","review-pending","acceptance"):
            row["phase"] = "revoked"
        if phase=="running":
            row["phase"] = "stopping"
    elif op=="refresh":
        refresh(row)
    elif op=="next":
        reserve(row)
        if "suspended" in row:
            # Resume the interrupted implementation using its session only.
            # The normal reserve above rebuilt dependencies from new deliveries.
            held=row.pop("suspended")
            old=row["history"][held["index"]]
            require(old["batch"]==active(row)["batch"],"route")
            if "external" in old:
                sealed_worker(old)
            entries={h["summary"]["entry"] for h in row["history"][held["index"]+1:] if "summary" in h}
            carry_issues(active(row),old)
            active(row).update(parent=old["dispatch"],delta={"from":old["stopped_at"],"to":row["source"],
                                 "issue":held["issue"],"changed":sorted(entries)})
    elif op=="pause":
        names = [b["id"] for b in row["plan"]["batches"]]
        key = event["after"]
        require(key in names and phase not in ("paused","cancelled","stopping"), "pause")
        if names.index(key) < progress(row):
            row["late"] = True
            if phase in ("pending","awaiting-review","reserved","blocked","waiting-host","final-checks","review-pending","acceptance","correction","decision"):
                pause_if_late(row)
        elif key not in row["pause"]:
            row["pause"].append(key)
    elif op=="continue":
        require(phase=="paused", "phase")
        require(not row.get("revoked"),"authorization")
        row["phase"] = row.pop("resume")
    elif op=="stop":
        require(phase not in ("cancelled","paused","stopping"), "phase")
        if phase=="running":
            row["phase"] = "stopping"
        else:
            row.update(phase="paused",resume=phase)
    elif op=="stopped":
        require(phase=="stopping", "phase")
        active(row)["stopped_at"] = source()
        row.update(phase="paused",resume="blocked")
        if row.pop("late",False):
            row["paused_after"] = row["plan"]["batches"][progress(row)-1]["id"]
    elif op=="cancel":
        require(phase not in ("running","stopping"), "writer-unknown")
        row["phase"] = "cancelled"
    elif op=="clean":
        require(phase in ("cancelled","accepted"), "phase")
    elif op in ("block","host"):
        require(phase=="running", "phase")
        active(row)["stopped_at"] = source()
        active(row)["wait_host"]=op=="host"
        row["phase"] = "blocked" if op=="block" else "waiting-host"
        pause_if_late(row)
    elif op=="deliver":
        require(phase=="running", "phase")
        report(row,event["summary"])
    elif op=="return":
        require(phase=="reported" and identifier(event["issue"]), "phase")
        item = active(row)
        require(source()==item["version"], "source-changed")
        item.update(returned=event["issue"],stopped_at=item["version"])
        if "delta" not in item:
            item["delta"] = {"issue":event["issue"],"from":item["version"],"to":item["version"],
                             "changed":[item["summary"]["entry"]]}
        else:
            item["delta"]["returned"] = event["issue"]
        row["phase"] = "blocked"
        pause_if_late(row)
    elif op=="verify":
        require(phase=="reported", "phase")
        verify(row,event)


def view(row, revision):
    result = dict(story=row["story"],revision=revision,phase=row["phase"],count=len(row["history"]),
                  pause=row["pause"])
    if row["index"] < len(row["plan"]["batches"]):
        result["batch"] = step(row)["id"]
    if row["history"]:
        result["dispatch"] = active(row)["dispatch"]
    if row["phase"]=="running":
        item = active(row)
        result.update(dependencies=handoff(row,item["dependencies"]),owner=item.get("owner"))
        if "delta" in item:
            result["delta"] = item["delta"]
    if row["phase"]=="reserved":
        result["target"] = row["strategy"][result["batch"]]
        result["expected"] = row["owners"].get(result["batch"])
    if row["phase"] in ("running","reserved","reported"):
        result["required"] = requirements(row)
    if row["phase"] in REFRESHABLE:
        result["stale_entries"]=stale_entries(row)
    result["rounds"]={k:len(v) for k,v in row["reviews"].items()}
    result["queue"]={k:v["kind"] for k,v in row["queue"].items()}
    result["unresolved"]=sorted(row["issues"])
    if row["phase"]=="reviewing":
        result["reviewing"]=row["reviewing"]
    if row["phase"]=="halted":
        result["reason"]=row["reason"]
    if row["phase"] in ("reserved","running","reported"):
        result["work"]=work_details(row)
    if row["phase"] in ("final-checks","review-pending","acceptance"):
        result.update(dispatch=row["final_dispatch"],required=requirements(row,True))
        if row["phase"] in ("review-pending","acceptance"):
            current_final(row)
            result["verification"]="checked" if row["final"]["checks"] else "manual"
    if row["phase"]=="paused":
        result["paused_after"] = row.get("paused_after")
    return result


def transaction(action, task, expected, event):
    with private(LOCK,create=True) as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        row = compare(expected)
        safety = action=="apply" and (event["op"] in SAFETY or (event["op"]=="pause" and row["phase"] in ("final-checks","review-pending","acceptance")))
        if action=="start":
            row = start(task)
        else:
            if not safety:
                frozen(row)
            if action=="show":
                return view(row,expected[1])
            if action=="history-final":
                proof=row.get("final_history",{}).get(event,row.get("final"))
                require(proof and proof["dispatch"]==event,"wrong-dispatch")
                return proof
            if action=="history":
                require(event in row["deliveries"],"batch")
                return row["history"][row["deliveries"][event]]["verified"]
            update(row,event)
            if event["op"]=="clean":
                compare(expected)
                STATE.unlink()
                ANCHOR.unlink()
                return {"phase":"cleaned"}
        if not safety:
            frozen(row)
        result = view(row,None)
        result["revision"] = save(row,expected,safety)
        return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action",required=True)
    commands.add_parser("capabilities").add_argument("--external",action="store_true")
    inspect = commands.add_parser("inspect")
    inspect.add_argument("task", nargs="?")
    inspect.add_argument("--main", action="store_true")
    commands.add_parser("start").add_argument("task")
    commands.add_parser("abandon").add_argument("story")
    for name in ("apply","show","history","history-final"):
        cmd = commands.add_parser(name)
        cmd.add_argument("story")
        cmd.add_argument("revision")
        if name in ("history","history-final"):
            cmd.add_argument("batch",metavar="dispatch" if name=="history-final" else "batch")
    args = parser.parse_args()
    try:
        if args.action=="capabilities":
            result=capabilities(args.external)
        elif args.action=="inspect":
            plan = read_plan(args.task) if args.task else None
            require(not plan or not args.main, "mode-conflict")
            result = dict(mode="multi", plan=plan) if plan else dict(mode="single")
        elif args.action=="start":
            result = transaction("start",args.task,None,None)
        else:
            event = getattr(args,"batch",None)
            if args.action in ("apply","abandon"):
                raw = sys.stdin.buffer.read(65537)
                require(len(raw)<=65536,"event")
                event = json.loads(raw,object_pairs_hook=distinct)
                require(isinstance(event,dict),"event")
            if args.action=="abandon":
                result = abandon(args.story,event)
            else:
                result = transaction(args.action,None,(args.story,args.revision),event)
        print(json.dumps(result))
        return 0
    except BlockingIOError:
        reason = "busy"
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError, TypeError, KeyError,
            IndexError, subprocess.SubprocessError):
        reason = "invalid-record"
    except ValueError as exc:
        reason = str(exc) or "invalid-record"
    print(reason,file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
