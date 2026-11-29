#!/usr/bin/env bash
# Bind the independently established acceptance command to this Claude session.
set -euo pipefail
sid=${CLAUDE_CODE_SESSION_ID:-}
[[ "$sid" =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Missing or invalid Claude session ID' >&2; exit 2; }
root=$(git -C "${2:?worktree required}" rev-parse --show-toplevel)
dir="$HOME/.claude/ship-sessions"
record="$dir/$sid.json"
case "$1" in
  start)
    cmd=${3:?acceptance command required}
    umask 077
    mkdir -p "$dir"
    tmp=$(mktemp "$dir/.session.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    branch=$(git -C "$root" symbolic-ref -q HEAD || git -C "$root" rev-parse HEAD)
    jq -n --arg root "$root" --arg branch "$branch" --arg cmd "$cmd" '{root:$root, branch:$branch, cmd:$cmd}' > "$tmp"
    mv "$tmp" "$record"
    ;;
  clear)
    if [ -f "$record" ] && [ "$(jq -r .root "$record")" = "$root" ]; then rm -f "$record"; fi
    ;;
  *) echo 'Expected start or clear' >&2; exit 2 ;;
esac
