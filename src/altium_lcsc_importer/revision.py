"""Cooperative file locks, staged revisions and reversible multi-file publication."""

from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
import os, hashlib, json, shutil, tempfile, uuid


def digest(p):
    if not p.exists():
        return None
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def ensure_idle(p):
    if p.suffix.lower() in (".db", ".sqlite", ".sqlite3") and any(
        Path(str(p) + s).exists() for s in ("-wal", "-shm", "-journal")
    ):
        raise RuntimeError(f"Catalog đang mở hoặc cần phục hồi SQLite: {p}")


@contextmanager
def locked(paths):
    with ExitStack() as stack:
        for p in sorted(set(paths), key=lambda x: str(x).lower()):
            p.parent.mkdir(parents=True, exist_ok=True)
            h = stack.enter_context(
                p.with_name("." + p.name + ".workbench.lock").open("a+b")
            )
            h.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as e:
                raise RuntimeError(f"Đang có thao tác ghi: {p.name}") from e
            ensure_idle(p)
        yield


def write_state(folder, state):
    tmp = folder / "state.tmp"
    with tmp.open("w", encoding="utf8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, folder / "revision.json")


def history_root(paths):
    key = hashlib.sha256(str(paths[0]).casefold().encode()).hexdigest()[:12]
    return paths[0].parent / ".workbench-revisions" / key


def revisions(paths):
    for manifest in sorted(history_root(paths).glob("*/revision.json"), reverse=True):
        state = json.loads(manifest.read_text("utf8"))
        if state["paths"] == [str(p) for p in paths]:
            yield manifest.parent, state


def replace_one(src, dst):
    if src is None:
        dst.unlink(missing_ok=True)
        return
    with tempfile.TemporaryDirectory(dir=dst.parent, prefix=".wb-") as td:
        tmp = Path(td) / dst.name
        shutil.copy2(src, tmp)
        with tmp.open("rb+") as f:
            os.fsync(f.fileno())
        os.replace(tmp, dst)


def rollback(paths, folder, state):
    for i, p in enumerate(paths):
        ensure_idle(p)
        if digest(p) not in (state["before"][i], state["after"][i]):
            raise RuntimeError(
                f"Phát hiện thay đổi bên ngoài ở {p}. Giữ lại bản sao {folder}"
            )
        if state["before"][i] and digest(folder / str(i)) != state["before"][i]:
            raise RuntimeError(f"Backup không toàn vẹn: {folder}")
    for i, p in reversed(list(enumerate(paths))):
        if digest(p) != state["before"][i]:
            replace_one(folder / str(i) if state["before"][i] else None, p)
    state["status"] = "rolled_back"
    write_state(folder, state)


def publish(paths, sources, before, label):
    for p in paths:
        ensure_idle(p)
    if [digest(p) for p in paths] != before:
        raise RuntimeError("Thư viện vừa bị thay đổi. Hãy tải lại.")
    after = [digest(p) if p else None for p in sources]
    if before == after:
        return []
    folder = history_root(paths) / (
        datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
    )
    folder.mkdir(parents=True)
    backups = []
    for i, p in enumerate(paths):
        if before[i]:
            target = folder / str(i)
            shutil.copy2(p, target)
            if digest(target) != before[i]:
                raise RuntimeError("Bản sao không khớp")
            backups.append(target)
    state = dict(
        paths=list(map(str, paths)),
        before=before,
        after=after,
        label=label,
        status="pending",
    )
    write_state(folder, state)
    try:
        for i, (p, src) in enumerate(zip(paths, sources)):
            ensure_idle(p)
            if before[i] == after[i]:
                continue
            if digest(p) != before[i]:
                raise RuntimeError("Tệp vừa thay đổi: " + p.name)
            replace_one(src, p)
        if [digest(p) for p in paths] != after:
            raise RuntimeError("Không thể xác thực sau ghi")
        state["status"] = "committed"
        write_state(folder, state)
    except BaseException:
        rollback(paths, folder, state)
        raise
    return backups


def restore(paths, folder, expected):
    with locked(paths):
        state = dict(revisions(paths))[folder]
        if expected != [digest(p) for p in paths]:
            raise RuntimeError("Thư viện đã thay đổi")
        if state["status"] == "pending":
            return rollback(paths, folder, state)
        sources = [
            folder / str(i) if h else None for i, h in enumerate(state["before"])
        ]
        if any(s and digest(s) != h for s, h in zip(sources, state["before"])):
            raise RuntimeError("Backup không khớp")
        return publish(paths, sources, expected, "Restore " + folder.name)


@contextmanager
def stage(paths):
    if len(set(paths)) != len(paths):
        raise ValueError("Trùng đường dẫn thư viện")
    with locked(paths), tempfile.TemporaryDirectory(prefix="wb-stage-") as tmp:
        if any(s["status"] == "pending" for _, s in revisions(paths)):
            raise RuntimeError("Có giao dịch chưa xong. Mở Lịch sử để phục hồi.")
        before = [digest(p) for p in paths]
        copies = []
        for i, p in enumerate(paths):
            q = Path(tmp) / str(i) / p.name
            q.parent.mkdir()
            if before[i]:
                shutil.copy2(p, q)
            copies.append(q)
        yield copies, before
