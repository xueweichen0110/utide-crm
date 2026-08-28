import pandas as pd
import requests
import json
import time
import os

print("✅ 当前脚本运行目录:", os.getcwd())

# ===================== 配置区域 =====================
WEBHOOK_URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/webhook?key=4QZjsxHY6nGD7eaNRbuyEj9z8kvc9up6NX45U8HNsx2D6IawYnKtCdq2tB7ugl8PK7IzTDxot6gpxF7drOGOUb7qwJfzOPdlzcqeeey1ZGNN"

FIELD_MAPPING = {
    '客户编号': 'fAMMDy',
    '姓名': 'fCtrYd',
    '职位': 'fFZr6P',
    '部门': 'fFZruD',
    '邮箱': 'fKcQEz',
    '电话': 'fMafje',
    'WhatsApp': 'fNSaeN',
    'LinkedIn URL': 'fPHeGz',
    '首选沟通渠道': 'fRb1DU',
    '销售': 'fTfvzO',
    '状态': 'fYHGKw',
    '备注': 'ffRtfL',
    '物流': 'fjOZyQ',
    '销售活动表': 'flD43t',
    '跟进': 'fm30BG',
    '样品申请表': 'foKG78',
    '订单': 'fy52k6',
    '关联': 'f15ZEo'
}

EXCEL_FILE_PATH = "C:/Users/10097/Desktop/工作相关资料/客户资料--拆分文档终版/CPHI_Korea_2026_目标客户_客户表与联系人表.xlsx"
SHEET_NAME = "联系人表"

BATCH_SIZE = 100
RECORD_MAP_FILE = "record_map_503b_联系表.json"

SPECIAL_FIELD_TYPES = {
    'fPHeGz': 'url',
    'fKcQEz': 'url',
    'fMafje': 'phone',
    'fRb1DU': 'single_select',
    'fTfvzO': 'user',
}

def load_record_map():
    if os.path.exists(RECORD_MAP_FILE):
        with open(RECORD_MAP_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_record_map(map_data):
    with open(RECORD_MAP_FILE, "w", encoding="utf-8") as f:
        json.dump(map_data, f, ensure_ascii=False, indent=2)

def build_record(row, mapping):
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

        if field_type == 'url':
            link_text = str(val).strip()
            if field_id == 'fKcQEz' and not link_text.startswith('mailto:'):
                link_url = f"mailto:{link_text}"
            else:
                link_url = link_text
            record[field_id] = [{
                "type": "url",
                "link": link_url,
                "text": link_text
            }]
            print(f"🔗 链接字段 '{excel_col}' -> link: {link_url}, text: {link_text}")
        elif field_type == 'phone':
            # ✅ 清洗电话号码：只保留数字字符
            phone_val = ''.join(filter(str.isdigit, str(val)))
            if phone_val:
                record[field_id] = phone_val
                print(f"📞 电话字段 '{excel_col}' 原始值: '{val}' -> 清洗后: '{phone_val}'")
            else:
                print(f"⚠️ 电话字段 '{excel_col}' 清洗后为空，已跳过")
                continue
        elif field_type == 'single_select':
            record[field_id] = [{"text": str(val)}]
        elif field_type == 'user':
            print(f"⚠️ 人员字段 '{excel_col}' 需要 user_id，已跳过该字段")
            continue
        elif field_type == 'link_record':
            print(f"⚠️ 关联字段 '{excel_col}' 需要 record_id，当前未配置映射，已跳过")
            continue
        else:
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
        cust_id = str(row["客户编号"])
        record = build_record(row, FIELD_MAPPING)
        if not record:
            print(f"⚠️ 客户编号 {cust_id} 没有有效数据，跳过")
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