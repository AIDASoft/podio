#ifndef PODIO_TESTS_READ_FRAME_H // NOLINT(llvm-header-guard): folder structure not suitable
#define PODIO_TESTS_READ_FRAME_H // NOLINT(llvm-header-guard): folder structure not suitable

#include "datamodel/ExampleHitCollection.h"
#include "datamodel/ExampleWithInterfaceRelationCollection.h"
#include "datamodel/ExampleWithVectorMemberCollection.h"
#include "read_test.h"

#include "extension_model/ContainedTypeCollection.h"
#include "extension_model/ExternalComponentTypeCollection.h"
#include "extension_model/ExternalRelationTypeCollection.h"

#include "interface_extension_model/AnotherHitCollection.h"
#include "interface_extension_model/EnergyInterface.h"
#include "interface_extension_model/ExampleWithInterfaceRelationCollection.h"
#include "interface_extension_model/TestInterfaceLinkCollection.h"
#include "interface_extension_model/TestTreeLinkCollection.h"
#include "interface_extension_model/TreeNodeCollection.h"

#include "podio/Frame.h"
#include "podio/Reader.h"

#include <iostream>
#include <stdexcept>

void processExtensions(const podio::Frame& event, int iEvent, podio::version::Version) {
  const auto& extColl = event.get<extension::ContainedTypeCollection>("extension_Contained");
  ASSERT(extColl.size() == 1, "extension_Contained collection should have one element")
  auto extElem = extColl[0];
  const auto& polVec = extElem.getAVector();
  ASSERT(polVec.r == iEvent * 123.f, "polVec.r value not as expected")
  ASSERT(polVec.phi == 0.15f, "polVec.phi value not as expected")
  ASSERT(polVec.rho == 3.14f, "polVec.phi value not as expected")

  const auto& extCompColl = event.get<extension::ExternalComponentTypeCollection>("extension_ExternalComponent");
  ASSERT(extCompColl.size() == 1, "extension_ExternalComponent should have one element")
  auto extCompElem = extCompColl[0];
  ASSERT((extCompElem.getAStruct().p == std::array{iEvent, iEvent - 2, iEvent + 4, iEvent * 8}),
         "aStruct.p value not as expected")
  ASSERT(extCompElem.getAComponent().aStruct.data.x == 42 * iEvent, "aComponent.aStruct.x value not as expected")
  ASSERT(extCompElem.getAComponent().nspStruct.x == iEvent, "aComponent.nspStruct.x value not as expected")
  ASSERT(extCompElem.getAComponent().nspStruct.y == iEvent * 2, "aComponent.nspStruct.y value not as expected")

  const auto& extRelColl = event.get<extension::ExternalRelationTypeCollection>("extension_ExternalRelation");
  ASSERT(extRelColl.size() == 3, "extension_ExternalRelation collection should contain 3 elements")

  const auto& hits = event.get<ExampleHitCollection>("hits");
  auto elem0 = extRelColl[0];
  ASSERT(elem0.getWeight() == iEvent * 100.f, "weight of first element not as expected")
  ASSERT(elem0.getSingleHit() == hits[0], "single hit relation not as expected")

  const auto& clusters = event.get<ExampleClusterCollection>("clusters");
  auto elem1 = extRelColl[1];
  const auto relClusters = elem1.getClusters();
  ASSERT(relClusters.size() == 2, "element should have two related clusters")
  ASSERT(relClusters[0] == clusters[1], "first related cluster not as expected")
  ASSERT(relClusters[1] == clusters[0], "first related cluster not as expected")

  auto elem2 = extRelColl[2];
  const auto& structs = elem2.getSomeStructs();
  ASSERT(structs.size() == 3, "element should have 3 struct vector members")
  ASSERT(structs[0].y == 0, "struct value not as expected")
  ASSERT(structs[1].y == iEvent, "struct value not as expected")
  ASSERT(structs[2].y == 2 * iEvent, "struct value not as expected")
}

void checkVecMemSubsetColl(const podio::Frame& event) {
  const auto& subsetColl = event.get<ExampleWithVectorMemberCollection>("VectorMemberSubsetColl");
  const auto& origColl = event.get<ExampleWithVectorMemberCollection>("WithVectorMember");
  ASSERT(subsetColl.isSubsetCollection(), "subset collection not read back as a subset collection")
  ASSERT(subsetColl.size() == 1, "subset collection should have size 1")
  ASSERT(subsetColl[0] == origColl[0], "subset coll does not have the right contents")
}

void checkInterfaceCollection(const podio::Frame& event) {
  const auto& interfaceColl = event.get<ExampleWithInterfaceRelationCollection>("interface_examples");
  ASSERT(interfaceColl.size() == 2, "interface_examples should have two elements")

  const auto& hits = event.get<ExampleHitCollection>("hits");
  const auto& particles = event.get<ExampleMCCollection>("mcparticles");
  const auto& clusters = event.get<ExampleClusterCollection>("clusters");

  const auto iface0 = interfaceColl[0];
  const auto iface1 = interfaceColl[1];

  ASSERT(iface0.aSingleEnergyType() == hits[0], "OneToOneRelation aSingleEnergy not persisted as expected")
  ASSERT(iface1.aSingleEnergyType() == clusters[0], "OneToOneRelation aSingleEnergy not persisted as expected")

  const auto iface0Rels = iface0.manyEnergies();
  ASSERT(iface0Rels.size() == 3, "OneToManyRelation to interface does not have the expected number of related elements")
  ASSERT(iface0Rels[0] == hits[0], "OneToManyRelations to interface not persisted correctly")
  ASSERT(iface0Rels[1] == clusters[0], "OneToManyRelations to interface not persisted correctly")
  ASSERT(iface0Rels[2] == particles[0], "OneToManyRelations to interface not persisted correctly")

  const auto iface1Rels = iface1.manyEnergies();
  ASSERT(iface1Rels.size() == 3, "OneToManyRelation to interface does not have the expected number of related elements")
  ASSERT(iface1Rels[0] == particles[0], "OneToManyRelations to interface not persisted correctly")
  ASSERT(iface1Rels[1] == hits[0], "OneToManyRelations to interface not persisted correctly")
  ASSERT(iface1Rels[2] == clusters[0], "OneToManyRelations to interface not persisted correctly")
}

void checkInterfaceExtension(const podio::Frame& event) {
  const auto& interfaceColl =
      event.get<iextension::ExampleWithInterfaceRelationCollection>("extension_interface_relation");
  ASSERT(interfaceColl.size() == 2, "extension_inteface_relation should have two elements")

  const auto& hits = event.get<ExampleHitCollection>("hits");
  const auto& anotherHits = event.get<iextension::AnotherHitCollection>("anotherHits");

  const auto iface0 = interfaceColl[0];
  const auto iface1 = interfaceColl[1];

  ASSERT(iface0.singleEnergy() == hits[0], "OneToOneRelation singleEnergy not persisted as expected")
  ASSERT(iface1.singleEnergy() == anotherHits[0], "OneToOneRelation singleEnergy not persisted as expected")

  const auto iface0Rels = iface0.manyEnergies();
  ASSERT(iface0Rels.size() == 2, "OneToManyRelation to interface does not have the expected number of related elements")
  ASSERT(iface0Rels[0] == hits[0], "OneToManyRelations to interface not persisted correctly")
  ASSERT(iface0Rels[1] == anotherHits[0], "OneToManyRelations to interface not persisted correctly")

  const auto iface1Rels = iface1.manyEnergies();
  ASSERT(iface1Rels.size() == 2, "OneToManyRelation to interface does not have the expected number of related elements")
  ASSERT(iface1Rels[0] == hits[0], "OneToManyRelations to interface not persisted correctly")
  ASSERT(iface1Rels[1] == anotherHits[0], "OneToManyRelations to interface not persisted correctly")

  const auto& linkColl = event.get<iextension::TestInterfaceLinkCollection>("extension_interface_links");
  ASSERT(linkColl.size() == 3, "extension_interface_links should have three elements")
  auto link = linkColl[0];
  ASSERT(link.get<ExampleHit>() == hits[0], "Link to interface 'FROM' not persisted correctly");
  ASSERT(link.get<iextension::EnergyInterface>() == anotherHits[0], "Link to interface 'TO' not persisted correctly");
  ASSERT(link.getWeight() == 1.23f, "Link to interface weight not persisted correctly");
  link = linkColl[1];
  ASSERT(link.get<ExampleHit>() == hits[1], "Link to interface 'FROM' not persisted correctly");
  ASSERT(link.get<iextension::EnergyInterface>() == anotherHits[1], "Link to interface 'TO' not persisted correctly");
  ASSERT(link.getWeight() == 3.14f, "Link to interface weight not persisted correctly");
  link = linkColl[2];
  ASSERT(link.get<ExampleHit>() == hits[0], "Link to interface 'FROM' not persisted correctly");
  ASSERT(link.get<iextension::EnergyInterface>() == hits[1], "Link to interface 'TO' not persisted correctly");
}

void checkTreeNodes(const podio::Frame& event) {
  const auto& nodes = event.get<iextension::TreeNodeCollection>("extension_tree_nodes");
  ASSERT(nodes.size() == 2, "extension_tree_nodes should have two elements")

  const auto& hits = event.get<ExampleHitCollection>("hits");
  const auto& anotherHits = event.get<iextension::AnotherHitCollection>("anotherHits");

  ASSERT(!nodes[0].parent().isAvailable(), "The root node should not have a parent")
  ASSERT(nodes[1].parent() == nodes[0], "Relation to an interface of the same type not persisted correctly")

  const auto rootChildren = nodes[0].children();
  ASSERT(rootChildren.size() == 2, "The root node should have two children")
  ASSERT(rootChildren[0] == nodes[1], "Relations to an interface of the same type not persisted correctly")
  ASSERT(rootChildren[1] == anotherHits[0], "Relations to an interface of the same type not persisted correctly")

  const auto children = nodes[1].children();
  ASSERT(children.size() == 1, "The child node should have one child")
  ASSERT(children[0] == hits[0], "Relations to an interface of the same type not persisted correctly")

  const auto& links = event.get<iextension::TestTreeLinkCollection>("extension_tree_links");
  ASSERT(links.size() == 1, "extension_tree_links should have one element")
  ASSERT(links[0].get<ExampleHit>() == hits[0], "Link 'FROM' not persisted correctly")
  ASSERT(links[0].get<iextension::TreeElement>() == nodes[1], "Link 'TO' not persisted correctly")
}

template <typename ReaderT>
int read_frames(const std::string& filename, bool assertBuildVersion = true) {
  auto reader = ReaderT();
  try {
    reader.openFile(filename);
  } catch (const std::runtime_error& e) {
    std::cout << "File could not be opened, aborting." << std::endl;
    return 1;
  }

  if (assertBuildVersion && reader.currentFileVersion() != podio::version::build_version) {
    std::cerr << "The podio build version could not be read back correctly. "
              << "(expected:" << podio::version::build_version << ", actual: " << reader.currentFileVersion() << ")"
              << std::endl;
    return 1;
  }

  const auto datamodelVersion = reader.currentFileVersion("datamodel").value_or(podio::version::Version{});
  if (assertBuildVersion && datamodelVersion != podio::version::build_version) {
    std::cerr << "The (build) version of the datamodel could not be read back correctly. "
              << "(expected: " << podio::version::build_version << ", actual: " << datamodelVersion << ")" << std::endl;
    return 1;
  }

  const auto extensionModelVersion = reader.currentFileVersion("extension_model");
  if (extensionModelVersion) {
    std::cerr << "The (build) version of the extension model was available although it shouldn't be. Its value is "
              << extensionModelVersion.value() << std::endl;
  }

  const auto availableCategories = reader.getAvailableCategories();
  if (availableCategories.size() < 2) {
    std::cerr << "Unexpected number of categories! (expected at least: 2, actual: " << availableCategories.size() << ")"
              << std::endl;
    return 1;
  }
  for (const auto& expected : {"events", "other_events"}) {
    if (std::find(availableCategories.begin(), availableCategories.end(), expected) == availableCategories.end()) {
      std::cerr << "Could not find expected category '" << expected << "' in available categories" << std::endl;
      return 1;
    }
  }

  if (reader.getEntries(podio::Category::Event) != 10) {
    std::cerr << "Could not read back the number of events correctly. (expected: " << 10
              << ", actual: " << reader.getEntries(podio::Category::Event) << ")" << std::endl;
    return 1;
  }

  if (reader.getEntries(podio::Category::Event) != reader.getEntries("other_events")) {
    std::cerr << "Could not read back the number of events correctly. (expected: " << 10
              << ", actual: " << reader.getEntries("other_events") << ")" << std::endl;
    return 1;
  }

  // Read the frames in a different order than when writing them here to make
  // sure that the writing/reading order does not impose any usage requirements
  for (size_t i = 0; i < reader.getEntries(podio::Category::Event); ++i) {
    auto frame = podio::Frame(reader.readNextEntry(podio::Category::Event));
    if (reader.currentFileVersion() > podio::version::Version{0, 16, 2}) {
      if (frame.get("emptySubsetColl") == nullptr) {
        std::cerr << "Could not retrieve an empty subset collection" << std::endl;
        return 1;
      }
      if (frame.get("emptyCollection") == nullptr) {
        std::cerr << "Could not retrieve an empty collection" << std::endl;
        return 1;
      }
    }

    processEvent(frame, i, reader.currentFileVersion());

    auto otherFrame = podio::Frame(reader.readNextEntry("other_events"));
    processEvent(otherFrame, i + 100, reader.currentFileVersion());
    // The other_events category also holds external collections
    if (reader.currentFileVersion() > podio::version::Version{0, 16, 2}) {
      processExtensions(otherFrame, i + 100, reader.currentFileVersion());
    }
    // As well as a test for the vector members subset category
    if (reader.currentFileVersion() >= podio::version::Version{0, 16, 99}) {
      checkVecMemSubsetColl(otherFrame);
    }
    // Interface tests once they are present
    if (reader.currentFileVersion() >= podio::version::Version{0, 99, 99}) {
      checkInterfaceCollection(otherFrame);
    }
    if (reader.currentFileVersion() >= podio::version::Version{1, 2, 0}) {
      checkInterfaceExtension(otherFrame);
    }

    if (assertBuildVersion) {
      checkTreeNodes(otherFrame);
    }
  }

  if (reader.readNextEntry(podio::Category::Event)) {
    std::cerr << "Trying to read more frame data than is present should return a nullptr" << std::endl;
    return 1;
  }

  std::cout << "========================================================\n" << std::endl;
  if (reader.readNextEntry("not_present")) {
    std::cerr << "Trying to read non-existant frame data should return a nullptr" << std::endl;
    return 1;
  }

  // Reading specific (jumping to) entry
  {
    auto frame = podio::Frame(reader.readEntry(podio::Category::Event, 4));
    processEvent(frame, 4, reader.currentFileVersion());
    // Reading the next entry after jump, continues from after the jump
    auto nextFrame = podio::Frame(reader.readNextEntry(podio::Category::Event));
    processEvent(nextFrame, 5, reader.currentFileVersion());

    auto otherFrame = podio::Frame(reader.readEntry("other_events", 4));
    processEvent(otherFrame, 4 + 100, reader.currentFileVersion());
    if (reader.currentFileVersion() > podio::version::Version{0, 16, 2}) {
      processExtensions(otherFrame, 4 + 100, reader.currentFileVersion());
    }

    // Jumping back also works
    auto previousFrame = podio::Frame(reader.readEntry("other_events", 2));
    processEvent(previousFrame, 2 + 100, reader.currentFileVersion());
    if (reader.currentFileVersion() > podio::version::Version{0, 16, 2}) {
      processExtensions(previousFrame, 2 + 100, reader.currentFileVersion());
    }

    // Trying to read a Frame that is not present returns a nullptr
    if (reader.readEntry(podio::Category::Event, 10)) {
      std::cerr << "Trying to read a specific entry that does not exist should return a nullptr" << std::endl;
      return 1;
    }
  }

  return 0;
}

template <typename ReaderT>
int test_read_frame_limited(ReaderT& reader) {
  const std::vector<std::string> collsToRead = {"mcparticles", "clusters"};

  auto event = [&]() {
    if constexpr (std::is_same_v<ReaderT, podio::Reader>) {
      return podio::Frame(reader.readFrame("events", 1, collsToRead));
    } else {
      return podio::Frame(reader.readEntry("events", 1, collsToRead));
    }
  }();

  const auto& availColls = event.getAvailableCollections();

  const bool validColls =
      std::set(availColls.begin(), availColls.end()) != std::set(collsToRead.begin(), collsToRead.end());

  if (validColls) {
    std::cerr << "The available collections are not as expected" << std::endl;
    std::cerr << "expected: ";
    for (const auto& c : std::set(collsToRead.begin(), collsToRead.end())) {
      std::cerr << c << " ";
    }
    std::cerr << "\nactual: ";
    for (const auto& c : std::set(availColls.begin(), availColls.end())) {
      std::cerr << c << " ";
    }
    std::cerr << std::endl;

    return 1;
  }

  if (!event.get("mcparticles")) {
    std::cerr << "Collection 'mcparticles' should be available" << std::endl;
    return 1;
  }

  if (event.get("hits")) {
    std::cerr << "Collection 'hits' is available, but should not be" << std::endl;
    return 1;
  }

  const auto& clusters = event.template get<ExampleClusterCollection>("clusters");
  const auto clu0 = clusters[0];
  const auto hits = clu0.Hits();
  if (hits.size() != 1 || hits[0].isAvailable()) {
    std::cerr << "Hit in clusters are available but shouldn't be" << std::endl;
    return 1;
  }

  const auto& newHits = [&]() -> auto const& {
    auto mutHits = ExampleHitCollection();
    mutHits.create();
    return event.put(std::move(mutHits), "hits");
  }();

  if (newHits.size() != 1) {
    std::cerr << "Adding new collection with same name as available from data (but not read) doesn't work" << std::endl;
    return 1;
  }

  // Check that we get the expected exception if trying to read a non-existant
  // collection
  try {
    if constexpr (std::is_same_v<ReaderT, podio::Reader>) {
      reader.readFrame("events", 1, {"no-collection-with-this-name", "orThisOne"});
    } else {
      reader.readEntry("events", 1, {"no-collection-with-this-name", "orThisOne"});
    }
    // if we haven't gotten an exception before we fail
    std::cerr << "Attempting to read non-existant collections should result in an exception" << std::endl;
    return 1;
  } catch (std::invalid_argument& ex) {
    if (ex.what() != std::string("no-collection-with-this-name is not available from Frame")) {
      std::cerr << "Exception message for attempting to limit to non-existant collections not as expected: "
                << ex.what() << std::endl;
      return 1;
    }
  } catch (...) {
    std::cerr << "Attempting to read a non-existant collection didn't yield the correct exception" << std::endl;
    return 1;
  }

  return 0;
}

/// Check that reading only a subset of collections works as expected
template <typename ReaderT>
int test_read_frame_limited(const std::string& inputFile) {
  auto reader = ReaderT();
  reader.openFile(inputFile);

  return test_read_frame_limited(reader);
}

/// Check that reading changing subsets of collections across successive reads works as expected
template <typename ReaderT>
int test_read_changing_collection_subsets(ReaderT& reader) {
  // Partial read: requested collection present, unrequested absent
  auto frameA = podio::Frame(reader.readEntry("events", 0, {"mcparticles"}));
  if (frameA.get("mcparticles") == nullptr) {
    std::cerr << "Failed to read entry with subset collection" << std::endl;
    return 1;
  }
  if (frameA.get("clusters") != nullptr) {
    std::cerr << "Expected unrequested collection to be absent in payload" << std::endl;
    return 1;
  }

  // Expanding collections across successive reads
  auto frameAB = podio::Frame(reader.readEntry("events", 1, {"mcparticles", "clusters"}));
  if (frameAB.get("mcparticles") == nullptr || frameAB.get("clusters") == nullptr) {
    std::cerr << "Failed to read entry with expanded collection set" << std::endl;
    return 1;
  }

  // Reading all collections after subset read
  auto frameAll = podio::Frame(reader.readEntry("events", 2, {}));
  if (frameAll.get("mcparticles") == nullptr || frameAll.get("clusters") == nullptr) {
    std::cerr << "Failed to read full entry after subset read" << std::endl;
    return 1;
  }

  return 0;
}

template <typename ReaderT>
int test_read_changing_collection_subsets(const std::string& inputFile) {
  auto reader = ReaderT();
  reader.openFile(inputFile);

  return test_read_changing_collection_subsets(reader);
}

#endif // PODIO_TESTS_READ_FRAME_H
