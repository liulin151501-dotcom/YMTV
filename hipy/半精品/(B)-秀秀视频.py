# -*- coding: utf-8 -*-
# 秀秀视频 https://7.2190xiu.cc:8888/
# 整页包在 document.write(decodeURIComponent()) 里，需解码；gzip 压缩
# 卡片 div.vod-item，/view/{id}，封面 img[data-original] .dat（base64 WebP，走 localProxy）
# 分类 /category/{id}，翻页 /category/{id}/{页}/；搜索 /search/{词}；播放页直出带 sign m3u8

import re
import ssl
import html as html_lib
import urllib.request

try:
    from base.spider import Spider as BaseSpider
except Exception:
    try:
        from models.spider import Spider as BaseSpider
    except Exception:
        class BaseSpider:
            def getName(self): return ""
            def getProxyUrl(self): return ""


class Spider(BaseSpider):

    def getName(self):
        return "秀秀视频"

    def init(self, extend=""):
        self.site = "https://7.2190xiu.cc:8888"
        self.ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.cats = [
            {"type_id": "1", "type_name": "大陆"},
            {"type_id": "2", "type_name": "日韩"},
            {"type_id": "3", "type_name": "欧美"},
            {"type_id": "4", "type_name": "动漫"},
            {"type_id": "5", "type_name": "综艺"},
            {"type_id": "6", "type_name": "国产传媒"},
            {"type_id": "7", "type_name": "偷拍自拍"},
            {"type_id": "10", "type_name": "日韩无码"},
            {"type_id": "11", "type_name": "中文字幕"},
            {"type_id": "12", "type_name": "日韩杂类"},
            {"type_id": "19", "type_name": "欧美无码"},
            {"type_id": "20", "type_name": "黑白专区"},
            {"type_id": "23", "type_name": "少女动漫"},
            {"type_id": "30", "type_name": "网曝黑料"},
            {"type_id": "35", "type_name": "绿帽偷情"},
            {"type_id": "36", "type_name": "JK萝莉"},
            {"type_id": "37", "type_name": "强奸迷奸"},
            {"type_id": "38", "type_name": "网红主播"},
            {"type_id": "39", "type_name": "吃瓜黑料"},
        ]

    # ---------- 基础 ----------
    def _get(self, url, referer=None, timeout=15):
        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua,
            "Referer": referer or self.site + "/",
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "zh-CN,zh;q=0.9",
        })
        with urllib.request.urlopen(req, timeout=timeout, context=self.ctx) as r:
            data = r.read()
        # gzip 解压
        if data[:2] == b"\x1f\x8b":
            import gzip
            data = gzip.decompress(data)
        html = data.decode("utf-8", errors="replace")
        # 解 document.write(decodeURIComponent("..."))
        m = re.search(r'document\.write\(decodeURIComponent\("(.+?)"\)\)', html, re.S)
        if m:
            from urllib.parse import unquote
            html = unquote(m.group(1))
        return html

    def _cards(self, html):
        out, seen = [], set()
        for m in re.finditer(r'<div class="vod-item"[^>]*>', html):
            seg = html[m.start():m.start() + 2500]
            hm = re.search(r'href="(/view/[a-f0-9]+)"', seg)
            if not hm:
                continue
            href = hm.group(1)
            if href in seen:
                continue
            seen.add(href)
            title_m = re.search(r'class="vod-title"[^>]*>(.*?)</a>', seg, re.S)
            title = ""
            if title_m:
                title = html_lib.unescape(re.sub(r'<[^>]+>', '', title_m.group(1))).strip()
            img_m = re.search(r'data-original="([^"]+)"', seg)
            pic = img_m.group(1) if img_m else ""
            if pic.startswith("//"):
                pic = "https:" + pic
            # .dat 是 base64 编码的 WebP，走 localProxy 解码
            if pic.endswith(".dat"):
                pic = self._pic_proxy(pic)
            dur_m = re.search(r'secondsToHMS\((\d+)\)', seg)
            remarks = ""
            if dur_m:
                s = int(dur_m.group(1))
                remarks = "%d:%02d:%02d" % (s // 3600, (s % 3600) // 60, s % 60) if s >= 3600 else "%d:%02d" % (s // 60, s % 60)
            if title:
                out.append({"vod_id": href, "vod_name": title, "vod_pic": pic, "vod_remarks": remarks})
        return out

    def _pic_proxy(self, url):
        """封面走 localProxy（.dat 是 base64 编码图）"""
        from urllib.parse import urlencode
        try:
            base = str(self.getProxyUrl())
            if base:
                sep = "&" if "?" in base else "?"
                return base + sep + urlencode({"type": "pic", "url": url})
        except Exception:
            pass
        return "http://127.0.0.1:9978/proxy?" + urlencode({"type": "pic", "url": url})

    # ---------- 接口 ----------
    def homeContent(self, filter):
        return {"class": self.cats, "filters": {}, "list": []}

    def homeVideoContent(self):
        try:
            return {"list": self._cards(self._get(self.site + "/"))}
        except Exception:
            return {"list": []}

    def categoryContent(self, cid, page, filter, ext):
        page = int(page or 1)
        url = "%s/category/%s/%d/" % (self.site, cid, page) if page > 1 else "%s/category/%s" % (self.site, cid)
        try:
            return {"list": self._cards(self._get(url)), "page": page,
                    "pagecount": 9999, "limit": 24, "total": 999999}
        except Exception:
            return {"list": []}

    def searchContent(self, key, quick, page="1"):
        from urllib.parse import quote
        page = int(page or 1)
        url = "%s/search/%s" % (self.site, quote(key))
        try:
            return {"list": self._cards(self._get(url)), "page": page,
                    "pagecount": 9999, "limit": 24, "total": 999999}
        except Exception:
            return {"list": []}

    def detailContent(self, ids):
        vid = ids[0]
        url = self.site + vid
        try:
            html = self._get(url, referer=self.site + "/")
        except Exception:
            html = ""
        title_m = re.search(r'class="vod-title"[^>]*>(.*?)</', html, re.S)
        title = html_lib.unescape(re.sub(r'<[^>]+>', '', title_m.group(1))).strip() if title_m else vid
        img_m = re.search(r'data-original="([^"]+)"', html)
        pic = img_m.group(1) if img_m else ""
        if pic.startswith("//"):
            pic = "https:" + pic
        if pic.endswith(".dat"):
            pic = self._pic_proxy(pic)
        v = {"vod_id": vid, "vod_name": title, "vod_pic": pic,
             "vod_play_from": "在线播放", "vod_play_url": "播放$" + vid}
        return {"list": [v]}

    def playerContent(self, flag, id, vipFlags):
        vid = id.split("$")[-1]
        url = self.site + vid
        play_url, parse = "", 1
        try:
            html = self._get(url, referer=self.site + "/")
            m3u8s = set(re.findall(r'https?://[^\s"\']+\.m3u8[^\s"\']*', html))
            # 优先带 sign 的
            best = ""
            for u in m3u8s:
                if "sign=" in u:
                    best = u
                    break
            if not best and m3u8s:
                best = sorted(m3u8s)[0]
            if best:
                play_url, parse = best, 0
        except Exception:
            pass
        return {"parse": parse, "url": play_url, "playUrl": play_url,
                "header": {"User-Agent": self.ua}}

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return any(k in u for k in (".m3u8", ".mp4", "mpegurl"))

    def localProxy(self, param):
        # 4 元组顺序：[code, mime, body, headers]，body 必须是原始字节
        try:
            import base64
            from urllib.parse import unquote
            if not isinstance(param, dict):
                param = {}
            url = unquote(param.get("url", "") or param.get("p", ""))
            if not url:
                return [404, "text/plain", b"no url", {}]
            req = urllib.request.Request(url, headers={"User-Agent": self.ua})
            with urllib.request.urlopen(req, timeout=15, context=self.ctx) as r:
                data = r.read()
            try:
                img = base64.b64decode("".join(data.decode().split()))
            except Exception:
                img = data
            return [200, "image/webp", img, {}]
        except Exception as e:
            return [404, "text/plain", str(e).encode()[:100], {}]

    def destroy(self):
        pass
