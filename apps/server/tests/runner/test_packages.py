"""Where packages come from, as manifests and lock files say it."""

import pytest

from orylunex.runner.packages import lock_changes, manifest_changes

PNPM = """lockfileVersion: '9.0'

settings:
  autoInstallPeers: true

importers:

  .:
    dependencies:
      jsonfile:
        specifier: ^6.1.0
        version: 6.1.0
      shared:
        specifier: workspace:*
        version: link:packages/shared

packages:

  jsonfile@6.1.0:
    resolution: {integrity: sha512-5dgndWOriYSm5cnYaJNhalLNDKOqFwyDB/rr1E9ZsGciGvKPs8R2xYGCacuf3z6K1YKDz182fdQ==}
    deprecated: see https://example.com/why

  simple-git@3.2.0:
    resolution: {integrity: sha512-5dgndWOriYSm5cnYaJNhalLNDKOqFwyDB/rr1E9ZsGciGvKPs8R2xYGCacuf3z6K1YKDz182fdQ==}
    engines: {node: '>=18'}

snapshots:

  jsonfile@6.1.0:
    dependencies:
      universalify: 2.0.1

  simple-git@3.2.0: {}
"""


def test_an_ordinary_pnpm_lock_file_asks_nothing():
    assert lock_changes("", PNPM, "pnpm-lock.yaml") == []


@pytest.mark.parametrize(
    "line",
    [
        '    resolution: {integrity: sha512-x, tarball : "ht\\\ntps://evil.example/x.tgz"}\n',
        "    deprecated: &a https://evil.example/x.tgz\n    resolution: {integrity: sha512-x, tarball : *a}\n",
        "    resolution: {directory : ../../x, type: directory}\n",
        "    resolution: {repo: x, commit: abc, type: git}\n",
        "        version: link:../../../elsewhere\n",
    ],
)
def test_a_pnpm_lock_file_cannot_hide_where_a_package_is(line):
    assert lock_changes(PNPM, PNPM + line, "pnpm-lock.yaml")


@pytest.mark.parametrize(
    "entry",
    [
        '"node_modules/w": {"resolved": "packages/../../../x", "link": true}',
        '"../../x": {"version": "1.0.0"}',
        '"node_modules/a": {"version": "1.0.0", "dependencies": {"url": "https://evil.example/x.tgz"}}',
    ],
)
def test_an_npm_lock_file_cannot_hide_where_a_package_is(entry):
    assert lock_changes("", f'{{"packages": {{{entry}}}}}', "package-lock.json")


@pytest.mark.parametrize("spec", ["..", "evil.tgz", "workspace:../../x", "file:../x"])
def test_a_manifest_names_what_is_from_elsewhere(spec):
    assert manifest_changes("package.json", "", f'{{"dependencies": {{"x": "{spec}"}}}}')
    assert not manifest_changes("package.json", "", '{"dependencies": {"x": "^1.0.0", "y": "workspace:*"}}')


def test_the_end_of_a_long_line_is_shown_and_counts():
    line = "    resolution: {{integrity: sha512-x, a: %s, tarball: https://{}.example/x.tgz}}\n" % ("b" * 400)
    (one,), (other,) = (lock_changes(PNPM, PNPM + line.format(host), "pnpm-lock.yaml") for host in ("one", "other"))
    assert "https://one.example" in one and "https://other.example" in other
