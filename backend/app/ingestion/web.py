"""Fetch a user-supplied URL without letting it reach private infrastructure (SSRF).

The hostname is resolved once, every address is checked, and the connection is made to that exact
address, so a DNS answer that changes between check and use cannot redirect us. Redirects are
followed by hand and re-checked.
"""
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

from app.ingestion.types import IngestionError

MAX_BYTES = 5 * 1024 * 1024


def public_address(host: str, port: int) -> str:
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except socket.gaierror:
        raise IngestionError("The address could not be found") from None
    for address in found:
        ip = ipaddress.ip_address(address.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise IngestionError("Only public web addresses can be imported")
    return sorted(found, key=lambda a: ":" in a)[0]


def fetch(url: str) -> tuple[bytes, str]:
    for _ in range(5):
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username:
            raise IngestionError("Enter a normal http:// or https:// address")
        try:
            port = parts.port or (443 if parts.scheme == "https" else 80)
        except ValueError:
            raise IngestionError("Enter a normal http:// or https:// address") from None
        if port not in {80, 443}:
            raise IngestionError("Only ports 80 and 443 are allowed")
        ip = public_address(parts.hostname, port)
        host = f"[{ip}]" if ":" in ip else ip
        target = parts._replace(netloc=f"{host}:{port}", fragment="").geturl()
        try:
            with (httpx.Client(timeout=15, trust_env=False) as client,
                  client.stream("GET", target, headers={"Host": parts.netloc, "User-Agent": "RecallX/1.0"},
                                extensions={"sni_hostname": parts.hostname}) as response):
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                if response.status_code != 200:
                    raise IngestionError(f"The site answered with status {response.status_code}")
                if "html" not in response.headers.get("content-type", ""):
                    raise IngestionError("The address does not point to a web page")
                body = b""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise IngestionError("The page is larger than 5 MB")
                return body, url
        except httpx.HTTPError:
            raise IngestionError("The page could not be downloaded") from None
    raise IngestionError("The page redirected too many times")
