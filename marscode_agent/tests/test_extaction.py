import unittest
from utils.agent_util import PLAN, RESULT, extract_plan, extract_result, extract_commands, extract_diffs, extract_codes, remove_unfocus_hunk
class TestExtractionPlan(unittest.TestCase):
    def test_extract_plan_1(self):
        plan_text = """
### Result: plan A
### Explanation: I choose plan a to exectute current task.
        """
        plan = extract_plan(plan_text)
        self.assertEqual(plan, PLAN.A)

    def test_extract_plan_2(self):
        plan_text = """
### Result:     
plan b  
### Explanation: I choose plan b to exectute current task.
        """
        plan = extract_plan(plan_text)
        self.assertEqual(plan, PLAN.B)
    
    def test_extract_plan_3(self):
        plan_text = """
### Result: plan X
### Explanation: I choose plan x to exectute current task.
        """
        plan = extract_plan(plan_text)
        self.assertEqual(plan, None)
    
    def test_extract_plan_4(self):
        plan_text = """
### Result: plan C
### Explanation: I choose plan x to exectute current task.
        """
        plan = extract_plan(plan_text)
        self.assertEqual(plan, None)
        
class TestExtractionResult(unittest.TestCase):
    def test_extract_result_1(self):
        result_text = """
### Result: 
succeed
### Explanation: I successfully solve ..
        """
        result = extract_result(result_text)
        self.assertEqual(result, RESULT.SUCCEED)

    def test_extract_result_2(self):
        result_text = """
### Result: failed
### Explanation: I can not solve ..
        """
        result = extract_result(result_text)
        self.assertEqual(result, RESULT.FAILED)

    def test_extract_result_3(self):
        result_text = """
### Result: fail
### Explanation: I can not solve ..
        """
        result = extract_result(result_text)
        self.assertEqual(result, RESULT.FAILED)

    def test_extract_result_4(self):
        result_text = """
### Result: unknown
### Explanation: I can not solve ..
        """
        result = extract_result(result_text)
        self.assertEqual(result, None)


class TestExtractionCommands(unittest.TestCase):
    def test_extract_commands_1(self):
        commands_text = """
```bash
ls
python abs/path/to/reporduce.py
```
        """
        cmds = extract_commands(commands_text)
        self.assertEqual(len(cmds), 2)
    
    def test_extract_commands_2(self):
        commands_text = """
```
ls
python abs/path/to/reporduce.py```
        """
        cmds = extract_commands(commands_text)
        self.assertEqual(len(cmds), 0)
    
    def test_extract_commands_2(self):
        commands_text = """
```bash
ls && python abs/path/to/reporduce.py && review_definition 
```
        """
        cmds = extract_commands(commands_text)
        self.assertEqual(len(cmds), 1)

class TestExtractionDiff(unittest.TestCase):
    def test_extract_diff_1(self):
        diff_text = """
```diff
<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE
```
"""
        diffs = extract_diffs(diff_text)
        self.assertIn('hello world', diffs)
    def test_extract_diff_2(self):
        diff_text = """
```diff<<<<<<< SEARCH
=======
hello world
>>>>>>> REPLACE```
"""
        diffs = extract_diffs(diff_text)
        self.assertIn('hello world', diffs)

class TestExtractionCode(unittest.TestCase):
    def test_extract_code_1(self):
        result_text = """
### Explanation: I successfully solve ..
### Result: /foo/bar/script.py 11~80
/path/to/another/file123.txt 500~703
/misc/docs/example.docx 45~120
"""
        result = extract_codes(result_text)
        self.assertEqual(len(result), 3)
    def test_extract_code_2(self):
        result_text = """
### Explanation: I successfully solve ..
### result: 

/foo/bar/script.py 11~80
/path/to/another/file123.txt 500~703
/misc/docs/example.docx 45~120
"""
        result = extract_codes(result_text)
        self.assertEqual(len(result), 3)

class TestFiltDiff(unittest.TestCase):
    def test_filter_diff_within_range(self):
        diff = """
diff --git a/file1.txt b/file1.txt
--- a/file1.txt
+++ b/file1.txt
@@ -1,3 +1,3 @@
 this is a line
-another line
+something different
 this is yet another line
@@ -5,6 +5,6 @@
 some more content
 another content line
-another line again
+change another line
 end of this content
 more lines here
"""
        code_snippet = """【1】 this is a line
【3】 this is yet another line"""
        expected_filtered_diff = """
diff --git a/file1.txt b/file1.txt
--- a/file1.txt
+++ b/file1.txt
@@ -1,3 +1,3 @@
 this is a line
-another line
+something different
 this is yet another line
"""
        filtered_diff = remove_unfocus_hunk(diff, code_snippet)
        self.assertEqual(filtered_diff.strip(), expected_filtered_diff.strip())

    def test_filter_diff_outside_range(self):
        diff = """
diff --git a/file2.txt b/file2.txt
--- a/file2.txt
+++ b/file2.txt
@@ -1,3 +1,3 @@
 this is a line
-another line
+something different
 this is yet another line
@@ -5,6 +5,6 @@
 some more content
 another content line
-another line again
+change another line
 end of this content
 more lines here
"""
        code_snippet = """【10】 some irrelevant line of code"""
        expected_filtered_diff = """
diff --git a/file2.txt b/file2.txt
--- a/file2.txt
+++ b/file2.txt
@@ -5,6 +5,6 @@
 some more content
 another content line
-another line again
+change another line
 end of this content
 more lines here
"""
        filtered_diff = remove_unfocus_hunk(diff, code_snippet)
        self.assertEqual(filtered_diff.strip(), expected_filtered_diff.strip())

if __name__ == "__main__":
    unittest.main()
