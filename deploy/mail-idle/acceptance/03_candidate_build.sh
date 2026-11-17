#!/usr/bin/env bash
# 批次三：在独立构建目录生成候选镜像。
# 约束：
#   - 不整包覆盖运行目录：先复制服务器实际运行源码到独立构建目录，再按包内清单替换。
#   - 未知源码差异停止；必须逐一核对 payload-diff.tsv 后才允许 ACCEPT_DIFF=YES 应用。
#   - 只构建镜像，不切换容器、不重启服务、不改共享网关。
# 用法：
#   SRC_DIR=<实际运行源码目录> PKG=<发布包目录> bash 03_candidate_build.sh report
#   SRC_DIR=... PKG=... ACCEPT_DIFF=YES bash 03_candidate_build.sh apply
set -euo pipefail

MODE="${1:-report}"
SRC_DIR="${SRC_DIR:-}"
PKG="${PKG:-}"
PAYLOAD="${PAYLOAD:-}"
TAG="${TAG:-utide-dev-api:roster-r4}"
BUILD_ROOT="${BUILD_ROOT:-/root/utide-build}"
CURRENT_IMAGE="${CURRENT_IMAGE:-}"
ACCEPT_DIFF="${ACCEPT_DIFF:-NO}"
OUT="${OUT:-/root/utide-intel/acceptance-evidence/03-candidate-$(date +%Y%m%d-%H%M%S)}"

die() { echo "STOP $*" >&2; exit 1; }
step() { echo; echo "== $* =="; }

[ "$MODE" = "report" ] || [ "$MODE" = "apply" ] || die "用法：03_candidate_build.sh report|apply"
[ -n "$SRC_DIR" ] || die "必须显式提供 SRC_DIR（实际运行源码目录，或 SRC_DIR=IMAGE 从运行镜像提取）"
[ "$SRC_DIR" = "IMAGE" ] || [ -d "$SRC_DIR" ] || die "SRC_DIR 不存在：$SRC_DIR"
# 兼容两种写法：PAYLOAD 直接给出，或 PKG 指向 payload 目录 / 包根目录。
if [ -z "$PAYLOAD" ]; then
  if [ -n "$PKG" ] && [ -f "$PKG/app/mail/roster_import.py" ]; then
    PAYLOAD="$PKG"
  elif [ -n "$PKG" ] && [ -f "$PKG/payload/app/mail/roster_import.py" ]; then
    PAYLOAD="$PKG/payload"
  fi
fi
[ -n "$PAYLOAD" ] && [ -d "$PAYLOAD" ] || die "PAYLOAD 不存在；用 PKG=<发布包目录或 payload 目录> 指向已解压的候选包"
[ -f "$PAYLOAD/app/mail/roster_import.py" ] || die "payload 缺少 roster_import.py，包可能不完整"

mkdir -p "$OUT"
exec > >(tee "$OUT/00-candidate.log") 2>&1
STAMP=$(date +%Y%m%d-%H%M%S)
BUILD_DIR="$BUILD_ROOT/roster-r4-$STAMP"
echo "OUT=$OUT"
echo "MODE=$MODE SRC_DIR=$SRC_DIR PAYLOAD=$PAYLOAD TAG=$TAG BUILD_DIR=$BUILD_DIR"

step "1. 记录当前运行镜像与容器配置（回滚依据）"
if [ -n "$CURRENT_IMAGE" ]; then
  docker image inspect -f '{{.Id}} {{.Created}} {{json .RepoTags}}' "$CURRENT_IMAGE" | tee "$OUT/10-current-image.txt"
else
  echo "NOTE 未提供 CURRENT_IMAGE；无法记录运行镜像 ID，回滚依据不完整" | tee "$OUT/10-current-image.txt"
fi

step "2. 生成构建基线到独立目录（不回写运行目录）"
mkdir -p "$BUILD_ROOT"
mkdir "$BUILD_DIR" || die "构建目录已存在：$BUILD_DIR；不要复用旧解压目录"
if [ "$SRC_DIR" = "IMAGE" ]; then
  [ -n "$CURRENT_IMAGE" ] || die "SRC_DIR=IMAGE 需要同时提供 CURRENT_IMAGE"
  EXTRACT="roster-r4-extract-$$"
  docker create --name "$EXTRACT" "$CURRENT_IMAGE" >/dev/null
  docker cp "$EXTRACT:/app/." "$BUILD_DIR/"
  docker rm -f "$EXTRACT" >/dev/null
  echo "基线来源：运行镜像 $CURRENT_IMAGE 的 /app（保留运行热修，不引入宿主机差异）"
else
  tar -C "$SRC_DIR" -cf - \
    --exclude=.git --exclude=plugin-backups --exclude=node_modules --exclude=__pycache__ \
    --exclude=dist --exclude=outputs --exclude=acceptance-evidence --exclude='*.pyc' \
    --exclude='.env*' --exclude='release-*' --exclude='*.tar.gz' --exclude='*.tgz' \
    --exclude=.venv --exclude=artifacts . \
    | tar -C "$BUILD_DIR" -xf -
  echo "基线来源：宿主机源码 $SRC_DIR（需先证明与运行镜像一致，否则用 SRC_DIR=IMAGE）"
fi
[ -f "$BUILD_DIR/dev/Dockerfile" ] || die "构建目录缺少 dev/Dockerfile，无法按既有方式构建"

step "3. 逐个核对 payload 与运行源码（不覆盖，只报告）"
: > "$OUT/30-payload-diff.tsv"
: > "$OUT/31-payload.diff"
same=0; changed=0; missing=0
while IFS= read -r rel; do
  pkg_file="$PAYLOAD/$rel"
  src_file="$BUILD_DIR/$rel"
  if [ ! -f "$src_file" ]; then
    state=missing; missing=$((missing + 1))
  elif cmp -s "$pkg_file" "$src_file"; then
    state=same; same=$((same + 1))
  else
    state=changed; changed=$((changed + 1))
    { echo "### $rel"; diff -u "$src_file" "$pkg_file" || true; } >> "$OUT/31-payload.diff"
  fi
  printf '%s\t%s\n' "$state" "$rel" >> "$OUT/30-payload-diff.tsv"
done < <(cd "$PAYLOAD" && find . -type f -printf '%P\n' | sort)

echo "same=$same changed=$changed missing=$missing"
echo "差异清单：$OUT/30-payload-diff.tsv  统一差异：$OUT/31-payload.diff"
if [ "$changed" -gt 0 ] || [ "$missing" -gt 0 ]; then
  echo "以下文件将被替换（运行源码 → 包内版本）："
  awk -F'\t' '$1 != "same" {print "  " $1 "\t" $2}' "$OUT/30-payload-diff.tsv"
fi

if [ "$MODE" = "report" ]; then
  step "报告模式结束"
  echo "请先核对 30-payload-diff.tsv 与 31-payload.diff；确认每一项都是本次预期变更后，"
  echo "再用 ACCEPT_DIFF=YES 执行 apply。未知差异必须停止，不得直接覆盖。"
  exit 0
fi

if [ "$changed" -gt 0 ] || [ "$missing" -gt 0 ]; then
  [ "$ACCEPT_DIFF" = "YES" ] || die "存在未确认的源码差异；本次未修改构建目录。核对差异后设置 ACCEPT_DIFF=YES 重跑 apply"
fi

step "4. 仅在独立构建目录应用 payload"
while IFS=$'\t' read -r state rel; do
  if [ "$state" = "same" ]; then
    continue
  fi
  install -D -m 0644 "$PAYLOAD/$rel" "$BUILD_DIR/$rel"
  echo "applied $state $rel"
done < "$OUT/30-payload-diff.tsv"

step "5. 候选差异即 payload 清单（构建目录 = 运行源码 + 上述文件）"
echo "差异证据只保存在 $OUT；不写入构建目录，避免混入镜像上下文"

step "6. 语法检查（用当前运行镜像解释器，不执行迁移）"
if [ -n "$CURRENT_IMAGE" ]; then
  docker run --rm -v "$BUILD_DIR:/src" -w /src "$CURRENT_IMAGE" \
    python -c "import compileall,sys; sys.exit(0 if compileall.compile_dir('app',quiet=1,force=True,legacy=True) and compileall.compile_dir('scripts',quiet=1,force=True,legacy=True) else 1)"
  find "$BUILD_DIR" -type d -name __pycache__ -prune -exec rm -rf {} +
else
  echo "NOTE 未提供 CURRENT_IMAGE，跳过语法检查；构建阶段仍会暴露语法错误"
fi

step "7. 构建候选镜像（不切换容器）"
docker build -f "$BUILD_DIR/dev/Dockerfile" -t "$TAG" "$BUILD_DIR" | tee "$OUT/40-build.log"
docker image inspect -f '{{.Id}} {{.Created}} {{.RepoTags}}' "$TAG" | tee "$OUT/41-candidate-image.txt"

step "完成"
echo "候选镜像：$TAG（已构建，未部署）"
echo "回滚依据：$OUT/10-current-image.txt"
echo "下一步需单独确认后执行切换（本脚本不执行）："
echo "  docker inspect -f '{{.Config.Image}} {{.Image}}' utide-mail-test-api-1"
echo "  UTIDE_TEST_API_IMAGE=$TAG docker compose -f compose.mail-test.yml up -d --no-build --pull never --wait api"
