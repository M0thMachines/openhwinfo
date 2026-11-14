"""Drive `python3 -m ohi tui` inside a real pty, capture ~5s of rendered output."""
import os
import pty
import signal
import sys
import time

TERM_W, TERM_H = 150, 45
pid, fd = pty.fork()
if pid == 0:
    os.environ["TERM"] = "xterm-256color"
    os.environ["COLUMNS"] = str(TERM_W)
    os.environ["LINES"] = str(TERM_H)
    os.execvp("python3", ["python3", "-m", "ohi", "tui", "--interval", "1"])

time.sleep(5)
os.kill(pid, signal.SIGINT)
out = b""
deadline = time.time() + 3
while time.time() < deadline:
    try:
        d = os.read(fd, 65536)
    except OSError:
        break
    if not d:
        break
    out += d
os.waitpid(pid, 0)
text = out.decode("utf-8", "replace")
# strip ANSI for a readable proof-of-render
import re
clean = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", clean)
lines = [l.rstrip() for l in clean.splitlines() if l.strip()]
sys.stdout.write("\n".join(lines[-45:]))
