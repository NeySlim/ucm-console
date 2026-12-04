#!/usr/bin/env bash
# Says which UCM versions a bench run played, from its log (the `instances:` line of bench.sh), for the job summary.
# Usage: bench-summary.sh <bench.log> [what the plan's dev instance ran, default: 3.5 (published)]
set -u
LOG=${1:?usage: bench-summary.sh <bench.log> [dev image]}
DEV=${2:-3.5 (published image)}
line=$(grep -m1 'instances: ' "$LOG" 2>/dev/null | sed 's/^.*instances: //')
echo "### UCM versions played by the bench"
if [ -z "$line" ]; then echo "The bench did not get as far as starting its instances."; exit 0; fi
echo
echo "Instances (name=image/database): ${line//dev\//$DEV/}"
echo
echo "Recent generation (UCM 3.5 and later): played through the dev instance on $DEV."
echo "Legacy generation (3.1 to 3.4) and the refused 3.0: played by their instances, pulled by the digests of scripts/bench/images.lock."
