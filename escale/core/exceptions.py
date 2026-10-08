"""Custom exception classes for ESCALE."""


class EscaleError(Exception):
    """Base exception for all ESCALE errors."""
    pass


class NamingError(EscaleError):
    """Raised when a name violates PROTOCOL naming conventions."""
    pass


class VersionError(EscaleError):
    """Raised when a versioning operation fails."""
    pass


class ProjectNotFoundError(EscaleError):
    """Raised when a project directory or config cannot be found."""
    pass


class EntityExistsError(EscaleError):
    """Raised when attempting to create an entity that already exists."""
    pass


class PublishError(EscaleError):
    """Raised when a publish operation fails."""
    pass


class ConfigError(EscaleError):
    """Raised when project configuration is invalid or missing."""
    pass


class PluginError(EscaleError):
    """Raised when a plugin folder cannot be read or loaded."""
    pass


class MediaError(EscaleError):
    """Raised when a media identifier or a media publish cannot be made."""
    pass
