#!/bin/sh
# Run every check and print one summary line; exit 0 only if all pass. Commit only when it prints "check.sh: OK".
# Checks: records valid (check_records.py); saved files match data/captures.jsonl (captures.py verify); index and
# facts sheet rebuilt; key points quote their saved copy word for word (points.py check), conflicts and open questions are well formed (questions.py check); requirements and commitments rest on key points (tracker.py check); coded datasets match their coders' files (coding.py check); audit verdicts are well formed (audit.py check); facts follow the evidence rules (facts.py check); every paragraph of a topic page cites a fact or key point (topics.py check); numbers and quotations in reports and topic pages are found in facts (check_reports.py); Markdown links and tables (check_docs.py);
# regression tests (test.sh). Search is measured against queries/eval.jsonl (eval_search.py). Personal details in tracked files are counted, not failed (privacy_scan.py).
set -u
cd "$(dirname "$0")/.." || exit 1
status=OK
say() { printf 'check.sh: %s ...\n' "$1" >&2; }
num() { printf '%s\n' "$1" | sed -n "s/^$2: \([0-9]*\).*/\1/p" | tail -1; }

say "records, captures, index"
recs=$(python3 -I tools/check_records.py 2>&1) || { status=FAIL; printf '%s\n' "$recs"; }
caps=$(python3 -I tools/captures.py verify 2>&1) || { status=FAIL; printf '%s\n' "$caps"; }
if [ "$status" = OK ]; then
    idx=$(python3 -I tools/build_index.py 2>&1) || { status=FAIL; printf '%s\n' "$idx"; }
    python3 -I tools/facts.py build >/dev/null 2>&1
fi
say "points, questions, topics, facts, reports, docs"
points=$(python3 -I tools/points.py check 2>&1) || { status=FAIL; printf '%s\n' "$points"; }
quest=$(python3 -I tools/questions.py check 2>&1) || { status=FAIL; printf '%s\n' "$quest"; }
reqs=$(python3 -I tools/tracker.py check 2>&1) || { status=FAIL; printf '%s\n' "$reqs"; }
coded=$(python3 -I tools/coding.py check 2>&1) || { status=FAIL; printf '%s\n' "$coded"; }
audits=$(python3 -I tools/audit.py check 2>&1) || { status=FAIL; printf '%s\n' "$audits"; }
topics=$(python3 -I tools/topics.py check 2>&1) || { status=FAIL; printf '%s\n' "$topics"; }
facts=$(python3 -I tools/facts.py check 2>&1) || { status=FAIL; printf '%s\n' "$facts"; }
lint=$(python3 -I tools/check_reports.py 2>&1) || { status=FAIL; printf '%s\n' "$lint"; }
docs=$(python3 -I tools/check_docs.py 2>&1) || { status=FAIL; printf '%s\n' "$docs"; }
say "regression tests"
tests=$(tools/test.sh 2>&1) || { status=FAIL; printf '%s\n' "$tests"; }
local_line=""
if [ -x tools/check-local.sh ]; then        # the archive's own extra checks; not part of the template
    say "tools/check-local.sh"
    loc=$(tools/check-local.sh 2>&1) && local_line=" | local checks OK" || { status=FAIL; local_line=" | local checks FAIL"; printf '%s\n' "$loc"; }
fi
priv=$(python3 -I tools/privacy_scan.py 2>&1)
evalr=$(python3 -I tools/eval_search.py --quiet 2>/dev/null | sed -n 's/^SEARCH EVAL: //p')   # a measurement, never a failure
case "$evalr" in *"questions 0") evalr="no questions yet (add some to queries/eval.jsonl)";; esac

echo "check.sh: $status | record problems $(num "$recs" 'RECORD PROBLEMS') | captures $(printf '%s\n' "$caps" | sed -n 's/^CAPTURES: //p') | point problems $(num "$points" 'POINT PROBLEMS') (stale $(num "$points" 'STALE POINTS')) | question problems $(num "$quest" 'QUESTION PROBLEMS') | requirement problems $(num "$reqs" 'REQUIREMENT PROBLEMS') | coding problems $(num "$coded" 'CODING PROBLEMS') | audit problems $(num "$audits" 'AUDIT PROBLEMS') | fact problems $(num "$facts" 'FACT PROBLEMS') (warnings $(num "$facts" 'FACT WARNINGS')) | topic problems $(num "$topics" 'TOPIC PROBLEMS') (warnings $(num "$topics" 'TOPIC WARNINGS')) | report problems $(num "$lint" 'REPORT PROBLEMS') (warnings $(num "$lint" 'REPORT WARNINGS')) | doc problems $(num "$docs" 'DOC PROBLEMS') | tests $(printf '%s\n' "$tests" | sed -n 's/^TESTS: //p') | personal hits $(num "$priv" 'PERSONAL HITS') | search eval ${evalr:-none}$local_line"
[ "$status" = OK ]
