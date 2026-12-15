#include "argparseUtils.h"
#include "tabulate.h"

#include "podio/CollectionBase.h"
#include "podio/CollectionBuffers.h"
#include "podio/DatamodelRegistry.h"
#include "podio/Frame.h"
#include "podio/GenericParameters.h"
#include "podio/Reader.h"
#include "podio/podioVersion.h"
#include "podio/utilities/MiscHelpers.h"
#include "podio/utilities/ReaderUtils.h"

#include <fmt/core.h>
#include <fmt/format.h>
#include <fmt/ostream.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <iterator>
#include <map>
#include <numeric>
#include <optional>
#include <ranges>
#include <string>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

template <>
struct fmt::formatter<podio::version::Version> : ostream_formatter {};

namespace {

struct ParsedArgs {
  std::string inputFile{};
  std::string category{"events"};
  std::vector<size_t> events{0};
  std::string dumpEDM{};
  bool detailed{false};
  bool sizeStats{false};
};

constexpr auto usageMsg = R"(usage: podio-dump [-h] [-c CATEGORY] [-e ENTRIES] [-d] [--version] inputfile)";

constexpr auto helpMsg = R"(
Dump contents of a podio file to stdout

positional arguments:
  inputfile             Name of the file to dump content from

options:
  -h, --help            Show this help message and exit
  -c CATEGORY, --category CATEGORY
                        Which Frame category to dump
  -e ENTRIES, --entries ENTRIES
                        Which entries to print. A single number, comma-separated list of numbers or "first:last" for an inclusive range of entries. Defaults to the first entry. Use -1 to print all available entries.
  -d, --detailed        Dump the full contents, not just the collection info
  -s, --size-stats      Show size statistics per collection for the whole file (if available for the file format)
  --dump-edm DUMP_EDM   Dump the specified EDM definition from the file in yaml format
  --version             Show the program's version number and exit
)";

void printUsageAndExit() {
  fmt::println(stderr, "{}", usageMsg);
  std::exit(1);
}

auto getArgumentValueOrExit(const std::vector<std::string>& argv, std::vector<std::string>::const_iterator it) {
  const int argc = argv.size();
  const auto index = std::distance(argv.begin(), it);
  if (index > argc - 2) {
    printUsageAndExit();
  }
  return argv[index + 1];
}

std::vector<size_t> parseEventRange(const std::string_view evtRange) {
  auto parseError = [evtRange]() {
    fmt::println(stderr, "error: argument -e/--entries: '{}' cannot be parsed into a list of entries", evtRange);
    std::exit(1);
  };

  // We handle this later and for now just emplace a tombstone value that is
  // easy to recognize
  if (evtRange == "-1") {
    return {static_cast<size_t>(-1)};
  }

  // Split by ',' to see if we have to handle multiple events
  auto splitRange = podio::utils::splitString(evtRange, ',');

  if (std::ranges::distance(splitRange) == 1) {
    // Only one entry, check if it's a range (start:end)
    auto colonSplitRange = podio::utils::splitString(evtRange, ':');

    const auto it = std::ranges::begin(colonSplitRange);
    const auto nextIt = std::ranges::next(it);

    if (std::ranges::distance(colonSplitRange) == 1) {
      return std::vector<size_t>{parseSizeOrExit(*it)};
    } else if (std::ranges::distance(colonSplitRange) == 2 && !(*nextIt).empty()) {
      size_t start = parseSizeOrExit(*it);
      size_t stop = parseSizeOrExit(*nextIt);
      if (stop < start) {
        parseError();
      }
      std::vector<size_t> events(stop - start + 1);
      std::iota(events.begin(), events.end(), start);
      return events;
    } else {
      parseError();
    }
  } else {
    std::vector<size_t> events;
    events.reserve(std::ranges::distance(splitRange));
    std::ranges::transform(splitRange, std::back_inserter(events), parseSizeOrExit);
    return events;
  }

  parseError();
  return {};
}

std::vector<size_t> fullEntryList(const ParsedArgs& args, const podio::Reader& reader) {
  if (args.events.size() == 1 && args.events[0] == static_cast<std::size_t>(-1)) {
    const auto nEntries = reader.getEntries(args.category);
    std::vector<size_t> allEntries(nEntries);
    std::iota(allEntries.begin(), allEntries.end(), 0);
    return allEntries;
  }
  return args.events;
}

ParsedArgs parseArgs(std::vector<std::string> argv) {
  // find help or version
  if (const auto it = findFlags(argv, "-h", "--help", "--version"); it != argv.end()) {
    if (*it == "--version") {
      fmt::println("podio {}", podio::version::build_version);
    } else {
      fmt::print("{}\n{}", usageMsg, helpMsg);
    }
    std::exit(0);
  }

  ParsedArgs args;
  // detailed flag
  if (const auto it = findFlags(argv, "-d", "--detailed"); it != argv.end()) {
    args.detailed = true;
    argv.erase(it);
  }
  // category
  if (const auto it = findFlags(argv, "-c", "--category"); it != argv.end()) {
    args.category = getArgumentValueOrExit(argv, it);
    argv.erase(it, it + 2);
  }
  // event range
  if (const auto it = findFlags(argv, "-e", "--entries"); it != argv.end() && it + 1 != argv.end()) {
    args.events = parseEventRange(*(it + 1));
    argv.erase(it, it + 2);
  }
  // dump-edm
  if (const auto it = findFlags(argv, "--dump-edm"); it != argv.end()) {
    args.dumpEDM = getArgumentValueOrExit(argv, it);
    argv.erase(it, it + 2);
  }
  if (const auto it = findFlags(argv, "-s", "--size-stats"); it != argv.end()) {
    args.sizeStats = true;
    argv.erase(it);
  }

  if (argv.size() != 1) {
    printUsageAndExit();
  }
  args.inputFile = argv[0];

  return args;
}

template <typename T>
consteval const std::string_view getTypeString() {
  using namespace std::string_view_literals;
  if constexpr (std::is_same_v<T, int>) {
    return "int"sv;
  } else if constexpr (std::is_same_v<T, float>) {
    return "float"sv;
  } else if constexpr (std::is_same_v<T, double>) {
    return "double"sv;
  } else if constexpr (std::is_same_v<T, std::string>) {
    return "std::string"sv;
  }

  return "unknown"sv;
}

template <typename T>
void getParameterOverview(const podio::Frame& frame,
                          std::vector<std::tuple<std::string, std::string_view, size_t>>& rows) {
  constexpr auto typeString = getTypeString<T>();
  for (const auto& parKey : podio::utils::sortAlphabeticaly(frame.getParameterKeys<T>())) {
    rows.emplace_back(parKey, typeString, frame.getParameter<std::vector<T>>(parKey)->size());
  }
}

/// Print the relations that point to collections that are not stored in the
/// Frame, since these cannot be resolved
void printUnresolvedRelations(const std::vector<std::string>& collNames,
                              const std::vector<const podio::CollectionBase*>& colls) {
  std::vector<uint32_t> frameIDs;
  frameIDs.reserve(colls.size());
  for (const auto* coll : colls) {
    frameIDs.push_back(coll->getID());
  }
  std::ranges::sort(frameIDs);

  // (collection index, relation index, target collection ID) -> number of references
  std::map<std::tuple<size_t, size_t, uint32_t>, size_t> unresolved;
  for (size_t iColl = 0; iColl < colls.size(); ++iColl) {
    // Only reading the stored references, the collection is not modified
    const auto buffers = const_cast<podio::CollectionBase*>(colls[iColl])->getBuffers();
    if (!buffers.references) {
      continue;
    }
    for (size_t iRel = 0; iRel < buffers.references->size(); ++iRel) {
      // Consecutive references usually point to the same collection, so only
      // look up the target collection when it changes
      std::optional<uint32_t> lastID;
      size_t* lastCount = nullptr;
      for (const auto& id : *(*buffers.references)[iRel]) {
        // Negative indices are used for unset relations
        if (id.index < 0) {
          continue;
        }
        if (id.collectionID != lastID) {
          lastID = id.collectionID;
          lastCount = std::ranges::binary_search(frameIDs, id.collectionID)
              ? nullptr
              : &unresolved[{iColl, iRel, id.collectionID}];
        }
        if (lastCount) {
          ++*lastCount;
        }
      }
    }
  }

  if (unresolved.empty()) {
    return;
  }

  std::vector<std::tuple<std::string, std::string, std::string, size_t>> rows;
  rows.reserve(unresolved.size());
  for (const auto& [key, count] : unresolved) {
    const auto& [iColl, iRel, targetID] = key;
    const auto* coll = colls[iColl];
    std::string collName = collNames[iColl];
    std::string relName = "-";
    if (coll->isSubsetCollection()) {
      collName += " (s)";
    } else {
      const auto& relNames = podio::DatamodelRegistry::instance().getRelationNames(coll->getValueTypeName()).relations;
      relName = iRel < relNames.size() ? std::string(relNames[iRel]) : std::to_string(iRel);
    }
    rows.emplace_back(std::move(collName), std::move(relName), fmt::format("{:0>8x}", targetID), count);
  }
  fmt::println("\nRelations to collections not stored in this Frame:");
  printTable(rows, {"Collection", "Relation", "Target ID", "References"});
}

void printFrameOverview(const podio::Frame& frame, const std::optional<std::map<std::string, SizeStats>>& stats = {}) {
  fmt::println("Collections:");
  const auto collNames = podio::utils::sortAlphabeticaly(frame.getAvailableCollections());

  std::vector<std::tuple<std::string, std::string_view, size_t, std::string, std::string>> rows;
  rows.reserve(collNames.size());
  std::vector<const podio::CollectionBase*> colls;
  colls.reserve(collNames.size());

  for (const auto& name : collNames) {
    const auto coll = frame.get(name);
    colls.push_back(coll);
    auto nameWithCollInfo = fmt::format("{}{}", name, coll->isSubsetCollection() ? " (s)" : "");
    std::string statsStr;
    if (stats) {
      const auto& statPair = stats->at(name);
      statsStr = fmt::format("{} ({:.2f})", statPair.numBytes, statPair.compressionFactor);
    }
    rows.emplace_back(std::move(nameWithCollInfo), coll->getValueTypeName(), coll->size(),
                      fmt::format("{:0>8x}", coll->getID()), statsStr);
  }
  printTable(
      rows,
      {"Name (s = subset collection)", "ValueType", "Size", "ID", stats ? "Bytes on disk (compression factor)" : ""});
  printUnresolvedRelations(collNames, colls);

  fmt::println("\nParameters:");
  std::vector<std::tuple<std::string, std::string_view, size_t>> paramRows{};
  getParameterOverview<int>(frame, paramRows);
  getParameterOverview<float>(frame, paramRows);
  getParameterOverview<double>(frame, paramRows);
  getParameterOverview<std::string>(frame, paramRows);

  printTable(paramRows, {"Name", "Type", "Elements"});
}

void printFrameDetailed(const podio::Frame& frame) {
  fmt::println("Collections:");
  const auto collNames = frame.getAvailableCollections();
  for (const auto& name : podio::utils::sortAlphabeticaly(collNames)) {
    const auto coll = frame.get(name);
    fmt::println("{}{}", name, coll->isSubsetCollection() ? " (s)" : "");
    coll->print();
    fmt::println("");
  }

  fmt::println("\nParameters:");
  frame.getParameters().print();
  fmt::println("");
}

void printGeneralInfo(const podio::Reader& reader, const std::string& filename) {
  fmt::println("input file: {}", filename);
  fmt::println("            (written with podio version: {})", reader.currentFileVersion());
  fmt::println("\ndatamodel model definitions stored in this file:");
  for (const auto& modelName : reader.getAvailableDatamodels()) {
    const auto modelVersion = reader.currentFileVersion(modelName);
    if (modelVersion) {
      fmt::println(" - {} ({})", modelName, modelVersion.value());
    } else {
      fmt::println(" - {}", modelName);
    }
  }

  std::vector<std::tuple<std::string, size_t>> rows{};
  const auto availCats = reader.getAvailableCategories();
  for (const auto& cat :
       podio::utils::sortAlphabeticaly(std::vector<std::string>(availCats.begin(), availCats.end()))) {
    rows.emplace_back(cat, reader.getEntries(cat));
  }
  fmt::println("\nFrame categories in this file:");
  printTable(rows, {"Name", "Entries"});
}

int dumpEDMDefinition(const podio::Reader& reader, const std::string& modelName) {
  const auto availModels = reader.getAvailableDatamodels();
  if (const auto it = std::ranges::find(availModels, modelName); it == availModels.end()) {
    fmt::println(stderr, "ERROR: cannot dump model '{}' (not present in file)", modelName);
    return 1;
  }
  fmt::println("{}", reader.getDatamodelDefinition(modelName));
  return 0;
}

void printFrame(const podio::Frame& frame, const std::string& category, size_t iEntry, bool detailed,
                const std::optional<std::map<std::string, SizeStats>>& stats = {}) {
  fmt::println("{:#^82}", fmt::format(" {}: {} ", category, iEntry));
  if (detailed) {
    printFrameDetailed(frame);
  } else {
    printFrameOverview(frame, stats);
  }
}

} // namespace

int main(int argc, char* argv[]) {
  try {
    // We strip the executable name off directly for parsing
    const auto args = parseArgs({argv + 1, argv + argc});

    auto reader = podio::makeReader(args.inputFile);
    if (!args.dumpEDM.empty()) {
      return dumpEDMDefinition(reader, args.dumpEDM);
    }

    printGeneralInfo(reader, args.inputFile);

    auto stats = std::optional<std::map<std::string, SizeStats>>{};
    if (args.sizeStats) {
      stats = reader.getSizeStats(args.category);
    }

    for (const auto event : fullEntryList(args, reader)) {
      const auto& frame = reader.readFrame(args.category, event);
      printFrame(frame, args.category, event, args.detailed, stats);
    }

    return 0;
  } catch (const std::exception& err) {
    fmt::println(stderr, "ERROR: {}", err.what());
    return 1;
  }
}
