"""Best-effort subprocess isolation helpers."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from typing import Sequence


def _in_docker() -> bool:
    from pathlib import Path

    if Path("/.dockerenv").exists():
        return True
    try:
        cgroup = Path("/proc/1/cgroup").read_text(encoding="utf-8")
        return "docker" in cgroup or "containerd" in cgroup
    except OSError:
        return False


def network_isolation_preflight() -> str:
    """Explain network limits in this environment."""
    from pathlib import Path

    lines = [
        "Child adapter processes receive DRAWERRR_NO_NETWORK=1 to signal adapters "
        "must not use the network.",
        "",
    ]

    linux = platform.system() == "Linux"
    unshare = shutil.which("unshare") if linux else None
    unshare_ok = False
    if unshare:
        try:
            probe = subprocess.run(
                [unshare, "--net", "--", "true"],
                capture_output=True,
                timeout=5,
                check=False,
            )
            unshare_ok = probe.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            unshare_ok = False

    if unshare_ok:
        lines.append(
            "On this Linux host, the harness wraps each case in `unshare --net` "
            "(new network namespace with no external interfaces) before running "
            "the adapter. This is best-effort isolation, not a full sandbox."
        )
    elif linux:
        lines.append(
            "On this Linux host, `unshare --net` is not available or not permitted "
            "(common outside a privileged container). Case subprocesses still run "
            "with DRAWERRR_NO_NETWORK=1, but outbound network is **not** blocked by "
            "the harness here."
        )
    else:
        lines.append(
            f"Network namespaces are not used on {platform.system()}. "
            "Adapters should honor DRAWERRR_NO_NETWORK=1; the harness does not "
            "block outbound network on this OS."
        )

    in_docker = Path("/.dockerenv").exists() or _in_docker()
    lines.append("")
    if in_docker:
        lines.append(
            "You are inside a Docker image. For jury-style isolation, run the "
            "container with `docker run --network none` (see Makefile "
            "docker-run-no-network). That removes container networking entirely."
        )
    else:
        lines.append(
            "You are **outside** Docker. Linux `unshare --net` isolation only applies "
            "when the host allows it; it is not equivalent to `docker run --network none`. "
            "For reproducible no-network runs, use the provided Dockerfile target "
            "`make docker-run-no-network`, which runs `docker run --network none ...`."
        )

    return "\n".join(lines)


_UNSHARE_NET_OK: bool | None = None


def _unshare_net_available() -> bool:
    global _UNSHARE_NET_OK
    if _UNSHARE_NET_OK is not None:
        return _UNSHARE_NET_OK
    if platform.system() != "Linux":
        _UNSHARE_NET_OK = False
        return False
    unshare = shutil.which("unshare")
    if not unshare:
        _UNSHARE_NET_OK = False
        return False
    try:
        probe = subprocess.run(
            [unshare, "--net", "--", "true"],
            capture_output=True,
            timeout=5,
            check=False,
        )
        _UNSHARE_NET_OK = probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        _UNSHARE_NET_OK = False
    return _UNSHARE_NET_OK


def _prepend_unshare(cmd: Sequence[str]) -> list[str]:
    if not _unshare_net_available():
        return list(cmd)
    unshare = shutil.which("unshare")
    assert unshare is not None
    return [unshare, "--net", "--", *cmd]


def run_isolated(
    cmd: Sequence[str],
    *,
    timeout: float,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
    no_net_isolation: bool = False,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    if no_net_isolation:
        # Opt-in local-model mode: keep loopback reachable and override an
        # inherited DRAWERRR_NO_NETWORK=1 (for example from the Docker image).
        full_env["DRAWERRR_NO_NETWORK"] = "0"
        isolated_cmd = list(cmd)
    else:
        full_env.setdefault("DRAWERRR_NO_NETWORK", "1")
        isolated_cmd = _prepend_unshare(cmd)
    return subprocess.run(
        isolated_cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=full_env,
        cwd=cwd,
        check=False,
    )