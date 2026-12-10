import argparse
import threading
import time
import subprocess
from ckg_client import CKGRPCQuery

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--project_path", type=str, required=True, help="project path")
    args = parser.parse_args()
    query = CKGRPCQuery()
    query.init_project(args.project_path)
    