#!/usr/bin/env python3
"""Temporarily install the local Bash integration for one BashGraph session."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import uuid

BASE = Path(__file__).resolve().parent


class LocalSession:
    def __init__(self, home, integration):
        self.home = Path(home)
        self.integration = Path(integration)
        self.target = self.home / ".bashgraph.sh"
        # Preserve ~/.bashrc itself when it is a symbolic link.
        self.rc = (self.home / ".bashrc").resolve()
        self.lock = self.home / ".bashgraph-local.lock"
        self.created_target = False
        self.created_rc = False
        self.target_identity = None
        self.rc_identity = None
        self.block = None
        self.installed_data = None
        self.locked = False

    @staticmethod
    def identity(path):
        stat = path.stat()
        return stat.st_dev, stat.st_ino

    def setup(self):
        try:
            self.lock.mkdir(mode=0o700)
        except FileExistsError:
            raise RuntimeError("Eine lokale BashGraph-Sitzung läuft bereits oder das Lock ist veraltet.")
        self.locked = True
        try:
            data = self.integration.read_bytes()
            self.installed_data = data
            if self.target.is_symlink():
                raise RuntimeError("~/.bashgraph.sh ist ein symbolischer Link; keine Änderung vorgenommen.")
            try:
                with self.target.open("xb") as output:
                    self.created_target = True
                    self.target_identity = self.identity(self.target)
                    output.write(data)
            except FileExistsError:
                if not self.target.is_file() or self.target.read_bytes() != data:
                    raise RuntimeError("~/.bashgraph.sh existiert bereits mit anderem Inhalt; sie wird nicht überschrieben.")
            try:
                with self.rc.open("xb"):
                    self.created_rc = True
            except FileExistsError:
                pass
            if not self.rc.is_file():
                raise RuntimeError("Das Ziel von ~/.bashrc ist keine reguläre Datei.")
            self.rc_identity = self.identity(self.rc)
            with self.rc.open("rb+") as rc:
                rc.seek(0, os.SEEK_END)
                length = rc.tell()
                if length:
                    rc.seek(-1, os.SEEK_END)
                    separator = b"" if rc.read(1) == b"\n" else b"\n"
                else:
                    separator = b""
                token = uuid.uuid4().hex.encode("ascii")
                self.block = (separator + b"# BashGraph temporary " + token + b" begin\n"
                              + b'source "$HOME/.bashgraph.sh"\n'
                              + b"# BashGraph temporary " + token + b" end\n")
                rc.seek(0, os.SEEK_END)
                rc.write(self.block)
        except BaseException:
            self.cleanup()
            raise

    def cleanup(self):
        warnings = []
        rc_clean = True
        if self.block is not None:
            try:
                if self.identity(self.rc) != self.rc_identity:
                    raise RuntimeError("~/.bashrc wurde ersetzt")
                with self.rc.open("rb+") as rc:
                    contents = rc.read()
                    if contents.count(self.block) != 1:
                        raise RuntimeError("temporärer Block in ~/.bashrc wurde verändert")
                    before, after = contents.split(self.block, 1)
                    separator = b"\n" if after and self.block.startswith(b"\n") else b""
                    updated = before + separator + after
                    rc.seek(0)
                    rc.write(updated)
                    rc.truncate()
                if self.created_rc and not updated:
                    self.rc.unlink()
            except (OSError, RuntimeError) as exc:
                rc_clean = False
                warnings.append(f"Lokale .bashrc nicht automatisch bereinigt: {exc}")
            self.block = None
        if self.created_target and rc_clean:
            try:
                if self.identity(self.target) != self.target_identity or self.target.read_bytes() != self.installed_data:
                    raise RuntimeError("Datei wurde verändert oder ersetzt")
                self.target.unlink()
            except (OSError, RuntimeError) as exc:
                warnings.append(f"~/.bashgraph.sh nicht automatisch entfernt: {exc}")
        elif self.created_target:
            warnings.append("~/.bashgraph.sh bleibt erhalten, da ~/.bashrc nicht bereinigt werden konnte.")
        self.created_target = False
        if self.locked:
            try:
                self.lock.rmdir()
            except OSError as exc:
                warnings.append(f"Lokales Lock nicht entfernt: {exc}")
            self.locked = False
        for warning in warnings:
            print(f"BashGraph: {warning}", file=sys.stderr)


def main():
    session = LocalSession(Path.home(), BASE / "bashgraph.sh")
    process = None

    def interrupted(signum, _frame):
        raise InterruptedError(f"Signal {signum}")

    previous_handlers = {sig: signal.signal(sig, interrupted)
                         for sig in (signal.SIGHUP, signal.SIGTERM)}
    try:
        session.setup()
        runner = "import sys; sys.path.insert(0, sys.argv[1]); from bashgraph import main; sys.exit(main())"
        process = subprocess.Popen([sys.executable, "-c", runner, str(BASE), *sys.argv[1:]])
        return process.wait()
    except (OSError, RuntimeError, InterruptedError, KeyboardInterrupt) as exc:
        print(f"BashGraph: {exc or 'Abgebrochen'}", file=sys.stderr)
        return 1
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        session.cleanup()
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    sys.exit(main())