import re
import sys
from pathlib import Path


def read_env(path):
    values = {}
    for raw_line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "deploy/.env.production")
    if not path.exists():
        raise SystemExit(f"生产环境文件不存在: {path}")
    values = read_env(path)
    errors = []
    domain = values.get("DOMAIN", "")
    if not re.fullmatch(r"(?=.{4,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}", domain):
        errors.append("DOMAIN必须是已解析的正式域名，不能填写IP或example.com占位域名")
    if domain.endswith("example.com"):
        errors.append("DOMAIN仍是example.com占位值")
    password = values.get("BOOTSTRAP_ADMIN_PASSWORD", "")
    if len(password) < 12 or "replace-with" in password:
        errors.append("BOOTSTRAP_ADMIN_PASSWORD必须是至少12位的随机密码")
    secret = values.get("FEEDBACK_TOKEN_SECRET", "")
    if len(secret) < 32 or "replace-with" in secret:
        errors.append("FEEDBACK_TOKEN_SECRET必须是至少32位的稳定随机值")
    endpoint = values.get("DEEPSEEK_ENDPOINT", "")
    if endpoint and not endpoint.startswith("https://"):
        errors.append("DEEPSEEK_ENDPOINT必须使用HTTPS")
    if errors:
        raise SystemExit("生产配置检查失败:\n- " + "\n- ".join(errors))
    print(f"生产配置检查通过: https://{domain}")


if __name__ == "__main__":
    main()
