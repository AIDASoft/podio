#!/usr/bin/env python3

"""Schema evolution utilities for PODIO data types.

This module provides classes and utilities for reading and validating
schema migration configurations from YAML files.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

import yaml


class ChangeType(Enum):
    """Enumeration of supported schema change types."""

    RENAME_MEMBER = "rename_member"
    RENAME_DATATYPE = "rename_datatype"


@dataclass
class SchemaMigration:
    """Represents a single schema migration between two versions."""

    from_version: int
    to_version: int
    type: ChangeType  # noqa: A003
    details: dict[str, Any]

    def __post_init__(self) -> None:
        if self.from_version >= self.to_version:
            raise ValueError(
                f"from_version ({self.from_version}) must be less than "
                f"to_version ({self.to_version})"
            )
        self._validate_change()

    def _validate_change(self) -> None:
        """Validate that the change has required fields based on its type."""
        required_fields = {
            ChangeType.RENAME_MEMBER: ["from", "to"],
            ChangeType.RENAME_DATATYPE: ["from", "to"],
        }

        required = required_fields.get(self.type, [])
        missing = [field for field in required if field not in self.details]

        if missing:
            raise ValueError(f"Change type '{self.type.value}' missing required fields: {missing}")


class SchemaMigrationReader:
    """Reader and validator for schema migration YAML files."""

    @staticmethod
    def read_yaml(file_path: str) -> dict[str, list[SchemaMigration]]:
        """Read and validate a schema migration YAML file."""
        with open(file_path, "r", encoding="utf-8") as file:
            data = yaml.safe_load(file)

        return SchemaMigrationReader._parse_migrations(data)

    @staticmethod
    def _parse_migrations(data: dict[str, Any]) -> dict[str, list[SchemaMigration]]:
        """Parse and validate the migrations section."""
        if "migrations" not in data:
            raise ValueError("YAML must contain a 'migrations' key")

        migrations_data = data["migrations"]
        if not isinstance(migrations_data, dict):
            raise ValueError("'migrations' must be a dictionary")

        result: dict[str, list[SchemaMigration]] = {}

        for datatype, migration_list in migrations_data.items():
            if not isinstance(migration_list, list):
                raise ValueError(f"Migrations for datatype '{datatype}' must be a list")

            parsed_migrations: list[SchemaMigration] = []
            for i, migration_dict in enumerate(migration_list):
                try:
                    migration = SchemaMigrationReader._parse_single_migration(migration_dict)
                    parsed_migrations.append(migration)
                except Exception as e:
                    raise ValueError(
                        f"Error parsing migration {i} for datatype '{datatype}': {e}"
                    ) from e

            # Sort migrations by from_version for consistency
            parsed_migrations.sort(key=lambda m: (m.from_version, m.to_version))
            result[datatype] = parsed_migrations

        return result

    @staticmethod
    def _parse_single_migration(migration_dict: dict[str, Any]) -> SchemaMigration:
        """Parse a single migration dictionary."""
        try:
            from_version = migration_dict.pop("from_version")
            to_version = migration_dict.pop("to_version")
        except KeyError as exc:
            raise ValueError(f"Migration missing required key: {exc}") from exc

        if not isinstance(from_version, int) or not isinstance(to_version, int):
            raise ValueError("from_version and to_version must be integers")

        if len(migration_dict) == 0:
            valid_types = [ct.value for ct in ChangeType]
            raise ValueError(f"Migration must contain one change type. Valid types: {valid_types}")

        if len(migration_dict) > 1:
            raise ValueError("Migration can only have one change type")

        ((change_type_key, change_details),) = migration_dict.items()

        try:
            change_type = ChangeType(change_type_key)
        except ValueError as exc:
            valid_types = [ct.value for ct in ChangeType]
            raise ValueError(
                f"Invalid change type '{change_type_key}'. Valid types: {valid_types}"
            ) from exc

        return SchemaMigration(
            from_version=from_version,
            to_version=to_version,
            type=change_type,
            details=change_details,
        )
