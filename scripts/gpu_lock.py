"""实验间共用的互斥文件。只释放自己原子创建并仍然持有的文件。"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

GPU_LOCK = Path(__file__).resolve().parents[1] / ".gpu_infer.lock"
POLL_SECONDS = 15


def _lock(fd: int) -> None:
    # 同时兼容以文件存在为准、以及使用字节锁或 flock 的其他本机实验。
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def gpu_lease(path: Path = GPU_LOCK) -> Iterator[dict]:
    started = time.monotonic()
    marker = f"{os.getpid()} {uuid4().hex}".encode("ascii")
    while True:
        try:
            fd = os.open(
                path, os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600
            )
            break
        except FileExistsError:
            print("GPU occupied. Rechecking in 15 seconds.", flush=True)
            time.sleep(POLL_SECONDS)
    try:
        os.write(fd, marker)
        os.lseek(fd, 0, os.SEEK_SET)
        _lock(fd)
        acquired = datetime.now(timezone.utc).isoformat()
        log = {
            "acquired": acquired,
            "wait_ms": round(1000 * (time.monotonic() - started), 3),
            "poll_seconds": POLL_SECONDS,
        }
        print(f"GPU lease acquired at {acquired}", flush=True)
        yield log
    finally:
        os.close(fd)  # Windows 关闭句柄也会释放字节锁。
        if not path.is_symlink() and path.is_file() and path.read_bytes() == marker:
            path.unlink()
        else:
            raise RuntimeError("GPU 锁的归属已变化，没有删除其他持有者的文件")
    log["released"] = datetime.now(timezone.utc).isoformat()
    print("GPU lease released.", flush=True)
