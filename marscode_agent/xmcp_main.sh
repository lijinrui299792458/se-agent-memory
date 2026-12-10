#!/bin/bash

trap 'echo "Interrupted!"; exit 130' SIGINT

#echo SLEEPING
#sleep 12h

#INSTANCE_ID=django__django-13590,sphinx-doc__sphinx-11510 \
#LLM_CACHE_KEY="" \
#TRAJ_ANALYSIS='{"mode":"ours", "model":"openai_qwen3-235b-a22b-instruct-2507"}' \
#python3 swebench_main.py \
#  --benchmark "swebench-verified-appr100" \
#  --log_path "../out_llm_qwen3/log" \
#  --patches_path "../out_llm_qwen3/patch" \
#  --output_path "../out_llm_qwen3/output"

while IFS=\| read -r out_name benchmark arg_json
do
  echo "=== name=$out_name benchmark=$benchmark arg=$arg_json"

  if [[ "$out_name" = "" ]]; then
    #echo NOTHING.
    continue
  fi

  if [[ "$out_name" =~ ^# ]]; then
    #echo SKIP.
    continue
  fi

  echo "$out_name" > /tmp/xmcp_current_running_exp.txt
  ~/notify "EXP RUNNING:"$'\n'"name=$out_name"$'\n'"benchmark=$benchmark"$'\n'"arg=$arg_json"

  LLM_CACHE_KEY="" \
  TRAJ_ANALYSIS="$arg_json" \
  python3 swebench_main.py \
    --benchmark "$benchmark" \
    --log_path "../out_$out_name/log" \
    --patches_path "../out_$out_name/patch" \
    --output_path "../out_$out_name/output"

  ./clean_docker.sh

done < xmcp_main_args.txt

echo "=== FINISHED"

rm /tmp/xmcp_current_running_exp.txt
~/notify EXP FINISHED

date
