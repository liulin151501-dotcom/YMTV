# -*- coding: utf-8 -*-
import os, base64, re
from base.spider import Spider

class Spider(Spider):
    def __init__(self):
        super().__init__()
        self.inited = False
        self.categories = []      # 分类列表
        self.file_index = {}       # tid -> 文件路径
        self.inited = False

    def getName(self):
        return "M3U文件阅读器"

    def init(self, extend):
        if self.inited:
            return
        
        # 固定根目录
        root_dir = "/storage/emulated/0/VodPlus/wwwroot/文件类[文]"
        if not os.path.isdir(root_dir):
            self.inited = True
            return

        categories = []
        file_index = {}

        # 递归遍历 root_dir 下所有 .m3u 文件
        for root, dirs, files in os.walk(root_dir):
            for file in files:
                if file.lower().endswith('.m3u'):
                    full_path = os.path.join(root, file)
                    # 生成分类名称：相对于 root_dir 的路径（去掉 .m3u 后缀）
                    rel_path = os.path.relpath(full_path, root_dir)
                    cat_name = rel_path[:-4] if rel_path.endswith('.m3u') else rel_path
                    # 生成唯一 tid
                    tid = base64.b64encode(f"M3U|{full_path}".encode()).decode()
                    categories.append({
                        "type_id": tid,
                        "type_name": cat_name
                    })
                    file_index[tid] = full_path

        self.categories = categories
        self.file_index = file_index
        self.inited = True

    def homeContent(self, filter):
        return {"class": self.categories}

    def categoryContent(self, tid, pg, filter, ext):
        if str(pg) != "1":  # 只有第一页有数据
            return {"page": 1, "pagecount": 1, "list": []}
        
        file_path = self.file_index.get(tid)
        if not file_path or not os.path.isfile(file_path):
            return {"page": 1, "pagecount": 0, "list": []}
        
        # 获取文件信息
        try:
            file_name = os.path.basename(file_path).rsplit('.', 1)[0]
            file_size = os.path.getsize(file_path)
            if file_size < 1024:
                size_str = f"{file_size}B"
            elif file_size < 1024 * 1024:
                size_str = f"{file_size//1024}KB"
            else:
                size_str = f"{file_size/(1024*1024):.1f}MB"
        except:
            file_name = "未知"
            size_str = "未知大小"
        
        # 探测文件编码
        enc = 'utf-8'
        try:
            with open(file_path, 'rb') as f:
                head = f.read(2048)
                for e in ['utf-8', 'gb18030', 'gbk', 'big5']:
                    try:
                        head.decode(e)
                        enc = e
                        break
                    except:
                        continue
        except:
            enc = 'utf-8'
        
        # 解析M3U文件获取频道列表
        play_urls = []
        temp_name = ""
        channel_count = 0
        
        try:
            with open(file_path, 'rb') as f:
                for line in f:
                    try:
                        line_str = line.decode(enc, 'ignore').strip()
                    except:
                        continue
                    
                    if not line_str:
                        continue
                    
                    # 处理EXTINF行，提取频道名称
                    if line_str.upper().startswith("#EXTINF"):
                        parts = line_str.split(',', 1)
                        if len(parts) > 1:
                            temp_name = parts[1].strip()
                    
                    # 处理URL行（不以#开头且包含://）
                    elif "://" in line_str and not line_str.startswith("#"):
                        channel_count += 1
                        # 使用临时名称，如果没有则使用默认名称
                        name = temp_name if temp_name else f"频道{channel_count}"
                        
                        # Base64编码URL
                        b64_url = base64.b64encode(line_str.encode('utf-8')).decode()
                        play_urls.append(f"{name}${b64_url}")
                        
                        # 重置临时名称
                        temp_name = ""
        except Exception as e:
            print(f"解析M3U文件出错: {e}")
        
        # 构建视频项（每个频道作为一个视频项）
        items = []
        for i, (name, b64_url) in enumerate([(u.split('$')[0], u.split('$')[1]) for u in play_urls], 1):
            items.append({
                "vod_id": b64_url,
                "vod_name": name,
                "vod_pic": "https://img.icons8.com/color/200/m3u.png",
                "vod_remarks": f"{file_name} - 频道{i}"
            })
        
        return {
            "page": 1,
            "pagecount": 1,
            "limit": 1000,  # 设置大一些，显示所有频道
            "total": len(items),
            "list": items
        }

    def detailContent(self, array):
        if not array:
            return {"list": []}
        
        b64_url = str(array[0])
        
        try:
            # 解码获取真实URL
            url = base64.b64decode(b64_url).decode()
            
            # 构建详情
            item = {
                "vod_id": b64_url,
                "vod_name": "播放",
                "vod_pic": "https://img.icons8.com/color/200/m3u.png",
                "vod_play_from": "M3U播放",
                "vod_play_url": f"播放${b64_url}",
                "vod_content": f"播放地址: {url}"
            }
            return {"list": [item]}
        except:
            return {"list": []}

    def searchContent(self, key, quick, pg="1"):
        return {"list": []}

    def playerContent(self, flag, id, vipFlags):
        try:
            # 解码获取真实URL
            url = base64.b64decode(id).decode()
        except:
            url = id
        
        return {
            "url": url,
            "parse": 0,
            "header": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
        }

    def destroy(self):
        return "destroy"