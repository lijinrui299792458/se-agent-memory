import aiohttp
import asyncio
import time
import math
import os

p2p_ground_truth = {}
current_file_path = os.path.abspath(__file__)
current_directory = os.path.dirname(current_file_path)
with open(current_directory + "/p2p_result_lite_verified_merged.json", 'r') as file:
    rawdata = file.read()
    import json
    p2p_result = json.loads(rawdata)
    for item in p2p_result:
        p2p_ground_truth[item["instance_id"]] = {}
        p2p_ground_truth[item["instance_id"]]["cost_time"] = math.ceil(item["cost_time"])
        p2p_ground_truth[item["instance_id"]]["difference"] = item["difference"]

async def run_post_model_patch(instance_id, patch):
    try:
        url = "http://eval-service.example.com/swe_bench_add/add"
        payload = {
            "instance_id": instance_id,
            "model_patch": patch,
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload) as response:
                result = await response.json()
                print(result)
                return result
    except Exception as err:
        print(err)
        return {"message": "connect to server failed"}

async def query_server(id):
    url = f"http://eval-service.example.com/swe_bench_add/result/{id}"
    
    try:
        # 发送HTTP GET请求到服务器
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                result = await response.json()
                
                # 打印服务器的响应
                print('Server response:', result)
                
                # 返回响应中的数据
                return result
    except Exception as error:
        print('Error while querying the server:', error)
        return None

async def start_periodic_query(id, instance_id, patch, max_duration=300, max_retries=1):
    start_time = time.time()
    retries = 0

    while retries < max_retries:
        while time.time() - start_time < max_duration:
            try:
                result = await query_server(id)
                if result:
                    if result.get('error') == 'Result not ready.':
                        print('Result not ready, continuing to poll...')
                        await asyncio.sleep(15)  # 15秒后再次查询
                    elif 'result' in result and 'output' in result:
                        return result
                    else:
                        print('Unexpected response:', result)
                        return result
            except Exception as error:
                print('Error during polling:', error)

        # 如果超过max_duration还没有拿到结果，重新发一次请求
        retries += 1
        print(f'Max duration reached: restarting query (retries left: {max_retries - retries})')
        start_time = time.time()
        result = await run_post_model_patch(instance_id, patch)
        id = result.get("process_id")

    print('Max retries reached, stopping polling.')
    return None

async def run_p2p_verify(instance_id, patch):
    result = await run_post_model_patch(instance_id, patch)
    process_id = result.get("process_id")
    time_limit = p2p_ground_truth[instance_id]["cost_time"] * 2 + 100
    print(f"instance_id: {instance_id}, p2p time limit: {time_limit}")
    try:
        final_result = await start_periodic_query(process_id, instance_id, patch, max_duration=time_limit)
        if final_result and final_result.get('result'):
            print('Result is ready:', final_result)
            return True
        else:
            if final_result:
                difference_list = final_result.get('output')
                for difference in difference_list:
                    if difference not in p2p_ground_truth[instance_id]["difference"]:
                        print('Result is ready:', final_result)
                        return False
                final_result["result"] = True
                print('Result is ready:', final_result)
                return True
            print('Result is ready:', final_result)
            return False
    except Exception as error:
        print('Error during polling:', error)

async def run_p2p_verify_async(instance_patch_list):
    tasks = [run_p2p_verify(instance_id, patch) for instance_id, patch in instance_patch_list]
    results = await asyncio.gather(*tasks)
    return results

async def run_p2p_verify_tuple_async(instance_patch_tuple_list):
    tasks = [run_p2p_verify(instance_id, patch_tuple[0]) for instance_id, patch_tuple in instance_patch_tuple_list]
    results = await asyncio.gather(*tasks)
    return results

# 用法示例
if __name__ == '__main__':

    with open(os.path.expanduser("./marscode_agent/data/swebench-lite.json"), 'r') as file:
        rawdata = file.read()
        import json
        jsonList = json.loads(rawdata)

    swe_bench_lite = jsonList

    more_than_seven_minutes = set({'astropy__astropy-14365', 'pytest-dev__pytest-11143', 'django__django-16139', 'matplotlib__matplotlib-24149', 'django__django-11001', 'django__django-14915', 'django__django-15320', 'django__django-13925', 'django__django-13315', 'sympy__sympy-20212', 'django__django-15781', 'sympy__sympy-18532', 'sympy__sympy-17022', 'django__django-16229', 'sympy__sympy-14774', 'django__django-12497', 'django__django-13230', 'sympy__sympy-15609', 'sympy__sympy-24213', 'sympy__sympy-15308', 'django__django-14608', 'sympy__sympy-20442', 'sympy__sympy-18057', 'django__django-12286', 'sympy__sympy-12171', 'django__django-14672', 'django__django-13710', 'django__django-11099', 'scikit-learn__scikit-learn-13779', 'django__django-16046', 'django__django-14155', 'django__django-13933', 'sympy__sympy-13773', 'scikit-learn__scikit-learn-13497', 'django__django-14787', 'django__django-15498', 'django__django-12184', 'sympy__sympy-22005', 'matplotlib__matplotlib-26020', 'django__django-15790', 'pydata__xarray-4248', 'scikit-learn__scikit-learn-10949', 'django__django-10914', 'django__django-14730', 'django__django-12470', 'pydata__xarray-4094', 'django__django-12308', 'django__django-10924', 'django__django-11815', 'django__django-14238', 'django__django-12708', 'matplotlib__matplotlib-23964', 'django__django-13028', 'pylint-dev__pylint-5859'})

    more_than_ten_minutes = set({'django__django-16046', 'sympy__sympy-24213', 'django__django-14608', 'django__django-14787', 'django__django-15498', 'django__django-14238', 'django__django-10914', 'django__django-11099', 'sympy__sympy-18532', 'django__django-13315', 'django__django-16229', 'django__django-12497', 'django__django-12308', 'django__django-14915', 'scikit-learn__scikit-learn-13497', 'sympy__sympy-22005', 'django__django-12286', 'sympy__sympy-20212', 'matplotlib__matplotlib-23964', 'django__django-16139', 'django__django-12708'})

    more_than_ten_minutes_2 = set({'sympy__sympy-24213', 'sympy__sympy-20212', 'scikit-learn__scikit-learn-13497', 'django__django-12708', 'django__django-13315', 'django__django-14608', 'django__django-14915'})

    swe_bench_lite_ten = []

    for item in swe_bench_lite:
        if item["instance_id"] in more_than_ten_minutes_2:
            swe_bench_lite_ten.append(item)



    instance_patch_list = [
        ('django__django-15202', "diff --git a/django/core/validators.py b/django/core/validators.py\n--- a/django/core/validators.py\n+++ b/django/core/validators.py\n@@ -108,15 +108,16 @@ def __call__(self, value):\n             raise ValidationError(self.message, code=self.code, params={'value': value})\n \n         # Then check full URL\n+        try:\n+            splitted_url = urlsplit(value)\n+        except ValueError:\n+            raise ValidationError(self.message, code=self.code, params={'value': value})\n         try:\n             super().__call__(value)\n         except ValidationError as e:\n             # Trivial case failed. Try for possible IDN domain\n             if value:\n-                try:\n-                    scheme, netloc, path, query, fragment = urlsplit(value)\n-                except ValueError:  # for example, \"Invalid IPv6 URL\"\n-                    raise ValidationError(self.message, code=self.code, params={'value': value})\n+                scheme, netloc, path, query, fragment = splitted_url\n                 try:\n                     netloc = punycode(netloc)  # IDN -> ACE\n                 except UnicodeError:  # invalid domain part\n@@ -127,7 +128,7 @@ def __call__(self, value):\n                 raise\n         else:\n             # Now verify IPv6 in the netloc part\n-            host_match = re.search(r'^\\[(.+)\\](?::\\d{1,5})?$', urlsplit(value).netloc)\n+            host_match = re.search(r'^\\[(.+)\\](?::\\d{1,5})?$', splitted_url.netloc)\n             if host_match:\n                 potential_ip = host_match[1]\n                 try:\n@@ -139,7 +140,7 @@ def __call__(self, value):\n         # section 3.1. It's defined to be 255 bytes or less, but this includes\n         # one byte for the length of the name and one byte for the trailing dot\n         # that's used to indicate absolute names in DNS.\n-        if len(urlsplit(value).hostname) > 253:\n+        if splitted_url.hostname is None or len(splitted_url.hostname) > 253:\n             raise ValidationError(self.message, code=self.code, params={'value': value})\n \n \n"),
        ('django__django-14999', "diff --git a/django/db/migrations/operations/models.py b/django/db/migrations/operations/models.py\n--- a/django/db/migrations/operations/models.py\n+++ b/django/db/migrations/operations/models.py\n@@ -320,12 +320,13 @@ def database_forwards(self, app_label, schema_editor, from_state, to_state):\n         new_model = to_state.apps.get_model(app_label, self.new_name)\n         if self.allow_migrate_model(schema_editor.connection.alias, new_model):\n             old_model = from_state.apps.get_model(app_label, self.old_name)\n+            old_db_table = old_model._meta.db_table\n+            new_db_table = new_model._meta.db_table\n+            # Don't alter when a table name is not changed.\n+            if old_db_table == new_db_table:\n+                return\n             # Move the main table\n-            schema_editor.alter_db_table(\n-                new_model,\n-                old_model._meta.db_table,\n-                new_model._meta.db_table,\n-            )\n+            schema_editor.alter_db_table(new_model, old_db_table, new_db_table)\n             # Alter the fields pointing to us\n             for related_object in old_model._meta.related_objects:\n                 if related_object.related_model == old_model:\n"),
    ]

    instance_patch_list_list = []

    chunk_size = 21
    list_of_lists = [
        [(d["instance_id"], d["patch"]) for d in swe_bench_lite_ten[i:i + chunk_size]] 
        for i in range(0, len(swe_bench_lite_ten), chunk_size)
    ]

    for list_ in list_of_lists:
        results = asyncio.run(run_p2p_verify_async(list_))
        for result in results:
            print(result)

    # results = asyncio.run(run_p2p_verify_async(instance_patch_list))

    # for result in results:
        # print(result)