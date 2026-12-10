import unittest
import subprocess
import os
class TestReviewDefinition(unittest.TestCase):
    def test_lsp_1(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_definition', '-f', f'{project_directory}/tools/protocol/codekg_rpc_query.py', '-p', project_directory, '-l', '37', '-i', 'get_jwt_token'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)
    
    def test_lsp_2(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_definition', '-f', f'{project_directory}/tools/protocol/codekg_rpc_query.py', '-p', project_directory, '-l', '67', '-i', 'init_env_value'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)

    def test_lsp_3(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_definition', '-f', f'{project_directory}/tools/protocol/codekg_rpc_query.py', '-p', project_directory, '-l', '128', '-i', 'CKGRPCQuery'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)
    
    def test_lsp_4(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_references', '-f', f'{project_directory}/tools/protocol/codekg_pb2_grpc.py', '-p', project_directory, '-l', '57', '-i', 'refresh_token'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)
    
    def test_lsp_5(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_references', '-f', f'//tools/protocol/codekg_rpc_query.py', '-p', project_directory, '-l', '24', '-i', 'KNOWLEDGEBASE_ID'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)

class TestSearchFile(unittest.TestCase):

    def test_find_file_1(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['search_file_in_project','-p', project_directory, '-f', 'review_file'], capture_output=True, text=True)
        self.assertIn('programmer.py', result.stdout)
        print(result.stdout)
    
    def test_find_file_2(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['search_file_in_project','-p', project_directory, '-f', 'xxx'], capture_output=True, text=True)
        self.assertNotIn('xxx', result.stdout)
        print(result.stdout)


    def test_find_file_3(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['search_file_in_project','-p', project_directory, '-f', 'codekg_pb2_grpc.py'], capture_output=True, text=True)
        self.assertIn('codekg_pb2_grpc.py', result.stdout)
        print(result.stdout)

class TestSearchIdentifier(unittest.TestCase):

    def test_search_identifier_1(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['search_identifier_in_file','-f', f'{project_directory}/tools/jump.py', '-i', 'file_uri_to_path'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)
    
    def test_search_identifier_2(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['search_identifier_in_file','-f', f'{project_directory}/tools/jump.py', '-i', 'xxx'], capture_output=True, text=True)
        self.assertNotIn('【', result.stdout)
        self.assertNotIn('】', result.stdout)
        print(result.stdout)


    def test_search_identifier_3(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['search_identifier_in_file','-f', f'{project_directory}/tools/protocol/codekg_pb2.py', '-i', '_CLASSMEMBER'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)

class TestReviewFile(unittest.TestCase):
    def test_review_file_1(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_file','-f', f'{project_directory}/tools/protocol/codekg_pb2.py', '-s', '-1', '-e', '1000'], capture_output=True, text=True)
        self.assertIn('【', result.stdout)
        self.assertIn('】', result.stdout)
        print(result.stdout)
    
    def test_review_file_2(self):
        current_file_path = os.path.abspath(__file__)
        current_directory = os.path.dirname(current_file_path)
        project_directory = os.path.dirname(current_directory)
        result = subprocess.run(['review_file','-f', f'{project_directory}/tools/protocol/xxxx.py', '-s', '1', '-e', '50'], capture_output=True, text=True)
        self.assertNotIn('【', result.stdout)
        self.assertNotIn('】', result.stdout)
        print(result.stdout)

if __name__ == "__main__":
    unittest.main()