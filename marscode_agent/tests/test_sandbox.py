import unittest
import docker
from utils.sandbox import Sandbox  

class TestSandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespace = "hub.example.com"
        cls.image_name = "swe-bench-astropy_astropy-testbed"
        cls.tag = "4.3"
        cls.client = docker.from_env()
        cls.base_commit = "d16bfe05a744909de4b27f5875fe0d4ed41ce607"
        
    def setUp(self):
        self.sandbox = Sandbox(self.namespace, self.image_name, self.tag, self.base_commit)
        self.sandbox.start_container()

    # def tearDown(self):
    #     self.sandbox.stop_container()

    # def test_start_container(self):
    #     self.assertIsNotNone(self.sandbox.container)
    #     self.assertTrue(self.sandbox.container.status in ["running", "created"])

    # def test_start_shell(self):
    #     self.sandbox.start_shell()
    #     self.assertIsNotNone(self.sandbox.shell)
    #     self.assertTrue(self.sandbox.shell.isalive())

    # def test_execute_command(self):
    #     session = self.sandbox.get_session()
    #     output_ls = session.execute("ls")
    #     print("Output of 'ls':\n", output_ls)

    #     output_pwd = session.execute("pwd")
    #     print("Output of 'pwd':\n", output_pwd)
        
    #     # 确认输出不为空
    #     self.assertNotEqual(output_ls, "")
    #     self.assertNotEqual(output_pwd, "")
        
    #     # 测试一个长时间运行的命令
    #     output_sleep = session.execute("sleep 5 && echo 'done'", timeout=10)
    #     self.assertIn("done", output_sleep)

    #     session.close()

    # def test_execute_command_timeout(self):
    #     session = self.sandbox.get_session()
    #     output = session.execute("sleep 15", timeout=5)
    #     self.assertIn("Error: Command 'sleep 15' timed out after 5 seconds.", output)
    #     session.close()
    
    # def test_two_sessions(self):
    #     session1 = self.sandbox.get_session()
    #     output = session1.execute("pwd", timeout=5)
    #     self.assertIn("/home/swe-bench/astropy__astropy", output)
    #     output = session1.execute("cd /home/swe-bench/astropy__astropy/astropy")
    #     output = session1.execute("pwd", timeout=5)
    #     self.assertIn("/home/swe-bench/astropy__astropy/astropy", output)
    #     session1.close()

    #     session2 = self.sandbox.get_session()
    #     output = session2.execute("pwd", timeout=5)
    #     self.assertIn("/home/swe-bench/astropy__astropy", output)
    #     session2.close()
    
    # def test_get_project_path(self):
    #     project_path = self.sandbox.get_project_path()
    #     self.assertIn("/home/swe-bench/astropy__astropy", project_path)
    # def test_get_project_path_with_sessions(self):
    #     session1 = self.sandbox.get_session()
    #     output = session1.execute("cd /home/swe-bench/astropy__astropy/astropy")
    #     output = session1.execute("pwd", timeout=5)
    #     self.assertIn("/home/swe-bench/astropy__astropy/astropy", output)

    #     project_path = self.sandbox.get_project_path()
    #     self.assertIn("/home/swe-bench/astropy__astropy", project_path)

    #     session1.close()
    
    def test_get_project_path_with_sessions(self):
        session1 = self.sandbox.get_session()
        output = session1.execute("ls '/home/swe-bench/astropy__astropy/astropy'")
        print(output)
        print("*******************")
        output = session1.execute("pwd", timeout=5)
        print(output)
        print("*******************")
        output = session1.execute("ls '/home/swe-bench/astropy__astropy/astropy'")
        print(output)
        print("*******************")

        session1.close()


if __name__ == "__main__":
    unittest.main()