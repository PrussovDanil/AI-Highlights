"""Small outbound-only Bot API client. Never log URLs, messages or credentials."""
from http.client import HTTPSConnection, HTTPException
import json
import secrets
from pathlib import Path
from app.notify_key import load


class ApiError(Exception):
    def __init__(self, code: int, delay: int = 5):
        self.code, self.delay = code, delay
        super().__init__(f"Telegram status {code}")


class Telegram:
    def __init__(self) -> None:
        self._token = load()

    def video(self, owner: int, path: Path, caption: str, markup: dict) -> dict:
        boundary = secrets.token_hex(24)
        body = bytearray()
        for name, value in {"chat_id": str(owner), "caption": caption,
                            "reply_markup": json.dumps(markup), "protect_content": "true",
                            "supports_streaming": "true"}.items():
            body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                         f'\r\n\r\n{value}\r\n').encode())
        body.extend((f'--{boundary}\r\nContent-Disposition: form-data; name="video"; '
                     'filename="preview.mp4"\r\nContent-Type: video/mp4\r\n\r\n').encode())
        body.extend(path.read_bytes())
        body.extend(f"\r\n--{boundary}--\r\n".encode())
        conn = HTTPSConnection("api.telegram.org", timeout=150)
        try:
            conn.request("POST", "/bot"+self._token+"/sendVideo", body,
                         {"Content-Type": "multipart/form-data; boundary="+boundary})
            response = conn.getresponse()
            data = json.loads(response.read())
            if not data.get("ok"):
                raise ApiError(response.status)
            return data["result"]
        except (HTTPException, OSError, ValueError, KeyError):
            raise ApiError(0) from None
        finally:
            conn.close()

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
