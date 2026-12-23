"""Groq Chat Completions HTTP adapter: bounded retries, no body logging."""

import json
import logging
import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import monotonic, sleep

import httpx
from fastapi import Request

from .config import Settings
from .errors import APIError

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_RESPONSE_BYTES = 256_000
MAX_ERROR_BYTES = 16_384
# All attempts and waits of one API request must fit inside this window, which
# stays below the mobile client's 130 second timeout.
RETRY_WINDOW_SECONDS = 105
PER_MINUTE = ("tpm", "rpm", "itpm", "otpm")
logger = logging.getLogger("fitagent.agent")


def _limit_type(body: object) -> tuple[str, str]:
    """Classify explicit provider wording only; never return freeform content.

    Groq's token headers always describe TPM, even on a request-rate error.
    Their presence alone therefore cannot establish the cause of a 429.
    """
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return "unknown", "unknown"
    allowed = {"itpm": "itpm", "otpm": "otpm", "tpm": "tpm", "tokens_per_minute": "tpm", "rpm": "rpm", "requests_per_minute": "rpm",
               "tpd": "tpd", "tokens_per_day": "tpd", "rpd": "rpd", "requests_per_day": "rpd"}
    for field in ("limit_type", "type", "code"):
        value = error.get(field)
        if isinstance(value, str) and value.lower() in allowed:
            return allowed[value.lower()], "provider_field"
    message = error.get("message")
    if not isinstance(message, str) or len(message) > 8192:
        return "unknown", "unknown"
    # "output tokens per minute" also contains "tokens per minute": classify the
    # directional limits first and remove them before looking for combined TPM.
    directional = {"otpm": r"\boutput tokens? per minute\b|\bOTPM\b",
                   "itpm": r"\binput tokens? per minute\b|\bITPM\b"}
    for kind, pattern in directional.items():
        if re.search(pattern, message, re.IGNORECASE):
            return kind, "provider_message"
    patterns = {"tpm": r"\bTPM\b|\btokens? per minute\b", "rpm": r"\bRPM\b|\brequests? per minute\b",
                "tpd": r"\bTPD\b|\btokens? per day\b", "rpd": r"\bRPD\b|\brequests? per day\b"}
    found = [kind for kind, pattern in patterns.items() if re.search(pattern, message, re.IGNORECASE)]
    return (found[0], "provider_message") if len(found) == 1 else ("multiple", "provider_message") if found else ("unknown", "unknown")


def _retry_after(value: str | None) -> tuple[float | None, str | None]:
    if value is None or len(value) > 128:
        return None, None
    if re.fullmatch(r"\d{1,8}(?:\.\d{1,6})?", value.strip()):
        seconds = float(value.strip())
        return (seconds, None) if math.isfinite(seconds) and seconds <= 604800 else (None, None)
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            return None, None
        when = when.astimezone(timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds()), when.isoformat()
    except (ValueError, TypeError, OverflowError):
        return None, None


def _safe_integer(headers, name: str) -> int | None:
    value = headers.get(name, "")
    return int(value) if re.fullmatch(r"\d{1,12}", value) else None


_ALLOWED_TOOLS = frozenset({"search_exercises", "create_workout_schedule",
                            "validate_workout_plan", "get_workout_progress"})


def failed_generation_diagnosis(body: object, tools: list[dict]) -> tuple[str, str]:
    """Inspect only in memory. Return constants, never provider text/arguments.

    Recognize one unambiguous JSON call or Groq's function-tag representation.
    Unsupported formats, multiple calls and freeform reasoning remain unknown.
    This is diagnostic only: never execute or repair a failed generation.
    """
    error = body.get("error") if isinstance(body, dict) else None
    raw = error.get("failed_generation") if isinstance(error, dict) else None
    if not isinstance(raw, str) or len(raw) > MAX_ERROR_BYTES:
        return "unknown", "unknown"
    try:
        tagged = re.fullmatch(r"\s*<function=([A-Za-z_][A-Za-z_0-9]*)>(.*?)</function>\s*", raw, re.DOTALL)
        if tagged:
            name, arguments = tagged.groups()
        else:
            call = json.loads(raw)
            if isinstance(call, dict) and "tool_calls" in call:
                calls = call["tool_calls"]
                if not isinstance(calls, list) or len(calls) != 1:
                    return "unknown", "unknown"
                call = calls[0]
            if not isinstance(call, dict):
                return "unknown", "unknown"
            call = call.get("function", call)
            if not isinstance(call, dict):
                return "unknown", "unknown"
            name, arguments = call.get("name"), call.get("arguments")
        if not isinstance(name, str):
            return "unknown", "unknown"
        if name not in _ALLOWED_TOOLS:
            return "unknown_tool", "unknown"
        schema = next((item["function"]["parameters"] for item in tools
                       if item.get("function", {}).get("name") == name), None)
        if schema is None:
            return "unavailable_tool", name
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except (ValueError, RecursionError):
                return "invalid_json_arguments", name
        if not isinstance(arguments, dict):
            return "invalid_argument_shape", name
        if any(key not in arguments for key in schema.get("required", [])):
            return "missing_required_argument", name
        if schema.get("additionalProperties") is False and set(arguments) - set(schema.get("properties", {})):
            return "unexpected_argument", name
        return "unknown", name
    except (ValueError, TypeError, KeyError, RecursionError):
        return "unknown", "unknown"


def _quota_numbers(message: object) -> dict[str, int | None]:
    """Extract only the integers Groq reports; never the surrounding text."""
    result: dict[str, int | None] = {}
    for name in ("limit", "used", "requested"):
        match = (re.search(rf"\b{name}:? (\d[\d,]{{0,14}})", message, re.IGNORECASE)
                 if isinstance(message, str) and len(message) <= 8192 else None)
        result[name] = int(match.group(1).replace(",", "")) if match else None
    return result


def log_http_error(response: httpx.Response, deadline: float, *, tools: list[dict]) -> dict:
    body = None
    try:
        data = bytearray()
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > MAX_ERROR_BYTES or monotonic() > deadline:
                break
            data.extend(chunk)
        else:
            body = json.loads(data)
    except (ValueError, TypeError, RecursionError, httpx.HTTPError):
        pass  # Preserve the HTTP error even if its optional diagnostic body fails.
    kind, source = _limit_type(body)
    error = body.get("error", {}) if isinstance(body, dict) else {}
    known_codes = {"rate_limit_exceeded", "tool_use_failed", "json_validate_failed", "context_length_exceeded",
                   "invalid_request_error", "invalid_api_key", "model_not_found", "insufficient_quota"}
    provider_code = "unknown"
    if isinstance(error, dict):
        for field in ("code", "type"):
            if isinstance(error.get(field), str) and error[field] in known_codes:
                provider_code = error[field]
                break
    if provider_code == "tool_use_failed" or isinstance(error, dict) and "failed_generation" in error:
        category, tool_name = failed_generation_diagnosis(body, tools)
        logger.warning("groq_tool_failure category=%s tool=%s", category, tool_name)
    seconds, when = _retry_after(response.headers.get("retry-after"))
    logger.warning("groq_http_error status=%d limit_type=%s limit_source=%s provider_code=%s retry_after_seconds=%s retry_after_date=%s token_limit=%s token_remaining=%s request_limit=%s request_remaining=%s",
                   response.status_code, kind, source, provider_code, seconds, when,
                   _safe_integer(response.headers, "x-ratelimit-limit-tokens"),
                   _safe_integer(response.headers, "x-ratelimit-remaining-tokens"),
                   _safe_integer(response.headers, "x-ratelimit-limit-requests"),
                   _safe_integer(response.headers, "x-ratelimit-remaining-requests"))
    message = error.get("message") if isinstance(error, dict) else None
    numbers = _quota_numbers(message)
    too_large = (isinstance(message, str) and "request too large" in message.lower()) or (
        numbers["limit"] is not None and numbers["requested"] is not None
        and numbers["requested"] > numbers["limit"])
    logger.warning("groq_quota limit_type=%s limit=%s used=%s requested=%s request_too_large=%s",
                   kind, numbers["limit"], numbers["used"], numbers["requested"], too_large)
    return {"kind": kind, "code": provider_code, "retry_after": seconds,
            "too_large": too_large, **numbers}


class GroqClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._deadline: float | None = None  # One instance serves one API request.

    def _payload(self, messages: list[dict], tools: list[dict]) -> dict:
        budgets = self.settings.completion_budgets()
        functions = [tool.get("function", {}) for tool in tools]
        max_tokens = max((budgets.get(item.get("name"), budgets["final"]) for item in functions),
                         default=budgets["final"])
        max_tokens = min(max_tokens, self.settings.groq_max_output_tokens)
        properties = [item.get("parameters", {}).get("properties", {}) for item in functions]
        if len(functions) == 1 and "sessions" not in properties[0]:
            # Revision loop stages answer with a few IDs at most. Reserving more
            # would use up the per-minute output quota across its several calls.
            max_tokens = min(max_tokens, 384 if "candidate_ids" in properties[0] else 256)
        payload = {"model": self.settings.groq_model, "messages": messages,
                   "temperature": 0, "max_completion_tokens": max_tokens}
        # Reasoning tokens count as output tokens and can exhaust a small budget.
        if self.settings.groq_model.startswith("qwen/qwen3"):
            payload["reasoning_effort"] = "none"
        elif self.settings.groq_model.startswith("openai/gpt-oss"):
            payload["reasoning_effort"] = "low"
        if tools:
            payload.update(tools=tools, tool_choice="auto")
            if len(functions) == 1 and "sessions" in properties[0]:
                payload["tool_choice"] = {"type": "function", "function": {"name": functions[0]["name"]}}
        # With no tools, omit both tools and tool_choice.
        return payload

    def complete(self, *, messages: list[dict], tools: list[dict], timeout: float) -> dict:
        if not self.settings.groq_api_key:
            raise APIError(503, "groq_not_configured", "Groq is not configured on the backend.")
        if self._deadline is None:
            self._deadline = monotonic() + RETRY_WINDOW_SECONDS
        payload = self._payload(messages, tools)
        retries, shrunk = 0, False
        while True:
            status, message, info = self._send(payload, tools, timeout)
            if status == 200:
                return message
            if status in (429, 413):
                if info["too_large"]:
                    # Waiting cannot help. Shrink the output reservation once.
                    fitted = int(info["limit"] * 0.95) if info["kind"] == "otpm" and info["limit"] else 0
                    if not shrunk and 128 <= fitted < payload["max_completion_tokens"]:
                        payload["max_completion_tokens"], shrunk = fitted, True
                        logger.warning("groq_retry reason=output_limit max_completion_tokens=%d", fitted)
                        continue
                    raise APIError(502, "groq_request_too_large", "The request exceeds a Groq model limit.")
                if info["kind"] in ("tpd", "rpd"):
                    raise APIError(429, "groq_daily_limit", "Groq daily quota reached.")
                wait = info["retry_after"]
                if wait is None and info["kind"] in PER_MINUTE:
                    wait = 2.0 ** (retries + 1)
                if wait is None or not self._may_retry(retries, wait):
                    raise APIError(429, "groq_rate_limited", "Groq quota or rate limit reached.",
                                   retry_after=math.ceil(wait) if wait else 60)
            elif status in (500, 502, 503) and self._may_retry(retries, 2.0 ** (retries + 1)):
                wait = 2.0 ** (retries + 1)
            elif status in (401, 403):
                raise APIError(503, "groq_auth_failed", "Groq authentication is unavailable.")
            elif status == 404 or info["code"] == "model_not_found":
                raise APIError(503, "groq_model_unavailable", "The configured Groq model is unavailable.")
            elif status in (408, 504):
                raise APIError(504, "groq_timeout", "Groq request timed out.")
            elif info["code"] == "tool_use_failed":
                raise APIError(502, "groq_tool_use_failed", "The model produced an invalid tool call.")
            else:
                raise APIError(502, "groq_unavailable", "Groq could not complete the request.")
            retries += 1
            logger.warning("groq_retry reason=http_%d attempt=%d wait_seconds=%.1f", status, retries, wait)
            sleep(wait + 0.25)

    def _may_retry(self, retries: int, wait: float) -> bool:
        return (retries < self.settings.groq_max_retries
                and wait <= self.settings.groq_max_retry_wait_seconds
                and monotonic() + wait + 5 < self._deadline)

    def _send(self, payload: dict, tools: list[dict], timeout: float):
        max_tokens = payload["max_completion_tokens"]
        deadline = monotonic() + timeout
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False) as client:
                with client.stream("POST", GROQ_CHAT_URL, headers={
                    "Authorization": f"Bearer {self.settings.groq_api_key}",
                }, json=payload) as response:
                    # Never expose upstream error bodies, headers or exception strings.
                    if response.status_code != 200:
                        return response.status_code, None, log_http_error(response, deadline, tools=tools)
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if monotonic() > deadline:
                            raise APIError(504, "groq_timeout", "Groq request timed out.")
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE_BYTES:
                            raise APIError(502, "groq_invalid_response", "Groq response was invalid.")
                    body = json.loads(data)
                    choice = body["choices"][0]
                    if not isinstance(choice, dict):
                        raise ValueError
                    usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
                    logger.info("groq_usage prompt_tokens=%s completion_tokens=%s max_completion_tokens=%d",
                                *(usage.get(k) if type(usage.get(k)) is int else None
                                  for k in ("prompt_tokens", "completion_tokens")), max_tokens)
                    if choice.get("finish_reason") == "length":
                        logger.warning("groq_output_truncated max_completion_tokens=%d", max_tokens)
                        raise APIError(502, "groq_output_truncated", "Groq output reached its token limit.")
                    message = choice["message"]
                    if not isinstance(message, dict):
                        raise ValueError
                    return 200, message, None
        except httpx.TimeoutException:
            raise APIError(504, "groq_timeout", "Groq request timed out.") from None
        except httpx.HTTPError:
            raise APIError(502, "groq_unavailable", "Groq could not complete the request.") from None
        except (ValueError, KeyError, IndexError, TypeError):
            raise APIError(502, "groq_invalid_response", "Groq response was invalid.") from None


def get_groq_client(request: Request) -> GroqClient:
    return GroqClient(request.app.state.settings)
