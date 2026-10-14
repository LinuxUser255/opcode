#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# One-shot setup for Opcode: clone the source repositories, generate the
# content snapshot, and build and start the container.
#
#   ./scripts/setup.sh
#
# Safe to re-run. It never overwrites or updates an existing clone, never
# deletes anything, and skips any step that is already done. Updating an
# existing clone is resync.py's job (`make resync`), not this script's.
#
# The clone URLs below are a copy of each Source's clone_url in
# ingestion/sources.py — bash cannot import it. tests/test_upstream.py
# fails if the two lists drift. HTB-Scripts and the Web Security Academy
# series are hosted on GitLab; their GitHub copies are mirrors.
#
# See README.md for what each step does and how to override source paths.
#
# Bash style: this script follows
# documentation/no-subshell-reference-guide.md — string and path work uses
# parameter expansion rather than a `$(echo | cut/sed/tr)` fork, every
# function that can end on a test carries an explicit `return 0`, and each
# function has a single responsibility with `main` as the only
# orchestrator. Function bodies are indented 4 spaces. It must stay
# runnable on macOS's stock bash 3.2, so the guide's bash-4-only patterns
# (mapfile, ${v^^}/${v,,}) are deliberately not used here.

set -euo pipefail

# --- configuration (data, not jobs) -------------------------------------

# Public sources. "env var|directory|url"
PUBLIC_SOURCES=(
  "PAYLOADS_SRC|PayloadsAllTheThings|https://github.com/swisskyrepo/PayloadsAllTheThings.git"
  "HACKTRICKS_SRC|hacktricks|https://github.com/HackTricks-wiki/hacktricks.git"
)

# Personal repositories. Cloning these may fail without access; that is
# not an error, Opcode builds fine without them.
PRIVATE_SOURCES=(
  "HTB_SCRIPTS_SRC|HTB-Scripts|https://gitlab.com/LinuxUser255/HTB-Scripts.git"
  "WSA_SRC|Web-Security-Academy-Series|https://gitlab.com/LinuxUser255/Web-Security-Academy-Series.git"
)

PORT=${PORT:-8775}

DO_CLONE=1
DO_DOCKER=1

# Resolved by resolve_paths().
SCRIPT_DIR=""
REPO_ROOT=""
SOURCE_ROOT=""

# Paths found under a name Opcode's defaults would not resolve, collected
# as "VAR=path" and passed to ingest.py so an existing clone is used
# instead of a second copy being fetched next to it.
RESOLVED_ENV=()

# Set by find_existing() to the path of a usable checkout, "" otherwise.
# A global avoids a `$(find_existing …)` command-substitution subshell at
# every call site.
FOUND_PATH=""

# Colour escapes. Empty by default so the output helpers are safe under
# `set -u` before init_colors runs; populated there when stdout is a tty.
B=""
R=""
GRN=""
YLW=""
RED=""

# --- output helpers ------------------------------------------------------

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
overwritten) and completed steps are skipped. To pull the latest upstream
changes into an existing setup, run `make resync` instead.
EOF
}

# --- setup: colours, options, paths -------------------------------------

init_colors() {
    if [[ -t 1 ]]; then
        B=$(tput bold 2>/dev/null || true)
        R=$(tput sgr0 2>/dev/null || true)
        GRN=$(tput setaf 2 2>/dev/null || true)
        YLW=$(tput setaf 3 2>/dev/null || true)
        RED=$(tput setaf 1 2>/dev/null || true)
    fi
    return 0
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --skip-clone) DO_CLONE=0 ;;
            --no-docker)  DO_DOCKER=0 ;;
            -h|--help)    usage; exit 0 ;;
            *)            usage >&2; die "unknown option: $1" ;;
        esac
        shift
    done
    return 0
}

resolve_paths() {
    # dirname (not ${BASH_SOURCE%/*}) on purpose: when the script is invoked
    # as a bare name with no slash, `%/*` would leave it unchanged and the
    # cd would fail, while dirname yields ".". cd+pwd canonicalises to an
    # absolute path — an unavoidable subshell the guide explicitly allows.
    SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
    REPO_ROOT=$(cd -- "${SCRIPT_DIR}/.." && pwd)
    # REPO_ROOT is absolute, so %/* (strip the last component) is safe here.
    # Opcode resolves unset source paths relative to HACKING_ROOT, which
    # defaults to this repo's parent; clone into the same place so the
    # defaults find the repositories with no configuration.
    SOURCE_ROOT=${HACKING_ROOT:-${REPO_ROOT%/*}}
    return 0
}

# --- 0. prerequisites ----------------------------------------------------

check_prereqs() {
    step "Checking prerequisites"

    local git_ver py_ver compose_ver
    command -v git >/dev/null || die "git is not installed."
    git_ver=$(git --version)              # git binary: unavoidable subshell
    ok "git ${git_ver##* }"               # "git version 2.43.0" -> "2.43.0"

    command -v python3 >/dev/null || die "python3 is not installed."
    py_ver=$(python3 --version)           # python3 binary: unavoidable
    ok "python3 ${py_ver##* }"            # "Python 3.12.7" -> "3.12.7"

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
        compose_ver=$(docker compose version --short 2>/dev/null) || compose_ver="unknown"
        ok "docker compose ${compose_ver}"
        docker info >/dev/null 2>&1 \
            || die "Cannot talk to the Docker daemon. Is it running, and is your user in the 'docker' group?"
        ok "docker daemon reachable"
    fi
    return 0
}

# --- 1. source repositories ---------------------------------------------

# find_existing <dir>
#
# Sets FOUND_PATH to a usable existing checkout and returns 0, or returns 1
# when none exists. Looks for the exact name first, then any case variant:
# `hacktricks` is the upstream slug, but a checkout named `HackTricks` is
# the same repository and must not be cloned again.
find_existing() {
    local dir=$1
    local candidate=""
    FOUND_PATH=""

    if [[ -d "${SOURCE_ROOT}/${dir}" ]]; then
        FOUND_PATH="${SOURCE_ROOT}/${dir}"
        return 0
    fi

    # find is unavoidable (case-insensitive directory match); sort makes the
    # pick deterministic; `read` takes the first line in the current shell,
    # so there is no `head` fork and no lost-scope subshell. `|| true` keeps
    # an empty result (read hits EOF, exit 1) from tripping set -e.
    read -r candidate < <(
        find "${SOURCE_ROOT}" -maxdepth 1 -mindepth 1 -type d \
            -iname "${dir}" 2>/dev/null | sort
    ) || true

    if [[ -n "${candidate}" ]]; then
        FOUND_PATH="${candidate}"
        return 0
    fi
    return 1
}

# verify_remote <path> <url> <dir>
#
# Warn when a directory exists under the expected name but is a checkout of
# something else — cloning over it is not an option, so say so rather than
# silently ingesting the wrong tree.
verify_remote() {
    local path=$1 url=$2 dir=$3 origin expected actual
    [[ -d "${path}/.git" ]] || return 0
    origin=$(git -C "${path}" remote get-url origin 2>/dev/null) || return 0
    expected=${url##*/}; expected=${expected%.git}
    actual=${origin##*[:/]}; actual=${actual%.git}
    # Compare repo names case-insensitively without a `tr` subshell.
    # nocasematch is a bash 3.1+ shopt, so macOS's bash 3.2 is fine.
    shopt -s nocasematch
    [[ "${actual}" == "${expected}" ]] \
        || warn "${dir}: existing checkout's origin is '${origin}', expected ${expected}"
    shopt -u nocasematch
    return 0
}

# clone_source "ENV_VAR|dir|url" <required>
clone_source() {
    local spec=$1 required=$2
    local var dir url target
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
    if find_existing "${dir}"; then
        if [[ "${FOUND_PATH}" == "${SOURCE_ROOT}/${dir}" ]]; then
            skip "${dir}: already present (left untouched)"
        else
            # Same repository, different capitalisation. Use it as-is and
            # tell ingest where it is, rather than fetching a duplicate.
            skip "${dir}: found as '${FOUND_PATH##*/}' — using it via ${var}"
            RESOLVED_ENV+=("${var}=${FOUND_PATH}")
        fi
        verify_remote "${FOUND_PATH}" "${url}" "${dir}"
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
    return 0
}

get_sources() {
    step "Source repositories  (${SOURCE_ROOT})"
    local spec
    for spec in "${PUBLIC_SOURCES[@]}";  do clone_source "${spec}" 1; done
    for spec in "${PRIVATE_SOURCES[@]}"; do clone_source "${spec}" 0; done
    return 0
}

# --- 2. python environment and content ----------------------------------

setup_python_env() {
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
    return 0
}

generate_content() {
    local py="${REPO_ROOT}/.venv/bin/python"

    step "Generating content/"
    if (( ${#RESOLVED_ENV[@]} )); then
        printf '    using %s\n' "${RESOLVED_ENV[@]}"
    fi
    # ${arr[@]+"${arr[@]}"} so an empty array is not an unbound-variable
    # error under `set -u`. The ( cd … && … ) grouping isolates the cd — a
    # deliberate subshell, not a string-op fork.
    ( cd "${REPO_ROOT}" \
        && env ${RESOLVED_ENV[@]+"${RESOLVED_ENV[@]}"} "${py}" ingest.py )

    # Count the generated entries in-shell: find is unavoidable, but the
    # read loop replaces a `| wc -l` fork (the 3.2-safe form of the guide's
    # mapfile pattern) and keeps the counter in the current shell.
    local n=0
    while IFS= read -r _; do
        (( n += 1 ))
    done < <(find "${REPO_ROOT}/content/entries" -name '*.yaml' 2>/dev/null)
    (( n > 0 )) || die "ingest produced no entries — check the warnings above."
    ok "${n} entries in content/"
    return 0
}

# --- 3. container --------------------------------------------------------

start_container() {
    step "Building the image and starting it"
    ( cd "${REPO_ROOT}" && PORT="${PORT}" docker compose up --build -d )
    return 0
}

wait_for_health() {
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

report_no_docker() {
    step "Done (--no-docker)"
    printf '    Start it with: docker compose up --build -d\n\n'
    return 0
}

# --- main ----------------------------------------------------------------

main() {
    init_colors
    parse_args "$@"
    resolve_paths
    check_prereqs
    get_sources
    setup_python_env
    generate_content
    if (( DO_DOCKER )); then
        start_container
        wait_for_health
    else
        report_no_docker
    fi
}

main "$@"
