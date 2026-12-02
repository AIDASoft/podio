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
#include <cstdint>
#include <iterator>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {
/// Call func with the column index of each collection that the relations of
/// coll point to. The I/O buffers of a collection that has been read still
/// contain the ObjectIDs of its relations. func can be called more than once
/// for the same column
template <typename F>
void forEachReferencedColumn(const podio::CollectionBase* coll,
                             const std::unordered_map<uint32_t, unsigned int>& collIDToColumn, F&& func) {
  // getBuffers is not const, but the buffers are only read here
  const auto buffers = const_cast<podio::CollectionBase*>(coll)->getBuffers();
  if (!buffers.references) {
    return;
  }
  for (const auto& refs : *buffers.references) {
    auto lastID = static_cast<uint32_t>(podio::ObjectID::untracked);
    for (const auto& id : *refs) {
      if (id.index == podio::ObjectID::invalid || id.collectionID == lastID) {
        continue;
      }
      lastID = id.collectionID;
      const auto it = collIDToColumn.find(id.collectionID);
      if (it == collIDToColumn.end()) {
        // The relation points to a collection that is not available
        continue;
      }
      func(it->second);
    }
  }
}
} // namespace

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

  for (unsigned int i = 0; i < colls.size(); ++i) {
    m_collIDToColumn.emplace(colls[i]->getID(), i);
  }

  // Find the collections that the relations of each collection point to in the
  // first event, so that they can be read as well to resolve the relations.
  // Other ones found in later events are added in SetEntry
  for (const auto* coll : colls) {
    std::vector<unsigned int> deps;
    forEachReferencedColumn(coll, m_collIDToColumn, [&deps](unsigned int index) {
      if (std::ranges::find(deps, index) == deps.end()) {
        deps.push_back(index);
      }
    });
    m_dependencies.emplace_back(std::move(deps));
  }
}

void DataSource::addWithDependencies(CollectionsToRead& toRead, unsigned int columnIndex) const {
  std::vector<unsigned int> todo{columnIndex};
  while (!todo.empty()) {
    const auto index = todo.back();
    todo.pop_back();
    if (toRead.isRead[index]) {
      continue;
    }
    toRead.isRead[index] = true;
    toRead.names.push_back(m_columnNames[index]);
    todo.insert(todo.end(), m_dependencies[index].begin(), m_dependencies[index].end());
  }
}

std::vector<std::pair<unsigned int, unsigned int>>
DataSource::findNotReadDependencies(unsigned int slot, const CollectionsToRead& toRead) const {
  // Go through the used collections and the ones their relations point to.
  // These have already been unpacked when resolving the relations
  std::vector<std::pair<unsigned int, unsigned int>> notRead;
  std::vector<bool> visited(m_columnNames.size(), false);
  std::vector<unsigned int> todo(m_activeCollections.begin(), m_activeCollections.end());
  while (!todo.empty()) {
    const auto index = todo.back();
    todo.pop_back();
    if (visited[index]) {
      continue;
    }
    visited[index] = true;
    const auto* coll = m_frames[slot]->get(m_columnNames[index]);
    if (!coll) {
      continue;
    }
    forEachReferencedColumn(coll, m_collIDToColumn, [&](unsigned int dep) {
      if (!toRead.isRead[dep]) {
        if (std::ranges::find(notRead, std::pair{index, dep}) == notRead.end()) {
          notRead.emplace_back(index, dep);
        }
      } else if (!visited[dep]) {
        todo.push_back(dep);
      }
    });
  }
  return notRead;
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
  auto toRead = std::make_shared<CollectionsToRead>();
  toRead->isRead.assign(m_columnNames.size(), false);
  for (const auto index : m_activeCollections) {
    addWithDependencies(*toRead, index);
  }

  std::lock_guard lock{m_collectionsToReadMtx};
  m_collectionsToRead = std::move(toRead);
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
  std::shared_ptr<const CollectionsToRead> toRead;
  {
    std::lock_guard lock{m_collectionsToReadMtx};
    toRead = m_collectionsToRead;
  }
  if (toRead->names.empty()) {
    // No columns are used, there is nothing to read
    return true;
  }

  while (true) {
    m_frames[slot] =
        std::make_unique<podio::Frame>(m_podioReaders[slot]->readFrame(podio::Category::Event, entry, toRead->names));

    for (auto& collectionIndex : m_activeCollections) {
      m_Collections[collectionIndex][slot] = m_frames[slot]->get(m_columnNames.at(collectionIndex));
    }

    if (toRead->names.size() == m_columnNames.size()) {
      return true;
    }
    // The relations can point to collections that they did not point to in the
    // first event. Those would be silently missing, so read them and read this
    // entry again
    const auto notRead = findNotReadDependencies(slot, *toRead);
    if (notRead.empty()) {
      return true;
    }

    std::lock_guard lock{m_collectionsToReadMtx};
    auto newToRead = std::make_shared<CollectionsToRead>(*m_collectionsToRead);
    for (const auto& [index, dep] : notRead) {
      if (std::ranges::find(m_dependencies[index], dep) == m_dependencies[index].end()) {
        m_dependencies[index].push_back(dep);
      }
      addWithDependencies(*newToRead, dep);
    }
    m_collectionsToRead = newToRead;
    toRead = std::move(newToRead);
  }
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
