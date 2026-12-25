"""Per-user analysis policy. Workers reload at task boundaries."""
import base64
import ctypes
import json
import os
import re
import tempfile
from threading import RLock

from assethub_backend.providers import bailian
from assethub_backend.operations import billing
from assethub_backend.operations import throughput
from assethub_backend.storage.runtime_paths import AI

FILE = AI / 'analysis.json'
DEFAULT_KEY = bailian.KEY
DEFAULTS = dict(mode=bailian.ENGINE, region=bailian.REGION, consent=bailian.CONSENT,
                day=billing.DAY // 1000000, month=billing.MONTH // 1000000)
guard = RLock()


def protect(data, decrypt=False):
    if os.name != 'nt':
        raise ValueError('请在服务环境中设置 DASHSCOPE_API_KEY')
    class Blob(ctypes.Structure):
        _fields_ = [('size', ctypes.c_uint32), ('data', ctypes.c_void_p)]
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    result = Blob()
    library = ctypes.windll.crypt32
    function = library.CryptUnprotectData if decrypt else library.CryptProtectData
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ValueError('无法使用当前 Windows 账户读取或保存密钥')
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def read():
    if not FILE.exists():
        return DEFAULTS.copy()
    return json.loads(FILE.read_text(encoding='utf8'))


def reload():
    if not FILE.exists():
        return
    with guard:
        config = read()
        key = DEFAULT_KEY
        if config.get('secret'):
            key = protect(base64.b64decode(config['secret']), True).decode()
        bailian.KEY = key
        bailian.ENGINE = config['mode']
        bailian.REGION = config['region']
        bailian.CONSENT = config['consent']
        billing.DAY = config['day'] * 1000000
        billing.MONTH = config['month'] * 1000000


def settings(payload=None):
    with guard:
        config = read()
        config.update(throughput.validate(config))
        if payload is not None:
            config.update(throughput.validate(config|payload))
            mode = payload['mode']
            region = payload['region']
            if mode not in ('local','bailian') or region not in ('cn-beijing','ap-southeast-1'):
                raise ValueError('分析模式或地域无效')
            for field in ('day','month'):
                amount = payload[field]
                if type(amount) is not int or not 1 <= amount <= 100000:
                    raise ValueError('预算应为 1 至 100000 元的整数')
                config[field] = amount
            key = payload.get('key','').strip()
            if key:
                if not re.fullmatch(r'[A-Za-z0-9._-]{8,512}',key):
                    raise ValueError('密钥格式无效')
                config['secret'] = base64.b64encode(protect(key.encode())).decode()
            if mode == 'bailian' and (payload.get('consent') is not True or not (DEFAULT_KEY or config.get('secret'))):
                raise ValueError('启用百炼需要密钥并确认发送预览及计费')
            config.update(mode=mode, region=region, consent=mode=='bailian')
            with tempfile.NamedTemporaryFile(dir=AI, mode='w', delete=False) as tmp:
                json.dump(config,tmp)
            os.replace(tmp.name,FILE)
            reload()
        saved = config.pop('secret',None)
        return dict(config,has_key=bool(saved or DEFAULT_KEY))
