class UpgradeError(Exception):
    """Why there is no upgrade, in words for the person. What runs goes on."""


class ReleaseError(UpgradeError):
    """GitHub cannot be asked this way. The install.sh of the newest release may still work by hand. Not for one that
    came damaged or does not run here: by hand it would replace the version that works."""
