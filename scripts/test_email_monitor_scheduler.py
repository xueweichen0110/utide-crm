import json
from pathlib import Path
from tempfile import TemporaryDirectory

import scheduler_service


def main():
    with TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        scheduler_service.EMAIL_MONITOR_STATE = root / "state.json"
        scheduler_service.BOT_NOTIFICATION_QUEUE = root / "queue.jsonl"
        summary = {
            "sent_matches": 1,
            "reply_matches": 0,
            "sent": 4,
            "replied": 0,
            "reply_rate": 0.0,
        }
        scheduler_service.save_email_monitor_state(summary)
        assert scheduler_service.load_email_monitor_state() == summary

        original_admin_userids = scheduler_service.admin_userids
        scheduler_service.admin_userids = lambda: ["cxw", "QiGang"]
        try:
            scheduler_service.queue_bot_notification("test notification")
        finally:
            scheduler_service.admin_userids = original_admin_userids

        item = json.loads(
            scheduler_service.BOT_NOTIFICATION_QUEUE.read_text(encoding="utf-8").strip()
        )
        assert item["recipients"] == ["cxw", "QiGang"]
        assert item["message"] == "test notification"

    print("email monitor scheduler tests passed")


if __name__ == "__main__":
    main()
