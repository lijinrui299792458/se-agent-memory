import json
import matplotlib.pyplot as plt
from matplotlib_venn import venn3, venn2

def read_json_array(file_path):
    """读取JSON文件，并返回第一个数组"""
    with open(file_path, 'r') as file:
        data = json.load(file)
        return data["resolved_ids"]

def main(file1, file2, file3):
    # 读取两个JSON文件中的数组
    array1 = read_json_array(file1)
    array2 = read_json_array(file2)
    array3 = read_json_array(file3)

    # 将数组转换为集合
    set1 = set(array1)
    set2 = set(array2)
    set3 = set(array3)

    for instance in set2:
        if (instance not in set1) and (instance not in set3):
            print(instance)

    # 生成维恩图
    venn = venn3([set1, set2, set3], ('0810(0814 + voting)','0813(p2p ground truth)', '0814(0813 + suspicious queue)'))
    
    # 显示维恩图
    plt.title('0911 && 0908')
    plt.savefig('venn.png')


def main_2(file1, file2):
    # 读取两个JSON文件中的数组
    array1 = read_json_array(file1)
    array2 = read_json_array(file2)

    # 将数组转换为集合
    set1 = set(array1)
    set2 = set(array2)


    # 生成维恩图
    venn = venn2([set1, set2], ('0911', '0908'))
    
    # 显示维恩图
    plt.title('0911 && 0908')
    plt.savefig('venn.png')

if __name__ == '__main__':
    file1 = '/mnt/experiments/20240911/20240911_marscode-agent-dev.0911.json'  # 替换为你的第一个JSON文件路径
    file2 = '/mnt/experiments/20240908/20240908_marscode-agent-dev.0908.json' # 替换为你的第二个JSON文件路径
    main_2(file1, file2)