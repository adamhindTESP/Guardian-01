"""Linux-only throwaway CLI launcher. Apply kernel deny rules before any package imports."""
import ctypes as c
import errno, os, socket, sys, subprocess
from pathlib import Path

if not (sys.flags.isolated and sys.flags.no_site and __debug__):
    raise RuntimeError("Invoke with python3 -IBS.")
root = Path(__file__).resolve().parent
os.umask(0o077)

lib = c.CDLL("libseccomp.so.2")
lib.seccomp_init.argtypes = [c.c_uint32]
lib.seccomp_init.restype = c.c_void_p
lib.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
lib.seccomp_rule_add.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint]
lib.seccomp_load.argtypes = [c.c_void_p]
lib.seccomp_release.argtypes = [c.c_void_p]
ctx = lib.seccomp_init(0x7fff0000)
assert ctx
for name in ("socket socketpair bind listen accept accept4 connect sendto sendmsg sendmmsg "
             "recvfrom recvmsg recvmmsg shutdown setsockopt io_uring_setup io_uring_enter "
             "io_uring_register").split():
    nr = lib.seccomp_syscall_resolve_name(name.encode())
    assert nr >= 0 and lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0) == 0, name
assert lib.seccomp_load(ctx) == 0
lib.seccomp_release(ctx)
probe = """import errno, socket
for domain in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
    try:
        socket.socket(domain, socket.SOCK_STREAM)
    except PermissionError as exc:
        assert exc.errno == errno.EPERM
    else:
        raise RuntimeError('no socket block')
print('child kernel socket denial confirmed AF_INET AF_INET6 AF_UNIX')
"""
exec(probe)
subprocess.run([sys.executable,'-IBS','-c',probe], check=True,env={},close_fds=True)
if len(sys.argv) < 2:
    raise SystemExit("Supply the command to run inside the inherited socket filter.")
base = Path(sys.executable).parent
env = dict(PATH=str(base)+":/usr/bin:/bin", LANG="C.UTF-8", HOME="/nonexistent",
           PYTHONNOUSERSITE="1",PYTHONSAFEPATH="1",PYTHONDONTWRITEBYTECODE="1",
           DRAWERRR_NO_NETWORK="1",TZ="UTC", PIP_CONFIG_FILE=os.devnull)
if "OUT" in os.environ:
    env["OUT"]=os.environ["OUT"]
sys.stdout.flush()
raise SystemExit(subprocess.run(sys.argv[1:],env=env,stdin=subprocess.DEVNULL,
                               close_fds=True,check=False).returncode)
