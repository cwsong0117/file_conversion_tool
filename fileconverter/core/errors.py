"""Exception types used across the engine."""


class ConversionError(Exception):
    """A conversion failed with a message that is safe to show to the user.

    ``fatal=True`` means retrying with another method cannot help (e.g. the input is
    password protected), so the engine will not try fallback routes.
    """

    def __init__(self, message: str, details: str | None = None, fatal: bool = False):
        super().__init__(message)
        self.details = details
        self.fatal = fatal


class UnsupportedConversion(ConversionError):
    """No converter can produce the requested output from this input."""


class DependencyMissing(ConversionError):
    """A converter needs an external program (e.g. Microsoft Office) that is not available."""


class ConversionCancelled(Exception):
    """The user cancelled the conversion."""
