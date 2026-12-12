"""Reserve a loopback port and prevent concurrent servers sharing one workspace."""
from contextlib import contextmanager
from pathlib import Path
import os
import socket


class WorkspaceInUse(RuntimeError):
    pass


@contextmanager
def workspace_lease(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "server.lock").open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise WorkspaceInUse("This workspace already has a running server") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


def reserve_loopback_port(port=None):
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535")
    candidates = [port] if port is not None else [*range(8761, 8771), 0]
    last_error = None
    for candidate in candidates:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if os.name == "nt":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind(("127.0.0.1", candidate))
            return listener
        except OSError as exc:
            listener.close()
            last_error = exc
    raise OSError(f"Cannot reserve the requested local port: {last_error}")
