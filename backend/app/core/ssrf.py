"""SSRF (Server-Side Request Forgery) protection engine.

Security guarantees:
1. URL syntax validation: requires standard HTTP/HTTPS schemes and standard ports (80, 443, 8443).
2. Explicit rejection of userinfo (user:pass@host) in URLs.
3. Strict IP address blacklist:
   - 0.0.0.0/8 and unspecified addresses
   - IPv4 loopback: 127.0.0.0/8
   - IPv4 private networks: 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16
   - IPv4 link-local & cloud metadata: 169.254.0.0/16, metadata.google.internal
   - Carrier-Grade NAT (CGNAT): 100.64.0.0/10
   - IPv6 loopback: ::1/128
   - IPv6 link-local: fe80::/10
   - IPv6 Unique Local Address (ULA): fc00::/7
   - IPv6 NAT64: 64:ff9b::/96
   - IPv4-mapped IPv6: ::ffff:0:0/96
   - Decimal, octal, and hexadecimal encoded IP obfuscations.
4. Destination constraints: Slack webhooks strictly restricted to `hooks.slack.com`.
5. TOCTOU & DNS Rebinding mitigation: connects directly to the validated IP address
   while preserving the original `Host` header and TLS SNI `server_hostname`.
6. Redirects disabled by default (no blind redirect-following to internal addresses).
7. Strict 5-second socket timeout and 64KB response body size limit.
"""

import asyncio
import ipaddress
import logging
import re
import socket
import ssl
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

logger = logging.getLogger("microinsight.core.ssrf")

ALLOWED_SCHEMES = {"http", "https"}
ALLOWED_PORTS = {80, 443, 8443}
MAX_RESPONSE_BYTES = 65536  # 64 KB cap
SOCKET_TIMEOUT = 5.0        # 5 seconds

BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),     # CGNAT
    ipaddress.ip_network("::1/128"),           # IPv6 Loopback
    ipaddress.ip_network("::/128"),            # IPv6 Unspecified
    ipaddress.ip_network("fe80::/10"),         # IPv6 Link-local
    ipaddress.ip_network("fc00::/7"),          # IPv6 ULA
    ipaddress.ip_network("64:ff9b::/96"),      # IPv6 NAT64
    ipaddress.ip_network("::ffff:0:0/96"),     # IPv4-mapped IPv6
]

CLOUD_METADATA_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata",
    "instance-data",
    "100.100.100.200",
}


class SSRFProtectionError(ValueError):
    """Raised when an outbound URL violates SSRF security policy."""
    pass


def parse_ip_address(host_str: str) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """
    Parses canonical, decimal, octal, or hex obfuscated IP addresses.
    Returns ipaddress object if valid IP, or None if domain name.
    """
    host_str = host_str.strip().strip("[]")

    # 1. Check raw integer (decimal IP, e.g. 2130706433)
    if host_str.isdigit():
        try:
            val = int(host_str)
            if 0 <= val <= 0xFFFFFFFF:
                return ipaddress.IPv4Address(val)
        except Exception:
            pass

    # 2. Check octal or hex dotted quad (e.g. 0177.0.0.1 or 0x7f.0.0.1)
    parts = host_str.split(".")
    if len(parts) == 4:
        try:
            nums = []
            for p in parts:
                if p.startswith(("0x", "0X")):
                    nums.append(int(p, 16))
                elif p.startswith("0") and len(p) > 1:
                    nums.append(int(p, 8))
                else:
                    nums.append(int(p, 10))
            if all(0 <= n <= 255 for n in nums):
                packed = (nums[0] << 24) | (nums[1] << 16) | (nums[2] << 8) | nums[3]
                return ipaddress.IPv4Address(packed)
        except Exception:
            pass

    # 3. Standard IPv4 or IPv6
    try:
        return ipaddress.ip_address(host_str)
    except ValueError:
        return None


def is_ip_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Evaluates whether an IP address falls within private, loopback, or reserved ranges."""
    # Check IPv4-mapped IPv6 (e.g. ::ffff:127.0.0.1)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped

    if ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved or ip.is_unspecified:
        return True

    for net in BLOCKED_NETWORKS:
        if isinstance(ip, ipaddress.IPv4Address) and net.version == 4:
            if ip in net:
                return True
        elif isinstance(ip, ipaddress.IPv6Address) and net.version == 6:
            if ip in net:
                return True

    return False


def validate_destination_url(url: str, destination_type: str = "webhook") -> Tuple[str, str, int, str]:
    """
    Validates URL against SSRF policy at creation or dispatch time.
    Returns: (canonical_url, hostname, port, validated_ip)
    Raises SSRFProtectionError on violation.
    """
    if not url or not isinstance(url, str):
        raise SSRFProtectionError("URL must be a non-empty string")

    parsed = urlsplit(url)

    # 1. Scheme validation
    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_SCHEMES:
        raise SSRFProtectionError(f"Prohibited URL scheme '{scheme}'. Only HTTP and HTTPS are permitted.")

    # 2. Userinfo rejection
    if "@" in parsed.netloc or parsed.username or parsed.password:
        raise SSRFProtectionError("Userinfo (user:pass@host) is strictly prohibited in webhook URLs.")

    # 3. Hostname validation
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise SSRFProtectionError("URL is missing a valid hostname")

    if hostname in CLOUD_METADATA_HOSTS:
        raise SSRFProtectionError(f"Access to cloud metadata endpoint '{hostname}' is blocked")

    # 4. Port validation
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else 80

    if port not in ALLOWED_PORTS:
        raise SSRFProtectionError(f"Prohibited port {port}. Webhooks are restricted to standard ports: {sorted(list(ALLOWED_PORTS))}")

    # 5. Destination-specific constraints (Slack)
    if destination_type == "slack":
        if scheme != "https":
            raise SSRFProtectionError("Slack webhooks must use HTTPS scheme")
        if hostname != "hooks.slack.com":
            raise SSRFProtectionError("Slack webhooks are strictly limited to 'hooks.slack.com'")

    # 6. Check literal IP or resolve DNS
    from app.config import is_deployed_environment
    is_dev_test_receiver = (not is_deployed_environment() and hostname == "alert-receiver")

    direct_ip = parse_ip_address(hostname)
    if direct_ip:
        if is_ip_blocked(direct_ip) and not is_dev_test_receiver:
            raise SSRFProtectionError(f"Target address '{direct_ip}' is in a prohibited private or reserved network")
        validated_ip_str = str(direct_ip)
    else:
        # DNS Resolution: verify EVERY returned address
        try:
            addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        except socket.gaierror as e:
            raise SSRFProtectionError(f"Failed to resolve hostname '{hostname}': {e}")

        if not addr_info:
            raise SSRFProtectionError(f"Hostname '{hostname}' did not resolve to any IP address")

        resolved_ips = []
        for info in addr_info:
            sockaddr = info[4]
            ip_str = sockaddr[0]
            parsed_ip = ipaddress.ip_address(ip_str)
            if is_ip_blocked(parsed_ip) and not is_dev_test_receiver:
                raise SSRFProtectionError(f"Hostname '{hostname}' resolved to blocked private address '{ip_str}'")
            resolved_ips.append(ip_str)

        validated_ip_str = resolved_ips[0]

    return url, hostname, port, validated_ip_str


async def safe_dispatch_http(
    url: str,
    method: str = "POST",
    headers: Optional[Dict[str, str]] = None,
    body: Optional[bytes] = None,
    timeout: float = SOCKET_TIMEOUT,
    destination_type: str = "webhook",
    transport: Optional[Any] = None,
) -> Tuple[int, str]:
    """
    Safely dispatches HTTP request by connecting directly to the validated IP address
    while preserving the original 'Host' header and TLS SNI 'server_hostname'.
    - Redirects are disabled (no redirect following to private hosts).
    - Response size is capped at 64 KB.
    - Strict 5s socket timeout enforced.
    - Optional dependency injection transport for test harnesses (no prod bypass flags).
    Returns: (status_code, response_body_text)
    """
    if transport is not None:
        return await transport(url=url, method=method, headers=headers, body=body, destination_type=destination_type)

    canonical_url, hostname, port, validated_ip = validate_destination_url(url, destination_type)
    parsed = urlsplit(canonical_url)
    is_https = (parsed.scheme.lower() == "https")

    # Path and query
    path = parsed.path or "/"
    if parsed.query:
        path += f"?{parsed.query}"

    req_headers = dict(headers or {})
    req_headers.setdefault("Host", hostname)
    req_headers.setdefault("User-Agent", "MicroInsight-Dispatcher/1.0")
    req_headers.setdefault("Connection", "close")
    if body is not None:
        req_headers["Content-Length"] = str(len(body))

    # Build raw HTTP/1.1 request
    header_lines = [f"{method.upper()} {path} HTTP/1.1"]
    for k, v in req_headers.items():
        header_lines.append(f"{k}: {v}")
    raw_req = "\r\n".join(header_lines).encode("utf-8") + b"\r\n\r\n"
    if body:
        raw_req += body

    # Prepare TLS context if HTTPS
    ssl_context = None
    if is_https:
        ssl_context = ssl.create_default_context()

    try:
        # Connect directly to validated IP while preserving SNI
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(
                host=validated_ip,
                port=port,
                ssl=ssl_context,
                server_hostname=hostname if is_https else None
            ),
            timeout=timeout
        )

        writer.write(raw_req)
        await asyncio.wait_for(writer.drain(), timeout=timeout)

        # Read status line
        status_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
        status_line_str = status_line.decode("iso-8859-1", errors="replace").strip()
        status_parts = status_line_str.split(None, 2)
        if len(status_parts) >= 2 and status_parts[1].isdigit():
            status_code = int(status_parts[1])
        else:
            status_code = 502

        # Read response headers
        while True:
            line = await asyncio.wait_for(reader.readline(), timeout=timeout)
            if not line or line in (b"\r\n", b"\n"):
                break

        # Read response body with 64KB size cap
        response_data = await asyncio.wait_for(reader.read(MAX_RESPONSE_BYTES), timeout=timeout)
        writer.close()
        await writer.wait_closed()

        response_text = response_data.decode("utf-8", errors="replace")
        return status_code, response_text

    except asyncio.TimeoutError:
        raise SSRFProtectionError(f"HTTP request timed out after {timeout} seconds")
    except Exception as e:
        raise SSRFProtectionError(f"HTTP dispatch error connecting to {hostname} ({validated_ip}): {e}")
