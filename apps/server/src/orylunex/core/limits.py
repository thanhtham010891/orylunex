"""Limits per network address, in memory: failed authentications of agents (assistant/http.py), and the attempts that
check a password (accounts/api.py). The address is the TCP peer's, never a header such as X-Forwarded-For."""

import ipaddress
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Callable

from orylunex.core.errors import BusyError, TooManyAttemptsError

MAX_FAILURES = 10  # a minute, from one address
FAILURE_WINDOW = 60.0
MAX_ADDRESSES = 10_000  # kept in memory at most; the oldest are dropped

MAX_IN_FLIGHT_PER_ADDRESS = 2
MAX_IN_FLIGHT = 4


class FailureLimit:
    """Failures per address: past MAX_FAILURES within FAILURE_WINDOW seconds, the address is over the limit until the
    window ends."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._failures: OrderedDict[str, list[float]] = OrderedDict()

    def _recent(self, address: str) -> list[float]:
        now = self._clock()
        recent = [t for t in self._failures.get(address, []) if now - t < FAILURE_WINDOW]
        if recent:
            self._failures[address] = recent
        else:
            self._failures.pop(address, None)
        return recent

    def over(self, address: str) -> bool:
        with self._lock:
            return len(self._recent(address)) >= MAX_FAILURES

    def failed(self, address: str) -> None:
        with self._lock:
            recent = self._recent(address)
            recent.append(self._clock())
            self._failures[address] = recent
            self._failures.move_to_end(address)
            while len(self._failures) > MAX_ADDRESSES:
                self._failures.popitem(last=False)

    def forget_one(self, address: str) -> None:
        """Gives one failure of the address back: the newest."""
        with self._lock:
            recent = self._recent(address)
            if recent:
                recent.pop()
            if not recent:
                self._failures.pop(address, None)


def network_of(address: str) -> str:
    """What an address counts as: itself, or the /64 of an IPv6 one, as one machine has all of it. This machine's own
    count as one: on Linux, each of its programs may connect from any of 127.0.0.0/8."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return address
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.is_loopback:
        return "127.0.0.1"
    if isinstance(ip, ipaddress.IPv6Address):
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def client_address(peer: str | None, forwarded: list[str], trusted_proxy: str | None) -> str:
    """Whose attempt a request is: its peer's address, unless the peer is the trusted proxy; then the address that
    proxy added last to X-Forwarded-For (`forwarded`: every such header), as anything before it the client wrote
    itself. A proxy that added none, or no address, leaves the proxy's."""
    address = peer or "unknown"
    if trusted_proxy is None or _plain(address) != _plain(trusted_proxy):
        return address
    return _plain(",".join(forwarded).rsplit(",", 1)[-1].strip()) or address


def _plain(address: str) -> str | None:
    """An IP address in one spelling (an IPv4 one mapped into IPv6 as itself), or None when it is none."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return None
    return str(ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip)


class Attempts:
    """The attempts that check a password: counted when their check begins, not when it fails, so that a burst gets no
    more checks than the limit, and rationed, as each check holds much memory. Past a limit an attempt is refused at
    once: none waits. One refused because too many run checked nothing, and does not count."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._counted = FailureLimit(clock)
        self._lock = threading.Lock()
        self._in_flight: Counter[str] = Counter()

    def begin(self, address: str) -> None:
        """Counts an attempt and takes its place; TooManyAttemptsError or BusyError when it has none. Each `begin`
        that returns is followed by one `end`."""
        network = network_of(address)
        with self._lock:
            if self._counted.over(network):
                raise TooManyAttemptsError
            if self._in_flight[network] >= MAX_IN_FLIGHT_PER_ADDRESS or sum(self._in_flight.values()) >= MAX_IN_FLIGHT:
                raise BusyError("Orylunex is checking other passwords: try again in a moment.", retry_after=2)
            self._counted.failed(network)
            self._in_flight[network] += 1

    def end(self, address: str, forget: bool) -> None:
        """Gives the place back; with `forget`, the count too."""
        network = network_of(address)
        with self._lock:
            self._in_flight[network] -= 1
            if self._in_flight[network] <= 0:
                del self._in_flight[network]
            if forget:
                self._counted.forget_one(network)
