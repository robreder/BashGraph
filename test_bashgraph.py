import os
import pty
import re
import select
import shlex
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path

from bashgraph import BASE, EventParser, PREFIX, SessionTree, Viewer
from local_session import LocalSession


class ParserTests(unittest.TestCase):
    def test_fragmented_event_and_other_escape_sequences(self):
        parser = EventParser()
        data = b"hello\x1b[31m" + PREFIX + b"host:1:22;host;alice;123\x07world"
        output, events = bytearray(), []
        for byte in data:
            chunk, found = parser.feed(bytes([byte]))
            output.extend(chunk)
            events.extend(found)
        output.extend(parser.flush())
        self.assertEqual(bytes(output), b"hello\x1b[31mworld")
        self.assertEqual(events, [("host:1:22", "host", "alice", "123")])

    def test_invalid_and_incomplete_sequences_are_preserved(self):
        parser = EventParser()
        bad = PREFIX + b"id;host;user;not-a-pid\x07"
        output, events = parser.feed(bad + b"\x1b]7")
        self.assertEqual(output, bad)
        self.assertEqual(events, [])
        self.assertEqual(parser.flush(), b"\x1b]7")

    def test_unterminated_event_is_bounded(self):
        parser = EventParser()
        data = PREFIX + b"x" * 2000
        output, events = parser.feed(data)
        self.assertEqual(output + parser.flush(), data)
        self.assertEqual(events, [])


class ModelTests(unittest.TestCase):
    def test_return_and_branch_preserve_history(self):
        tree = SessionTree()
        local = ("a", "local", "u", "1")
        nested = ("b", "local", "u", "2")
        remote = ("c", "remote", "v", "3")
        other = ("d", "remote", "v", "4")
        for event in (local, nested, remote):
            tree.observe(event)
        self.assertEqual(tree.path, ["a", "b", "c"])
        tree.observe(local)
        self.assertEqual(tree.path, ["a"])
        tree.observe(other)
        self.assertEqual(tree.path, ["a", "d"])
        self.assertEqual(tree.nodes["c"].parent, "b")
        self.assertEqual(tree.nodes["d"].parent, "a")
        tree.observe(remote)
        self.assertEqual(tree.path, ["a", "b", "c"])


class ViewerTests(unittest.TestCase):
    def test_click_does_not_change_current_shell(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("No graphical display available")
        try:
            viewer = Viewer(root)
            first = ("a", "local", "u", "1")
            second = ("b", "local", "u", "2")
            viewer.observe(first)
            viewer.observe(second)
            root.update()
            x, y, width, height = viewer.tree.bbox("a")
            viewer.tree.event_generate("<Button-1>", x=x + width // 2, y=y + height // 2)
            viewer.tree.event_generate("<ButtonRelease-1>", x=x + width // 2, y=y + height // 2)
            root.update()
            self.assertEqual(viewer.tree.selection(), ())
            self.assertEqual(viewer.tree.item("a", "tags"), ("active",))
            self.assertEqual(viewer.tree.item("b", "tags"), ("current",))
            viewer.observe(first)
            self.assertEqual(viewer.tree.item("a", "tags"), ("current",))
            self.assertEqual(viewer.tree.item("b", "tags"), ("history",))
        finally:
            root.destroy()


class LocalSessionTests(unittest.TestCase):
    def test_launcher_restores_home_after_exit(self):
        self.check_launcher([str(BASE / "start-bashgraph.sh")])

    def test_python_entrypoint_restores_home_after_exit(self):
        self.check_launcher([sys.executable, str(BASE / "bashgraph.py")])

    def check_launcher(self, command):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("No graphical display available")
        root.destroy()
        with tempfile.TemporaryDirectory() as home:
            home = Path(home)
            rc = home / ".bashrc"
            rc.write_text("PS1='bashgraph-test> '\n")
            master, slave = pty.openpty()
            process = None
            try:
                process = subprocess.Popen(command, cwd=home,
                                           stdin=slave, stdout=slave, stderr=slave,
                                           env=dict(os.environ, HOME=str(home)),
                                           start_new_session=True)
                os.close(slave)
                slave = None
                output = b""
                deadline = time.monotonic() + 10
                while b"bashgraph-test> " not in output and time.monotonic() < deadline:
                    ready, _, _ = select.select([master], [], [], 0.1)
                    if ready:
                        output += os.read(master, 8192)
                    if process.poll() is not None:
                        break
                self.assertIn(b"bashgraph-test> ", output)
                self.assertTrue((home / ".bashgraph.sh").exists())
                self.assertIn("BashGraph temporary", rc.read_text())
                os.write(master, b"bash -ic 'declare -F _bashgraph_emit && echo INTEGRATION_OK'\n")
                deadline = time.monotonic() + 10
                output = b""
                while b"_bashgraph_emit\r\nINTEGRATION_OK" not in output and time.monotonic() < deadline:
                    ready, _, _ = select.select([master], [], [], 0.1)
                    if ready:
                        output += os.read(master, 8192)
                    if process.poll() is not None:
                        break
                self.assertIn(b"_bashgraph_emit\r\nINTEGRATION_OK", output)
                os.write(master, b"exit\n")
                self.assertEqual(process.wait(timeout=10), 0)
                self.assertEqual(rc.read_text(), "PS1='bashgraph-test> '\n")
                self.assertFalse((home / ".bashgraph.sh").exists())
                self.assertFalse((home / ".bashgraph-local.lock").exists())
            finally:
                if process is not None and process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
                os.close(master)
                if slave is not None:
                    os.close(slave)

    def test_symlink_and_user_edits_are_preserved(self):
        with tempfile.TemporaryDirectory() as home:
            home = Path(home)
            original = home / "real-rc"
            original.write_bytes(b"# original without newline")
            (home / ".bashrc").symlink_to(original)
            session = LocalSession(home, BASE / "bashgraph.sh")
            session.setup()
            self.assertTrue((home / ".bashrc").is_symlink())
            self.assertTrue((home / ".bashgraph.sh").exists())
            with original.open("ab") as rc:
                rc.write(b"# user edit\n")
            with self.assertRaises(RuntimeError):
                LocalSession(home, BASE / "bashgraph.sh").setup()
            session.cleanup()
            self.assertTrue((home / ".bashrc").is_symlink())
            self.assertEqual(original.read_bytes(), b"# original without newline\n# user edit\n")
            self.assertFalse((home / ".bashgraph.sh").exists())
            self.assertFalse((home / ".bashgraph-local.lock").exists())

    def test_existing_integration_never_overwritten_or_removed(self):
        with tempfile.TemporaryDirectory() as home:
            home = Path(home)
            target = home / ".bashgraph.sh"
            target.write_bytes(b"user file")
            session = LocalSession(home, BASE / "bashgraph.sh")
            with self.assertRaises(RuntimeError):
                session.setup()
            self.assertEqual(target.read_bytes(), b"user file")
            self.assertFalse((home / ".bashrc").exists())
            self.assertFalse((home / ".bashgraph-local.lock").exists())
            target.write_bytes((BASE / "bashgraph.sh").read_bytes())
            session = LocalSession(home, BASE / "bashgraph.sh")
            session.setup()
            session.cleanup()
            self.assertTrue(target.exists())
            self.assertFalse((home / ".bashrc").exists())

    def test_changed_integration_is_not_deleted(self):
        with tempfile.TemporaryDirectory() as home:
            home = Path(home)
            session = LocalSession(home, BASE / "bashgraph.sh")
            session.setup()
            (home / ".bashgraph.sh").write_bytes(b"modified")
            session.cleanup()
            self.assertEqual((home / ".bashgraph.sh").read_bytes(), b"modified")
            self.assertFalse((home / ".bashrc").exists())


class SSHInstallTests(unittest.TestCase):
    def test_failed_setup_falls_back_and_remote_commands_bypass_setup(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            ssh = base / "ssh"
            ssh.write_text('''#!/usr/bin/env bash
printf '%s\\n' BEGIN "$@" END >> "$SSH_LOG"
if [[ ${!#} == *'umask 077'* ]]; then exit 1; fi
exit 17
''')
            ssh.chmod(0o755)
            env = dict(os.environ, PATH=f"{base}:{os.environ['PATH']}",
                       SSH_LOG=str(base / "log"), BASHGRAPH_AUTO_INSTALL="1")
            master, slave = pty.openpty()
            try:
                script = (f"source {shlex.quote(str(BASE / 'bashgraph.sh'))}; "
                          "ssh example; ssh example echo hello; "
                          "ssh -o StrictHostKeyChecking=yes example")
                result = subprocess.run(["bash", "--noprofile", "--norc", "-ic", script],
                                        stdin=slave, stdout=slave, stderr=slave,
                                        env=env, timeout=10)
            finally:
                os.close(master)
                os.close(slave)
            self.assertEqual(result.returncode, 17)
            log = (base / "log").read_text()
            self.assertEqual(log.count("umask 077"), 1)
            self.assertIn("BEGIN\nexample\nEND", log)
            self.assertIn("BEGIN\nexample\necho\nhello\nEND", log)
            self.assertIn("BEGIN\n-o\nStrictHostKeyChecking=yes\nexample\nEND", log)

    def test_session_cleanup_and_existing_files(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            remote = base / "remote"
            remote.mkdir()
            (remote / ".bashrc").write_text("PS1='remote> '\n")
            (remote / ".bashgraph.sh").write_text("# existing integration\n")
            ssh = base / "ssh"
            ssh.write_text('''#!/usr/bin/env bash
printf '%s\\n' BEGIN "$@" END >> "$SSH_LOG"
if [[ ${!#} == *'umask 077'* || ${!#} == BASHGRAPH_SESSION_DIR=* ]]; then
    HOME=$REMOTE_HOME exec bash -c "${!#}"
else
    exit 17
fi
''')
            ssh.chmod(0o755)
            env = dict(os.environ, PATH=f"{base}:{os.environ['PATH']}",
                       SSH_LOG=str(base / "log"), REMOTE_HOME=str(remote),
                       BASHGRAPH_AUTO_INSTALL="1")
            master, slave = pty.openpty()
            process = None
            try:
                script = (f"source {shlex.quote(str(BASE / 'bashgraph.sh'))}; "
                          "ssh -p 2222 example; printf 'SESSION_DONE\\n'")
                process = subprocess.Popen(["bash", "--noprofile", "--norc", "-ic", script],
                                           stdin=slave, stdout=slave, stderr=slave, env=env)
                os.close(slave)
                slave = None
                parser = EventParser()

                def prompt():
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline:
                        ready, _, _ = select.select([master], [], [], deadline - time.monotonic())
                        if ready:
                            _, events = parser.feed(os.read(master, 65536))
                            if events:
                                return events[-1]
                    self.fail("No remote prompt received")

                first = prompt()
                log = (base / "log").read_text()
                match = re.search(r"BASHGRAPH_SESSION_DIR=(/tmp/bashgraph\.[A-Za-z0-9]{10})", log)
                self.assertIsNotNone(match)
                session = Path(match.group(1))
                self.assertTrue(session.is_dir())
                self.assertEqual((session / "integration").read_bytes(), (BASE / "bashgraph.sh").read_bytes())
                os.write(master, b"bash\n")
                nested = prompt()
                self.assertNotEqual(first[0], nested[0])
                os.write(master, b"exit\n")
                self.assertEqual(prompt(), first)
                self.assertTrue(session.is_dir())
                os.write(master, b"exit\n")
                self.assertEqual(process.wait(timeout=10), 0)
                self.assertFalse(session.exists())
                self.assertEqual((remote / ".bashrc").read_text(), "PS1='remote> '\n")
                self.assertEqual((remote / ".bashgraph.sh").read_text(), "# existing integration\n")
                self.assertIn("-p\n2222\n-T\n--\nexample", log)
                self.assertIn("-tt\n-p\n2222\nexample", log)
            finally:
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait()
                os.close(master)
                if slave is not None:
                    os.close(slave)


class BashIntegrationTests(unittest.TestCase):
    def test_nested_bash_and_exit(self):
        with tempfile.TemporaryDirectory() as home:
            integration = shlex.quote(str(BASE / "bashgraph.sh"))
            Path(home, ".bashrc").write_text(f"PS1='test> '\nsource {integration}\nsource {integration}\n")
            pid, master = pty.fork()
            if pid == 0:
                os.environ["HOME"] = home
                os.environ["BASHGRAPH_INTEGRATION"] = str(BASE / "bashgraph.sh")
                os.execvp("bash", ["bash", "--rcfile", str(BASE / "bootstrap.bash"), "-i"])
            parser = EventParser()

            def next_prompt():
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([master], [], [], max(0, deadline - time.monotonic()))
                    if ready:
                        _, events = parser.feed(os.read(master, 65536))
                        if events:
                            self.assertEqual(len(events), 1, "integration should not be installed twice")
                            return events[0]
                self.fail("No BashGraph prompt received")

            try:
                first = next_prompt()
                os.write(master, b"bash\n")
                second = next_prompt()
                self.assertNotEqual(first[0], second[0])
                os.write(master, b"exit\n")
                returned = next_prompt()
                self.assertEqual(returned, first)
                os.write(master, b"exit\n")
                _, status = os.waitpid(pid, 0)
                self.assertEqual(os.waitstatus_to_exitcode(status), 0)
                pid = None
            finally:
                os.close(master)
                if pid is not None:
                    try:
                        os.kill(pid, 9)
                    except ProcessLookupError:
                        pass
                    os.waitpid(pid, 0)


if __name__ == "__main__":
    unittest.main()