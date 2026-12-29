import ipaddress

from fastapi import Request


def client_ip(request: Request, trust_header: bool) -> str:
    raw = request.client.host if request.client else ""
    if trust_header:
        raw = request.headers.get("x-client-ip", raw)
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return "unknown"
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.ip_network((address, 64), strict=False).network_address)
    return str(address)
