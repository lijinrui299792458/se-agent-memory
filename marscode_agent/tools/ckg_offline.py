import os
import re
import sqlite3
import json

class CKGOffline():
    def __init__(self):
        offline_db_path = '/home/swe-bench/offline_ckg.db'
        if not os.path.exists(offline_db_path):
            raise FileNotFoundError(f"The database file {offline_db_path} does not exist.")
        self.conn = sqlite3.connect(offline_db_path)
        self.cursor = self.conn.cursor()
        self.entity_table = 'entity'
        self.uri_table = 'uri_meta'
        self.relation = 'relation'

    def remove_test_entities(self, entity_list):
        entities_without_test = []
        for entity in entity_list:
            if ("/test/" in entity["file_path"]
                or "/tests/" in entity["file_path"]
                or "/testing/" in entity["file_path"]
                or "/test_" in entity["file_path"]
                or "/tox.ini" in entity["file_path"]):
                continue
            entities_without_test.append(entity)
        return entities_without_test

    def search_class(self, class_name):
        result = []
        exact_query = f'''
            SELECT name, SUBSTR(uri,6), attributes FROM {self.entity_table}, {self.uri_table}  
            WHERE name = ? AND type = 'clazz' AND {self.entity_table}.uriID = {self.uri_table}.id
        '''
        # 执行查询并提取记录
        self.cursor.execute(exact_query,  (class_name,))
        entities = self.cursor.fetchall()
        if len(entities) != 0:
            for entity in entities:
                try:
                    entity_attributes = json.loads(entity[2])
                    result.append({
                        "start_line": entity_attributes["start_line"], 
                        "end_line": entity_attributes["end_line"], 
                        "file_path": entity[1],
                        "name": entity[0]
                    })
                    
                except Exception as e:
                    print(f"{entity[0]}'s attributes fail load to json!")
            return result
            
        fuzzy_query = f'''
             SELECT name, SUBSTR(uri,6), attributes FROM {self.entity_table}, {self.uri_table} 
             WHERE name LIKE ? AND type = 'clazz' AND {self.entity_table}.uriID = {self.uri_table}.id
        '''
        # 执行查询并提取记录
        self.cursor.execute(fuzzy_query, ('%' + class_name + '%',))
        entities = self.cursor.fetchall()
    
        # 提取符合条件的entityID和行
        for entity in entities:
            try:
                entity_attributes = json.loads(entity[2])
                result.append({
                    "start_line": entity_attributes["start_line"], 
                    "end_line": entity_attributes["end_line"], 
                    "file_path": entity[1],
                    "name": entity[0]
                })
            except Exception as e:
                print(f"{entities[0]}'s attributes fail load to json!")
        return result


    def search_function(self, function_name):
        result = []
        exact_query = f'''
            SELECT name, SUBSTR(uri,6), attributes FROM {self.entity_table}, {self.uri_table} 
            WHERE name = ? AND type = 'method' AND {self.entity_table}.uriID = {self.uri_table}.id
        '''
        # 执行查询并提取记录
        self.cursor.execute(exact_query, (function_name,))
        entities = self.cursor.fetchall()
        if len(entities) != 0:
            for entity in entities:
                try:
                    entity_attributes = json.loads(entity[2])
                    result.append({
                        "start_line": entity_attributes["start_line"], 
                        "end_line": entity_attributes["end_line"], 
                        "file_path": entity[1],
                        "name": entity[0]
                    })
                except Exception as e:
                    print(f"{entity[0]}'s attributes fail load to json!")
            return result
            

        function_name_lower = function_name.lower()
        fuzzy_query = f'''
            SELECT name, SUBSTR(uri,6), attributes FROM {self.entity_table}, {self.uri_table} 
            WHERE LOWER(name) LIKE ? AND type = 'method' AND {self.entity_table}.uriID = {self.uri_table}.id
        '''
        # 执行查询并提取记录
        self.cursor.execute(fuzzy_query, ('%' + function_name_lower + '%',))
        entities = self.cursor.fetchall()
    
        # 提取符合条件的entityID和行
        for entity in entities:
            try:
                entity_attributes = json.loads(entity[2])
                result.append({
                    "start_line": entity_attributes["start_line"], 
                    "end_line": entity_attributes["end_line"], 
                    "file_path": entity[1],
                    "name": entity[0]
                })
            except Exception as e:
                print(f"{entities[0]}'s attributes fail load to json!")
        final_result = self.remove_test_entities(result)
        return final_result
        

    def search_references(self, identifier):
        result = []
        query = f"""
            SELECT startID, attributes FROM {self.relation}
            WHERE endName = ? AND type = 'callerToCallee';
        """
        # 执行查询并提取记录
        self.cursor.execute(query, (identifier,))
        entities = self.cursor.fetchall()

        for entity in entities:
            try:
                query_uriID = f"""
                    SELECT uriID, name FROM {self.entity_table}
                    WHERE entityID = ?;
                """
                self.cursor.execute(query_uriID, (entity[0],))
                uriID_result = self.cursor.fetchone()
                if uriID_result:
                    uriID = uriID_result[0]
                    # 第二次查询，使用uriID获取uri
                    query_uri = f'''
                        SELECT SUBSTR(uri,6) FROM {self.uri_table}
                        WHERE id = ?
                    '''
                    self.cursor.execute(query_uri, (uriID,))
                    uri = self.cursor.fetchone()
                    if uri:
                        entity_attributes = json.loads(entity[1])
                        result.append({
                        "start_line": entity_attributes["start_line"], 
                        "end_line": entity_attributes["end_line"], 
                        "file_path": uri[0],
                        "name": uriID_result[1]
                    })
            except Exception as e:
                print(f"{entity[0]}'s attributes fail load to json!")
        return result
    

    def close(self):
        self.cursor.close()
        self.conn.close()

# x = CKGOffline()
# res = x.search_class('ModelChoiceIteratorValue')
# print(res)
# res = x.search_function('dot')
# print(res)
# x.close()
