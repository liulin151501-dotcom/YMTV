# -*- coding: utf-8 -*-
# 荐片 TVBox 插件（单文件，零第三方依赖）
# 作者：xiaolin
# 说明：纯 Python 实现站点加密协议（HMAC 签名 + AES-256-GCM），
#      不依赖 cryptography / pycryptodome，任何 TVBox Python3 环境可直接跑。

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import time
import uuid

try:
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError, URLError
    from urllib.parse import quote, urlencode
except ImportError:  # pragma: no cover
    from urllib2 import Request, urlopen, HTTPError, URLError
    from urllib import quote, urlencode

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1")
CLIENT_VERSION = "5.0.93"

# 候选站点（自动更新域名的兜底层）
FALLBACK_HOSTS = [
    "https://h5.jianpian.tv",
]
# 主域名入口，用来发现最新域名
ENTRY_HOSTS = [
    "https://jianpian.com",
    "https://www.jianpian.com",
]

_UA_BASE64 = None


# =====================================================================
# 一、纯 Python AES-256-GCM
# =====================================================================
_SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a = (a ^ 0x11b) & 0xff
    return a


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        b >>= 1
        a = _xtime(a)
    return p


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _enc_block(w, nr, block):
    s = [block[i] ^ w[i // 4][i % 4] for i in range(16)]
    for rnd in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
        if rnd != nr:
            ns = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                ns += [
                    _gmul(a0, 2) ^ _gmul(a1, 3) ^ a2 ^ a3,
                    a0 ^ _gmul(a1, 2) ^ _gmul(a2, 3) ^ a3,
                    a0 ^ a1 ^ _gmul(a2, 2) ^ _gmul(a3, 3),
                    _gmul(a0, 3) ^ a1 ^ a2 ^ _gmul(a3, 2),
                ]
            s = ns
        s = [s[i] ^ w[4 * rnd + i // 4][i % 4] for i in range(16)]
    return s


def _ghash_mul(x, y):
    z = 0
    v = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        if v & 1:
            v = (v >> 1) ^ (0xe1 << 120)
        else:
            v >>= 1
    return z


class _GCM(object):
    def __init__(self, key):
        self.w, self.nr = _expand_key(key)

    def _ctr(self, j0, data):
        out = bytearray()
        counter = (int.from_bytes(j0[-4:], "big") + 1) & 0xffffffff
        prefix = j0[:-4]
        for i in range(0, len(data), 16):
            ks = _enc_block(self.w, self.nr, list(prefix + counter.to_bytes(4, "big")))
            chunk = data[i:i + 16]
            out += bytes(a ^ b for a, b in zip(chunk, ks[:len(chunk)]))
            counter = (counter + 1) & 0xffffffff
        return bytes(out)

    def _tag(self, h, aad, ct):
        def pad(b):
            return b + b"\x00" * (-len(b) % 16)

        y = 0
        for blk in (pad(aad), pad(ct)):
            for i in range(0, len(blk), 16):
                y = _ghash_mul(y ^ int.from_bytes(blk[i:i + 16], "big"), h)
        y = _ghash_mul(y ^ (((len(aad) * 8) << 64) | (len(ct) * 8)), h)
        return y.to_bytes(16, "big")

    def encrypt(self, nonce, plain, aad=b""):
        h = int.from_bytes(_enc_block(self.w, self.nr, [0] * 16), "big")
        j0 = nonce + b"\x00\x00\x00\x01"
        ct = self._ctr(j0, plain)
        tag = bytes(a ^ b for a, b in zip(_enc_block(self.w, self.nr, list(j0)), self._tag(h, aad, ct)))
        return ct + tag

    def decrypt(self, nonce, data, aad=b""):
        ct, tag = data[:-16], data[-16:]
        h = int.from_bytes(_enc_block(self.w, self.nr, [0] * 16), "big")
        j0 = nonce + b"\x00\x00\x00\x01"
        expect = bytes(a ^ b for a, b in zip(_enc_block(self.w, self.nr, list(j0)), self._tag(h, aad, ct)))
        if not _hmac_compare(expect, tag):
            raise ValueError("bad tag")
        return self._ctr(j0, ct)


def _hmac_compare(a, b):
    if len(a) != len(b):
        return False
    r = 0
    for x, y in zip(a, b):
        r |= x ^ y
    return r == 0


# =====================================================================
# 二、站点加密协议（推导自站点前端实现）
# =====================================================================
def _b64u(raw):
    return base64.b64encode(raw).decode().replace("+", "-").replace("/", "_").rstrip("=")


def _unb64u(text):
    text = text.replace("-", "+").replace("_", "/")
    text += "=" * (-len(text) % 4)
    return base64.b64decode(text)


class Api(object):
    def __init__(self):
        self.host = None
        self.cred = _b64u(os.urandom(32))
        self.device = uuid.uuid4().hex
        self._keycache = {}
        self._host_checked = 0

    # ---------- 域名自动更新 ----------
    def _probe(self, host, timeout=8):
        try:
            req = Request(host + "/api/v1/status", headers={"User-Agent": UA})
            with urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", "ignore"))
            return data.get("service") == "jp-app-api"
        except Exception:
            return False

    def _discover(self):
        """从主域名入口顺藤摸瓜找当前 H5 域名"""
        found = []
        for entry in ENTRY_HOSTS:
            try:
                req = Request(entry, headers={"User-Agent": UA})
                with urlopen(req, timeout=10) as resp:
                    final = resp.geturl()
                    html = resp.read(400000).decode("utf-8", "ignore")
                m = re.search(r"https://h5\.[a-z0-9.\-]+", html)
                if m:
                    found.append(m.group(0).rstrip("/"))
                m2 = re.search(r"/assets/index-[\w\-]+\.js", html)
                if m2:
                    js = self._get_text(final.split("/assets/")[0].rstrip("/") + m2.group(0))
                    m3 = re.search(r"https://h5\.[a-z0-9.\-]+", js or "")
                    if m3:
                        found.append(m3.group(0).rstrip("/"))
            except Exception:
                continue
        return found

    def _get_text(self, url, timeout=12):
        try:
            req = Request(url, headers={"User-Agent": UA})
            with urlopen(req, timeout=timeout) as resp:
                return resp.read(2000000).decode("utf-8", "ignore")
        except Exception:
            return ""

    def base(self, force=False):
        if self.host and not force:
            return self.host
        cands = list(FALLBACK_HOSTS)
        if force or not self.host:
            cands = self._discover() + cands
        seen = set()
        for host in cands:
            host = host.rstrip("/")
            if not host or host in seen:
                continue
            seen.add(host)
            if self._probe(host):
                self.host = host
                return host
        self.host = self.host or FALLBACK_HOSTS[0]
        return self.host

    # ---------- 请求 ----------
    def _headers(self, extra=None):
        h = {
            "Accept": "application/json, application/problem+json",
            "User-Agent": UA,
            "X-Client-App": "jp",
            "X-Client-Platform": "h5",
            "X-Client-Version": CLIENT_VERSION,
            "X-Client-Build": "1",
            "X-Device-ID": self.device,
            "Origin": self.base(),
            "Referer": self.base() + "/",
        }
        if extra:
            h.update(extra)
        return h

    def _keys(self, token):
        if token in self._keycache:
            return self._keycache[token]
        ikm = hashlib.sha256(b"jp-api-v1\x00" + self.device.encode()).digest()
        master = hmac.new(ikm, token.encode(), hashlib.sha256).digest()
        pick = lambda label: hmac.new(master, label.encode() + b"\x01", hashlib.sha256).digest()
        keys = {
            "auth": pick("jp-api-request-auth-v1"),
            "body": pick("jp-api-request-body-v1"),
            "resp": pick("jp-api-response-body-v1"),
        }
        self._keycache[token] = keys
        return keys

    def _raw(self, method, path, body=None, signed=False, timeout=20):
        base = self.base()
        uri = "/api/v1/" + path.lstrip("/")
        url = base + uri
        headers = self._headers()

        if not signed:
            data = None
            if body is not None:
                data = json.dumps(body, separators=(",", ":")).encode()
                headers["Content-Type"] = "application/json"
            req = Request(url, data=data, headers=headers, method=method)
            try:
                with urlopen(req, timeout=timeout) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8", "ignore"))
            except HTTPError as e:
                try:
                    return e.code, json.loads(e.read().decode("utf-8", "ignore"))
                except Exception:
                    return e.code, {}

        keys = self._keys(self.cred)
        ts = int(time.time())
        nonce = os.urandom(12)
        nb = _b64u(nonce)
        raw = b"" if body is None else json.dumps(body, separators=(",", ":")).encode()

        if raw:
            aad = ("jp-api-request-v1\n%s\n%s\n%d\n%s\n%s" % (method, uri, ts, nb, self.device)).encode()
            enc = _GCM(keys["body"]).encrypt(nonce, raw, aad)
            payload = json.dumps({"v": 1, "alg": "A256GCM", "ts": ts, "data": _b64u(enc)}).encode()
            headers["Content-Type"] = "application/vnd.jp.encrypted+json"
        else:
            payload = b""

        msg = "%s\n%s\n%d\n%s\n%s" % (method, uri, ts, nb, hashlib.sha256(payload).hexdigest())
        headers.update({
            "X-JP-Runtime-Authorization": "Bearer " + self.cred,
            "X-JP-Crypto-Version": "1",
            "X-JP-Accept-Business-Status": "body",
            "X-JP-Timestamp": str(ts),
            "X-JP-Nonce": nb,
            "X-JP-Signature": _b64u(hmac.new(keys["auth"], msg.encode(), hashlib.sha256).digest()),
        })

        req = Request(url, data=payload if raw else None, headers=headers, method=method)
        try:
            with urlopen(req, timeout=timeout) as resp:
                status, hdrs, data = resp.status, resp.headers, resp.read()
        except HTTPError as e:
            status, hdrs, data = e.code, e.headers, e.read()

        if hdrs.get("X-JP-Crypto-Version") == "1":
            try:
                env = json.loads(data.decode("utf-8", "ignore"))
                aad = ("jp-api-response-v1\n%s\n%s\n%d\n%s\n%s\n%s"
                       % (method, uri, status, ts, nb, self.device)).encode()
                plain = _GCM(keys["resp"]).decrypt(_unb64u(env["nonce"]), _unb64u(env["data"]), aad)
                return status, json.loads(plain.decode("utf-8", "ignore"))
            except Exception:
                return status, {}
        try:
            return status, json.loads(data.decode("utf-8", "ignore"))
        except Exception:
            return status, {}

    def get(self, path, params=None, signed=False):
        if params:
            clean = [(k, v) for k, v in params.items() if v not in (None, "", [])]
            if clean:
                path += ("&" if "?" in path else "?") + urlencode(clean)
        status, data = self._raw("GET", path, signed=signed)
        if status == 401 and isinstance(data, dict) and data.get("code") == "crypto_required":
            status, data = self._raw("GET", path, signed=True)
        return data if isinstance(data, dict) else {}

    def post(self, path, body):
        status, data = self._raw("POST", path, body, signed=True)
        return data if isinstance(data, dict) else {}


API = Api()


# =====================================================================
# 三、业务接口
# =====================================================================
CURSOR_CHAIN = {}
SHORT_CURSORS = {}


def _chain_cursor(prefix, page, fetch):
    """站点列表用游标翻页（page 参数不生效），按页建立游标链并缓存"""
    if page <= 1:
        return ""
    cur = CURSOR_CHAIN.get((prefix, page))
    if cur:
        return cur
    c = ""
    for p in range(1, page):
        d = fetch(c)
        nxt = d.get("next_cursor")
        if not nxt:
            return ""
        CURSOR_CHAIN[(prefix, p + 1)] = nxt
        c = nxt
    return c


def _short_cursor(page, channel):
    """短剧接口只支持游标翻页，按顺序记录，翻到第几页就用第几页的游标"""
    if page <= 1:
        return ""
    cur = SHORT_CURSORS.get((channel, page))
    if cur:
        return cur
    # 没有记录就从头补齐游标链
    c = ""
    for p in range(1, page):
        d = API.get("shorts/feed", {"page_size": 30, "channel": channel or None, "cursor": c or None})
        nxt = d.get("next_cursor")
        if not nxt:
            return ""
        SHORT_CURSORS[(channel, p + 1)] = nxt
        c = nxt
    return c


CATEGORY_ORDER = ["movie", "series", "anime", "variety", "documentary", "short_drama", "sports"]
CATEGORY_ALIAS = {
    "电影": "movie", "电视剧": "series", "动漫": "anime", "综艺": "variety",
    "纪录片": "documentary", "短剧": "short_drama", "体育": "sports",
}
SORT_MAP = {
    "最新": "latest", "最热": "popular", "评分": "score", "推荐": "latest",
}


def _clean_url(u):
    if not u:
        return ""
    u = str(u).strip()
    if u.startswith("//"):
        u = "https:" + u
    elif u.startswith("uploads/"):
        u = "https://static.szqng.com/" + u
    elif u.startswith("/"):
        u = "https://static.szqng.com" + u
    return u


def _to_video(it):
    wid = it.get("id")
    title = it.get("title") or ""
    remarks = it.get("remarks") or ""
    extra = []
    if it.get("year"):
        extra.append(str(it["year"]))
    if it.get("area"):
        extra.append(str(it["area"]))
    if remarks:
        extra.append(remarks)
    return {
        "vod_id": str(wid),
        "vod_name": title,
        "vod_pic": _clean_url(it.get("poster_url")),
        "vod_remarks": remarks or (extra[-1] if extra else ""),
    }


def _year_list():
    now = time.gmtime().tm_year + 8
    years = [str(y) for y in range(now, 1999, -1)]
    return [{"n": "全部", "v": ""}] + [{"n": y, "v": y} for y in years]


def home_categories():
    data = API.get("catalog/categories")
    items = data.get("items") or []
    classes = []
    filters = {}
    for it in items:
        key = it.get("category_key") or ""
        name = it.get("name") or key
        if not key:
            continue
        classes.append({"type_id": key, "type_name": name})
        schema = it.get("filter_schema") or {}
        groups = []
        for g in schema.get("groups") or []:
            gk = g.get("key")
            if gk in ("tag", "class"):
                gname = "标签" if gk == "tag" else "类型"
            elif gk == "area":
                gname = "地区"
            elif gk == "language":
                gname = "语言"
            elif gk == "year":
                gname = "年份"
            else:
                continue
            opts = g.get("options") or []
            vals = [{"n": "全部", "v": ""}]
            for o in opts:
                v = o.get("value")
                n = o.get("label") or v
                if v is None or v == "":
                    continue
                vals.append({"n": str(n), "v": str(v)})
            groups.append({"key": gk, "name": gname, "value": vals})
        groups.append({"key": "sort", "name": "排序", "value": [
            {"n": "默认", "v": ""}, {"n": "最新", "v": "latest"},
            {"n": "最热", "v": "hot"}, {"n": "评分", "v": "score"},
        ]})
        filters[key] = groups

    # 短剧频道（站点把短剧单独按题材分频道）
    try:
        sc = API.get("shorts/categories").get("items") or []
        if sc:
            classes.append({"type_id": "shorts", "type_name": "短剧频道"})
            vals = [{"n": "全部", "v": ""}]
            for c in sc:
                if c.get("key"):
                    vals.append({"n": c.get("name") or c.get("key"), "v": c.get("key")})
            filters["shorts"] = [{"key": "channel", "name": "题材", "value": vals}]
    except Exception:
        pass

    classes.insert(0, {"type_id": "hot", "type_name": "热门推荐"})
    return classes, filters


def category_list(tid, page, extend):
    page = max(1, int(page or 1))
    size = 30
    extend = extend or {}

    if tid == "hot":
        items = (API.get("rankings/popular", {"page_size": 30}).get("items") or [])
        return [_to_video(x) for x in items], page, page + 1

    if tid == "shorts":
        params = {"page_size": size, "channel": extend.get("channel") or None}
        cursor = _short_cursor(page, extend.get("channel") or "")
        if cursor:
            params["cursor"] = cursor
        data = API.get("shorts/feed", params)
        items = data.get("items") or []
        if data.get("next_cursor"):
            SHORT_CURSORS[(extend.get("channel") or "", page + 1)] = data["next_cursor"]
        return [_to_video(x) for x in items], page, page + 1

    def build(cursor):
        return {
            "category": tid,
            "page_size": size,
            "cursor": cursor or None,
            "area": extend.get("area"),
            "language": extend.get("language"),
            "year": extend.get("year"),
            "tag": extend.get("tag"),
            "class": extend.get("class"),
            "sort": SORT_MAP.get(extend.get("sort")) or None,
        }

    prefix = "%s|%s|%s|%s|%s|%s|%s" % (tid, extend.get("area"), extend.get("language"),
                                       extend.get("year"), extend.get("tag"),
                                       extend.get("class"), extend.get("sort"))
    cursor = _chain_cursor(prefix, page, lambda c: API.get("catalog/works", build(c)))
    data = API.get("catalog/works", build(cursor))
    items = data.get("items") or []
    nxt = data.get("next_cursor")
    if nxt:
        CURSOR_CHAIN[(prefix, page + 1)] = nxt
    return [_to_video(x) for x in items], page, page + 1


def search(key, page=1):
    page = max(1, int(page or 1))
    data = API.get("search", {"q": key, "page": page, "page_size": 30})
    items = data.get("items") or []
    return [_to_video(x) for x in items], page, page + 1


def detail(wid):
    info = API.get("works/" + str(wid))
    if not info.get("title"):
        return None
    play_from = []
    play_url = []

    # 剧集（分页拉全）
    eps = []
    page = 1
    while page <= 40:
        d = API.get("works/%s/episodes" % wid, {"page": page, "page_size": 200})
        batch = d.get("items") or []
        eps.extend(batch)
        total = d.get("total") or len(eps)
        if len(eps) >= total or not batch:
            break
        page += 1

    if not eps:
        eps = [{"index": 0, "key": "1", "name": "正片"}]

    # 线路（只取 hls 类，最多 4 条，默认线放最前）
    lines = []
    try:
        ld = API.get("works/%s/media-lines" % wid, {"delivery_type": "playback", "episode_key": eps[0]["key"],
                                                    "episode_index": eps[0]["index"]}, signed=True)
        for ln in ld.get("items") or []:
            key = ln.get("key")
            protos = ln.get("protocols") or []
            if not key:
                continue
            if protos and not any(p in ("hls", "https", "mp4", "co", "custom") for p in protos):
                continue
            lines.append(ln)
        lines.sort(key=lambda x: -(x.get("priority") or 0))
        lines = lines[:4]
    except Exception:
        lines = []

    def ep_urls(line_key):
        out = []
        for e in eps:
            tag = "line|%s|%s|%s|%s" % (line_key, e.get("key"), e.get("index"), wid)
            out.append("%s$%s" % (e.get("name") or ("第%s集" % (e.get("index", 0) + 1)), tag))
        return "#".join(out)

    play_from.append("默认")
    play_url.append(ep_urls(""))
    for ln in lines:
        play_from.append(ln.get("name") or ln.get("key"))
        play_url.append(ep_urls(ln.get("key")))

    # 演职员
    credits = info.get("credits") or []
    actors = [c.get("name") for c in credits if c.get("role") == "actor" and c.get("name")]
    directors = [c.get("name") for c in credits if c.get("role") == "director" and c.get("name")]

    vod = {
        "vod_id": str(wid),
        "vod_name": info.get("title"),
        "vod_pic": _clean_url(info.get("poster_url") or info.get("backdrop_url")),
        "vod_year": str(info.get("year") or ""),
        "vod_area": info.get("area") or "",
        "vod_lang": info.get("language") or "",
        "vod_remarks": info.get("remarks") or "",
        "type_name": info.get("kind") or "",
        "vod_director": "、".join(directors),
        "vod_actor": "、".join(actors[:12]),
        "vod_content": (info.get("summary") or "").strip(),
        "vod_play_from": "$$$".join(play_from),
        "vod_play_url": "$$$".join(play_url),
    }
    return vod


def play(pid):
    """pid: line|线路key|集key|集index"""
    line, key, idx = "", "1", 0
    if pid.startswith("line|"):
        parts = pid.split("|")
        if len(parts) >= 4:
            line, key, idx = parts[1], parts[2], parts[3]
    body = {"work_id": None, "episode_key": key, "episode_index": int(idx or 0), "delivery_type": "playback"}
    return body, line


def access_url(wid, episode_key, episode_index, line_key=""):
    body = {
        "work_id": int(wid),
        "episode_key": str(episode_key),
        "episode_index": int(episode_index or 0),
        "delivery_type": "playback",
    }
    if line_key:
        body["preferred_line_key"] = line_key
    for _ in range(2):
        data = API.post("media/access", body)
        url = data.get("url")
        if url:
            return url
        time.sleep(0.3)
    return ""


# =====================================================================
# 四、TVBox 接口
# =====================================================================
class Spider(object):
    def __init__(self):
        self.extend = ""

    def init(self, extend=""):
        self.extend = extend or ""
        try:
            API.base()
        except Exception:
            pass
        return None

    def homeContent(self, filter):
        try:
            classes, filters = home_categories()
        except Exception:
            classes, filters = [{"type_id": "movie", "type_name": "电影"}], {}
        return {"class": classes, "filters": filters if filter else {}}

    def homeVideoContent(self):
        try:
            items = (API.get("home").get("latest") or [])
            return {"list": [_to_video(x) for x in items]}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            lst, page, _ = category_list(tid, pg, extend or {})
        except Exception:
            lst, page = [], int(pg or 1)
        return {"list": lst, "page": page, "pagecount": page + 1, "limit": len(lst), "total": 999999}

    def detailContent(self, array):
        wid = array[0] if isinstance(array, list) and array else ""
        try:
            vod = detail(wid)
        except Exception:
            vod = None
        return {"list": [vod] if vod else []}

    def searchContent(self, key, quick, pg="1"):
        try:
            lst, page, _ = search(key, pg)
        except Exception:
            lst, page = [], 1
        return {"list": lst, "page": page, "pagecount": page + 1, "limit": len(lst), "total": 999999}

    def playerContent(self, flag, pid, vipFlags):
        try:
            parts = pid.split("|")
            line = parts[1] if len(parts) >= 4 else ""
            epidx = int(parts[3]) if len(parts) >= 4 else 0
            epkey = parts[2] if len(parts) >= 4 else "1"
            wid = parts[4] if len(parts) >= 5 else flag
            if not wid:
                # 兼容只有 id 的情况
                wid = pid.split("#")[0]
            url = access_url(wid, epkey, epidx, line)
            if not url:
                return {"parse": 1, "url": "", "header": {}}
            return {"parse": 0, "playUrl": "", "url": url,
                    "header": {"User-Agent": UA, "Referer": API.base() + "/"}}
        except Exception:
            return {"parse": 1, "url": "", "header": {}}
