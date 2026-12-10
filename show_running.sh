#!/bin/bash
cur_running=out_$(cat /tmp/xmcp_current_running_exp.txt)
if [[ "$cur_running" = "out_" ]]; then
  echo NOT RUNNING.
  exit
fi
cd $cur_running

output_ids=$(find output -type f -name 'task_*.log' | sed -E 's|.*/task_([^.]+)\.log|\1|')
log_ids=$(find log -type f -name '*.json' | sed -E 's|.*/([^.]+)_[0-9]+\.json|\1|')

output_ids_sorted=$(echo "$output_ids" | sort | uniq)
log_ids_sorted=$(echo "$log_ids" | sort | uniq)

echo [ "$cur_running" @ $(date --iso-8601=seconds) ] Finished: $(echo "$log_ids" | wc -l) / $(echo "$output_ids" | wc -l). Running:

files=$(comm -23 <(echo "$output_ids_sorted") <(echo "$log_ids_sorted"))

printf "output/task_%s.log\n" $files | xargs ls -lh --time=birth
#printf "output/task_%s.log\n" $files | xargs ls -lh

printf "output/task_%s.log\n" $files | xargs tail -n 1 -q -f
#multitail -N 1 -Q 1 'output/task_*.log' -D