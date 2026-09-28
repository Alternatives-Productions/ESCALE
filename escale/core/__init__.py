"""Core library for ESCALE. Pure Python, no GUI or DCC dependencies."""

from escale.core import (
    folder_ops,
    media,
    naming,
    status,
    templates,
    user_settings,
    variables,
    versioning,
)
from escale.core.entity import Asset, Shot, is_asset, is_shot
from escale.core.exceptions import (
    ConfigError,
    EntityExistsError,
    NamingError,
    EscaleError,
    ProjectNotFoundError,
    PublishError,
)
from escale.core.project import Project
from escale.core.publish import (
    PublishInfo,
    add_product_type,
    create_product,
    list_products,
    list_publishes,
    product_names,
    products_for,
    publish,
)
from escale.core.versioning import (
    VersionInfo,
    get_latest_version,
    get_next_version,
    list_versions,
    save_version,
)

__all__ = [
    "Asset",
    "add_product_type",
    "create_product",
    "ConfigError",
    "EntityExistsError",
    "NamingError",
    "EscaleError",
    "Project",
    "ProjectNotFoundError",
    "PublishError",
    "PublishInfo",
    "Shot",
    "VersionInfo",
    "folder_ops",
    "get_latest_version",
    "get_next_version",
    "is_asset",
    "is_shot",
    "list_products",
    "list_publishes",
    "list_versions",
    "media",
    "naming",
    "product_names",
    "products_for",
    "publish",
    "save_version",
    "status",
    "templates",
    "user_settings",
    "variables",
    "versioning",
]
