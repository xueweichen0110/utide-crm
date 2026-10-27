# v2-r2：管理员开通多人邮箱

r2补齐store.py和批次解析、预览及生成依赖，修复正式基底仍为旧存储层时的KeyError和本人邮箱可见性测试失败。此前r1包保留，不再部署。

本修订新增 UTIDE_MAIL_MAX_USERS（默认2），上限由管理员设定；名单仍显式配置，扩容不会自动授予任何人权限。新增 UTIDE_MAIL_SETUP_MODE=admin 时，聊天不再返回邮箱配置网页，缺少绑定或签名提示联系管理员。现有绑定、CRM权限、预览确认和人工发送规则保留。

本次新增对象为 nep / nep@utidebio.com。授权码只在服务器交互终端隐藏输入，不放聊天、命令参数或env。无须CRM销售身份。业务插件沿用0.1.5，无须重装。

## 部署代码

将本包上传至独立目录，校验后解压。以正式API当前运行镜像为基底构建（不要回到旧版两人试验镜像）：

```bash
export UTIDE_API_BASE_ID=$(docker inspect utide-mail-production-api-1 --format '{{.Image}}')
docker tag "$UTIDE_API_BASE_ID" utide-mail-api:before-admin-mail
docker build --pull=false --build-arg API_IMAGE=utide-mail-api:before-admin-mail -t utide-mail-api:20261022-admin-mail-v2-r2 -f Dockerfile.api .
docker run --rm --network none --entrypoint python -e PYTHON_DOTENV_DISABLED=1 -e UTIDE_ALLOW_DB_TESTS=0 utide-mail-api:20261022-admin-mail-v2-r2 -m unittest tests.test_mail_user_limit tests.test_mail_pilot tests.test_mail_standalone tests.test_mail_pilot_api tests.test_mail_batch tests.test_mail_batch_api tests.test_mail_batch_store tests.test_mail_batch_xlsx tests.test_mail_batch_preview
```

本包包含api.py、pilot.py、store.py及batch.py/batch_xlsx.py/batch_preview.py完整邮箱解耦依赖，若期间另有自定义代码先人工合并。测试通过后用新增覆盖文件切换；保留原Compose、原项目和已有配置，不启动其他服务。

## 管理员配置

创建私有Compose覆盖文件（chmod 600），services.api.image指定上面的新镜像，environment包含以下设置：

- UTIDE_MAIL_MAX_USERS：例如10。它是容量上限，不是自动开通10人。
- UTIDE_MAIL_SETUP_MODE：admin。
- UTIDE_MAIL_PILOT_USERS：保留当前完整名单，再追加nep；不覆盖既有两人。
- UTIDE_MAIL_ACCOUNTS_JSON：保留当前完整JSON，合入nep的address为nep@utidebio.com、password_env为WECOM_MAIL_NEP_APP_PASSWORD。该变量名是映射标记，不需要在env明文填密码。

不要直接复制样例JSON覆盖已有映射。应先从运行容器仅读取名单和映射核对。Compose environment优先于env_file；正式现有PRODUCTION_MAIL_USERS会被Compose插值，单独改env_file中的UTIDE_MAIL_PILOT_USERS可能不生效。将私有覆盖文件放在现有全部-f之后，明确-p utide-mail-production，只执行up -d --no-deps --no-build api。后续管理保留覆盖文件。

若启用了独立正式mail-idle或定时同步进程，也需使用新版pilot.py及一致的上限、名单、映射和正式私有存储；不要将测试监听器指向正式邮箱或重复启动同一邮箱监听。仅保存草稿不依赖IDLE。

## 本人邮箱权限

确认nep是可信通道映射后的实际业务UserID，并在正式库agent_users中存在且is_active=true。邮箱授权不要求crm_salesperson_userid。已有用户不重建、不覆盖身份；若用户不存在或停用，先核对管理员登记流程。

使用正式库管理员连接，确认目标库utide_crm后，仅授予本人资源：

```sql
BEGIN;
INSERT INTO user_resource_permissions(wecom_userid,resource,scope)
SELECT wecom_userid,'mail:nep@utidebio.com',s.scope
FROM agent_users CROSS JOIN (VALUES ('read_own'),('write_own')) AS s(scope)
WHERE wecom_userid='nep' AND is_active
ON CONFLICT DO NOTHING;
SELECT wecom_userid,resource,scope FROM user_resource_permissions
WHERE wecom_userid='nep' AND resource='mail:nep@utidebio.com';
COMMIT;
```

结果应包含read_own和write_own；若没有，不继续绑定，核对实际身份。不得授予crm权限或其他人的邮箱权限来绕过。

## 服务器交互绑定与取消网页提醒

正式API健康且配置、权限就绪后：

```bash
docker exec -it utide-mail-production-api-1 python -m scripts.bind_mail_account --userid nep --history-days 90
```

按脚本提示核对邮箱，隐藏输入本人授权码，输入签名。该脚本验证后加密保存配置；绑定可登记同步请求，但不等于已有实时监听。再通过本人账号查看邮箱状态并测试空收件人预览、确认保存。不自动发送。

使用本包规则安装器预检并应用到正式工作区，取消模型对网页绑定的主动提醒：

```bash
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm-production
python3 -m modules.wecom_entry.tools.install_rules --workspace /root/openclaw-data/workspace/wecom-crm-production --apply --backup-root /root/utide-intel/plugin-backups
docker restart openclaw_20260312
docker exec openclaw_20260312 openclaw channels status --probe
```

在正式机器人/new后测试；若需测试环境相同行为，单独更新其API、环境和工作区。旧网页实现仍保留兼容其他环境，但admin模式不再从聊天发出链接。

回退时恢复原API镜像、名单和映射及本轮职责备份；不删除已有两人的邮箱绑定或私有卷。新增人数超出旧版容量时，必须同步回退名单，不能只回退代码。
