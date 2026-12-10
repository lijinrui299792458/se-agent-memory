from agents.agent import MarsCodeAgent
from utils.agent_util import extract_commands, extract_plan, append_trajectory
from utils.fence import BASH_FENCE
from utils.llm import get_llm_response
from utils.agent_util import PLAN, TIME_OUT_LABEL
from agents.tools_config import Tools
import time
class Manager(MarsCodeAgent):
    def __init__(self, sandbox):
        self.model = "gpt-4o-2024-05-13"
        # self.model = "aws_claude35_sonnet"
        self.max_turn = 10
        self.sandbox = sandbox
        self.sandbox_session = self.sandbox.get_session()
        self.tool_lib = [
            Tools.search_class_in_project, 
            Tools.search_function_in_project,
            #Tools.search_entity_in_project,
            Tools.search_file_in_project,
            Tools.search_identifier_in_file,
            Tools.ls,
            Tools.review_file,
            Tools.review_definition,
            Tools.review_references
        ]
        tools_list = ""
        for tool in self.tool_lib:
            tools_list += f"{tool.value['command']} # {tool.value['description']}\n"
        self.init_prompt = f"""\
Act as a software develop manager. You need to choose a development plan based on the user description. You should choose between the following two plans according to the actual situation:
**Plan A**: Invite reproducer, programmer and tester to participate in the task. The work process is: Reproducer reproduces the user' problem -> Programmer review and modify the code -> Tester run reproduce script to verify.
**Plan B**: Only programmer need to be invited to participate in the task.

Plan A situations: The user provides a reproduce script. Or the issue looks easy to reproduce that does not require the creation of new files (paths), configuration of the environment, etc. Or the reproduce verification is necessary in your opinion. If the code retrieved by your colleagues is not enough to solve the issue, choose plan A.
Plan B situations: The user provides suggestions for modifying the code, and the issue can be solved by editing the code symbols provided by your colleagues without reproducing and testing. 

You can use the following tools listed below to review related code:
{tools_list}
You should call above CLI tools in {BASH_FENCE[0]} ... {BASH_FENCE[1]} block as Action with a Thought. like:
### Thought: I need to search the function test_power_a in repo.
### Action:
{BASH_FENCE[0]} 
search_function_in_project -f 'test_power_a' -p '/home/swebench/test_repo'
{BASH_FENCE[1]}

FINAL REPORT: Your final answer should follow the following format:
### Explanation: I decide to choose Plan X to solve user needs. Because ...
### Result: Plan X

TIPS:
* You must choose one of the two plans above.
* You should carefully investigate the problem statement. If it contains suggestions for modifying the code, please choose Plan B.
* If you'd like to issue two commands at once, PLEASE DO NOT DO THAT! Please submit the first command first, then after receiving the response, you can issue the second command. You are free to use any other bash communication.
* You are only responsible for choosing the project, and other work is done by your colleagues.
"""
    
    def run(self, project_path, issue, trajectory, related_code = None):
        start_time = time.time()
        self.messages = []


        if "gpt" in self.model:
            system_message = {"role": "system", "content": self.init_prompt}
            self.messages.append(system_message)
            user_message = {"role": "user", "content": f"[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our repository. Here's the issue text:\n{issue}\n"}
            self.messages.append(user_message)
            if related_code:
                searcher_message = {"role": "system", "content": "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code}
                self.messages.append(searcher_message)

        else:
            assert "claude" in self.model
            claude_prompt = f"{self.init_prompt}\n[Project root path]: \n{project_path}\n [Problem statement]: We're currently solving the following issue within our repository. Here's the issue text:\n{issue}\n"
            if related_code:
                claude_prompt += "Your colleagues have retrieved the following code snippets related to the current problem for your reference:\n" + related_code
            user_message = {"role": "user", "content": claude_prompt}
            self.messages.append(user_message)

        
        plan = None
        turn = 0
        final_answer = ''
        cost_tokens = 0
        while(turn < self.max_turn):
            turn += 1
            manager_answer_list, usage = get_llm_response(self.model, self.messages)
            manager_answer = manager_answer_list[0]
            cost_tokens += usage["total_tokens"]
            
            # 将模型回答加入记忆
            assistant_message = {"role": "assistant", "content": manager_answer}
            self.messages.append(assistant_message)
            
            print('manager answer-\n', manager_answer)
            # 查找是否有plan
            system_res = ''
            plan = extract_plan(manager_answer)
            if plan == None:
                commands = extract_commands(manager_answer)
                if (len(commands) != 0):
                    for i in range(len(commands)):
                        sandbox_res =  self.sandbox_session.execute(commands[i])
                        system_res += sandbox_res
                        #重置session
                        if TIME_OUT_LABEL in sandbox_res:
                            self.sandbox_session =  self.sandbox.get_session()
                else:
                    system_res = "### Observation: Fail to extract valid action or answer in your reply. Please include commands in ``` bash``` block or provide formatted answer. You can only choose plan between '### Result: Plan A' and '### Result: Plan B'."
            else:
                break

            print('system response-\n', system_res)
            system_res += f"\nENVIRONMENT REMINDER: You have {self.max_turn - turn} turns left to complete the task."
            if "gpt" in self.model:
                system_message = {"role": "system", "content": system_res}
            else:
                system_message = {"role": "user", "content": system_res}
            self.messages.append(system_message)
        
        # 去掉initial prompt
        self.messages.pop(0)
        append_trajectory(trajectory, self.messages, 'manager')

        end_time = time.time()
        cost_time = end_time - start_time

        #trajectory.append({'agent': "manager", 'cost_time': cost_time, 'cost_tokens': cost_tokens}) 

        self.sandbox_session.close()
        return plan, final_answer
