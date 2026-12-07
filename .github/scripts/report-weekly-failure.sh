#!/usr/bin/env bash
# Records a failed weekly check as one open issue per label, so a broken week does not open an issue a run.
# Usage: report-weekly-failure.sh <label> <issue title> <issue body>. Needs GH_TOKEN, and RUN_URL for the failed run.
set -euo pipefail

label=$1
title=$2
body=$3

gh label create "$label" --color D93F0B --description "The weekly check on the newest Anki failed" 2>/dev/null || true
open=$(gh issue list --label "$label" --state open --json number --jq '.[0].number')
if [ -n "$open" ]; then
  gh issue comment "$open" --body "Failed again: $RUN_URL"
else
  gh issue create --label "$label" --title "$title" --body "$body: $RUN_URL"
fi
