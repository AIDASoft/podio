#!/usr/bin/env python3
"""
Module holding some generator utility functions
"""

from __future__ import annotations

import json
import re
from typing import Any


def _get_namespace_class(full_type: str) -> tuple[str, str]:
    """Get the namespace and the unqualified classname from the full type. Raise a
    DefinitionError if a nested namespace is found"""
    cnameparts = full_type.split("::")
    if len(cnameparts) > 2:
        raise DefinitionError(
            f"'{full_type}' is a type with a nested namespace. not supported, yet."
        )
    if len(cnameparts) == 2:
        # If in std namespace, consider that to be part of the type instead and only
        # split namespace if that is not the case
        if cnameparts[0] != "std":
            return cnameparts[0], cnameparts[1]

    return "", full_type


def _prefix_name(name: str, prefix: str) -> str:
    """Prefix the name and capitalize the first letter if the prefix is not empty"""
    if prefix:
        return prefix + name[0].upper() + name[1:]
    return name


def get_julia_type(
    cpp_type: str | None,
    is_array: bool = False,
    array_type: str | None = None,
    array_size: int | str | None = None,
) -> str:
    """Parse the given c++ type to a Julia type"""
    builtin_types_map = {
        "int": "Int32",
        "float": "Float32",
        "double": "Float64",
        "bool": "Bool",
        "long": "Int64",
        "unsigned int": "UInt32",
        "unsigned long": "UInt64",
        "char": "Char",
        "short": "Int16",
        "long long": "Int64",
        "unsigned long long": "UInt64",
    }
    # check for cpp_type=None as cpp_type can be None in case of array members
    if cpp_type and cpp_type.startswith("::"):
        cpp_type = cpp_type[2:]
    if cpp_type in builtin_types_map:
        return builtin_types_map[cpp_type]

    if not is_array:
        if cpp_type is None:
            raise ValueError("cpp_type cannot be None when is_array is False")
        if cpp_type.startswith("std::"):
            cpp_type = cpp_type[5:]
        if cpp_type in ALLOWED_FIXED_WIDTH_TYPES:
            regex_string = re.split("(u|)int(8|16|32|64)_t", cpp_type)
            cpp_type = regex_string[1].upper() + "Int" + regex_string[2]
            return cpp_type
        return cpp_type

    if array_type is None:
        raise ValueError("array_type cannot be None when is_array is True")
    resolved_array_type = get_julia_type(array_type)
    if "::" in resolved_array_type:
        resolved_array_type = resolved_array_type.split("::")[1]
    if resolved_array_type not in builtin_types_map.values():
        resolved_array_type = resolved_array_type + "Struct"
    return f"MVector{{{array_size}, {resolved_array_type}}}"


class DefinitionError(Exception):
    """Exception raised by the ClassDefinitionValidator for invalid definitions.
    Mainly here to distinguish it from plain exceptions that are otherwise raised.
    In this way this makes it possible to selectively catch exceptions related to
    the datamodel definition without also catching all the rest which might point
    to another problem
    """


# Types considered to be builtin
BUILTIN_TYPES = [
    "int",
    "long",
    "float",
    "double",
    "unsigned int",
    "unsigned",
    "unsigned long",
    "char",
    "short",
    "bool",
    "long long",
    "unsigned long long",
]

# Fixed width types defined in <cstdint>. Omitting int8_t and uint8_t since they
# are often only aliases for signed char and unsigned char, which tends to break
# expectations towards the behavior of integer types. Also omitting the _fastN_t
# and leastN_t since those are probably already covered by the usual integer
# types.
ALLOWED_FIXED_WIDTH_TYPES = [
    "int16_t",
    "int32_t",
    "int64_t",
    "uint16_t",
    "uint32_t",
    "uint64_t",
]

# All fixed width integer types that may be defined in <cstdint>
ALL_FIXED_WIDTH_TYPES_RGX = re.compile(r"u?int(_(fast|least))?(8|16|32|64)_t")


def _is_fixed_width_type(type_name: str) -> bool:
    """Check if the passed type is an fixed width type and that it is allowed"""
    # Remove the potentially present std:: namespace
    if type_name.startswith("std::"):
        type_name = type_name[5:]

    if ALL_FIXED_WIDTH_TYPES_RGX.match(type_name):
        if type_name not in ALLOWED_FIXED_WIDTH_TYPES:
            raise DefinitionError(f"{type_name} is a fixed width integer type that is not allowed")
        return True

    return False


class DataType:
    """Simple class to hold information about a datatype or component that is
    defined in the datamodel."""

    def __init__(self, klass: str) -> None:
        self.full_type: str = klass
        self.namespace: str
        self.bare_type: str
        self.namespace, self.bare_type = _get_namespace_class(self.full_type)

    def __str__(self) -> str:
        if self.namespace:
            scoped_type = f"::{self.namespace}::{self.bare_type}"
        else:
            scoped_type = self.full_type

        return scoped_type

    def __repr__(self) -> str:
        return f"DataType: {self.__str__()}"

    def _to_json(self) -> str:
        """Return a string representation that can be parsed again"""
        return self.full_type


class MemberVariable:
    """Simple class to hold information about a member variable"""

    def __init__(self, name: str, **kwargs: Any) -> None:
        self.name: str = name
        self.full_type: str = kwargs.pop("type", "")
        self.description: str = kwargs.pop("description", "")
        self.default_val: Any = kwargs.pop("default_val", None)
        self.unit: str | None = kwargs.pop("unit", None)
        self.is_builtin: bool = False
        self.is_builtin_array: bool = False
        self.is_array: bool = False
        # ensure that this will break somewhere if requested but not set
        self.namespace: str | None = None
        self.bare_type: str | None = None
        self.julia_type: str | None = None
        self.array_namespace: str | None = None
        self.array_bare_type: str | None = None

        self.array_type: str | None = kwargs.pop("array_type", None)
        self.array_size: int | str | None = kwargs.pop("array_size", None)

        self.includes: set[str] = set()
        self.jl_imports: set[str] = set()
        self.interface_types: list[DataType] = []  # populated in the generator script if necessary

        if kwargs:
            raise ValueError(f"Unused kwargs in MemberVariable: {list(kwargs.keys())}")

        if self.array_type is not None and self.array_size is not None:
            self.is_array = True
            self.is_builtin_array = self.array_type in BUILTIN_TYPES
            # We also have to check if this is a fixed width integer array
            if not self.is_builtin_array:
                if _is_fixed_width_type(self.array_type):
                    self.is_builtin_array = True
                    self.array_type = self.normalize_fw_type(self.array_type)

            self.full_type = rf"std::array<{self.array_type}, {self.array_size}>"
            self.includes.add("#include <array>")
            self.jl_imports.add("using StaticArrays")

        is_fw_type = _is_fixed_width_type(self.full_type)
        self.is_builtin = self.full_type in BUILTIN_TYPES or is_fw_type

        if is_fw_type:
            self.full_type = self.normalize_fw_type(self.full_type)

        # Needed in case the PODs are exposed
        self.sub_members: list[MemberVariable] | None = None

        if self.is_array:
            assert self.array_type is not None
            self.array_namespace, self.array_bare_type = _get_namespace_class(self.array_type)
        else:
            self.namespace, self.bare_type = _get_namespace_class(self.full_type)

        self.julia_type = get_julia_type(
            self.bare_type,
            is_array=self.is_array,
            array_type=self.array_type,
            array_size=self.array_size,
        )

    @property
    def signature(self) -> str:
        """Get the signature for this member variable to be used in function definitions"""
        return f"const {self.full_type}{'' if self.is_builtin else '&'} {self.name}"

    @property
    def docstring(self) -> str:
        """Docstring to be used in code generation"""
        if self.unit is not None:
            docstring = rf"{self.description} [{self.unit}]"
        else:
            docstring = self.description
        return docstring

    def __str__(self) -> str:
        """string representation"""
        # Make sure to include scope-operator if necessary
        if self.namespace:
            scoped_type = f"::{self.namespace}::{self.bare_type}"
        else:
            scoped_type = self.full_type

        if self.default_val:
            definition = rf"{scoped_type} {self.name}{{{self.default_val}}};"
        else:
            definition = rf"{scoped_type} {self.name}{{}};"

        if self.docstring:
            definition += rf" ///< {self.docstring}"
        return definition

    def __repr__(self) -> str:
        """For better readability if printed as part of a dict or list"""
        return f"MemberVariable: {self.__str__()}"

    def getter_name(self, get_syntax: bool) -> str:
        """Get the getter name of the variable"""
        if not get_syntax:
            return self.name
        return _prefix_name(self.name, "get")

    def qualified_as_version(self, version: int) -> str:
        """String representation with a potential intermediate version namespace
        Only applies in case the member is a component, as builtin variables are
        considered not versionable
        """
        if self.is_builtin:
            return str(self)

        if self.is_array:
            if self.is_builtin_array:
                scoped_type = self.full_type
            else:
                if self.array_namespace:
                    versioned_array_type = (
                        f"::{self.array_namespace}::v{version}::{self.array_bare_type}"
                    )
                else:
                    versioned_array_type = f"::v{version}::{self.array_bare_type}"

                scoped_type = f"std::array<{versioned_array_type}, {self.array_size}>"
        else:
            if self.namespace:
                scoped_type = f"::{self.namespace}::v{version}::{self.bare_type}"
            else:
                scoped_type = f"::v{version}::{self.bare_type}"

        if self.default_val:
            definition = rf"{scoped_type} {self.name}{{{self.default_val}}};"
        else:
            definition = rf"{scoped_type} {self.name}{{}};"

        if self.docstring:
            definition += rf" ///< {self.docstring}"
        return definition

    def getter_return_type(self, for_array: bool = False) -> str:
        """Get the return type for a getter function for a variable

        All types that are builtin will be returned by value, the rest will be
        returned as const&

        Args:
            for_array (bool, optional): Whether the type should be for an indexed
                array access
        """
        if for_array:
            if self.is_builtin_array:
                assert self.array_type is not None
                return self.array_type
            return f"const {self.array_type}&"
        if self.is_builtin:
            return self.full_type
        # everything else will just be by const reference
        return f"const {self.full_type}&"

    def setter_name(self, get_syntax: bool, is_relation: bool = False) -> str:
        """Get the setter name of the variable"""
        if is_relation:
            if not get_syntax:
                return "add" + self.name
            return _prefix_name(self.name, "addTo")

        if not get_syntax:
            return self.name
        return _prefix_name(self.name, "set")

    def normalize_fw_type(self, fw_type: str) -> str:
        """Normalize the fixed width type and make sure to include <cstdint>"""
        self.includes.add("#include <cstdint>")
        if not fw_type.startswith("std::"):
            return f"std::{fw_type}"
        return fw_type

    def _to_json(self) -> str:
        """Return a string representation that can be parsed again."""
        # The __str__ method is geared towards c++ too much, so we have to build
        # things again here from available information
        def_val = f"{{{self.default_val}}}" if self.default_val else ""
        description = f" // {self.description}" if self.description else ""
        unit = f"[{self.unit}]" if self.unit else ""
        return f"{self.full_type} {self.name}{def_val}{unit}{description}"


class DataModel:  # pylint: disable=too-few-public-methods
    """A class for holding a complete datamodel read from a configuration file"""

    def __init__(
        self,
        datatypes: dict[str, Any] | None = None,
        components: dict[str, Any] | None = None,
        interfaces: dict[str, Any] | None = None,
        links: dict[str, Any] | None = None,
        options: dict[str, Any] | None = None,
        schema_version: int | None = None,
    ) -> None:
        self.options: dict[str, Any] = options or {
            # should getters / setters be prefixed with get / set?
            "getSyntax": False,
            # should POD members be exposed with getters/setters in classes that
            # have them as members?
            "exposePODMembers": True,
            # use subfolder when including package header files
            "includeSubfolder": False,
        }
        self.schema_version: int | None = schema_version
        self.components: dict[str, Any] = components or {}
        self.datatypes: dict[str, Any] = datatypes or {}
        self.interfaces: dict[str, Any] = interfaces or {}
        self.links: dict[str, Any] = links or {}

    def _to_json(self) -> dict[str, Any]:
        """Return the dictionary, so that we can easily hook this into the pythons
        JSON ecosystem"""
        return self.__dict__

    def __repr__(self) -> str:
        return (
            f"DataModel: {self.schema_version=} | {len(self.datatypes)} datatypes,"
            f" {len(self.components)} components, {len(self.interfaces)} interfaces, "
            f"{len(self.links)} links"
        )


class DataModelJSONEncoder(json.JSONEncoder):
    """A JSON encoder for DataModels, resp. anything hat has a _to_json method."""

    def default(self, o: Any) -> Any:
        """The override for the default, first trying to call _to_json, otherwise
        handing off to the default JSONEncoder"""
        try:
            return o._to_json()  # pylint: disable=protected-access
        except AttributeError:
            return super().default(o)
