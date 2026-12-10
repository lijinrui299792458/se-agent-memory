import unittest
from utils.agent_util import PLAN, RESULT, extract_diffs
from tools.code_edit import parse_diffs_block, process_diff
import os 
class TestParseDiffs(unittest.TestCase):
    def test_parse_diffs_1(self):
        diff_text = """
```diff
abs/to/modify/file.py
<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE

<<<<<<< SEARCH
hello world
=======
hello world!
>>>>>>> REPLACE
```
"""
        diff = extract_diffs(diff_text)
        edit = parse_diffs_block(diff)
        self.assertEqual(edit[0][0], "abs/to/modify/file.py")
        self.assertEqual(edit[1][0], "abs/to/modify/file.py")
        self.assertEqual(edit[1][2], "hello world!\n")
    
    def test_parse_diffs_2(self):
        diff_text = """
```diff
<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE

<<<<<<< SEARCH
hello world
=======
hello world!
>>>>>>> REPLACE
```
"""
        diff = extract_diffs(diff_text)
        edit = []
        try:
            edit = parse_diffs_block(diff)
        except Exception as e:
            err = str(e)
            self.assertIn('^^^ Bad/missing filename', err)
        self.assertEqual(len(edit), 0)

    def test_parse_diffs_3(self):
        diff_text = """
```diff
abs/to/modify/file.py
<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE

<<<<<<< SEARCH
hello world
=======
hello world!
```
"""
        diff = extract_diffs(diff_text)
        edit = []
        try:
            edit = parse_diffs_block(diff)
        except Exception as e:
            err = str(e)
            self.assertIn('^^^ Incomplete SEARCH/REPLACE block.', err)
        self.assertEqual(len(edit), 0)

    def test_parse_diffs_4(self):
        diff_text = """
```diff
abs/to/modify/file.py
<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE

hello world
=======
hello world!
>>>>>>> REPLACE
```
"""
        diff = extract_diffs(diff_text)
        edit = []
        
        edit = parse_diffs_block(diff)

        self.assertEqual(len(edit), 1)
        self.assertEqual(len(edit[0][1]), 0)
        self.assertEqual(edit[0][2], 'hello world\n')

class TestProcessDiffs(unittest.TestCase):
    def test_process_diffs_1(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        new_file_path= f'{project_directory}/tools/new_create_file.py'
        diff_text = f"""
```diff
{new_file_path}
<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE
```
"""
        res = process_diff(diff_text, project_directory)
        self.assertIn('Create and write ', res)
        self.assertEqual(os.path.isfile(new_file_path), True)
        with open(new_file_path, 'r', encoding='utf-8') as file:
            content = file.read()
            self.assertEqual(content, 'hello world\n')
        diff_text = f"""
```diff
{new_file_path}
<<<<<<< SEARCH
=======
import os
>>>>>>> REPLACE
```
"""
        res = process_diff(diff_text, project_directory)
        self.assertIn('The new code snippet is successfully inserted at the beginning of the file', res)
        self.assertIn('--- /tools/new_create_file.py',res)
        with open(new_file_path, 'r', encoding='utf-8') as file:
            content = file.read()
            self.assertEqual(content, 'import os\nhello world\n')
        os.remove(new_file_path)

    def test_process_diffs_2(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        new_file_path= f'{project_directory}/tools/new_create_file_2.py'
        diff_text = f"""
```diff
{new_file_path}
<<<<<<< SEARCH
=======
print('hello world')
>>>>>>> REPLACE
```
"""
        res = process_diff(diff_text, project_directory)
        self.assertIn('Create and write ', res)
        self.assertEqual(os.path.isfile(new_file_path), True)
        with open(new_file_path, 'r', encoding='utf-8') as file:
            content = file.read()
            self.assertEqual(content, 'print(\'hello world\')\n')
        diff_text = f"""
```diff
{new_file_path}
<<<<<<< SEARCH
print('hello world')
=======
import os
print('hello world!')
>>>>>>> REPLACE
```
"""
        res = process_diff(diff_text, project_directory)
        self.assertIn('--- a/tools/new_create_file_2.py',res)
        
        diff_text = f"""
```diff
{new_file_path}
<<<<<<< SEARCH
print('hello world!')
=======
print('hello world!')
    print('hello world!')
    1111
>>>>>>> REPLACE
```
"""      
        
        res = process_diff(diff_text, project_directory)
        self.assertIn('E0001:',res)
        os.remove(new_file_path)


if __name__ == "__main__":
    unittest.main()
