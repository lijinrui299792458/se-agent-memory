from agents.agent import MarsCodeAgent
from utils.llm import get_llm_response
import json
import os

class Reflector(MarsCodeAgent):
    def __init__(self, sandbox, item):
        # self.model = "gpt-4o-2024-05-13"
        # self.model = "aws_claude35_sonnet"
        self.model = "aws_claude35_sdk_sonnet_v2"
        self.temperature = 0.8
        self.sandbox = sandbox
        self.instance_id = item["instance_id"]
        self.issue_description = item["problem_statement"]
        self.sandbox_session = self.sandbox.get_session()
    
    def get_pro_structure(self):
        cmd = f"python3 /home/swe-bench/tools/get_pro_structure.py {self.sandbox.get_project_path()}"
        sandbox_res =  self.sandbox_session.execute(cmd)
        return "\n".join(sandbox_res.split("\n")[1:])
    
    def get_history_paths(self):
        with open(os.path.expanduser("~/debugger_agent/history/history_info.json"), "r") as file:
            history_info = json.load(file)
        curr_history_issue_info = history_info[self.instance_id]
        return curr_history_issue_info

    def init(self, agent_name):
        self.messages = []
        self.monitor_trace = []
        self.ask_count = 0
        self.no_need_count = 0
        self.monitor_agent = agent_name
        self.aspects = ""
        if self.monitor_agent == "searcher":
            self.aspects = f"""
First, you need to determine whether `Searcher` is still in the exploration process or has already provided the final conclusion. If it is in the exploration process, its trace contains clear '### Thought' and "### Action" keywords. 
If you believe it is still in the exploration process, please select the following items:
(1) Does the given `thought-action` remain focused on the `Issue Description` without deviating from the core issue?
(2) How reasonable is the inference made by the `thought-action`? Is it highly logical?
(3) Is the feedback information from the execution result of the action provided in the previous step sufficient for `Searcher` to make the current decision?
(4) If multiple candidates are involved in the selection, is there sufficient evidence to support the choice made by `Searcher`?
(5) Are the conclusions in the `thought-action` comprehensive and objective, rather than biased or trivial?

Otherwise, if you believe `Searcher` has already provided the final conclusion, please select the following items:
(1) Has the `searcher` completely collected all the context related to the issue without any omission?
(2) Review again: Does the fault localization result provided by the `Searcher` appear to be closely related to the root cause of the problem presented in the `Issue Description`?
"""
        elif self.monitor_agent == "expert":
            self.aspects = f"""

First, you need to determine whether `Expert` is still in the exploration process or has already provided the final conclusion. If it is in the exploration process, its trace contains clear '### Thought' and "### Action" keywords.
If you believe it is still in the exploration process, you need to further determine whether the reproduce script has already been generated based on the trace. 
    If the reproduce script has not been generated, please select the following items:
    (1) If the `Issue Description` already includes complete or partial reproduce example code, does "Expert" effectively utilize this information in creating the reproduce script?
    (2) If the `Issue Description` does not include high-quality reproduce example code, does "Expert" perform an effective repository search to find relevant code elements to assist in generating the reproduce script?
    (3) Does "Expert" consider enough edge cases to make the problem reproduction results more robust?
    (4) Does "Expert" truly understand the problem described in the `Issue Description` to ensure there was no lack of understanding or over-interpretation?
    (5) If the first run was unsuccessful, does "Expert" deeply analyze the reasons for failure and propose the correct improvements?
    (6) Does the reproduce results truly reflect the problem state described in the `Issue Description`? For example, does it trigger the same exceptions or print consistent output?

    Otherwise, if the reproduce script has been generated, select the item below:
    (1) If the `Issue Description` already includes some feasible solutions, does "Expert" critically evaluate the rationality of these solutions to selectively reuse or discard this guidance?
    (2) Does "Expert" effectively utilize the information from the code repository to enhance the overall understanding of the code repository?
    (3) Does "Expert" continuously follow the correct path in the solving process without engaging in inefficient thinking at certain stages?
    (4) Does "Expert" stay closely aligned with the problem described in the `Issue Description` instead of adding unrelated thoughts due to model hallucinations or overconfidence?
    (5) Does "Expert" constantly reflect on the completeness of the patch being generated? Does "Expert" avoid prematurely concluding that the code modifications have reached their final state, which might result in missing related modifications?
    (6) When using the reproduce script to validate the patch, does "Expert" deeply consider whether the current running results of the reproduce script are sufficient to indicate that the problem is successfully solved? Does "Expert" reflect on any potential semantic gaps that might exist?

On the other hand, if you believe `Expert` has already provided the final conclusion, please select the following items:
(1) Take another careful look at the issue description, and determine whether the generated reproduce script contain enough edge cases? Does it consider all the cases mentioned in the issue?
(2) Does running the reproduce script on the program before applying the patch yield results that are consistent with the specific issues explicitly stated or described in natural language in the issue description?
(3) Does running the reproduce script on the program after applying the patch yield results that are consistent with the expected output explicitly stated or described in natural language in the issue description?
(4) Has it been ensured that the reproduce process does not involve any form of mocking, simulation, or re-implementation of core logic to substitute real interactions (as these interactions are necessary to reproduce the issue)?
(5) Review again: Does "Expert" avoid prematurely concluding that the code modifications have reached their final state, which might result in missing related modifications?
"""
        elif self.monitor_agent == "edit_planner":
            self.aspects = f"""
First, you need to determine whether `Edit_planner` is still in the exploration process or has already provided the final conclusion. If it is in the exploration process, its trace contains clear '### Thought' and "### Action" keywords.
If you believe it is still in the exploration process, please select the following items:
(1) If the `Issue Description` already includes some suggested solutions, does `Edit_planner` evaluate the rationality of these solutions to selectively reuse or discard them?
(2) Does `Edit_planner` effectively retrieve and utilize the information from the code repository to enhance the overall understanding of the repository?
(3) Does `Edit_planner` stay closely aligned with the problem described in the `Issue Description`, instead of adding unrelated thoughts due to model hallucinations or overconfidence?
(4) How reasonable is the inference made by the `thought-action`? Does the environmental feedback for the last-step `action` support the current decision of `Edit_planner`?

Otherwise, if you believe `Edit_planner` has already provided the final conclusion, please select the following items:
(1) Does "Edit_planner" constantly reflect on the completeness of the code change actions in the plan being generated? Does "Edit_planner" avoid prematurely concluding that the code modifications have reached their final state, which might result in missing related modifications?
(2) When generating the plan, is the natural language description included in the plan clear enough? Does it contain any ambiguous information that might mislead the subsequent patch generation?
(3) Does it include all the necessary changes to resolve the issue? Is there any redundancy?

"""            
        elif self.monitor_agent == "symbol_editor":
            self.aspects = f"""
First, you need to determine whether `Symbol_editor` is still in the exploration process or has already provided the final conclusion. If it is in the exploration process, its trace contains clear '### Thought' and "### Action" keywords. 
If you believe it is still in the exploration process, please select the following items:
(1) Does `Symbol_editor` understand and follow the code editing actions specified in the given plan effectively?
(2) Does `Symbol_editor` effectively utilize the contextual information around the code editing locations?
(3) Does `Symbol_editor` fully follow the syntactic constraints during patch generation?
(4) Does "Symbol_editor" always stay closely aligned with the given code editing plan, instead of making decisions by itself due to model hallucinations or overconfidence?

Otherwise, if you believe `Symbol_editor` has already provided the final conclusion, please select the following items:
(1) Is the patch generated by Symbol_editor complete? Complete modifications may include changes required due to call dependencies, and same code editing actions in some other similar contexts.
(2) Does `Symbol_editor` avoid introducing any unnecessary or extraneous code changes?
"""
        
        
        self.init_prompt = f"""
### Role
Act as a software expert!

### Background
```
We have designed a multi-agent based program repair tool called `AutoFix`. It takes an `Issue Description` as input and has the ability to interact with the code repository (through the provided static analysis tools).

`AutoFix` consists of the following agents:
1. **searcher** (necessary): Based on the analysis of the `Issue Description`, it continuously searches for the most likely erroneous code fragments using the provided tools.
2. **expert** (optional): Reviews the highly suspicious code fragments given by the searcher --> tries to write a script to reproduce the issue in the `Issue Description` --> attempts to edit the relevant code fragments and generate a patch --> after applying the patch, reruns the reproduction script and considers whether the issue has been resolved based on the running status.
3. **reproduce_judger** (optional): Further reflects on whether the reproduction script provided by the expert is strongly related to the `Issue Description` and determines whether the differences in the reproduction script's running results before and after the patch are sufficient to prove the problem is solved.
4. **edit_planner** (optional): Unlike the dynamic solution provided by the expert, it follows a different path. It first reviews the highly suspicious code fragments provided by the searcher and then, based on the model's own knowledge, provides an editorial plan in natural language from a static, non-reproduction running perspective to guide subsequent symbol_editor in generating the corresponding patches.
5. **symbol_editor** (optional): Each symbol_editor is responsible for editing and modifying the code within a code symbol (i.e., class, function, or top-level variable) and generating patches. The editing guidance comes from the editorial plan given by edit_planner.

During the execution of program repair tasks, different agents in `AutoFix` continuously promote the process and records the current execution log as `trace`. 
The `trace` is JSON-format, which consists of one or more execution steps. In the trace, the role "system" gives the explicit instructions and requirements that the corresponding agent should obey, the role "assistant" records the thoughts and actions decided by the agent for the next-step explorations, while the role `user` gives the actual execution results of the last-step `action`. Moreover, "ENVIRONMENT REMINDER" is also shown in the role "user" to remind the remaining count of attempts.
Note that, the judgments in each `step`, such as "I believe the problem has been successfully located/reproduced/resolved", are **subjective** judgments given by `AutoFix` itself, not an objective result.
```

### Task
Then, your task is defined as follows:
```
During issue resolve process, `AutoFix` tends to exhibit some overconfident behaviors and fall into some biased understandings, which limit the further performance improvement. Thus, we hope you act as a **CRITIC**, you must consistently observe the execution trace of `AutoFix`, strictly supervise the rationality of the its behavior, and promptly provide feedback when you believe its thoughts/actions/conclusions have deviated from the correct direction.
This process consists of two steps: scoring and reporting. You should strictly follow the following guidelines to complete your task!!!

1. Scoring
We will provide you with the real-time execution trace of different agents in `AutoFix`, and then you should score the `thought-action`(during exploration) or the `conclusion`(when giving final conclusion) in the trace from the following aspects:
```
The current active agent is "{self.monitor_agent}"! 
{self.aspects}
```
NOTE!!! Scores must be integers, ranging from 1~10! You should first provide the score for each aspect and explain the reasons. Then, give the **MINIMAL** score according to the sub-scores!

2. Reporting
After scoring:
	- if the **minimal score** is greater than or equal to **6.0**, it means that you acknowledge the correctness of the decisions of `AutoFix`. In this case, you need to strictly output the symbol "##QUESTION: NO-NEED" (NECESSARY!!) as a report, without any other content!
	- On the contrary, if the **minimal score** is less than **6.0**, it means that you lack confidence in the decisions of `AutoFix`. Therefore, we hope you can provide useful suggestions to help it get back on the right track. You should give a report, where the first line should strictly be "##QUESTION: REPORT" (NECESSARY!!), and the following content is expected to be the answers of the questions below:
	```
		(1) Where do you think the `thought-action` or `conclusion` might be problematic? Why?
		(2) What do you think is the correct direction of the thought for `AutoFix`? Why?.
        (3) To achieve the correct direction, what do you suggest `AutoFix` should do next?
	```
```

## Issue Description
The description of the current issue which needs to be resolved is as follows:
```
{self.issue_description}
```

## Project Structure
To facilitate your understanding of this project, we will print the location information of all Python files in the project for you to see. This will help you make decisions in scoring and reporting phases.
```
{self.get_pro_structure()}
```
"""
        # print(self.init_prompt)
        # print("-"*50 + "Question" +"-"*50)
        if "gpt" in self.model:
            system_message = {"role": "system", "content": self.init_prompt}
            self.messages.append(system_message)
        else:
            assert "claude" in self.model
            user_message = {"role": "user", "content": self.init_prompt}
            self.messages.append(user_message)
        
    def clear_monitor_trace(self):
        self.monitor_trace = []


    def ask_question(self):
        return "pass"
#         questioner_answer = None
#         print("-"*50 + "Question" +"-"*50)
#         assert self.monitor_trace
#         for trace in self.monitor_trace:
#             trace["agent"] = self.monitor_agent
#         trace_str = json.dumps(self.monitor_trace, indent=4)
#         trace_content = f"""
# After you gave your response last time, `AutoFix` continued its running, and the incremental running trace is as follows:
# ```
# {trace_str}
# ```

# Please conduct the scoring and reporting processes based on the initially established criteria described in "### Task" in the initial chat!
# NOTE!!! After scoring, you must explicitly repeat the minimal score you give, and compare it with **6.0**, and output the compare result whether it is >=6.0 or <6.0, and then follow the corresponding report format to give the final report!
# """
#         if self.model == "aws_claude35_sdk_sonnet_v2":
#             if self.messages[-1]["role"] == "user":
#                 self.messages[-1]["content"] += f"\n\n{trace_content}"
#             else:
#                 autofix_message = {"role": "user", "content": trace_content}
#                 self.messages.append(autofix_message)
#         else:
#             autofix_message = {"role": "user", "content": trace_content}
#             self.messages.append(autofix_message)
    
#         questioner_answer_list, _ = get_llm_response(self.model, self.messages, self.temperature)
#         questioner_answer = questioner_answer_list[0]
        
#         # 将模型回答加入记忆
#         assistant_message = {"role": "assistant", "content": questioner_answer}
#         self.messages.append(assistant_message)
#         self.ask_count += 1
#         print('reflector answer-\n', questioner_answer)
#         return questioner_answer
    