# -*- coding: utf-8 -*-
# 91PORN精选 https://d3fezcv6p598qt.cloudfront.net/ (2026-10-10)
# 主站 91jxporn.com，CloudFront 镜像
# 分类：/video/more/{slug}?pageNum={n}&pageSize=40
# 详情：/video/detail/{slug}，data-url 属性为相对路径 v3/sp/...m3u8
# 播放：/{domain}/h5/m3u8/ + data-url（normalizeVideoUrl 规则），带 ticket 防盗链
# m3u8 为 AES-128 HLS 加密，播放器自动处理

import re
import time
import urllib.parse
import urllib.request

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass


def _unescape(s):
    # 不依赖 html 模块（Jython 顶层 import html 可能失败）
    return (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&#39;", "'"))


class Spider(BaseSpider):
    def init(self, extend=""):
        self.site_url = "https://d3fezcv6p598qt.cloudfront.net"
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        try:
            if extend:
                import json
                ex = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(ex, dict) and ex.get("host"):
                    self.site_url = ex["host"].rstrip("/")
        except Exception:
            pass

    def getName(self):
        return "91PORN精选"

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return u.endswith(".m3u8") or ".m3u8?" in u or u.endswith(".mp4")

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    def _fetch(self, url, timeout=10):
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers=self.headers)
                return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
            except Exception:
                time.sleep(0.5)
        return ""

    def _cards(self, html):
        result = []
        try:
            base = self.getProxyUrl()
            sep = "&" if "?" in base else "?"
        except Exception:
            base, sep = "", ""
        for m in re.finditer(r'<a class="video-card" href="(/video/detail/[^"]+)"[^>]*>', html):
            href = m.group(1)
            block = html[m.start():m.start() + 2500]
            title = re.search(r'class="media-card__title"[^>]*>([^<]+)<', block)
            if not title:
                title = re.search(r'alt="([^"]+)"', block)
            pic = re.search(r'data-src="([^"]+)"', block)
            if not pic:
                pic = re.search(r'<img[^>]*src="([^"]+)"', block)
            pic_url = pic.group(1) if pic else ""
            # 封面加密，走 localProxy 解密
            if pic_url.startswith("http") and base:
                import urllib.parse as _up
                pic_url = base + sep + "url=" + _up.quote(pic_url, safe="")
            result.append({
                "vod_id": href,
                "vod_name": _unescape(title.group(1).strip()) if title else "",
                "vod_pic": pic_url,
                "vod_remarks": "",
            })
        return result

    def homeContent(self, filter):
        return {"class": [
            {"type_id": "zuijingengxin", "type_name": "最近更新"},
            {"type_id": "hanpaizhiying", "type_name": "国产厂牌"},
            {"type_id": "shipaitanhua", "type_name": "实拍探花"},
            {"type_id": "baocangwanghuang", "type_name": "宝藏网黄"},
            {"type_id": "zhenshisuren", "type_name": "真实素人"},
            {"type_id": "ribenav", "type_name": "日本AV"},
            {"type_id": "hanliuqianxian", "type_name": "韩流前线"},
            {"type_id": "gangtaifengqing", "type_name": "港台风情"},
            {"type_id": "oumeidapian", "type_name": "欧美大片"},
            {"type_id": "jinfayouwu", "type_name": "金发尤物"},
            {"type_id": "simidingyue", "type_name": "私密订阅"},
            {"type_id": "zhiyezhifu", "type_name": "职业制服"},
            {"type_id": "jipinshencai", "type_name": "极品身材"},
            {"type_id": "jinjilunli", "type_name": "禁忌伦理"},
            {"type_id": "jichulianzhao", "type_name": "基础连招"},
            {"type_id": "duorenhunzhan", "type_name": "多人混战"},
            {"type_id": "xingpileida", "type_name": "性癖雷达"},
            {"type_id": "zhongkoudiaojiao", "type_name": "重口调教"},
            {"type_id": "shijingtouhuan", "type_name": "实景偷欢"},
        ], "filters": {}}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        url = "%s/video/more/%s?pageNum=%d&pageSize=40" % (self.site_url, tid, pg)
        html = self._fetch(url)
        result = self._cards(html)
        pgcount = pg + 1 if len(result) >= 40 else pg
        return {"list": result, "page": pg, "pagecount": pgcount, "limit": 40, "total": 0}

    def detailContent(self, ids):
        href = ids[0]
        url = href if href.startswith("http") else self.site_url + href
        html = self._fetch(url)
        title = re.search(r'data-video-title="([^"]+)"', html)
        cover = re.search(r'data-cover="([^"]+)"', html)
        data_url = re.search(r'data-url="([^"]+)"', html)
        vid = re.search(r'data-video-id="(\d+)"', html)
        play_url = ""
        if data_url:
            # normalizeVideoUrl 规则：相对路径拼 /h5/m3u8/ 前缀
            rel = _unescape(data_url.group(1)).replace("&amp;", "&")
            if rel.startswith("http"):
                play_url = rel
            else:
                play_url = self.site_url + "/h5/m3u8/" + rel.lstrip("/")
        pic = cover.group(1) if cover else ""
        try:
            base = self.getProxyUrl()
            if pic.startswith("http") and base:
                import urllib.parse as _up
                sep = "&" if "?" in base else "?"
                pic = base + sep + "url=" + _up.quote(pic, safe="")
        except Exception:
            pass
        return {"list": [{
            "vod_id": href,
            "vod_name": _unescape(title.group(1)) if title else "",
            "vod_pic": pic,
            "vod_play_from": "在线播放",
            "vod_play_url": "正片$" + play_url if play_url else "",
        }]}

    def playerContent(self, flag, id, vipFlags):
        url = id.strip()
        header = {"User-Agent": self.headers["User-Agent"], "Referer": self.site_url + "/"}
        if url.startswith("http") and self.isVideoFormat(url):
            return {"parse": 0, "url": url, "header": header}
        return {"parse": 0, "url": url, "header": header}

    def searchContent(self, key, quick, pg="1"):
        # 站内搜索为 JS 渲染，暂用分类页兜底返回空
        return {"list": [], "page": 1, "pagecount": 1, "limit": 40, "total": 0}

    def localProxy(self, params):
        # 封面解密：前100字节 XOR '2019ysapp7527'（见 imgDecypt.js）
        # 部分封面未加密，需先判断
        try:
            if not isinstance(params, dict):
                params = {}
            url = (params.get("url") or "").strip()
            if url.startswith("http://127.0.0.1"):
                return [400, "text/plain; charset=utf-8", b"bad url"]
            if url.startswith("http"):
                req = urllib.request.Request(url, headers=self.headers)
                raw = urllib.request.urlopen(req, timeout=15).read()
                data = raw
                # 已是图片格式则不解密，否则 XOR 前100字节
                if not (raw[:2] == b"\xff\xd8" or raw[:4] == b"\x89PNG" or raw[:4] == b"RIFF"):
                    key = b"2019ysapp7527"
                    buf = bytearray(raw)
                    for i in range(min(100, len(buf))):
                        buf[i] ^= key[i % len(key)]
                    # 解密后校验， valid 才用
                    if buf[:2] == b"\xff\xd8" or buf[:4] == b"\x89PNG" or buf[:4] == b"RIFF":
                        data = bytes(buf)
                if data[:2] == b"\xff\xd8":
                    mime = "image/jpeg"
                elif data[:4] == b"\x89PNG":
                    mime = "image/png"
                elif data[:4] == b"RIFF":
                    mime = "image/webp"
                else:
                    mime = "image/jpeg"
                return [200, mime, data if isinstance(data, bytes) else bytes(data)]
        except Exception:
            pass
        return [200, "text/plain; charset=utf-8", b""]


if __name__ == "__main__":
    sp = Spider()
    sp.init()
    hc = sp.homeContent(None)
    print("分类: %d (PASS)" % len(hc["class"]))
    c = sp.categoryContent("ribenav", 1, None, None)
    assert len(c["list"]) > 0, "列表空"
    print("列表: %d条 首条=%s (PASS)" % (len(c["list"]), c["list"][0]["vod_name"][:25]))
    d = sp.detailContent([c["list"][0]["vod_id"]])
    assert d["list"] and d["list"][0]["vod_play_url"], "详情无播放"
    print("详情: %s (PASS)" % d["list"][0]["vod_name"][:25])
    ep = d["list"][0]["vod_play_url"].split("$", 1)[1]
    assert "/h5/m3u8/" in ep and ".m3u8" in ep, "播放地址格式不对"
    print("播放: %s (PASS)" % ep[:90])
    # 验证 m3u8 可访问
    req = urllib.request.Request(ep, headers={"User-Agent": "Mozilla/5.0", "Referer": sp.site_url + "/"})
    r = urllib.request.urlopen(req, timeout=15)
    assert r.getcode() == 200 and b"#EXTM3U" in r.read(100), "m3u8 无效"
    print("m3u8有效 (PASS)")
    print("ALL PASS")
