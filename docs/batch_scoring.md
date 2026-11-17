# Batch scoring

> **注意：本文件描述的口径与当前代码不一致，不能作为验收依据（2026-11-07 核对）。**
> 文中的 Fit 50 / Intent 25 / Contactability 15 / Confidence 10 与 S≥85 / A≥70 / B≥50
> 在仓库任何代码中都不存在；`scripts/batch_score_leads.py` 实际为 40/30/20/10 与
> S≥90 / A≥75 / B≥55 / C≥35。线上生效的打分口径见 `docs/lead-scoring-spec.md`（V4）。

Run from the project directory:

```sh
python scripts/batch_score_leads.py --limit 5
python scripts/batch_score_leads.py --limit 5 --ai
python scripts/batch_score_leads.py --all --ai --only-unscored
python scripts/batch_score_leads.py --all --ai --apply
```

Default is dry-run: no PostgreSQL updates or WeCom sync. `--ai` can still incur
API charges. Rotate the previously exposed Kimi key before enabling AI.
Configuration and client creation reuse `lead_screening_runner.get_client`
and `LEAD_SCREENING_MODEL`; timeout is 60 seconds with one SDK retry.
Validated High-confidence existing judgments are reused. Missing configuration,
timeouts and invalid responses fall back to existing fields; exception bodies
are not printed by the batch scorer.

The existing Fit 50 / Intent 25 / Contactability 15 / Confidence 10 functions
and S>=85 / A>=70 / B>=50 thresholds remain unchanged. Kimi supplies only
commercial judgment fields. It cannot set scores, tiers or contacts.
`ai_priority_score` and `ai_value_potential_score` receive the rule total;
`ai_value_reasons` stores the breakdown. `ai_confidence` retains commercial
judgment confidence, distinct from the rule confidence component.
`--only-unscored` means `ai_value_potential_score IS NULL`; zero is scored.
Companies duplicated by trimmed, lowercase name are skipped across the table.

Apply updates one transaction per company and syncs only successful rows using
the existing WeCom mapping. Sync failure retains committed scores and existing
pending/failed retry handling. A later ordinary sync can retry these rows;
`--only-unscored` does not select already-scored rows to retry sync. The mapping
must have score field IDs configured to display numeric scores in WeCom.
No outreach emails are generated or sent by this command.

Tests: `.venv/bin/python -m unittest discover -s tests -p test_batch_score_leads.py`.
