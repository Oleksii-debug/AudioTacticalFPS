"""Drop the namespace bootstrap to the original runner before any package import."""
from __future__ import annotations

import os
from pathlib import Path
import pwd
import subprocess
import sys


def main():
    if len(sys.argv) < 7 or os.geteuid() != 0 or sys.platform != "linux":
        raise RuntimeError("Use the fixed Linux namespace bootstrap.")
    uid, gid = int(sys.argv[1]), int(sys.argv[2])
    host, python, helper = sys.argv[3:6]
    account = pwd.getpwuid(uid)
    if uid == 0 or account.pw_gid != gid or os.readlink("/proc/self/ns/net") == host:
        raise RuntimeError("Wrong original runner or missing native network isolation.")
    if not Path(python).is_absolute() or not Path(helper).is_absolute():
        raise RuntimeError("Namespace execution paths must be absolute.")
    subprocess.run(["/usr/sbin/ip", "link", "set", "lo", "up"], check=True, timeout=5)
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    if os.getuid() != uid or os.geteuid() != uid or os.getgid() != gid:
        raise RuntimeError("The namespace did not drop root authority.")
    environment = {
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
    }
    os.execve(python, [python, "-I", "-B", "-X", "utf8", helper, *sys.argv[6:]], environment)


if __name__ == "__main__":
    main()
