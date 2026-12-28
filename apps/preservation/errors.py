class PreservationError(Exception):
    """A problem that the user can understand from the message."""


class PackageError(PreservationError):
    """The package is damaged, incomplete or not supported."""


class RestoreError(PreservationError):
    """The package is fine, but it could not be restored."""
