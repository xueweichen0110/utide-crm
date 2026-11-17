# 批次行 ready 编辑 + 保存授权提示修复包 r2

## 背景

1. 导入后的批次行状态是 `ready`。上层 `BatchService.handle` 已允许 `edit` 直接作用于 `ready` 行，
   但 `BatchStore.edit` 的 SQL 只接受 `suggested/excluded/failed`，真实调用返回
   「行已变更或不可编辑」，机器人重试后被 turn-guard 停止本轮写入。
2. `status` 返回写死的 `mailbox_verified:false`，机器人据此误报「邮箱绑定校验未完成」。
3. 保存授权不匹配时的文案让用户「明确指定本批次」，但纯文字消息无法补齐授权，提示不可执行。

本包改两处：SQL 允许状态增加 `ready`（版本仍强校验）；`status` 移除写死字段；拒绝文案改为
「重新发送原 XLSX 并在同一条消息写明保存要求」。

本包取代 `utide-mail-ready-edit-20261107-r1`，**不要先部署 r1**。

## 部署

基线：当前测试 API 镜像 `utide-mail-api:20261107-combined-r1-test`，其中
`app/mail/batch_store.py` = `edfb45bea14cf67750ef43e28df3c2957df74bcd09543bf06005ef84f849c5d2`，
`app/mail/batch.py` = `84e3ce9d845e27deac8e7228d4b80e419ce28c06d85ac59da1bab6a0f7e7c05c`。

```sh
sha256sum -c utide-mail-ready-edit-20261107-r2.tar.gz.sha256
test ! -e utide-mail-ready-edit-20261107-r2
tar -xzf utide-mail-ready-edit-20261107-r2.tar.gz
cd utide-mail-ready-edit-20261107-r2
sha256sum -c SHA256SUMS
BASE_ID=$(docker inspect --format '{{.Image}}' utide-mail-test-api-1)
docker build --pull=false --network=none -f Dockerfile \
  --build-arg BASE_IMAGE="$BASE_ID" \
  -t utide-mail-api:20261107-ready-edit-r2-test .
docker run --rm --network none --entrypoint python -e PYTHON_DOTENV_DISABLED=1 \
  utide-mail-api:20261107-ready-edit-r2-test /opt/utide-combined/run_tests.py
```

构建日志应出现 `{"files": 2, "applied": true}`；测试应 `Ran 77 tests ... OK`。
出现 `Unknown source baseline` 说明容器内文件已不是上述基线，停止并核对。

## 切换

确认没有进行中的解析/保存/生成任务后：

```sh
umask 077
B="/root/utide-mail-backups/before-ready-edit-r2-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$B"
docker inspect --format '{{.Image}}' utide-mail-test-api-1 > "$B/test.image"
cp -a /root/utide-intel/.private/mail-tools-v2-test-r2/compose.v5-r1.images.json "$B/"
python3 - <<'PY'
import json
from pathlib import Path
p=Path('/root/utide-intel/.private/mail-tools-v2-test-r2/compose.v5-r1.images.json')
d=json.loads(p.read_text());d['services']['api']['image']='utide-mail-api:20261107-ready-edit-r2-test'
t=p.with_name(p.name+'.ready-edit.tmp')
with t.open('x') as stream:json.dump(d,stream,indent=2)
t.replace(p)
PY
docker stop --timeout 120 utide-mail-test-api-1
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh up
for i in $(seq 1 20); do curl -fsS --noproxy '*' --max-time 5 http://127.0.0.1:18001/health && break; sleep 2; done
```

## 验收

1. 对批次 `0fedba7e-8c1e-4d4d-b6b7-21f9513374a1` 的某一行（按当前 `version`）提交 `edit` → 成功，
   行状态变 `suggested`、版本 +1。
2. 用旧版本号再提交 → 被拒，提示「请重新查看批次后再提交」。
3. `status` 返回中不再有 `mailbox_verified` 字段。
4. 只回复文字保存且授权不含批次时 → 提示「把原 XLSX 名单重新发给助手，并在同一条消息里写明保存要求」。
5. 保持 `UTIDE_MAIL_SEND_ENABLED=0`。

## 回滚

```sh
docker stop --timeout 120 utide-mail-test-api-1
cp -p "<备份目录>/compose.v5-r1.images.json" /root/utide-intel/.private/mail-tools-v2-test-r2/compose.v5-r1.images.json
/root/utide-intel/.private/mail-tools-v2-test-r2/mail-stack.sh up
```

## 边界

- 只改 `batch_store.py` 与 `batch.py`；不含 `generate`、`review` 主流程、发送逻辑
- 不涉及数据库迁移
- 通道侧批次恢复由 `utide-channel-plugin-20261107-r2` 单独部署；两者需一起验收
- 真实并发下两行同时提交的竞态本机未验证，需在测试 API 上按验收第 1、2 条确认
