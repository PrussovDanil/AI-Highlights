"""Small outbound-only Bot API client. Never log URLs, messages or credentials."""
from http.client import HTTPSConnection, HTTPException
import json
from app.notify_key import load


class ApiError(Exception):
    def __init__(self, code: int, delay: int = 5):
        self.code, self.delay = code, delay
        super().__init__(f"Telegram status {code}")


class Telegram:
    def __init__(self) -> None:
        self._token = load()

    def call(self, method: str, **params):
        conn = HTTPSConnection("api.telegram.org", timeout=28)
        try:
            conn.request("POST", "/bot"+self._token+"/"+method, json.dumps(params).encode(),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = json.loads(response.read())
            if not data.get("ok"):
                raise ApiError(response.status, int(data.get("parameters", {}).get("retry_after", 5)))
            return data["result"]
        except (HTTPException, OSError, ValueError, KeyError):
            raise ApiError(0) from None
        finally:
            conn.close()


if __name__ == "__main__":
    api = Telegram()
    print(api.call("getMe")["username"])
    print("webhook", bool(api.call("getWebhookInfo")["url"]))
