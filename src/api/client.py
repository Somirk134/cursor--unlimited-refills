# Decompiled with PyLingual (https://pylingual.io)
# Internal filename: 'api\\client.py'
# Bytecode version: 3.11a7e (3495)
# Source timestamp: 1970-01-01 00:00:00 UTC (0)

"""API 客户端 — pool_tester 使用的核心接口（设备、拉号、换号、登录）。"""
from __future__ import annotations
import uuid
import os
import json
import logging
import platform
import hashlib
import base64
import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from version import APP_VERSION
log = logging.getLogger(__name__)
API_BASE_PRIMARY = 'https://vaultbyte.top'
API_BASE_FALLBACK = 'http://64.90.0.203'
DEFAULT_API_BASES = (API_BASE_PRIMARY, API_BASE_FALLBACK)
_GATEWAY_CODES = frozenset({503, 504, 502})
_NO_PROXY = {'http': None, 'https': None}
_USER_AGENT = f'WuxianAssistant/{APP_VERSION}'
def _ca_bundle() -> str | bool:
    # irreducible cflow, using cdg fallback
    """返回 requests 可用的 CA 路径；main.py 启动时会写入稳定路径到环境变量。"""
    # ***<module>._ca_bundle: Failure: Compilation Error
    for key in ['REQUESTS_CA_BUNDLE', 'SSL_CERT_FILE']:
        p = os.environ.get(key, '')
        if p and os.path.isfile(p):
            return p
    try:
        import certifi
        p = certifi.where()
        if p and os.path.isfile(p):
            return p
    except Exception:
        pass
    return True
def _request_opts(base: str) -> dict:
    """按地址类型选择代理/证书策略。"""
    opts = {}
    if base.startswith('http://'):
        opts['proxies'] = _NO_PROXY
    else:
        ca = _ca_bundle()
        if ca is not True:
            opts['verify'] = ca
    return opts
def _config_dir() -> str:
    system = platform.system()
    if system == 'Windows':
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'WuxianAssistant')
    else:
        if system == 'Darwin':
            return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'WuxianAssistant')
        else:
            xdg = os.environ.get('XDG_CONFIG_HOME', '')
            base = xdg if xdg else os.path.join(os.path.expanduser('~'), '.config')
            return os.path.join(base, 'WuxianAssistant')
CONFIG_DIR = _config_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, 'device.json')
USER_FILE = os.path.join(CONFIG_DIR, 'user.json')
_LEGACY_DIR = os.path.join(os.path.expanduser('~'), '.wuxian-assistant')
_LEGACY_FILE = os.path.join(_LEGACY_DIR, 'device.json')
class DeviceInfo:
    def __init__(self):
        self._device_code = ''
        self._load_or_generate()
    def _load_or_generate(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        for path in (CONFIG_FILE, _LEGACY_FILE):
            if os.path.exists(path):
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        self._device_code = data['device_code']
                    if path == _LEGACY_FILE:
                        self._save()
                except Exception:
                    pass
                else:
                    break
        else:
            self._generate_new()
    def _generate_new(self):
        self._device_code = uuid.uuid4().hex
        self._save()
    def _save(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.DeviceInfo._save: Failure: Compilation Error
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump({'device_code': self._device_code}, f, indent=2)
        except OSError:
            return None
    @property
    def code(self) -> str:
        return self._device_code
class ApiClient:
    _AUTH_EXPIRED_KEYWORDS = ('未登录', '登录已过期', '请重新登录')
    _BANNED_KEYWORDS = ('已被封禁',)
    _DEVICE_BLOCKED_KEYWORDS = ('网络设备异常',)
    def _parse_response(self, resp: requests.Response) -> dict:
        if resp.status_code in _GATEWAY_CODES:
            return {'success': False, 'message': f'服务器暂时不可用(HTTP {resp.status_code})。若浏览器能打开官网，请关闭代理/VPN 后重试，或等待片刻再试。', 'data': None}
        else:
            try:
                data = resp.json()
            except ValueError:
                snippet = (resp.text or '').strip().replace('\n', ' ')[:240]
                return {'success': False, 'message': snippet or f'HTTP {resp.status_code}', 'data': None}
            if not isinstance(data, dict):
                return {'success': resp.ok, 'message': '', 'data': data}
            else:
                result = {'success': bool(data.get('success')), 'message': data.get('message', ''), 'data': data.get('data')}
                if not result['success']:
                    msg = result['message']
                    if data.get('deviceBlocked') or (msg and any((kw in msg for kw in self._DEVICE_BLOCKED_KEYWORDS))):
                        result['device_blocked'] = True
                    if msg and any((kw in msg for kw in self._AUTH_EXPIRED_KEYWORDS)):
                            result['auth_expired'] = True
                    if msg and any((kw in msg for kw in self._BANNED_KEYWORDS)):
                            result['user_banned'] = True
                return result
    def __init__(self, base_url: str | None=None):
        if base_url:
            self._base_urls = [base_url.rstrip('/')]
        else:
            self._base_urls = list(DEFAULT_API_BASES)
        self.timeout = 15
        self.device = DeviceInfo()
        self._user_token = ''
        self._user_info = {}
        self._session = requests.Session()
        self._load_user_session()
    @property
    def base_url(self) -> str:
        return self._base_urls[0]
    def _promote_base(self, index: int) -> None:
        if 0 < index < len(self._base_urls):
            url = self._base_urls.pop(index)
            self._base_urls.insert(0, url)
            log.info('[net] 切换 API 地址至 %s', url)
    def _load_user_session(self):
        # irreducible cflow, using cdg fallback
        # ***<module>.ApiClient._load_user_session: Failure: Compilation Error
        if os.path.exists(USER_FILE):
            try:
                with open(USER_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self._user_token = data.get('token', '')
                    self._user_info = data.get('user', {})
            except Exception:
                return None
    def _save_user_session(self, token: str, user: dict):
        # irreducible cflow, using cdg fallback
        # ***<module>.ApiClient._save_user_session: Failure: Compilation Error
        self._user_token = token
        self._user_info = user
        try:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(USER_FILE, 'w', encoding='utf-8') as f:
                json.dump({'token': token, 'user': user}, f, indent=2)
        except OSError:
            return None
    @property
    def is_logged_in(self) -> bool:
        return bool(self._user_token)
    @property
    def user_info(self) -> dict:
        return self._user_info
    @property
    def user_token(self) -> str:
        return self._user_token
    def _user_headers(self) -> dict:
        h = {'User-Agent': _USER_AGENT, 'X-Device-Code': self.device.code}
        if self._user_token:
            h['X-User-Token'] = self._user_token
        return h
    def _log_net_error(self, method: str, url: str, exc: BaseException) -> None:
        """记录网络异常细节到日志，用于排查\"网页能开 / 客户端连不上\"。\n        关键诊断信息：异常具体类型 + 系统代理（PAC 不解析、ProxyServer 才会暴露）。"""
        try:
            import urllib.request
            env_proxies = urllib.request.getproxies()
        except Exception:
            env_proxies = {}
        log.error('[net] %s %s 失败: %s: %s | 系统代理=%s', method, url, type(exc).__name__, str(exc)[:200], env_proxies or '无')
    def _request(self, method: str, path: str, *, params: dict=None, json: dict=None, timeout: float | None=None) -> dict:
        # irreducible cflow, using cdg fallback
        # ***<module>.ApiClient._request: Failure: Compilation Error
        last_resp = None
        last_err = ''
        t = timeout or self.timeout
        connect_t = min(8.0, t)
        req_timeout = (connect_t, t)
        headers = self._user_headers()
        for i, base in enumerate(self._base_urls):
            try:
                url = f"{base.rstrip('/')}{path}"
                opts = _request_opts(base)
                r = self._session.request(method, url, params=params, json=json, headers=headers, timeout=req_timeout, **opts)
                if r.status_code in _GATEWAY_CODES and i < len(self._base_urls) - 1:
                    log.warning('[net] %s %s -> HTTP %d, try fallback', method, url, r.status_code)
                    last_resp = r
                    continue
                if i > 0 and r.status_code not in _GATEWAY_CODES:
                    self._promote_base(i)
                return self._parse_response(r)
            except (requests.ConnectionError, requests.Timeout) as e:
                last_err = f'{type(e).__name__}: {str(e)[:160]}'
                self._log_net_error(method, url, e)
                if i < len(self._base_urls) - 1:
                    log.warning('[net] %s %s failed (%s), try fallback', method, url, type(e).__name__)
                    continue
            except Exception as e:
                last_err = f'{type(e).__name__}: {str(e)[:160]}'
                self._log_net_error(method, url, e)
                if i < len(self._base_urls) - 1:
                    log.warning('[net] %s %s failed (%s), try fallback', method, url, type(e).__name__)
                    continue
                return {'success': False, 'message': f'请求异常: {e}', 'data': None}
        if last_resp is not None:
            return self._parse_response(last_resp)
        else:
            msg = '无法连接服务器，请检查网络连接后重试'
            if last_err:
                low = last_err.lower()
                if 'ssl' in low or 'certificate' in low:
                    msg = '无法连接服务器（证书校验失败），请更新系统或联系客服'
                else:
                    if 'proxy' in low:
                        msg = '无法连接服务器（代理异常），请检查 Clash/VPN 或关闭代理后重试'
                log.error('[net] 全部地址失败: %s', last_err)
            return {'success': False, 'message': msg, 'data': None}
    def _get(self, path: str, params: dict=None, timeout: float | None=None) -> dict:
        return self._request('GET', path, params=params, timeout=timeout)
    def _post(self, path: str, data: dict=None, timeout: float | None=None) -> dict:
        return self._request('POST', path, json=data, timeout=timeout)
    _SHARED_SECRET = 'WuxianAssistant@2026#Sec'
    _AES_KEY = hashlib.sha256(_SHARED_SECRET.encode()).digest()[:16]
    @classmethod
    def _encrypt(cls, plaintext: str) -> str:
        iv = os.urandom(16)
        cipher = AES.new(cls._AES_KEY, AES.MODE_CBC, iv)
        ct = cipher.encrypt(pad(plaintext.encode(), AES.block_size))
        return base64.b64encode(iv + ct).decode()
    @classmethod
    def _decrypt(cls, ciphertext: str) -> str:
        raw = base64.b64decode(ciphertext)
        iv, ct = (raw[:16], raw[16:])
        cipher = AES.new(cls._AES_KEY, AES.MODE_CBC, iv)
        return unpad(cipher.decrypt(ct), AES.block_size).decode()
    def init_device(self, refresh: bool=False, timeout: float | None=None) -> dict:
        params = {'refresh': 'true'} if refresh else None
        return self._get('/api/v2/device/init', params=params, timeout=timeout)
    def get_credentials(self, timeout: float | None=None, force_new: bool=False) -> dict:
        """领取账号。force_new=True 表示当前账号被真实限流（429/体内限流），\n        要求后端**跳过用量门槛的\"复用当前账号\"逻辑**、强制发一个新号——否则后端会因\n        「刀数未达阈值」把同一个已被限流的账号又发回来。"""
        try:
            payload = {'device_code': self.device.code}
            if force_new:
                payload['force_new'] = 'true'
            encrypted_req = self._encrypt(json.dumps(payload))
            resp = self._post('/api/v2/cursor/credentials', {'data': encrypted_req}, timeout=timeout)
            if not resp.get('success'):
                return resp
            else:
                encrypted_data = resp.get('data')
                if not encrypted_data or not isinstance(encrypted_data, str):
                    return resp
                else:
                    decrypted = self._decrypt(encrypted_data)
                    resp['data'] = json.loads(decrypted)
                    return resp
        except Exception as e:
            return {'success': False, 'message': f'数据通信异常: {e}', 'data': None}
    def reuse_history_account(self, email: str) -> dict:
        try:
            encrypted_req = self._encrypt(json.dumps({'device_code': self.device.code, 'email': email}))
            resp = self._post('/api/v2/cursor/reuse', {'data': encrypted_req})
            if not resp.get('success'):
                return resp
            else:
                encrypted_data = resp.get('data')
                if not encrypted_data or not isinstance(encrypted_data, str):
                    return resp
                else:
                    decrypted = self._decrypt(encrypted_data)
                    resp['data'] = json.loads(decrypted)
                    return resp
        except Exception as e:
            return {'success': False, 'message': f'数据通信异常: {e}', 'data': None}
    def refresh_count(self, timeout: float | None=None) -> dict:
        return self._get('/api/v2/cursor/count', timeout=timeout)
    def _get_config_value(self, path: str, timeout: float | None=None):
        """Fetch a config value from backend using authenticated _get()."""
        r = self._get(path, timeout=timeout)
        if r.get('success') and r.get('data') is not None:
            return r['data']
        else:
            return None
    def _get_config_dict(self, path: str, timeout: float | None=None) -> dict:
        raw = self._get_config_value(path, timeout=timeout)
        if raw is None:
            return {}
        else:
            if isinstance(raw, str):
                try:
                    return json.loads(raw)
                except (json.JSONDecodeError, ValueError):
                    return {}
            else:
                if isinstance(raw, dict):
                    return raw
                else:
                    return {}
    def get_seamless_switch_config(self) -> dict:
        return self._get_config_dict('/api/v2/config/seamless-switch')
    def get_auto_switch_config(self) -> dict:
        return self._get_config_dict('/api/v2/config/auto-switch')
    def get_auto_switch_percent(self, timeout: float | None=None) -> float | None:
        """返回后台配置的换号用量百分比阈值（float）。异常/无配置返回 None（调用方用默认值）。"""
        raw = self._get_config_value('/api/v2/config/auto-switch-percent', timeout=timeout)
        if raw is None:
            return None
        else:
            try:
                val = float(str(raw).strip())
            except (TypeError, ValueError):
                return None
            if val <= 0 or val > 100:
                return None
            else:
                return val
    def get_switch_gate(self, timeout: float | None=None) -> dict:
        """换号前查询当前账号用量门槛。返回 {enabled, allow, percent, threshold, status, reason}。\n\n        网络/服务异常一律返回 allow=True（fail-open），不阻塞换号。\n        """
        r = self._get('/api/v2/cursor/switch-gate', timeout=timeout)
        if r.get('success') and isinstance(r.get('data'), dict):
            return r['data']
        else:
            return {'enabled': False, 'allow': True, 'reason': 'request_failed'}
    def unified_redeem(self, code: str) -> dict:
        return self._post('/api/v2/device/unified-redeem', {'code': code})
    def login(self, email: str, password: str) -> dict:
        resp = self._post('/api/v2/user/login', {'email': email, 'password': password})
        if resp.get('success') and resp.get('data'):
                d = resp['data']
                self._save_user_session(d.get('token', ''), {'user_id': d.get('user_id'), 'email': d.get('email'), 'nickname': d.get('nickname')})
        return resp
    def get_device_code(self) -> str:
        return self.device.code
