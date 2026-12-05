from ipaddress import ip_address

from fastapi import HTTPException, Request


def require_local_peer(request: Request):
    try:
        if request.client and ip_address(request.client.host).is_loopback:
            return
    except ValueError:
        pass
    raise HTTPException(403, "This demo operation requires a loopback connection")
