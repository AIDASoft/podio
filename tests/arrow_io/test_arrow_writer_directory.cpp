#include "podio/ArrowWriter.h"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>

namespace fs = std::filesystem;

namespace {

  struct TempDirGuard {
    fs::path path;
    explicit TempDirGuard(fs::path p) : path(std::move(p)) {
      fs::remove_all(path);
    }
    ~TempDirGuard() {
      std::error_code ec;
      fs::remove_all(path, ec);
    }
  };

  void writeSentinel(const fs::path& file) {
    std::ofstream out(file);
    out << "sentinel";
  }

  int check(bool condition, const std::string& msg) {
    if (!condition) {
      std::cerr << "FAIL: " << msg << "\n";
      return 1;
    }
    return 0;
  }

} // namespace

int main() {
  int failures = 0;
  const fs::path base = fs::temp_directory_path() / "podio_arrow_writer_dir_test";
  TempDirGuard guard(base);
  fs::create_directories(base);

  // 1. Existing non-empty directory + valid compression -> throws std::runtime_error, contents preserved
  {
    const fs::path dir = base / "nonempty_valid";
    fs::create_directories(dir);
    const fs::path sentinel = dir / "keep.txt";
    writeSentinel(sentinel);

    bool threw = false;
    try {
      podio::ArrowWriter writer(dir.string(), {.compression = "UNCOMPRESSED"});
    } catch (const std::runtime_error&) {
      threw = true;
    }
    failures += check(threw, "non-empty dir + valid compression should throw std::runtime_error");
    failures += check(fs::exists(sentinel), "sentinel file must be preserved for non-empty dir + valid compression");
  }

  // 2. Existing non-empty directory + invalid compression -> throws std::invalid_argument, contents preserved
  {
    const fs::path dir = base / "nonempty_invalid";
    fs::create_directories(dir);
    const fs::path sentinel = dir / "keep.txt";
    writeSentinel(sentinel);

    bool threw = false;
    try {
      podio::ArrowWriter writer(dir.string(), {.compression = "INVALID"});
    } catch (const std::invalid_argument&) {
      threw = true;
    }
    failures += check(threw, "non-empty dir + invalid compression should throw std::invalid_argument");
    failures += check(fs::exists(sentinel), "sentinel file must be preserved for non-empty dir + invalid compression");
  }

  // 3. Existing empty directory + valid compression -> succeeds
  {
    const fs::path dir = base / "empty_valid";
    fs::create_directories(dir);

    bool ok = true;
    try {
      podio::ArrowWriter writer(dir.string(), {.compression = "UNCOMPRESSED"});
      writer.finish();
    } catch (const std::exception& e) {
      std::cerr << e.what() << "\n";
      ok = false;
    }
    failures += check(ok, "empty dir + valid compression should succeed");
  }

  // 4. Nonexistent directory + valid compression -> creates directory and succeeds
  {
    const fs::path dir = base / "new_valid";

    bool ok = true;
    try {
      podio::ArrowWriter writer(dir.string(), {.compression = "UNCOMPRESSED"});
      writer.finish();
    } catch (const std::exception& e) {
      std::cerr << e.what() << "\n";
      ok = false;
    }
    failures += check(ok, "nonexistent dir + valid compression should succeed");
    failures += check(fs::is_directory(dir), "nonexistent dir + valid compression should create directory");
  }

  // 5. Invalid compression + nonexistent directory -> throws std::invalid_argument, directory not created
  {
    const fs::path dir = base / "new_invalid";

    bool threw = false;
    try {
      podio::ArrowWriter writer(dir.string(), {.compression = "INVALID"});
    } catch (const std::invalid_argument&) {
      threw = true;
    }
    failures += check(threw, "nonexistent dir + invalid compression should throw std::invalid_argument");
    failures += check(!fs::exists(dir), "invalid compression must not create directory");
  }

  return failures;
}
