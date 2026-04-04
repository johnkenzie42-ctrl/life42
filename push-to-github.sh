#!/bin/bash
TOKEN="$1"
if [ -z "$TOKEN" ]; then
  echo "Usage: bash push-to-github.sh YOUR_GITHUB_TOKEN"
  exit 1
fi

REPO="https://${TOKEN}@github.com/johnkenzie42-ctrl/life42.git"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "==> Cleaning up old .git..."
rm -rf .git

echo "==> Initialising git..."
git init -b main
git config user.name  "johnkenzie42-ctrl"
git config user.email "johnkenzie42@gmail.com"

echo "==> Staging all files..."
git add .
git status --short

echo "==> Committing..."
git commit -m "Initial commit — ClarityMap web app"

echo "==> Pushing to GitHub (force)..."
git remote add origin "$REPO"
git push --force -u origin main

echo ""
echo "Done! Check https://github.com/johnkenzie42-ctrl/life42"
