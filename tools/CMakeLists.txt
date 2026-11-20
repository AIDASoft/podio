
add_executable(podio-test-hashes src/podio-test-hashes.cpp)
target_link_libraries(podio-test-hashes PRIVATE podio::podio)
install(TARGETS podio-test-hashes EXPORT podioTargets DESTINATION "${CMAKE_INSTALL_BINDIR}")

add_executable(podio-dump-tool src/podio-dump-tool.cpp)
target_link_libraries(podio-dump-tool PRIVATE podio::podio podio::podioIO)

# Some libstdc++ versions provide the terminal I/O support for <print> in libstdc++exp.
set(podio_std_print_example [=[
  #include <format>
  #include <print>

  int main() {
    std::println("{}", std::format("{}", 42));
  }
]=])
check_cxx_source_compiles("${podio_std_print_example}" PODIO_STD_PRINT_LINKS)
if(NOT PODIO_STD_PRINT_LINKS)
  include(CMakePushCheckState)
  cmake_push_check_state()
  list(APPEND CMAKE_REQUIRED_LIBRARIES stdc++exp)
  check_cxx_source_compiles("${podio_std_print_example}" PODIO_STD_PRINT_LINKS_WITH_STDCXXEXP)
  cmake_pop_check_state()
  if(NOT PODIO_STD_PRINT_LINKS_WITH_STDCXXEXP)
    message(FATAL_ERROR "podio-dump requires a C++23 standard library with working std::format and std::print support.")
  endif()
  target_link_libraries(podio-dump-tool PRIVATE stdc++exp)
endif()
unset(podio_std_print_example)

install(TARGETS podio-dump-tool EXPORT podioTargets DESTINATION ${CMAKE_INSTALL_BINDIR})

install(PROGRAMS ${CMAKE_CURRENT_LIST_DIR}/podio-dump DESTINATION ${CMAKE_INSTALL_BINDIR})
install(PROGRAMS ${CMAKE_CURRENT_LIST_DIR}/podio-dump-legacy DESTINATION ${CMAKE_INSTALL_BINDIR})
install(PROGRAMS ${CMAKE_CURRENT_LIST_DIR}/json-to-yaml DESTINATION ${CMAKE_INSTALL_BINDIR})
install(PROGRAMS ${CMAKE_CURRENT_LIST_DIR}/podio-vis DESTINATION ${CMAKE_INSTALL_BINDIR})
if(ENABLE_RNTUPLE)
  install(PROGRAMS ${CMAKE_CURRENT_LIST_DIR}/podio-ttree-to-rntuple DESTINATION ${CMAKE_INSTALL_BINDIR})
endif()
install(PROGRAMS ${CMAKE_CURRENT_LIST_DIR}/podio-merge-files DESTINATION ${CMAKE_INSTALL_BINDIR})

# Add a very basic test of podio-vis
if(BUILD_TESTING)
  # Helper function for easily creating "tests" that simply execute podio-vis
  # with different arguments. Not crashing is considered success.
  #
  # Args:
  #     name        the name of the test
  function(CREATE_VIS_TEST name)
    add_test(NAME ${name} COMMAND ./podio-vis ${ARGN})
    PODIO_SET_TEST_ENV(${name})

    set_tests_properties(${name} PROPERTIES
       WORKING_DIRECTORY ${CMAKE_CURRENT_LIST_DIR}
       )
  endfunction()

  CREATE_VIS_TEST(podio-vis-help --help)
  CREATE_VIS_TEST(podio-vis-datamodel --dot ${PROJECT_SOURCE_DIR}/tests/datalayout.yaml)
  CREATE_VIS_TEST(podio-vis-datamodel-extension --dot --upstream-edm datamodel:${PROJECT_SOURCE_DIR}/tests/datalayout.yaml ${PROJECT_SOURCE_DIR}/tests/datalayout_extension.yaml)
endif()

# Add a very basic tests here to make sure that podio-dump at least runs
if(BUILD_TESTING)
  # Copy these two files into the build tree to be able to test things
  configure_file(${CMAKE_CURRENT_SOURCE_DIR}/json-to-yaml ${CMAKE_CURRENT_BINARY_DIR}/json-to-yaml COPYONLY)
  configure_file(${CMAKE_CURRENT_SOURCE_DIR}/podio-dump ${CMAKE_CURRENT_BINARY_DIR}/podio-dump COPYONLY)

  # Helper function for easily creating "tests" that simply execute podio-dump
  # with different arguments. Not crashing is considered success.
  #
  # Args:
  #     name        the name of the test
  #     depends_on  the test fixture name(s) of the test(s) that produces the required input file
  function(CREATE_DUMP_TEST name depends_on)
    add_test(NAME ${name} COMMAND ${CMAKE_CURRENT_BINARY_DIR}/podio-dump ${ARGN})
    PODIO_SET_TEST_ENV(${name})

    set_tests_properties(${name} PROPERTIES
       WORKING_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}
       )
    if (depends_on)
      set_tests_properties(${name} PROPERTIES
        FIXTURES_REQUIRED ${depends_on}
        )
    endif()
  endfunction()

  # Helper function for easily creating "tests" that simply execute podio-dump
  # with different arguments on legacy input files. Not crashing is considered
  # success.
  #
  # Args:
  #     name        the name suffix of the test (the actual name will be assembled)
  #     version     the legacy version of the input
  #     input_file  the input file to use
  function(CREATE_LEGACY_DUMP_TEST name version input_file)
    set(_name podio-dump-legacy_${name}_${version})
    ExternalData_Add_Test(legacy_test_cases
      NAME ${_name}
      COMMAND ./podio-dump-legacy ${ARGN} DATA{${PROJECT_SOURCE_DIR}/tests/input_files/${input_file}}
    )
    PODIO_SET_TEST_ENV(${_name} PYTHON)

    set_tests_properties(${_name} PROPERTIES
      WORKING_DIRECTORY ${CMAKE_CURRENT_LIST_DIR}
    )
  endfunction()

  CREATE_DUMP_TEST(podio-dump-help _dummy_target_ --help)
  # A range that ends before it starts is an error, not a huge list of entries.
  # This fails while parsing the arguments, so the input file doesn't have to exist
  CREATE_DUMP_TEST(podio-dump-reversed-range "" non-existent-file.root --entries 3:1)
  set_tests_properties(podio-dump-reversed-range PROPERTIES
    PASS_REGULAR_EXPRESSION "'3:1' cannot be parsed into a list of entries"
    )
  CREATE_DUMP_TEST(podio-dump-version "" --version)
  set_tests_properties(podio-dump-version PROPERTIES
    PASS_REGULAR_EXPRESSION "podio ${podio_VERSION_MAJOR}[.]${podio_VERSION_MINOR}[.]${podio_VERSION_PATCH}")
  if(ENABLE_ROOT)
    CREATE_DUMP_TEST(podio-dump-root "podio_write_root_fixture" ${PROJECT_BINARY_DIR}/tests/root_io/example_frame.root)
    CREATE_DUMP_TEST(podio-dump-detailed-root "podio_write_root_fixture" --detailed --category other_events --entries 2:3 ${PROJECT_BINARY_DIR}/tests/root_io/example_frame.root)
    CREATE_DUMP_TEST(podio-dump-all-events "podio_write_root_fixture" ${PROJECT_BINARY_DIR}/tests/root_io/example_frame.root --entries -1)

    CREATE_LEGACY_DUMP_TEST("root" v00-16-06 v00-16-06-example.root)
    CREATE_LEGACY_DUMP_TEST("root-detailed" v00-16-06 v00-16-06-example.root --detailed --entries 2:3)
  endif()

  if (ENABLE_SIO)
    CREATE_DUMP_TEST(podio-dump-sio "podio_write_sio_fixture" --entries 4:7 ${PROJECT_BINARY_DIR}/tests/sio_io/example_frame.sio)
    CREATE_DUMP_TEST(podio-dump-detailed-sio "podio_write_sio_fixture" --detailed --entries 9 ${PROJECT_BINARY_DIR}/tests/sio_io/example_frame.sio)

    if (ENABLE_ROOT)
      CREATE_LEGACY_DUMP_TEST("sio" v00-16-06 v00-16-06-example.sio)
      CREATE_LEGACY_DUMP_TEST("sio-detailed" v00-16-06 v00-16-06-example.sio --detailed --entries 2:3)
    endif()
  endif()

  if (ENABLE_RNTUPLE)
    CREATE_DUMP_TEST(podio-dump-rntuple "podio_write_rntuple_fixture" ${PROJECT_BINARY_DIR}/tests/root_io/example_rntuple.root)
    CREATE_DUMP_TEST(podio-dump-detailed-rntuple "podio_write_rntuple_fixture" --detailed --category events --entries 1:3 ${PROJECT_BINARY_DIR}/tests/root_io/example_rntuple.root)
  endif()

endif()
