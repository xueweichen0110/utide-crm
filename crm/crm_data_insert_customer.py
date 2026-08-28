import pandas as pd
import requests
import json
import time
import os

###--------------------------------------------
##使用时需要替换webhook_url
##以及表存放的位置
###--------------------------------------------

print("✅ 当前脚本运行目录:", os.getcwd())

# ===================== 配置区域 =====================
WEBHOOK_URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/webhook?key=4unPSGZTAwvqakKUai8uzowDIugqk7MQCKbx2XG9jpjGB0gTUEIRlF6tl32xqxzYYlROYSeBCf0uPuTpUjLs93uiIYSc7ahf0YsCofzeM7bu"

# ===== 客户表字段映射（Excel列名 -> 字段ID） =====
FIELD_MAPPING = {
    '客户名称': 'f1r1PC',
    '客户类型': 'f35q4A',      # 多选
    '国家|地区': 'f3tCcU',
    '客户来源': 'f7GD67',      # 单选
    # '销售': 'f8eZqC',        # 人员字段，需要 user_id，暂时注释
    # '意向产品': 'fGyQDJ',    # 关联字段，需要 record_id，暂时注释
    '状态': 'f9351K',          # 单选
    '预计采购量(g)': 'fBUbWX', # 数字
    '客户评级': 'fD1nV3',      # 单选
    '评级调整原因': 'fSKnqr',
    '评级依据': 'fGpoqL',
    '负责人确认状态': 'fM9q4W', # 单选
    '采购频率': 'fTEIJO',      # 单选
    '备注': 'fWkrg2',
    '州|省份':'fTbE8q',
    "城市":"fOUO2o",
    # '联系人': 'fXIjFR',      # 关联字段，需要 record_id，暂时注释
    # '物流': 'fYPtnQ',        # 关联字段，暂时注释
    # '销售活动表': 'fatEdk',  # 关联字段，暂时注释
    # '跟进': 'fbs6g0',        # 关联字段，暂时注释
    # '样品申请表': 'fi2KVE',  # 关联字段，暂时注释
    # '订单': 'flP8fd',        # 关联字段，暂时注释
    # '关联销售活动': 'fh14Q5', # 关联字段，暂时注释
    # '关联样品': 'f9ZFNk',    # 关联字段，暂时注释
    # '关联物流': 'fplxF1',    # 关联字段，暂时注释
    # '关联跟进': 'f9Exzq',    # 关联字段，暂时注释
    # '关联订单明细': 'fIDEzb', # 关联字段，暂时注释
}

# ===== 特殊字段类型配置 =====
# 类型：'text', 'single_select', 'multiple_select', 'number', 'user', 'link_record'
SPECIAL_FIELD_TYPES = {
    'f35q4A': 'multiple_select', # 客户类型（多选）
    'f7GD67': 'single_select',   # 客户来源（单选）
    'f8eZqC': 'user',            # 销售（人员字段）
    'f9351K': 'single_select',   # 状态（单选）
    'fBUbWX': 'number',          # 预计采购量(g)（数字）
    'fD1nV3': 'single_select',   # 客户评级（单选）
    'fM9q4W': 'single_select',   # 负责人确认状态（单选）
    'fTEIJO': 'single_select',   # 采购频率（单选）
    'fGyQDJ': 'link_record',     # 意向产品（关联）
    'fXIjFR': 'link_record',     # 联系人（关联）
    'fYPtnQ': 'link_record',     # 物流（关联）
    'fatEdk': 'link_record',     # 销售活动表（关联）
    'fbs6g0': 'link_record',     # 跟进（关联）
    'fi2KVE': 'link_record',     # 样品申请表（关联）
    'flP8fd': 'link_record',     # 订单（关联）
    'fh14Q5': 'link_record',     # 关联销售活动（关联）
    'f9ZFNk': 'link_record',     # 关联样品（关联）
    'fplxF1': 'link_record',     # 关联物流（关联）
    'f9Exzq': 'link_record',     # 关联跟进（关联）
    'fIDEzb': 'link_record',     # 关联订单明细（关联）
}
# ===================================================

EXCEL_FILE_PATH = "C:/Users/10097/Desktop/工作相关资料/客户资料--拆分文档终版/CPHI_Korea_2026_目标客户_客户表与联系人表.xlsx"  # 请修改为实际路径
if not os.path.exists(EXCEL_FILE_PATH):
    print(f"文件不存在：{EXCEL_FILE_PATH}")
    print("请检查路径是否正确。")
    exit()
SHEET_NAME = "客户表"   # 请修改为实际工作表名称

BATCH_SIZE = 100
RECORD_MAP_FILE = "record_map_客户表18号.json"

def load_record_map():
    if os.path.exists(RECORD_MAP_FILE):
        with open(RECORD_MAP_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_record_map(map_data):
    with open(RECORD_MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(map_data, f, ensure_ascii=False, indent=2)

def build_record(row, mapping):
    """从行数据和映射构建记录，根据字段类型自动适配 API 格式"""
    record = {}
    for excel_col, field_id in mapping.items():
        try:
            val = row[excel_col]
        except KeyError:
            print(f"⚠️ 列 '{excel_col}' 不存在于 Excel 中，已跳过")
            continue
        if pd.isna(val):
            continue
        if isinstance(val, str) and val.strip() == '':
            continue

        field_type = SPECIAL_FIELD_TYPES.get(field_id, 'text')

        if field_type == 'text':
            # 文本字段：[{"type":"text","text":"..."}]
            record[field_id] = [{"type": "text", "text": str(val)}]

        elif field_type == 'single_select':
            # 单选字段：[{"text":"..."}]
            record[field_id] = [{"text": str(val)}]

        elif field_type == 'multiple_select':
            # 多选字段：[{"text":"选项1"}, {"text":"选项2"}]
            # 支持用逗号、分号或顿号分隔多个值
            val_str = str(val)
            # 如果包含分隔符，拆分
            if ',' in val_str:
                items = [item.strip() for item in val_str.split(',') if item.strip()]
            elif ';' in val_str:
                items = [item.strip() for item in val_str.split(';') if item.strip()]
            elif '、' in val_str:
                items = [item.strip() for item in val_str.split('、') if item.strip()]
            else:
                items = [val_str.strip()]
            record[field_id] = [{"text": item} for item in items]

        elif field_type == 'number':
            # 数字字段：直接传数值
            try:
                record[field_id] = float(val)
            except ValueError:
                print(f"⚠️ 数字字段 '{excel_col}' 值 '{val}' 无法转换为数字，已跳过")
                continue

        elif field_type == 'user':
            # 人员字段：需要 user_id，Excel中的姓名无法直接使用
            print(f"⚠️ 人员字段 '{excel_col}' 需要 user_id，已跳过该字段")
            continue

        elif field_type == 'link_record':
            # 关联字段：[{"record_id":"..."}]（暂未启用）
            print(f"⚠️ 关联字段 '{excel_col}' 需要 record_id，当前未配置映射，已跳过")
            continue

        else:
            # 默认按文本处理
            record[field_id] = [{"type": "text", "text": str(val)}]

    return record

def send_add_records(records):
    payload = {"add_records": [{"values": rec} for rec in records]}
    headers = {"Content-Type": "application/json"}
    try:
        resp = requests.post(WEBHOOK_URL, json=payload, headers=headers, timeout=10)
        result = resp.json()
        print(f"📥 完整响应: {json.dumps(result, ensure_ascii=False, indent=2)}")

        if result.get("errcode") == 0:
            add_records_data = result.get("add_records", [])
            print(f"📊 本批次实际写入: {len(add_records_data)} 条")
            if add_records_data:
                rid_list = [r.get("record_id") for r in add_records_data if r.get("record_id")]
                print(f"✅ 解析到 {len(rid_list)} 个 record_ids")
                return True, rid_list
            else:
                print("⚠️ errcode=0 但未返回 add_records")
                return False, []
        else:
            print(f"❌ 批次写入失败: {result.get('errmsg')} errcode={result.get('errcode')}")
            return False, []
    except Exception as e:
        print(f"❌ 请求异常: {e}")
        return False, []

def main():
    df = pd.read_excel(EXCEL_FILE_PATH, sheet_name=SHEET_NAME)
    print(f"📄 共读取 {len(df)} 行数据")
    print("📋 Excel 列名:", df.columns.tolist())

    record_map = load_record_map()

    add_batch = []
    for idx, row in df.iterrows():
        # 使用“客户名称”作为唯一标识（如果客户名称为空，使用行号）
        try:
            cust_id = str(row["客户名称"])
            if not cust_id or cust_id == 'nan':
                cust_id = f"row_{idx}"
        except:
            cust_id = f"row_{idx}"

        record = build_record(row, FIELD_MAPPING)
        if not record:
            print(f"⚠️ 客户 {cust_id} 没有有效数据，跳过")
            continue
        add_batch.append((cust_id, record))

    total_add = len(add_batch)
    print(f"\n待新增：{total_add} 条")
    for i in range(0, total_add, BATCH_SIZE):
        slice_data = add_batch[i:i+BATCH_SIZE]
        batch_cust_no = [item[0] for item in slice_data]
        batch_payload = [item[1] for item in slice_data]

        ok, rid_list = send_add_records(batch_payload)
        if ok and len(rid_list) == len(batch_payload):
            print(f"✅ 本批次成功 {len(rid_list)} 条")
            for cust_no, rid in zip(batch_cust_no, rid_list):
                record_map[cust_no] = rid
            save_record_map(record_map)
        else:
            print(f"⚠️ 该批次返回数量不匹配，提交 {len(batch_payload)} 条，返回 {len(rid_list)} 个 record_ids")
            print("   ❌ 本次不保存映射，需人工检查")
        time.sleep(0.4)

    print("\n🎉 全部处理完成！")

if __name__ == "__main__":
    main()