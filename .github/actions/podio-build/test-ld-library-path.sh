#!/usr/bin/env bash
# Print an LD_LIBRARY_PATH that only contains the (symlink resolved) directories
# of the libraries that the podio tests need at runtime and of everything these
# depend on, as resolved by the dynamic linker in the current environment.
set -eu

# Find a library on the current LD_LIBRARY_PATH
find_library() {
  local dir
  local IFS=:
  for dir in ${LD_LIBRARY_PATH:-}; do
    if [ -e "${dir}/$1" ]; then
      echo "${dir}/$1"
      return
    fi
  done
}

libs=()
if command -v root-config > /dev/null; then
  root_libdir=$(root-config --libdir)
  # The libraries that podio links against, as well as the ones that ROOT
  # loads at runtime for the interpreter and the python bindings
  for lib in libTree.so libROOTNTuple.so libROOTDataFrame.so libCling.so \
             libcppyy*.so libROOTTPython.so ROOT/libROOTPythonizations*.so; do
    for match in "${root_libdir}"/${lib}; do
      [ -e "${match}" ] && libs+=("${match}")
    done
  done
fi
for lib in libsio.so libarrow.so libparquet.so; do
  match=$(find_library ${lib})
  [ -n "${match}" ] && libs+=("${match}")
done

# Collect dependencies of the tools used for code generation when available.
tools=()
for tool in python3 clang-format; do
  if tool_path=$(command -v "${tool}"); then
    tools+=("${tool_path}")
  fi
done

# Include the libraries themselves and the dependencies of the libraries and
# tools. The dynamic linker already searches the default system directories.
{
  [ ${#libs[@]} -eq 0 ] || printf '%s\n' "${libs[@]}"
  { ldd "${libs[@]}" "${tools[@]}" || true; } | awk '$2 == "=>" && $3 ~ /^\// { print $3 }'
} | xargs -r realpath | xargs -r dirname \
  | grep -Ev '^(/usr)?/lib(32|64|x32)?(/[^/]+-linux-gnu[^/]*)?$' \
  | awk '!seen[$0]++' | paste -sd:
  
