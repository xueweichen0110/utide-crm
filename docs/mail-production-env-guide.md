# QiGang 正式邮件配置模板（2026-10-21）

> 2026-10-26已合并：日常阅读改用[mail-operations-v5.md](mail-operations-v5.md)。本文件因历史打包/测试依赖保留原路径，下方原文为版本记录，旧状态和命令不作为当前操作依据。

2026-10-22增补：共享正式Agent的第二人邮箱验收见
[用户隔离部署说明](shared-agent-user-isolation.md)。新版Compose通过
`PRODUCTION_MAIL_USERS` 配置最多两人的邮箱名单，默认QiGang；
需同时合并真实邮箱映射、数据库本人邮箱权限并完成交互绑定。
下文首期仅QiGang的说明为原始部署范围，不代表新版禁止加入cxw。

本模板专用于compose.mail-production.yml，不能替换服务器上的全项目.env或.env.mail-test。

保留：正式固定镜像、专用DB账号/口令、连接超时、批量模型三项、可信来源和企微身份映射、QiGang邮箱映射。

明确填好：已构建的products-v1镜像；计划使用的专用角色名utide_mail_app（尚需创建，不代表已存在）；实测OpenClaw来源172.19.0.2/32及回环。修改容器网络后重新核对地址。

新增说明：批量模型独立于OpenClaw，KIMI_*是代码沿用的名称，不等于供应商限制；接口必须通过实际兼容性测试。当前模型三项缺失，模板不代填未知端点/模型，也不从OpenClaw私自复制密钥。

不重复配置：DB_HOST/PORT/NAME、实际容器DB_USER/PASSWORD、桥接密钥路径、Python解释器由Compose指定；修改模板中同名变量不会覆盖Compose显式值。邮箱名单使用PRODUCTION_MAIL_USERS，不直接在env中设置被Compose覆盖的UTIDE_MAIL_PILOT_USERS。

从启用项移出：MAIL_SETUP_PUBLIC_URL，保留为注释可选项。当前只有API、没有正式网页绑定服务，使用交互终端绑定。邮箱授权码与签名加密保存在正式私有卷，不放env模板或聊天。

此模板不加入：SMTP、自动发送、其他销售邮箱、Bot ID/Secret、CRM写入Webhook和情报/筛选调度参数。已有情报服务的配置继续原样保留，不因模板精简而删除。

仍待服务器配置：专用数据库账号及口令、批量模型供应商及三项实际值、独立桥接密钥、实际QiGang通道身份映射（如需要）、邮箱绑定及真实目录验证。使用前也需解决当前OpenClaw插件单后端地址造成的测试/正式聊天路由冲突。

启动/管理时在正式项目目录显式使用：

```sh
docker compose --env-file .env.mail-production -f compose.mail-production.yml ps
```

文件内容更新后需重建对应容器，不能把修改.env等同于运行时自动生效。不要将展开后的compose config、完整.env或数据库/模型密钥回传到聊天。模板是配置参考，不会自动开权限、创建角色或启动邮箱监听。
