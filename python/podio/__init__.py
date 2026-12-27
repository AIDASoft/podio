"""Python module for the podio EDM toolkit and its utilities"""

from .__version__ import __version__

# Try to load podio via ROOT, this is equivalent to trying to load libpodio.so and will
# error if libpodio.so is not found but work if it's found
try:
    from ROOT import podio  # noqa: F401
except ModuleNotFoundError as exc:
    if exc.name != "ROOT":
        raise
except ImportError:
    print(
        "Unable to load podio via ROOT. podio may have built without ROOT support"
        " or libpodio is not on LD_LIBRARY_PATH."
    )

from . import reading

__all__ = [
    "__version__",
    "reading",
]

try:
    from .frame import Frame
except ModuleNotFoundError as exc:
    if exc.name not in {"ROOT", "cppyy"}:
        raise
else:
    __all__.append("Frame")

try:
    from .link_navigator import LinkNavigator, ReturnFrom, ReturnTo, LinkCollection
except ModuleNotFoundError as exc:
    if exc.name != "ROOT":
        raise
else:
    __all__.extend(["LinkNavigator", "LinkCollection", "ReturnFrom", "ReturnTo"])

try:
    from . import version
except ModuleNotFoundError as exc:
    if exc.name != "ROOT":
        raise
else:
    __all__.append("version")

# Preserve existing try/except ImportError for optional backend modules:
# they raise ImportError when their C++ dictionary/library is not built even
# when ROOT is installed.
for _optional_mod in ("root_io", "sio_io", "data_source"):
    try:
        __import__(f"{__name__}.{_optional_mod}")
    except ImportError:
        pass
    else:
        __all__.append(_optional_mod)
