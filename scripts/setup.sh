#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# One-shot setup for Opcode: clone the source repositories, generate the
# content snapshot, and build and start the container.
#
#   ./scripts/setup.sh
#
# Safe to re-run. It never overwrites or updates an existing clone, never
# deletes anything, and skips any step that is already done.
#
# See README.md for what each step does and how to override source paths.

set -euo pipefail

# --- where things live ---------------------------------------------------

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "${SCRIPT_DIR}/.." && pwd)

# Opcode resolves unset source paths relative to HACKING_ROOT, which
# defaults to this repo's parent. Clone into the same place so the
# defaults find the repositories with no configuration.
SOURCE_ROOT=${HACKING_ROOT:-$(dirname -- "${REPO_ROOT}")}

# Public sources. "env var|directory|url"
PUBLIC_SOURCES=(
  "PAYLOADS_SRC|PayloadsAllTheThings|https://github.com/swisskyrepo/PayloadsAllTheThings.git"
  "HACKTRICKS_SRC|hacktricks|https://github.com/HackTricks-wiki/hacktricks.git"
)

# Personal repositories. Cloning these may fail without access; that is
# not an error, Opcode builds fine without them.
PRIVATE_SOURCES=(
  "HTB_SCRIPTS_SRC|HTB-Scripts|https://github.com/LinuxUser255/HTB-Scripts.git"
  "WSA_SRC|Web-Security-Academy-Series|https://github.com/LinuxUser255/Web-Security-Academy-Series.git"
)

PORT=${PORT:-8775}

DO_CLONE=1
DO_DOCKER=1

# --- output --------------------------------------------------------------

if [[ -t 1 ]]; then
  B=$(tput bold 2>/dev/null || true); R=$(tput sgr0 2>/dev/null || true)
  GRN=$(tput setaf 2 2>/dev/null || true); YLW=$(tput setaf 3 2>/dev/null || true)
  RED=$(tput setaf 1 2>/dev/null || true)
else
  B=""; R=""; GRN=""; YLW=""; RED=""
fi

step() { printf '\n%s==> %s%s\n' "${B}" "$*" "${R}"; }
ok()   { printf '    %s✓%s %s\n' "${GRN}" "${R}" "$*"; }
skip() { printf '    %s·%s %s\n' "${YLW}" "${R}" "$*"; }
warn() { printf '    %s!%s %s\n' "${YLW}" "${R}" "$*" >&2; }
die()  { printf '\n%serror:%s %s\n' "${RED}" "${R}" "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Set up Opcode: clone sources, generate content, build and start the app.

Usage: ./scripts/setup.sh [options]

Options:
  --skip-clone   Don't clone anything; use whatever is already on disk.
  --no-docker    Stop after generating content/ (no image build).
  -h, --help     Show this help.

Environment:
  HACKING_ROOT   Where source repositories live. Default: this repo's
                 parent directory.
  PAYLOADS_SRC, HACKTRICKS_SRC, HTB_SCRIPTS_SRC, WSA_SRC
                 Point at an individual repository that lives elsewhere.
                 A source set this way is never cloned.
  PORT           Host port to publish. Default: 8775.

Re-running is safe: existing clones are left untouched (never pulled or
overwritten) and completed steps are skipped.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-clone) DO_CLONE=0 ;;
    --no-docker)  DO_DOCKER=0 ;;
    -h|--help)    usage; exit 0 ;;
    *)            usage >&2; die "unknown option: $1" ;;
  esac
  shift
done

# --- 0. prerequisites ----------------------------------------------------

check_prereqs() {
  step "Checking prerequisites"
  command -v git >/dev/null || die "git is not installed."
  ok "git $(git --version | awk '{print $3}')"

  command -v python3 >/dev/null || die "python3 is not installed."
  ok "python3 $(python3 --version | awk '{print $2}')"

  # Debian and Ubuntu ship venv separately; failing here is much clearer
  # than a confusing error part-way through the install.
  python3 -c 'import venv' 2>/dev/null \
    || die "python3 venv module missing. On Debian/Ubuntu: sudo apt install python3-venv"
  ok "python3 venv module"

  if (( DO_DOCKER )); then
    command -v docker >/dev/null \
      || die "docker is not installed, or re-run with --no-docker."
    docker compose version >/dev/null 2>&1 \
      || die "Docker Compose v2 not available ('docker compose'). Install the compose plugin."
    ok "docker compose $(docker compose version --short 2>/dev/null)"
    docker info >/dev/null 2>&1 \
      || die "Cannot talk to the Docker daemon. Is it running, and is your user in the 'docker' group?"
    ok "docker daemon reachable"
  fi
}

# --- 1. source repositories ---------------------------------------------

# Paths found under a name Opcode's defaults would not resolve, collected
# as "VAR=path" and passed to ingest.py so an existing clone is used
# instead of a second copy being fetched next to it.
RESOLVED_ENV=()

# find_existing <dir> -> prints the path of a usable existing checkout
#
# Looks for the exact name first, then for any case variant. Case matters
# here: `hacktricks` is the upstream slug, but a checkout named
# `HackTricks` is the same repository and must not be cloned again.
find_existing() {
  local dir=$1 candidate
  if [[ -d "${SOURCE_ROOT}/${dir}" ]]; then
    printf '%s' "${SOURCE_ROOT}/${dir}"
    return 0
  fi
  candidate=$(find "${SOURCE_ROOT}" -maxdepth 1 -mindepth 1 -type d \
    -iname "${dir}" -print 2>/dev/null | sort | head -1)
  if [[ -n "${candidate}" ]]; then
    printf '%s' "${candidate}"
    return 0
  fi
  return 1
}

# Lowercase a string. `${var,,}` is bash 4 only and macOS ships bash 3.2.
lower() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

# Warn when a directory exists under the expected name but is a checkout
# of something else — cloning over it is not an option, so say so rather
# than silently ingesting the wrong tree.
verify_remote() {
  local path=$1 url=$2 dir=$3 origin expected actual
  [[ -d "${path}/.git" ]] || return 0
  origin=$(git -C "${path}" remote get-url origin 2>/dev/null) || return 0
  expected=${url##*/}; expected=${expected%.git}
  actual=${origin##*[:/]}; actual=${actual%.git}
  if [[ "$(lower "${actual}")" != "$(lower "${expected}")" ]]; then
    warn "${dir}: existing checkout's origin is '${origin}', expected ${expected}"
  fi
}

# clone_source "ENV_VAR|dir|url" required
clone_source() {
  local spec=$1 required=$2
  local var dir url target found
  IFS='|' read -r var dir url <<<"${spec}"

  # An explicit override means the operator placed it themselves.
  if [[ -n "${!var:-}" ]]; then
    if [[ -d "${!var}" ]]; then
      skip "${dir}: using ${var}=${!var}"
      verify_remote "${!var}" "${url}" "${dir}"
    else
      warn "${dir}: ${var}=${!var} does not exist — will be skipped at ingest"
    fi
    return 0
  fi

  # Never clone without looking first.
  if found=$(find_existing "${dir}"); then
    if [[ "${found}" == "${SOURCE_ROOT}/${dir}" ]]; then
      skip "${dir}: already present (left untouched)"
    else
      # Same repository, different capitalisation. Use it as-is and tell
      # ingest where it is, rather than fetching a duplicate beside it.
      skip "${dir}: found as '$(basename -- "${found}")' — using it via ${var}"
      RESOLVED_ENV+=("${var}=${found}")
    fi
    verify_remote "${found}" "${url}" "${dir}"
    return 0
  fi

  if (( ! DO_CLONE )); then
    skip "${dir}: missing, --skip-clone given"
    return 0
  fi

  target="${SOURCE_ROOT}/${dir}"
  printf '    cloning %s ...\n' "${dir}"
  if git clone --quiet --depth 1 "${url}" "${target}" 2>/dev/null; then
    ok "${dir}: cloned"
  else
    rm -rf -- "${target}"
    if (( required )); then
      warn "${dir}: clone failed — Opcode will build without it"
    else
      skip "${dir}: not available (optional)"
    fi
  fi
}

get_sources() {
  step "Source repositories  (${SOURCE_ROOT})"
  local spec
  for spec in "${PUBLIC_SOURCES[@]}";  do clone_source "${spec}" 1; done
  for spec in "${PRIVATE_SOURCES[@]}"; do clone_source "${spec}" 0; done
}

# --- 2. content ----------------------------------------------------------

build_content() {
  local py="${REPO_ROOT}/.venv/bin/python"

  step "Python environment"
  if [[ -x "${py}" ]]; then
    skip ".venv already exists"
  else
    python3 -m venv "${REPO_ROOT}/.venv"
    ok "created .venv"
  fi
  "${REPO_ROOT}/.venv/bin/pip" install --quiet --upgrade pip
  "${REPO_ROOT}/.venv/bin/pip" install --quiet -r "${REPO_ROOT}/requirements-dev.txt"
  ok "dependencies installed"

  step "Generating content/"
  if (( ${#RESOLVED_ENV[@]} )); then
    printf '    using %s\n' "${RESOLVED_ENV[@]}"
  fi
  # ${arr[@]+"${arr[@]}"} so an empty array is not an unbound-variable
  # error under `set -u`.
  ( cd "${REPO_ROOT}" \
    && env ${RESOLVED_ENV[@]+"${RESOLVED_ENV[@]}"} "${py}" ingest.py )

  local n
  n=$(find "${REPO_ROOT}/content/entries" -name '*.yaml' 2>/dev/null | wc -l)
  (( n > 0 )) || die "ingest produced no entries — check the warnings above."
  ok "${n} entries in content/"
}

# --- 3. container --------------------------------------------------------

start_app() {
  step "Building the image and starting it"
  ( cd "${REPO_ROOT}" && PORT="${PORT}" docker compose up --build -d )

  printf '    waiting for health '
  local waited=0 payload=""
  while (( waited < 60 )); do
    if payload=$(curl -fsS "http://localhost:${PORT}/health" 2>/dev/null); then
      printf '\n'
      ok "healthy: ${payload}"
      printf '\n    %sOpcode is running at http://localhost:%s%s\n\n' \
        "${B}" "${PORT}" "${R}"
      return 0
    fi
    printf '.'
    sleep 1
    (( waited += 1 ))
  done

  printf '\n'
  warn "did not become healthy within 60s. Check: docker compose logs -f"
  return 1
}

# --- main ----------------------------------------------------------------

main() {
  check_prereqs
  get_sources
  build_content
  if (( DO_DOCKER )); then
    start_app
  else
    step "Done (--no-docker)"
    printf '    Start it with: docker compose up --build -d\n\n'
  fi
}

main "$@"
