#!/usr/bin/env python3
"""Run an interactive Bash in the current terminal and visualize its prompt stack."""

import fcntl
import os
import pty
import select
import signal
import sys
import termios
import time
import tkinter as tk
from tkinter import ttk
import tty
from dataclasses import dataclass
from pathlib import Path


PREFIX = b"\x1b]777;BashGraph;"
MAX_EVENT = 1024
BASE = Path(__file__).resolve().parent


class EventParser:
    """Remove our OSC messages while passing all other terminal bytes through."""

    def __init__(self):
        self.pending = b""

    def feed(self, data):
        self.pending += data
        output = bytearray()
        events = []
        while self.pending:
            start = self.pending.find(PREFIX)
            if start < 0:
                # Keep only a potential partial prefix for the next read.
                keep = 0
                for length in range(1, min(len(self.pending), len(PREFIX) - 1) + 1):
                    if self.pending.endswith(PREFIX[:length]):
                        keep = length
                end = len(self.pending) - keep
                output.extend(self.pending[:end])
                self.pending = self.pending[end:]
                break
            output.extend(self.pending[:start])
            self.pending = self.pending[start:]
            end = self.pending.find(b"\x07", len(PREFIX))
            if end < 0:
                if len(self.pending) <= MAX_EVENT:
                    break
                output.append(self.pending[0])
                self.pending = self.pending[1:]
                continue
            raw = self.pending[:end + 1]
            fields = self.pending[len(PREFIX):end].split(b";")
            self.pending = self.pending[end + 1:]
            try:
                if len(fields) != 4 or len(raw) > MAX_EVENT:
                    raise ValueError
                identifier, host, user, pid = (x.decode("ascii") for x in fields)
                allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._@:-")
                if not all(value and set(value) <= allowed for value in (identifier, host, user)) or not pid.isdecimal():
                    raise ValueError
                events.append((identifier, host, user, pid))
            except (UnicodeDecodeError, ValueError):
                output.extend(raw)
        return bytes(output), events

    def flush(self):
        data, self.pending = self.pending, b""
        return data


@dataclass
class Node:
    identifier: str
    host: str
    user: str
    pid: str
    parent: str | None


class SessionTree:
    def __init__(self):
        self.nodes = {}
        self.path = []

    def observe(self, event):
        identifier, host, user, pid = event
        if identifier in self.nodes:
            # A previous shell's prompt reappears after exit, SSH disconnect, etc.
            path = []
            current = identifier
            while current is not None:
                path.append(current)
                current = self.nodes[current].parent
            self.path = list(reversed(path))
            return False
        parent = self.path[-1] if self.path else None
        self.nodes[identifier] = Node(identifier, host, user, pid, parent)
        self.path.append(identifier)
        return True


class Viewer:
    def __init__(self, root):
        self.root = root
        self.model = SessionTree()
        self.closed = False
        root.title("BashGraph – Shell-Verlauf")
        root.geometry("620x450")
        root.minsize(360, 240)
        root.protocol("WM_DELETE_WINDOW", self.close)

        frame = ttk.Frame(root, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Shell-Verlauf", font=("TkDefaultFont", 15, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Blau: aktuelle Shell · Grün: aktiver Pfad · Grau: Verlauf").pack(anchor="w", pady=(2, 10))
        self.tree = ttk.Treeview(frame, show="tree", selectmode="none")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("history", foreground="#888888")
        self.tree.tag_configure("active", foreground="#08765c")
        self.tree.tag_configure("current", foreground="#ffffff", background="#275eaa")
        self.status = ttk.Label(frame, text="Warte auf den ersten Bash-Prompt …", wraplength=560)
        self.status.pack(anchor="w", pady=(10, 0))
        ttk.Label(frame, text="Fenster schließen beendet auch die BashGraph-Sitzung.").pack(anchor="w", pady=(5, 0))

    def close(self):
        self.closed = True

    def observe(self, event):
        new = self.model.observe(event)
        node = self.model.nodes[event[0]]
        if new:
            parent = self.model.nodes.get(node.parent)
            host_change = "  ⇢ Hostwechsel" if parent and parent.host != node.host else ""
            label = f"{node.user}@{node.host}  ·  bash PID {node.pid}{host_change}"
            self.tree.insert(node.parent or "", "end", iid=node.identifier, text=label, open=True)
        active = set(self.model.path)
        for identifier in self.model.nodes:
            tag = "current" if identifier == node.identifier else "active" if identifier in active else "history"
            self.tree.item(identifier, tags=(tag,), open=True)
        self.tree.see(node.identifier)
        self.status.config(text=f"Aktuell: {node.user}@{node.host}  ·  Tiefe: {len(self.model.path)}  ·  Verlauf: {len(self.model.nodes)} Shells")


def copy_winsize(master):
    try:
        size = fcntl.ioctl(sys.stdin.fileno(), termios.TIOCGWINSZ, b"\0" * 8)
        fcntl.ioctl(master, termios.TIOCSWINSZ, size)
    except OSError:
        pass


def write_all(fd, data):
    while data:
        count = os.write(fd, data)
        data = data[count:]


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("BashGraph benötigt ein interaktives Terminal für Ein- und Ausgabe.", file=sys.stderr)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        print(f"Grafikfenster konnte nicht geöffnet werden: {exc}", file=sys.stderr)
        return 1
    viewer = Viewer(root)
    original = termios.tcgetattr(sys.stdin.fileno())
    pid, master = pty.fork()
    if pid == 0:
        os.environ["BASHGRAPH_INTEGRATION"] = str(BASE / "bashgraph.sh")
        os.execvp("bash", ["bash", "--rcfile", str(BASE / "bootstrap.bash"), "-i"])

    parser = EventParser()
    old_winch = signal.getsignal(signal.SIGWINCH)
    signal.signal(signal.SIGWINCH, lambda *_: copy_winsize(master))
    def interrupt(signum, _frame):
        raise InterruptedError(f"Signal {signum}")
    old_handlers = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGHUP, signal.SIGTERM)}
    copy_winsize(master)
    status = 0
    try:
        tty.setraw(sys.stdin.fileno())
        while not viewer.closed:
            root.update()
            ready, _, _ = select.select([sys.stdin.fileno(), master], [], [], 0.05)
            if sys.stdin.fileno() in ready:
                data = os.read(sys.stdin.fileno(), 65536)
                if not data:
                    break
                write_all(master, data)
            if master in ready:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""  # Linux returns EIO when the slave closes.
                if not data:
                    break
                output, events = parser.feed(data)
                if output:
                    write_all(sys.stdout.fileno(), output)
                for event in events:
                    viewer.observe(event)
    except (BrokenPipeError, OSError, tk.TclError) as exc:
        status = 1
        error = str(exc)
    finally:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, original)
        signal.signal(signal.SIGWINCH, old_winch)
        for sig, handler in old_handlers.items():
            signal.signal(sig, handler)
        remaining = parser.flush()
        if remaining:
            write_all(sys.stdout.fileno(), remaining)
        os.close(master)
        # Closing the PTY sends SIGHUP to the session. Avoid waiting indefinitely.
        for _ in range(20):
            if os.waitpid(pid, os.WNOHANG)[0]:
                break
            time.sleep(0.05)
        else:
            try:
                os.kill(pid, signal.SIGHUP)
            except ProcessLookupError:
                pass
        root.destroy()
    if status:
        print(f"BashGraph wurde beendet: {error}", file=sys.stderr)
    return status


if __name__ == "__main__":
    from local_session import main as session_main
    sys.exit(session_main())