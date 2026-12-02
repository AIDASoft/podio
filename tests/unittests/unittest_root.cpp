// Unit tests for the TTree and RNTuple based readers and writers. Only compiled
// when podio is built with ROOT support.

#include "io_test_helpers.h"

#include "podio/ROOTLegacyReader.h"
#include "podio/ROOTReader.h"
#include "podio/ROOTWriter.h"
#if PODIO_ENABLE_RNTUPLE
  #include "podio/RNTupleReader.h"
  #include "podio/RNTupleWriter.h"
#endif

#include "catch2/catch_test_macros.hpp"

#include <stdexcept>

TEST_CASE("Missing files with ROOT readers", "[basics]") {
  auto root_legacy_reader = podio::ROOTLegacyReader();
  REQUIRE_THROWS_AS(root_legacy_reader.openFile("NonExistentFile.root"), std::runtime_error);

  auto root_frame_reader = podio::ROOTReader();
  REQUIRE_THROWS_AS(root_frame_reader.openFile("NonExistentFile.root"), std::runtime_error);
}

TEST_CASE("Missing files with ROOT writers", "[basics]") {
  REQUIRE_THROWS_AS(podio::ROOTWriter("NonExistentDir/file.root"), std::runtime_error);
}

TEST_CASE("Readers can only open files once with TTrees", "[ASAN-FAIL][UBSAN-FAIL][basics][root]") {
  runOpenOnlyOnceCheck<podio::ROOTReader, podio::ROOTWriter>("unittests_open_only_once.root");
}

TEST_CASE("Relations after cloning with TTrees", "[ASAN-FAIL][UBSAN-FAIL][relations][basics]") {
  runRelationAfterCloneCheck<podio::ROOTReader, podio::ROOTWriter>("unittests_relations_after_cloning.root");
}

TEST_CASE("ROOTWriter consistent frame contents", "[ASAN-FAIL][UBSAN-FAIL][THREAD-FAIL][basics][root]") {
  // The UBSAN-FAIL and TSAN-FAIL only happens on clang12 in CI.
  runConsistentFrameTest<podio::ROOTWriter>("unittests_frame_consistency.root");
}

TEST_CASE("ROOTWriter check consistency", "[ASAN-FAIL][UBSAN-FAIL][basics][root]") {
  runCheckConsistencyTest<podio::ROOTWriter>("unittests_frame_check_consistency.root");
}

#if PODIO_ENABLE_RNTUPLE
TEST_CASE("Missing files with RNTuple writers", "[basics]") {
  REQUIRE_THROWS_AS(podio::RNTupleWriter("NonExistentDir/file.root"), std::runtime_error);
}

TEST_CASE("Readers can only open files once with RNTuple", "[UBSAN-FAIL][basics][root]") {
  runOpenOnlyOnceCheck<podio::RNTupleReader, podio::RNTupleWriter>("unittests_open_only_once_rntuple.root");
}

TEST_CASE("Relations after cloning with RNTuple", "[UBSAN-FAIL][relations][basics]") {
  runRelationAfterCloneCheck<podio::RNTupleReader, podio::RNTupleWriter>(
      "unittests_relations_after_cloning_rntuple.root");
}

TEST_CASE("RNTupleWriter consistent frame contents", "[UBSAN-FAIL][basics][root]") {
  runConsistentFrameTest<podio::RNTupleWriter>("unittests_frame_consistency_rntuple.root");
}

TEST_CASE("RNTupleWriter check consistency", "[UBSAN-FAIL][basics][root]") {
  runCheckConsistencyTest<podio::RNTupleWriter>("unittests_frame_check_consistency_rntuple.root");
}
#endif
