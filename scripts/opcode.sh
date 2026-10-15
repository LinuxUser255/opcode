#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Opcode control menu: one place to set up, update, and watch the app.
#
#   ./scripts/opcode.sh
#
# A menu-driven front over the Makefile. Every real action is delegated
# to a tested tool — setup.sh, resync.py (via `make`), and docker compose
# — so this script holds no pull, sync, or build logic of its own. That
# matters: the pull rules (fast-forward only, never over local work, only
# from the registered GitLab remote for HTB-Scripts and the Web Security
# Academy series) live in ingestion/upstream.py and are tested there. A
# second copy here would be a third place to drift, so there is none.
#
# What the menu adds over the raw targets:
#   * Update runs re-sync and the image rebuild as one step, because a
#     re-sync that is not followed by `docker compose up --build -d`
#     leaves the running container serving the old content/ snapshot
#     (content/ is COPYed into the image, not bind-mounted). That seam is
#     exactly how a fresh sibling repo can look ingested yet be invisible
#     in search.
#   * Status compares what the running app can actually search (its
#     SQLite row count) against the entries on disk, and names the "app
#     is behind" case in one line.
#   * After a re-sync, it offers to commit the regenerated content/ and
#     TODO.md — on dev, never on main, per the branching workflow.
#
# Bash style: follows documentation/no-subshell-reference-guide.md —
# string and path work uses parameter expansion rather than an
# `$(echo | cut/sed/tr)` fork, every function that can end on a test
# carries an explicit `return 0`, `local` is never assigned from a
# command substitution on the same line, and each function has one
# responsibility with `main` as the only orchestrator. Function bodies
# are indented 4 spaces. It stays runnable on macOS's stock bash 3.2, so
# the guide's bash-4-only patterns (mapfile, ${v^^}/${v,,}) are not used.

set -euo pipefail

# --- configuration -------------------------------------------------------

PORT=${PORT:-8775}

# Resolved by resolve_paths().
SCRIPT_DIR=""
REPO_ROOT=""

# Set by the read-only probes so callers avoid re-running them.
HEALTH_PAYLOAD=""
SERVED_COUNT="?"
DISK_COUNT=0

# Colour escapes. Empty by default so the output helpers are safe under
# `set -u` before init_colors runs; populated there when stdout is a tty.
B=""
R=""
GRN=""
YLW=""
RED=""

# --- output helpers ------------------------------------------------------

step() { printf '\n%s==> %s%s\n' "${B}" "$*" "${R}"; }
ok()   { printf '    %s/%s %s\n' "${GRN}" "${R}" "$*"; }
skip() { printf '    %s.%s %s\n' "${YLW}" "${R}" "$*"; }
info() { printf '    %si%s %s\n' "${B}" "${R}" "$*"; }
warn() { printf '    %s!%s %s\n' "${YLW}" "${R}" "$*" >&2; }
die()  { printf '\n%serror:%s %s\n' "${RED}" "${R}" "$*" >&2; exit 1; }

# --- setup: colours, paths, prerequisites --------------------------------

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

resolve_paths() {
    # cd+pwd canonicalises to an absolute path — an unavoidable subshell
    # the guide explicitly allows. dirname (not ${BASH_SOURCE%/*}) so a
    # bare-name invocation with no slash still resolves to ".".
    SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
    REPO_ROOT=$(cd -- "${SCRIPT_DIR}/.." && pwd)
    return 0
}

# resolve_port: a published TCP port is 1-65535. An inherited PORT of 0,
# empty, or non-numeric (a polluted shell environment, seen in the wild)
# would make every health probe hit the wrong place, so fall back to the
# documented default and say so rather than reporting the app down.
resolve_port() {
    case "${PORT}" in
        '' | *[!0-9]*) PORT=8775 ;;
    esac
    if (( PORT < 1 || PORT > 65535 )); then
        info "PORT=${PORT} is not a usable port; using 8775"
        PORT=8775
    fi
    return 0
}

check_prereqs() {
    command -v git    >/dev/null || die "git is not installed."
    command -v docker >/dev/null || die "docker is not installed."
    command -v make   >/dev/null \
        || die "make is not installed; the menu drives the Makefile targets."
    docker compose version >/dev/null 2>&1 \
        || die "Docker Compose v2 ('docker compose') is required."
    [[ -f "${REPO_ROOT}/Makefile" ]] \
        || die "cannot find the Opcode Makefile at ${REPO_ROOT}."
    command -v curl >/dev/null \
        || warn "curl not found — Status cannot probe the app's health endpoint."
    return 0
}

require_venv() {
    [[ -x "${REPO_ROOT}/.venv/bin/python" ]] && return 0
    warn "no Python environment yet (.venv missing). Choose First-time setup first."
    return 1
}

# --- read-only probes ----------------------------------------------------

# app_up: single probe, no waiting. Sets HEALTH_PAYLOAD on success.
app_up() {
    HEALTH_PAYLOAD=$(curl -fsS "http://localhost:${PORT}/health" 2>/dev/null) \
        || return 1
    return 0
}

# app_wait_healthy: poll the health endpoint for up to 30s after a restart.
app_wait_healthy() {
    local waited=0
    while (( waited < 30 )); do
        if app_up; then
            return 0
        fi
        sleep 1
        (( waited += 1 ))
    done
    return 1
}

# disk_entry_count: entries in content/ on disk. The read loop replaces a
# `| wc -l` fork (the 3.2-safe form of the guide's mapfile pattern) and
# keeps the counter in the current shell.
disk_entry_count() {
    local n=0
    while IFS= read -r _; do
        (( n += 1 ))
    done < <(find "${REPO_ROOT}/content/entries" -name '*.yaml' 2>/dev/null)
    DISK_COUNT=$n
    return 0
}

# served_count: entries the running app reports it can search. The
# /health payload carries the live SQLite row count ({"entries":N,...}),
# so this reflects what boot actually seeded without reaching into the
# container. The regex lives in a variable per the guide's Pattern 8;
# SERVED_COUNT stays "?" when the payload cannot be parsed.
served_count() {
    local re='"entries":([0-9]+)'
    SERVED_COUNT="?"
    [[ "${HEALTH_PAYLOAD}" =~ ${re} ]] && SERVED_COUNT="${BASH_REMATCH[1]}"
    return 0
}

# --- status banner -------------------------------------------------------

show_status() {
    step "Status"
    if app_up; then
        ok "running at http://localhost:${PORT}"
        served_count
        disk_entry_count
        if [[ "${SERVED_COUNT}" == "${DISK_COUNT}" ]]; then
            ok "search is current: ${SERVED_COUNT} entries"
        else
            warn "app is behind: it serves ${SERVED_COUNT} entries, content/ has ${DISK_COUNT} — choose Update"
        fi
    else
        skip "not running on :${PORT} — choose First-time setup, or Update to (re)build"
    fi

    local changes=""
    changes=$(git -C "${REPO_ROOT}" status --porcelain -- content TODO.md 2>/dev/null) \
        || changes=""
    [[ -n "${changes}" ]] \
        && info "content/ has uncommitted changes — Update can commit them"
    return 0
}

# --- actions -------------------------------------------------------------

action_setup() {
    step "First-time setup (clone sources, build content, start the app)"
    ( cd "${REPO_ROOT}" && ./scripts/setup.sh )
    return 0
}

action_pull() {
    require_venv || return 0
    step "Checking the source clones for upstream changes"
    # `make pull` is ingestion.upstream: fast-forward only, never over
    # local work, only from the registered remote. Non-zero means a clone
    # was blocked; the report above names it.
    ( cd "${REPO_ROOT}" && make pull ) \
        || warn "one or more clones were blocked (see the report above)"
    info "If anything was fast-forwarded, choose Update to rebuild the app."
    return 0
}

# do_resync: pull + re-sync content/ via `make resync` (which sets
# DATA_PATH=./data). Returns non-zero only when the operator chooses to
# stop after an error, so Update can abort before rebuilding.
do_resync() {
    step "Pulling upstream and re-syncing content/"
    local rc=0
    ( cd "${REPO_ROOT}" && make resync ) || rc=$?
    if (( rc != 0 )); then
        warn "re-sync exited ${rc}. Exit 1 with a 'blocked' clone line above is expected, and content/ was still synced from disk; a Python traceback is a real error."
        if ! confirm "Continue to rebuild the app anyway?"; then
            skip "update stopped before rebuild"
            return 1
        fi
    fi
    return 0
}

# offer_commit: commit the regenerated content/ and TODO.md, on dev only.
offer_commit() {
    local changes=""
    changes=$(git -C "${REPO_ROOT}" status --porcelain -- content TODO.md)
    if [[ -z "${changes}" ]]; then
        skip "content/ is unchanged — nothing to commit"
        return 0
    fi

    step "Re-sync changed content/"
    ( cd "${REPO_ROOT}" && git status --short -- content TODO.md )
    if ! confirm "Commit these to git?"; then
        skip "left uncommitted — commit them once you have reviewed the diff"
        return 0
    fi

    local branch=""
    branch=$(git -C "${REPO_ROOT}" rev-parse --abbrev-ref HEAD)
    if [[ "${branch}" == "main" ]]; then
        warn "on main — content is committed on dev, never on main"
        if ! confirm "Switch to dev now?"; then
            skip "commit skipped (still on main)"
            return 0
        fi
        switch_to_dev
    fi

    local today=""
    today=$(date +%F)
    git -C "${REPO_ROOT}" add -- content TODO.md
    git -C "${REPO_ROOT}" commit -q -m "content: re-sync from upstream (${today})"
    branch=$(git -C "${REPO_ROOT}" rev-parse --abbrev-ref HEAD)
    ok "committed on ${branch}"
    return 0
}

# switch_to_dev: check out dev, creating it from the current branch if it
# does not exist yet, per the branching workflow in AGENTS.md.
switch_to_dev() {
    if git -C "${REPO_ROOT}" rev-parse --verify --quiet dev >/dev/null; then
        git -C "${REPO_ROOT}" checkout -q dev
    else
        git -C "${REPO_ROOT}" checkout -q -b dev
    fi
    ok "on dev"
    return 0
}

do_rebuild() {
    step "Rebuilding the image and restarting"
    ( cd "${REPO_ROOT}" && PORT="${PORT}" docker compose up --build -d )
    return 0
}

verify_sync() {
    step "Verifying the app matches content/"
    if ! app_wait_healthy; then
        warn "app did not answer on :${PORT} within 30s — check Follow logs"
        return 0
    fi
    served_count
    disk_entry_count
    if [[ "${SERVED_COUNT}" == "${DISK_COUNT}" ]]; then
        ok "in sync: ${SERVED_COUNT} entries searchable at http://localhost:${PORT}"
    else
        warn "app serves ${SERVED_COUNT} entries but content/ has ${DISK_COUNT} — it may still be starting; re-check with Status"
    fi
    return 0
}

action_update() {
    require_venv || return 0
    do_resync || return 0
    offer_commit
    do_rebuild
    verify_sync
    return 0
}

action_logs() {
    step "Following logs — press Ctrl-C to return to the menu"
    # A non-empty INT handler keeps Ctrl-C from killing the menu: the
    # trapped parent survives and runs the handler, while `docker compose`
    # (an exec'd child) gets the default disposition and stops as normal.
    # An empty trap ('') would instead make the child un-interruptible.
    trap 'printf "\n"' INT
    ( cd "${REPO_ROOT}" && make logs ) || true
    trap - INT
    return 0
}

action_stop() {
    step "Stopping the app (the app-data volume is kept)"
    ( cd "${REPO_ROOT}" && make down )
    return 0
}

# --- menu ----------------------------------------------------------------

# confirm: ask a yes/no question. Deliberately returns the answer as its
# exit status, so it is always called as `if confirm ...`; set -e does not
# fire on a command used as an if-condition.
confirm() {
    local reply=""
    printf '%s [y/N] ' "$1"
    read -r reply || true
    case "${reply}" in
        [yY] | [yY][eE][sS]) return 0 ;;
        *) return 1 ;;
    esac
}

pause() {
    printf '\n%spress Enter to continue%s' "${YLW}" "${R}"
    read -r _ || true
    printf '\n'
    return 0
}

show_menu() {
    printf '\n%sOpcode%s - what would you like to do?\n' "${B}" "${R}"
    printf '  1) First-time setup           (clone sources, build, start)\n'
    printf '  2) Check for upstream updates (pull clones, fast-forward only)\n'
    printf '  3) Update                     (re-sync content, rebuild, restart)\n'
    printf '  4) Status\n'
    printf '  5) Follow logs\n'
    printf '  6) Stop the app\n'
    printf '  q) Quit\n'
    printf '%sselect:%s ' "${B}" "${R}"
    return 0
}

# --- main ----------------------------------------------------------------

main() {
    init_colors
    resolve_paths
    resolve_port
    check_prereqs
    show_status

    local choice=""
    while true; do
        show_menu
        read -r choice || break
        case "${choice}" in
            1) action_setup ;;
            2) action_pull ;;
            3) action_update ;;
            4) show_status ;;
            5) action_logs ;;
            6) action_stop ;;
            q | Q) break ;;
            *) warn "pick 1-6 or q" ;;
        esac
        pause
    done
    printf '\nbye.\n'
    return 0
}

main "$@"
