#!/usr/bin/env python3
"""Module for the python bindings of the podio::Frame"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import cppyy

import ROOT

try:
    from cppyy.types import Instance as CPPInstance
except ImportError:
    # cppyy exposes its backend dynamically, which pylint cannot infer.
    # pylint: disable-next=protected-access,no-member
    CPPInstance = cppyy._backend.CPPInstance

# NOTE: It is necessary that this can be found on the ROOT_INCLUDE_PATH
#
# We check whether we can actually load the header to not break python bindings
# in environments with *ancient* podio versions
if ROOT.gInterpreter.LoadFile("podio/Frame.h") == 0:  # noqa: E402
    from ROOT import podio  # noqa: E402 # pylint: disable=wrong-import-position
else:
    raise ImportError(
        "Could not load podio/Frame.h. Make sure it is available on ROOT_INCLUDE_PATH."
    )


# This is the list of supported types for the GenericParameters in both c++ and
# python. It is used as a bi-directional map for converting between c++ and
# python types. The mapping mostly takes care of mapping 'str' to 'std::string'
# as well as 'double' to 'float' (since python does not have an actual 32 bit
# floating point type).We are not determining this list from the
# SupportedGenericDataTypes tuple dynamically since we are running into
# https://github.com/root-project/root/issues/14232 otherwise
SUPPORTED_PARAMETER_TYPES = (
    ("int", "int"),
    ("float", "float"),
    ("std::string", "str"),
    ("double", "float"),
)


def _get_cpp_types(type_str: str) -> list[tuple[str, str]]:
    """Get all possible c++ types from the passed py_type string."""
    types = [t for t in SUPPORTED_PARAMETER_TYPES if type_str in t]
    if not types:
        raise ValueError(f"{type_str} cannot be mapped to a valid parameter type")

    return types


def _get_cpp_vector_types(type_str: str) -> list[str]:
    """Get the possible std::vector<cpp_type> from the passed py_type string."""
    # Gather a list of all types that match the type_str (c++ or python)
    types = _get_cpp_types(type_str)
    return [f"std::vector<{t[0]}>" for t in types]


def _is_collection_base(thing: Any) -> bool:
    """Check whether the passed thing is a podio::CollectionBase

    Args:
        thing (any): any object

    Returns:
        bool: True if thing is a base of podio::CollectionBase, False otherwise
    """
    # Make sure to only instantiate the template with things that cppyy
    # understands
    if isinstance(thing, CPPInstance):
        return cppyy.gbl.std.is_base_of[cppyy.gbl.podio.CollectionBase, type(thing)].value
    return False


def _keep_alive(collection, frame):
    """Make the passed collection keep the frame that owns it alive.

    The collections returned by the Frame are references to collections owned
    by the c++ Frame. Without this, using a collection from a temporary Frame,
    e.g. len(frames[0].get("name")), would access already freed memory.
    """
    # Use __dict__ directly as the freeze_class pythonization prevents setting
    # new attributes on collections
    collection.__dict__["_podio_frame"] = frame
    return collection


class Frame:
    """Frame class that serves as a container of collection and meta data."""

    # cppyy implicitly converts empty collections to False in boolean contexts. To
    # distinguish between empty and non-existant collection create a nullptr here
    # with the correct type that we can compare against
    _coll_nullptr = cppyy.bind_object(cppyy.nullptr, "podio::CollectionBase")
    _root_6_36 = ROOT.__version__ >= "6.36.00"

    def __init__(self, data: Any = None) -> None:
        """Create a Frame.

        Args:
            data (FrameData, optional): Almost arbitrary FrameData, e.g. from file
        """
        # Explicitly check for None here, to not return empty Frames on nullptr data
        if data is not None:
            self._frame: Any = podio.Frame(data.__smartptr__() if self._root_6_36 else data)
        else:
            self._frame = podio.Frame()

        self._param_key_types: dict[str, list[str]] = self._get_param_keys_types()

    def getAvailableCollections(self) -> tuple[str, ...]:
        """Get the currently available collection (names) from this Frame.

        Returns:
            tuple(str): The names of the available collections from this Frame.
        """
        return tuple(str(s) for s in self._frame.getAvailableCollections())

    def get(self, name: str) -> Any:
        """Get a collection from the Frame by name.

        Args:
            name (str): The name of the desired collection

        Returns:
            collection (podio.CollectionBase): The collection stored in the Frame

        Raises:
            KeyError: If the collection with the name is not available
        """
        collection = self._frame.get(name)
        if collection == self._coll_nullptr:
            raise KeyError(f"Collection '{name}' is not available")
        return _keep_alive(collection, self)

    def getName(self, token: Any) -> str:
        """Get the name of the collection from the Frame

        Args:
            token (podio.CollectionBase | int): A collection or its ID

        Returns:
            str: The name of the collection inside the frame

        Raises:
            KeyError: If no collection can be found in the frame

        """
        maybeName = self._frame.getName(token)
        if maybeName.has_value():
            return maybeName.value()

        def _get_id(tok: Any) -> str:
            if isinstance(tok, int):
                return f"{tok:0>8x}"
            return _get_id(tok.getID())

        raise KeyError(
            f"No collection name can be found in Frame for collection id: {_get_id(token)}"
        )

    def put(self, collection: Any, name: str) -> Any:
        """Put the collection into the frame

        The passed collection is "moved" into the Frame, i.e. it cannot be used any
        longer after a call to this function. This also means that only objects that
        were in the collection at the time of calling this function will be
        available afterwards.

        Args:
            collection (podio.CollectionBase): The collection to put into the Frame
            name (str): The name of the collection

        Returns:
            podio.CollectionBase: The reference to the collection that has been put
                into the Frame.

        Note:
           Mutating the returned collection is not allowed.

        Raises:
            ValueError: If collection is not actually a podio.CollectionBase
            ValueError: If a collection with the same name already exists
        """
        if not _is_collection_base(collection):
            raise ValueError("Can only put podio collections into a Frame")
        try:
            return _keep_alive(self._frame.put(cppyy.gbl.std.move(collection), name), self)
        except TypeError:
            # We have two overloads in c++ that could be chosen here, a
            # templated one and one taking a unique_ptr<CollectionBase>. The
            # first one will throw an invalid_argument (as expected), which then
            # makes cppyy try the second one which fails with a type conversion.
            # Hence we catch the TypeError here and return a ValueError.
            # pylint: disable-next=raise-missing-from
            raise ValueError(f"An object with key {name} already exists in the Frame")

    @property
    def parameters(self) -> tuple[str, ...]:
        """Get the currently available parameter names from this Frame.

        Returns:
            tuple (str): The names of the available parameters from this Frame.
        """
        return tuple(self._param_key_types.keys())

    def get_parameter(self, name: str, as_type: str | None = None) -> Any:
        """Get the parameter stored under the given name.

        Args:
            name (str): The name of the parameter
            as_type (str, optional): Type specifier to disambiguate between
                parameters with the same name but different types. If there is only
                one parameter with a given name, this argument is ignored

        Returns:
            int, float, str or list of those: The value of the stored parameter

        Raises:
            KeyError: If no parameter is stored under the given name
            ValueError: If there are multiple parameters with the same name, but
                multiple types and no type specifier to disambiguate between them
                has been passed.
        """

        def _get_param_value(par_type: str, name: str) -> Any:
            # We can safely assume that getting the value here works, because
            # only valid keys will end up here
            par_value = self._frame.getParameter[par_type](name).value()
            if len(par_value) == 1:
                return par_value[0]
            return list(deepcopy(par_value))

        # This access already raises the KeyError if there is no such parameter
        par_type = self._param_key_types[name]
        # Exactly one parameter, nothing more to do here
        if len(par_type) == 1:
            return _get_param_value(par_type[0], name)

        if as_type is None:
            raise ValueError(
                f"{name} parameter has {len(par_type)} different types available, "
                "but no as_type argument to disambiguate"
            )

        # Get all possible c++ vector types and see if we can unambiguously map them
        # to the available types for this parameter
        vec_types = _get_cpp_vector_types(as_type)
        vec_types = [t for t in vec_types if t in par_type]
        if len(vec_types) == 0:
            raise ValueError(f"{name} parameter is not available as type {as_type}")

        if len(vec_types) > 1:
            raise ValueError(
                f"{name} parameter cannot be unambiguously mapped to a c++ type with "
                f"{as_type=}. Consider passing in the c++ type instead of the python type"
            )

        return _get_param_value(vec_types[0], name)

    def put_parameter(
        self,
        key: str,
        value: int | float | str | list[Any] | tuple[Any, ...],
        as_type: str | None = None,
    ) -> None:
        """Put a parameter into the Frame.

        Puts a parameter into the Frame after doing some (incomplete) type checks.
        If a list is passed the parameter type is determined from looking at the
        first element of the list only. Empty lists and tuples require as_type
        because their element type cannot be inferred. Additionally, since python doesn't
        differentiate between floats and doubles, floats will always be stored as
        doubles by default, use the as_type argument to change this if necessary.

        Args:
            key (str): The name of the parameter
            value (int, float, str or list of these): The parameter value
            as_type (str, optional): Explicitly specify the type that should be used
                to put the parameter into the Frame. Python types (e.g. "str") will
                be converted to c++ types. This will override any automatic type
                deduction that happens otherwise. Note that this will be taken at
                pretty much face-value and there are only limited checks for this.

        Raises:
            ValueError: If a non-supported parameter type is passed, or an empty
                list or tuple is passed without as_type
        """
        # For lists we determine the c++ vector type and use that to call the
        # correct template overload explicitly
        if isinstance(value, (list, tuple)):
            if not value and as_type is None:
                raise ValueError("Empty parameter sequences require an explicit as_type")
            type_name = as_type if as_type is not None else type(value[0]).__name__
            vec_types = _get_cpp_vector_types(type_name)
            if len(vec_types) == 0:
                raise ValueError(f"Cannot put a parameter of type {type_name} into a Frame")

            par_type = vec_types[0]
            if as_type is None and isinstance(value[0], float):
                # Always store floats as doubles from the python side
                par_type = par_type.replace("float", "double")

            self._frame.putParameter[par_type](key, value)
        else:
            if as_type is not None:
                cpp_types = _get_cpp_types(as_type)
                if len(cpp_types) == 0:
                    raise ValueError(f"Cannot put a parameter of type {as_type} into a Frame")
                # The first [0] gets the tuple, the second [0] gets the actual C++ type
                # from SUPPORTED_PARAMETER_TYPES
                self._frame.putParameter[cpp_types[0][0]](key, value)

            # If we have a single integer, a std::string overload kicks in with higher
            # priority than the template for some reason. So we explicitly select the
            # correct template here
            elif isinstance(value, int):
                self._frame.putParameter["int"](key, value)
            else:
                self._frame.putParameter(key, value)

        self._param_key_types = self._get_param_keys_types()  # refresh the cache

    def get_parameters(self) -> Any:
        """Get the complete podio::GenericParameters object stored in this Frame.

        Note:
            This is mainly intended for dumping things, for actually obtaining
            parameters please use get_parameter

        Returns:
            podio.GenericParameters: The stored generic parameters
        """
        # Going via the not entirely intended way here
        return self._frame.getParameters()

    def get_param_info(self, name: str) -> dict[str, int]:
        """Get the parameter type information stored under the given name.

        Args:
            name (str): The parameter name

        Returns:
            dict (str: int): The c++-type(s) of the stored parameter and the number of
                parameters

        Raise:
            KeyError: If no parameter is stored under the given name
        """
        # This raises the KeyError if the name is not present
        par_types = [
            t.replace("std::vector<", "").replace(">", "") for t in self._param_key_types[name]
        ]
        # Assume that we have one parameter and update the dictionary below in case
        # there are more
        par_infos = {t: 1 for t in par_types}
        for par_type in par_types:
            par_value = self.get_parameter(name, as_type=par_type)
            if isinstance(par_value, list):
                par_infos[par_type] = len(par_value)

        return par_infos

    def _get_param_keys_types(self) -> dict[str, list[str]]:
        """Initialize the param keys dict for easier lookup of the available parameters.

        Returns:
            dict: A dictionary mapping each key to the corresponding c++ type
        """
        params = self._frame.getParameters()
        keys_dict: dict[str, list[str]] = {}
        for par_type, _ in SUPPORTED_PARAMETER_TYPES:
            keys = params.getKeys[par_type]()
            for key in keys:
                # Make sure to convert to a python string here to not have a dangling
                # reference here for the key.
                key = str(key)
                # In order to support the use case of having the same key for multiple
                # types create a list of available types for the key, so that we can
                # disambiguate later. Storing a vector<type> here, and check later how
                # many elements there actually are to decide whether to return a single
                # value or a list
                if key not in keys_dict:
                    keys_dict[key] = [f"std::vector<{par_type}>"]
                else:
                    keys_dict[key].append(f"std::vector<{par_type}>")

        return keys_dict
