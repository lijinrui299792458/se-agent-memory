import urllib.request
import grpc
import logging
import protocol.codekg_pb2 as pb2
import protocol.codekg_pb2_grpc as pb2_grpc
import os
import re
from contextlib import contextmanager
import contextvars
logger = logging.getLogger()
timeout_secs = 20
USER_ID = os.getenv("CKG_USER_ID", "")
KNOWLEDGEBASE_ID = "swebench-test-new"
JWT_TOKEN = os.getenv("BYTE_CLOUD_SECRET", "")
PORT = 50051
class CKGRPCQuery:
    def __init__(self, timeout_second=20, codekg_address=f"localhost:{PORT}"):
        self.codekg_address = codekg_address
        self.timeout_second = timeout_second
        self.channel = grpc.insecure_channel(self.codekg_address)
        self.stub = pb2_grpc.CodeKGStub(self.channel)

        self.user_id = USER_ID
        self.knowledgebase_id = KNOWLEDGEBASE_ID
        self.get_jwt_token()
        self.refresh_token()
      #  self.init_env_value()

    def get_jwt_token(self):
        try:
            headers = {
                'authorization': f'Bearer {JWT_TOKEN}',
            }
            req = urllib.request.Request(
                url='https://cloud.example.com/auth/api/v1/jwt/',
                headers=headers
            )
            with urllib.request.urlopen(req) as response:
                self.token_id = f"Byte-Cloud-JWT {response.headers['X-JWT-Token']}"

        except Exception as e:
            logging.error(f"Get JWT Token error: {e}")

    def refresh_token(self):
        try:
            rs = self.stub.RefreshToken(pb2.RefreshTokenRequest(userID=self.user_id, token=self.token_id), timeout=timeout_secs)
            if rs.code == -1:
                raise Exception(f"Error.Message: {rs.error.message}")
            logger.info(f"Refresh Token Success: {rs.code}")
        except Exception as e:
            logger.error(f"RefreshToken error: {e}")

    def init_env_value(self, ):
        try:
            # 调用 RPC 方法 InitEnvValue
            t = self.stub.InitEnvValue(pb2.InitEnvValueRequest(
                knowledgebaseID=self.knowledgebase_id,
                ideVersion="1.84.1",
                extensionVersion="0.0.1",
                versionCode=1,
                region="CN"
            ), timeout=timeout_secs)
        
            if t.code == -1:
                raise Exception(f"Error.Message: {t.error.message}", f"Error.Stack: {t.error.stack}")
            logger.info(f"InitEnvValue Success: {t.code}")
        except Exception as e:
            logger.error(f"InitEnvValue error: {e}")
            raise e

    @contextmanager
    def grpc_context(self, timeout_seconds):
        try:
            grpc_timeout_var = contextvars.ContextVar('grpc_timeout')
            token = grpc_timeout_var.set(timeout_seconds)
            context = grpc.ServicerContext
            yield self.stub, context
        finally:
            grpc_timeout_var.reset(token)

    def init_project(self, repo_dir):
        try:
            # with self.grpc_context(self.timeout_second) as (stub, context):
            init_request = pb2.InitRequest(projects=[repo_dir], userID=self.user_id)
            response = self.stub.Init(init_request, timeout=self.timeout_second)
            if response.code == -1:
                raise Exception(f"Init Project error: {response.error.message}")
            logger.info(f"Init Project Success: {response.code}")
        except Exception as e:
            logger.error(f"Init error: {e}")
            raise e

    def query(self, query_data):
        try:
            if "userID" not in query_data:
                query_data["userID"] = self.user_id
            # query_resquest = pb2.RetrieveEntity(**query_data)
            query_resquest = pb2.RetrieveEntityRequest(**query_data)
            response = self.stub.RetrieveEntity(query_resquest, timeout=self.timeout_second)
            if response.code == -1:
                raise Exception(f"Query error: {response.error.message}")
            logger.info(f"Query Success: {response.code}")
            return response
        except Exception as e:
            logger.error(f"Query error: {e}")
            raise e

def get_code(entity, file_name, start_line, end_line):
    if os.path.isdir(file_name):
        print("No file ", file_name)
        return ''
    if not os.path.exists(file_name):
        print("No file ", file_name)
        return ''
    with open(file_name, 'r') as file:
        lines = file.readlines()


    if start_line <= 0 :
        start_line = 0
    total_lines = len(lines)
    if end_line >= total_lines:
        end_line = total_lines - 1

    start_line -= 1  
    end_line -= 1
    max_line = 50
    res = '\n' + file_name + f' line {start_line + 1}~{end_line + 1}:\n'
    if (end_line - start_line) > max_line:
        extracted_lines = lines[start_line:start_line + max_line]
    else:
        extracted_lines = lines[start_line:end_line+1]

    res += "".join([f'【{i+1}】{line}' for i, line in enumerate(extracted_lines, start=start_line)])

    #检查召回实体内容是否包含实体关键词
    # split_list = re.split('[. ]', entity)
    # have_entity = False
    # for identifier in split_list:
    #     if (identifier in res):
    #         have_entity = True
    # if not have_entity:
    #     return ''

    if (end_line - start_line) > max_line:
        res += f'\n...[Truncation] The entity implementation is too long and is not fully displayed. Use review_file to get complete code between {start_line + 1}~{end_line + 1} \n'
    return res
