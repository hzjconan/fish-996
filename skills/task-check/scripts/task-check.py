"""Synchronous project checks. Trust the reviewed project and toolchain, never raw CLI commands."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import time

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


def config():
    cfg = json.loads(config_bytes(), object_pairs_hook=distinct)
    require(isinstance(cfg, dict) and set(cfg) <= {"checks", "log_prefix", "impact"})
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


def active_dispatch(dispatch):
    with private(f"/tmp/task-worker-{dispatch}.lock") as lock:
        require(os.fstat(lock.fileno()).st_size == 0)
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        raise ValueError()


def run(key, item, prefix, dispatch=None, reuse=None, host=None):
    require(dispatch is None or re.fullmatch("[a-f0-9]{32}", dispatch))
    if dispatch and not host:
        state = Path(f"/tmp/task-worker-{dispatch}")
        with private(state) as file:
            data = json.loads(file.read(65537), object_pairs_hook=distinct)
            require(file.tell() <= 65536 and data["project"] == PROJECT and data["dispatch"] == dispatch
                    and data["version"] == 2 and data["status"] == "running"
                    and data["manifest"] == hashlib.sha256(config_bytes()).hexdigest()
                    and key in data["checks"] and key not in data.get("host_only",[]))
        active_dispatch(dispatch)
    original = item
    if host is not None:
        require((item["kind"] == "external" or (dispatch and item == host)) and host["gate"] == item["gate"]
                and host["kind"] in ("test", "check"))
        item = host
    if item["kind"] == "external":
        return dict(status="blocked", reason="external-host", check=key, gate=item["gate"]), 2
    source = fingerprint()
    checks, current_prefix = config()
    require(checks[key] == original and current_prefix == prefix)
    env = environment(item)
    if reuse:
        require(item.get("reuse_inputs") and env and not host)
        previous, code = query("result", reuse)
        require(code == 0 and previous["check"] == key and previous.get("dispatch") == dispatch
                and previous.get("environment") == env and previous["source"] == source)
        return dict(previous, reused_from=reuse), 0
    rid = secrets.token_hex(8)
    path = f"/tmp/{prefix}.{rid}"
    create = os.O_CREAT | os.O_EXCL | os.O_RDWR
    with private(record(rid), create) as state, private(path, create) as log:
        start = time.monotonic()
        row = dict(run=rid, project=PROJECT, source=source, check=key, gate=item["gate"],
                   dispatch=dispatch, started_ns=time.time_ns(), environment=env, host=host is not None,
                   digest=None, kind=item["kind"], status="running", reason=None, elapsed_ms=0,
                   exit=None, timeout=False, count=0, skip=0, log=path, inode=os.fstat(log.fileno()).st_ino)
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
        store(state, row)
    if dispatch and not host and row["status"] == "passed":
        # A single project lock serializes updates. Keep the latest successful
        # locator per check even if the client's final JSON is malformed.
        with private(f"/tmp/task-worker-{dispatch}.runs", os.O_RDWR) as index:
            require(os.fstat(index.fileno()).st_size <= 4096)
            candidates = json.loads(index.read() or b"{}")
            require(isinstance(candidates, dict) and set(candidates) <= checks.keys())
            candidates[key] = rid
            store(index,candidates)
    return query("result", rid)


def query(op, rid):
    state = record(rid)
    with private(state) as f:
        require(os.fstat(f.fileno()).st_size <= 4096)
        row = json.load(f, object_pairs_hook=distinct)
        fields = {"dispatch", "started_ns", "environment", "host", "digest"}
        modern = "digest" in row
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
        checks, prefix = config()
        require(path == f"/tmp/{prefix}.{rid}")
        with private(path) as log:
            info = os.fstat(log.fileno())
            require(info.st_ino == row["inode"] and info.st_size > 0)
            if op == "clean":
                require(row["status"] != "running")
                os.unlink(path)
                state.unlink()
                return dict(status="cleaned", run=rid), 0
            if row["status"] == "running":
                return row, 0 if op == "status" else 1
            if modern:
                require(row["digest"] == digest_log(log))
            if row["status"] == "passed":
                require(row["exit"] == 0 and not row["timeout"] and row["reason"] is None)
                if row["kind"] == "test":
                    require((row["count"], row["skip"]) == counts(log) and row["count"] > 0)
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
        require(len(options)*2 == len(args)-2 and set(options) <= {"--dispatch", "--reuse"})
        return run(key, checks[key], prefix, options.get("--dispatch"), options.get("--reuse"))
    require(len(args) == 2 and args[0] in ("status", "result", "clean"))
    return query(*args)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        lock = os.open(ROOT, os.O_RDONLY)
        if sys.argv[1:2] in (["run"], ["clean"]):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data, code = main(sys.argv[1:])
    except BlockingIOError:
        data, code = dict(status="blocked", reason="busy"), 2
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        data, code = dict(status="error", reason="invalid-request-or-record"), 2
    print(json.dumps(data))
    sys.exit(code)
