#ifndef PODIO_DATASOURCE_H
#define PODIO_DATASOURCE_H

// Podio
#include <podio/Frame.h>
#include <podio/Reader.h>

// ROOT
#include <ROOT/RDataFrame.hxx>
#include <ROOT/RDataSource.hxx>
#include <RtypesCore.h>

// STL
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace podio {
class CollectionBase;
class DataSource : public ROOT::RDF::RDataSource {
public:
  ///
  /// @brief Construct the podio::DataSource from the provided file.
  ///
  /// @param filePath Path to the file that should be read
  /// @param nEvents Number of events to process (optional, defaults to -1 for
  ///                all events)
  /// @param collsToRead The collections that should be made available (optional,
  ///                    defaults to empty vector for all collections)
  ///
  explicit DataSource(const std::string& filePath, int nEvents = -1, const std::vector<std::string>& collsToRead = {});

  ///
  /// @brief Construct the podio::DataSource from the provided file list.
  ///
  /// @param filePathList Paths to the files that should be read
  /// @param nEvents Number of events to process (optional, defaults to -1 for
  ///                all events)
  /// @param collsToRead The collections that should be made available (optional,
  ///                    defaults to empty vector for all collections)
  ///
  explicit DataSource(const std::vector<std::string>& filePathList, int nEvents = -1,
                      const std::vector<std::string>& collsToRead = {});

  ///
  /// @brief Inform the podio::DataSource of the desired level of parallelism.
  ///
  void SetNSlots(unsigned int nSlots) override;

  ///
  /// @brief Inform podio::DataSource that an event-loop is about to start.
  ///
  void Initialize() override;

  ///
  /// @brief Retrieve from podio::DataSource a set of ranges of entries that
  ///        can be processed concurrently.
  ///
  std::vector<std::pair<ULong64_t, ULong64_t>> GetEntryRanges() override;

  ///
  /// @brief Inform podio::DataSource that a certain thread is about to start
  ///        working on a certain range of entries.
  ///
  void InitSlot(unsigned int slot, ULong64_t firstEntry) override;

  ///
  /// @brief Inform podio::DataSource that a certain thread is about to start
  ///        working on a certain entry.
  ///
  bool SetEntry(unsigned int slot, ULong64_t entry) override;

  ///
  /// @brief Inform podio::DataSource that a certain thread finished working
  ///        on a certain range of entries.
  ///
  void FinalizeSlot(unsigned int slot) override;

  ///
  /// @brief Inform podio::DataSource that an event-loop finished.
  ///
  void Finalize() override;

  ///
  /// @brief Returns a reference to the collection of the dataset's column
  ///        names
  ///
  const std::vector<std::string>& GetColumnNames() const override;

  ///
  /// @brief Checks if the dataset has a certain column.
  ///
  bool HasColumn(std::string_view columnName) const override;

  ///
  /// @brief Type of a column as a string. Required for JITting.
  ///
  std::string GetTypeName(std::string_view columnName) const override;

  std::string GetLabel() override {
    return "PODIO Datasource";
  };

protected:
  ///
  /// @brief Type-erased vector of pointers to pointers to column
  ///        values --- one per slot.
  ///
  std::vector<void*> GetColumnReadersImpl(std::string_view name, const std::type_info& typeInfo) override;

  std::string AsString() override {
    return "Podio data source";
  }

private:
  /// Number of slots/threads
  unsigned int m_nSlots = 1;

  /// Input filename
  std::vector<std::string> m_filePathList = {};

  /// Total number of events
  ULong64_t m_nEvents = 0;

  /// Ranges of events available to be processed
  std::vector<std::pair<ULong64_t, ULong64_t>> m_rangesAvailable = {};

  /// Ranges of events available ever created
  std::vector<std::pair<ULong64_t, ULong64_t>> m_rangesAll = {};

  /// Column names
  std::vector<std::string> m_columnNames{};

  /// Column types
  std::vector<std::string> m_columnTypes = {};

  /// Collections, m_Collections[columnIndex][slotIndex]
  std::vector<std::vector<const podio::CollectionBase*>> m_Collections = {};

  /// Active collections
  std::vector<unsigned int> m_activeCollections = {};

  /// Indices of the collections that the relations of each column point to,
  /// found in the first event and extended when other ones are found later
  std::vector<std::vector<unsigned int>> m_dependencies = {};

  /// Column index of each collection ID
  std::unordered_map<uint32_t, unsigned int> m_collIDToColumn = {};

  /// The collections that are read for each entry
  struct CollectionsToRead {
    std::vector<std::string> names{};
    std::vector<bool> isRead{};
  };

  /// The collections that are read for each entry in the current event loop.
  /// Replaced (not modified) when new dependencies are found, guarded by
  /// m_collectionsToReadMtx
  std::shared_ptr<const CollectionsToRead> m_collectionsToRead = std::make_shared<const CollectionsToRead>();

  /// Mutex for m_collectionsToRead and m_dependencies
  std::mutex m_collectionsToReadMtx{};

  /// Root podio readers
  std::vector<std::unique_ptr<podio::Reader>> m_podioReaders = {};

  /// Podio frames
  std::vector<std::unique_ptr<podio::Frame>> m_frames = {};

  ///
  /// @brief Setup input for the podio::DataSource.
  ///
  /// @param[in] nEvents Number of events.
  /// @param[in] collsToRead The collections to read (all if empty).
  ///
  void SetupInput(int nEvents, const std::vector<std::string>& collsToRead);

  /// Add a column and, recursively, the collections that it points to
  void addWithDependencies(CollectionsToRead& toRead, unsigned int columnIndex) const;

  /// Find the collections that the relations of the collections in the frame
  /// of this slot point to but were not read, as pairs of the column indices
  /// of the collection with the relations and of the collection not read
  std::vector<std::pair<unsigned int, unsigned int>> findNotReadDependencies(unsigned int slot,
                                                                             const CollectionsToRead& toRead) const;
};

///
/// @brief Create RDataFrame from multiple Podio files.
///
/// @param[in] filePathList  List of file paths from which the RDataFrame
///                          will be created.
/// @param[in] collsToRead   List of collection names that should be made
///                          available
///
/// @return                  RDataFrame created from input file list.
///
ROOT::RDataFrame CreateDataFrame(const std::vector<std::string>& filePathList,
                                 const std::vector<std::string>& collsToRead = {});

///
/// @brief Create RDataFrame from a Podio file or glob pattern matching multiple Podio files.
///
/// @param[in] filePath  File path from which the RDataFrame will be created.
///                      The file path can include glob patterns to match multiple files.
/// @param[in] collsToRead   List of collection names that should be made
///                          available
///
/// @return              RDataFrame created from input file list.
///
ROOT::RDataFrame CreateDataFrame(const std::string& filePath, const std::vector<std::string>& collsToRead = {});
} // namespace podio

#endif /* PODIO_DATASOURCE_H */
