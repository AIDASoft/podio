// Unit tests for the Arrow type registry and the Arrow based reader and writer.
// Only compiled when podio is built with Arrow support.

#include "io_test_helpers.h"

#include "datamodel/CompWithInit.h"
#include "datamodel/EnergyInNamespaceCollection.h"
#include "datamodel/EventInfoCollection.h"
#include "datamodel/ExampleCluster.h"
#include "datamodel/ExampleClusterData.h"
#include "datamodel/ExampleForCyclicDependency1.h"
#include "datamodel/ExampleForCyclicDependency1Collection.h"
#include "datamodel/ExampleForCyclicDependency2.h"
#include "datamodel/ExampleForCyclicDependency2Collection.h"
#include "datamodel/ExampleHit.h"
#include "datamodel/ExampleHitData.h"
#include "datamodel/ExampleWithArrayCollection.h"
#include "datamodel/ExampleWithArrayComponentCollection.h"
#include "datamodel/ExampleWithFixedWidthIntegersCollection.h"
#include "datamodel/ExampleWithNamespaceCollection.h"
#include "datamodel/ExampleWithOneRelation.h"
#include "datamodel/ExampleWithOneRelationData.h"
#include "datamodel/ExampleWithUserInitCollection.h"
#include "datamodel/ExampleWithVectorMember.h"
#include "datamodel/NamespaceStruct.h"
#include "datamodel/NotSoSimpleStruct.h"
#include "datamodel/SimpleStruct.h"

#include "podio/CollectionBuffers.h"
#include "podio/FrameCategories.h"
#include "podio/LinkCollection.h"
#include "podio/ObjectID.h"
#include "podio/RelationRange.h"
#include "podio/utilities/ArrowTypeRegistry.h"
#if PODIO_ENABLE_PARQUET
  #include "podio/ArrowReader.h"
  #include "podio/ArrowWriter.h"
#endif

#include <arrow/api.h>

#include <catch2/catch_message.hpp>
#include <catch2/catch_test_macros.hpp>
#include <catch2/catch_tostring.hpp>
#include <catch2/matchers/catch_matchers.hpp>

#include <memory>
#include <string>

namespace {

// Helper lambda to extract the struct type from a registered List type
std::shared_ptr<arrow::StructType> getArrowStructType(const std::shared_ptr<arrow::DataType>& type) {
  if (!type || type->id() != arrow::Type::LIST) {
    return nullptr;
  }
  auto listType = std::static_pointer_cast<arrow::ListType>(type);
  return std::static_pointer_cast<arrow::StructType>(listType->value_type());
}

} // namespace

TEST_CASE("ArrowTypeRegistry - Comprehensive Verification", "[arrow]") {
  auto const& reg = podio::ArrowTypeRegistry::instance();

  SECTION("Verify that all expected datamodel types are registered") {
    // Check using exact valueTypeNames from generated collections
    REQUIRE(reg.getType(std::string(EventInfoCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleHitCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleClusterCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleForCyclicDependency1Collection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleForCyclicDependency2Collection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleWithOneRelationCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleWithUserInitCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ExampleWithVectorMemberCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(ex42::ExampleWithNamespaceCollection::valueTypeName)) != nullptr);
    REQUIRE(reg.getType(std::string(nsp::EnergyInNamespaceCollection::valueTypeName)) != nullptr);

    // Check raw string names of other datatypes
    const std::vector<std::string> expectedTypes = {"ExampleMC",
                                                    "ExampleReferencingType",
                                                    "ExampleWithArrayComponent",
                                                    "ExampleWithComponent",
                                                    "ex42::ExampleWithARelation",
                                                    "ExampleWithDifferentNamespaceRelations",
                                                    "ExampleWithArray",
                                                    "ExampleWithFixedWidthIntegers",
                                                    "ExampleWithSingleSelfRelation",
                                                    "ExampleWithInterfaceRelation",
                                                    "ExampleWithExternalExtraCode"};

    for (const auto& typeName : expectedTypes) {
      INFO("Checking registration of type: " << typeName);
      REQUIRE(reg.getType(typeName) != nullptr);
    }
  }

  SECTION("Verify primitive types mapping") {
    auto structType = getArrowStructType(reg.getType(std::string(EventInfoCollection::valueTypeName)));
    REQUIRE(structType != nullptr);
    auto numberField = structType->GetFieldByName("Number");
    REQUIRE(numberField != nullptr);
    REQUIRE(numberField->type()->id() == arrow::Type::INT32);
  }

  SECTION("Verify multi-field hit type mapping") {
    auto structType = getArrowStructType(reg.getType(std::string(ExampleHitCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    const std::vector<std::pair<std::string, arrow::Type::type>> expectedFields = {{"cellID", arrow::Type::UINT64},
                                                                                   {"x", arrow::Type::DOUBLE},
                                                                                   {"y", arrow::Type::DOUBLE},
                                                                                   {"z", arrow::Type::DOUBLE},
                                                                                   {"energy", arrow::Type::DOUBLE}};

    for (const auto& [fieldName, typeId] : expectedFields) {
      auto field = structType->GetFieldByName(fieldName);
      REQUIRE(field != nullptr);
      REQUIRE(field->type()->id() == typeId);
    }
  }

  SECTION("Verify vector members mapping (List of primitives)") {
    auto structType = getArrowStructType(reg.getType(std::string(ExampleWithVectorMemberCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    auto countField = structType->GetFieldByName("count");
    REQUIRE(countField != nullptr);
    REQUIRE(countField->type()->id() == arrow::Type::LIST);

    auto listType = std::static_pointer_cast<arrow::ListType>(countField->type());
    REQUIRE(listType->value_type()->id() == arrow::Type::INT32);
  }

  SECTION("Verify one-to-one relations mapping (Object Reference struct)") {
    auto structType = getArrowStructType(reg.getType(std::string(ExampleWithOneRelationCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    auto clusterField = structType->GetFieldByName("cluster");
    REQUIRE(clusterField != nullptr);
    REQUIRE(clusterField->type()->id() == arrow::Type::STRUCT);

    auto clusterStruct = std::static_pointer_cast<arrow::StructType>(clusterField->type());
    auto colIDField = clusterStruct->GetFieldByName("collectionID");
    auto indexField = clusterStruct->GetFieldByName("index");
    REQUIRE(colIDField != nullptr);
    REQUIRE(colIDField->type()->id() == arrow::Type::UINT32);
    REQUIRE(indexField != nullptr);
    REQUIRE(indexField->type()->id() == arrow::Type::INT32);
  }

  SECTION("Verify one-to-many relations mapping (List of Object References)") {
    auto structType = getArrowStructType(reg.getType(std::string(ExampleClusterCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    auto hitsField = structType->GetFieldByName("Hits");
    REQUIRE(hitsField != nullptr);
    REQUIRE(hitsField->type()->id() == arrow::Type::LIST);

    auto listType = std::static_pointer_cast<arrow::ListType>(hitsField->type());
    REQUIRE(listType->value_type()->id() == arrow::Type::STRUCT);

    auto refStruct = std::static_pointer_cast<arrow::StructType>(listType->value_type());
    REQUIRE(refStruct->GetFieldByName("collectionID") != nullptr);
    REQUIRE(refStruct->GetFieldByName("index") != nullptr);
  }

  SECTION("Verify nested component structures & fixed-size arrays mapping") {
    auto structType = getArrowStructType(reg.getType(std::string(ExampleWithArrayComponentCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    auto sField = structType->GetFieldByName("s");
    REQUIRE(sField != nullptr);
    REQUIRE(sField->type()->id() == arrow::Type::STRUCT);

    auto componentStruct = std::static_pointer_cast<arrow::StructType>(sField->type());

    // Check primitive fields in component SimpleStruct
    REQUIRE(componentStruct->GetFieldByName("x")->type()->id() == arrow::Type::INT32);
    REQUIRE(componentStruct->GetFieldByName("y")->type()->id() == arrow::Type::INT32);
    REQUIRE(componentStruct->GetFieldByName("z")->type()->id() == arrow::Type::INT32);

    // Check fixed size list in component SimpleStruct (int p[4])
    auto pField = componentStruct->GetFieldByName("p");
    REQUIRE(pField != nullptr);
    REQUIRE(pField->type()->id() == arrow::Type::FIXED_SIZE_LIST);
    auto pListType = std::static_pointer_cast<arrow::FixedSizeListType>(pField->type());
    REQUIRE(pListType->list_size() == 4);
    REQUIRE(pListType->value_type()->id() == arrow::Type::INT32);
  }

  SECTION("Verify fixed-width integer types and custom struct layouts") {
    auto structType =
        getArrowStructType(reg.getType(std::string(ExampleWithFixedWidthIntegersCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    // Direct members
    REQUIRE(structType->GetFieldByName("fixedI16")->type()->id() == arrow::Type::INT16);
    REQUIRE(structType->GetFieldByName("fixedU64")->type()->id() == arrow::Type::UINT64);
    REQUIRE(structType->GetFieldByName("fixedU32")->type()->id() == arrow::Type::UINT32);

    // Struct member containing fixed-width types
    auto structField = structType->GetFieldByName("fixedWidthStruct");
    REQUIRE(structField != nullptr);
    REQUIRE(structField->type()->id() == arrow::Type::STRUCT);
    auto subStruct = std::static_pointer_cast<arrow::StructType>(structField->type());
    REQUIRE(subStruct->GetFieldByName("fixedUnsigned16")->type()->id() == arrow::Type::UINT16);
    REQUIRE(subStruct->GetFieldByName("fixedInteger64")->type()->id() == arrow::Type::INT64);
    REQUIRE(subStruct->GetFieldByName("fixedInteger32")->type()->id() == arrow::Type::INT32);

    // Fixed-width integer array (int16_t fixedWidthArray[2])
    auto arrayField = structType->GetFieldByName("fixedWidthArray");
    REQUIRE(arrayField != nullptr);
    REQUIRE(arrayField->type()->id() == arrow::Type::FIXED_SIZE_LIST);
    auto fslType = std::static_pointer_cast<arrow::FixedSizeListType>(arrayField->type());
    REQUIRE(fslType->list_size() == 2);
    REQUIRE(fslType->value_type()->id() == arrow::Type::INT16);
  }

  SECTION("Verify fixed-size array of struct components") {
    auto structType = getArrowStructType(reg.getType(std::string(ExampleWithArrayCollection::valueTypeName)));
    REQUIRE(structType != nullptr);

    // structArray field (array of structs: NamespaceStruct structArray[4])
    auto structArrayField = structType->GetFieldByName("structArray");
    REQUIRE(structArrayField != nullptr);
    REQUIRE(structArrayField->type()->id() == arrow::Type::FIXED_SIZE_LIST);

    auto fslType = std::static_pointer_cast<arrow::FixedSizeListType>(structArrayField->type());
    REQUIRE(fslType->list_size() == 4);
    REQUIRE(fslType->value_type()->id() == arrow::Type::STRUCT);

    auto subStruct = std::static_pointer_cast<arrow::StructType>(fslType->value_type());
    REQUIRE(subStruct->GetFieldByName("x")->type()->id() == arrow::Type::INT32);
    REQUIRE(subStruct->GetFieldByName("y")->type()->id() == arrow::Type::INT32);
  }
}

#if PODIO_ENABLE_PARQUET
TEST_CASE("Readers can only open files once with Arrow", "[basics][arrow]") {
  runOpenOnlyOnceCheck<podio::ArrowReader, podio::ArrowWriter>("unittests_open_only_once.podio_parquet");
}
#endif
