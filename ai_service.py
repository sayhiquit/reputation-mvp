import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


RUNTIME_CONFIG = {"api_key": "", "model": "", "endpoint": "", "temperature": None, "max_tokens": None}
DEFAULT_ENDPOINT = "https://api.deepseek.com/chat/completions"


def env_number(name, default, number_type=float):
    try:
        return number_type(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def config():
    return {
        "api_key": RUNTIME_CONFIG["api_key"] or os.environ.get("DEEPSEEK_API_KEY", ""),
        "model": RUNTIME_CONFIG["model"] or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
        "endpoint": RUNTIME_CONFIG["endpoint"] or os.environ.get("DEEPSEEK_ENDPOINT", DEFAULT_ENDPOINT),
        "temperature": RUNTIME_CONFIG["temperature"] if RUNTIME_CONFIG["temperature"] is not None else env_number("DEEPSEEK_TEMPERATURE", 0.2),
        "max_tokens": RUNTIME_CONFIG["max_tokens"] if RUNTIME_CONFIG["max_tokens"] is not None else env_number("DEEPSEEK_MAX_TOKENS", 900, int),
    }


def status():
    current = config()
    return {
        "ready": bool(current["api_key"]),
        "provider": "DeepSeek",
        "model": current["model"],
        "endpoint": current["endpoint"],
        "source": "runtime" if RUNTIME_CONFIG["api_key"] else "env" if os.environ.get("DEEPSEEK_API_KEY") else "fallback",
        "fallback": "未配置Key时使用可解释规则兜底，结果会标识rules-fallback。",
    }


def persist_env(path, values):
    path = Path(path)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    remaining = dict(values)
    updated = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                updated.append(f"{key}={remaining.pop(key)}")
                continue
        updated.append(line)
    if remaining:
        if updated and updated[-1]:
            updated.append("")
        updated.extend(f"{key}={value}" for key, value in remaining.items())
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(updated) + "\n", encoding="utf-8")
    temporary.replace(path)


def update(payload, env_path=None):
    if payload.get("api_key"):
        RUNTIME_CONFIG["api_key"] = str(payload["api_key"]).strip()
    if payload.get("model"):
        RUNTIME_CONFIG["model"] = str(payload["model"]).strip()
    if payload.get("endpoint"):
        endpoint = str(payload["endpoint"]).strip()
        if not endpoint.startswith("https://"):
            raise ValueError("模型接口必须使用HTTPS")
        RUNTIME_CONFIG["endpoint"] = endpoint
    if "temperature" in payload:
        value = float(payload["temperature"])
        if not 0 <= value <= 1:
            raise ValueError("temperature必须在0到1之间")
        RUNTIME_CONFIG["temperature"] = value
    if "max_tokens" in payload:
        RUNTIME_CONFIG["max_tokens"] = max(100, min(int(payload["max_tokens"]), 4000))
    if env_path:
        current = config()
        persist_env(env_path, {
            "DEEPSEEK_API_KEY": current["api_key"],
            "DEEPSEEK_MODEL": current["model"],
            "DEEPSEEK_ENDPOINT": current["endpoint"],
            "DEEPSEEK_TEMPERATURE": current["temperature"],
            "DEEPSEEK_MAX_TOKENS": current["max_tokens"],
        })
    return status()


def chat(system_prompt, user_prompt, json_mode=False):
    current = config()
    if not current["api_key"]:
        raise RuntimeError("AI_NOT_CONFIGURED")
    payload = {
        "model": current["model"],
        "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
        "temperature": current["temperature"],
        "max_tokens": current["max_tokens"],
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(current["endpoint"], data=body, method="POST", headers={"Authorization": f"Bearer {current['api_key']}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=35) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"模型接口HTTP {error.code}: {detail}") from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"模型接口连接失败: {error}") from error
    try:
        return result["choices"][0]["message"]["content"].strip(), current
    except (KeyError, IndexError, TypeError) as error:
        raise RuntimeError("模型接口返回格式不正确") from error


def parse_json(text):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I | re.S)
    return json.loads(cleaned)


def review_reply(review, fallback_text):
    system = "你是中国电商平台的售后回复助手。回复必须合规、简洁、真诚；不得要求删除差评、不得好评返现、不得引导站外交易、不得承诺无法保证的结果。高风险内容必须建议人工处理。只输出最终回复文本。"
    prompt = f"平台：{review['platform']}\n店铺：{review['shop_name']}\n商品：{review['product_name']}\n评分：{review['score']}星\n问题分类：{review['category']}\n风险等级：{review['risk_level']}\n评价：{review['content']}\n请生成80到140字的平台内商家回复。"
    try:
        text, current = chat(system, prompt)
        return {"text": text, "provider": "deepseek", "model": current["model"], "fallback": False}
    except Exception as error:
        return {"text": fallback_text, "provider": "rules-fallback", "model": "local-rules", "fallback": True, "fallback_reason": str(error)}


def feedback_analysis(reviews, after_sales, fallback):
    rows = [{"platform": r["platform"], "shop": r["shop_name"], "product": r["product_name"], "score": r["score"], "category": r["category"], "content": r["content"]} for r in reviews[:150]]
    sales = [{"platform": r["platform"], "shop": r["shop_name"], "product": r["product_name"], "category": r["category"], "reason": r["reason"], "status": r["status"]} for r in after_sales[:100]]
    system = "你是电商VOC分析师。依据给定评价和售后数据进行归因，不编造样本外事实。输出严格JSON，字段为summary字符串、issues数组、actions数组、alerts数组。issues每项包含name,count,products,evidence；actions每项包含priority,owner,action。"
    prompt = "评价数据：\n" + json.dumps(rows, ensure_ascii=False) + "\n售后数据：\n" + json.dumps(sales, ensure_ascii=False)
    try:
        text, current = chat(system, prompt, json_mode=True)
        result = parse_json(text)
        result.update({"provider": "deepseek", "model": current["model"], "fallback": False})
        return result
    except Exception as error:
        result = dict(fallback)
        result.update({"provider": "rules-fallback", "model": "local-rules", "fallback": True, "fallback_reason": str(error)})
        return result
