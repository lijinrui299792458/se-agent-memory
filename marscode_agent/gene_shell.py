import os
import json

# with open("../fl_bad_cases.txt", "r") as file:
#     case_ids = file.readlines()
#     case_ids = [case_id.strip() for case_id in case_ids]

# with open("run_instance_batch.sh", "w") as file:
#     for case_id in case_ids:
#         if "django" in case_id:
#             continue
#         cmd = f"""
# python3 -u run_instance.py \\
#   --instances_path "$HOME/mnt/experiments/data/swebench-verified.json" \\
#   --log_path "$HOME/exp/20241120_verified_reflector/log" \\
#   --instance_id "{case_id}" \\
#   --patches_path "$HOME/exp/20241120_verified_reflector/patch" \\
#   > $HOME/exp/20241120_verified_reflector/output/{case_id}.log 2>&1
# """
#         file.write(cmd)



with open(os.path.expanduser("~/mnt/experiments/data/swebench-verified-filterd_1.json"), "r") as file:
    content = json.load(file)
    case_ids = [factor["instance_id"] for factor in content]
print(case_ids)

# with open("$HOME/exp/20241120_verified_bad_cases/failed_cases.txt", "r") as file:
#     case_ids = file.readlines()
#     case_ids = [line.strip() for line in case_ids]

count = 1
with open("run_instance_bad_cases.sh", "w") as file:
    cmds = []
    for case_id in case_ids:
        cmd = f"""
python3 -u run_instance.py \\
  --instances_path "$HOME/mnt/experiments/data/swebench-verified.json" \\
  --log_path "$HOME/exp/20241202_verified_bad_cases/log" \\
  --instance_id "{case_id}" \\
  --patches_path "$HOME/exp/20241202_verified_bad_cases/patch" \\
  > $HOME/exp/20241202_verified_bad_cases/output/{case_id}.log 2>&1 &
"""
        file.write(cmd)
        if count % 3 == 0:
            file.write("wait\n")
        count += 1

