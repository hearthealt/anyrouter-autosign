"""Official WeChat API client shared by sending and QR creation."""
from threading import Lock
from time import monotonic
from urllib.parse import quote

import requests

API_BASE = "https://api.weixin.qq.com/cgi-bin/"
TOKEN_ERRORS = {40001, 40014, 42001}
_tokens: dict[tuple[str, str], tuple[str, float]] = {}
_token_lock = Lock()


class WeChatAPIError(Exception):
    def __init__(self, code: int | None = None):
        self.code = code
        super().__init__(f"微信接口返回错误（{code}）" if code is not None else "无法连接微信接口")


def _request(method: str, path: str, **kwargs) -> dict:
    try:
        response = requests.request(method, API_BASE + path, timeout=(3, 6), allow_redirects=False, **kwargs)
        if not 200 <= response.status_code < 300:
            raise WeChatAPIError()
        data = response.json()
    except (requests.RequestException, ValueError):
        # 原始请求异常可能包含 access_token 或 AppSecret。
        raise WeChatAPIError() from None
    if not isinstance(data, dict):
        raise WeChatAPIError()
    code = data.get("errcode", 0)
    if code != 0:
        raise WeChatAPIError(code if type(code) is int else None)
    return data


def _access_token(app_id: str, app_secret: str, *, obsolete: str | None = None) -> str:
    with _token_lock:
        now = monotonic()
        key = (app_id, app_secret)
        cached = _tokens.get(key)
        if cached and cached[1] > now and (obsolete is None or cached[0] != obsolete):
            return cached[0]
        for expired in [k for k, (_, expires_at) in _tokens.items() if expires_at <= now]:
            del _tokens[expired]
        data = _request("GET", "token", params={
            "grant_type": "client_credential", "appid": app_id, "secret": app_secret,
        })
        token = data.get("access_token")
        if not isinstance(token, str) or not token:
            raise WeChatAPIError()
        ttl = data.get("expires_in", 7200)
        _tokens[key] = (token, now + max(0, ttl - 60) if type(ttl) is int else now)
        return token


def call_wechat(config: dict, path: str, data: dict) -> dict:
    app_id, app_secret = config.get("app_id"), config.get("app_secret")
    if not app_id or not app_secret:
        raise WeChatAPIError()
    token = _access_token(app_id, app_secret)
    try:
        return _request("POST", path, params={"access_token": token}, json=data)
    except WeChatAPIError as exc:
        if exc.code not in TOKEN_ERRORS:
            raise
    token = _access_token(app_id, app_secret, obsolete=token)
    return _request("POST", path, params={"access_token": token}, json=data)


def create_qr_url(config: dict, scene: str, expires_in: int) -> tuple[str, int]:
    result = call_wechat(config, "qrcode/create", {
        "expire_seconds": expires_in,
        "action_name": "QR_STR_SCENE",
        "action_info": {"scene": {"scene_str": scene}},
    })
    ticket = result.get("ticket")
    ttl = result.get("expire_seconds", expires_in)
    if not isinstance(ticket, str) or not ticket or type(ttl) is not int or ttl <= 0:
        raise WeChatAPIError()
    return "https://mp.weixin.qq.com/cgi-bin/showqrcode?ticket=" + quote(ticket, safe=""), min(ttl, expires_in)
