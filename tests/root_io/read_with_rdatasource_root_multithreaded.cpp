#include "datamodel/ExampleClusterCollection.h"
#include "podio/DataSource.h"
#include "podio/Frame.h"
#include "podio/Reader.h"

#include <TROOT.h>

#include <cstdlib>
#include <iostream>
#include <string>

int main(int argc, const char* argv[]) {
  std::string inputFile = "example_frame.root";
  if (argc == 2) {
    inputFile = argv[1];
  } else if (argc > 2) {
    std::cout << "Wrong number of arguments" << std::endl;
    std::cout << "Usage: " << argv[0] << " FILE" << std::endl;
    return 1;
  }

  auto reader = podio::makeReader(inputFile);
  size_t expectedClusters = 0;
  for (size_t i = 0; i < reader.getEvents(); ++i) {
    expectedClusters += reader.readEvent(i).get<ExampleClusterCollection>("clusters").size();
  }

  ROOT::EnableImplicitMT(2);
  auto dframe = podio::CreateDataFrame(inputFile);
  const auto nClusters =
      dframe
          .Define("n_clusters", [](const ExampleClusterCollection& clusters) { return clusters.size(); }, {"clusters"})
          .Sum<size_t>("n_clusters")
          .GetValue();

  if (nClusters != expectedClusters) {
    std::cerr << "Number of clusters read with multiple threads is " << nClusters << " but expected "
              << expectedClusters << std::endl;
    return EXIT_FAILURE;
  }

  return EXIT_SUCCESS;
}
