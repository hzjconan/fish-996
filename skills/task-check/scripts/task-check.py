"""Synchronous project checks. Trust the reviewed project and toolchain, never raw CLI commands."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import time

TASK_BATCH_PROTOCOL = 1
BATCH_SCRIPT = Path(__file__).absolute().parents[2]/"task-implement/scripts/task-batch.py"
ROOT = Path.cwd().resolve()
HERE = ROOT.stat()
PROJECT = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:24] + f"-{HERE.st_dev}-{HERE.st_ino}"
CONFIG = ROOT/".agents/task-check.json"
ENV = {k: os.environ[k] for k in (
    "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "CARGO_HOME", "RUSTUP_HOME",
    "CARGO_TARGET_DIR", "npm_config_cache", "DEVELOPER_DIR") if k in os.environ}
ID = r"[a-z][a-z0-9-]{0,47}"
PREFIX = r"[a-z][a-z0-9-]{0,30}-check"
GATE = r"[a-z][a-z0-9-]{0,31}(?: [a-z][a-z0-9-]{0,31})?"
ARG = r"[a-zA-Z0-9_.-]+(?:/[a-zA-Z0-9_.-]+)*"


def require(ok):
    if not ok:
        raise ValueError()


def distinct(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


def config_bytes():
    directory = os.open(CONFIG.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(CONFIG.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            require(stat.S_ISREG(os.fstat(fd).st_mode))
            raw = stream.read(65537)
            require(len(raw) <= 65536)
            return raw
    finally:
        os.close(directory)


def config(raw=None):
    cfg = json.loads(config_bytes() if raw is None else raw, object_pairs_hook=distinct)
    require(isinstance(cfg, dict) and set(cfg) <= {"checks", "log_prefix", "impact", "inputs", "covers", "review_reuse"})
    prefix = cfg.get("log_prefix", "task-check")
    require(re.fullmatch(PREFIX, prefix))
    checks = cfg["checks"]
    require(isinstance(checks, dict) and 1 <= len(checks) <= 32)
    for key, item in checks.items():
        require(re.fullmatch(ID, key) and isinstance(item, dict) and re.fullmatch(GATE, item["gate"]))
        if item["kind"] == "external":
            require(set(item) == {"gate", "kind"})
            continue
        inputs = item.get("reuse_inputs", [])
        require(isinstance(inputs, list) and len(inputs) <= 32)
        for name in inputs:
            require(re.fullmatch(ARG, name) and not {".", ".."}.intersection(name.split("/"))
                    and (ROOT/name).resolve() == ROOT/name)
        require(set(item)-{"reuse_inputs"} == {"gate", "kind", "argv", "timeout"} and item["kind"] in ("check", "test"))
        require(type(item["timeout"]) is int and 1 <= item["timeout"] <= 14400)
        argv = item["argv"]
        require(isinstance(argv, list) and 1 <= len(argv) <= 32)
        for arg in argv:
            require(isinstance(arg, str) and len(arg) <= 240 and re.fullmatch(ARG, arg))
            require(not {".", ".."}.intersection(arg.split("/")))
            require((ROOT/arg).resolve() == ROOT/arg)
        require(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]*", argv[0]))
        require(argv[0] not in ("docker", "docker-compose", "sudo", "doas", "su"))
        if argv[0] in ("bash", "sh", "zsh"):
            require(len(argv) >= 2 and not argv[1].startswith("-") and "/" in argv[1])
    impact = cfg.get("impact", {})
    require(isinstance(impact, dict) and len(impact) <= 128)
    for path, keys in impact.items():
        require(re.fullmatch(ARG, path.rstrip("/")) and not {"..", "."}.intersection(path.split("/"))
                and isinstance(keys, list) and keys and set(keys) <= checks.keys())
    local = {key for key, item in checks.items() if item["kind"] != "external"}
    for field in ("inputs", "covers"):
        mapping = cfg.get(field, {})
        require(isinstance(mapping, dict) and mapping.keys() <= local)
        for key, names in mapping.items():
            require(isinstance(names, list) and 1 <= len(names) <= 128 and len(set(names)) == len(names))
            if field == "covers":
                require(set(names) <= local - {key})
                require(checks[key]["kind"] == "test" or all(checks[n]["kind"] == "check" for n in names))
            else:
                for name in names:
                    require(isinstance(name, str) and len(name) <= 240 and re.fullmatch(ARG, name.removesuffix("/"))
                            and not {".", "..", ".git"}.intersection(name.lower().split("/")))
    if "review_reuse" in cfg:
        keys = cfg["review_reuse"]
        require(isinstance(keys, list) and keys and len(keys) == len(set(keys)))
        require(all(key in cfg.get("inputs", {}) and checks[key]["kind"] == "test" for key in keys))
    return checks, prefix


def git(*args):
    return subprocess.run(["git", *args], env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=15).stdout


def fingerprint():
    require(git("rev-parse", "--show-prefix") == b"\n")
    digest = hashlib.sha256(config_bytes())
    digest.update(git("rev-parse", "--revs-only", "HEAD"))
    digest.update(git("ls-files", "--stage", "-z"))
    for name in git("ls-files", "--cached", "--others", "--exclude-standard", "-z").split(b"\0"):
        if not name:
            continue
        digest.update(name+b"\0")
        try:
            info = os.lstat(name)
        except FileNotFoundError:
            digest.update(b"deleted")
        else:
            digest.update(str((info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
                               info.st_ctime_ns)).encode())
    return digest.hexdigest()


def digest_log(stream):
    stream.seek(0)
    digest = hashlib.sha256()
    while data := stream.read(65536):
        digest.update(data)
    return digest.hexdigest()


def environment(item):
    # Explicit opt-in means this reviewed gate is hermetic with these additional
    # inputs. Never crawl user directories, ignored trees or tool configuration.
    tool = shutil.which(item["argv"][0], path=ENV.get("PATH"))
    if not tool:
        return None
    digest = hashlib.sha256(json.dumps([item, ENV, tool, tuple(os.uname())],
                                       sort_keys=True).encode())
    for path in [Path(tool).resolve(), *(ROOT/p for p in item.get("reuse_inputs", []))]:
        if not path.is_file() or path.resolve() != path:
            return None
        info = path.stat()
        digest.update(str((info.st_dev, info.st_ino, info.st_size, info.st_mode,
                           info.st_mtime_ns, info.st_ctime_ns)).encode())
    return digest.hexdigest()


def input_files(paths):
    # Walk only reviewed trees. Refuse ignored files (even tracked ones), Git
    # links, unknown/empty directories, sparse checkouts and special files.
    args = ["--exclude-standard", "-z", "--", *paths]
    require(not git("ls-files", "--cached", "--ignored", *args))
    files = {Path(os.fsdecode(p)) for p in git("ls-files", "--cached", "--others", *args).split(b"\0") if p}
    directories = {d for p in files for d in p.parents}
    found = set()
    pending = [Path(p) for p in paths]
    for path, name in zip(pending, paths):
        require((path in directories if name.endswith("/") else path in files)
                and path.resolve(strict=True) == ROOT/path)
    while pending:
        path = pending.pop()
        mode = path.lstat().st_mode
        if path in directories:
            require(stat.S_ISDIR(mode) and path not in files)
            pending.extend(path.iterdir())
        else:
            require(path in files and stat.S_ISREG(mode))
            found.add(path)
    require(found == files)
    return files


def reusable_context(key, checks, raw):
    """An optional optimization. Lack of proof must never prevent the real run."""
    try:
        cfg = json.loads(raw, object_pairs_hook=distinct)
        inputs = cfg.get("inputs", {})
        keys = [key, *cfg.get("covers", {}).get(key, [])]
        runner = Path(__file__).resolve()
        digest = hashlib.sha256(raw)
        interpreter = Path(sys.executable).stat()
        digest.update(json.dumps([str(runner), sys.executable, sys.version, tuple(sys.flags),
                                  interpreter.st_dev, interpreter.st_ino, interpreter.st_ctime_ns]).encode())
        digest.update(hashlib.sha256(runner.read_bytes()).digest())
        selected = set()
        for name in keys:
            item = checks[name]
            env = environment(item)
            require(env)
            digest.update(env.encode())
            if name in inputs:
                paths = inputs[name]
                # A path passed to the command, including a bare entry script,
                # must be in its reviewed closure. No implicit extra reads.
                for arg in [*item["argv"][1:], *item.get("reuse_inputs", [])]:
                    if "/" in arg or os.path.lexists(arg):
                        require(any(arg == p.rstrip("/") or (p.endswith("/") and arg.startswith(p))
                                    for p in paths))
                selected.update(paths)
        if selected:
            for path in sorted(input_files(sorted(selected))):
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(path, flags), "rb") as handle:
                    info = os.fstat(handle.fileno())
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                    digest.update(os.fsencode(path)+b"\0"+str(info.st_mode).encode()+b"\0")
                    digest.update(digest_log(handle).encode())
        return digest.hexdigest()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def binding(row, context):
    return hashlib.sha256(json.dumps([row, context], sort_keys=True).encode()).hexdigest()


def covered_count(log, requested, total):
    log.seek(0)
    start = True
    count = None
    while chunk := log.readline(65536):
        if start and chunk.startswith(b"TASK_COVER "):
            marker = re.fullmatch(rb"TASK_COVER ([a-z][a-z0-9-]{0,47}) count=([0-9]{1,7}) skip=0",
                                  chunk.rstrip(b"\r\n"))
            require(marker and 0 < int(marker[2]) <= total)
            if marker[1].decode() == requested:
                require(count is None)
                count = int(marker[2])
        start = chunk.endswith(b"\n")
    require(count)
    return count


def latest_path(key):
    require(re.fullmatch(ID, key))
    return Path(f"/tmp/task-check-{PROJECT}-{key}.latest")


def ticket(handle):
    info = os.fstat(handle.fileno())
    return hashlib.sha256(str((info.st_dev, info.st_ino, info.st_ctime_ns)).encode()).hexdigest()


def revoke(key, rid=None):
    # Under the exclusive project lock. Every new execution, including a
    # dispatch or a run with opt-in removed, supersedes the old candidate.
    path = latest_path(key)
    try:
        info = path.lstat()
        if not (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600):
            return False
        if rid:
            with private(path) as handle:
                if handle.read(17) != rid.encode():
                    return False
        path.unlink()
        return True
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        if not rid:
            # If unlink is unavailable, invalidate in place. Never start a
            # new attempt while an intact older ticket could still be valid.
            with private(path, os.O_RDWR) as handle:
                handle.truncate(0)
        return False


def issue(key, rid):
    # Missing or damaged index disables review, never the check itself.
    try:
        with private(latest_path(key), os.O_CREAT | os.O_EXCL | os.O_RDWR) as handle:
            handle.write(rid.encode())
            handle.flush()
            return ticket(handle)
    except (OSError, ValueError):
        return None


def reuse_report(row, requested, checks, log, raw, *, review=False):
    key = row["check"]
    cfg = json.loads(raw, object_pairs_hook=distinct)
    require(not row["host"] and row["dispatch"] is None and "batch" not in row and not row["skip"])
    require(requested == key or requested in cfg.get("covers", {}).get(key, []))
    require(row["kind"] == checks[key]["kind"] and row["gate"] == checks[key]["gate"])
    if review:
        require(key == requested and key in cfg.get("review_reuse", []) and row.get("review_ticket"))
        require(not os.path.lexists(stamp_file(row["run"])))
    context = reusable_context(key, checks, raw)
    expected = row.pop("binding")
    require(context and expected == binding(row, context) and raw == config_bytes())
    scope = "source"
    current = fingerprint()
    if row["source"] != current:
        require({key, requested} <= cfg.get("inputs", {}).keys())
        scope = "inputs"
    count = row["count"]
    if requested != key:
        count = covered_count(log, requested, count) if checks[requested]["kind"] == "test" else 0
    proof = dict(status="reusable", check=key, requested=requested, scope=scope, count=count,
                 skip=0, run=row["run"], log=row["log"], digest=row["digest"])
    if review:
        with private(latest_path(key)) as handle:
            require(handle.read(17) == row["run"].encode() and ticket(handle) == row["review_ticket"])
        require(context == reusable_context(key, checks, raw) and raw == config_bytes()
                and current == fingerprint())
        proof.update(source=row["source"], current_source=current, inputs_digest=context, binding=expected)
    return proof, 0


def record(rid):
    require(re.fullmatch("[a-f0-9]{16}", rid))
    return Path(f"/tmp/task-check-{PROJECT}-{rid}.json")


def private(path, flags=os.O_RDONLY):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == 0o600)
        return os.fdopen(fd, "rb" if flags == os.O_RDONLY else "r+b")
    except BaseException:
        os.close(fd)
        raise


def store(stream, row):
    stream.seek(0)
    stream.write(json.dumps(row).encode())
    stream.truncate()
    stream.flush()


def counts(log):
    # Track physical line boundaries even when a tool emits megabytes without a newline.
    log.seek(0)
    start = True
    summary = None
    while chunk := log.readline(65536):
        if summary is not None and chunk.strip():
            return 0, 0
        if start and chunk.startswith(b"TASK_CHECK "):
            match = re.fullmatch(rb"TASK_CHECK count=([0-9]{1,7}) skip=([0-9]{1,7})", chunk.rstrip(b"\r\n"))
            if not match:
                return 0, 0
            summary = int(match[1]), int(match[2])
        start = chunk.endswith(b"\n")
    return summary or (0, 0)


def command(item, log, row, scratch):
    try:
        proc = subprocess.Popen(item["argv"], stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True,
                                env=dict(ENV, TASK_CHECK_STREAM="1", TASK_CHECK_SCRATCH=scratch))
    except OSError:
        row.update(reason="missing-tool", exit=127)
        return
    try:
        row["exit"] = proc.wait(timeout=item["timeout"])
    except subprocess.TimeoutExpired:
        row.update(timeout=True, reason="timeout")
    finally:
        # Let wrappers remove their own temporary resources before killing stragglers.
        try:
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=30)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        row["exit"] = proc.wait()
    if row["timeout"]:
        return
    if row["exit"]:
        row["reason"] = "command"
    if item["kind"] == "test":
        row["count"], row["skip"] = counts(log)
        if not row["count"] and not row["exit"]:
            row["reason"] = "counts"


def report(row):
    result = dict(row)
    if row["status"] == "passed":
        result["evidence"] = {k: row[k] for k in ("gate", "count", "skip", "exit", "log")}
    return result, 0 if row["status"] == "passed" else 1


def active_dispatch(dispatch, identity=None):
    with private(f"/tmp/task-worker-{dispatch}.lock") as lock:
        info=os.fstat(lock.fileno())
        require(info.st_size==0 and (identity is None or [info.st_dev,info.st_ino]==identity))
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        raise ValueError()


def scope(story, dispatch, key, origin=None):
    return runpy.run_path(str(BATCH_SCRIPT))["gate_scope"](story,dispatch,key,origin)


def final_claim(dispatch,key):
    require(re.fullmatch("[a-f0-9]{32}",dispatch) and re.fullmatch(ID,key))
    return Path(f"/tmp/task-check-{PROJECT}-{dispatch}.host-{key}")


def stamp_file(rid):
    return record(rid).with_suffix(".seal")


def stamp(rid):
    with private(record(rid)) as handle:
        info = os.fstat(handle.fileno())
        require(info.st_size<=4096)
        return hashlib.sha256(handle.read()+f":{info.st_ino}:{info.st_ctime_ns}".encode()).hexdigest()


def host_environment(key, original, policy, parent=None, *, batch=None):
    """One policy/type check for issuing and validating host evidence."""
    require(original["kind"]=="external" or original==policy)
    require(policy["gate"]==original["gate"] and policy["kind"] in ("test","check")
            and isinstance(policy["argv"],list) and policy["argv"]
            and all(isinstance(arg,str) and arg for arg in policy["argv"])
            and type(policy["timeout"]) is int and 1<=policy["timeout"]<=14400)
    if parent is not None:
        require(key in parent["checks"] and (key in parent.get("host_only",[]))==
                (original["kind"]!="external"))
        if any(k==key for k,_ in parent.get("cases",{}).values()):
            require(policy["kind"]=="test")
    if batch and batch.get("requires_test"):
        require(policy["kind"]=="test")
    return environment(policy)


def validate_host_result(parent, key, item, policy=None):
    """Only an actual, attributable success or failure is transferable."""
    require(item["host"] and item["check"]==key and item["dispatch"]==parent["dispatch"]
            and item["started_ns"]>=parent["started_ns"] and item["status"] in ("passed","failed")
            and item["environment"] and item["source"]==parent["source"])
    if "story" in parent:
        require(item["batch"]==dict(story=parent["story"],batch=parent["batch"],channel="external"))
        with private(stamp_file(item["run"])) as seal:
            require(os.fstat(seal.fileno()).st_size<=65536)
            data=json.load(seal,object_pairs_hook=distinct)
            require(data["stamp"]==stamp(item["run"]) and data["policy"])
            require(policy is None or policy==data["policy"])
            policy=data["policy"]
    require(policy and item["gate"]==policy["gate"] and item["kind"]==policy["kind"]
            and item["environment"]==host_environment(key,config()[0][key],policy,parent))


def count_attempt(worker, rid):
    """Record each authorized local invocation before it can fail or be retried.

    The checker holds the project lock shared with host issuance. Synchronize
    this short update with the worker's terminal snapshot as well.
    """
    path=f"/tmp/task-worker-{worker['dispatch']}"
    with private(path+".runs",os.O_RDWR) as fence:
        fcntl.flock(fence,fcntl.LOCK_EX)
        require(os.fstat(fence.fileno()).st_ino==worker["runs_inode"])
        with private(path) as current:
            require(json.loads(current.read(65537),object_pairs_hook=distinct)==worker)
        with private(path+".issued",os.O_RDWR) as index:
            require(os.fstat(index.fileno()).st_ino==worker["issued_inode"]
                    and os.fstat(index.fileno()).st_size<=32768)
            data=json.load(index,object_pairs_hook=distinct)
            require(data["dispatch"]==worker["dispatch"])
            runs=data.get("local")
            # Overflow means incomplete coverage, never a truncated total.
            data["local"]=runs+[rid] if isinstance(runs,list) and len(runs)<128 else None
            store(index,data)


def run(key, item, prefix, dispatch=None, reuse=None, host=None, batch=None, *,
        parent=None, reserve_host=None):
    require(dispatch is None or re.fullmatch("[a-f0-9]{32}", dispatch))
    local = batch is not None
    if local:
        require(dispatch and not reuse)
    if dispatch and not host and not local:
        state = Path(f"/tmp/task-worker-{dispatch}")
        with private(state) as file:
            data = json.loads(file.read(65537), object_pairs_hook=distinct)
            require(file.tell() <= 65536 and data["project"] == PROJECT and data["dispatch"] == dispatch
                    and data["version"] == 2 and data["status"] == "running"
                    and data["manifest"] == hashlib.sha256(config_bytes()).hexdigest()
                    and key in data["checks"] and key not in data.get("host_only",[]))
        active_dispatch(dispatch,data.get("lock_identity"))
        if data.get("story"):
            batch = dict(story=data["story"],batch=data["batch"],channel="external")
    original = item
    if host is not None:
        require((item["kind"] == "external" or (dispatch and item == host)) and host["gate"] == item["gate"]
                and host["kind"] in ("test", "check"))
        item = host
    if item["kind"] == "external":
        return dict(status="blocked", reason="external-host", check=key, gate=item["gate"]), 2
    source = fingerprint()
    raw = config_bytes()
    checks, current_prefix = config(raw)
    require(checks[key] == original and current_prefix == prefix)
    if host is not None:
        env = host_environment(key,original,host,parent,batch=batch)
        if not env:
            return dict(status="blocked",reason="host-environment",check=key,gate=item["gate"]),2
        started_ns = time.time_ns()
        if parent is not None:
            require(dispatch==parent["dispatch"] and started_ns>=parent["started_ns"])
            if parent["status"]=="needs_host_check":
                require(source==parent["source"])
        if reserve_host is not None:
            reserve_host()
    else:
        env=environment(item)
    if reuse:
        require(item.get("reuse_inputs") and env and not host)
        previous, code = query("result", reuse)
        require(code == 0 and previous["check"] == key and previous.get("dispatch") == dispatch
                and previous.get("environment") == env and previous["source"] == source)
        return dict(previous, reused_from=reuse), 0
    context = reusable_context(key, checks, raw) if not dispatch and host is None and not batch else None
    index_ready = revoke(key)
    rid = secrets.token_hex(8)
    if dispatch and not host and not local and batch and data.get("usage_authorized") is True:
        count_attempt(data,rid)
    path = f"/tmp/{prefix}.{rid}"
    create = os.O_CREAT | os.O_EXCL | os.O_RDWR
    if batch and batch["channel"]=="final" and host:
        claim_path = final_claim(dispatch,key)
        require(not os.path.lexists(claim_path))
        with private(Path(str(claim_path)+".issued"),create) as fence:
            with private(claim_path,create) as claim:
                claim.write(rid.encode())
                claim.flush()
                os.fsync(claim.fileno())
                batch["claim"] = [os.fstat(claim.fileno()).st_ino,os.fstat(fence.fileno()).st_ino]
                store(fence,dict(run=rid,claim=batch["claim"]))
                os.fsync(fence.fileno())
    with private(record(rid), create) as state, private(path, create) as log:
        start = time.monotonic()
        row = dict(run=rid, project=PROJECT, source=source, check=key, gate=item["gate"],
                   dispatch=dispatch, started_ns=started_ns if host is not None else time.time_ns(),
                   environment=env, host=host is not None,
                   digest=None, kind=item["kind"], status="running", reason=None, elapsed_ms=0,
                   exit=None, timeout=False, count=0, skip=0, log=path, inode=os.fstat(log.fileno()).st_ino)
        if batch:
            row["batch"] = batch
        log.write(("argv="+json.dumps(item["argv"])+"\n").encode())
        log.flush()
        store(state, row)
        print("run="+rid, file=sys.stderr, flush=True)
        try:
            # The parent owns this directory even when a timed-out wrapper cannot run its finally.
            with tempfile.TemporaryDirectory(dir="/tmp", prefix=f"task-check-{rid}-") as scratch:
                command(item, log, row, scratch)
            if source != fingerprint() or env != environment(item):
                row["reason"] = "source-changed"
        except (KeyboardInterrupt, SystemExit, OSError, ValueError, subprocess.SubprocessError):
            row["reason"] = "interrupted"
        row["elapsed_ms"] = round((time.monotonic()-start)*1000)
        row["status"] = "failed" if row["reason"] else "passed"
        row["digest"] = digest_log(log)
        if context and row["status"] == "passed" and not row["skip"] and context == reusable_context(key, checks, raw):
            if index_ready and key in json.loads(raw).get("review_reuse", []):
                marker = issue(key, rid)
                if marker:
                    row["review_ticket"] = marker
            row["binding"] = binding(row, context)
        store(state, row)
    if batch:
        with private(stamp_file(rid),create) as seal:
            store(seal,dict(stamp=stamp(rid),policy=host))
    if dispatch and not host and not local and row["status"] == "passed":
        # A single project lock serializes updates. Keep the latest successful
        # locator per check even if the client's final JSON is malformed.
        with private(f"/tmp/task-worker-{dispatch}.runs", os.O_RDWR) as index:
            require(os.fstat(index.fileno()).st_size <= 4096)
            candidates = json.loads(index.read() or b"{}")
            require(isinstance(candidates, dict) and set(candidates) <= checks.keys())
            candidates[key] = rid
            store(index,candidates)
    return query("result", rid)


def query(op, rid, *, requested=None):
    state = record(rid)
    with private(state) as f:
        require(os.fstat(f.fileno()).st_size <= 4096)
        row = json.load(f, object_pairs_hook=distinct)
        fields = {"dispatch", "started_ns", "environment", "host", "digest"}
        modern = "digest" in row
        if "binding" in row:
            require(modern and re.fullmatch("[a-f0-9]{64}", row["binding"]))
            fields.add("binding")
        if "review_ticket" in row:
            require(modern and re.fullmatch("[a-f0-9]{64}", row["review_ticket"]))
            fields.add("review_ticket")
        if op in ("reuse", "review"):
            require(row["status"] == "passed" and "binding" in row)
        if "batch" in row:
            require(modern and row["dispatch"] and isinstance(row["batch"],dict))
            fields.add("batch")
        if modern:
            require(fields <= row.keys() and type(row["host"]) is bool and type(row["started_ns"]) is int)
            require(row["dispatch"] is None or re.fullmatch("[a-f0-9]{32}", row["dispatch"]))
            require(row["environment"] is None or re.fullmatch("[a-f0-9]{64}", row["environment"]))
        require(set(row) - (fields if modern else set()) == {"run", "project", "source", "check", "gate", "kind", "status", "reason",
                             "elapsed_ms", "exit", "timeout", "count", "skip", "log", "inode"})
        require(row["project"] == PROJECT and row["run"] == rid and re.fullmatch(ID, row["check"]))
        require(re.fullmatch(GATE, row["gate"]) and re.fullmatch("[a-f0-9]{64}", row["source"]))
        require(row["status"] in ("running", "passed", "failed") and row["kind"] in ("test", "check"))
        require(all(type(row[k]) is int and 0 <= row[k] <= 9999999 for k in ("count", "skip")))
        require(type(row["timeout"]) is bool and type(row["elapsed_ms"]) is int)
        require(row["exit"] is None or type(row["exit"]) is int)
        require(row["reason"] in (None, "missing-tool", "timeout", "command", "counts",
                                  "source-changed", "interrupted"))
        path = row["log"]
        raw = config_bytes()
        checks, prefix = config(raw)
        require(path == f"/tmp/{prefix}.{rid}")
        with private(path) as log:
            info = os.fstat(log.fileno())
            require(info.st_ino == row["inode"] and info.st_size > 0)
            if row.get("batch",{}).get("channel")=="final" and row["host"]:
                claim=final_claim(row["dispatch"],row["check"])
                fence=Path(str(claim)+".issued")
                with private(claim) as marker, private(fence) as issued:
                    require(marker.read(17)==rid.encode() and os.fstat(issued.fileno()).st_size<=256)
                    identity=[os.fstat(marker.fileno()).st_ino,os.fstat(issued.fileno()).st_ino]
                    require(identity==row["batch"]["claim"]
                            and json.load(issued,object_pairs_hook=distinct)==dict(run=rid,claim=identity))
            if op == "clean":
                require(row["status"] != "running")
                if "batch" in row or os.path.lexists(stamp_file(rid)):
                    info = ROOT.stat()
                    stem = Path(f"/tmp/task-batch-{info.st_dev}-{info.st_ino}")
                    require(not os.path.lexists(stem.with_suffix(".active"))
                            and not os.path.lexists(stem.with_suffix(".json")))
                    require("batch" in row)
                    if row["batch"]["channel"]=="final" and row["host"]:
                        claim.unlink()
                        fence.unlink()
                    with private(stamp_file(rid)):
                        stamp_file(rid).unlink()
                if "review_ticket" in row:
                    revoke(row["check"], rid)
                os.unlink(path)
                state.unlink()
                return dict(status="cleaned", run=rid), 0
            if row["status"] == "running":
                return row, 0 if op == "status" else 1
            if modern:
                require(row["digest"] == digest_log(log))
            if "batch" in row:
                with private(stamp_file(rid)) as seal:
                    require(os.fstat(seal.fileno()).st_size<=65536)
                    sealed=json.load(seal,object_pairs_hook=distinct)
                    require(sealed["stamp"]==stamp(rid))
                    if row["host"]:
                        require(sealed["policy"] and row["environment"] and environment(sealed["policy"])==row["environment"])
            if row["status"] == "passed":
                require(row["exit"] == 0 and not row["timeout"] and row["reason"] is None)
                if row["kind"] == "test":
                    require((row["count"], row["skip"]) == counts(log) and row["count"] > 0)
                if op in ("reuse", "review"):
                    return reuse_report(row, requested, checks, log, raw, review=op == "review")
                if row["source"] != fingerprint():
                    row.update(status="stale", reason="source-changed")
                else:
                    item = checks[row["check"]]
                    require(item["gate"] == row["gate"])
                    if item["kind"] == "external":
                        require(row.get("host"))
                    else:
                        require(item["kind"] == row["kind"])
                    if modern and item["kind"] != "external" and environment(item) != row["environment"]:
                        row.update(status="stale", reason="environment-changed")
            return report(row)


def main(args):
    if len(args) == 3 and args[0] in ("reuse", "review"):
        return query(args[0], args[2], requested=args[1])
    if args[:1] == ["suggest"]:
        checks, _ = config()
        rules = json.loads(config_bytes()).get("impact", {})
        selected = set()
        for path in args[1:]:
            matched = {key for name, keys in rules.items() if
                       (path.startswith(name) if name.endswith("/") else path == name) for key in keys}
            if not matched or ".." in path.split("/"):
                return dict(checks=sorted(checks), fallback=True), 0
            selected.update(matched)
        return dict(checks=sorted(selected or checks), fallback=not selected), 0
    if args == ["list"] or (len(args) in (2, 4, 6) and args[0] == "run"):
        if not os.path.lexists(CONFIG):
            return dict(status="blocked", reason="use-project-entry"), 2
        checks, prefix = config()
        if args == ["list"]:
            return dict(checks={k: {field: v[field] for field in v if field != "argv"}
                                for k, v in checks.items()}), 0
        key = args[1]
        options = dict(zip(args[2::2], args[3::2]))
        require(len(options)*2 == len(args)-2 and set(options) <= {"--dispatch", "--reuse","--story"})
        if "--story" in options:
            require("--dispatch" in options and "--reuse" not in options)
            dispatch = options["--dispatch"]
            if not BATCH_SCRIPT.is_file():
                return dict(status="blocked",reason="missing-task-implement"),2
            if f"TASK_BATCH_PROTOCOL = {TASK_BATCH_PROTOCOL}" not in BATCH_SCRIPT.read_text(encoding="utf-8").splitlines():
                return dict(status="blocked",reason="incompatible-task-implement"),2
            batch = scope(options["--story"],dispatch,key)
            return run(key,checks[key],prefix,dispatch,batch=batch)
        return run(key, checks[key], prefix, options.get("--dispatch"), options.get("--reuse"))
    require(len(args) == 2 and args[0] in ("status", "result", "clean"))
    return query(*args)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        lock = os.open(ROOT, os.O_RDONLY)
        if sys.argv[1:2] in (["run"], ["clean"]):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif sys.argv[1:2] in (["reuse"], ["review"]):
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        data, code = main(sys.argv[1:])
    except BlockingIOError:
        data, code = dict(status="blocked", reason="busy"), 2
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        data, code = dict(status="error", reason="invalid-request-or-record"), 2
    if sys.argv[1:2] == ["review"] and code:
        reason = "busy" if data.get("reason") == "busy" else "review-proof-unavailable"
        data, code = dict(status="blocked", reason=reason, action="rerun"), 2
    print(json.dumps(data))
    sys.exit(code)
