#!/usr/bin/env sh
set -eu

DOMAIN_INPUT="${1:-}"
if [ -z "$DOMAIN_INPUT" ]; then
    echo "用法: ./deploy.sh 你的域名"
    exit 1
fi

case "$DOMAIN_INPUT" in
    *[!A-Za-z0-9.-]*|.*|*..*|*.) echo "域名格式不正确: $DOMAIN_INPUT"; exit 1 ;;
esac

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    echo "服务器尚未安装Docker和Docker Compose插件。"
    exit 1
fi

random_hex() {
    if command -v openssl >/dev/null 2>&1; then
        openssl rand -hex "$1"
    else
        od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'
    fi
}

ENV_FILE=.env.production
if [ ! -f "$ENV_FILE" ]; then
    cp .env.production.example "$ENV_FILE"
    ADMIN_PASSWORD="$(random_hex 12)"
    TOKEN_SECRET="$(random_hex 32)"
    sed -i "s|^BOOTSTRAP_ADMIN_PASSWORD=.*|BOOTSTRAP_ADMIN_PASSWORD=$ADMIN_PASSWORD|" "$ENV_FILE"
    sed -i "s|^FEEDBACK_TOKEN_SECRET=.*|FEEDBACK_TOKEN_SECRET=$TOKEN_SECRET|" "$ENV_FILE"
    echo "首次技术经理账号: admin"
    echo "首次技术经理密码: $ADMIN_PASSWORD"
    echo "请立即保存该密码，登录后修改；脚本不会再次显示。"
fi

sed -i "s|^DOMAIN=.*|DOMAIN=$DOMAIN_INPUT|" "$ENV_FILE"
chmod 600 "$ENV_FILE"
mkdir -p backups
chmod 700 backups

if command -v python3 >/dev/null 2>&1; then
    python3 ../scripts/check_production_env.py "$ENV_FILE"
else
    docker run --rm -v "$PWD/..:/project:ro" python:3.12-alpine python /project/scripts/check_production_env.py "/project/deploy/$ENV_FILE"
fi
docker compose --env-file "$ENV_FILE" -f compose.prod.yml config --quiet
docker compose --env-file "$ENV_FILE" -f compose.prod.yml up -d --build

attempt=0
until docker compose --env-file "$ENV_FILE" -f compose.prod.yml exec -T app python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4174/api/voc/health', timeout=3)" >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
        echo "应用健康检查超时，请执行: docker compose --env-file $ENV_FILE -f compose.prod.yml logs"
        exit 1
    fi
    sleep 2
done

echo "应用已启动: https://$DOMAIN_INPUT"
echo "如果HTTPS证书尚未签发，请确认域名A记录以及云防火墙80/443端口。"
