import os
import json
import socket
import pathlib

def send_request(server, method, params):
    # 组装消息
    message = json.dumps({'method': method, 'params': params})
    block_size = 1024 * 32  # 32KB
    message_size = len(message)
    start = 0
        
    # 分块发送消息
    while start < len(message):
        server.send(message[start:start + block_size].encode())
        start += block_size
            
    # 发送消息终止符
    server.send('\uFFFF'.encode())
        
    # 接收数据
    data = server.recv(4096 * 100)  # 假定接收缓冲足够大
    return data


class BaseJump:
    def __init__(self):
        self.max_show_lines = 300

    # no op
    def extract_call_position(self):
        pass

    # no op
    def find_function_definition(self):
        pass

    def get_references_by_lsp(self, project_path, file_path, call_info, language='python'):
        server = socket.create_connection(('127.0.0.1', 5000))

        init_params = {
            'processId': os.getpid(),
            'rootUri': f'file://{project_path}',
            'capabilities': {},
            'trace': 'off',
            'initializationOptions': {
                'pylsp': {
                    'plugins': {
                        'pylint': {'enabled': False},
                        'pyflakes': {'enabled': False},
                        'pycodestyle': {'enabled': False},
                        'mccabe': {'enabled': False},
                        'pydocstyle': {'enabled': False}
                    }
                }
            }
        }
        with open(file_path, 'r', encoding='utf-8') as f:
            file_content = f.read()

        open_params = {
            'textDocument': {
                'uri': f'file://{file_path}',
                'languageId': language,
                'version': 1,
                'text': file_content,
            }
        }
        send_request(server, "initialize", init_params)
        send_request(server, "open", open_params)
        references = []
        for info in call_info:
            reference_params = {
                'textDocument': {
                    'uri': f'file://{file_path}',
                },
                'position': info['position'],
                'context': {
                    'includeDeclaration': False
                }
            }
            referneces_data = send_request(server, "references", reference_params)
            try:
                reference = json.loads(referneces_data.decode('utf-8'))
            except json.JSONDecodeError as e:
                return []

            if isinstance(reference, list) and len(reference) > 0:
                for item in reference: 
                    item['name'] = info['name']
                    references.append(item)
        
        server.close()
        return list(references)


    def get_definitions_by_lsp(self, project_path, file_path, call_info, language='python'):
        server = socket.create_connection(('127.0.0.1', 5000))

        init_params = {
            'processId': os.getpid(),
            'rootUri': f'file://{project_path}',
            'capabilities': {},
            'trace': 'off',
            'initializationOptions': {
                'pylsp': {
                    'plugins': {
                        'pylint': {'enabled': False},
                        'pyflakes': {'enabled': False},
                        'pycodestyle': {'enabled': False},
                        'mccabe': {'enabled': False},
                        'pydocstyle': {'enabled': False}
                    }
                }
            }
        }

        with open(file_path, 'r', encoding='utf-8') as f:
            file_content = f.read()

        open_params = {
            'textDocument': {
                'uri': f'file://{file_path}',
                'languageId': language,
                'version': 1,
                'text': file_content,
            }
        }
        send_request(server, "initialize", init_params)
        send_request(server, "open", open_params)

        definitions = []
        for info in call_info:
            definition_params = {
                'textDocument': {
                    'uri': f'file://{file_path}',
                },
                'position': info['position']
            }
            definition_data = send_request(server, "definition", definition_params)
            definition = json.loads(definition_data.decode('utf-8'))

            if isinstance(definition, list) and len(definition) > 0:
                definition[0]['name'] = info['name']
                definitions.append(definition[0])
            else:
                definitions.append(None)
        
        server.close()
        return definitions

    def get_code_snippet(self):
        raise NotImplementedError("get_code_snippet: this method must be overridden!")

    def get_function_define(self, function_info):
        code_snippet = self.get_code_snippet(function_info['defineInfo']['file'], function_info['defineInfo']['position']['start']['line'] - 1, function_info['defineInfo']['position']['start']['line'] +150)
        return code_snippet
    
    def get_function_reference(self, function_info):
        file_path = function_info['referenceInfo']['file']
        # 排除测试的调用
        if ("/test/" in file_path or "/tests/" in file_path or "/testing/" in file_path or "/test_" in file_path or "/tox.ini" in file_path):
            return ''
        code_snippet = self.get_code_snippet(function_info['referenceInfo']['file'], function_info['referenceInfo']['position']['start']['line'] - 1, function_info['referenceInfo']['position']['start']['line'] + 5)
        return code_snippet

    def find_col_num(self, file_path, identifier_name, line_number):
        with open(file_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        line_number = line_number - 1
        if line_number >= len(lines):
            print(f"Line number {line_number} doesn't exist in the file.")
            return []

        col_numbers = []
        identifier_index = lines[line_number].find(identifier_name)
        while identifier_index != -1:
            col_numbers.append(identifier_index)
            identifier_index = lines[line_number].find(identifier_name, identifier_index + len(identifier_name))

        return col_numbers

    
    def find_nodes(self, node, *node_types):
        nodes = []
        if node.type in node_types:
            nodes.append(node)
        for child in node.children:
            nodes.extend(self.find_nodes(child, *node_types))
        return nodes

    def file_uri_to_path(self, file_uri):
        path = file_uri.replace('file://', '')
        return path

    def get_ordinal_suffix(self, i):
        j, k = i % 10, i % 100
        if j == 1 and k != 11:
            return f"{i}st"
        if j == 2 and k != 12:
            return f"{i}nd"
        if j == 3 and k != 13:
            return f"{i}rd"
        return f"{i}th"

class PythonJump(BaseJump):
    def __init__(self):
        super().__init__()
        self.max_show_lines = 300

    def extract_call_position(self, node, file_path='', call_position=None, offset=None):
        if call_position is None:
            call_position = {}
        if offset is None:
            offset = {'line': 0, 'character': 0}

        position_node = None
        if node.type == 'call' or node.type == 'identifier':
            if node.type == 'call':
                invocation = node.children[0]

                if invocation.type == 'attribute':
                    position_node = invocation.children[1]
                else:
                    position_node = invocation
            else:
                position_node = node

            if file_path not in call_position:
                call_position[file_path] = []

            new_call = {
                'name': position_node.text,
                'position': {
                    'line': position_node.start_point[0] + offset['line'],
                    'character': position_node.start_point[1]
                }
            }

            if new_call not in call_position[file_path]:
                call_position[file_path].append(new_call)

        for child in node.named_children:
            self.extract_call_position(child, file_path, call_position, offset)
        return call_position

    def find_function_definition(self, call_positions, project_path):
        def_positions = []
        for file_path, calls in call_positions.items():
            call_infos = [{'name': call['name'], 'position': call['position']} for call in calls]

            definitions = self.get_definitions_by_lsp(project_path, file_path, call_infos, 'python')

            for i, definition in enumerate(definitions):
                if definition is None:
                    continue

                def_file = self.file_uri_to_path(definition['uri'])
                file_name = os.path.basename(file_path)

                if project_path in def_file or file_name in def_file:
                    if file_name in def_file:
                        def_file = file_path
                    def_positions.append({
                        'defineInfo': {
                            'file': def_file,
                            'position': definition['range'],
                            'name': definition['name']
                        },
                        'callInfo': {
                            'file': file_path,
                            'position': call_infos[i]['position'],
                            'name': call_infos[i]['name']
                        }
                    })
        return def_positions
    
    def get_code_snippet(self, file_path, start_line, end_line):
        if not os.path.exists(file_path):
            print(f"File does not exist: {file_path}")
            return None

        with open(file_path, 'r', encoding='utf-8') as f:
            code = f.read()

        lines = code.split('\n')

        if start_line < 0:
            start_line = 1
        if end_line >= len(lines):
            end_line = len(lines)
        # 所有行号 +1，因为直接从文件中读取的行号是从 0 开始的
        snippet_lines = [f"【{i + start_line + 1}】{line}" for i, line in enumerate(lines[start_line:end_line + 1])]
        res = file_path + ':\n' + '\n'.join(snippet_lines) + '\n'

        return res

    def get_function_define(self, functionInfo):
        return super().get_function_define(functionInfo)

    def get_definitions_by_lsp(self, projectPath, filePath, callInfo):
        return super().get_definitions_by_lsp(projectPath, filePath, callInfo, 'python')