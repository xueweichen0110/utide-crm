import os

import scheduler_service


def main():
    original_hours = os.environ.get("MARKET_INTELLIGENCE_HOURS")
    original_timezone = os.environ.get("SCHEDULER_TIMEZONE")
    try:
        os.environ["MARKET_INTELLIGENCE_HOURS"] = "8,20"
        os.environ["SCHEDULER_TIMEZONE"] = "Asia/Shanghai"
        scheduler, sync_seconds, hours, monitor_minutes, timezone_name = (
            scheduler_service.build_scheduler()
        )
        jobs = {job.id: job for job in scheduler.get_jobs()}
        assert set(jobs) == {
            "sync_job",
            "intelligence_job",
            "email_reply_monitor_job",
        }
        assert sync_seconds == 900
        assert hours == [8, 20]
        assert monitor_minutes >= 5
        assert timezone_name == "Asia/Shanghai"
        assert jobs["intelligence_job"].max_instances == 1
        assert jobs["intelligence_job"].coalesce is True
        assert "hour='8,20'" in str(jobs["intelligence_job"].trigger)

        isolated, *_ = scheduler_service.build_scheduler(mode="intelligence")
        assert {job.id for job in isolated.get_jobs()} == {"intelligence_job"}
        try:
            scheduler_service.build_scheduler(mode="invalid")
        except ValueError:
            pass
        else:
            raise AssertionError("unknown scheduler mode should fail")

        os.environ["MARKET_INTELLIGENCE_HOURS"] = "25"
        try:
            scheduler_service._intelligence_hours()
        except ValueError:
            pass
        else:
            raise AssertionError("invalid intelligence hour should fail")
    finally:
        if original_hours is None:
            os.environ.pop("MARKET_INTELLIGENCE_HOURS", None)
        else:
            os.environ["MARKET_INTELLIGENCE_HOURS"] = original_hours
        if original_timezone is None:
            os.environ.pop("SCHEDULER_TIMEZONE", None)
        else:
            os.environ["SCHEDULER_TIMEZONE"] = original_timezone

    print("market intelligence scheduler tests passed")


if __name__ == "__main__":
    main()
