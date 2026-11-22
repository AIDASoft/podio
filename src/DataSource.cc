#include "podio/DataSource.h"
#include "podio/CollectionBase.h"
#include "podio/CollectionBuffers.h"
#include "podio/Frame.h"
#include "podio/ObjectID.h"
#include "podio/Reader.h"
#include "podio/utilities/Glob.h"

// podio
#include <podio/FrameCategories.h>

// STL
#include <algorithm>
#include <cstddef>
#include <iterator>
#include <memory>
#include <stdexcept>

namespace podio {
DataSource::DataSource(const std::string& filePath, int nEvents, const std::vector<std::string>& collNames) :
    DataSource(utils::expand_glob(filePath), nEvents, collNames) {
}

DataSource::DataSource(const std::vector<std::string>& filePathList, int nEvents,
                       const std::vector<std::string>& collNames) :
    m_nSlots{1}, m_filePathList{filePathList} {
  SetupInput(nEvents, collNames);
}

void DataSource::SetupInput(int nEvents, const std::vector<std::string>& collsToRead) {
  if (m_filePathList.empty()) {
    throw std::runtime_error("podio::DataSource: No input files provided!");
  }

  // Check if the provided file(s) exists and contain required metadata is done
  // by podio::Reader

  // Create probing frame
  podio::Frame frame;
  unsigned int nEventsInFiles = 0;
  auto podioReader = podio::makeReader(m_filePathList);
  nEventsInFiles = podioReader.getEntries(podio::Category::Event);
  frame = podioReader.readFrame(podio::Category::Event, 0, collsToRead);

  // Determine over how many events to run
  if (nEventsInFiles == 0) {
    throw std::runtime_error("podio::DataSource: No events found!");
  }

  if (nEvents < 0) {
    m_nEvents = nEventsInFiles;
  } else if (nEvents == 0) {
    throw std::runtime_error("podio::DataSource: Requested to run over zero events!");
  } else {
    m_nEvents = nEvents;
  }
  if (nEventsInFiles < m_nEvents) {
    m_nEvents = nEventsInFiles;
  }

  // Get collections stored in the files
  std::vector<std::string> collNames = frame.getAvailableCollections();
  std::vector<const podio::CollectionBase*> colls;
  for (auto&& collName : collNames) {
    const podio::CollectionBase* coll = frame.get(collName);
    if (coll) {
      m_columnNames.emplace_back(std::move(collName));
      m_columnTypes.emplace_back(coll->getTypeName());
      colls.push_back(coll);
    }
  }

  // Find the collections that the relations of each collection point to, so
  // that they can be read as well to resolve the relations. The I/O buffers of
  // a collection that has been read still contain the ObjectIDs of its relations
  for (const auto* coll : colls) {
    // getBuffers is not const, but the buffers are only read here
    const auto buffers = const_cast<podio::CollectionBase*>(coll)->getBuffers();
    std::vector<unsigned int> deps;
    if (!buffers.references || buffers.references->empty()) {
      // No relations, so nothing else is needed to read this collection
      m_dependencies.emplace_back(std::move(deps));
      continue;
    }
    if (coll->empty()) {
      // Nothing to look at, so the relations can not be determined
      m_dependencies.emplace_back(std::nullopt);
      continue;
    }
    for (const auto& refs : *buffers.references) {
      for (const auto& id : *refs) {
        if (id.index == podio::ObjectID::invalid) {
          continue;
        }
        const auto name = frame.getName(id.collectionID);
        const auto it = name ? std::ranges::find(m_columnNames, *name) : m_columnNames.end();
        if (it == m_columnNames.end()) {
          // The relation points to a collection that is not available
          continue;
        }
        const auto index = static_cast<unsigned int>(std::distance(m_columnNames.begin(), it));
        if (std::ranges::find(deps, index) == deps.end()) {
          deps.push_back(index);
        }
      }
    }
    m_dependencies.emplace_back(std::move(deps));
  }
}

void DataSource::SetNSlots(unsigned int nSlots) {
  m_nSlots = nSlots;

  if (m_nSlots > m_nEvents) {
    throw std::runtime_error("podio::DataSource: Number of events too small!");
  }

  int eventsPerSlot = m_nEvents / m_nSlots;
  m_rangesAll.clear();
  for (size_t i = 0; i < (m_nSlots - 1); ++i) {
    m_rangesAll.emplace_back(eventsPerSlot * i, eventsPerSlot * (i + 1));
  }
  m_rangesAll.emplace_back(eventsPerSlot * (m_nSlots - 1), m_nEvents);

  // Initialize set of addresses needed
  m_Collections.resize(m_columnNames.size(), std::vector<const podio::CollectionBase*>(m_nSlots, nullptr));

  // Initialize podio readers
  for (size_t i = 0; i < m_nSlots; ++i) {
    m_podioReaders.emplace_back(std::make_unique<podio::Reader>(podio::makeReader(m_filePathList)));
  }

  for (size_t i = 0; i < m_nSlots; ++i) {
    m_frames.emplace_back(std::make_unique<podio::Frame>());
  }
}

void DataSource::Initialize() {
  m_rangesAvailable = m_rangesAll;
  // Read the requested columns and, recursively, the collections that their
  // relations point to
  std::vector<bool> toRead(m_columnNames.size(), false);
  std::vector<unsigned int> todo(m_activeCollections.begin(), m_activeCollections.end());
  while (!todo.empty()) {
    const auto index = todo.back();
    todo.pop_back();
    if (toRead[index]) {
      continue;
    }
    toRead[index] = true;
    if (!m_dependencies[index]) {
      // The relations could not be determined, read everything to be safe
      toRead.assign(m_columnNames.size(), true);
      break;
    }
    todo.insert(todo.end(), m_dependencies[index]->begin(), m_dependencies[index]->end());
  }

  m_collectionsToRead.clear();
  for (size_t i = 0; i < m_columnNames.size(); ++i) {
    if (toRead[i]) {
      m_collectionsToRead.push_back(m_columnNames[i]);
    }
  }
}

std::vector<std::pair<ULong64_t, ULong64_t>> DataSource::GetEntryRanges() {
  std::vector<std::pair<ULong64_t, ULong64_t>> rangesToBeProcessed;
  for (auto& range : m_rangesAvailable) {
    rangesToBeProcessed.emplace_back(range.first, range.second);
    if (rangesToBeProcessed.size() >= m_nSlots) {
      break;
    }
  }

  if (m_rangesAvailable.size() > m_nSlots) {
    m_rangesAvailable.erase(m_rangesAvailable.begin(), m_rangesAvailable.begin() + m_nSlots);
  } else {
    m_rangesAvailable.erase(m_rangesAvailable.begin(), m_rangesAvailable.end());
  }

  return rangesToBeProcessed;
}

void DataSource::InitSlot(unsigned int, ULong64_t) {
}

bool DataSource::SetEntry(unsigned int slot, ULong64_t entry) {
  if (m_collectionsToRead.empty()) {
    // No columns are used, there is nothing to read
    return true;
  }
  m_frames[slot] = std::make_unique<podio::Frame>(
      m_podioReaders[slot]->readFrame(podio::Category::Event, entry, m_collectionsToRead));

  for (auto& collectionIndex : m_activeCollections) {
    m_Collections[collectionIndex][slot] = m_frames[slot]->get(m_columnNames.at(collectionIndex));
  }

  return true;
}

void DataSource::FinalizeSlot(unsigned int) {
}

void DataSource::Finalize() {
}

std::vector<void*> DataSource::GetColumnReadersImpl(std::string_view columnName, const std::type_info&) {
  auto itr = std::find(m_columnNames.begin(), m_columnNames.end(), columnName);
  if (itr == m_columnNames.end()) {
    std::string errMsg = "podio::DataSource: Can't find requested column \"";
    errMsg += columnName;
    errMsg += "\"!";
    throw std::runtime_error(errMsg);
  }
  auto columnIndex = std::distance(m_columnNames.begin(), itr);
  if (std::ranges::find(m_activeCollections, static_cast<unsigned int>(columnIndex)) == m_activeCollections.end()) {
    m_activeCollections.emplace_back(columnIndex);
  }

  std::vector<void*> columnReaders(m_nSlots);
  std::ranges::transform(m_Collections[columnIndex], columnReaders.begin(),
                         [](auto& slotCollection) { return static_cast<void*>(&slotCollection); });

  return columnReaders;
}

const std::vector<std::string>& DataSource::GetColumnNames() const {
  return m_columnNames;
}

bool DataSource::HasColumn(std::string_view columnName) const {
  return std::find(m_columnNames.begin(), m_columnNames.end(), columnName) != m_columnNames.end();
}

std::string DataSource::GetTypeName(std::string_view columnName) const {
  auto itr = std::find(m_columnNames.begin(), m_columnNames.end(), columnName);
  if (itr == m_columnNames.end()) {
    std::string errMsg = "podio::DataSource: Type name for \"";
    errMsg += columnName;
    errMsg += "\" not found!";
    throw std::runtime_error(errMsg);
  }

  auto typeIndex = std::distance(m_columnNames.begin(), itr);

  return m_columnTypes.at(typeIndex);
}

ROOT::RDataFrame CreateDataFrame(const std::vector<std::string>& filePathList,
                                 const std::vector<std::string>& collsToRead) {
  ROOT::RDataFrame rdf(std::make_unique<DataSource>(filePathList, -1, collsToRead));

  return rdf;
}

ROOT::RDataFrame CreateDataFrame(const std::string& filePath, const std::vector<std::string>& collsToRead) {
  ROOT::RDataFrame rdf(std::make_unique<DataSource>(filePath, -1, collsToRead));

  return rdf;
}
} // namespace podio
