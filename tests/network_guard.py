"""Fail closed on Python network/subprocess use in the trusted HA fixtures."""
import os
from pathlib import Path
import socket
import sys


def deny_network(event, args):
    if event in {"socket.bind", "socket.connect", "socket.sendto", "socket.sendmsg",
                 "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "subprocess.Popen"}:
        raise PermissionError("network and child processes are disabled for HA fixtures")


sys.addaudithook(deny_network)
with socket.socket() as probe:
    try:
        probe.bind(("127.0.0.1", 0))
    except PermissionError:
        pass
    else:
        raise AssertionError("fixture network guard inactive")
assert Path(os.environ["TMPDIR"]).resolve().is_relative_to(Path.cwd() / ".run")
