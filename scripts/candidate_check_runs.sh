#!/usr/bin/env bash
# Shared read-only CI query. Fail closed on incomplete or inconsistent pages.
candidate_check_runs() (
  set -o pipefail
  gh api --paginate -H 'Accept: application/vnd.github+json' "repos/$1/commits/$2/check-runs?per_page=100&filter=latest" | jq -ces --arg sha "$2" '
    if length == 0 or any(.[]; (.total_count | type) != "number" or (.check_runs | type) != "array") then error("invalid check pages") else . end
    | .[0].total_count as $total
    | if any(.[]; .total_count != $total) then error("check count changed") else [.[].check_runs[]] end
    | if length != $total or any(.[]; (.id | type) != "number" or .head_sha != $sha) or (map(.id) | unique | length) != $total then error("incomplete or inconsistent check pages") else {check_runs: .} end'
)

candidate_check_state() {
  jq -r --arg name "$1" '[.check_runs[] | select(.name == $name)] | if length == 0 then "missing" elif any(.[]; .status == "completed" and (.conclusion == "failure" or .conclusion == "cancelled" or .conclusion == "timed_out" or .conclusion == "action_required" or .conclusion == "stale" or .conclusion == "skipped" or .conclusion == "neutral" or .conclusion == "startup_failure")) then "failure" elif all(.[]; .status == "completed" and .conclusion == "success") then "success" else "pending" end'
}
