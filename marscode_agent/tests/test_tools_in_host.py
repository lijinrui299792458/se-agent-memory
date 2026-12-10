import unittest
import subprocess
import os
import docker
from utils.sandbox import Sandbox

class TestTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespace = "hub.example.com"
        cls.image_name = "swe-bench-astropy_astropy-testbed"
        cls.tag = "4.3"
        cls.client = docker.from_env()
        cls.sandbox = Sandbox(cls.namespace, cls.image_name, cls.tag, "")
        cls.sandbox.start_container()
        cls.session = cls.sandbox.get_session()


    @classmethod
    def tearDownClass(cls):
        cls.sandbox.stop_container()

    def test_review_definition(self):

        project_directory = self.sandbox.get_project_path()
        print(project_directory)
        # result = subprocess.run(['python3', f'{project_directory}/tools/review_definition.py', '-f', f'{project_directory}/tools/protocol/codekg_rpc_query.py', '-p', project_directory, '-l', '37', '-i', 'get_jwt_token'], capture_output=True, text=True)
        cmd = ' '.join(['review_definition', '-f', f'{project_directory}/astropy/convolution/kernels.py', '-p', project_directory, '-l', '21', '-i', '_round_up_to_odd_integer'])
        output = self.session.execute(cmd)

        self.assertIn('【', output)
        self.assertIn('】', output)
        print(output)
    def test_search_file_in_project(self):
        project_directory = self.sandbox.get_project_path()
        cmd = ' '.join(['search_file_in_project','-p', f"{project_directory}/astropy", '-f', 'kernels.py'])
        output = self.session.execute(cmd)
        self.assertIn('kernels.py', output)
        print(output)
    
    def test_search_identifier_1(self):
        project_directory = self.sandbox.get_project_path()
        cmd = ' '.join(['search_identifier_in_file', '-f', f"{project_directory}/astropy/conftest.py", '-i', 'pytest_terminal_summary'])
        output = self.session.execute(cmd)
        self.assertIn('【', output)
        self.assertIn('】', output)
        print(output)
    
    def test_review_file_1(self):
        project_directory = self.sandbox.get_project_path()
        cmd = ' '.join(['review_file', '-f', f"{project_directory}/astropy/conftest.py", '-s', '-1', '-e', '100'])
        output = self.session.execute(cmd)
        self.assertIn('【', output)
        self.assertIn('】', output)
        print(output)
    

if __name__ == "__main__":
    unittest.main()