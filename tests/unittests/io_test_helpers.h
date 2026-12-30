#ifndef PODIO_TESTS_UNITTESTS_IO_TEST_HELPERS_H // NOLINT(llvm-header-guard): folder structure not suitable
#define PODIO_TESTS_UNITTESTS_IO_TEST_HELPERS_H // NOLINT(llvm-header-guard): folder structure not suitable

// Helpers shared by unittest.cpp and the reader / writer tests that are only
// compiled when the corresponding I/O backend is enabled

#include "catch2/catch_test_macros.hpp"
#include "catch2/matchers/catch_matchers_string.hpp"
#include "catch2/matchers/catch_matchers_vector.hpp"

#include "podio/Frame.h"
#include "podio/FrameCategories.h"
#include "podio/UserDataCollection.h"

#include "datamodel/ExampleClusterCollection.h"
#include "datamodel/ExampleHitCollection.h"
#include "datamodel/ExampleWithOneRelationCollection.h"
#include "datamodel/ExampleWithVectorMemberCollection.h"
#include "datamodel/MutableExampleHit.h"

#include <cstddef>
#include <filesystem>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

// Helper functionality to keep the tests with a common setup a bit shorter
inline auto createCollections(const size_t nElements = 3u) {
  auto colls = std::make_tuple(ExampleHitCollection(), ExampleClusterCollection(), ExampleWithVectorMemberCollection(),
                               podio::UserDataCollection<float>());
  auto& [hitColl, clusterColl, vecMemColl, userDataColl] = colls;

  for (auto i = 0u; i < nElements; ++i) {
    auto hit = hitColl.create();
    hit.cellID(i);
    hit.energy(100.f * i);
    auto cluster = clusterColl.create();
    // create a few relations as well
    cluster.addHits(hit);
    cluster.energy(150.f * i);

    auto vecMem = vecMemColl.create();
    vecMem.addcount(i);
    vecMem.addcount(42 + i);

    userDataColl.push_back(3.14f * i);
  }

  return colls;
}

template <typename ReaderT, typename WriterT>
void runOpenOnlyOnceCheck(const std::string& filename) {
  {
    auto frame = podio::Frame();
    auto hits = ExampleHitCollection();
    hits.create();
    frame.put(std::move(hits), "hits");
    auto writer = WriterT(filename);
    writer.writeFrame(frame, podio::Category::Event);
    writer.finish();
  }

  auto reader = ReaderT();
  // A failed attempt does not count as having opened a file
  REQUIRE_THROWS_AS(reader.openFile("NonExistentFile"), std::runtime_error);
  reader.openFile(filename);
  REQUIRE_THROWS_AS(reader.openFile(filename), std::logic_error);
  REQUIRE(reader.getEntries(podio::Category::Event) == 1);
}

// Write a template function that can be used with different writers in order to
// be able to tag the unittests differently. This is necessary because the
// ROOTWriter fails with ASan, but the ROOTNTuple writer doesn't
template <typename WriterT>
void runConsistentFrameTest(const std::string& filename) {
  using Catch::Matchers::ContainsSubstring;

  podio::Frame frame;

  frame.put(ExampleClusterCollection(), "clusters");
  frame.put(ExampleClusterCollection(), "clusters2");
  frame.put(ExampleHitCollection(), "hits");

  WriterT writer(filename);
  writer.writeFrame(frame, "full");

  // Write a frame with more collections
  frame.put(ExampleHitCollection(), "hits2");
  REQUIRE_THROWS_WITH(writer.writeFrame(frame, "full"),
                      ContainsSubstring("Trying to write category") &&
                          ContainsSubstring("inconsistent collection content") &&
                          ContainsSubstring("superfluous: [hits2]"));

  // Write a frame with less collections
  podio::Frame frame2;
  frame2.put(ExampleClusterCollection(), "clusters");
  frame2.put(ExampleClusterCollection(), "clusters2");
  REQUIRE_THROWS_WITH(writer.writeFrame(frame2, "full"),
                      ContainsSubstring("Collection 'hits' in category") &&
                          ContainsSubstring("not available in Frame"));

  // Write only a subset of collections
  const std::vector<std::string> collsToWrite = {"clusters", "hits"};
  writer.writeFrame(frame, "subset", collsToWrite);

  // Frame is missing a collection
  REQUIRE_THROWS_AS(writer.writeFrame(frame2, "subset", collsToWrite), std::runtime_error);

  // Don't throw if frame contents are different, but the subset that is written
  // is consistent
  const std::vector<std::string> otherCollsToWrite = {"clusters", "clusters2"};
  writer.writeFrame(frame, "subset2", otherCollsToWrite);
  REQUIRE_NOTHROW(writer.writeFrame(frame2, "subset2", otherCollsToWrite));

  // Duplicate requests must work on both the first and subsequent frames.
  const std::vector<std::string> duplicateCollsToWrite = {"hits", "clusters", "hits"};
  REQUIRE_NOTHROW(writer.writeFrame(frame, "duplicates", duplicateCollsToWrite));
  REQUIRE_NOTHROW(writer.writeFrame(frame, "duplicates", duplicateCollsToWrite));
  REQUIRE_NOTHROW(writer.writeFrame(frame, "duplicates", {"clusters", "hits", "clusters"}));
  REQUIRE_NOTHROW(writer.writeFrame(frame, "duplicates", collsToWrite));

  // Duplicates must not hide missing collections or appear as extra collections.
  REQUIRE_THROWS_WITH(writer.writeFrame(frame, "duplicates", {"clusters", "clusters"}),
                      ContainsSubstring("inconsistent collection content") && ContainsSubstring("missing: [hits]"));
  REQUIRE_THROWS_WITH(writer.writeFrame(frame, "duplicates", {"clusters", "hits", "hits2", "hits2"}),
                      ContainsSubstring("inconsistent collection content") &&
                          ContainsSubstring("superfluous: [hits2]"));

  // Make sure that restricting the second frame works.
  // See https://github.com/AIDASoft/podio/issues/382 for the original issue
  writer.writeFrame(frame2, "full_frame2");
  REQUIRE_NOTHROW(writer.writeFrame(frame, "full_frame2", frame2.getAvailableCollections()));

  // Names differing only by case remain distinct and normalize consistently.
  frame.put(ExampleHitCollection(), "Hits");
  REQUIRE_NOTHROW(writer.writeFrame(frame, "case_sensitive", {"hits", "Hits", "hits"}));
  REQUIRE_NOTHROW(writer.writeFrame(frame, "case_sensitive", {"Hits", "hits", "Hits"}));
  REQUIRE_THROWS_WITH(writer.writeFrame(frame, "case_sensitive", {"hits", "hits"}),
                      ContainsSubstring("inconsistent collection content") && ContainsSubstring("missing: [Hits]"));

  REQUIRE_NOTHROW(writer.writeFrame(frame, "case_replaced", {"hits"}));
  REQUIRE_THROWS_WITH(writer.writeFrame(frame, "case_replaced", {"Hits"}),
                      ContainsSubstring("missing: [hits]") && ContainsSubstring("superfluous: [Hits]"));
}

template <typename WriterT>
void runCheckConsistencyTest(const std::string& filename) {
  using Catch::Matchers::UnorderedEquals;

  WriterT writer(filename);
  podio::Frame frame;
  frame.put(ExampleClusterCollection(), "clusters");
  frame.put(ExampleClusterCollection(), "clusters2");
  frame.put(ExampleHitCollection(), "hits");
  writer.writeFrame(frame, "frame");

  // Cumbersome way to get the collections that are used for this category
  const auto& [categoryColls, emptyVec] = writer.checkConsistency({}, "frame");
  REQUIRE_THAT(categoryColls, UnorderedEquals<std::string>({"clusters", "clusters2", "hits"}));
  REQUIRE(emptyVec.empty());

  const std::vector<std::string> collsToWrite = {"clusters", "clusters2", "non-existant"};
  const auto& [missing, superfluous] = writer.checkConsistency(collsToWrite, "frame");
  REQUIRE_THAT(missing, UnorderedEquals<std::string>({"hits"}));
  REQUIRE_THAT(superfluous, UnorderedEquals<std::string>({"non-existant"}));

  const auto& [duplicateMissing, duplicateSuperfluous] =
      writer.checkConsistency({"clusters", "clusters2", "hits", "hits"}, "frame");
  REQUIRE(duplicateMissing.empty());
  REQUIRE(duplicateSuperfluous.empty());

  const auto& [missingWithDuplicates, extraWithDuplicates] =
      writer.checkConsistency({"clusters", "clusters", "clusters2"}, "frame");
  REQUIRE_THAT(missingWithDuplicates, UnorderedEquals<std::string>({"hits"}));
  REQUIRE(extraWithDuplicates.empty());

  const auto& [missingWithExtra, dedupedExtra] =
      writer.checkConsistency({"clusters", "clusters2", "non-existant", "non-existant"}, "frame");
  REQUIRE_THAT(missingWithExtra, UnorderedEquals<std::string>({"hits"}));
  REQUIRE_THAT(dedupedExtra, UnorderedEquals<std::string>({"non-existant"}));

  const auto& [unknownMissing, unknownExtra] = writer.checkConsistency({"hits", "hits", "clusters"}, "unknown");
  REQUIRE(unknownMissing.empty());
  REQUIRE_THAT(unknownExtra, UnorderedEquals<std::string>({"clusters", "hits"}));
}

template <typename ReaderT, typename WriterT>
void runRelationAfterCloneCheck(const std::string& filename = "unittest_relations_after_cloning.root") {
  auto [hitColl, clusterColl, vecMemColl, userDataColl] = createCollections();
  auto frame = podio::Frame();
  // Empty relations
  auto emptyColl = ExampleClusterCollection();
  emptyColl.create();
  emptyColl.create();
  frame.put(std::move(emptyColl), "emptyClusters");
  // OneToOne relations
  auto oneToOneColl = ExampleWithOneRelationCollection();
  auto obj = oneToOneColl.create();
  obj.cluster(clusterColl[1]);

  frame.put(std::move(oneToOneColl), "oneToOne");
  frame.put(std::move(hitColl), "hits");
  frame.put(std::move(clusterColl), "clusters");
  frame.put(std::move(vecMemColl), "vectors");

  auto writer = WriterT(filename);
  writer.writeFrame(frame, podio::Category::Event);
  writer.finish();
  auto reader = ReaderT();
  reader.openFile(filename);
  auto readFrame = podio::Frame(reader.readNextEntry(podio::Category::Event));

  auto& clusters = readFrame.get<ExampleClusterCollection>("clusters");

  auto nCluster = clusters[0].clone();
  REQUIRE(nCluster.Hits().size() == 1);

  auto hit = MutableExampleHit(420, {}, {}, {}, {});
  nCluster.addHits(hit);
  REQUIRE(nCluster.Hits().size() == 2);
  REQUIRE(nCluster.Hits()[1].cellID() == 420);

  auto nCluster2 = nCluster.clone();
  REQUIRE(nCluster2.Hits().size() == 2);
  auto anotherHit = MutableExampleHit(421, {}, {}, {}, {});
  nCluster2.addHits(anotherHit);
  REQUIRE(nCluster2.Hits().size() == 3);
  REQUIRE(nCluster2.Hits()[2].cellID() == 421);

  auto& vectors = readFrame.get<ExampleWithVectorMemberCollection>("vectors");
  auto nVec = vectors[0].clone();
  REQUIRE(nVec.count().size() == 2);
  nVec.addcount(420);
  REQUIRE(nVec.count().size() == 3);
  REQUIRE(nVec.count()[2] == 420);

  auto newClusterCollection = ExampleClusterCollection();
  auto newHitCollection = ExampleHitCollection();
  auto& emptyClusters = readFrame.get<ExampleClusterCollection>("emptyClusters");
  auto nEmptyCluster = emptyClusters[0].clone();
  REQUIRE(nEmptyCluster.Hits().empty());
  nEmptyCluster.addHits(hit);
  REQUIRE(nEmptyCluster.Hits().size() == 1);
  REQUIRE(nEmptyCluster.Hits()[0].cellID() == 420);
  nEmptyCluster.addHits(anotherHit);
  REQUIRE(nEmptyCluster.Hits().size() == 2);
  REQUIRE(nEmptyCluster.Hits()[1].cellID() == 421);
  newClusterCollection.push_back(nEmptyCluster);
  newHitCollection.push_back(hit);
  newHitCollection.push_back(anotherHit);

  auto& collWithOneRelation = readFrame.get<ExampleWithOneRelationCollection>("oneToOne");
  REQUIRE(collWithOneRelation.size() == 1);
  auto nObj = collWithOneRelation[0].clone();
  REQUIRE(collWithOneRelation[0].cluster().energy() == 150.);
  REQUIRE(nObj.cluster().energy() == 150.);

  // Test cloned objects after writing and reading
  auto newName = std::filesystem::path(filename)
                     .replace_extension("_cloned" + std::filesystem::path(filename).extension().string())
                     .string();
  auto newWriter = WriterT(newName);
  auto newFrame = podio::Frame();
  newFrame.put(std::move(newClusterCollection), "emptyClusters");
  newFrame.put(std::move(newHitCollection), "hits");
  newWriter.writeFrame(newFrame, podio::Category::Event);
  newWriter.finish();
  auto newReader = ReaderT();
  newReader.openFile(newName);
  auto afterCloneFrame = podio::Frame(newReader.readNextEntry(podio::Category::Event));

  auto& newEmptyClusters = afterCloneFrame.get<ExampleClusterCollection>("emptyClusters");
  auto oneHitCluster = newEmptyClusters[0].clone();
  auto newHit = ExampleHit(422, 0., 0., 0., 0.);
  auto newAnotherHit = ExampleHit(423, 0., 0., 0., 0.);
  REQUIRE(nEmptyCluster.Hits().size() == 2);
  REQUIRE(nEmptyCluster.Hits()[0].cellID() == 420);
  REQUIRE(nEmptyCluster.Hits()[1].cellID() == 421);
  nEmptyCluster.addHits(newHit);
  REQUIRE(nEmptyCluster.Hits().size() == 3);
  REQUIRE(nEmptyCluster.Hits()[2].cellID() == 422);
  nEmptyCluster.addHits(newAnotherHit);
  REQUIRE(nEmptyCluster.Hits().size() == 4);
  REQUIRE(nEmptyCluster.Hits()[3].cellID() == 423);
}

#endif // PODIO_TESTS_UNITTESTS_IO_TEST_HELPERS_H
