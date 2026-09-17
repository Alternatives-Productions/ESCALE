"""Custom exception classes for ESCALE."""


class OpenPipelineError(Exception):
    """Base exception for all ESCALE errors."""
    pass


class NamingError(OpenPipelineError):
    """Raised when a name violates PROTOCOL naming conventions."""
    pass


class VersionError(OpenPipelineError):
    """Raised when a versioning operation fails."""
    pass


class ProjectNotFoundError(OpenPipelineError):
    """Raised when a project directory or config cannot be found."""
    pass


class EntityExistsError(OpenPipelineError):
    """Raised when attempting to create an entity that already exists."""
    pass


class PublishError(OpenPipelineError):
    """Raised when a publish operation fails."""
    pass


class ConfigError(OpenPipelineError):
    """Raised when project configuration is invalid or missing."""
    pass
