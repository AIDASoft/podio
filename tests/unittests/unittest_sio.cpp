// Unit tests for the SIO based readers and writers. Only compiled when podio is
// built with SIO support.

#include "io_test_helpers.h"

#include "podio/SIOLegacyReader.h"
#include "podio/SIOReader.h"
#include "podio/SIOWriter.h"

#include "catch2/catch_test_macros.hpp"

#include <stdexcept>

TEST_CASE("Missing files with SIO readers", "[basics]") {
  auto sio_legacy_reader = podio::SIOLegacyReader();
  REQUIRE_THROWS_AS(sio_legacy_reader.openFile("NonExistentFile.sio"), std::runtime_error);

  auto sio_frame_reader = podio::SIOReader();
  REQUIRE_THROWS_AS(sio_frame_reader.openFile("NonExistentFile.root"), std::runtime_error);
}

TEST_CASE("Readers can only open files once with SIO", "[basics][sio]") {
  runOpenOnlyOnceCheck<podio::SIOReader, podio::SIOWriter>("unittests_open_only_once.sio");
}

TEST_CASE("Relations after cloning with SIO", "[relations][basics]") {
  runRelationAfterCloneCheck<podio::SIOReader, podio::SIOWriter>("unittests_relations_after_cloning.sio");
}
