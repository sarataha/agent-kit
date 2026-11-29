#!/usr/bin/env bash
# Stop: run the active build's acceptance tests; block the stop once if they fail.
# The session record lives outside the checkout and is registered by the workflow.
input=$(cat)
sid=$(jq -r '.session_id // empty' <<<"$input")
[[ "$sid" =~ ^[a-zA-Z0-9_-]+$ ]] || exit 0
record="$HOME/.claude/ship-sessions/$sid.json"
[ -f "$record" ] || exit 0
# Read once so a concurrent rebind cannot mix the root and command.
state=$(cat "$record") || exit 2
root=$(jq -er '.root' <<<"$state") || exit 2
branch=$(jq -er '.branch' <<<"$state") || exit 2
cmd=$(jq -er '.cmd' <<<"$state") || exit 2
[ -f "$root/.claude/ship-acceptance.json" ] || exit 0
current=$(git -C "$root" symbolic-ref -q HEAD || git -C "$root" rev-parse HEAD) || exit 2
[ "$current" = "$branch" ] || exit 0
again=$(jq -r '.stop_hook_active // false' <<<"$input")

out=$(cd "$root" && bash -c "$cmd" 2>&1) && exit 0
# Already blocked once this turn: let it stop, but say so.
if [ "$again" = "true" ]; then
  jq -n --arg r "$root" '{systemMessage: ("Acceptance tests still failing in " + $r + ".")}'
  exit 0
fi
printf 'Acceptance tests failing in %s (%s):\n%s\n' "$root" "$cmd" "$(tail -n 40 <<<"$out")" >&2
exit 2
