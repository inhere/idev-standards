#!/usr/bin/env bash
# Cross-compiles the idevstd binary for the five supported platforms into
# tmp/idev-std/dist/<os>-<arch>/idevstd[.exe], relative to the repo root.
#
# Usage:
#   scripts/build-idevstd.sh [--host-only] [--skip-tests] [--bundle-tag <tag>] [--archive]
#
#   --host-only         Build only for the current host GOOS/GOARCH, to
#                       tmp/idev-std/dist/host/idevstd, instead of all five
#                       cross targets.
#   --skip-tests        Skip `go vet` and `go test` (./cmd/... ./internal/...) before building.
#   --bundle-tag <tag>  Embed the runtime release at <tag> (e.g. v0.27.0):
#                       write internal/embedded/{runtime.bundle,bundle.json}
#                       and build with -tags idevstd_embedded. Without it the
#                       binary has no embedded runtime (stub).
#   --archive           Also package every binary built in this run into
#                       tmp/idev-std/release/ (the directory is recreated):
#                         idevstd-<version>-<os>-<arch>.tar.gz  (Unix, top-level idevstd)
#                         idevstd-<version>-<os>-<arch>.zip     (Windows, top-level idevstd.exe)
#                       and write tmp/idev-std/release/checksums.txt with
#                       "<sha256>  <filename>" lines sorted by filename.
#                       Combined with --host-only only the host platform is packaged.
#
# Per SR1210, Go build/module/tmp caches are pinned under the repo's own
# tmp/_cache/main/{go-build,go-mod,go-tmp}/ and never touch the system temp
# directory.
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
repo_root="$(cd -- "${script_dir}/.." >/dev/null 2>&1 && pwd)"

host_only=0
skip_tests=0
archive=0
bundle_tag=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host-only)
      host_only=1
      ;;
    --skip-tests)
      skip_tests=1
      ;;
    --archive)
      archive=1
      ;;
    --bundle-tag)
      if [[ $# -lt 2 || -z "$2" ]]; then
        echo "--bundle-tag needs a tag" >&2
        exit 64
      fi
      bundle_tag="$2"
      shift
      ;;
    *)
      echo "unknown argument: $1" >&2
      exit 64
      ;;
  esac
  shift
done

version="$(tr -d '[:space:]' < "${repo_root}/cmd/idevstd/VERSION")"

commit="unknown"
if command -v git >/dev/null 2>&1; then
  if commit_out="$(cd "${repo_root}" && git rev-parse --short HEAD 2>/dev/null)"; then
    commit="${commit_out}"
  fi
fi

export GOCACHE="${repo_root}/tmp/_cache/main/go-build"
export GOMODCACHE="${repo_root}/tmp/_cache/main/go-mod"
export GOTMPDIR="${repo_root}/tmp/_cache/main/go-tmp"
mkdir -p "${GOCACHE}" "${GOMODCACHE}" "${GOTMPDIR}"

ldflags="-s -w -X main.version=${version} -X main.commit=${commit}"

tags=()
if [[ -n "${bundle_tag}" ]]; then
  embedded_dir="${repo_root}/internal/embedded"
  revision="$(git -C "${repo_root}" rev-parse --verify "${bundle_tag}^{commit}")"
  release="${bundle_tag#v}"
  git -C "${repo_root}" bundle create "${embedded_dir}/runtime.bundle" "${bundle_tag}"
  git -C "${repo_root}" bundle verify "${embedded_dir}/runtime.bundle" >/dev/null
  if command -v sha256sum >/dev/null 2>&1; then
    bundle_sha="$(sha256sum "${embedded_dir}/runtime.bundle" | cut -d' ' -f1)"
  else
    bundle_sha="$(shasum -a 256 "${embedded_dir}/runtime.bundle" | cut -d' ' -f1)"
  fi
  printf '{"release":"%s","revision":"%s","bundle_sha256":"%s"}\n' \
    "${release}" "${revision}" "${bundle_sha}" > "${embedded_dir}/bundle.json"
  tags=(-tags idevstd_embedded)
fi

cd "${repo_root}"

if [[ "${skip_tests}" -ne 1 ]]; then
  go vet ${tags[@]+"${tags[@]}"} ./cmd/... ./internal/...
  go test ${tags[@]+"${tags[@]}"} ./cmd/... ./internal/...
fi

dist_root="${repo_root}/tmp/idev-std/dist"

build_one() {
  local goos="$1" goarch="$2" out_dir="$3"
  local out_name="idevstd"
  if [[ "${goos}" == "windows" ]]; then
    out_name="idevstd.exe"
  fi
  mkdir -p "${out_dir}"
  CGO_ENABLED=0 GOOS="${goos}" GOARCH="${goarch}" \
    go build ${tags[@]+"${tags[@]}"} -ldflags "${ldflags}" -o "${out_dir}/${out_name}" ./cmd/idevstd
  echo "${out_dir}/${out_name}"
}

target_goos=()
target_goarch=()
target_outdir=()
add_target() {
  target_goos+=("$1")
  target_goarch+=("$2")
  target_outdir+=("$3")
}

if [[ "${host_only}" -eq 1 ]]; then
  add_target "$(go env GOOS)" "$(go env GOARCH)" "${dist_root}/host"
else
  add_target "linux" "amd64" "${dist_root}/linux-amd64"
  add_target "linux" "arm64" "${dist_root}/linux-arm64"
  add_target "darwin" "amd64" "${dist_root}/darwin-amd64"
  add_target "darwin" "arm64" "${dist_root}/darwin-arm64"
  add_target "windows" "amd64" "${dist_root}/windows-amd64"
fi

for i in "${!target_goos[@]}"; do
  build_one "${target_goos[$i]}" "${target_goarch[$i]}" "${target_outdir[$i]}"
done

file_sha256() {
  local path="$1"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "${path}" | awk '{print $1}' | tr '[:upper:]' '[:lower:]'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "${path}" | awk '{print $1}' | tr '[:upper:]' '[:lower:]'
  else
    echo "no sha256sum or shasum available to hash ${path}" >&2
    exit 1
  fi
}

detect_python() {
  if command -v python3 >/dev/null 2>&1; then
    echo "python3"
  elif command -v python >/dev/null 2>&1; then
    echo "python"
  fi
}

make_targz() {
  local src="$1" dst="$2"
  local py=""
  py="$(detect_python)"
  if [[ -n "${py}" ]]; then
    "${py}" - "${src}" "${dst}" <<'PY'
import os
import sys
import tarfile

src, dst = sys.argv[1], sys.argv[2]
if os.path.exists(dst):
    os.remove(dst)
info = tarfile.TarInfo(name=os.path.basename(src))
info.size = os.path.getsize(src)
info.mode = 0o755
info.mtime = int(os.path.getmtime(src))
with open(src, "rb") as f, tarfile.open(dst, "w:gz") as tf:
    tf.addfile(info, f)
PY
    return 0
  fi
  if ! command -v tar >/dev/null 2>&1; then
    echo "no Python interpreter or tar available to create ${dst}" >&2
    exit 1
  fi
  (cd "$(dirname -- "${src}")" && tar -czf "${dst}" "$(basename -- "${src}")")
}

make_zip() {
  local src="$1" dst="$2"
  if command -v zip >/dev/null 2>&1; then
    rm -f "${dst}"
    (cd "$(dirname -- "${src}")" && zip -q -X "${dst}" "$(basename -- "${src}")")
    return 0
  fi
  local py=""
  py="$(detect_python)"
  if [[ -z "${py}" ]]; then
    echo "no zip utility or Python interpreter available to create ${dst}" >&2
    exit 1
  fi
  "${py}" - "${src}" "${dst}" <<'PY'
import os
import sys
import zipfile

src, dst = sys.argv[1], sys.argv[2]
if os.path.exists(dst):
    os.remove(dst)
with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.write(src, arcname=os.path.basename(src))
PY
}

if [[ "${archive}" -eq 1 ]]; then
  release_root="${repo_root}/tmp/idev-std/release"
  rm -rf "${release_root}"
  mkdir -p "${release_root}"

  archive_names=()
  for i in "${!target_goos[@]}"; do
    goos="${target_goos[$i]}"
    goarch="${target_goarch[$i]}"
    out_dir="${target_outdir[$i]}"
    bin_name="idevstd"
    if [[ "${goos}" == "windows" ]]; then
      bin_name="idevstd.exe"
    fi
    src="${out_dir}/${bin_name}"
    if [[ ! -f "${src}" ]]; then
      echo "missing built binary: ${src}" >&2
      exit 1
    fi
    if [[ "${goos}" == "windows" ]]; then
      archive_name="idevstd-${version}-${goos}-${goarch}.zip"
      make_zip "${src}" "${release_root}/${archive_name}"
    else
      archive_name="idevstd-${version}-${goos}-${goarch}.tar.gz"
      make_targz "${src}" "${release_root}/${archive_name}"
    fi
    archive_names+=("${archive_name}")
  done

  checksums_path="${release_root}/checksums.txt"
  : > "${checksums_path}"
  sorted_archives="$(printf '%s\n' "${archive_names[@]}" | LC_ALL=C sort)"
  while IFS= read -r name; do
    if [[ -z "${name}" ]]; then
      continue
    fi
    sha="$(file_sha256 "${release_root}/${name}")"
    printf '%s  %s\n' "${sha}" "${name}" >> "${checksums_path}"
  done <<< "${sorted_archives}"
  echo "${checksums_path}"
fi
