from dataclasses import dataclass
from datetime import datetime, timezone
import requests
import time

@dataclass
class CheckResult:
    url: str
    is_up: bool
    status_code: int | None
    response_time_ms: float | None
    error_type: str | None
    checked_at: datetime


def check_website(url:str) -> CheckResult:
    try:
        start = time.perf_counter()
        response = requests.get(url, headers={"User-Agent": "WatchtowerMonitor/1.0"}, timeout=(3.05, 10.0))
        end = time.perf_counter()

        count = round((end - start) * 1000, 2)

        result = CheckResult(url, is_up=response.ok, status_code=response.status_code, response_time_ms=count, error_type = None if response.ok else f"HTTP_{response.status_code}", checked_at=datetime.now(timezone.utc))
    except requests.exceptions.Timeout as err:
        result = CheckResult(url, is_up=False, status_code=None, response_time_ms=None, error_type="Timeout", checked_at=datetime.now(timezone.utc))
    except requests.exceptions.SSLError as err:
        result = CheckResult(url, is_up=False, status_code=None, response_time_ms=None, error_type="SSLError", checked_at=datetime.now(timezone.utc))
    except requests.exceptions.ConnectionError as err:
        result = CheckResult(url, is_up=False, status_code=None, response_time_ms=None, error_type="ConnectionError", checked_at=datetime.now(timezone.utc))
    except requests.exceptions.RequestException as err:
        result = CheckResult(url, is_up=False, status_code=None, response_time_ms=None, error_type="RequestError", checked_at=datetime.now(timezone.utc))

    return result

if __name__ == "__main__":
    for test_url in [
        "https://www.google.com",
        "https://httpbin.org/status/503",
        "https://this-domain-does-not-exist-12345.com",
    ]:
        print(check_website(test_url))