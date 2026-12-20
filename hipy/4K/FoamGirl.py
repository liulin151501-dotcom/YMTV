# -*- coding: utf-8 -*-
import sys
import re
import math
import gzip
import io
import urllib.request
import urllib.parse

sys.path.append('..')
from base.spider import Spider


class Spider(Spider):
    """FoamGirl 图集源 - 皮卡丘标准格式

    站点结构（WordPress + CX-UDY 主题）：
      1. 列表：/、/chinese、/korea、/japan、/thailand、/cosplay
         卡片 <li class="i_list"> -> <a class="meta-title" href=".../1839934.html">
         封面 <img data-original="https://cdn.foamgirl.net/.../xxx.webp!320x440">
         翻页 /page/2
      2. 详情：/1839934.html
         标题 <h1>标题<span class="post_title_topimg">(75P)</span></h1>
         图片 <div id="image_div"> <a class="imageclick-imgbox" href="原图">
         多页文章：/1839934.html/2、/3 ...（每页 15 张，第 6 页 404）
      3. 搜索：/?s=关键词，翻页 /page/2/?s=关键词
    """

    BASE = "https://foamgirl.net"
    NAME = "FoamGirl"
    PER_PAGE = 15      # 文章每页图片数
    MAX_IMG_PAGES = 15  # 多页文章翻页上限

    # 已验证可用的固定分类
    FIXED_CLASS = [
        ("list:/", "最新更新"),
        ("list:/chinese", "Chinese 国产"),
        ("list:/korea", "Korea 韩国"),
        ("list:/japan", "Japan 日本"),
        ("list:/thailand", "Thailand 泰国"),
        ("list:/cosplay", "Cosplay 角色"),
    ]

    def getName(self):
        return self.NAME

    def init(self, extend=""):
        self.extend = extend

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # ==================== 请求 ====================

    def getHeader(self):
        return {
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.0.0 Mobile Safari/537.36",
            "Referer": self.BASE + "/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        }

    def fetch(self, url, method='GET', data=None, headers=None):
        try:
            if not url:
                return None
            h = dict(headers) if headers else self.getHeader()

            parsed = urllib.parse.urlparse(url)
            encoded_path = urllib.parse.quote(parsed.path, safe='/')
            url = urllib.parse.urlunparse((
                parsed.scheme, parsed.netloc, encoded_path,
                parsed.params, parsed.query, parsed.fragment
            ))

            req = urllib.request.Request(url, method=method.upper())
            for k, v in h.items():
                req.add_header(k, v)

            if method.upper() == 'POST' and data:
                if isinstance(data, dict):
                    data = urllib.parse.urlencode(data).encode('utf-8')
                req.data = data

            with urllib.request.urlopen(req, timeout=25) as resp:
                content = resp.read()
                encoding = (resp.info().get('Content-Encoding') or '').lower()
                if 'gzip' in encoding:
                    try:
                        content = gzip.decompress(content)
                    except Exception:
                        try:
                            with gzip.GzipFile(fileobj=io.BytesIO(content)) as f:
                                content = f.read()
                        except Exception:
                            pass
                return content.decode('utf-8', errors='ignore')
        except Exception as e:
            print("[ERROR] 请求失败: %s -> %s" % (url, e))
            return None

    # ==================== 分类 ====================

    def homeContent(self, filter):
        cats = [{"type_id": t, "type_name": n} for t, n in self.FIXED_CLASS]
        return {"class": cats}

    def homeVideoContent(self):
        return self.categoryContent("list:/", "1", False, None)

    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = str(pg or "1")
            empty = {"list": [], "page": pg, "pagecount": 9999, "limit": 20, "total": 999999}

            mode, path = self.splitTid(tid)
            url = self.buildUrl(path, pg)

            html = self.fetch(url)
            if not html:
                return empty

            vlist = []
            if mode == "index":
                # 分类索引页（预留：站点分类直接从菜单固定）
                for it in self.parseCards(html):
                    vlist.append(it)
            else:
                vlist = self.parsePosts(html)

            print("[DEBUG] categoryContent %s p%s -> %d 条" % (tid, pg, len(vlist)))
            return {
                "list": vlist,
                "page": pg,
                "pagecount": 9999,
                "limit": len(vlist) if vlist else 20,
                "total": 999999,
            }
        except Exception as e:
            print("[ERROR] categoryContent error: %s" % e)
            import traceback
            traceback.print_exc()
            return {"list": []}

    def searchContent(self, key, quick, pg="1"):
        try:
            pg = str(pg or "1")
            kw = urllib.parse.quote(key)
            if int(pg) > 1:
                url = "%s/page/%s/?s=%s" % (self.BASE, pg, kw)
            else:
                url = "%s/?s=%s" % (self.BASE, kw)

            html = self.fetch(url)
            if not html:
                return {"list": []}

            vlist = self.parsePosts(html)
            print("[DEBUG] search '%s' p%s -> %d 条" % (key, pg, len(vlist)))
            return {
                "list": vlist,
                "page": pg,
                "pagecount": 9999,
                "limit": len(vlist) if vlist else 20,
                "total": 999999,
            }
        except Exception as e:
            print("[ERROR] searchContent error: %s" % e)
            return {"list": []}

    # ==================== 详情 ====================

    def detailContent(self, ids):
        try:
            vid = ids[0] if isinstance(ids, (list, tuple)) else ids
            url = self.normalize(str(vid).strip())
            if not url:
                return {"list": []}

            html = self.fetch(url)
            if not html:
                return {"list": []}

            title, total = self.parseTitle(html)
            if not title:
                title = self.slugToName(url)

            imgs = self.parseImages(html)
            page_urls = self.parsePageUrls(html)
            pages = self.guessPages(html, total, page_urls)
            pics = imgs[0] if imgs else self.pickThumb(html)

            cat = ""
            m = re.search(r'<a[^>]+rel="category tag"[^>]*>([^<]*)</a>', html)
            if m:
                cat = self.cleanHtml(m.group(1))

            pub = ""
            m = re.search(r'image-info-time[^>]*>.*?</i>([^<]*)</span>', html, re.S)
            if m:
                pub = self.cleanHtml(m.group(1))

            author = ""
            m = re.search(r'image-info-author[^>]*>.*?</i>([^<]*)</span>', html, re.S)
            if m:
                author = self.cleanHtml(m.group(1))

            desc = "分类：%s\n发布时间：%s\n总图片：%s\n分页：共 %d 页（首页 %d 张，多页文章）\n地址：%s" % (
                cat or "未标注", pub or "-",
                ("%dP" % total) if total else ("已知 %d 张" % len(imgs)),
                pages, len(imgs), url)

            chapter = "全部图片 %s$%s" % (("%dP" % total) if total else "%d+" % len(imgs), url)

            return {
                "list": [{
                    "vod_id": url,
                    "vod_name": title,
                    "vod_pic": pics,
                    "type_name": cat or "FoamGirl",
                    "vod_actor": author,
                    "vod_remarks": ("%dP" % total) if total else "",
                    "vod_content": desc,
                    "vod_play_from": "FoamGirl",
                    "vod_play_url": chapter,
                }]
            }
        except Exception as e:
            print("[ERROR] detailContent error: %s" % e)
            import traceback
            traceback.print_exc()
            return {"list": []}

    # ==================== 播放（抓多页，返回全部原图） ====================

    def playerContent(self, flag, id, vipFlags):
        try:
            url = self.normalize(str(id).strip())
            if not url:
                return {"parse": 1, "url": "", "header": self.getHeader()}

            html = self.fetch(url)
            if not html:
                return {"parse": 1, "url": url, "header": self.getHeader()}

            title, total = self.parseTitle(html)
            page_urls = self.parsePageUrls(html)
            pages = self.guessPages(html, total, page_urls)

            imgs = self.parseImages(html)

            # 多页文章：按分页条给出的真实地址逐页合并
            for n in range(2, pages + 1):
                sub_url = page_urls.get(n) or self.pageUrl(url, n)
                sub = self.fetch(sub_url)
                if not sub:
                    break
                more = self.parseImages(sub)
                if not more:
                    break
                before = len(imgs)
                imgs.extend(more)
                imgs = self.unique(imgs)
                if len(imgs) == before:
                    break

            if imgs:
                print("[DEBUG] playerContent 共 %d 张（%d 页）" % (len(imgs), pages))
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": "pics://" + "&&".join(imgs),
                    "header": "",
                }

            # 正文没图（可能是视频/外链页），回退为详情页
            return {"parse": 1, "url": url, "header": self.getHeader()}
        except Exception as e:
            print("[ERROR] playerContent error: %s" % e)
            return {"parse": 1, "url": id, "header": self.getHeader()}

    def localProxy(self, param):
        return None

    # ==================== 解析工具 ====================

    def splitTid(self, tid):
        tid = str(tid or "").strip()
        if tid.startswith("list:"):
            return "list", tid[5:]
        if tid.startswith("index:"):
            return "index", tid[6:]
        if tid.startswith("http"):
            p = urllib.parse.urlparse(tid)
            return "list", p.path or "/"
        return "list", (tid if tid.startswith("/") else "/" + tid)

    def buildUrl(self, path, pg="1"):
        path = path or "/"
        if not path.startswith("/"):
            path = "/" + path
        url = self.BASE + path
        try:
            if int(pg) > 1:
                url = url.rstrip("/") + "/page/" + str(pg)
        except Exception:
            pass
        return url

    def pageUrl(self, url, n):
        """多页文章第 n 页地址：站点用 {id}_{n}.html"""
        base = url.rstrip("/")
        if re.search(r"\d+\.html$", base):
            return re.sub(r"\.html$", "_%d.html" % n, base)
        return "%s/%d" % (base, n)

    def normalize(self, vid):
        """把各种 id 归一到文章地址"""
        vid = (vid or "").strip()
        if not vid:
            return ""
        if vid.startswith("list:"):
            return self.buildUrl(vid[5:], "1")
        if vid.startswith("index:"):
            return self.BASE + vid[6:]
        if vid.startswith("http"):
            return vid
        if vid.startswith("/"):
            return self.BASE + vid
        return self.BASE + "/" + vid

    def parsePosts(self, html):
        """列表页文章卡片"""
        vlist = []
        if not html:
            return vlist

        for block in re.findall(r'<li class=["\'][^"\']*\bi_list\b[^"\']*["\'][^>]*>(.*?)</li>', html, re.S | re.I):
            try:
                m = re.search(r'<a class=["\']meta-title["\'][^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', block, re.S)
                if not m:
                    m = re.search(r'<a[^>]+href=["\']([^"\']+\.html)["\'][^>]*>(.*?)</a>', block, re.S)
                if not m:
                    continue

                href = self.fixUrl(m.group(1))
                name = self.cleanHtml(m.group(2))
                if not name:
                    mm = re.search(r'alt=["\']([^"\']*)["\']', block)
                    name = self.cleanHtml(mm.group(1)) if mm else self.slugToName(href)

                pic = self.pickThumb(block)

                remarks = ""
                mm = re.search(r'<span class=["\']cx_like["\']>(.*?)</span>', block, re.S)
                if mm:
                    nums = re.findall(r'</i>\s*([\d,\.]+)', mm.group(1))
                    if len(nums) >= 2:
                        remarks = "%s 浏览" % nums[-1]
                    elif nums:
                        remarks = "%s 赞" % nums[0]

                vlist.append({
                    "vod_id": href,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                })
            except Exception:
                continue

        seen = set()
        out = []
        for it in vlist:
            if it["vod_id"] in seen:
                continue
            seen.add(it["vod_id"])
            out.append(it)
        return out

    def parseCards(self, html):
        """分类卡片（菜单式入口，备用）"""
        cards = []
        if not html:
            return cards
        for href, text in re.findall(r'<a[^>]+href=["\'](https://foamgirl\.net/[a-z\-]*)["\'][^>]*>([^<]{2,30})</a>', html):
            path = self.relPath(href)
            if path in ("/", "") or path.startswith("/page"):
                continue
            cards.append({
                "vod_id": "list:" + path,
                "vod_name": self.cleanHtml(text),
                "vod_pic": "",
                "vod_remarks": "",
            })
            if len(cards) >= 20:
                break
        return self.unique_cards(cards)

    def parseTitle(self, html):
        """标题 + (75P) 图片总数"""
        title = ""
        total = 0
        m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S)
        if m:
            raw = m.group(1)
            tm = re.search(r'\((\d+)P\)', raw)
            if tm:
                total = int(tm.group(1))
            raw = re.sub(r'<span class=["\']post_title_topimg["\']>.*?</span>', "", raw, flags=re.S)
            title = self.cleanHtml(raw)
        if not total:
            tm = re.search(r'\((\d+)P\)', html)
            if tm:
                total = int(tm.group(1))
        return title, total

    def parseImages(self, html):
        """正文图片：优先 a.imageclick-imgbox 的原图地址"""
        if not html:
            return []

        # 只在正文区内找，避开推荐位缩略图
        scope = html
        i = html.find('id="image_div"')
        if i > 0:
            j = html.find("page_imges", i)
            scope = html[i:j] if j > i else html[i:]

        imgs = re.findall(r'class=["\']imageclick-imgbox["\'][^>]*href=["\']([^"\']+)["\']', scope, re.I)
        if not imgs:
            imgs = re.findall(r'<img[^>]+src=["\'](https://cdn\.foamgirl\.net/[^"\']+)["\']', scope, re.I)

        out = []
        for u in imgs:
            u = u.strip()
            if not u.startswith("http"):
                continue
            low = u.lower()
            if "!" in u:                      # 带 !320x440 的是缩略图
                continue
            if any(x in low for x in ['logo', 'loading', '/cx_img/', '.svg', '.gif']):
                continue
            if not any(low.endswith(e) or (e + "?") in low for e in ['.jpg', '.jpeg', '.png', '.webp']):
                continue
            out.append(u)
        return self.unique(out)

    def parsePageUrls(self, html):
        """解析多页文章分页条：{页号: 真实地址}（形如 1839933_2.html）"""
        pages = {}
        try:
            m = re.search(r'class=["\'][^"\']*page_imges[^"\']*["\'](.*?)</div>', html, re.S)
            if not m:
                return pages
            block = m.group(1)

            for href, num in re.findall(r'href=["\']([^"\']+)["\'][^>]*>\s*(\d+)\s*<', block):
                if num.isdigit():
                    pages[int(num)] = self.fixUrl(href)

            # 末页链接文字不是数字，用 title="Last Page" 兜底
            lm = re.search(r'href=["\']([^"\']+)["\'][^>]*title=["\']Last Page["\']', block)
            if lm:
                href = self.fixUrl(lm.group(1))
                nm = re.search(r'_(\d+)\.html', href)
                if nm:
                    pages[int(nm.group(1))] = href
        except Exception:
            pass
        return pages

    def guessPages(self, html, total=0, page_urls=None):
        """总页数：分页条优先，其次按标注总数估算"""
        if page_urls:
            return max(1, min(max(page_urls), self.MAX_IMG_PAGES))

        m = re.search(r'class=["\'][^"\']*page_imges[^"\']*["\'](.*?)</div>', html, re.S)
        if m:
            nums = [int(x) for x in re.findall(r'_(\d+)\.html["\']', m.group(1)) if x.isdigit()]
            if nums:
                return max(1, min(max(nums), self.MAX_IMG_PAGES))

        if total:
            return max(1, min(int(math.ceil(float(total) / max(1, self.PER_PAGE))), self.MAX_IMG_PAGES))
        return 1

    def pickThumb(self, block):
        """封面：data-original 带 !320x440 的缩略图"""
        for pat in [r'data-original=["\']([^"\']+)["\']', r'src=["\']([^"\']+)["\']']:
            for u in re.findall(pat, block, re.I):
                low = u.lower()
                if not low.startswith("http"):
                    continue
                if 'loading' in low or 'logo' in low or '.svg' in low or 'cx_img' in low:
                    continue
                if any(low.endswith(e) or (e + '!') in low or ('!' in low and e in low)
                       for e in ['.jpg', '.jpeg', '.png', '.webp']):
                    return u
        return ""

    def unique(self, arr):
        seen = set()
        out = []
        for x in arr:
            if x in seen:
                continue
            seen.add(x)
            out.append(x)
        return out

    def unique_cards(self, cards):
        seen = set()
        out = []
        for c in cards:
            k = c.get("vod_id")
            if k in seen:
                continue
            seen.add(k)
            out.append(c)
        return out

    def slugToName(self, url):
        try:
            path = urllib.parse.urlparse(self.fixUrl(url)).path.strip("/")
            seg = path.split("/")[-1] if path else ""
            seg = re.sub(r"\.(?:html?|php)$", "", seg, flags=re.I)
            if re.match(r"^\d+$", seg):
                return "图集 " + seg
            seg = re.sub(r"[-_]?\d{5,}$", "", seg)
            return seg.replace("-", " ").replace("_", " ").strip().capitalize()
        except Exception:
            return ""

    def cleanHtml(self, text):
        if not text:
            return ""
        text = re.sub(r"<[^>]+>", "", text)
        for a, b in [("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"),
                     ("&quot;", '"'), ("&#39;", "'"), ("&#039;", "'")]:
            text = text.replace(a, b)
        return re.sub(r"\s+", " ", text).strip()

    def fixUrl(self, url):
        if not url:
            return ""
        url = url.strip()
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.BASE + url
        return self.BASE + "/" + url

    def relPath(self, url):
        try:
            p = urllib.parse.urlparse(url)
            return p.path or "/"
        except Exception:
            return url


# ==================== 本地测试 ====================
if __name__ == '__main__':
    spider = Spider()

    print("=== 分类 ===")
    home = spider.homeContent(filter=True)
    print("分类数:", len(home["class"]))
    for c in home["class"]:
        print("  ", c["type_id"], c["type_name"])

    print("\n=== 首页列表 ===")
    cat = spider.categoryContent("list:/", "1", False, None)
    print("条数:", len(cat["list"]))
    for it in cat["list"][:3]:
        print("  ", it["vod_name"][:45], "|", it["vod_remarks"], "| 封面:", bool(it["vod_pic"]))

    print("\n=== 分类翻页 /korea p2 ===")
    k2 = spider.categoryContent("list:/korea", "2", False, None)
    print("条数:", len(k2["list"]), "| 首条:", k2["list"][0]["vod_name"][:40] if k2["list"] else None)

    print("\n=== 搜索 cosplay p1 ===")
    sea = spider.searchContent("cosplay", False, "1")
    print("条数:", len(sea["list"]))
    print("\n=== 搜索 cosplay p2 ===")
    sea2 = spider.searchContent("cosplay", False, "2")
    print("条数:", len(sea2["list"]))

    print("\n=== 详情 ===")
    if cat["list"]:
        url = cat["list"][0]["vod_id"]
        det = spider.detailContent([url])["list"][0]
        print("标题:", det["vod_name"][:60])
        print("分类:", det["type_name"], "| 备注:", det["vod_remarks"], "| 封面:", det["vod_pic"][:80])
        print("简介:", det["vod_content"].replace("\n", " | ")[:150])

        print("\n=== 播放（多页合并）===")
        play = spider.playerContent("FoamGirl", url, [])
        cnt = play.get("url", "").count("&&") + 1 if play.get("parse") == 0 else 0
        print("parse:", play.get("parse"), "| 图片数:", cnt)
        if cnt:
            first = play["url"].split("&&")[0]
            last = play["url"].split("&&")[-1]
            print("  首图:", first)
            print("  末图:", last)
