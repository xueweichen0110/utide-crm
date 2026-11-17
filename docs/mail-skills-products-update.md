# 邮件Skill与产品资料更新包

版本utide-mail-skills-products-20261021-v1。包含首次触达v1.5（单封+XLSX批量）、询盘回复v1.0，以及用户提供的产品MD原文。包不包含真实邮箱数据、密钥、机器人配置或数据库迁移，不更改现有后端接口。

## 1. 上传、校验与备份

上传tar.gz及.sha256到/root，执行：

```sh
cd /root
sha256sum -c utide-mail-skills-products-20261021-v1.tar.gz.sha256
mkdir -p /root/utide-releases
tar -xzf utide-mail-skills-products-20261021-v1.tar.gz -C /root/utide-releases
cd /root/utide-releases/utide-mail-skills-products-20261021-v1
sha256sum -c SHA256SUMS
bash install-workspace-skills.sh
```

安装脚本固定目标为已核实的/root/openclaw-data/workspace/wecom-crm/skills，先检查路径、包校验和和原首次触达Skill，再备份两个目标Skill及将要覆盖文件的摘要，然后按文件原子替换；不删除额外文件、不改OpenClaw配置、不动数据库、不重启服务。备份放/root/utide-mail-backups/skills-products-*。原文件有软链接时停止，不能覆盖指向别处的共享资料。安装完成打印备份路径与版本标记。

OpenClaw通常先把可用Skill的名称、description及路径列入上下文；模型匹配任务后再读取SKILL.md，依Skill要求读取references，不是把整个目录永久塞进提示词。文件监视或会话快照刷新受实际配置影响，不能仅以文件复制成功判定运行时已读新版。

只读确认：

```sh
docker exec openclaw_20260312 openclaw skills info utide-first-contact-email --agent wecom-crm
docker exec openclaw_20260312 openclaw skills info utide-inquiry-reply --agent wecom-crm
```

要求当前销售机器人重新读取两个Skill，分别核对首次触达v1.5和询盘v1.0及products.md。若新Skill未可见，先核对白名单、文件路径和加载状态，再安排受控刷新/重启，不清空历史会话或关闭校验。本轮插件0.1.3安装来源校验异常仍需后续验收，本包不会修复/绕过provenance。

## 2. 批量AI程序也需要同一产品文件

聊天Skill读取OpenClaw工作区；批量生成程序读取API镜像内的参考目录，这两者不是同一目录。只更新工作区不会更新批量生成产品依据。

本包提供不安装依赖的两个数据更新镜像Dockerfile，保留现有锁修复与监听依赖：

```sh
cd /root/utide-releases/utide-mail-skills-products-20261021-v1
docker build --pull=false -f Dockerfile.api -t utide-mail-leads-batch:20261021-products-v1 .
docker build --pull=false -f Dockerfile.idle -t utide-mail-idle:20261021-products-v1 .
docker run --rm --network none --entrypoint python utide-mail-leads-batch:20261021-products-v1 -c 'from app.mail.batch_generation import approved_facts; text,digest=approved_facts(); assert "U6801" in text and "products.md" in text; print("产品资料已加载", len(text), digest)'
```

Dockerfile.api继承utide-mail-leads-batch:20261021-lockfix-v2；Dockerfile.idle继承utide-mail-idle:20261021-lockfix-v2。只复制新版首次触达目录到镜像，不安装依赖、不修改Python/数据库结构。上面只构建，不会自动更新正在运行的服务。

构建通过后按受控窗口更新compose.mail-test.v2.override.json中的api/mail-setup镜像为utide-mail-leads-batch:20261021-products-v1，mail-idle镜像为utide-mail-idle:20261021-products-v1，修改前先备份该文件，保留其余配置。用户确认窗口后重建对应服务，再核对health与nep监听；不要重新迁移测试库或修改正式库。更新进行中的批次先完成/停止；已有建议仍是旧资料版本，不能仅更新镜像就声称已用新资料重写。正式部署将来同样固定对应资料镜像和版本。

## 3. 实际验收

- 首次触达：仅生成Amycretin邮件建议，不存草稿。应使用产品资料的≥95.0%，不泛称全产品≥99.0%，不承诺库存/价格/交期。
- 批量：2行名单，先预览再明确生成；完整review后才确认存草稿。确认镜像中facts包含products.md，修改版本仍重新审核。
- 询盘：读取本人已同步真实来信；针对产品、数量、纯度、盐型、文件和交期分别作答。DMF支持不等于批准/已登记。没有来信关联时只能先建议，不能捏造reply_id保存。
- 回复保存：对已匹配本人目标的真实received记录取得完整审核预览，再由本人确认。检查原邮箱回复草稿及线程关联，未发送。真实回复草稿仍需小样本验收，Skill更新不等于该功能已验收。

## 回退和后续维护

从备份目录恢复对应Skill的原文件；新建询盘Skill若要移出加载范围，先核对是否存在本轮以外的后续改动，再移到skills目录之外。恢复旧固定镜像和Compose覆盖文件。保留已产生的草稿、批次及数据库记录，不清卷、不自动删邮件。

产品MD保持原文字节，首次触达和询盘各自携带相同products.md副本（校验和一致），便于独立读取；后续产品更新需两处和批量API镜像一并更新。文档转录信息不是实时COA、报价、库存或监管登记证明。冲突资料交销售核实，不静默提高承诺。
