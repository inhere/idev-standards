#!/usr/bin/env bash
# Cross-compiles the idevstd binary for the three supported platforms into
# tmp/idev-std/dist/<os>-<arch>/idevstd[.exe], relative to the repo root.
#
# Usage:
#   scripts/build-idevstd.sh [--host-only] [--skip-tests] [--bundle-tag <tag>]
#
#   --host-only         Build only for the current host GOOS/GOARCH, to
#                       tmp/idev-std/dist/host/idevstd, instead of all three
#                       cross targets.
#   --skip-tests        Skip `go vet` and `go test` (./cmd/... ./internal/...) before building.
#   --bundle-tag <tag>  Embed the runtime release at <tag> (e.g. v0.27.0):
#                       write internal/embedded/{runtime.bundle,bundle.json}
#                       and build with -tags idevstd_embedded. Without it the
#                       binary has no embedded runtime (stub).
#
# Per SR1210, Go build/module/tmp caches are pinned under the repo's own
# tmp/_cache/main/{go-build,go-mod,go-tmp}/ and never touch the system temp
# directory.
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" >/dev/null 2>&1 && pwd)"
repo_root="$(cd -- "${script_dir}/.." >/dev/null 2>&1 && pwd)"

host_only=0
skip_tests=0
bundle_tag=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --host-only)
      host_only=1
      ;;
    --skip-tests)
      skip_tests=1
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

if [[ "${host_only}" -eq 1 ]]; then
  build_one "$(go env GOOS)" "$(go env GOARCH)" "${dist_root}/host"
else
  build_one "linux" "amd64" "${dist_root}/linux-amd64"
  build_one "windows" "amd64" "${dist_root}/windows-amd64"
  build_one "darwin" "arm64" "${dist_root}/darwin-arm64"
fi
