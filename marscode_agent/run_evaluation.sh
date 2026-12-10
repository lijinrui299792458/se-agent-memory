# python3 swebench_main.py \
#   --instances_path "/mnt/experiments/data/swebench-verified.json" \
#   --log_path "./marscode_agent/experiments/meta_test_0410_sequential_thinking/log" \
#   --patches_path "./marscode_agent/experiments/meta_test_0410_sequential_thinking/patch" \
#   --output_path "./marscode_agent/experiments/meta_test_0410_sequential_thinking/output"

# python3 swebench_main.py \
#   --instances_path "/mnt/experiments/data/swebench-verified.json" \
#   --log_path "./marscode_agent/experiments/meta_test_0412/log" \
#   --patches_path "./marscode_agent/experiments/meta_test_0412/patch" \
#   --output_path "./marscode_agent/experiments/meta_test_0412/output"
python3 swebench_main.py \
  --instances_path "/mnt/experiments/data/swebench-verified.json" \
  --log_path "$HOME/gemini_evaluation/jarvis_client_gemini/marscode_agent/experiments/0504_thinking_claude/log" \
  --patches_path "$HOME/gemini_evaluation/jarvis_client_gemini/marscode_agent/experiments/0504_thinking_claude/patch" \
  --output_path "$HOME/gemini_evaluation/jarvis_client_gemini/marscode_agent/experiments/0504_thinking_claude/output" \
  --existing_path "$HOME/gemini_evaluation/jarvis_client_gemini/marscode_agent/experiments/0504_thinking_claude/output/20241101_new_claude_marscode-agent-dev/all_preds.jsonl"
