import json
import time
import requests
import grpc
import os
import logging
from concurrent import futures
# from . import codekg_pb2 as pb2
# from . import codekg_pb2_grpc as pb2_grpc
import codekg_pb2 as pb2
import codekg_pb2_grpc as pb2_grpc

from contextlib import contextmanager
import contextvars


logger = logging.getLogger()
PORT = 50051
# 设置超时时间为5秒
address = "localhost:50051"
default_name = "your message"
timeout_secs = 20

USER_ID = os.getenv("CKG_USER_ID", "")
KNOWLEDGEBASE_ID = "swebench-test-new"
JWT_TOKEN = os.getenv("BYTE_CLOUD_SECRET", "")
TEST_REPO_DIR = "/path/to/workspace/testbed/pylint-dev__pylint__2.15"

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
            resp = requests.get(
                url='https://cloud.example.com/auth/api/v1/jwt/',
                headers=headers
            )
            self.token_id = f"Byte-Cloud-JWT {resp.headers['X-JWT-Token']}"  # Byte-Cloud-JWT 

        except Exception as e:
            logger.error(f"Get JWT Token error: {e}")
            raise e
        

    def refresh_token(self):
        try:
            rs = self.stub.RefreshToken(pb2.RefreshTokenRequest(userID=self.user_id, token=self.token_id), timeout=timeout_secs)
            if rs.code == -1:
                raise Exception(f"Error.Message: {rs.error.message}")
            logger.info(f"Refresh Token Success: {rs.code}")
        except Exception as e:
            logger.error(f"RefreshToken error: {e}")
            raise e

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




if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)

    query = CKGRPCQuery()

  #  query.init_project(repo_dir=TEST_REPO_DIR,)
    # query_data = {
    #     "intent": "explain",
    #     "userMessage": "IReporter",
    #     "projectID": [TEST_REPO_DIR],
    #     # "selectCode": {
    #     #     "startLine": 0,
    #     #     "endLine": 0,
    #     #     "content": "",
    #     #     "URL": ""
    #     # }
    #     "selectCode": None,
    #     "userID": USER_ID
    # }

    query_data = {
        "userMessage": "get函数在哪",
        "projectID": [TEST_REPO_DIR],
        "selectCode": None,
        "sessionID": "",
        "userID": USER_ID
    }

#   string userMessage = 1;
#   repeated string projectID = 2;
#   SelectCode selectCode = 3;
#   string sessionID = 4;

#   string userID = 10;

    response = query.query(query_data=query_data)
    print(response)
    # 针对 response 的每个 result
    for result in response.result:
        print(len(result.entity))
        for entity in result.entity:
            print(entity.id)
    # print(json.loads(respons))
    
    # entity = json.loads(response.ckgEntityJson)
    # reference = json.loads(response.ckgReferenceJson)
    # for item in entity:
    #     print(item['uri'])
    #     print(item['id'])
    # #print(response.ckgEntityJson)
    # for item in reference:
    #     print(item['uri'], ' ', item['start_line'], '~', item['end_line'])
    # print(entity)
    # print(reference)
