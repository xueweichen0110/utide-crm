# 企微外联工作台 MVP — 配置与验收

## 本次范围
保留现有“市场情报”和“AI客户线索筛选”两张企微表。数据库内部新增邮件事件表，不增加销售需要维护的企微表。
代码已实现：字段映射、邮件头分类、历史邮件关联、重复扫描去重、96小时待办、人工确认回复、管理员机器人指令和统计。
未执行：线上数据库迁移、真实邮箱扫描、企微字段创建、仪表盘创建、客户导入及发送邮件。请先备份数据库再迁移。

## 1. 数据库迁移
项目目录运行：
```bash
cd /Users/xueweichen/utide-crm-poc
PYTHONPATH=. .venv/bin/python scripts/migrate_outreach_workbench.py
PYTHONPATH=. .venv/bin/python scripts/migrate_outreach_workbench.py --apply
```
第二条才写数据库。迁移013只新增字段和内部事件表，可重复执行。依赖原有001–012及lead_screening_results表已建立。
迁移后重启API、企微机器人和调度器，使新代码和.env生效。不要在迁移完成前启用新监控。
没有读取旧Excel或导入其40家公司；Excel中的Gmail历史不会自动出现在企微邮箱。历史已发送标记不能反推真实Message-ID或确认送达。

## 2. 企微字段清单
先检查已有字段；完全同义且类型一致的可复用，不要覆盖原来的首次邮件发送时间。
把实际ID写入本地.env，空值表示不向企微同步该字段。

|企微名称|类型|环境变量|
|---|---|---|
|客户细分|文本|WECOM_LEAD_SCREENING_SEGMENT_FIELD_ID|
|邮件发送次数|数字|WECOM_LEAD_SCREENING_SEND_COUNT_FIELD_ID|
|邮件投递状态|单选|WECOM_LEAD_SCREENING_DELIVERY_STATUS_FIELD_ID|
|回复审核状态|单选|WECOM_LEAD_SCREENING_REPLY_STATUS_FIELD_ID|
|最近邮件发送时间|日期时间|WECOM_LEAD_SCREENING_LAST_SENT_AT_FIELD_ID|
|下一步行动|文本|WECOM_LEAD_SCREENING_NEXT_ACTION_FIELD_ID|
|下次跟进时间|日期时间|WECOM_LEAD_SCREENING_NEXT_FOLLOWUP_FIELD_ID|
|外联负责人|成员|WECOM_LEAD_SCREENING_OWNER_FIELD_ID|
|禁止触达|复选框|WECOM_LEAD_SCREENING_DO_NOT_CONTACT_FIELD_ID|
|联系方式来源|URL|WECOM_LEAD_SCREENING_CONTACT_SOURCE_FIELD_ID|
|活动批次|文本|WECOM_LEAD_SCREENING_CAMPAIGN_FIELD_ID|

客户细分、来源、负责人不会根据公司名称猜测；本次只添加存储和映射，尚无自动补全。
现有邮件触达状态、回复情绪、有效回复字段继续保留。

投递状态选项须按程序值设置：
- unknown：未核实
- sent_unconfirmed：已发送，未确认送达
- delivered：人工/可靠回执确认送达
- bounced：人工确认退信

回复审核状态选项：
- unknown：未核实
- awaiting：等待回复
- auto_reply：自动回复
- failure_notice：投递通知待复核（不直接视为硬退信）
- unreviewed：收到相关回信，待人工确认
- human_reply：确认人工回复
- positive：确认有效正面回复
- negative：确认负面回复

## 3. 机器人操作
管理员和Mac本机控制台支持：
- 查看外联概览
- 今日待跟进
- 查看退信客户（包含待复核投递通知）
- 查看待复核回复
- 查看重复发送风险
- 确认退信 LS-000020
- 确认人工回复 LS-000020
- 确认有效回复 LS-000020
- 确认负面回复 LS-000020
- 禁止触达 LS-000020

替换为实际编号。状态更改会要求二次确认，确认令牌绑定发起人、10分钟有效、一次性消费。
负面回复会保守地设置禁止触达；有效回复表示人工确认正面且有效。人工回复不自动等于有效回复。
写入后标记pending，等待既有同步任务；也可以手动运行现有同步脚本。
普通销售、manager和intelligence角色当前不开放AI客户池。原CRM归属数据接通后另行实现销售范围；不能以视图筛选代替权限控制。
本地API沿用Mac本机信任模型，不能直接暴露到公网或共享网络作为安全的多用户服务。

## 4. 监控口径
只读选择INBOX/Sent Messages，使用BODY.PEEK读取邮件头，不发送、移动、删除、标记邮件。
- 按邮箱、Message-ID和线索ID去重，重复扫描不重复累计。
- 保存所有扫描到的发出邮件ID，可关联对较早邮件的回复。
- 同一邮箱对应多条线索时跳过自动归属，避免把共享邮箱分配给错误客户。
- 默认扫描近90天；邮件发送次数仅包含已扫描且匹配成功的事件，不宣称完整历史。
- DSN仅凭邮件头不能判断全部硬退信/软退信；不能关联的退信不会猜测归属，需人工复核邮箱。
- 人工确认回复率 = 人工确认回复的已发送且无已知退信客户 / 已发送且无已知退信客户。
- 自动回复、待复核回复、投递通知不进入人工回复分子。
- 无分母时返回None（暂无样本），而非0%。
- 独立客户采用公司名去空格标点、忽略大小写后的分组，是保守去重；公司别名/母子公司仍需人工核验。
- 多次发送是“需检查”而非直接断定重复错误；本MVP未引入活动轮次自动发送。

## 5. 草稿保护与边界
生成初次触达草稿时拦截禁止触达、已有发送记录/时间、已知退信、已回复、CRM匹配客户；批次内重复公司/邮箱也拒绝。
仅创建草稿，不自动发送；无法阻止用户在企微网页邮箱手动重复发送。并发跨进程创建草稿尚无持久化发送预约锁，暂只允许管理员串行创建。
CRM排除依赖数据库及客户快照的新鲜度和名称匹配，不能把“未匹配”当作绝对不存在。
WhatsApp/LinkedIn仍仅保存联系方式，没有启用自动加好友或发消息。

## 6. 企微视图与仪表盘配置
字段ID确认后，在AI线索表建立：
- 今日待跟进：下次跟进时间<=当前时间、禁止触达=否、回复审核状态=awaiting
- 退信待处理：投递状态=bounced 或 回复审核状态=failure_notice
- 回复待审核：回复审核状态=unreviewed/auto_reply
- 重复发送风险：发送次数>1 或 禁止触达=是
- 已确认有效回复：回复审核状态=positive、是否有效回复=是

原生仪表盘本次未创建。建议展示独立客户数、发送次数、人工回复数、退信数、自动回复数、待办数。
不要用“行数”替代独立客户数；如果企微组件不能准确去重，先以机器人外联概览为准。
企微表直接编辑的字段目前没有回读数据库；用机器人确认状态，避免双向冲突。负责人等人工配置在回读机制完成前以数据库为准。
不要把尚未核实送达的客户标成“已送达”。

## 7. 验收
离线测试（不连接真实邮箱、不发邮件）：
```bash
PYTHONPATH=. .venv/bin/python scripts/test_outreach_workbench.py
PYTHONPATH=. .venv/bin/python scripts/test_local_agent.py
PYTHONPATH=. .venv/bin/python scripts/test_email_monitor_scheduler.py
```
完成迁移和字段配置后再人工运行监控验收：
1. 重复扫描同一批邮件，第二次新增匹配必须为0。
2. 自动回复只进入待复核，不提高人工回复率。
3. 对较早邮件的回信仍能匹配。
4. 禁止触达的客户不能创建新草稿。
5. 销售角色不能查看AI客户池，其他用户不能消费管理员确认令牌。
6. 管理员确认有效回复后，下一次统计与同步反映变化。
7. 退信标记保留，后续扫描不覆盖成人工确认送达。

