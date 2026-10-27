# 企微销售助手入口模块

当前版本v2：邮箱与CRM解耦，普通草稿可不关联客户，单封草稿收件人可待补；保留天气固定回复、表头兼容、精简接收汇总和疑似重复提示。最新部署按 [邮箱草稿解耦修订](MAILBOX-DRAFTS-v2.md) 操作，需要更新API、业务插件说明、工作区规则及邮件Skill。旧发布包保留不覆盖。

用途：在消息进入业务模型前，处理身份配对提示、欢迎语、固定能力介绍、明确无关请求拒绝，以及“XLSX附件＋后续文字要求”的关联。模糊请求交给职责受限的业务助手。邮件审核和人工发送沿用原流程。

| 目录或文件 | 做什么 |
| --- | --- |
| `runtime/entry.mjs` | 线上运行逻辑：固定分流、欢迎授权探测、附件会话关联 |
| `runtime/AGENTS.fragment.md` | 追加到业务工作区的销售职责规则 |
| `tools/patch_channel.py` | 安装入口逻辑到实际企微通道，校验版本/结构，默认预检，写入前备份 |
| `tools/install_rules.py` | 保留原AGENTS.md，追加职责规则并备份 |
| `tools/build_package.py` | 按白名单生成独立安装包，不打包密钥或官方插件源码 |
| `tests/` | 规则、附件隔离、原生配对及真实通道函数的离线回归 |
| `DEPLOYMENT.md` | 安装、验收、限制和回退步骤 |

## 与正式运行代码的关系

这里是本项目维护的模块源代码，不是散落的临时代码片段。安装前，它不会改变服务器行为。安装工具实际做的是：

1. 把 `runtime/entry.mjs` 安装为当前企微插件的 `dist/src/utide-entry.mjs`。
2. 修改该插件正在使用的 `dist/src/monitor.js`，让欢迎事件和消息入口调用本模块；固定回复在原生授权后、附件下载和模型前执行。
3. 对 `dist/src/dm-policy.js` 增加只读授权探测参数；原生配对码创建/审批保留。
4. 按已知版本校验并更新共享展示与名单接收helper。
5. 单独将职责规则追加到选定业务Agent的实际工作区，不覆盖整个角色文件。

因此，安装后它是正式消息调用链的一部分，通过模块导入参与执行；代码仍保持独立文件便于维护。单纯复制这个目录不会自动启用，也不自动切换测试/正式机器人。

当前集成方式是**针对官方企微插件2026.7.2编译产物的可回退补丁**，尚未合并进官方插件的TypeScript源码或构建流程。升级/重装官方插件可能覆盖入口接线，需要重新检查。长期稳定后，可以迁移到受维护的插件源码版本并随构建发布；本轮没有擅自建立另一个企微连接或复制整个官方插件。

## 复用的现有组件

- `openclaw-handoff/channel-ui/utide-mail-batch.mjs`：本人名单权限、签名上传、XLSX校验进度。
- `openclaw-handoff/channel-ui/utide-wecom-ui.mjs`：真实工具阶段提示和展示清理。
- `utide-crm-tools/bridge-routing.mjs`：测试与正式账号后端隔离路由。
- `app/mail/batch_xlsx.py`、`batch_preview.py`、`batch.py`：API内的表头识别、异常/CRM查重汇总及批次业务处理；本版需随API镜像更新。
- `scripts/patch_wecom_ui.py`、`scripts/patch_wecom_mail_batch.py`：现有前置补丁及备份工具。

这些是已有共享代码，本模块引用它们，不复制另一套逻辑。没有修改客户/邮箱业务数据库，也没有增加自动发送邮件权限。

## 本地检查与打包

在仓库根目录运行：

```text
node --test modules/wecom_entry/tests/test_entry.mjs tests/test_wecom_ui.mjs tests/test_wecom_mail_batch.mjs tests/test_wecom_ui_dispatch.mjs
python -m unittest modules.wecom_entry.tests.test_patch modules.wecom_entry.tests.test_rules tests.test_wecom_ui_patch tests.test_wecom_mail_batch_patch
python -m modules.wecom_entry.tools.build_package
```

补丁集成测试使用本地已核对的官方插件夹具；缺夹具会明确跳过，不等同完成线上验证。安装包生成后按 [DEPLOYMENT.md](DEPLOYMENT.md) 先在测试机器人验收。
