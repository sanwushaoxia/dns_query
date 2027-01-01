import ipaddress
import re
import socket
import ssl
from functools import lru_cache
from http.client import HTTPException, HTTPResponse


def normalize(domain):
    name = domain.strip().removesuffix(".").encode("idna").decode("ascii").lower()
    if len(name) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s)
        for s in name.split(".")
    ):
        raise ValueError(f"Invalid domain {domain!r}")
    return name


def valid_ip(value, kind):
    try:
        return (
            isinstance(value, str)
            and "%" not in value
            and ipaddress.ip_address(value).version == {"A": 4, "AAAA": 6}[kind]
        )
    except ValueError:
        return False


@lru_cache(maxsize=1)
def context():
    return ssl.create_default_context()


def verify(domain, ip, mode, timeout):
    try:
        with (
            socket.create_connection((ip, 443), timeout) as raw,
            context().wrap_socket(raw, server_hostname=domain) as stream,
        ):
            if mode == "https":
                stream.sendall(
                    f"HEAD / HTTP/1.1\r\nHost: {domain}\r\nUser-Agent: dns-query/0.2\r\nConnection: close\r\n\r\n".encode(
                        "ascii"
                    )
                )
                with HTTPResponse(stream) as response:
                    response.begin()
                    return 200 <= response.status < 400
            return True
    except (OSError, HTTPException):
        return False
