"""Start, stop, restart or reset Blip: `pythonw blip_control.pyw start|stop|restart|reset`.

The shortcuts in this folder run this without a console window.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BLIP = HERE / "blip.pyw"
SETTINGS = HERE / "blip_settings.json"
NO_WINDOW = subprocess.CREATE_NO_WINDOW
# Windows PowerShell by its full path, so a trimmed PATH can't hide it.
POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32",
                          "WindowsPowerShell", "v1.0", "powershell.exe")
if not os.path.exists(POWERSHELL):
    POWERSHELL = "powershell"


def blip_processes():
    """IDs of the Python processes running blip.pyw (not this helper)."""
    script = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%' or Name = 'Blip.exe'\" | "
              "Where-Object { $_.CommandLine -match 'blip\\.pyw' -and "
              "$_.CommandLine -notmatch 'blip_control' } | "
              "ForEach-Object { $_.ProcessId }")
    out = subprocess.run([POWERSHELL, "-NoProfile", "-Command", script],
                         capture_output=True, text=True, creationflags=NO_WINDOW).stdout
    return [int(line) for line in out.split() if line.strip().isdigit()]


def stop():
    pids = blip_processes()
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                       creationflags=NO_WINDOW)
    for _ in range(30):  # wait until it is really gone, so a restart isn't refused
        if not blip_processes():
            break
        time.sleep(0.1)


def start():
    if blip_processes():
        return  # already running
    own = HERE / "runtime" / "Blip.exe"  # Blip's own Python (tools/make_runtime.py)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = own if own.exists() else pythonw if pythonw.exists() else Path(sys.executable)
    subprocess.Popen([str(exe), str(BLIP)],
                     cwd=HERE, creationflags=subprocess.DETACHED_PROCESS | NO_WINDOW)


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "start"
    if action == "start":
        start()
    elif action == "stop":
        stop()
    elif action == "restart":
        stop()
        start()
    elif action == "reset":  # forget the size and Quiet mode, then start fresh
        stop()
        SETTINGS.unlink(missing_ok=True)
        start()


if __name__ == "__main__":
    main()
