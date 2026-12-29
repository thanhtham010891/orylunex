"""The releases on GitHub: which is the newest, and its files. curl gets them, as it did for the first installation: it
knows the proxies and the certificates of this machine."""

import hashlib
import re
import subprocess
from pathlib import Path

from orylunex.upgrade.models import ReleaseError, UpgradeError

REPOSITORY = "https://github.com/thanhtham010891/orylunex"
SUMS = "SHA256SUMS"
STEPS = "steps-first.txt"
"""The versions that ask people to do something before they upgrade to them or past them, one in each line."""
SCRIPT = "install.sh"

# It follows an address that moved, but only to https; and a .curlrc may ask for headers in the file.
CURL = (
    *("--silent", "--show-error", "--fail", "--location", "--proto-redir", "=https", "--no-include"),
    *("--connect-timeout", "20", "--speed-limit", "1", "--speed-time", "60", "--retry", "2"),
    # Else it waits for as long as GitHub asks, without a word. Longer than speed-time, so that a download that hangs is
    # tried again.
    *("--retry-max-time", "150"),
)

Version = tuple[int, int, int]


def parsed(text: str) -> Version:
    found = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text)
    if found is None:
        raise ReleaseError(f"{text!r} is not the version of a release")
    return int(found[1]), int(found[2]), int(found[3])


def curl(*arguments: str) -> str:
    command = ["curl", *CURL, *arguments]
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)
    except OSError as exc:
        raise ReleaseError(f"curl cannot be run, which downloads the new version: {exc.strerror}") from None
    if done.returncode != 0:
        raise ReleaseError(f"nothing could be downloaded. {done.stderr.strip()}")
    return done.stdout


def newest() -> str:
    """The version of the newest release: GitHub leads from `latest` to it."""
    latest = f"{REPOSITORY}/releases/latest"
    address = curl("--head", "--output", "/dev/null", "--write-out", "%{url_effective}", latest).strip()
    found = re.search(r"/releases/tag/v(\d+\.\d+\.\d+)$", address)
    if found is None:
        raise ReleaseError(f"{REPOSITORY}/releases/latest does not say which version is the newest")
    return found[1]


def changes(version: str) -> str:
    return f"{REPOSITORY}/blob/v{version}/CHANGELOG.md"


class Release:
    """One version, with a folder for its files. Each is compared with SHA256SUMS: that finds a damaged file, and not a
    release somebody else put on GitHub."""

    def __init__(self, version: str, folder: Path):
        self.version, self.folder = version, folder
        self._sums: dict[str, str] = {}

    @property
    def wheel(self) -> str:
        return f"orylunex-{self.version}-py3-none-any.whl"

    def address(self, name: str) -> str:
        return f"{REPOSITORY}/releases/download/v{self.version}/{name}"

    def steps_first(self, now: str) -> list[str]:
        """The versions after `now`, up to this one, that ask for something to be done before."""
        lines = [
            line.split("#")[0].strip()
            for line in self._get(STEPS).read_text(encoding="utf-8", errors="replace").splitlines()
        ]
        return [line for line in lines if line and parsed(now) < parsed(line) <= parsed(self.version)]

    def download(self) -> None:
        """What install.sh needs, and itself."""
        for name in (SCRIPT, "constraints.txt", self.wheel):
            self._get(name)

    def _get(self, name: str) -> Path:
        if not self._sums:
            text = self._fetch(SUMS).read_text(encoding="utf-8", errors="replace")
            self._sums = {path: digest for digest, path in re.findall(r"^([0-9a-f]{64})  (\S+)$", text, re.MULTILINE)}
        if name not in self._sums:
            raise ReleaseError(f"the release {self.version} names no {name}")
        path = self._fetch(name)
        if hashlib.sha256(path.read_bytes()).hexdigest() != self._sums[name]:
            raise UpgradeError(f"{name} of the release {self.version} came damaged: its SHA-256 is not that of {SUMS}")
        return path

    def _fetch(self, name: str) -> Path:
        path = self.folder / name
        curl("--output", str(path), self.address(name))
        return path
