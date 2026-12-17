#!/usr/bin/env bash
# Run a single build stage with measured cache statistics, even on failure.
set -euo pipefail
stage=$1; shift
case "$stage" in gki|soc|tp|oplus|extra|vendor|display|bootimg|ksulkm) ;; *) exit 2;; esac
: "${CCACHE_DIR:?}" "${CCACHE_MAXSIZE:?}"
mkdir -p "$CCACHE_DIR" out/charon-cache
export CCACHE_COMPILERCHECK=content
export CCACHE_SLOPPINESS=
ccache -z
ccache --show-config > "out/charon-cache/$stage.config.txt"
rc=0
/usr/bin/time -v -o "out/charon-cache/$stage.time.txt" "$@" || rc=$?
ccache -s | tee "out/charon-cache/$stage.stats.txt"
printf '%s\t%s\n' "$stage" "$rc" >> out/charon-cache/stages.tsv
exit "$rc"
