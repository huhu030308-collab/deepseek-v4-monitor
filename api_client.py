import time
import json
import asyncio
import httpx
from dataclasses import dataclass
from typing import Optional

from config import V4_PRICING


BALANCE_URL = "https://api.deepseek.com/user/balance"
CHAT_URL = "https://api.deepseek.com/v1/chat/completions"


# ── Balance data classes ──────────────────────────────────────────

@dataclass
class BalanceInfo:
    currency: str
    total_balance: float
    granted_balance: float
    topped_up_balance: float


@dataclass
class BalanceResult:
    is_available: bool
    balance_infos: list[BalanceInfo]
    raw: dict


class DeepSeekAPIError(Exception):
    pass


# ── Client ───────────────────────────────────────────────────────

class DeepSeekClient:
    def __init__(self, api_key: str):
        self.api_key = api_key

    # ── Balance query ──────────────────────────────────────────

    def get_balance(self) -> BalanceResult:
        try:
            resp = httpx.get(
                BALANCE_URL,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPError as e:
            raise DeepSeekAPIError(f"请求失败: {e}") from e

        balance_infos = []
        for info in data.get("balance_infos", []):
            balance_infos.append(BalanceInfo(
                currency=info.get("currency", "CNY"),
                total_balance=float(info.get("total_balance", 0)),
                granted_balance=float(info.get("granted_balance", 0)),
                topped_up_balance=float(info.get("topped_up_balance", 0)),
            ))

        return BalanceResult(
            is_available=data.get("is_available", False),
            balance_infos=balance_infos,
            raw=data,
        )


# ── Key validation ───────────────────────────────────────────────

def validate_api_key(api_key: str) -> tuple[bool, str]:
    """Validate a DeepSeek API key. Returns (is_valid, error_message)."""
    try:
        resp = httpx.get(
            BALANCE_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return True, ""
        elif resp.status_code == 401:
            return False, "Invalid API Key (401 Unauthorized)"
        elif resp.status_code == 403:
            return False, "API Key lacks permission (403 Forbidden)"
        else:
            return False, f"Validation failed (HTTP {resp.status_code})"
    except httpx.TimeoutException:
        return False, "Connection timed out - check your network"
    except Exception as e:
        return False, f"Network error: {str(e)[:80]}"


# ── V4 Cost calculation ──────────────────────────────────────────

def calculate_cost(model: str, prompt_tokens: int, completion_tokens: int,
                   cached_tokens: int = 0) -> dict:
    pricing = V4_PRICING.get(model, V4_PRICING["default"])
    non_cached = max(0, prompt_tokens - cached_tokens)
    prompt_cost = (non_cached / 1_000_000) * pricing["input"] \
                + (cached_tokens / 1_000_000) * pricing["cache_hit"]
    completion_cost = (completion_tokens / 1_000_000) * pricing["output"]
    return {
        "prompt_cost": round(prompt_cost, 8),
        "completion_cost": round(completion_cost, 8),
        "total_cost": round(prompt_cost + completion_cost, 8),
    }


def extract_usage(resp_data: dict) -> dict:
    usage = resp_data.get("usage", {})
    return {
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "total_tokens": usage.get("total_tokens", 0),
        "cached_tokens": usage.get("prompt_tokens_details", {}).get("cached_tokens", 0),
        "reasoning_tokens": usage.get("completion_tokens_details", {}).get("reasoning_tokens", 0),
    }
