import unittest
import subprocess
from utils.llm import get_llm_response
import os
class TestReviewDefinition(unittest.TestCase):
    def test_llm_1(self):
        test_prompt = 'Hello, your name is Jarvis. All you reply should begin with \'Hi~, I\'m Jarvis\''
        message = [{"role":"user", "content": test_prompt}]
        res, usage= get_llm_response('',message)
        self.assertIn('Jarvis', res[0])
        print(res)
    def test_llm_2(self):
        test_prompt = 'Hello, your name is Jarvis. All you reply should begin with \'Hi~, I\'m Jarvis\''
        message = [{"role":"user", "content": test_prompt}]
        res, usage= get_llm_response('gpt-4-32k-0613',message)
        self.assertIn('Jarvis', res[0])
        print(res)
    def test_llm_3(self):
        test_prompt = 'Hello, your name is Jarvis. All you reply should begin with \'Hi~, I\'m Jarvis\''
        message = [{"role":"user", "content": test_prompt}]
        res, usage= get_llm_response('gpt-3.5',message)
        self.assertIn('Jarvis', res[0])
        print(res)
if __name__ == "__main__":
    unittest.main()
