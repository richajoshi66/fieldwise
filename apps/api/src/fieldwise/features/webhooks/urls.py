"""Which webhook URLs the service will send to.

The server makes requests to URLs its users choose, which is how server-side
request forgery happens: a URL that points at ``localhost``, a private network
or a cloud metadata address would let a caller probe what only the server can
reach. Deployed environments therefore accept only ``https`` URLs whose host
resolves to public addresses. Local and test environments may use ``http`` and
private hosts, so a receiver on the developer's machine works.

The check runs when the subscription is created. DNS can change afterwards
(rebinding); the sender does not follow redirects, and a deployment that needs
more should send through an egress proxy that enforces the same rule.
"""

import ipaddress
from collections.abc import Awaitable, Callable, Iterable
from urllib.parse import urlsplit

Resolver = Callable[[str, int], Awaitable[Iterable[str]]]


class UnsafeUrlError(ValueError):
    pass


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.is_global and not ip.is_multicast


async def check_webhook_url(url: str, *, allow_private: bool, resolve: Resolver) -> str:
    parts = urlsplit(url)
    if parts.scheme not in (("http", "https") if allow_private else ("https",)):
        raise UnsafeUrlError("webhook URLs must use https")
    if not parts.hostname:
        raise UnsafeUrlError("webhook URL has no host")
    if parts.username or parts.password:
        raise UnsafeUrlError("webhook URLs may not carry credentials")
    if allow_private:
        return url
    port = parts.port or 443
    try:
        addresses = list(await resolve(parts.hostname, port))
    except OSError:
        raise UnsafeUrlError("webhook host does not resolve") from None
    if not addresses or not all(_is_public(a) for a in addresses):
        raise UnsafeUrlError("webhook host must resolve to public addresses only")
    return url
