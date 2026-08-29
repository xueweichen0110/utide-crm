import os

from dotenv import load_dotenv

from app.wecom_client import send_update_record


load_dotenv()


WEBHOOK_URL = os.getenv(
    "WECOM_SALES_ACTIVITIES_WEBHOOK_URL"
)

# 刚才自然语言测试生成的销售活动
RECORD_ID = "kjOed7"

# 销售人员字段
SALESPERSON_FIELD_ID = "fBG71M"


def main():
    if not WEBHOOK_URL:
        raise RuntimeError(
            "WECOM_SALES_ACTIVITIES_WEBHOOK_URL "
            "is not configured."
        )

    values = {
        SALESPERSON_FIELD_ID: [
            {
                "userid": "cxw"
            }
        ]
    }

    print("Testing WeCom user field...")
    print("Record ID:", RECORD_ID)
    print("Values:", values)

    result = send_update_record(
        WEBHOOK_URL,
        RECORD_ID,
        values,
    )

    print("Update result:", result)


if __name__ == "__main__":
    main()
