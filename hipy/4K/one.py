#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ONE一个 —— WeBox 源 (user.one v3.0.0) 的 Python 移植版。

原源的协议在这里完整保留：
  * 所有请求参数都用 AES-128-CBC（固定 key/iv）加密后 base64 放进 body
  * 响应既可能是明文 JSON，也可能是同样方式加密的密文，两种都处理
  * 每个请求带头 platform / uuid / timestamp / token / sign，sign = md5(md5("0.0.0.0.3.<ts>..<uuid>") + SALT)
  * 先打 bootstrap 拿 token + 线路域名，之后所有接口带 token
  * 线路有多个域名，逐个试，成功一个就记住

依赖：pip install requests cryptography

命令行：
    python3 one.py cats
    python3 one.py list --cat newest --page 1
    python3 one.py list --cat hot
    python3 one.py list --cat jp
    python3 one.py search 关键词
    python3 one.py detail 123456
    python3 one.py play 123456
    python3 one.py play 123456 789012     # 合集的某一集
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.parse
from datetime import datetime

import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

APP_KEY = b"l*bv%Ziq000Biaog"
APP_IV = b"8597506002939249"
SIGN_SALT = "m4n2hjPeYWkD6tFpqKF^3HO^h24P@idT"
APP_VERSION = "1.6.0"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SEED_HOSTS = [
    "https://api.2b37894.com",
    "https://api.35a46dd.com",
    "https://api.43b8477.com",
    "https://api.5ce3771.com",
    "https://api.61c76a0.com",
    "https://api.632d809.com",
    "https://api.3459381.com",
    "https://api.em1oifd0.com",
    "https://api.j7y675.com",
]

PLAIN_IMG_HOSTS = [
    "https://imgpw807.s7n7ue8.com",
    "https://imgpw807.2u7qzt7.com",
    "https://img807.hkq57tt.com",
    "https://imgsu807.hkq57tt.com",
]
ENC_IMG_HOSTS = ["gdliren123.com", "u3wwetf.com", "m6qzbb4.com", "bdsy56.com", "gzjsqx.com", "k8b3rsp.com"]
BAD_HOSTS = ["imgsu807.hkq57tt.com"]
IMG_PROXY = "https://wsrv.nl/?url="

VIDEO_MODELS = [6, 3]
PARTITIONS = [
    {"id": "jp", "tag": 2, "title": "日本"},
    {"id": "cn", "tag": 3, "title": "国产"},
    {"id": "us", "tag": 1, "title": "欧美"},
    {"id": "live", "tag": 4, "title": "ONE 直播"},
]
CATEGORIES = [("newest", "最新视频"), ("hot", "热门视频")] + [(p["id"], p["title"]) for p in PARTITIONS]

ONE_PAGE_SIZE = 24
MONTH_TTL = 120
MONTH_TTL_OLD = 6 * 3600

TAG_US = re.compile(
    r"^(欧美|美国|英国|德国|法国|意大利|西班牙|荷兰|瑞典|瑞士|奥地利|波兰|捷克|匈牙利|罗马尼亚|保加利亚|俄罗斯|乌克兰|"
    r"白俄罗斯|拉脱维亚|立陶宛|爱沙尼亚|巴西|墨西哥|阿根廷|哥伦比亚|秘鲁|智利|古巴|委内瑞拉|拉美|拉丁|加拿大|澳洲|"
    r"澳大利亚|新西兰|印度|泰国|越南|菲律宾|印尼|马来西亚|阿拉伯|异域|土耳其|迪拜|以色列|伊朗|黑人|金发|白人|碧眼|"
    r"西方|外国|欧美无码|欧美精品)$"
)
TAG_JP = re.compile(r"^(日本|日系|日韩|日本无码|日本精品)$")
TAG_CN = re.compile(r"^(国产|国语|华语|国产精品|国产无码|港台|台湾|香港|新加坡)$")
STRONG_US = re.compile(
    r"(p站|onlyfans|fansly|faphouse|pjgirls|deeper|tushy|vixen|blacked|brazzers|realitykings|bangbros|"
    r"teamskeet|mylf|chaturbate|cb站|推特|fansone|manyvids)", re.I)
STRONG_CN = re.compile(
    r"(ai短剧|短剧|探花|门事件|绿播|微密圈|抖音|快手|b站|91|抖阴|杏吧|麻豆|天美|糖心|精东|国语|华语|国产精品)", re.I)


class SourceError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# --------------------------------------------------------------------------
# 加解密 / 签名
# --------------------------------------------------------------------------

def aes_encrypt_b64(text: str) -> str:
    padder = padding.PKCS7(128).padder()
    data = padder.update(text.encode()) + padder.finalize()
    enc = Cipher(algorithms.AES(APP_KEY), modes.CBC(APP_IV)).encryptor()
    return base64.b64encode(enc.update(data) + enc.finalize()).decode()


def aes_decrypt_b64(text: str) -> str:
    raw = base64.b64decode(text)
    dec = Cipher(algorithms.AES(APP_KEY), modes.CBC(APP_IV)).decryptor()
    data = dec.update(raw) + dec.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return (unpadder.update(data) + unpadder.finalize()).decode()


def md5_hex(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()


def clean(s) -> str:
    s = "" if s is None else str(s)
    s = re.sub(r"<[^>]*>", " ", s)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&quot;", '"'), ("&#39;", "'"),
                 ("&lt;", "<"), ("&gt;", ">")):
        s = s.replace(a, b)
    return re.sub(r"\s+", " ", s).strip()


def pick(*values):
    for v in values:
        if v is not None and str(v).strip() != "":
            return v
    return ""


def make_uuid() -> str:
    raw = "%032x" % random.getrandbits(128)
    return raw[0:8] + "-" + raw[8:12] + "-4" + raw[13:16] + "-a" + raw[17:20] + "-" + raw[20:32]


def month_start(offset: int = 0) -> str:
    now = datetime.now()
    y, m = now.year, now.month - int(offset or 0)
    while m <= 0:
        m += 12
        y -= 1
    return f"{y}-{m:02d}-01"


def month_label(offset: int = 0) -> str:
    s = month_start(offset)
    y, m = s.split("-")[0], int(s.split("-")[1])
    return f"{y}年{m}月"


# --------------------------------------------------------------------------
# 主体
# --------------------------------------------------------------------------

class One:
    def __init__(self, session_file: str = "", timeout: int = 12):
        self.timeout = int(timeout or 12)
        self.http = requests.Session()
        self.http.headers.update({"User-Agent": UA})
        self.session_file = session_file or os.path.join(os.path.expanduser("~"), ".one_source_session.json")
        self.S = None
        self._month_cache: dict[tuple, tuple[float, list, bool]] = {}

    # -- 会话 -------------------------------------------------------------
    def load_session(self) -> dict:
        if self.S:
            return self.S
        saved = None
        try:
            with open(self.session_file, "r", encoding="utf-8") as f:
                saved = json.load(f)
        except Exception:  # noqa: BLE001
            saved = None
        if isinstance(saved, dict) and saved.get("token"):
            self.S = saved
            placeholders = {"host": "", "api": [], "image": [], "resource": [], "fimg": [], "video": [],
                            "video_hls": [], "audio": [], "vplay": [], "vdl": [], "audl": [], "ts": 0}
            for k, v in placeholders.items():
                self.S.setdefault(k, v)
            return self.S
        self.S = {"uuid": make_uuid(), "host": "", "token": "", "api": [], "image": [], "resource": [],
                  "fimg": [], "video": [], "video_hls": [], "audio": [], "vplay": [], "vdl": [], "audl": [],
                  "ts": 0}
        return self.S

    def save_session(self):
        try:
            with open(self.session_file, "w", encoding="utf-8") as f:
                json.dump(self.S, f, ensure_ascii=False)
        except Exception:  # noqa: BLE001
            pass

    # -- 请求 -------------------------------------------------------------
    def _headers(self, token: str | None = None) -> dict:
        s = self.load_session()
        ts = int(time.time())
        sign = md5_hex(md5_hex(f"0.0.0.0.3.{ts}..{s['uuid']}") + SIGN_SALT)
        return {
            "platform": "3",
            "uuid": s["uuid"],
            "timestamp": str(ts),
            "token": s["token"] if token is None else token,
            "app-version": APP_VERSION,
            "sign": sign,
            "user-key": "",
            "ip": "0.0.0.0",
            "User-Agent": UA,
            "Accept": "*/*",
            "Content-Type": "application/x-www-form-urlencoded",
        }

    @staticmethod
    def _enc_query(params: dict | None) -> str:
        if not params:
            return ""
        parts = []
        for k, v in params.items():
            if v is None or v == "":
                continue
            parts.append(f"{urllib.parse.quote(str(k), safe='')}={urllib.parse.quote(str(v), safe='')}")
        return "&".join(parts)

    @staticmethod
    def _parse_payload(text):
        if text is None:
            return None
        s = text.strip() if isinstance(text, str) else json.dumps(text)
        if not s:
            return None
        if s[0] == "{":
            try:
                return json.loads(s)
            except Exception:  # noqa: BLE001
                return None
        try:
            plain = aes_decrypt_b64(s)
        except Exception:  # noqa: BLE001
            return None
        try:
            return json.loads(plain)
        except Exception:  # noqa: BLE001
            return None

    def _post_raw(self, host: str, path: str, params: dict | None, token: str | None):
        qs = self._enc_query(params)
        body = aes_encrypt_b64(qs) if qs else ""
        url = host + "/v2.5/" + path
        timeout = 4 if path == "bootstrap" else self.timeout
        try:
            r = self.http.post(url, data=body.encode(), headers=self._headers(token), timeout=timeout)
        except requests.RequestException:
            return None
        if r.status_code >= 400:
            return None
        return self._parse_payload(r.text)

    def _hosts(self) -> list[str]:
        s = self.load_session()
        out: list[str] = []
        if s.get("host"):
            out.append(s["host"])
        for h in s.get("api") or []:
            if h not in out:
                out.append(h)
        for h in SEED_HOSTS:
            if h not in out:
                out.append(h)
        return out

    def call(self, path: str, params: dict | None = None, token: str | None = None, renewed: bool = False):
        self.load_session()
        last_error = None
        for host in self._hosts():
            data = self._post_raw(host, path, params, token)
            if not data:
                last_error = "响应无法解析"
                continue
            code = int(data.get("code") or 0)
            if code == 200:
                if self.S["host"] != host:
                    self.S["host"] = host
                    self.save_session()
                return data.get("data")
            if code == 401:
                last_error = "认证失效"
                break
            if code in (403, 450):
                raise SourceError("AUTH_REQUIRED", "当前账号没有此内容的访问权限")
            raise SourceError("INVALID_RESPONSE", f"ONE 接口返回错误（{code}）")

        if last_error == "认证失效" and not renewed:
            self.bootstrap(force=True)
            return self.call(path, params, token, renewed=True)
        raise SourceError("NETWORK", "ONE 暂时无法响应，请稍后重试")

    def bootstrap(self, force: bool = False) -> dict:
        s = self.load_session()
        if not force and s.get("token") and s.get("host"):
            return s
        for host in self._hosts():
            data = self._post_raw(host, "bootstrap", None, "")
            if data and int(data.get("code") or 0) == 200 and isinstance(data.get("data"), dict):
                payload = data["data"]
                user = payload.get("user") or {}
                self.S["host"] = host
                self.S["token"] = str(user.get("token") or "")
                self._apply_domains(payload.get("domain") or {})
                self.S["ts"] = int(time.time() * 1000)
                self.save_session()
                return self.S
        raise SourceError("NETWORK", "ONE 初始化失败，请检查网络或节点")

    def _apply_domains(self, domain: dict):
        mapping = {
            "api": "api", "image": "image", "resource": "resource", "flutter_img": "fimg",
            "video": "video", "video_hls": "video_hls", "audio": "audio",
            "flutter_video_play": "vplay", "flutter_video_download": "vdl", "audio_download": "audl",
        }
        for src, dst in mapping.items():
            v = domain.get(src)
            if isinstance(v, list) and v:
                self.S[dst] = list(v)

    # -- 图片 -------------------------------------------------------------
    @staticmethod
    def _host_bad(h: str) -> bool:
        return any(b in h for b in BAD_HOSTS)

    def _img_hosts(self) -> list[str]:
        s = self.load_session()
        out: list[str] = []

        def add(items):
            for h in items or []:
                h = str(h or "").rstrip("/")
                if h and h not in out and not self._host_bad(h):
                    out.append(h)

        add(s.get("fimg"))
        add(s.get("resource"))
        add(PLAIN_IMG_HOSTS)
        return out

    def _abs_image(self, path: str) -> str:
        if not path:
            return ""
        p = str(path)
        if re.match(r"^https?://", p):
            for h in ENC_IMG_HOSTS:
                if h in p:
                    return self._pick_img_host(p) + urllib.parse.urlsplit(p).path
            return p
        return self._pick_img_host(p) + p

    def _pick_img_host(self, p: str) -> str:
        hosts = self._img_hosts() or ["https://img807.hkq57tt.com"]
        h = 0
        for ch in p:
            h = (h * 31 + ord(ch)) & 0xFFFFFFFF
        return hosts[h % len(hosts)]

    @staticmethod
    def _gif_to_jpeg(url: str) -> str:
        if not re.search(r"\.gif(\?|$)", str(url), re.I):
            return url
        return IMG_PROXY + urllib.parse.quote(url, safe="") + "&output=jpg&w=520"

    def _best_image(self, a: dict) -> str:
        if not a:
            return ""
        cands = [a.get("thumbnail"), a.get("thumb"), a.get("video_cover"), a.get("cover"), a.get("thumb_tiny")]
        for key in ("multi_pic_thumbnail", "thumbnail_list"):
            if isinstance(a.get(key), list) and a[key]:
                cands.extend(a[key])
        gif = ""
        for c in cands:
            u = self._abs_image(c)
            if not u:
                continue
            if re.search(r"\.gif(\?|$)", u, re.I):
                gif = gif or u
                continue
            return u
        return self._gif_to_jpeg(gif) if gif else ""

    # -- 分类 / 列表 -------------------------------------------------------
    def categories(self) -> list[dict]:
        return [{
            "key": "category", "label": "栏目", "type": "select", "default": "newest",
            "options": [{"label": label, "value": key} for key, label in CATEGORIES],
        }]

    def list(self, page: int = 1, category: str = "newest") -> dict:
        page = max(1, int(page or 1))
        category = (category or "newest").strip()
        if category not in dict(CATEGORIES):
            raise SourceError("INVALID_RESPONSE", "分类无效")
        self.bootstrap()

        if category == "live":
            rows = self._live(page)
            items = [self._item(a) for a in rows]
            return {"items": items, "nextCursor": str(page + 1) if len(rows) >= ONE_PAGE_SIZE else None}

        part = next((p for p in PARTITIONS if p["id"] == category), None)
        sort = "like_number" if category == "hot" else "published_at"
        rows = self._feed(page * ONE_PAGE_SIZE, sort, part)
        chunk = rows[(page - 1) * ONE_PAGE_SIZE: page * ONE_PAGE_SIZE]
        return {"items": [self._item(a) for a in chunk],
                "nextCursor": str(page + 1) if len(chunk) >= ONE_PAGE_SIZE else None}

    def search(self, keyword: str, page: int = 1) -> dict:
        q = str(keyword or "").strip()
        if not q:
            return {"items": [], "nextCursor": None}
        page = max(1, int(page or 1))
        self.bootstrap()
        rows = self.call("article/search", {"keyword": q, "model_id": 0, "series_category": 0,
                                           "page": page, "size": ONE_PAGE_SIZE})
        if not isinstance(rows, list):
            raise SourceError("INVALID_RESPONSE", "搜索格式无效")
        return {"items": [self._item(a) for a in rows],
                "nextCursor": str(page + 1) if len(rows) >= ONE_PAGE_SIZE else None}

    def _discovery(self, model: int, offset: int, page: int, sort: str) -> list:
        rows = self.call("article/discovery", {
            "model_id": model, "published_at": month_start(offset),
            "page": page, "size": ONE_PAGE_SIZE, "sort": sort or "published_at",
        })
        if rows is None:
            return []
        if not isinstance(rows, list):
            raise SourceError("INVALID_RESPONSE", "ONE 目录返回格式不正确")
        return [self._compact(a) for a in rows if isinstance(a, dict)]

    def _compact(self, a: dict) -> dict:
        keys = ["id", "model_id", "title", "video_name", "author", "published_at", "views", "like_number",
                "description", "subtitle", "video_length", "length", "duration", "size",
                "thumbnail", "thumb", "video_cover", "cover", "thumb_tiny", "multi_pic_thumbnail",
                "thumbnail_list", "video_download", "video_file", "preview_video"]
        out = {k: a[k] for k in keys if k in a}
        out["tags"] = self._tag_list(a)
        return out

    @staticmethod
    def _tag_list(a: dict) -> list[str]:
        out = []
        for t in (a.get("tags") or []):
            v = t if isinstance(t, str) else (t.get("slug") or t.get("name") or t.get("title") or t.get("tag_name") or "") if isinstance(t, dict) else ""
            v = re.sub(r"\s+", " ", str(v or "")).strip()
            if v:
                out.append(v)
        return out

    def _month_rows(self, offset: int, sort: str, need: int = ONE_PAGE_SIZE) -> list:
        """取某个月目录（多个 model 合并、排序去重）。按需翻页，够用就停。"""
        key = (month_start(offset), sort)
        ttl = MONTH_TTL if int(offset or 0) <= 1 else MONTH_TTL_OLD
        cached = self._month_cache.get(key)
        if cached and (len(cached[1]) >= need or cached[2]):
            return cached[1]

        rows: list[dict] = []
        pages = {m: 1 for m in VIDEO_MODELS}
        done: set[int] = set()
        while len({str(a.get("id")) for a in rows}) < need and len(done) < len(VIDEO_MODELS):
            for model in VIDEO_MODELS:
                if model in done:
                    continue
                batch = self._discovery(model, offset, pages[model], sort)
                pages[model] += 1
                rows.extend(batch)
                if len(batch) < ONE_PAGE_SIZE or pages[model] > 20:
                    done.add(model)
            if len(rows) > 600:
                break

        seen, uniq = set(), []
        for a in rows:
            rid = str(a.get("id"))
            if rid in seen:
                continue
            seen.add(rid)
            uniq.append(a)
        if sort == "like_number":
            uniq.sort(key=lambda x: -(int(x.get("like_number") or 0)))
        else:
            uniq.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
        self._month_cache[key] = (time.time(), uniq, len(done) >= len(VIDEO_MODELS))
        return uniq

    def _feed(self, need: int, sort: str, part: dict | None) -> list[dict]:
        """按月份往前翻，攒够 need 条（对应原源的 nextMonthArticle / feedPage）。"""
        out: list[dict] = []
        seen: set[str] = set()
        empty_run = 0
        offset = 0
        while len(out) < need and offset < 400:
            rows = self._month_rows(offset, sort, max(1, need - len(out)))
            if not rows:
                empty_run += 1
                offset += 1
                if empty_run >= 8:
                    break
                continue
            empty_run = 0
            for a in rows:
                if len(out) >= need:
                    break
                rid = str(a.get("id"))
                if rid in seen:
                    continue
                if part and self._classify_part(a) != part["id"]:
                    continue
                if self._preview_only(a):
                    continue
                seen.add(rid)
                out.append(a)
            offset += 1
        return out

    def _live(self, page: int) -> list[dict]:
        rows = self.call("article/search", {"keyword": "ONE直播", "model_id": 0,
                                           "series_category": 0, "page": page, "size": ONE_PAGE_SIZE})
        if not isinstance(rows, list):
            raise SourceError("INVALID_RESPONSE", "回放目录格式无效")
        return rows

    # -- 分类判定 ---------------------------------------------------------
    def _classify_part(self, a: dict) -> str:
        title = str(pick(a.get("title"), a.get("video_name"), "") or "")
        if "[ONE直播" in title:
            return "live"
        if "直播回放" in title and re.search(r"one直播", title, re.I):
            return "live"
        if STRONG_US.search(title):
            return "us"
        if STRONG_CN.search(title):
            return "cn"
        if re.search(r"[\u3040-\u30ff]", title):
            return "jp"
        if re.search(r"\b[a-z]{2,5}[-_]\d{2,5}\b", title, re.I):
            return "jp"
        by_tag = self._region_by_tags(a)
        return by_tag or self._classify_by_text(a)

    def _region_by_tags(self, a: dict) -> str:
        us = jp = cn = 0
        for t in self._tag_list(a):
            if TAG_US.match(t):
                us += 1
            elif TAG_JP.match(t):
                jp += 1
            elif TAG_CN.match(t):
                cn += 1
        if us and us >= jp and us >= cn:
            return "us"
        if jp and jp >= cn:
            return "jp"
        if cn:
            return "cn"
        return ""

    @staticmethod
    def _classify_by_text(a: dict) -> str:
        title = str(pick(a.get("title"), a.get("video_name"), "") or "")
        t = title + " " + str(a.get("author") or "")
        low = t.lower()
        if re.search(r"[\u3040-\u30ff]", t):
            return "jp"
        if re.search(
            r"(p站|pornhub|onlyfans|fansly|faphouse|pjgirls|deeper|tushy|vixen|blacked|brazzers|realitykings|"
            r"naught(y|iamerica)|bangbros|teamskeet|mylf|chaturbate|cb站|推特|x站|洋马|白人|金发|碧眼|欧美|美国|"
            r"英国|德国|法国|俄罗斯|乌克兰|巴西|拉美|拉丁|大洋马|洋妞|老外|外国|bbc|bwc|尼哥|黑大炮|捷克|西班牙|"
            r"意大利|加拿大|澳洲|印度|泰国|越南|菲律宾|印尼|马来西亚|阿拉伯|异域|土耳其|迪拜|以色列|韩国|韩系|波兰|"
            r"匈牙利|罗马尼亚|latina|ebony|russian|blonde)", low, re.I):
            return "us"
        if re.search(r"\b[a-z]{2,5}[-_]\d{2,5}\b", low):
            return "jp"
        if re.search(
            r"(无码|有码|人妻|女优|痴女|素人|日系|日本|和服|风俗|fc2|heyzo|jav|myfans|oppai|s1|sod|falen|moodyz|"
            r"prestige|ideapocket|ipx|ssni|miaa|madonna|ダスッ|カリビアン|加勒比|一本道|天然むすめ|tokyo\s*hot|"
            r"10musume|heydouga|无修正|中文字幕|熟女|女教师|痴汉|电车|东京|大阪|温泉)", t, re.I):
            return "jp"
        if re.search(
            r"(ai短剧|短剧|探花|门事件|绿播|福利姬|网红|主播|大秀|微密圈|抖音|快手|b站|私拍|旗袍|学生妹|御姐|大圈|"
            r"传媒|天美|麻豆|星空|糖心|91|抖阴|杏吧|蜜桃|精东|国产|国语|华语|coser|cosplay|推特福利|私人订制|定制合集)",
            t, re.I):
            return "cn"
        cjk = len(re.findall(r"[\u3400-\u9fff]", t))
        lat = len(re.findall(r"[a-zA-Z]", t))
        if lat > cjk * 1.5 and lat > 6:
            return "us"
        return "cn"

    # -- 条目 / 详情 -------------------------------------------------------
    def _item(self, a: dict) -> dict:
        rid = str(a.get("id"))
        cover = self._best_image(a)
        info = self._strip_live_tag(clean(pick(a.get("title"), a.get("video_name"), "ONE #" + rid)))
        bits = [("直播回放" if info["live"] else self._model_name(a.get("model_id")))]
        if a.get("author"):
            bits.append(clean(a["author"]))
        if a.get("published_at"):
            bits.append(str(a["published_at"])[:10])
        if a.get("views"):
            bits.append("观看 " + str(a["views"]))
        if a.get("like_number"):
            bits.append("赞 " + str(a["like_number"]))
        item = {
            "id": rid,
            "title": info["title"],
            "kind": "unknown",
            "subtitle": " · ".join(bits),
        }
        if cover:
            item["poster"] = cover
        sec = self._duration_seconds(a)
        if sec > 0:
            item["duration"] = sec
        if re.match(r"^\d+(\.\d+)?\s*(KB|MB|GB|TB)$", str(a.get("size") or "").strip(), re.I):
            item["size"] = str(a["size"]).strip()
        return item

    @staticmethod
    def _model_name(mid) -> str:
        try:
            m = int(mid)
        except (TypeError, ValueError):
            return "内容"
        return {1: "图集", 2: "视频", 3: "视频", 4: "图文", 5: "音频", 6: "长视频"}.get(m, "内容")

    @staticmethod
    def _strip_live_tag(title: str) -> dict:
        m = re.match(r"^\[(ONE\s*直播[^\]]*)\]\s*", str(title or ""), re.I)
        if not m:
            return {"title": str(title or ""), "live": False}
        return {"title": str(title)[m.end():].strip(), "live": True}

    @staticmethod
    def _duration_seconds(a: dict) -> int:
        try:
            v = int(a.get("video_length") or 0)
        except (TypeError, ValueError):
            v = 0
        if v > 0:
            return v
        text = str(a.get("length") or a.get("duration") or "").strip()
        if not text:
            return 0
        m = re.match(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$", text)
        if m:
            return (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) if m.group(3) else (
                int(m.group(1)) * 60 + int(m.group(2)))
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:分钟|分|min)", text, re.I)
        if m:
            return round(float(m.group(1)) * 60)
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:小时|h)", text, re.I)
        if m:
            return round(float(m.group(1)) * 3600)
        m = re.search(r"(\d+)\s*(?:秒|s)$", text, re.I)
        return int(m.group(1)) if m else 0

    @staticmethod
    def _preview_only(a: dict) -> bool:
        if not a:
            return True
        if str(a.get("video_download") or ""):
            return False
        f = str(a.get("video_file") or "")
        if not f:
            return bool(str(a.get("preview_video") or ""))
        if str(a.get("preview_video") or "") == f:
            return True
        return bool(re.search(r"preview|sample|_pr\.mp4|-pr\.mp4", f, re.I))

    def _article(self, aid: str) -> dict:
        if not re.match(r"^\d+$", str(aid)):
            raise SourceError("NOT_FOUND", "内容标识无效")
        self.bootstrap()
        a = self.call("article/detail", {"id": int(aid)})
        if not isinstance(a, dict):
            raise SourceError("NOT_FOUND", "内容不存在")
        return a

    def detail(self, content_id: str) -> dict:
        a = self._article(content_id)
        eps = self._episodes(a)
        title = self._strip_live_tag(clean(pick(a.get("title"), a.get("video_name"))))["title"]
        out = {"id": str(content_id), "kind": "series" if len(eps) > 1 else "unknown"}
        if title:
            out["title"] = title
        cover = self._best_image(a)
        if cover:
            out["poster"] = cover
        out["summary"] = clean(pick(a.get("description"), a.get("video_name")))
        out["groups"] = [{"id": "main", "name": "播放", "episodes": eps}] if eps else []
        return out

    def _episodes(self, a: dict) -> list[dict]:
        coll = a.get("collection_list")
        if isinstance(coll, list) and coll:
            out, seen = [], set()
            for i, ep in enumerate(coll):
                eid = str(ep.get("id"))
                if not re.match(r"^\d+$", eid):
                    raise SourceError("INVALID_RESPONSE", "选集标识无效")
                if eid in seen:
                    raise SourceError("INVALID_RESPONSE", "选集标识重复")
                seen.add(eid)
                name = clean(ep.get("video_name") or ep.get("title")) or f"第 {ep.get('episode') or len(seen)} 场"
                out.append({"id": eid, "name": name})
            return out
        if self._video_lines(a):
            return [{"id": str(a.get("id")), "name": "预览" if self._preview_only(a) else "正片"}]
        return []

    # -- 播放 -------------------------------------------------------------
    def _video_hosts(self) -> list[str]:
        s = self.load_session()
        out: list[str] = []
        for key in ("video", "vdl", "vplay", "audl", "audio"):
            for h in s.get(key) or []:
                h = str(h or "").rstrip("/")
                if h and h not in out and not self._host_bad(h):
                    out.append(h)
        return out or ["https://46e9nz.mfpt8g.com", "https://f86xxm.upmf83.com"]

    def _abs_video(self, path: str, kind: str = "video") -> str:
        if not path:
            return ""
        p = str(path)
        if re.match(r"^https?://", p):
            return p
        s = self.load_session()
        hosts = s.get({"hls": "video_hls", "audio": "audio"}.get(kind, "video")) or ["https://46e9nz.mfpt8g.com"]
        return hosts[0] + ("" if p.startswith("/") else "/") + p

    def _video_lines(self, a: dict) -> list[dict]:
        lines: list[dict] = []
        hosts = self._video_hosts()
        preview_only = self._preview_only(a)

        def push(path, label, desc):
            if not path:
                return
            p = str(path)
            if re.match(r"^https?://", p):
                lines.append({"name": label + " · 线路 1" + ("（H.265）" if re.search(r"h265", p, re.I) else ""),
                              "description": desc, "url": p})
                return
            for i, h in enumerate(hosts[:5]):
                lines.append({"name": f"{label} · 线路 {i + 1}" + ("（H.265）" if re.search('h265', p, re.I) else ""),
                              "description": desc, "url": h + ("" if p.startswith("/") else "/") + p})

        push(a.get("video_download"), "MP4", "ONE 直连 · 支持拖动")
        if not preview_only and a.get("video_file") and str(a.get("video_file")) != str(a.get("video_download") or ""):
            push(a.get("video_file"), "MP4", "ONE 直连 · 支持拖动")
        elif preview_only:
            push(a.get("video_file"), "预告 MP4", "ONE 直连 · 预告片（非完整版）")
        if not lines or preview_only:
            if a.get("video_hls"):
                lines.append({"name": "HLS 备用", "description": "ONE HLS · 加密清单，可能无法直接播放",
                              "url": self._abs_video(a["video_hls"], "hls")})
            if a.get("video_hls_h265"):
                lines.append({"name": "HLS H.265 备用", "description": "ONE HLS · 加密清单，可能无法直接播放",
                              "url": self._abs_video(a["video_hls_h265"], "hls")})
        if a.get("audio_file"):
            lines.append({"name": "音频", "description": "ONE FM", "url": self._abs_video(a["audio_file"], "audio")})
        if a.get("audio_hls"):
            lines.append({"name": "音频 HLS", "description": "ONE FM · HLS",
                          "url": self._abs_video(a["audio_hls"], "hls")})
        if not lines and a.get("preview_video"):
            lines.append({"name": "预览", "description": "ONE 预览片段",
                          "url": self._abs_video(a["preview_video"])})
        return lines

    def play(self, content_id: str, episode_id: str | None = None, group_id: str = "main") -> dict:
        if (group_id or "main") != "main":
            raise SourceError("NOT_FOUND", "线路已变化")
        parent = self._article(content_id)
        eps = self._episodes(parent)
        ep_id = str(episode_id if episode_id not in (None, "") else content_id)
        if eps and not any(e["id"] == ep_id for e in eps):
            raise SourceError("NOT_FOUND", "选集已变化，请重新打开详情")

        target = parent if ep_id == str(content_id) else self._article(ep_id)
        seen, sources = set(), []
        for line in self._video_lines(target):
            url = line["url"]
            if not url or url in seen or re.search(r"/encry/", url, re.I):
                continue
            seen.add(url)
            ext = re.search(r"\.(m3u8|mp4|m4a|mp3)(?:$|[?#])", url, re.I)
            mime = ("application/vnd.apple.mpegurl" if ext and ext.group(1).lower() == "m3u8"
                    else "audio/mpeg" if "音频" in line["name"] else "video/mp4")
            sources.append({
                "id": md5_hex(re.sub(r" · 线路 \d+", "", line["name"]) + "|" + self._origin(url)),
                "name": line["name"],
                "url": url,
                "mime": mime,
                "headers": {"User-Agent": UA},
                "description": line.get("description", ""),
            })
        if not sources:
            raise SourceError("UNSUPPORTED", "此内容仅返回加密清单，暂未提供标准播放线路")
        return {"sources": sources}

    @staticmethod
    def _origin(url: str) -> str:
        p = urllib.parse.urlsplit(url)
        return f"{p.scheme}://{p.netloc}"


# --------------------------------------------------------------------------
# 命令行
# --------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    import argparse

    p = argparse.ArgumentParser(description="ONE一个 Python 源")
    p.add_argument("--session", default="", help="会话缓存文件（默认 ~/.one_source_session.json）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("cats", help="列出栏目")
    pl = sub.add_parser("list", help="列表")
    pl.add_argument("--cat", default="newest")
    pl.add_argument("--page", type=int, default=1)
    ps = sub.add_parser("search", help="搜索")
    ps.add_argument("keyword")
    ps.add_argument("--page", type=int, default=1)
    pd = sub.add_parser("detail", help="详情")
    pd.add_argument("id")
    pp = sub.add_parser("play", help="播放地址")
    pp.add_argument("content_id")
    pp.add_argument("episode", nargs="?", default=None)

    a = p.parse_args(argv)
    cli = One(session_file=a.session)
    try:
        if a.cmd == "cats":
            print(json.dumps(cli.categories(), ensure_ascii=False, indent=2))
        elif a.cmd == "list":
            print(json.dumps(cli.list(page=a.page, category=a.cat), ensure_ascii=False, indent=2))
        elif a.cmd == "search":
            print(json.dumps(cli.search(a.keyword, page=a.page), ensure_ascii=False, indent=2))
        elif a.cmd == "detail":
            print(json.dumps(cli.detail(a.id), ensure_ascii=False, indent=2))
        elif a.cmd == "play":
            print(json.dumps(cli.play(a.content_id, a.episode), ensure_ascii=False, indent=2))
    except SourceError as e:
        print(json.dumps({"error": e.code, "message": e.message}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
