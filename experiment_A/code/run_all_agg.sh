#!/bin/bash
# Outcome-blind builds for PROTOCOL_A_v1. Prints counts only.
cd .
P=.venv/bin/python
months() { local s=""; for y in $1; do for m in 01 02 03 04 05 06 07 08 09 10 11 12; do s="$s $y-$m"; done; done; echo $s; }
early="2022-11 2022-12 $(months '2023 2024') 2025-01 2025-02 2025-03 2025-04 2025-05 2025-06"
h2="2025-07 2025-08 2025-09 2025-10 2025-11 2025-12"
if [ "$1" = agg ]; then
  MEM=3GB THR=4 BUCKETS=1 $P expA/code/agg_wallet_market.py $early
  MEM=3GB THR=4 BUCKETS=3 $P expA/code/agg_wallet_market.py $h2
  echo AGG_DONE
else
  MEM=3GB THR=4 BUCKETS=1 $P expA/code/entry_bets.py stage1 $early
  MEM=3GB THR=4 BUCKETS=2 $P expA/code/entry_bets.py stage1 $h2
  MEM=3GB THR=4 BUCKETS=4 $P expA/code/entry_bets.py stage1 2026-01 2026-02 2026-03
  MEM=5GB THR=6 $P expA/code/entry_bets.py stage2
  echo ENTRY_DONE
fi
