# 邮件自动入库：每分钟轮询备选（已被 IDLE 方案取代）

2026-10-20 更新：用户已实测本人邮箱支持 IDLE，并选择到信通知后同步。现在优先使用 [IDLE监听部署指南](mail-idle-deploy.md)。下面保留先前 cron 备选的操作记录，**不要与 IDLE 监听同时安装/运行**；本地准备过配置不代表已经在服务器安装。

2026-10-20。目标：不依赖销售聊天，已绑定邮箱的新收件和已发送记录自动进入 utide_test。

## 方案与范围

`scripts.run_mail_pilot --apply` 每次执行一轮；当前测试 Compose 没有周期 worker。已有断点初始化后，`sync_user` 每次会检查新 UID，不要求每封邮件再在聊天中登记请求。复用现有测试 API 容器，每分钟调用一次即可，无需改核心邮件代码、重建镜像或启动旧的全功能 scheduler。

这是周期轮询，通常下一个周期加上处理耗时后入库；不是到信瞬间推送。历史回填和网络延迟可能延长等待。扫描范围为已配置 INBOX、已发送目录，邮件自动移到其他目录时当前不保证覆盖。

同步不调用模型，不生成或发送回复；原有规则仍可能依据邮件事实更新本人线索状态。收到新邮件后的主动通知、自动分析和回复草稿是后续独立功能。

## 上传及安装前检查

将 `deploy/cron/utide-mail-test-sync` 上传至服务器相同相对位置：`/root/utide-intel/deploy/cron/utide-mail-test-sync`。配置不包含凭证，沿用 `utide-mail-test-api-1` 的数据库、个人授权和私有卷。

先在服务器执行只读检查：

```bash
command -v docker flock
systemctl is-active cron
docker inspect --format '{{.State.Running}}' utide-mail-test-api-1
crontab -l 2>/dev/null | grep -E 'run_mail_pilot|utide-mail-test-sync'
grep -R -n -E 'run_mail_pilot|utide-mail-test-sync' /etc/crontab /etc/cron.d 2>/dev/null
```

预期路径为 /usr/bin/docker 和 /usr/bin/flock，cron 为 active，容器为 true；最后两条没有输出表示这些位置未发现同类邮件任务。如已有任务，先复用核对，不增加第二份。工程师还需确认其他用户/外部调度没有同一任务。工具路径不同先改配置；cron 未运行先核对服务，不启动旧 scheduler_service.py 代替。

## 安装

确认没有重复任务后：

```bash
mkdir -p /root/utide-intel/logs
if [ -e /etc/cron.d/utide-mail-test-sync ]; then
  cat /etc/cron.d/utide-mail-test-sync
  echo '该文件已存在，先核对；本次未覆盖。'
else
  install -o root -g root -m 0644 /root/utide-intel/deploy/cron/utide-mail-test-sync /etc/cron.d/utide-mail-test-sync
fi
```

不覆盖其他 crontab，不需要重启 OpenClaw、Docker 或 API。任务使用文件锁，上一轮未结束时跳过、不堆积；程序还有邮箱数据库锁及 UID 去重。新人员仍需先授权绑定、初始化断点，不因调度获得新权限。

## 验收

让测试客户邮箱回复之前的邮件，不在企微提问、不手动同步，等待1—2分钟再查看：

```bash
tail -n 20 /root/utide-intel/logs/mail-pilot-sync.log
```

无新邮件时 processed:0 可以是正常结果。DBeaver 选 utide_test 连接执行：

```sql
SELECT current_database();
SELECT folder, synced_at, last_uid, last_error
FROM public.mail_pilot_sync
WHERE actor_userid = 'nep' ORDER BY folder;

SELECT id, subject, sender_email, received_at, customer_id, match_status, body_text
FROM public.customer_email_interactions
WHERE actor_userid = 'nep'
  AND mailbox = 'nep@utidebio.com'
  AND direction = 'inbound'
ORDER BY id DESC LIMIT 5;
```

以“没有聊天请求时同步时间持续更新、新来信正文自动入库”为验收。正文、客户关联和线程匹配分别核对。当前数据库以运行容器实际配置为准；本次配置默认使用既有 utide_test 测试容器。

## 维护

每2分钟运行可将任务第一列改为 `*/2`。要停用，就在该文件任务行最前面加 `#`，不改其他任务。容器改名或迁移时更新对应命令。日志纳入服务器现有轮转管理。此邮件任务与 CRM→PG 每30或60分钟同步是两件事，后者仍需单独接入。

本地仅核对配置和调用链，尚未在服务器安装定时任务，也未执行真实邮箱读取；实际自动运行需以上验收。
