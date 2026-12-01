#!/bin/sh
# Scan text for sensitive data. Used by the pre-commit hook (staged changes) and CI (whole tree).
# Usage: scripts/check-sensitive.sh staged|all
# Extra patterns (company domains, internal names...) go in .sensitive-patterns (git-ignored, one
# extended regex per line) so they are never published.
mode=${1:-staged}
if [ "$mode" = "staged" ]; then
  files=$(git diff --cached --name-only --diff-filter=ACM)
  show() { git show ":$1" 2>/dev/null; }
else
  files=$(git ls-files)
  show() { cat "$1"; }
fi
generic='-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}|(password|passwd|secret|api[_-]?key|token)[[:space:]]*[:=][[:space:]]*["'"'"']?[A-Za-z0-9/+_.-]{8,}|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'
allowed='users\.noreply\.github\.com|noreply@(github|anthropic)\.com|@example\.(com|org)|@v[0-9]+$'
fail=0
for f in $files; do
  case "$f" in scripts/check-sensitive.sh|.sensitive-patterns) continue;; esac
  hits=$(show "$f" | grep -nEi -e "$generic" | grep -Evi "$allowed")
  if [ -f .sensitive-patterns ]; then
    extra=$(show "$f" | grep -nEif .sensitive-patterns)
    hits="$hits$extra"
  fi
  if [ -n "$hits" ]; then echo "Possible sensitive data in $f:"; echo "$hits" | sed 's/^/  /'; fail=1; fi
done
[ $fail -eq 1 ] && echo "Remove it, or ask in the PR if it is a false positive. See CONTRIBUTING.md." 
exit $fail
