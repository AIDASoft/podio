#--- Determine the library and include paths that the tests need at runtime ----
#
# ROOT (cling) scans every directory on LD_LIBRARY_PATH for shared libraries,
# rootmap and pcm files. If the tests simply inherit the LD_LIBRARY_PATH of the
# configuring environment, this scan covers the whole software stack. For LCG
# views, whose top level lib directories contain symlinks to the libraries of
# all packages, that means several thousand files, which is slow (especially on
# CVMFS) and also picks up other installations of podio (or other datamodels) in
# the view. Hence, we construct a targeted LD_LIBRARY_PATH from the (symlink
# resolved) directories of the libraries that are actually needed, and a
# targeted ROOT_INCLUDE_PATH from the (symlink resolved) include directories of
# the dependencies whose headers are included by podio (generated) headers.
#
# The library paths are stored in PODIO_TEST_LD_LIBRARY_PATH, which contains
# only the dependencies. The directories of the podio build tree have to be
# prepended where it is used. Include directories of dependencies are registered
# via PODIO_ADD_TEST_INCLUDE_DIRS and picked up by PODIO_SET_TEST_ENV.
option(PODIO_TEST_ENV_INHERIT_PATHS
  "Pass the complete LD_LIBRARY_PATH and ROOT_INCLUDE_PATH of the configuring environment on to the tests"
  OFF)

# Get the location of the shared library of the passed imported target (for any
# of its configurations)
function(_podio_imported_location out_var target)
  set(location_props IMPORTED_LOCATION)
  get_target_property(configs ${target} IMPORTED_CONFIGURATIONS)
  if(configs)
    foreach(config IN LISTS configs)
      string(TOUPPER "${config}" config)
      list(APPEND location_props IMPORTED_LOCATION_${config})
    endforeach()
  endif()
  foreach(prop IN LISTS location_props)
    get_target_property(location ${target} ${prop})
    if(location MATCHES "\\.so(\\.[0-9]+)*$")
      set(${out_var} "${location}" PARENT_SCOPE)
      return()
    endif()
  endforeach()
endfunction()

# Determine the (symlink resolved) directories of the passed LIBRARIES and of
# all the libraries that they and the passed EXECUTABLES depend on, as resolved
# by the dynamic linker in the configuring environment. The default system
# library directories are omitted, since the dynamic linker searches them anyway
# (and putting them on LD_LIBRARY_PATH could change which libraries are picked
# up)
function(_podio_runtime_library_dirs out_var)
  cmake_parse_arguments(PARSE_ARGV 1 ARG "" "" "LIBRARIES;EXECUTABLES")
  execute_process(
    COMMAND ${PODIO_LDD_EXECUTABLE} ${ARG_LIBRARIES} ${ARG_EXECUTABLES}
    OUTPUT_VARIABLE ldd_output
    ERROR_QUIET
  )
  string(REGEX MATCHALL "=> /[^ \t\r\n]+" resolved_deps "${ldd_output}")
  set(dirs)
  foreach(lib IN LISTS ARG_LIBRARIES resolved_deps)
    string(REGEX REPLACE "^=> " "" lib "${lib}")
    get_filename_component(lib "${lib}" REALPATH)
    get_filename_component(dir "${lib}" DIRECTORY)
    if(NOT dir MATCHES "^(/usr)?/lib(32|64|x32)?(/[^/]+-linux-gnu[^/]*)?$")
      list(APPEND dirs "${dir}")
    endif()
  endforeach()
  if(dirs)
    list(REMOVE_DUPLICATES dirs)
  endif()
  set(${out_var} ${dirs} PARENT_SCOPE)
endfunction()

if(NOT PODIO_TEST_ENV_INHERIT_PATHS)
  find_program(PODIO_LDD_EXECUTABLE ldd)
  mark_as_advanced(PODIO_LDD_EXECUTABLE)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT PODIO_LDD_EXECUTABLE)
    message(STATUS "Cannot determine the runtime library paths for the tests on this platform, passing on LD_LIBRARY_PATH and ROOT_INCLUDE_PATH of the current environment")
    set(PODIO_TEST_ENV_INHERIT_PATHS ON)
  endif()
endif()

if(PODIO_TEST_ENV_INHERIT_PATHS)
  set(PODIO_TEST_LD_LIBRARY_PATH "$<$<TARGET_EXISTS:ROOT::Tree>:$<TARGET_FILE_DIR:ROOT::Tree>>:$<$<TARGET_EXISTS:SIO::sio>:$<TARGET_FILE_DIR:SIO::sio>>:$ENV{LD_LIBRARY_PATH}")
else()
  # The libraries podio links against directly. ldd takes care of everything
  # that these depend on
  set(_podio_dep_libs)
  foreach(_target IN ITEMS ROOT::Tree ROOT::ROOTNTuple ROOT::ROOTDataFrame
                           SIO::sio ${PODIO_ARROW_TARGET} ${PODIO_PARQUET_TARGET} Python3::Python)
    if(TARGET ${_target})
      _podio_imported_location(_location ${_target})
      list(APPEND _podio_dep_libs ${_location})
      unset(_location)
    endif()
  endforeach()

  # The python interpreter that runs the python tests and the libraries that ROOT
  # loads at runtime for the interpreter and the python bindings. These are
  # found without LD_LIBRARY_PATH, but the libraries they depend on might not be
  set(_podio_dep_executables)
  if(Python3_EXECUTABLE)
    get_filename_component(_podio_python_exe "${Python3_EXECUTABLE}" REALPATH)
    list(APPEND _podio_dep_executables "${_podio_python_exe}")
  endif()
  if(ROOT_LIBRARY_DIR)
    get_filename_component(_podio_root_libdir "${ROOT_LIBRARY_DIR}" REALPATH)
    file(GLOB _podio_root_runtime_libs
      ${_podio_root_libdir}/libCling.so
      ${_podio_root_libdir}/libcppyy*.so
      ${_podio_root_libdir}/libROOTTPython.so
      ${_podio_root_libdir}/ROOT/libROOTPythonizations*.so
    )
    list(APPEND _podio_dep_executables ${_podio_root_runtime_libs})
  endif()

  _podio_runtime_library_dirs(_podio_dep_lib_dirs
    LIBRARIES ${_podio_dep_libs}
    EXECUTABLES ${_podio_dep_executables}
  )
  string(REPLACE ";" ":" PODIO_TEST_LD_LIBRARY_PATH "${_podio_dep_lib_dirs}")

  message(STATUS "Library paths for the test environment: ${PODIO_TEST_LD_LIBRARY_PATH}")
endif()

# PODIO_ADD_TEST_INCLUDE_DIRS(<target> <subdir>)
#   Add the (symlink resolved) include directories of the passed (dependency)
#   target that contain the <subdir> with its headers to the ROOT_INCLUDE_PATH of
#   the test environment. In an LCG view, the include directory is a real
#   directory with symlinks to the header subdirectories of all packages, so we
#   have to resolve the subdirectory and go one level up again from there. Has
#   to be called before the tests that need these headers are defined.
function(PODIO_ADD_TEST_INCLUDE_DIRS target subdir)
  if(PODIO_TEST_ENV_INHERIT_PATHS)
    return()
  endif()
  get_target_property(include_dirs ${target} INTERFACE_INCLUDE_DIRECTORIES)
  get_property(registered_dirs GLOBAL PROPERTY PODIO_TEST_ROOT_INCLUDE_DIRS)
  foreach(dir IN LISTS include_dirs)
    if(IS_DIRECTORY "${dir}/${subdir}")
      get_filename_component(real_dir "${dir}/${subdir}" REALPATH)
      get_filename_component(real_dir "${real_dir}" DIRECTORY)
      if(NOT real_dir IN_LIST registered_dirs)
        message(STATUS "Include path for ${target} in the test environment: ${real_dir}")
        list(APPEND registered_dirs "${real_dir}")
      endif()
    endif()
  endforeach()
  set_property(GLOBAL PROPERTY PODIO_TEST_ROOT_INCLUDE_DIRS ${registered_dirs})
endfunction()

# The headers for the dictionaries of the SIO and Arrow backends include headers
# of these dependencies, which ROOT might have to parse at runtime
if(ENABLE_SIO)
  PODIO_ADD_TEST_INCLUDE_DIRS(SIO::sio sio)
endif()
if(ENABLE_ARROW)
  PODIO_ADD_TEST_INCLUDE_DIRS(${PODIO_ARROW_TARGET} arrow)
  if(ENABLE_PARQUET)
    PODIO_ADD_TEST_INCLUDE_DIRS(${PODIO_PARQUET_TARGET} parquet)
  endif()
endif()

#--- small utility helper function to set a consistent test environment for the passed test

# We need to preload the sanitizer runtime so that cling can load sanitizer-instrumented
# shared libraries via dlopen (Python tests). Only one sanitizer is assumed to be active.
if(USE_SANITIZER MATCHES "Address")
  set(_PODIO_SANITIZER_SHORT_NAME asan)
elseif(USE_SANITIZER MATCHES "Thread")
  set(_PODIO_SANITIZER_SHORT_NAME tsan)
elseif(USE_SANITIZER MATCHES "Undefined" AND CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
  set(_PODIO_SANITIZER_SHORT_NAME ubsan_standalone)
elseif(USE_SANITIZER MATCHES "Undefined")
  set(_PODIO_SANITIZER_SHORT_NAME ubsan)
endif()

if(_PODIO_SANITIZER_SHORT_NAME)
  if(CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
    set(_PODIO_SANITIZER_LIB_NAME "libclang_rt.${_PODIO_SANITIZER_SHORT_NAME}.so")
  else()
    set(_PODIO_SANITIZER_LIB_NAME "lib${_PODIO_SANITIZER_SHORT_NAME}.so")
  endif()
  execute_process(
    COMMAND ${CMAKE_CXX_COMPILER} -print-file-name=${_PODIO_SANITIZER_LIB_NAME}
    OUTPUT_VARIABLE _PODIO_SANITIZER_SO
    OUTPUT_STRIP_TRAILING_WHITESPACE
  )
  if(IS_ABSOLUTE "${_PODIO_SANITIZER_SO}" AND EXISTS "${_PODIO_SANITIZER_SO}")
    set(PODIO_SANITIZER_LIBRARY "${_PODIO_SANITIZER_SO}")
  elseif(NOT CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
    find_library(PODIO_SANITIZER_LIBRARY NAMES ${_PODIO_SANITIZER_SHORT_NAME})
  endif()
  if(PODIO_SANITIZER_LIBRARY)
    message(STATUS "Found sanitizer runtime library for test environment: ${PODIO_SANITIZER_LIBRARY}")
  else()
    message(WARNING "Could not find sanitizer runtime library; Python tests may fail under ${USE_SANITIZER} sanitizer")
  endif()
endif()

# PODIO_SET_TEST_ENV(test [PYTHON])
#   Sets the standard test environment for <test>.
#   Pass PYTHON for tests that invoke python3: the sanitizer runtime will be
#   preloaded via LD_PRELOAD so that cling can dlopen instrumented shared
#   libraries in case a sanitizer has been enabled for the build.
function(PODIO_SET_TEST_ENV test)
  cmake_parse_arguments(PARSE_ARGV 1 ARG "PYTHON;CLING" "" "")
  # We need to convert this into a list of arguments that can be used as environment variable
  list(JOIN PODIO_IO_HANDLERS " " IO_HANDLERS)
  if(PODIO_TEST_ENV_INHERIT_PATHS)
    set(dep_include_path "$ENV{ROOT_INCLUDE_PATH}")
  else()
    get_property(dep_include_dirs GLOBAL PROPERTY PODIO_TEST_ROOT_INCLUDE_DIRS)
    list(JOIN dep_include_dirs ":" dep_include_path)
  endif()
  set(test_environment
    ROOT_LIBRARY_PATH=${PROJECT_BINARY_DIR}/tests
    LD_LIBRARY_PATH=${PROJECT_BINARY_DIR}/src:${PODIO_TEST_LD_LIBRARY_PATH}
      PYTHONPATH=${PROJECT_SOURCE_DIR}/python:$ENV{PYTHONPATH}
      PODIO_SIOBLOCK_PATH=${PROJECT_BINARY_DIR}/tests
      PODIO_ARROW_PATH=${PROJECT_BINARY_DIR}/tests
      ROOT_INCLUDE_PATH=${PROJECT_SOURCE_DIR}/tests:${PROJECT_SOURCE_DIR}/include:${dep_include_path}
      SKIP_SIO_TESTS=$<NOT:$<BOOL:${ENABLE_SIO}>>
      IO_HANDLERS=${IO_HANDLERS}
      PODIO_USE_CLANG_FORMAT=${PODIO_USE_CLANG_FORMAT}
      PODIO_BASE=${PROJECT_SOURCE_DIR}
      PODIO_BUILD_BASE=${PROJECT_BINARY_DIR}
      ENABLE_SIO=${ENABLE_SIO}
      ENABLE_ARROW=${ENABLE_ARROW}
      PODIO_BUILD_BASE=${PROJECT_BINARY_DIR}
  )
  if(USE_SANITIZER MATCHES "Address")
    list(APPEND test_environment
      "LSAN_OPTIONS=suppressions=${PROJECT_SOURCE_DIR}/tests/lsan_suppressions.txt:$ENV{LSAN_OPTIONS}"
      "ASAN_OPTIONS=detect_stack_use_after_return=1:$ENV{ASAN_OPTIONS}"
    )
  elseif(USE_SANITIZER MATCHES "Thread")
    list(APPEND test_environment
      "TSAN_OPTIONS=suppressions=${PROJECT_SOURCE_DIR}/tests/tsan_suppressions.txt:$ENV{TSAN_OPTIONS}"
    )
  endif()
  # Preload the sanitizer runtime so cling can dlopen instrumented libraries
  if((ARG_PYTHON OR ARG_CLING) AND PODIO_SANITIZER_LIBRARY)
    list(APPEND test_environment "LD_PRELOAD=${PODIO_SANITIZER_LIBRARY}:$ENV{LD_PRELOAD}")
  endif()
  set_property(TEST ${test}
    PROPERTY ENVIRONMENT "${test_environment}"
  )
endfunction()

#--- small utility helper function to allow for a more terse definition of tests below
function(CREATE_PODIO_TEST sourcefile additional_libs)
  string( REPLACE ".cpp" "" name ${sourcefile} )
  add_executable( ${name} ${sourcefile} )
  add_test(NAME ${name} COMMAND ${name})

  target_link_libraries(${name} PRIVATE TestDataModel ExtensionDataModel InterfaceExtensionDataModel ${additional_libs})
  PODIO_SET_TEST_ENV(${name})
endfunction()
