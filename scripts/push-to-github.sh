#!/usr/bin/env bash
# Push Night OS repo to GitHub and trigger ISO build.
# Usage: ./scripts/push-to-github.sh <github_user> <repo_name> <token>
# Token needs scope: repo (and workflow if you want dispatch).
set -euo pipefail

USER_NAME="${1:-}"
REPO="${2:-night-os}"
TOKEN="${3:-}"

if [[ -z "$USER_NAME" || -z "$TOKEN" ]]; then
  echo "Usage: $0 <github_user> <repo_name> <github_token>"
  echo "Example: $0 myuser night-os ghp_xxxxxxxxxxxxxxxxxxxx"
  exit 1
fi

cd "$(dirname "$0")/.."

# remote
if git remote get-url origin >/dev/null 2>&1; then
  git remote set-url origin "https://${USER_NAME}:${TOKEN}@github.com/${USER_NAME}/${REPO}.git"
else
  git remote add origin "https://${USER_NAME}:${TOKEN}@github.com/${USER_NAME}/${REPO}.git"
fi

git branch -M main
git push -u origin main

echo
echo "Pushed. Triggering workflow..."
# trigger workflow_dispatch
curl -sS -X POST \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  "https://api.github.com/repos/${USER_NAME}/${REPO}/actions/workflows/build-iso.yml/dispatches" \
  -d '{"ref":"main"}' && echo "Workflow dispatch sent."

echo
echo "Check build: https://github.com/${USER_NAME}/${REPO}/actions"
echo "ISO artifact will appear in the successful run (Artifacts -> nightos-iso)."
