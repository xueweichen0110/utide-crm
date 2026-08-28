# #这个版本是可以读取json文件，全部行数据的映射，不用复制粘贴
# import requests
# import json
# import time
#
# # ========== 配置 ==========
# WEBHOOK_URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/webhook?key=4WfKB9FkTcfEVeObXbIu5CLylMULhfY9HxwstIXFOI1FzGZwQXsjEJAsfTznUGxF1BWjt9zUSAqFtnOPrv5tTyc2j2vWO1WW1aEwlHIYqxs5"
# RECORD_MAP_FILE = "record_map1.json"  # 存放 {"客户编号": "record_id"} 的映射
# FIELD_ID_COUNTRY = "fXOAcz"  # 国家字段的 ID（请替换为实际值）
# NEW_COUNTRY_VALUE = "000000"  # 要修改成的值
# BATCH_SIZE = 100
#
#
# # ===========================
#
# def load_record_map():
#     with open(RECORD_MAP_FILE, "r", encoding="utf-8") as f:
#         return json.load(f)
#
#
# def send_update_records(update_list):
#     payload = {"update_records": update_list}
#     headers = {"Content-Type": "application/json"}
#     try:
#         resp = requests.post(WEBHOOK_URL, json=payload, headers=headers, timeout=10)
#         result = resp.json()
#         if result.get("errcode") == 0:
#             print(f"✅ 更新 {len(update_list)} 条成功")
#             return True
#         else:
#             print(f"❌ 更新失败: {result}")
#             return False
#     except Exception as e:
#         print(f"❌ 请求异常: {e}")
#         return False
#
#
# def main():
#     record_map = load_record_map()
#     # 构建更新数据
#     update_batch = []
#     for cust_no, record_id in record_map.items():
#         # 构造只包含国家字段的 values
#         values = {
#             FIELD_ID_COUNTRY: [{"type": "text", "text": NEW_COUNTRY_VALUE}]
#         }
#         update_batch.append({
#             "record_id": record_id,
#             "values": values
#         })
#
#     print(f"📋 共 {len(update_batch)} 条记录需要更新")
#
#     # 分批更新
#     total = len(update_batch)
#     for i in range(0, total, BATCH_SIZE):
#         batch = update_batch[i:i + BATCH_SIZE]
#         send_update_records(batch)
#         time.sleep(0.4)
#
#     print("🎉 全部更新完成！")
#
#
# if __name__ == "__main__":
#     main()
#
#

#这个版本更加灵活，比如想要那几行几列的数据，
# import requests
# import json
# import time
#
# # ============================================================
# # 1. 配置区域 —— 请按您的实际情况修改
# # ============================================================
#
# # 您从“接收外部数据”中获取的 Webhook 地址
# WEBHOOK_URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/webhook?key=4WfKB9FkTcfEVeObXbIu5CLylMULhfY9HxwstIXFOI1FzGZwQXsjEJAsfTznUGxF1BWjt9zUSAqFtnOPrv5tTyc2j2vWO1WW1aEwlHIYqxs5"
#
# # 客户编号 -> record_id 的映射（格式：{"客户编号": "record_id", ...}）
# # 这个映射通常是由您之前新增记录时保存下来的
# RECORD_MAP = {
#   "1": "F5YVw4",
#   "2": "m45wLj",
#   "3": "QHaUMb",
#   "4": "LsmuNV",
#   "5": "QhgnYP",
#   "6": "tCSVEo",
#   "7": "TXhl9F",
#   "8": "6g3AJ0",
#   "9": "n94vBe",
#   "10": "iJkAtO",
#   "11": "s5e5Xm",
#   "12": "PAJmPD",
#   "13": "SGGHIq",
#   "14": "BylVrH",
#   "15": "d6rhOm",
#   "16": "kRNLe4",
#   "17": "u0IKhc",
#   "18": "SAPy4d",
#   "19": "64xLcn",
#   "20": "PtzNib",
# }
#
# # 需要更新的字段及其新值（字段ID -> 新文本）
# FIELD_UPDATES = {
#     "fWds3K": "商务",
#     "fXOAcz": "00000",
#     "flEw5K": "已跟进",
#     # 如需更新更多字段，按此格式继续添加
# }
#
# # 每次批量更新的记录数（建议不超过 50）
# BATCH_SIZE = 20
#
# # ============================================================
#
# def send_update_records(update_list):
#     """
#     发送更新请求
#     update_list: [{"record_id": "xxx", "values": {"字段ID": [{"type":"text","text":"新值"}]}}, ...]
#     """
#     payload = {"update_records": update_list}
#     headers = {"Content-Type": "application/json"}
#     try:
#         resp = requests.post(WEBHOOK_URL, json=payload, headers=headers, timeout=10)
#         result = resp.json()
#         if result.get("errcode") == 0:
#             print(f"✅ 成功更新 {len(update_list)} 条记录")
#             return True
#         else:
#             print(f"❌ 更新失败: {result}")
#             return False
#     except Exception as e:
#         print(f"❌ 请求异常: {e}")
#         return False
#
# def main():
#     if not RECORD_MAP:
#         print("⚠️ RECORD_MAP 为空，没有可更新的记录。")
#         return
#
#     # 构造更新列表
#     update_list = []
#     for cust_id, record_id in RECORD_MAP.items():
#         values = {}
#         for field_id, new_text in FIELD_UPDATES.items():
#             # 文本类型字段的更新格式
#             values[field_id] = [{"type": "text", "text": new_text}]
#         update_list.append({
#             "record_id": record_id,
#             "values": values
#         })
#
#     total = len(update_list)
#     print(f"📝 共需更新 {total} 条记录")
#
#     # 分批更新
#     for i in range(0, total, BATCH_SIZE):
#         batch = update_list[i:i + BATCH_SIZE]
#         print(f"正在更新第 {i + 1}~{min(i + BATCH_SIZE, total)} 条...")
#         send_update_records(batch)
#         time.sleep(0.3)  # 避免触发频率限制
#
#     print("🎉 全部更新完成！")
#
# if __name__ == "__main__":
#     main()




#现在这个版本能够根据excel中的数据进行更新，不局限于同时只能跟新一种内容
import requests
import json
import time
import pandas as pd
import os

# ============================================================
# 1. 配置区域 —— 请按您的实际情况修改
# ============================================================

WEBHOOK_URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/webhook?key=4WfKB9FkTcfEVeObXbIu5CLylMULhfY9HxwstIXFOI1FzGZwQXsjEJAsfTznUGxF1BWjt9zUSAqFtnOPrv5tTyc2j2vWO1WW1aEwlHIYqxs5"

# 客户编号 -> record_id 的映射
RECORD_MAP = {
    "10": "iJkAtO",
    "11": "s5e5Xm",
    "12": "PAJmPD",
    "13": "SGGHIq",
    "14": "BylVrH",
    "15": "d6rhOm",
    "16": "kRNLe4",
    "17": "u0IKhc",
    "18": "SAPy4d",
    "19": "64xLcn",
    "20": "PtzNib",
}

# ========== 统一更新配置（所有行更新为同一个值） ==========
# 格式：字段ID -> 统一值
UNIFORM_UPDATES = {
     "flEw5K": "已跟进",      # 所有行的"销售团队负责人"改为"张三"
    # "flEw5K": "已跟进",    # 所有行的"状态"改为"已跟进"
}
# 如果不需要统一更新，保持空字典 {}

# ========== Excel 逐行更新配置 ==========
EXCEL_FILE_PATH = "C:/Users/10097/Desktop/test更新.xlsx"

# Excel 列名 -> 字段ID 的映射（从 Excel 逐行读取不同值）
EXCEL_TO_FIELD = {
    "销售": "fZGoqT",
    "销售团队负责人": "fNs1Md",
    "销售团队": "f1NYUw",
}

# 匹配方式：True=行顺序匹配（不需要"客户编号"列），False=按"客户编号"列匹配
USE_ROW_ORDER = True

# 当某行在 RECORD_MAP 中找不到对应键时，是否跳过（仅当 USE_ROW_ORDER=False 时生效）
SKIP_IF_NOT_FOUND = True

# 默认值（当找不到对应键且不跳过时使用，逐行更新未覆盖的字段）
DEFAULT_VALUES = {
    # "fZGoqT": "默认销售",
    # "fNs1Md": "默认负责人",
    # "f1NYUw": "默认团队",
}
# ============================================

BATCH_SIZE = 20

# ============================================================


def load_update_data_from_excel(file_path, excel_to_field, record_keys, use_row_order=True):
    """
    从 Excel 加载逐行更新数据
    返回: dict {客户编号: {字段ID: 新值, ...}, ...}
    """
    if not os.path.exists(file_path):
        print(f"⚠️ Excel 文件不存在: {file_path}")
        return {}

    df = pd.read_excel(file_path)
    print(f"📄 从 Excel 读取了 {len(df)} 行数据")
    print(f"📋 Excel 列名: {df.columns.tolist()}")

    data_map = {}

    if use_row_order:
        print("🔄 使用行顺序匹配模式（Excel 行顺序与 RECORD_MAP 键顺序一一对应）")
        for idx, (_, row) in enumerate(df.iterrows()):
            if idx >= len(record_keys):
                print(f"⚠️ Excel 行数 ({len(df)}) 超过 RECORD_MAP 条目数 ({len(record_keys)})，后续行被忽略")
                break
            key = record_keys[idx]
            values = {}
            for excel_col, field_id in excel_to_field.items():
                val = row[excel_col]
                if pd.isna(val):
                    continue
                if isinstance(val, str) and val.strip() == '':
                    continue
                values[field_id] = [{"type": "text", "text": str(val)}]
            if values:
                data_map[key] = values
            else:
                print(f"⚠️ 第 {idx+1} 行没有有效数据，跳过")
    else:
        match_col = "客户编号"
        if match_col not in df.columns:
            print(f"⚠️ Excel 中缺少匹配列 '{match_col}'，请添加或设置 USE_ROW_ORDER=True")
            return {}
        for _, row in df.iterrows():
            if pd.isna(row[match_col]):
                continue
            key = str(row[match_col]).strip()
            if not key:
                continue
            values = {}
            for excel_col, field_id in excel_to_field.items():
                val = row[excel_col]
                if pd.isna(val):
                    continue
                if isinstance(val, str) and val.strip() == '':
                    continue
                values[field_id] = [{"type": "text", "text": str(val)}]
            if values:
                data_map[key] = values

    print(f"✅ 从 Excel 解析到 {len(data_map)} 条有效更新数据")
    return data_map


def send_update_records(webhook_url, update_list):
    payload = {"update_records": update_list}
    headers = {"Content-Type": "application/json"}
    try:
        resp = requests.post(webhook_url, json=payload, headers=headers, timeout=10)
        result = resp.json()
        if result.get("errcode") == 0:
            print(f"✅ 成功更新 {len(update_list)} 条记录")
            return True
        else:
            print(f"❌ 更新失败: {result}")
            return False
    except Exception as e:
        print(f"❌ 请求异常: {e}")
        return False


def main():
    print("📂 正在加载 Excel 更新数据...")
    record_keys = list(RECORD_MAP.keys())
    excel_data = load_update_data_from_excel(
        EXCEL_FILE_PATH,
        EXCEL_TO_FIELD,
        record_keys,
        use_row_order=USE_ROW_ORDER
    )

    # 如果没有 Excel 数据且没有统一更新和默认值，则退出
    if not excel_data and not UNIFORM_UPDATES and not DEFAULT_VALUES:
        print("❌ 没有配置任何更新数据，程序退出。")
        return

    # 构造更新列表
    update_list = []
    skipped_count = 0

    for cust_id, record_id in RECORD_MAP.items():
        # 1. 先构建统一更新值（所有行相同）
        values = {}
        for field_id, new_text in UNIFORM_UPDATES.items():
            values[field_id] = [{"type": "text", "text": new_text}]

        # 2. 如果有 Excel 逐行数据，则叠加（覆盖统一值）
        if cust_id in excel_data:
            for field_id, val in excel_data[cust_id].items():
                values[field_id] = val  # 覆盖统一值
        else:
            # 如果没有 Excel 数据，且不是行顺序模式（需要匹配），则可能跳过
            if not USE_ROW_ORDER and SKIP_IF_NOT_FOUND:
                print(f"⚠️ 客户编号 {cust_id} 在 Excel 中未找到，已跳过")
                skipped_count += 1
                continue
            # 否则，只使用统一值（如果存在）或默认值
            if not values and DEFAULT_VALUES:
                # 如果统一值为空，使用默认值
                for field_id, default_val in DEFAULT_VALUES.items():
                    values[field_id] = [{"type": "text", "text": default_val}]
                print(f"ℹ️ 客户编号 {cust_id} 使用默认值")
            elif not values:
                print(f"⚠️ 客户编号 {cust_id} 没有更新数据且无默认值，已跳过")
                skipped_count += 1
                continue

        # 如果 values 不为空，则加入更新列表
        if values:
            update_list.append({
                "record_id": record_id,
                "values": values
            })
        else:
            skipped_count += 1

    total = len(update_list)
    if skipped_count > 0:
        print(f"⚠️ 共跳过 {skipped_count} 条记录（无有效更新数据）")
    print(f"📝 共需更新 {total} 条记录")

    if total == 0:
        print("⚠️ 没有需要更新的记录，程序退出。")
        return

    # 分批更新
    for i in range(0, total, BATCH_SIZE):
        batch = update_list[i:i + BATCH_SIZE]
        print(f"正在更新第 {i + 1}~{min(i + BATCH_SIZE, total)} 条...")
        send_update_records(WEBHOOK_URL, batch)
        time.sleep(0.3)

    print("🎉 全部更新完成！")


if __name__ == "__main__":
    main()