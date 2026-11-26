import sys
from urllib.parse import urlsplit

import httpx


def is_free_openrouter(url, model):
    return (urlsplit(str(url)).hostname == "openrouter.ai"
            and (model.endswith(":free") or model == "openrouter/free"))


def remaining_free_requests(key):
    if not key:
        raise ValueError("Missing OpenRouter API key for quota verification.")
    try:
        response = httpx.get("https://openrouter.ai/api/v1/key",
                             headers={"Authorization": f"Bearer {key}"}, timeout=10)
        response.raise_for_status()
        quota = response.json()["data"]["free_model_daily_requests"]
        remaining = quota["remaining"]
        limit = quota["limit"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise ValueError("Could not verify OpenRouter free quota.") from None
    if type(remaining) is not int or type(limit) is not int or not 0 <= remaining <= limit:
        raise ValueError("OpenRouter reported an invalid free quota.")
    return remaining, limit


def budget_check(requests, minimum=0):
    """Reserve every role's calls against one shared OpenRouter free-quota counter."""
    needed = sum(count for _, _, count in requests)
    summary = ", ".join(f"{role} {count}" for role, _, count in requests) or "no OpenRouter calls"
    if not needed:
        print(f"OpenRouter free requests needed: 0 ({summary}).", file=sys.stderr)
        return 0, 0, 0
    quotas = [remaining_free_requests(key) for key in dict.fromkeys(key for _, key, _ in requests)]
    remaining, limit = min(quotas)
    print(f"OpenRouter free requests needed: {needed} ({summary}). Quota left: {remaining}/{limit}.",
          file=sys.stderr, flush=True)
    required = max(needed, minimum)
    if remaining < required:
        raise ValueError(f"OpenRouter quota cannot fit the run: {required} required, {remaining}/{limit} left.")
    return needed, remaining, limit


def require_quota(requests, minimum=0):
    """Use the provider's shared counter for every configured OpenRouter consumer."""
    budget_check(requests, minimum=minimum)


def app_requests(case_count):
    from app import llm

    requests = []
    for role, model, calls in (("counselor", llm.LLM_MODEL, 1), ("planner", llm.PLANNER_MODEL, 2)):
        if is_free_openrouter(llm.LLM_BASE_URL, model):
            requests.append((role, llm.LLM_API_KEY, 4 * calls * case_count))
        if (llm.LLM_FALLBACK_API_KEY and
                is_free_openrouter(llm.LLM_FALLBACK_BASE_URL, llm.LLM_FALLBACK_MODEL)):
            requests.append((f"{role} fallback", llm.LLM_FALLBACK_API_KEY, 4 * calls * case_count))
    return requests
