from agents.agent import MarsCodeAgent
from utils.llm import get_llm_response
import json

class Questioner(MarsCodeAgent):
    def __init__(self):
        # self.model = "gpt-4o-2024-05-13"
        # self.model = "aws_claude35_sonnet"
        self.model = "aws_claude35_sdk_sonnet_v2"
        self.temperature = 0.8
    
    def init(self, agent_name):
        self.messages = []
        self.monitor_trace = []
        self.ask_count = 0
        self.no_need_count = 0
        self.monitor_agent = agent_name
        self.init_prompt = f"""
Act as a senior software expert.
First, the background you need to understand is as follows:
<start_of_background>
```
We have designed a multi-agent-based program repair tool called `AutoFix`. It takes a real software development problem description as input (i.e., `Problem Statement`) and has the ability to interact with the code repository (through the provided static analysis tools).

`AutoFix` consists of the following agents:
1. **searcher** (necessary): Based on the analysis of the `Problem Statement`, it continuously searches for the most likely erroneous code fragments using the provided tools.
2. **expert** (optional): Reviews the highly suspicious code fragments given by the searcher --> tries to write a script to reproduce the issue in the `Problem Statement` --> attempts to edit the relevant code fragments and generate a patch --> after applying the patch, reruns the reproduction script and considers whether the issue has been resolved based on the running status.
3. **reproduce_judger** (optional): Further reflects on whether the reproduction script provided by the expert is strongly related to the `Problem Statement` and determines whether the differences in the reproduction script's running results before and after the patch are sufficient to prove the problem is solved.
4. **edit_planner** (optional): Unlike the dynamic solution provided by the expert, it follows a different path. It first reviews the highly suspicious code fragments provided by the searcher and then, based on the model's own knowledge, provides an editorial plan in natural language from a static, non-reproduction running perspective to guide subsequent symbol_editor in generating the corresponding patches.
5. **symbol_editor** (optional): Each symbol_editor is responsible for editing and modifying the code within a code symbol (i.e., class, function, or top-level variable) and generating patches. The editing guidance comes from the editorial plan given by edit_planner.

During the execution of program repair tasks, `AutoFix` continuously promotes the repair process and logs the current execution trace. 
The trace records the collaborative efforts of various agents in `AutoFix` to fix the code. This `trace` is a JSON-structured data, and it is suggested to leverage JSON parsing capabilities to better read it. The `trace` contains multiple `steps`, and each `step` is a dict containing three keys:
- `agent`: indicates the currently active agent, corresponding to the five agents described above;
- `role`: contains `assistant` and `user` types, where `assistant` indicates the active role is the tool itself, and `user` indicates the active role is the the development environment which gives the execution response for the `action`;
- `content`: records the efforts made in each step towards advancing the repair task. For `assistant` role, `content` mainly records the tool's thoughts and actions. For `user` role, `content` primarily records command execution results and feedback, as well as reminders of the remaining number of attempts for the currently active agent of `AutoFix`;

It is also crucial to note that judgments in each `step`, such as "I believe the problem has been successfully located", "I believe the problem has been successfully reproduced", "I believe a correct plan has been successfully generated", "I believe a correct patch has been successfully generated", "I believe the problem has been successfully solved", etc., are **subjective** judgments given by `AutoFix` itself, not an objective result.
```
<end_of_background>

**Task**
```
During use, `AutoFix` tends to exhibit some overconfident behavior and fall into some biased understanding, which leads to missed opportunities to improve repair performance. We hope that `AutoFix` can reflect on its current progress at some **critical steps** to enhance task effectiveness.
Thus, we hope you can help it execute this reflection phase. Specifically, we will provide you with the real-time `trace` from the execution of `AutoFix`, and you will play the role of a **questioner**!
First, you need to identify the currently active agent (e.g., `searcher`, `expert`, etc.) and select the most reasonable question from the question list of the corresponding agent, which you believe `AutoFix` should perform a reflection at the current stage. Your question will be directly given to `AutoFix` to help it reflect. 

The question list of each agent is as follows:
    ```
    <searcher>
    (1) When searching for the erroneous code snippet, have you conducted a thorough and logical analysis of the dependencies between different code elements? Have you missed analyzing the dependencies of some key elements?
    (2) When you want to investigate a new code element, have you provided sufficient reasons to support this investigation?
    (3) When searching for the erroneous code snippet, have you considered all possible erroneous code snippets comprehensively, rather than just partially considering some code snippets? Have you patiently explored more suspicious locations instead of drawing conclusions early?
    (4) When judging whether a code snippet contains an error, have you deeply investigated the core functional semantics represented by highly suspicious code elements in the current context, rather than viewing the general implementation flow from a coarser perspective?
    (5) When making important judgments, have you always been closely aligned with the core issues in the `Problem Statement`? Have you reflected on the possibility that your current judgment may lead subsequent work paths away from the correct solution?
    (6) When using predefined tools, have you considered the rationality of the usage method and the order of use? Have you further judged the effectiveness of the tool's output for promoting subsequent processes, thereby helping to timely adjust the usage of the tools?

    <expert>
    (1) When generating the reproduce script, if the `Problem Statement` already includes complete or partially complete reproduce example code, did you effectively utilize this information in creating the reproduce script?
    (2) When generating the reproduce script, if the `Problem Statement` does not include high-quality reproduce example code, did you perform a repository search to find relevant code elements to assist in generating the reproduce script?
    (3) When generating the reproduce script, did you consider enough edge cases to make the problem reproduction results more robust?
    (4) When generating the reproduce script, did you truly understand the problem described in the `Problem Statement` to ensure there was no lack of understanding or over-interpretation?
    (5) When running the reproduce script, if the first run was unsuccessful, did you deeply analyze the reasons for failure and propose the correct improvements?
    (6) When running the reproduce script, did the reproduce results truly reflect the problem state described in the `Problem Statement`? For example, did it trigger the same exceptions or print consistent output?
    (7) When generating the patch, if the `Problem Statement` already includes some feasible solutions, did you critically evaluate the rationality of these solutions to selectively reuse or discard this guidance?
    (8) When generating the patch, did you effectively utilize the information from the code repository to enhance `AutoFix`'s overall understanding of the repository?
    (9) When generating the patch, did you continuously follow the correct path in the solving process without engaging in inefficient thinking at certain stages?
    (10) When generating the patch, did you stay closely aligned with the problem described in the `Problem Statement` instead of adding many unrelated thoughts due to model hallucinations or overconfidence?
    (11) When generating the patch, did you constantly reflect on the completeness of the patch being generated? Did you avoid prematurely concluding that the code modifications had reached their final state, which might result in missing more related modifications?
    (12) When using the reproduce script to validate the patch, did you deeply consider whether the current reproduce script results were sufficient to indicate that the problem was successfully solved? Did you reflect on any potential semantic gaps that might exist?

    <edit_planner>
    (1) When generating the plan, if the `Problem Statement` already contains some seemingly feasible solutions, did you critically evaluate these solutions' rationality to selectively reuse or discard this guidance?
    (2) When generating the plan, did you effectively utilize the information from the code repository to enhance `AutoFix`'s overall understanding of the repository, thereby increasing the likelihood of generating a correct plan?
    (3) When generating the plan, did you consistently follow the correct path in the solving process without engaging in inefficient thinking at certain stages?
    (4) When generating the plan, did you stay closely aligned with the problem described in the `Problem Statement`, instead of adding many unrelated thoughts due to model hallucinations or overconfidence?
    (5) When generating the plan, did you reflect on the completeness of the plan being generated? Did you avoid prematurely concluding that the code modification plan had reached its final state, which might result in missing more related modifications?
    (6) When generating the plan, was the natural language description included in the plan clear enough? Did it contain any ambiguous information that might mislead the subsequent patch generation process?

    <symbol_editor>
    (1) When generating a patch based on the plan, did you understand and follow the code editing actions specified in the plan effectively?
    (2) When generating a patch based on the plan, did you effectively utilize the contextual information of the code editing locations and fully adhere to the syntactic constraints imposed by the context during the process?
    (3) When generating a patch based on the plan, if significant issues arose in code editing, did you reflect on whether the plan generated by the `edit_planner` was correct and attempt to independently evolve an accurate code modification strategy?
    (4) When generating a patch based on the plan, did you reflect on the completeness of the generated patch? Completeness modifications may include changes required due to dependencies and similar code editing actions needed in similar contexts.
    (5) When generating a patch based on the plan, did you stay closely aligned with the problem described in the `Problem Statement`, instead of adding many unrelated modifications due to model hallucinations or overconfidence?
    ```

**NOTE!!!** 
(1) It is important to note that we hope you ask a question only if you have a high confidence that there exists a necessary reflection requirement. If you believe that `AutoFix` is still in a positive exploration and does not need reflection, **please only output the characters "##QUESTION: NO-NEED" and do not output anything else!!!** This will not interrupt `AutoFix`, which will continue the exploration according to its initial ideas. Otherwise, when you believe that the `thought-action` it provides lacks strong reason and seems to be heading in the wrong direction, please use the format "##QUESTION: xxx" at once, where "xxx" indidates your selected question.
(2) You need to pay attention to the "ENVIRONMENT REMINDER" given in the `trace` you are observing. When there are only 5 or fewer attempts remaining, you should no longer pose a question because it is important to ensure that `AutoFix` can generate an effective answer first.
```
"""
        print("-"*50 + "Question" +"-"*50)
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
        questioner_answer = None
        print("-"*50 + "Question" +"-"*50)
        assert self.monitor_trace
        for trace in self.monitor_trace:
            trace["agent"] = self.monitor_agent
        trace_str = json.dumps(self.monitor_trace, indent=4)
        trace_content = f"""
After you provided the question last time, `AutoFix` continued its running, and the running trace is as follows:
```
{trace_str}
```

For the trace, there are two scenarios:
1. When you previously deemed no reflection was needed, you gave the "##QUESTION: NO_NEED" signal. `AutoFix` received your signal and ran the original action command in the development environment without interference, receiving feedback reflected in the trace whose `role` is `user`. After that, `AutoFix` generated the next thought-action, reflected in the trace whose `role` is `assistant`, and is waiting for a signal from you on whether reflection is needed to proceed with the task.
2. When you previously deemed reflection was needed, you gave the "##QUESTION: xxx" signal, where xxx is the question you chose from the question list. `AutoFix` received your signal, abandoned the previous thought-action, reflected, and generated an entirely new thought-action. This information is reflected in the trace whose `role` is `assistant`, and it is waiting for a signal from you on whether further reflection is needed to proceed with the task.

Please note:
- We will provide you with a reflection count reminder, recording your total interaction rounds and the number of times you answered "##QUESTION: NO-NEED". We hope you maintain a frequency of answering "##QUESTION: NO-NEED" at around 80% to avoid overly affecting `AutoFix`'s task progression. We hope this helps in deciding your response format. Reflection count reminder: You have interacted with `AutoFix` **{self.ask_count}** times in total, and answered "##QUESTION: NO-NEED" **{self.no_need_count}** times.
- Additionally, you need to pay attention to the "ENVIRONMENT REMINDER" in `AutoFix`'s trace. Ensure that when the remaining rounds are **less than 5**, your answer each time must be "##QUESTION: NO-NEED"!
"""
        if self.model == "aws_claude35_sdk_sonnet_v2":
            if self.messages[-1]["role"] == "user":
                self.messages[-1]["content"] += f"\n\n{trace_content}"
            else:
                searcher_message = {"role": "user", "content": trace_content}
                self.messages.append(searcher_message)
        else:
            searcher_message = {"role": "user", "content": trace_content}
            self.messages.append(searcher_message)
    
        questioner_answer_list, _ = get_llm_response(self.model, self.messages, self.temperature)
        questioner_answer = questioner_answer_list[0]

        # 将模型回答加入记忆
        assistant_message = {"role": "assistant", "content": questioner_answer}
        self.messages.append(assistant_message)
        self.ask_count += 1
        # print('questioner answer-\n', questioner_answer)
        return questioner_answer
    