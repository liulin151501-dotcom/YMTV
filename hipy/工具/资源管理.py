# 2026-11-02：本地文件统一读法 —— db/json（视频条目）、磁力/电驴（链接）、txt 与 m3u 本地直播（频道）
# 点开都是网格：50 条一页，点某一条才解析它的地址播放；直播源里有分组时先出分类，进分类再看频道。
# 文件里混着的分类对象/空壳会被摊平或丢掉，不留点不动的格子。
# 资源管理.py - 智能多策略封面提取版（含在线直播、在线电台、短视频、画廊功能、删除模式、网页浏览器、PDF/EPUB漫画阅读、游戏大厅、磁力链接解析）
# 修复：XLS/XLSX磁力链接解析（支持 .xls 和 .xlsx）
# 修复：TXT电驴链接解析 - 增强正则匹配
# 修复：选择模式下字母/数字筛选后光标选中文件错位问题 - 最终修复版
# 修改：所有文件/文件夹项改为网格排列（grid），与管理.py保持一致
# 新增：磁力链接设置（可调整每次读取数量）- 持久化存储
# 新增：磁力链接读取模式（顺序/随机切换）- 随机模式从全部链接中随机抽取
# 修复：动作/工具/书签使用随机图片
# 新增：播放列表每首歌携带封面信息（?cover=参数）
# 修复：切歌时封面不更新问题 - 添加 artwork 字段支持

import sys
import re
import json
import os
import base64
import hashlib
import time
import urllib.parse
import sqlite3
import glob
import zlib
import xml.etree.ElementTree as ET
import random
import struct
import threading
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from base.spider import Spider
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ==================== PDF/EPUB漫画支持 ====================
try:
    from java import jclass
    HAS_JAVA = True
except ImportError:
    HAS_JAVA = False
    print("⚠️ Java类不可用，PDF/EPUB功能将受限")

# ==================== 电视直播封面图片 ====================
TV_COVER = "https://t7.baidu.com/it/u=2649979413,3280207332&fm=193"

# ==================== 缓存路径配置 ====================
COVER_CACHE_DIR = '/storage/emulated/0/tmp/covers/'
LYRICS_CACHE_DIR = '/storage/emulated/0/tmp/lyrics/'
RADIO_COVER_CACHE_DIR = '/storage/emulated/0/tmp/radio_covers/'
COMIC_CACHE_DIR = '/storage/emulated/0/tmp/comic_covers/'
COMIC_PREVIEW_DIR = '/storage/emulated/0/tmp/comic_previews/'
RADIO_SCAN_RECORD_FILE = '/storage/emulated/0/tmp/radio_scan_record.json'
COVER_SCAN_RECORD_FILE = '/storage/emulated/0/tmp/cover_scan_record.json'

LIVE_PROGRAM_CACHE_DURATION = 300
DB_COMPAT_MODE = True
MAX_DB_RESULTS = 50000

# 磁力链接解析配置
MAX_MAGNET_FILE_SIZE = 50 * 1024 * 1024
MAX_MAGNET_LINES = 50000
MAX_XLSX_READ_SIZE = 30 * 1024 * 1024
MAX_PLAY_URLS = 300

# ==================== 磁力配置持久化 ====================
MAGNET_CONFIG_FILE = '/storage/emulated/0/tmp/magnet_config.json'
MAGNET_READ_MODE_ORDER = 'order'
MAGNET_READ_MODE_RANDOM = 'random'
DEFAULT_MAGNET_READ_MODE = MAGNET_READ_MODE_ORDER


class MagnetConfigManager:
    """磁力链接配置管理器 - 持久化存储"""
    
    @staticmethod
    def load_config():
        """加载磁力配置"""
        default_config = {
            'max_items': 700,
            'read_mode': DEFAULT_MAGNET_READ_MODE
        }
        try:
            if os.path.exists(MAGNET_CONFIG_FILE):
                with open(MAGNET_CONFIG_FILE, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                if 'max_items' not in config:
                    config['max_items'] = default_config['max_items']
                if 'read_mode' not in config:
                    config['read_mode'] = default_config['read_mode']
                return config
            return default_config
        except:
            return default_config
    
    @staticmethod
    def save_config(config):
        """保存磁力配置"""
        try:
            os.makedirs(os.path.dirname(MAGNET_CONFIG_FILE), exist_ok=True)
            with open(MAGNET_CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            return True
        except:
            return False
    
    @staticmethod
    def set_max_items(count):
        """设置最大读取数量"""
        config = MagnetConfigManager.load_config()
        config['max_items'] = count
        return MagnetConfigManager.save_config(config)
    
    @staticmethod
    def get_max_items():
        """获取最大读取数量"""
        config = MagnetConfigManager.load_config()
        return config.get('max_items', 700)
    
    @staticmethod
    def set_read_mode(mode):
        """设置读取模式"""
        config = MagnetConfigManager.load_config()
        config['read_mode'] = mode
        return MagnetConfigManager.save_config(config)
    
    @staticmethod
    def get_read_mode():
        """获取读取模式"""
        config = MagnetConfigManager.load_config()
        return config.get('read_mode', DEFAULT_MAGNET_READ_MODE)
    
    @staticmethod
    def get_read_mode_display():
        """获取读取模式的显示名称"""
        mode = MagnetConfigManager.get_read_mode()
        if mode == MAGNET_READ_MODE_RANDOM:
            return "🎲 随机"
        else:
            return "📋 顺序"


# 初始化磁力配置
MAX_MAGNET_ITEMS = MagnetConfigManager.get_max_items()
MAGNET_READ_MODE = MagnetConfigManager.get_read_mode()

print(f"✅ 当前磁力链接最大读取数量: {MAX_MAGNET_ITEMS}")
print(f"✅ 当前磁力链接读取模式: {MagnetConfigManager.get_read_mode_display()}")

ROOT_PATHS = [
    '/storage/emulated/0/',
    '/storage/emulated/0/Movies/',
    '/storage/emulated/0/Music/',
    '/storage/emulated/0/Download/KuwoMusic/music/',
    '/storage/emulated/0/Download/',
    '/storage/emulated/0/DCIM/Camera/',
    '/storage/emulated/0/Pictures/',
    '/storage/emulated/0/Books/',
    '/storage/emulated/0/VodPlus/wwwroot/lz/',
    '/storage/emulated/0/tmp/'
]

PATH_TO_CHINESE = {
    '/storage/emulated/0/': '根目录',
    '/storage/emulated/0/Movies/': '电影',
    '/storage/emulated/0/Music/': '音乐',
    '/storage/emulated/0/Download/KuwoMusic/music/': '酷我音乐',
    '/storage/emulated/0/Download/': '下载',
    '/storage/emulated/0/DCIM/Camera/': '相机',
    '/storage/emulated/0/Pictures/': '图片',
    '/storage/emulated/0/Books/': '小说',
    '/storage/emulated/0/VodPlus/wwwroot/lz/': '老张',
    '/storage/emulated/0/tmp/': '缓存文件夹'
}

print("✅ 本地资源管理加载成功")
print("✅ XLS/XLSX磁力解析已修复（支持 .xls 和 .xlsx）")
print("✅ TXT电驴链接解析已修复 - 增强正则匹配")
print("✅ 所有文件/文件夹项已改为网格排列")
print(f"✅ 当前磁力链接最大读取数量: {MAX_MAGNET_ITEMS}")
print(f"✅ 当前磁力链接读取模式: {MagnetConfigManager.get_read_mode_display()}")


# ==================== XLS/XLSX 磁力文件解析器（支持随机抽取） ====================

class XLSXMagnetParser:
    """XLSX磁力链接文件解析器 - 纯二进制版（支持随机抽取）"""
    
    @staticmethod
    def parse_magnet_from_xlsx(file_path):
        items = []
        try:
            import zipfile
            all_text = ""
            with zipfile.ZipFile(file_path, 'r') as zf:
                for name in zf.namelist():
                    if name.endswith('.xml'):
                        try:
                            content = zf.read(name).decode('utf-8', errors='ignore')
                            all_text += content
                        except:
                            pass
            if not all_text:
                with open(file_path, 'rb') as f:
                    all_text = f.read(MAX_XLSX_READ_SIZE).decode('utf-8', errors='ignore')
            
            magnet_pattern = re.compile(r'magnet:\?[^\s\'"<>《》]+', re.I)
            ed2k_pattern = re.compile(r'ed2k://[^\s\'"<>《》\|]+(?:\|[^\s\'"<>《》]+)*', re.I)
            
            all_magnets = list(dict.fromkeys(magnet_pattern.findall(all_text)))
            all_ed2ks = list(dict.fromkeys(ed2k_pattern.findall(all_text)))
            
            read_mode = MagnetConfigManager.get_read_mode()
            max_items = MagnetConfigManager.get_max_items()
            
            magnets = []
            ed2ks = []
            
            if read_mode == MAGNET_READ_MODE_RANDOM:
                # 随机模式：从全部磁力链接中随机抽取 max_items 条
                if len(all_magnets) >= max_items:
                    magnets = random.sample(all_magnets, max_items)
                else:
                    magnets = all_magnets[:]
                    random.shuffle(magnets)
                    remaining = max_items - len(magnets)
                    if len(all_ed2ks) >= remaining:
                        ed2ks = random.sample(all_ed2ks, remaining)
                    else:
                        ed2ks = all_ed2ks[:]
                        random.shuffle(ed2ks)
            else:
                # 顺序模式：取前 max_items 条
                magnets = all_magnets[:max_items]
                remaining = max_items - len(magnets)
                if remaining > 0:
                    ed2ks = all_ed2ks[:remaining]
            
            for magnet in magnets:
                name_match = re.search(r'dn=([^&]+)', magnet)
                if name_match:
                    name = urllib.parse.unquote(name_match.group(1))
                else:
                    name = f"磁力链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                items.append({'name': name, 'url': magnet})
                if len(items) >= max_items:
                    break
            
            remaining = max_items - len(items)
            for ed2k in ed2ks[:remaining]:
                name_match = re.search(r'/([^/|]+)(?:\||$)', ed2k)
                if name_match:
                    name = name_match.group(1)
                else:
                    name = f"电驴链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                items.append({'name': name, 'url': ed2k})
                if len(items) >= max_items:
                    break
            
            if items:
                mode_display = "随机抽取" if read_mode == MAGNET_READ_MODE_RANDOM else "顺序"
                print(f"✅ XLSX解析完成: {os.path.basename(file_path)}, 共 {len(items)} 条 (模式: {mode_display})")
        except Exception as e:
            print(f"❌ XLSX解析失败: {e}")
        return items
    
    @staticmethod
    def _parse_binary(file_path):
        items = []
        try:
            with open(file_path, 'rb') as f:
                content = f.read(MAX_XLSX_READ_SIZE)
            all_text = content.decode('utf-8', errors='ignore')
            if len(all_text) < 100:
                all_text = content.decode('latin-1', errors='ignore')
            
            magnet_pattern_simple = re.compile(r'magnet:\?[^\s\'"<>]+', re.I)
            ed2k_pattern_simple = re.compile(r'ed2k://[^\s\'"<>]+', re.I)
            
            all_magnets = list(dict.fromkeys(magnet_pattern_simple.findall(all_text)))
            all_ed2ks = list(dict.fromkeys(ed2k_pattern_simple.findall(all_text)))
            
            read_mode = MagnetConfigManager.get_read_mode()
            max_items = MagnetConfigManager.get_max_items()
            
            magnets = []
            ed2ks = []
            
            if read_mode == MAGNET_READ_MODE_RANDOM:
                if len(all_magnets) >= max_items:
                    magnets = random.sample(all_magnets, max_items)
                else:
                    magnets = all_magnets[:]
                    random.shuffle(magnets)
                    remaining = max_items - len(magnets)
                    if len(all_ed2ks) >= remaining:
                        ed2ks = random.sample(all_ed2ks, remaining)
                    else:
                        ed2ks = all_ed2ks[:]
                        random.shuffle(ed2ks)
            else:
                magnets = all_magnets[:max_items]
                remaining = max_items - len(magnets)
                if remaining > 0:
                    ed2ks = all_ed2ks[:remaining]
            
            for magnet in magnets:
                name_match = re.search(r'dn=([^&]+)', magnet)
                if name_match:
                    name = urllib.parse.unquote(name_match.group(1))
                else:
                    xt_match = re.search(r'xt=urn:btih:([^&]+)', magnet)
                    if xt_match:
                        name = f"磁力_{xt_match.group(1)[:16]}"
                    else:
                        name = f"磁力链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                name = re.sub(r'[<>:"/\\|?*]', '_', name)
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': magnet})
                if len(items) >= max_items:
                    break
            
            remaining = max_items - len(items)
            for ed2k in ed2ks[:remaining]:
                name = XLSXMagnetParser._extract_ed2k_name(ed2k)
                if not name or len(name) < 1:
                    name = f"电驴链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': ed2k})
                if len(items) >= max_items:
                    break
            
            if items:
                mode_display = "随机抽取" if read_mode == MAGNET_READ_MODE_RANDOM else "顺序"
                print(f"✅ 二进制解析完成: {os.path.basename(file_path)}, 共 {len(items)} 条 (模式: {mode_display})")
        except Exception as e:
            print(f"❌ 二进制解析失败: {e}")
        return items
    
    @staticmethod
    def _extract_ed2k_name(ed2k):
        name = None
        file_match = re.search(r'\|file\|([^|]+)\|', ed2k, re.I)
        if file_match:
            name = file_match.group(1)
        else:
            last_slash = ed2k.rfind('/')
            if last_slash != -1:
                temp = ed2k[last_slash + 1:]
                pipe_pos = temp.find('|')
                if pipe_pos != -1:
                    name = temp[:pipe_pos]
                else:
                    name = temp
        if name:
            name = name.replace('\n', ' ').replace('\r', ' ').strip()
            name = urllib.parse.unquote(name)
            name = re.sub(r'[<>:"/\\|?*]', '_', name)
            if len(name) > 80:
                name = name[:77] + '...'
        return name


# ==================== 磁力/TXT链接解析器（增强正则匹配 + 随机抽取） ====================

class MagnetLinkParser:
    """磁力链接和电驴链接解析器（支持TXT文件，增强正则匹配）"""
    
    @staticmethod
    def parse_magnet_from_txt(file_path):
        items = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            # 更宽松的正则 - 匹配磁力链接直到遇到空格或换行或引号
            magnet_pattern = re.compile(r'magnet:\?[^\s\n\r\'"<>《》]+', re.I)
            ed2k_pattern = re.compile(r'ed2k://[^\s\n\r\'"<>《》]+', re.I)
            
            all_magnets = list(dict.fromkeys(magnet_pattern.findall(content)))
            all_ed2ks = list(dict.fromkeys(ed2k_pattern.findall(content)))
            
            read_mode = MagnetConfigManager.get_read_mode()
            max_items = MagnetConfigManager.get_max_items()
            
            magnets = []
            ed2ks = []
            
            if read_mode == MAGNET_READ_MODE_RANDOM:
                if len(all_magnets) >= max_items:
                    magnets = random.sample(all_magnets, max_items)
                else:
                    magnets = all_magnets[:]
                    random.shuffle(magnets)
                    remaining = max_items - len(magnets)
                    if len(all_ed2ks) >= remaining:
                        ed2ks = random.sample(all_ed2ks, remaining)
                    else:
                        ed2ks = all_ed2ks[:]
                        random.shuffle(ed2ks)
            else:
                magnets = all_magnets[:max_items]
                remaining = max_items - len(magnets)
                if remaining > 0:
                    ed2ks = all_ed2ks[:remaining]
            
            for magnet in magnets:
                name_match = re.search(r'dn=([^&]+)', magnet)
                if name_match:
                    name = urllib.parse.unquote(name_match.group(1))
                else:
                    xt_match = re.search(r'xt=urn:btih:([^&]+)', magnet)
                    if xt_match:
                        name = f"磁力_{xt_match.group(1)[:16]}"
                    else:
                        name = f"磁力链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                name = re.sub(r'[<>:"/\\|?*]', '_', name)
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': magnet})
                if len(items) >= max_items:
                    break
            
            remaining = max_items - len(items)
            for ed2k in ed2ks[:remaining]:
                name_match = re.search(r'/([^/|]+)(?:\||$)', ed2k)
                if name_match:
                    name = name_match.group(1)
                else:
                    name = f"电驴链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': ed2k})
                if len(items) >= max_items:
                    break
            
            if items:
                mode_display = "随机抽取" if read_mode == MAGNET_READ_MODE_RANDOM else "顺序"
                print(f"✅ TXT解析完成: {os.path.basename(file_path)}, 共 {len(items)} 条 (模式: {mode_display})")
            else:
                # 如果没解析到，尝试用更宽松的逐行方式
                print(f"⚠️ 未解析到磁力链接，尝试逐行解析: {os.path.basename(file_path)}")
                items = MagnetLinkParser._parse_line_by_line(file_path, max_items, read_mode)
        except Exception as e:
            print(f"❌ TXT解析失败: {e}")
        return items
    
    @staticmethod
    def _parse_line_by_line(file_path, max_items, read_mode):
        """逐行解析备用方法"""
        items = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
            
            all_magnets = []
            all_ed2ks = []
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                # 磁力链接
                mag_match = re.search(r'magnet:\?[^\s\n\r\'"<>《》]+', line, re.I)
                if mag_match:
                    all_magnets.append(mag_match.group(0))
                    continue
                # 电驴链接
                ed_match = re.search(r'ed2k://[^\s\n\r\'"<>《》]+', line, re.I)
                if ed_match:
                    all_ed2ks.append(ed_match.group(0))
                    continue
            
            # 去重
            all_magnets = list(dict.fromkeys(all_magnets))
            all_ed2ks = list(dict.fromkeys(all_ed2ks))
            
            magnets = []
            ed2ks = []
            
            if read_mode == MAGNET_READ_MODE_RANDOM:
                if len(all_magnets) >= max_items:
                    magnets = random.sample(all_magnets, max_items)
                else:
                    magnets = all_magnets[:]
                    random.shuffle(magnets)
                    remaining = max_items - len(magnets)
                    if len(all_ed2ks) >= remaining:
                        ed2ks = random.sample(all_ed2ks, remaining)
                    else:
                        ed2ks = all_ed2ks[:]
                        random.shuffle(ed2ks)
            else:
                magnets = all_magnets[:max_items]
                remaining = max_items - len(magnets)
                if remaining > 0:
                    ed2ks = all_ed2ks[:remaining]
            
            for magnet in magnets:
                name_match = re.search(r'dn=([^&]+)', magnet)
                if name_match:
                    name = urllib.parse.unquote(name_match.group(1))
                else:
                    xt_match = re.search(r'xt=urn:btih:([^&]+)', magnet)
                    if xt_match:
                        name = f"磁力_{xt_match.group(1)[:16]}"
                    else:
                        name = f"磁力链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                name = re.sub(r'[<>:"/\\|?*]', '_', name)
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': magnet})
                if len(items) >= max_items:
                    break
            
            remaining = max_items - len(items)
            for ed2k in ed2ks[:remaining]:
                name_match = re.search(r'/([^/|]+)(?:\||$)', ed2k)
                if name_match:
                    name = name_match.group(1)
                else:
                    name = f"电驴链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': ed2k})
                if len(items) >= max_items:
                    break
            
            if items:
                mode_display = "随机抽取" if read_mode == MAGNET_READ_MODE_RANDOM else "顺序"
                print(f"✅ 逐行解析完成: {os.path.basename(file_path)}, 共 {len(items)} 条 (模式: {mode_display})")
        except Exception as e:
            print(f"❌ 逐行解析失败: {e}")
        return items
    
    @staticmethod
    def _extract_ed2k_name(ed2k):
        name = None
        file_match = re.search(r'\|file\|([^|]+)\|', ed2k, re.I)
        if file_match:
            name = file_match.group(1)
        else:
            last_slash = ed2k.rfind('/')
            if last_slash != -1:
                temp = ed2k[last_slash + 1:]
                pipe_pos = temp.find('|')
                if pipe_pos != -1:
                    name = temp[:pipe_pos]
                else:
                    name = temp
        if name:
            name = name.replace('\n', ' ').replace('\r', ' ').strip()
            name = urllib.parse.unquote(name)
            name = re.sub(r'[<>:"/\\|?*]', '_', name)
            if len(name) > 80:
                name = name[:77] + '...'
        return name
    
    @staticmethod
    def is_magnet_txt_file(file_path):
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                preview = f.read(8192)
            if re.search(r'magnet:\?', preview, re.I):
                return True
            if re.search(r'ed2k://', preview, re.I):
                return True
            return False
        except:
            return False


# ==================== 在线直播源配置 ====================
ONLINE_LIVE_SOURCES = [
    {
        "id": "migu_live",
        "name": "❤️mafly",
        "url": "https://gh-proxy.org/https://raw.githubusercontent.com/mhmdxahmd/mafly/refs/heads/main/MAfly1/mafly.m3u",
        "cover": TV_COVER,
        "remarks": "❤️咪咕直播",
        "type": "m3u",
        "playerType": 2,
        "ua": "com.android.chrome/3.7.0 (Linux;Android 15)",
        "referer": "https://www.miguvideo.com/"
    },
    {
        "id": "gongdian_live",
        "name": "💛宫殿直播",
        "url": "https://gongdian.top/tv/iptv",
        "cover": TV_COVER,
        "remarks": "💛宫殿直播源",
        "type": "m3u",
        "playerType": 2,
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "referer": "https://gongdian.top/"
    },
    {
        "id": "simple_live",
        "name": "💚简单直播",
        "url": "http://gh-proxy.org/raw.githubusercontent.com/Supprise0901/TVBox_live/main/live.txt",
        "cover": TV_COVER,
        "remarks": "💚简单直播",
        "type": "txt",
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    },
    {
        "id": "Kimentanm",
        "name": "💙Kimentanm",
        "url": "https://gh.llkk.cc/https://raw.githubusercontent.com/Kimentanm/aptv/master/m3u/iptv.m3u",
        "cover": TV_COVER,
        "remarks": "💙Kimentanm",
        "type": "m3u",
        "ua": "AptvPlayer-UA"
    },
    {
        "id": "游魂",
        "name": "💜游魂",
        "url": "https://www.iyouhun.com/tv/zb",
        "cover": TV_COVER,
        "remarks": "💜游魂直播",
        "type": "txt",
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    },
    {
        "id": "rihou",
        "name": "❤️日后",
        "url": "http://rihou.cc:555/gggg.nzk",
        "cover": TV_COVER,
        "remarks": "❤️日后直播",
        "type": "txt",
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    },
    {
        "id": "易发TV",
        "name": "💛易发TV直播",
        "url": "https://gh-proxy.org/https://raw.githubusercontent.com/fafa002/yf2025/refs/heads/main/yiyifafa.txt",
        "cover": TV_COVER,
        "remarks": "易发直播",
        "type": "txt",
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    },
    {
        "id": "天下TV",
        "name": "🗺天下TV",
        "url": "https://ilook.epg.one/5CM5SY98BF24PL/2",
        "cover": TV_COVER,
        "remarks": "🗺天下直播",
        "type": "m3u",
        "ua": "User-Agent : com.android.chrome/5.1.6 (Linux;Android 15) AndroidXMedia3/1.10.0"
    },
    {
        "id": "香雨直播",
        "name": "☔香雨TV直播",
        "url": "https://wget.la/https://raw.githubusercontent.com/ajqubbs/zhiboyuan/main/%E9%A6%99%E9%9B%A8%E7%9B%B4%E6%92%AD.txt",
        "cover": TV_COVER,
        "remarks": "☔香雨直播",
        "type": "txt",
        "ua": "User-Agent : com.android.chrome/5.1.6 (Linux;Android 15) AndroidXMedia3/1.10.0"
    },
    {
        "id": "三线直播",
        "name": "❤️三线TV",
        "url": "https://gh-proxy.org/https://raw.githubusercontent.com/vinkerq/iptv-api/refs/heads/master/iptv.txt",
        "cover": TV_COVER,
        "remarks": "❤️三线直播",
        "type": "txt",
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    },
    {
        "id": "suxuang",
        "name": "💚suxuang",
        "url": "https://gh-proxy.org/https://raw.githubusercontent.com/suxuang/myIPTV/main/ipv4.m3u",
        "cover": TV_COVER,
        "remarks": "suxuang",
        "type": "m3u",
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    },
    {
        "id": "kulao_tv",
        "name": "👖 裤佬TV直播",
        "url": "https://gh-proxy.org/https://raw.githubusercontent.com/Jsnzkpg/Jsnzkpg/Jsnzkpg/Jsnzkpg1.m3u",
        "cover": TV_COVER,
        "remarks": "裤佬TV直播源",
        "type": "m3u",
        "playerType": 2,
        "ua": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    }
]

LIVE_CATEGORY_ID = "online_live"
LIVE_CATEGORY_NAME = "📺 电视直播"
LIVE_CACHE_DURATION = 600

COMMON_HEADERS_LIST = [
    {
        "name": "Chrome浏览器",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Connection": "keep-alive"
        }
    },
    {
        "name": "Firefox浏览器",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0",
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.8,en-US;q=0.5,en;q=0.3",
            "Connection": "keep-alive"
        }
    },
    {
        "name": "okhttp/3",
        "headers": {
            "User-Agent": "okhttp/3.12.11",
            "Accept": "*/*",
            "Connection": "Keep-Alive"
        }
    },
    {
        "name": "手机浏览器",
        "headers": {
            "User-Agent": "Mozilla/5.0 (Linux; Android 11; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Connection": "keep-alive"
        }
    }
]

DOMAIN_SPECIFIC_HEADERS = {
    "miguvideo.com": [
        {
            "name": "咪咕专用-Android Chrome",
            "headers": {
                "User-Agent": "com.android.chrome/3.7.0 (Linux;Android 15)",
                "Accept": "*/*",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Connection": "keep-alive",
                "Referer": "https://www.miguvideo.com/"
            }
        }
    ],
    "gongdian.top": [
        {
            "name": "宫殿直播专用",
            "headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "*/*",
                "Referer": "https://gongdian.top/",
                "Connection": "keep-alive"
            }
        }
    ],
    "rihou.cc": [
        {
            "name": "日后源专用-Chrome",
            "headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Referer": "https://rihou.cc:555/",
                "Accept": "*/*",
                "Connection": "keep-alive"
            }
        }
    ]
}


class ComicReader:
    SUPPORTED_EXTS = ['pdf', 'epub']
    EPUB_TEXT_THRESHOLD = 10
    FIRST_BATCH_PAGES = 200
    
    _render_executor = None
    
    @classmethod
    def get_render_executor(cls):
        if cls._render_executor is None:
            import multiprocessing
            cpu_count = multiprocessing.cpu_count()
            thread_count = min(max(cpu_count * 12, 24), 48)
            cls._render_executor = ThreadPoolExecutor(max_workers=thread_count, thread_name_prefix="PDFRender")
            print(f"[PDF渲染线程池] 已启动 {thread_count} 个线程")
        return cls._render_executor
    
    @classmethod
    def shutdown_render_executor(cls):
        if cls._render_executor:
            cls._render_executor.shutdown(wait=False)
            cls._render_executor = None
    
    @staticmethod
    def is_supported(filename):
        ext = filename.split('.')[-1].lower() if '.' in filename else ''
        return ext in ComicReader.SUPPORTED_EXTS
    
    @staticmethod
    def get_comic_preview_dir(file_path):
        file_hash = hashlib.md5(file_path.encode()).hexdigest()[:16]
        preview_dir = os.path.join(COMIC_PREVIEW_DIR, file_hash)
        try:
            if not os.path.exists(preview_dir):
                os.makedirs(preview_dir, exist_ok=True)
            return preview_dir
        except:
            os.makedirs(COMIC_PREVIEW_DIR, exist_ok=True)
            return COMIC_PREVIEW_DIR
    
    @staticmethod
    def _generate_pdf_cover(pdf_path, cover_path, max_width=400):
        if not HAS_JAVA:
            return False
        try:
            File = jclass("java.io.File")
            ParcelFileDescriptor = jclass("android.os.ParcelFileDescriptor")
            PdfRenderer = jclass("android.graphics.pdf.PdfRenderer")
            Bitmap = jclass("android.graphics.Bitmap")
            CompressFormat = jclass("android.graphics.Bitmap$CompressFormat")
            fd = ParcelFileDescriptor.open(File(pdf_path), ParcelFileDescriptor.MODE_READ_ONLY)
            renderer = PdfRenderer(fd)
            if renderer.getPageCount() > 0:
                page = renderer.openPage(0)
                width = page.getWidth()
                height = page.getHeight()
                if width > max_width:
                    scale = max_width / width
                    width = max_width
                    height = int(height * scale)
                bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
                page.render(bitmap, None, None, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                fos = jclass("java.io.FileOutputStream")(cover_path)
                bitmap.compress(CompressFormat.PNG, 85, fos)
                fos.flush()
                fos.close()
                page.close()
            renderer.close()
            fd.close()
            return True
        except Exception as e:
            print(f"[PDF封面生成失败] {e}")
            return False
    
    @staticmethod
    def _generate_epub_cover(epub_path, cover_path):
        try:
            import zipfile
            with zipfile.ZipFile(epub_path, 'r') as zf:
                cover_names = ['cover', 'Cover', 'COVER', 'titlepage', 'TitlePage']
                img_files = []
                for name in zf.namelist():
                    lname = name.lower()
                    if any(lname.endswith(ext) for ext in ['.png', '.jpg', '.jpeg', '.webp']):
                        base = os.path.basename(lname)
                        is_cover = any(cn.lower() in base for cn in cover_names) or 'cover' in lname
                        if is_cover:
                            img_files.insert(0, name)
                        else:
                            img_files.append(name)
                img_files.sort(key=lambda x: x.lower())
                if img_files:
                    img_data = zf.read(img_files[0])
                    with open(cover_path, 'wb') as f:
                        f.write(img_data)
                    return True
        except Exception as e:
            print(f"[EPUB封面生成失败] {e}")
        return False
    
    @staticmethod
    def get_cover_url(file_path):
        if not os.path.exists(file_path):
            return None
        ext = file_path.split('.')[-1].lower()
        file_hash = hashlib.md5(file_path.encode()).hexdigest()
        os.makedirs(COMIC_CACHE_DIR, exist_ok=True)
        cache_exts = ['.jpg', '.jpeg', '.png', '.webp']
        cache_file = None
        for cext in cache_exts:
            test_path = os.path.join(COMIC_CACHE_DIR, f"{file_hash}{cext}")
            if os.path.exists(test_path):
                cache_file = test_path
                break
        if cache_file:
            return f"file://{cache_file}"
        cache_file = os.path.join(COMIC_CACHE_DIR, f"{file_hash}.jpg")
        success = False
        if ext == 'pdf':
            success = ComicReader._generate_pdf_cover(file_path, cache_file)
        elif ext == 'epub':
            success = ComicReader._generate_epub_cover(file_path, cache_file)
        if success and os.path.exists(cache_file):
            return f"file://{cache_file}"
        return ComicReader._get_default_comic_icon(ext)
    
    @staticmethod
    def _get_default_comic_icon(ext):
        if ext == 'pdf':
            return "https://img.icons8.com/color/96/000000/pdf-2.png"
        else:
            return "https://img.icons8.com/color/96/000000/epub.png"
    
    @staticmethod
    def get_pdf_page_count(pdf_path):
        if not HAS_JAVA:
            return 0
        try:
            File = jclass("java.io.File")
            ParcelFileDescriptor = jclass("android.os.ParcelFileDescriptor")
            PdfRenderer = jclass("android.graphics.pdf.PdfRenderer")
            fd = ParcelFileDescriptor.open(File(pdf_path), ParcelFileDescriptor.MODE_READ_ONLY)
            renderer = PdfRenderer(fd)
            page_count = renderer.getPageCount()
            renderer.close()
            fd.close()
            return page_count
        except Exception as e:
            print(f"[PDF页数获取失败] {e}")
            return 0
    
    @staticmethod
    def render_pdf_page(pdf_path, page_num, output_path, max_width=800):
        if not HAS_JAVA:
            return False
        try:
            File = jclass("java.io.File")
            ParcelFileDescriptor = jclass("android.os.ParcelFileDescriptor")
            PdfRenderer = jclass("android.graphics.pdf.PdfRenderer")
            Bitmap = jclass("android.graphics.Bitmap")
            CompressFormat = jclass("android.graphics.Bitmap$CompressFormat")
            fd = ParcelFileDescriptor.open(File(pdf_path), ParcelFileDescriptor.MODE_READ_ONLY)
            renderer = PdfRenderer(fd)
            if page_num < renderer.getPageCount():
                page = renderer.openPage(page_num)
                width = page.getWidth()
                height = page.getHeight()
                if width > max_width:
                    scale = max_width / width
                    width = max_width
                    height = int(height * scale)
                bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
                page.render(bitmap, None, None, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                fos = jclass("java.io.FileOutputStream")(output_path)
                bitmap.compress(CompressFormat.JPEG, 75, fos)
                fos.flush()
                fos.close()
                page.close()
            renderer.close()
            fd.close()
            return True
        except Exception as e:
            print(f"[PDF单页渲染失败] page {page_num}: {e}")
            return False
    
    @staticmethod
    def render_pdf_first_batch(pdf_path, pdf_name):
        if not HAS_JAVA:
            return 0, []
        try:
            page_count = ComicReader.get_pdf_page_count(pdf_path)
            if page_count == 0:
                return 0, []
            preview_dir = ComicReader.get_comic_preview_dir(pdf_path)
            all_cached = True
            for i in range(min(page_count, 200)):
                out_path = os.path.join(preview_dir, f"page_{i:04d}.jpg")
                if not os.path.exists(out_path):
                    all_cached = False
                    break
            if all_cached:
                img_urls = []
                for i in range(page_count):
                    out_path = os.path.join(preview_dir, f"page_{i:04d}.jpg")
                    if os.path.exists(out_path):
                        img_urls.append(f"file://{out_path}")
                print(f"[PDF已缓存] {pdf_name}, 全部{len(img_urls)}页秒开")
                return len(img_urls), img_urls
            render_limit = min(ComicReader.FIRST_BATCH_PAGES, page_count)
            tasks = []
            for i in range(render_limit):
                out_path = os.path.join(preview_dir, f"page_{i:04d}.jpg")
                if not os.path.exists(out_path):
                    tasks.append((i, out_path))
            if not tasks:
                img_urls = [f"file://{os.path.join(preview_dir, f'page_{i:04d}.jpg')}" for i in range(render_limit)]
                return render_limit, img_urls
            print(f"[PDF并发渲染] {pdf_name}, 开始并发渲染前{len(tasks)}/{render_limit}页")
            start_time = time.time()
            executor = ComicReader.get_render_executor()
            futures = {}
            for i, out_path in tasks:
                future = executor.submit(ComicReader.render_pdf_page, pdf_path, i, out_path)
                futures[future] = (i, out_path)
            timeout = max(30, render_limit * 0.3)
            completed = 0
            failed = 0
            for future in futures:
                try:
                    future.result(timeout=timeout)
                    completed += 1
                except Exception as e:
                    i, out_path = futures[future]
                    print(f"[PDF渲染超时] page {i}: {e}")
                    ComicReader.render_pdf_page(pdf_path, i, out_path)
                    failed += 1
            elapsed = time.time() - start_time
            print(f"[PDF并发渲染完成] {pdf_name}, 成功{completed}页, 失败{failed}页, 耗时{elapsed:.1f}秒")
            img_urls = []
            for i in range(render_limit):
                out_path = os.path.join(preview_dir, f"page_{i:04d}.jpg")
                if os.path.exists(out_path):
                    img_urls.append(f"file://{out_path}")
                else:
                    ComicReader.render_pdf_page(pdf_path, i, out_path)
                    img_urls.append(f"file://{out_path}")
            if page_count > render_limit:
                ComicReader._lazy_render_remaining_pages_concurrent(pdf_path, pdf_name, render_limit, page_count, preview_dir)
            return len(img_urls), img_urls
        except Exception as e:
            print(f"[PDF渲染失败] {e}")
            return 0, []
    
    @staticmethod
    def _lazy_render_remaining_pages_concurrent(pdf_path, pdf_name, start_page, total_pages, preview_dir):
        def render_remaining_concurrent():
            remaining = total_pages - start_page
            if remaining <= 0:
                return
            print(f"[PDF后台渲染] {pdf_name}, 开始后台渲染剩余{remaining}页")
            start_time = time.time()
            executor = ComicReader.get_render_executor()
            futures = {}
            for i in range(start_page, total_pages):
                out_path = os.path.join(preview_dir, f"page_{i:04d}.jpg")
                if not os.path.exists(out_path):
                    future = executor.submit(ComicReader.render_pdf_page, pdf_path, i, out_path)
                    futures[future] = (i, out_path)
            for future in futures:
                try:
                    future.result(timeout=300)
                except Exception as e:
                    i, out_path = futures[future]
                    print(f"[PDF后台渲染失败] page {i}: {e}")
            elapsed = time.time() - start_time
            print(f"[PDF后台渲染完成] {pdf_name}, 剩余{remaining}页, 耗时{elapsed:.1f}秒")
        background_thread = threading.Thread(target=render_remaining_concurrent, daemon=True)
        background_thread.start()
    
    @staticmethod
    def extract_epub_all_images(epub_path, epub_name):
        preview_dir = ComicReader.get_comic_preview_dir(epub_path)
        existing_images = [f for f in os.listdir(preview_dir) if f.endswith(('.jpg','.jpeg','.webp','.gif'))]
        if existing_images:
            existing_images.sort()
            img_urls = [f"file://{os.path.join(preview_dir, img)}" for img in existing_images]
            print(f"[EPUB已缓存] {epub_name}, {len(img_urls)}张图片")
            return len(img_urls), img_urls, preview_dir
        img_urls = []
        try:
            import zipfile
            with zipfile.ZipFile(epub_path, 'r') as zf:
                image_exts = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
                img_files = []
                cover_names = ['cover', 'Cover', 'COVER', 'titlepage']
                for name in zf.namelist():
                    lname = name.lower()
                    if any(lname.endswith(ext) for ext in image_exts):
                        base = os.path.basename(lname)
                        is_cover = any(cn.lower() in base for cn in cover_names) or 'cover' in lname
                        if is_cover:
                            img_files.insert(0, name)
                        else:
                            img_files.append(name)
                img_files.sort(key=lambda x: x.lower())
                executor = ComicReader.get_render_executor()
                futures = []
                for idx, img_name in enumerate(img_files):
                    ext = os.path.splitext(img_name)[1].lower()
                    if not ext or ext not in image_exts:
                        ext = '.jpg'
                    out_filename = f"page_{idx:04d}{ext}"
                    out_path = os.path.join(preview_dir, out_filename)
                    if not os.path.exists(out_path):
                        future = executor.submit(ComicReader._extract_single_epub_image, epub_path, img_name, out_path)
                        futures.append((idx, future, out_path))
                    else:
                        img_urls.append(f"file://{out_path}")
                for idx, future, out_path in futures:
                    try:
                        future.result(timeout=10)
                        img_urls.append(f"file://{out_path}")
                    except Exception as e:
                        print(f"[EPUB图片提取失败]: {e}")
            print(f"[EPUB提取完成] {epub_name}, {len(img_urls)}张图片")
            return len(img_urls), img_urls, preview_dir
        except Exception as e:
            print(f"[EPUB提取失败] {e}")
            return 0, [], None
    
    @staticmethod
    def _extract_single_epub_image(epub_path, img_name, out_path):
        try:
            import zipfile
            with zipfile.ZipFile(epub_path, 'r') as zf:
                data = zf.read(img_name)
                with open(out_path, 'wb') as f:
                    f.write(data)
            return True
        except:
            return False
    
    @staticmethod
    def extract_epub_chapters(epub_path):
        chapters = []
        try:
            import zipfile
            with zipfile.ZipFile(epub_path, 'r') as zf:
                if "META-INF/container.xml" not in zf.namelist():
                    return []
                container = zf.read("META-INF/container.xml")
                root = ET.fromstring(container)
                ns = {'ns': 'urn:oasis:names:tc:opendocument:xmlns:container'}
                rootfile_path = root.find('.//ns:rootfile', ns).get('full-path')
                opf_data = zf.read(rootfile_path)
                opf_root = ET.fromstring(opf_data)
                opf_ns = {'opf': 'http://www.idpf.org/2007/opf'}
                items = {}
                for item in opf_root.findall('.//opf:item', opf_ns):
                    items[item.get('id')] = {
                        'href': item.get('href'),
                        'media_type': item.get('media-type', '')
                    }
                spine = opf_root.find('.//opf:spine', opf_ns)
                if spine is None:
                    return []
                base_dir = os.path.dirname(rootfile_path)
                chapter_idx = 0
                for itemref in spine.findall('opf:itemref', opf_ns):
                    idref = itemref.get('idref')
                    if idref not in items:
                        continue
                    item_info = items[idref]
                    media_type = item_info['media_type']
                    if media_type not in ('application/xhtml+xml', 'text/html', 'application/xml'):
                        continue
                    href = item_info['href']
                    import posixpath
                    full_path = posixpath.join(base_dir, href) if base_dir else href
                    if full_path not in zf.namelist():
                        continue
                    raw = zf.read(full_path)
                    try:
                        content = raw.decode('utf-8')
                    except:
                        content = raw.decode('latin-1', errors='ignore')
                    title = None
                    for h_tag in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                        m = re.search(rf'<{h_tag}[^>]*>(.*?)</{h_tag}>', content, re.IGNORECASE | re.DOTALL)
                        if m:
                            raw_title = re.sub(r'<[^>]+>', '', m.group(1)).strip()
                            raw_title = re.sub(r'^\d+\s*', '', raw_title)
                            if raw_title:
                                title = raw_title
                                break
                    if not title:
                        m = re.search(r'<title[^>]*>(.*?)</title>', content, re.IGNORECASE | re.DOTALL)
                        if m:
                            raw_title = re.sub(r'<[^>]+>', '', m.group(1)).strip()
                            raw_title = re.sub(r'^\d+\s*', '', raw_title)
                            title = raw_title
                    if not title:
                        title = f"第{chapter_idx + 1}章"
                    text = content
                    text = re.sub(r'<script[^>]*>.*?</script>', '', text, flags=re.DOTALL | re.IGNORECASE)
                    text = re.sub(r'<style[^>]*>.*?</style>', '', text, flags=re.DOTALL | re.IGNORECASE)
                    block_tags = ['p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre', 'blockquote']
                    for tag in block_tags:
                        text = re.sub(rf'<{tag}[^>]*>', '\n\n', text, flags=re.IGNORECASE)
                        text = re.sub(rf'</{tag}>', '\n', text, flags=re.IGNORECASE)
                    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
                    text = re.sub(r'<[^>]+>', ' ', text)
                    text = text.replace('&nbsp;', ' ').replace('&amp;', '&')
                    text = text.replace('&lt;', '<').replace('&gt;', '>')
                    text = re.sub(r'[ \t]+', ' ', text)
                    text = re.sub(r'\n{3,}', '\n\n', text)
                    text = text.strip()
                    if text:
                        chapters.append({
                            'title': title,
                            'content': text,
                            'index': chapter_idx
                        })
                        chapter_idx += 1
            return chapters
        except Exception as e:
            print(f"[EPUB章节提取失败] {e}")
            return []
    
    @staticmethod
    def get_epub_image_count(epub_path):
        try:
            import zipfile
            with zipfile.ZipFile(epub_path, 'r') as zf:
                image_exts = ('.png', '.jpg', '.jpeg', '.webp', '.gif')
                return sum(1 for name in zf.namelist() if name.lower().endswith(image_exts))
        except:
            return 0
    
    @staticmethod
    def get_comic_detail(file_path, filename):
        ext = filename.split('.')[-1].lower() if '.' in filename else ''
        if ext == 'pdf':
            if not HAS_JAVA:
                return {"list": [{
                    "vod_id": file_path,
                    "vod_name": os.path.splitext(filename)[0],
                    "vod_pic": ComicReader._get_default_comic_icon(ext),
                    "vod_remarks": "需要Java支持",
                    "vod_actor": "PDF"
                }]}
            page_count, img_urls = ComicReader.render_pdf_first_batch(file_path, filename)
            cover_url = ComicReader.get_cover_url(file_path)
            if img_urls:
                play_url = "pics://" + "&&".join(img_urls)
                total_pages = ComicReader.get_pdf_page_count(file_path)
                if page_count >= total_pages:
                    remarks = f"{page_count}页 | PDF (已全部缓存)"
                else:
                    remarks = f"{page_count}/{total_pages}页 | 后台继续缓存..."
                return {
                    "list": [{
                        "vod_id": f"comic_pdf_{hashlib.md5(file_path.encode()).hexdigest()}",
                        "vod_name": os.path.splitext(filename)[0],
                        "vod_pic": cover_url,
                        "vod_play_from": "PDF漫画",
                        "vod_play_url": play_url,
                        "vod_remarks": remarks,
                        "vod_actor": "漫画",
                        "vod_player": "画"
                    }]
                }
        elif ext == 'epub':
            img_count = ComicReader.get_epub_image_count(file_path)
            if img_count >= ComicReader.EPUB_TEXT_THRESHOLD:
                page_count, img_urls, _ = ComicReader.extract_epub_all_images(file_path, filename)
                if img_urls:
                    play_url = "pics://" + "&&".join(img_urls)
                    cover_url = ComicReader.get_cover_url(file_path)
                    return {
                        "list": [{
                            "vod_id": f"comic_epub_{hashlib.md5(file_path.encode()).hexdigest()}",
                            "vod_name": os.path.splitext(filename)[0],
                            "vod_pic": cover_url or img_urls[0],
                            "vod_play_from": "EPUB漫画",
                            "vod_play_url": play_url,
                            "vod_remarks": f"{page_count}页 | EPUB(图片)",
                            "vod_actor": "漫画",
                            "vod_player": "画"
                        }]
                    }
            else:
                chapters = ComicReader.extract_epub_chapters(file_path)
                if chapters:
                    encoded_path = ComicReader._b64u_encode(file_path)
                    novel_id = f"novel://{encoded_path}"
                    play_url_parts = []
                    for idx, ch in enumerate(chapters):
                        title = ch['title'].replace('$', ' ').replace('#', ' ')
                        play_url_parts.append(f"{title}${novel_id}?chapter={idx}")
                    play_url = "#".join(play_url_parts)
                    cover_url = ComicReader.get_cover_url(file_path)
                    return {
                        "list": [{
                            "vod_id": novel_id,
                            "vod_name": os.path.splitext(filename)[0],
                            "vod_pic": cover_url or ComicReader._get_default_comic_icon(ext),
                            "vod_play_from": "EPUB文本",
                            "vod_play_url": play_url,
                            "vod_remarks": f"{len(chapters)}章 | EPUB",
                            "vod_actor": "小说",
                            "vod_player": "书"
                        }]
                    }
                else:
                    page_count, img_urls, _ = ComicReader.extract_epub_all_images(file_path, filename)
                    if img_urls:
                        play_url = "pics://" + "&&".join(img_urls)
                        cover_url = ComicReader.get_cover_url(file_path)
                        return {
                            "list": [{
                                "vod_id": f"comic_epub_{hashlib.md5(file_path.encode()).hexdigest()}",
                                "vod_name": os.path.splitext(filename)[0],
                                "vod_pic": cover_url or img_urls[0],
                                "vod_play_from": "EPUB漫画",
                                "vod_play_url": play_url,
                                "vod_remarks": f"{page_count}页 | EPUB",
                                "vod_actor": "漫画",
                                "vod_player": "画"
                            }]
                        }
        return {"list": []}
    
    @staticmethod
    def _b64u_encode(data):
        if isinstance(data, str):
            data = data.encode('utf-8')
        encoded = base64.b64encode(data).decode('ascii')
        return encoded.replace('+', '-').replace('/', '_').rstrip('=')
    
    @staticmethod
    def _b64u_decode(data):
        data = data.replace('-', '+').replace('_', '/')
        pad = len(data) % 4
        if pad:
            data += '=' * (4 - pad)
        return base64.b64decode(data).decode('utf-8')
    
    @staticmethod
    def clear_all_cache():
        cover_count = 0
        cover_size = 0
        preview_count = 0
        preview_size = 0
        if os.path.exists(COMIC_CACHE_DIR):
            for filename in os.listdir(COMIC_CACHE_DIR):
                if filename == '.nomedia':
                    continue
                file_path = os.path.join(COMIC_CACHE_DIR, filename)
                if os.path.isfile(file_path):
                    cover_size += os.path.getsize(file_path)
                    os.remove(file_path)
                    cover_count += 1
        if os.path.exists(COMIC_PREVIEW_DIR):
            for root, dirs, files in os.walk(COMIC_PREVIEW_DIR):
                for file in files:
                    if file == '.nomedia':
                        continue
                    file_path = os.path.join(root, file)
                    try:
                        preview_size += os.path.getsize(file_path)
                        os.remove(file_path)
                        preview_count += 1
                    except:
                        pass
        total_size = cover_size + preview_size
        total_count = cover_count + preview_count
        if total_size > 1024 * 1024:
            size_str = f"{total_size / (1024 * 1024):.2f} MB"
        elif total_size > 1024:
            size_str = f"{total_size / 1024:.2f} KB"
        else:
            size_str = f"{total_size} B"
        return total_count, size_str


class RadioProgramFetcher:
    _cache = {}
    _cache_time = {}
    
    @classmethod
    def get_current_program(cls, radio_id):
        cache_key = f"program_{radio_id}"
        current_time = time.time()
        if cache_key in cls._cache and current_time - cls._cache_time.get(cache_key, 0) < LIVE_PROGRAM_CACHE_DURATION:
            return cls._cache[cache_key]
        try:
            url = f"http://www.qingting.fm/radios/{radio_id}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "http://www.qingting.fm/",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            }
            response = requests.get(url, headers=headers, timeout=10)
            response.encoding = 'utf-8'
            html = response.text
            program_info = cls._parse_current_program(html, radio_id)
            if program_info:
                cls._cache[cache_key] = program_info
                cls._cache_time[cache_key] = current_time
                return program_info
            return None
        except Exception as e:
            print(f"获取电台节目信息失败 {radio_id}: {e}")
            return None
    
    @classmethod
    def _parse_current_program(cls, html, radio_id):
        program = {'current': '正在播出', 'next': '即将播出', 'current_time': '', 'next_time': ''}
        try:
            current_patterns = [
                r'正在播放[：:]\s*<[^>]*>([^<]+)</',
                r'current-program[^>]*>.*?<span[^>]*>([^<]+)</span>',
                r'节目[：:]\s*([^<>\n]+)',
                r'"programName"\s*:\s*"([^"]+)"',
                r'<div class="program-name"[^>]*>([^<]+)</div>',
            ]
            for pattern in current_patterns:
                match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
                if match:
                    program['current'] = match.group(1).strip()
                    break
            time_patterns = [
                r'(\d{1,2}:\d{2})\s*[-~]\s*(\d{1,2}:\d{2})',
                r'(\d{1,2}:\d{2})\s*至\s*(\d{1,2}:\d{2})',
            ]
            for pattern in time_patterns:
                match = re.search(pattern, html)
                if match:
                    program['current_time'] = f"{match.group(1)}-{match.group(2)}"
                    break
            next_patterns = [
                r'即将播放[：:]\s*<[^>]*>([^<]+)</',
                r'next-program[^>]*>.*?<span[^>]*>([^<]+)</span>',
                r'下一节目[：:]\s*([^<>\n]+)',
            ]
            for pattern in next_patterns:
                match = re.search(pattern, html, re.IGNORECASE | re.DOTALL)
                if match:
                    program['next'] = match.group(1).strip()
                    break
            for key in ['current', 'next']:
                program[key] = re.sub(r'<[^>]+>', '', program[key])
                program[key] = re.sub(r'\s+', ' ', program[key]).strip()
                if len(program[key]) > 50:
                    program[key] = program[key][:47] + '...'
            if program['current'] == '正在播出' or len(program['current']) < 2:
                program['current'] = cls._get_time_based_program(radio_id)
            return program
        except Exception as e:
            print(f"解析节目信息失败: {e}")
            return None
    
    @classmethod
    def _get_time_based_program(cls, radio_id):
        hour = time.localtime().tm_hour
        if 6 <= hour < 9:
            return "早安时段"
        elif 9 <= hour < 12:
            return "上午时段"
        elif 12 <= hour < 14:
            return "午间时段"
        elif 14 <= hour < 18:
            return "下午时段"
        elif 18 <= hour < 20:
            return "晚间时段"
        elif 20 <= hour < 23:
            return "黄金时段"
        else:
            return "深夜时段"


class DatabaseReader:
    def __init__(self):
        self.cache = {}
        self.cache_time = {}
        self.cache_duration = 600
    
    def read_sqlite(self, db_path, limit=50000):
        cache_key = f"{db_path}_{os.path.getmtime(db_path)}_{limit}"
        current_time = time.time()
        if cache_key in self.cache and current_time - self.cache_time.get(cache_key, 0) < self.cache_duration:
            return self.cache[cache_key]
        if not os.path.exists(db_path) or not os.access(db_path, os.R_OK):
            return []
        out = []
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'android_%'")
            tables = cursor.fetchall()
            skip_tables = ['android_metadata', 'db_config', 'meta', 'crawl_state', 'sqlite_sequence']
            for table in tables:
                table_name = table[0]
                if table_name in skip_tables:
                    continue
                items = self.parse_table(cursor, conn, table_name, limit)
                if items:
                    out.extend(items)
                if len(out) >= limit:
                    out = out[:limit]
                    break
            conn.close()
        except Exception as e:
            print(f"数据库读取错误: {e}")
            return []
        self.cache[cache_key] = out
        self.cache_time[cache_key] = current_time
        return out
    
    def parse_table(self, cursor, conn, table, limit):
        res = []
        try:
            cursor.execute(f"PRAGMA table_info(`{table}`)")
            cols = cursor.fetchall()
            col_names = [col[1] for col in cols]
            title_field = self.find_best_match(col_names, ['vod_name', 'name', 'title'])
            url_field = self.find_best_match(col_names, ['play_url', 'vod_play_url', 'vod_url', 'url'])
            pic_field = self.find_best_match(col_names, ['image', 'vod_pic', 'pic'])
            remarks_field = self.find_best_match(col_names, ['vod_remarks', 'remarks'])
            if not title_field or not url_field:
                return []
            cursor.execute(f"SELECT * FROM `{table}` WHERE `{url_field}` IS NOT NULL AND `{url_field}` != '' LIMIT {limit}")
            rows = cursor.fetchall()
            for row in rows:
                row_dict = dict(row)
                play_url_raw = str(row_dict.get(url_field, '')).strip()
                if not play_url_raw:
                    continue
                title = str(row_dict.get(title_field, '未命名')).strip()
                item = {
                    'name': title,
                    'url': '' if '$$$' in play_url_raw or '#' in play_url_raw else play_url_raw,
                    'play_url': play_url_raw if '$$$' in play_url_raw or '#' in play_url_raw else '',
                    'pic': row_dict.get(pic_field, '') if pic_field else '',
                    'remarks': row_dict.get(remarks_field, '') if remarks_field else '',
                }
                res.append(item)
        except Exception as e:
            print(f"解析表 {table} 错误: {e}")
        return res
    
    def find_best_match(self, column_names, candidates):
        for cand in candidates:
            for col in column_names:
                if col.lower() == cand.lower():
                    return col
        for cand in candidates:
            for col in column_names:
                if cand.lower() in col.lower():
                    return col
        return None


class NovelParser:
    @staticmethod
    def parse_txt_novel(file_path):
        chapters = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            patterns = [
                r'第[一二三四五六七八九十百千万0-9]+章\s*[^\n]{0,50}',
                r'第[一二三四五六七八九十百千万0-9]+节\s*[^\n]{0,50}',
                r'序章\s*[^\n]{0,50}|楔子\s*[^\n]{0,50}|尾声\s*[^\n]{0,50}',
                r'正文\s+第[一二三四五六七八九十百千万0-9]+章',
                r'Chapter\s+[0-9]+[.:]?\s*[^\n]{0,50}'
            ]
            matches = []
            for p in patterns:
                for m in re.finditer(p, content, re.MULTILINE):
                    title = m.group().strip()
                    if title and len(title) > 2 and not title.strip().isdigit():
                        matches.append((m.start(), title))
            matches = list(set(matches))
            matches.sort(key=lambda x: x[0])
            if matches:
                for i, (pos, title) in enumerate(matches):
                    start = pos
                    end = matches[i + 1][0] if i + 1 < len(matches) else len(content)
                    chap_content = content[start:end].strip()
                    chapters.append({
                        'title': title,
                        'content': chap_content,
                        'index': i
                    })
            else:
                chapters.append({
                    'title': os.path.splitext(os.path.basename(file_path))[0],
                    'content': content,
                    'index': 0
                })
        except Exception as e:
            print(f"解析小说失败: {e}")
        return chapters


class CoverScanRecord:
    @staticmethod
    def load_record():
        try:
            if os.path.exists(COVER_SCAN_RECORD_FILE):
                with open(COVER_SCAN_RECORD_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            return {}
        except:
            return {}
    
    @staticmethod
    def save_record(record):
        try:
            os.makedirs(os.path.dirname(COVER_SCAN_RECORD_FILE), exist_ok=True)
            with open(COVER_SCAN_RECORD_FILE, 'w', encoding='utf-8') as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
        except:
            pass
    
    @staticmethod
    def is_cover_cached(audio_path):
        record = CoverScanRecord.load_record()
        file_hash = hashlib.md5(audio_path.encode()).hexdigest()
        return file_hash in record
    
    @staticmethod
    def mark_cover_cached(audio_path):
        record = CoverScanRecord.load_record()
        file_hash = hashlib.md5(audio_path.encode()).hexdigest()
        record[file_hash] = {
            'path': audio_path,
            'time': time.time(),
            'mtime': os.path.getmtime(audio_path) if os.path.exists(audio_path) else 0
        }
        CoverScanRecord.save_record(record)
    
    @staticmethod
    def clear_record():
        try:
            if os.path.exists(COVER_SCAN_RECORD_FILE):
                os.remove(COVER_SCAN_RECORD_FILE)
            return True
        except:
            return False


class RadioCoverRecord:
    @staticmethod
    def load_record():
        try:
            if os.path.exists(RADIO_SCAN_RECORD_FILE):
                with open(RADIO_SCAN_RECORD_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            return {}
        except:
            return {}
    
    @staticmethod
    def save_record(record):
        try:
            os.makedirs(os.path.dirname(RADIO_SCAN_RECORD_FILE), exist_ok=True)
            with open(RADIO_SCAN_RECORD_FILE, 'w', encoding='utf-8') as f:
                json.dump(record, f, ensure_ascii=False, indent=2)
        except:
            pass
    
    @staticmethod
    def is_cached(radio_id):
        record = RadioCoverRecord.load_record()
        return str(radio_id) in record
    
    @staticmethod
    def mark_cached(radio_id):
        record = RadioCoverRecord.load_record()
        record[str(radio_id)] = {'id': radio_id, 'time': time.time()}
        RadioCoverRecord.save_record(record)
    
    @staticmethod
    def clear_record():
        try:
            if os.path.exists(RADIO_SCAN_RECORD_FILE):
                os.remove(RADIO_SCAN_RECORD_FILE)
            return True
        except:
            return False


class LyricsCacheManager:
    @staticmethod
    def get_cache_dir():
        try:
            os.makedirs(LYRICS_CACHE_DIR, exist_ok=True)
            return LYRICS_CACHE_DIR
        except:
            alt_dir = "/storage/emulated/0/tmp/lyrics_backup/"
            os.makedirs(alt_dir, exist_ok=True)
            return alt_dir
    
    @staticmethod
    def get_safe_filename(song_name, artist_name=""):
        if artist_name and artist_name not in song_name:
            base_name = f"{song_name}_{artist_name}"
        else:
            base_name = song_name
        illegal_chars = r'[<>:"/\\|?*]'
        safe_name = re.sub(illegal_chars, '_', base_name)
        if len(safe_name) > 100:
            safe_name = safe_name[:100]
        return f"{safe_name}.lrc"
    
    @staticmethod
    def is_lyrics_cached(song_name, artist_name=""):
        cache_dir = LyricsCacheManager.get_cache_dir()
        filename = LyricsCacheManager.get_safe_filename(song_name, artist_name)
        filepath = os.path.join(cache_dir, filename)
        return os.path.exists(filepath)
    
    @staticmethod
    def save_lyrics(song_name, artist_name, lyrics_content):
        if not lyrics_content or len(lyrics_content) < 50:
            return False
        try:
            cache_dir = LyricsCacheManager.get_cache_dir()
            filename = LyricsCacheManager.get_safe_filename(song_name, artist_name)
            filepath = os.path.join(cache_dir, filename)
            header = f"# 歌曲: {song_name}\n# 歌手: {artist_name}\n# 缓存时间: {time.strftime('%Y-%m-%d %H:%M:%S')}\n# ====================================\n\n"
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(header + lyrics_content)
            return True
        except:
            return False
    
    @staticmethod
    def load_lyrics(song_name, artist_name=""):
        try:
            cache_dir = LyricsCacheManager.get_cache_dir()
            filename = LyricsCacheManager.get_safe_filename(song_name, artist_name)
            filepath = os.path.join(cache_dir, filename)
            if os.path.exists(filepath):
                with open(filepath, 'r', encoding='utf-8') as f:
                    content = f.read()
                lines = content.split('\n')
                lyrics_lines = []
                skip_meta = False
                for line in lines:
                    if line.startswith('# ===================================='):
                        skip_meta = True
                        continue
                    if skip_meta:
                        lyrics_lines.append(line)
                result = '\n'.join(lyrics_lines)
                if result and len(result) > 50:
                    return result
            return None
        except:
            return None
    
    @staticmethod
    def delete_lyrics_cache(song_name=None, artist_name=""):
        cache_dir = LyricsCacheManager.get_cache_dir()
        deleted_count = 0
        deleted_size = 0
        try:
            if song_name:
                filename = LyricsCacheManager.get_safe_filename(song_name, artist_name)
                filepath = os.path.join(cache_dir, filename)
                if os.path.exists(filepath):
                    file_size = os.path.getsize(filepath)
                    os.remove(filepath)
                    deleted_count = 1
                    deleted_size = file_size
            else:
                if os.path.exists(cache_dir):
                    for filename in os.listdir(cache_dir):
                        if filename.endswith('.lrc'):
                            filepath = os.path.join(cache_dir, filename)
                            file_size = os.path.getsize(filepath)
                            os.remove(filepath)
                            deleted_count += 1
                            deleted_size += file_size
        except:
            pass
        return deleted_count, deleted_size


class UltraFastCoverExtractor:
    @staticmethod
    def _compress_image(image_data, max_size=(300, 300), quality=65):
        try:
            from PIL import Image
            import io
            img = Image.open(io.BytesIO(image_data))
            if img.mode in ('RGBA', 'LA', 'P'):
                img = img.convert('RGB')
            img.thumbnail(max_size, Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            img.save(buffer, format='JPEG', quality=quality, optimize=True)
            return buffer.getvalue()
        except:
            return image_data
    
    @staticmethod
    def _search_raw_image(file_path, max_size=5*1024*1024):
        try:
            file_size = os.path.getsize(file_path)
            search_size = min(file_size, 10 * 1024 * 1024)
            with open(file_path, 'rb') as f:
                data = f.read(search_size)
                jpeg_pos = data.find(b'\xff\xd8')
                if jpeg_pos != -1:
                    end_pos = data.find(b'\xff\xd9', jpeg_pos + 2)
                    if end_pos != -1 and end_pos > jpeg_pos:
                        image_data = data[jpeg_pos:end_pos+2]
                        if 500 < len(image_data) < max_size:
                            if len(image_data) > 1024 * 1024:
                                image_data = UltraFastCoverExtractor._compress_image(image_data)
                            return f"data:image/jpeg;base64,{base64.b64encode(image_data).decode()}"
                png_pos = data.find(b'\x89PNG\r\n\x1a\n')
                if png_pos != -1:
                    end_pos = data.find(b'IEND', png_pos)
                    if end_pos != -1:
                        image_data = data[png_pos:end_pos+8]
                        if 100 < len(image_data) < max_size:
                            return f"data:image/png;base64,{base64.b64encode(image_data).decode()}"
            if file_size > 5 * 1024 * 1024:
                with open(file_path, 'rb') as f:
                    f.seek(-2 * 1024 * 1024, 2)
                    tail_data = f.read(2 * 1024 * 1024)
                    jpeg_pos = tail_data.find(b'\xff\xd8')
                    if jpeg_pos != -1:
                        end_pos = tail_data.find(b'\xff\xd9', jpeg_pos + 2)
                        if end_pos != -1 and end_pos > jpeg_pos:
                            image_data = tail_data[jpeg_pos:end_pos+2]
                            if 500 < len(image_data) < max_size:
                                if len(image_data) > 1024 * 1024:
                                    image_data = UltraFastCoverExtractor._compress_image(image_data)
                                return f"data:image/jpeg;base64,{base64.b64encode(image_data).decode()}"
            return None
        except:
            return None
    
    @staticmethod
    def extract_mp3_cover(file_path):
        try:
            with open(file_path, 'rb') as f:
                header = f.read(10)
                if header.startswith(b'ID3'):
                    tag_size = ((header[6] & 0x7F) << 21) | ((header[7] & 0x7F) << 14) | \
                               ((header[8] & 0x7F) << 7) | (header[9] & 0x7F)
                    read_size = min(tag_size + 10, 5 * 1024 * 1024)
                    f.seek(10)
                    tag_data = f.read(read_size)
                    cover = UltraFastCoverExtractor._find_apic_in_id3(tag_data)
                    if cover:
                        return cover
            return UltraFastCoverExtractor._search_raw_image(file_path)
        except:
            return None
    
    @staticmethod
    def _find_apic_in_id3(data):
        pos = 0
        data_len = len(data)
        while pos + 10 <= data_len:
            frame_id = data[pos:pos+4]
            if frame_id == b'APIC':
                frame_size = struct.unpack('>I', data[pos+4:pos+8])[0]
                if frame_size > 5 * 1024 * 1024:
                    pos += 10 + frame_size
                    continue
                frame_data_pos = pos + 10
                if frame_data_pos + frame_size > data_len:
                    break
                apic_data = data[frame_data_pos:frame_data_pos+frame_size]
                idx = 1
                mime_end = apic_data.find(b'\x00', idx)
                if mime_end == -1:
                    mime_end = len(apic_data)
                idx = mime_end + 1
                idx += 1
                desc_end = apic_data.find(b'\x00', idx)
                if desc_end == -1:
                    desc_end = len(apic_data)
                idx = desc_end + 1
                image_data = apic_data[idx:]
                if image_data and len(image_data) > 100:
                    if image_data[0] == 0xFF and image_data[1] == 0xD8:
                        mime = 'image/jpeg'
                    elif image_data[0:8] == b'\x89PNG\r\n\x1a\n':
                        mime = 'image/png'
                    else:
                        mime = 'image/jpeg'
                    if len(image_data) > 1024 * 1024:
                        image_data = UltraFastCoverExtractor._compress_image(image_data)
                        mime = 'image/jpeg'
                    return f"data:{mime};base64,{base64.b64encode(image_data).decode()}"
            frame_size = struct.unpack('>I', data[pos+4:pos+8])[0]
            pos += 10 + frame_size
        return None
    
    @staticmethod
    def extract_flac_cover(file_path):
        try:
            file_size = os.path.getsize(file_path)
            with open(file_path, 'rb') as f:
                header = f.read(4)
                if header != b'fLaC':
                    return None
                read_size = min(file_size - 4, 5 * 1024 * 1024)
                f.seek(4)
                data = f.read(read_size)
            pos = 0
            data_len = len(data)
            last_block = False
            while not last_block and pos + 4 <= data_len:
                header_byte = data[pos]
                last_block = (header_byte & 0x80) != 0
                block_type = header_byte & 0x7F
                block_size = (data[pos+1] << 16) | (data[pos+2] << 8) | data[pos+3]
                pos += 4
                if block_type == 6:
                    if pos + block_size > data_len:
                        with open(file_path, 'rb') as f:
                            f.seek(pos)
                            picture_data = f.read(block_size)
                    else:
                        picture_data = data[pos:pos+block_size]
                    if len(picture_data) < 20:
                        pos += block_size
                        continue
                    pic_idx = 4
                    if pic_idx + 4 > len(picture_data):
                        pos += block_size
                        continue
                    mime_len = struct.unpack('>I', picture_data[pic_idx:pic_idx+4])[0]
                    pic_idx += 4
                    if mime_len > 100:
                        pos += block_size
                        continue
                    pic_idx += mime_len
                    if pic_idx + 4 > len(picture_data):
                        pos += block_size
                        continue
                    desc_len = struct.unpack('>I', picture_data[pic_idx:pic_idx+4])[0]
                    pic_idx += 4
                    pic_idx += desc_len
                    pic_idx += 16
                    if pic_idx + 4 > len(picture_data):
                        pos += block_size
                        continue
                    img_len = struct.unpack('>I', picture_data[pic_idx:pic_idx+4])[0]
                    pic_idx += 4
                    if img_len > 5 * 1024 * 1024:
                        pos += block_size
                        continue
                    if pic_idx + img_len <= len(picture_data):
                        image_data = picture_data[pic_idx:pic_idx+img_len]
                    else:
                        with open(file_path, 'rb') as f:
                            f.seek(pos + pic_idx)
                            image_data = f.read(img_len)
                    if image_data and len(image_data) > 100:
                        if image_data[0] == 0xFF and image_data[1] == 0xD8:
                            mime = 'image/jpeg'
                        elif image_data[0:8] == b'\x89PNG\r\n\x1a\n':
                            mime = 'image/png'
                        else:
                            mime = 'image/jpeg'
                        if len(image_data) > 1024 * 1024:
                            image_data = UltraFastCoverExtractor._compress_image(image_data)
                            mime = 'image/jpeg'
                        return f"data:{mime};base64,{base64.b64encode(image_data).decode()}"
                pos += block_size
            return UltraFastCoverExtractor._search_raw_image(file_path)
        except:
            return None
    
    @staticmethod
    def extract_m4a_cover(file_path):
        try:
            with open(file_path, 'rb') as f:
                data = f.read(5 * 1024 * 1024)
            jpeg_pos = data.find(b'\xff\xd8')
            if jpeg_pos != -1:
                end_pos = data.find(b'\xff\xd9', jpeg_pos + 2)
                if end_pos != -1 and end_pos > jpeg_pos:
                    image_data = data[jpeg_pos:end_pos+2]
                    if 1000 < len(image_data) < 5 * 1024 * 1024:
                        if len(image_data) > 1024 * 1024:
                            image_data = UltraFastCoverExtractor._compress_image(image_data)
                        return f"data:image/jpeg;base64,{base64.b64encode(image_data).decode()}"
            png_pos = data.find(b'\x89PNG\r\n\x1a\n')
            if png_pos != -1:
                end_pos = data.find(b'IEND', png_pos)
                if end_pos != -1:
                    image_data = data[png_pos:end_pos+8]
                    if 100 < len(image_data) < 5 * 1024 * 1024:
                        return f"data:image/png;base64,{base64.b64encode(image_data).decode()}"
            pos = 0
            data_len = len(data)
            while pos + 8 <= data_len:
                atom_size = struct.unpack('>I', data[pos:pos+4])[0]
                if atom_size == 0 or atom_size > data_len - pos:
                    break
                atom_type = data[pos+4:pos+8]
                if atom_type == b'meta':
                    cover = UltraFastCoverExtractor._parse_meta_atom(data, pos, atom_size)
                    if cover:
                        return cover
                pos += atom_size
            return UltraFastCoverExtractor._search_raw_image(file_path)
        except:
            return None
    
    @staticmethod
    def _parse_meta_atom(data, start, atom_size):
        try:
            meta_pos = start + 8
            meta_end = min(start + atom_size, len(data))
            while meta_pos + 8 <= meta_end:
                child_size = struct.unpack('>I', data[meta_pos:meta_pos+4])[0]
                child_type = data[meta_pos+4:meta_pos+8]
                if child_type == b'ilst':
                    ilst_pos = meta_pos + 8
                    ilst_end = min(meta_pos + child_size, meta_end)
                    while ilst_pos + 8 <= ilst_end:
                        item_size = struct.unpack('>I', data[ilst_pos:ilst_pos+4])[0]
                        item_type = data[ilst_pos+4:ilst_pos+8]
                        if item_type == b'covr':
                            covr_pos = ilst_pos + 8
                            if covr_pos + 8 <= ilst_end:
                                data_size = struct.unpack('>I', data[covr_pos:covr_pos+4])[0]
                                data_type = data[covr_pos+4:covr_pos+8]
                                if data_type == b'data':
                                    img_start = covr_pos + 16
                                    img_len = data_size - 16
                                    if img_start + img_len <= len(data):
                                        image_data = data[img_start:img_start+img_len]
                                        if image_data and len(image_data) > 100:
                                            mime = 'image/jpeg' if image_data[0:2] == b'\xff\xd8' else 'image/png'
                                            if len(image_data) > 1024 * 1024:
                                                image_data = UltraFastCoverExtractor._compress_image(image_data)
                                                mime = 'image/jpeg'
                                            return f"data:{mime};base64,{base64.b64encode(image_data).decode()}"
                        ilst_pos += item_size
                meta_pos += child_size
            return None
        except:
            return None


# ==================== 动作/工具/书签浏览器 ====================
class WebActionBrowser:
    def __init__(self):
        self.port = 8901
        self.bookmark_file = '/storage/emulated/0/tmp/web_bookmarks.json'
        self.bookmarks = []
        self.default_colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", 
                               "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
        self._load_bookmarks()
    
    def _get_random_pic(self, seed=None):
        if seed is None:
            seed = random.randint(1, 999999)
        return f"https://t.alcy.cc/fj?r={seed}"
    
    def _is_valid_image_url(self, url):
        if not url:
            return False
        image_exts = ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.ico', '.svg']
        if url.startswith('data:image/'):
            return True
        if url.startswith('file://'):
            file_path = url[7:]
            if os.path.exists(file_path) and os.path.isfile(file_path):
                ext = os.path.splitext(file_path)[1].lower()
                return ext in image_exts
            return False
        if url.startswith(('http://', 'https://')):
            url_lower = url.lower()
            for ext in image_exts:
                if url_lower.endswith(ext):
                    return True
            return True
        return False
    
    def _normalize_cover_url(self, cover):
        if not cover or not cover.strip():
            return ''
        cover = cover.strip()
        if cover.startswith('data:image/'):
            return cover
        if cover.startswith('/') or (len(cover) > 2 and cover[1] == ':'):
            if os.path.exists(cover) and os.path.isfile(cover):
                return f"file://{cover}"
        if cover.startswith('file://'):
            file_path = cover[7:]
            if os.path.exists(file_path) and os.path.isfile(file_path):
                return cover
            return ''
        if cover.startswith(('http://', 'https://')):
            return cover
        return ''
    
    def _load_bookmarks(self):
        try:
            if os.path.exists(self.bookmark_file):
                with open(self.bookmark_file, 'r', encoding='utf-8') as f:
                    self.bookmarks = json.load(f)
                for bm in self.bookmarks:
                    if 'cover' not in bm:
                        bm['cover'] = ''
            else:
                self.bookmarks = []
        except:
            self.bookmarks = []
    
    def _save_bookmarks(self):
        try:
            os.makedirs(os.path.dirname(self.bookmark_file), exist_ok=True)
            with open(self.bookmark_file, 'w', encoding='utf-8') as f:
                json.dump(self.bookmarks, f, ensure_ascii=False, indent=2)
        except:
            pass
    
    def _generate_colored_icon(self, color, text):
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">
            <rect width="200" height="200" rx="40" ry="40" fill="{color}"/>
            <circle cx="100" cy="100" r="70" fill="white" opacity="0.3"/>
            <text x="100" y="140" font-size="100" text-anchor="middle" fill="white" font-family="Arial" font-weight="bold">{text}</text>
        </svg>'''
        return f"data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}"
    
    def _open_url_action(self, url, title=""):
        if not url:
            return None
        if not url.startswith(('http://', 'https://')):
            url = 'https://' + url
        if not title:
            title = url.replace('https://', '').replace('http://', '').split('/')[0][:30]
        return {
            'action': {
                'actionId': 'OPEN_URL',
                'type': 'browser',
                'title': title,
                'url': url
            }
        }
    
    def _create_url_item(self, name, url):
        config = {
            'actionId': 'OPEN_URL',
            'type': 'browser',
            'title': name,
            'url': url
        }
        seed = random.randint(1, 999999)
        return {
            'vod_id': json.dumps(config, ensure_ascii=False),
            'vod_name': name,
            'vod_pic': self._get_random_pic(seed),
            'vod_remarks': '点击打开',
            'vod_tag': 'action',
            'style': {'type': 'grid', 'ratio': 0.75}
        }
    
    def _create_bookmark_item(self, bm):
        config = {
            'actionId': 'OPEN_URL',
            'type': 'browser',
            'title': bm['title'],
            'url': bm['url']
        }
        item = {
            'vod_id': json.dumps(config, ensure_ascii=False),
            'vod_name': f"🔖 {bm['title']}",
            'vod_pic': bm.get('cover', ''),
            'vod_remarks': bm['url'][:50],
            'vod_tag': 'action',
            'style': {'type': 'grid', 'ratio': 0.75}
        }
        if not item['vod_pic'] or not self._is_valid_image_url(item['vod_pic']):
            seed = random.randint(1, 999999)
            item['vod_pic'] = self._get_random_pic(seed)
        return item
    
    def _create_action_item_with_input(self, name, action_id, input_title, input_tip):
        config = {
            'actionId': action_id,
            'id': 'text',
            'type': 'input',
            'title': input_title,
            'tip': input_tip,
            'value': ''
        }
        seed = random.randint(1, 999999)
        return {
            'vod_id': json.dumps(config, ensure_ascii=False),
            'vod_name': name,
            'vod_pic': self._get_random_pic(seed),
            'vod_remarks': '',
            'vod_tag': 'action',
            'style': {'type': 'grid', 'ratio': 0.75}
        }
    
    def _create_action_item(self, name, action_id, remarks=''):
        """不需要输入的动作项：点一下直接执行并把结果显示成列表"""
        return {
            'vod_id': json.dumps({'actionId': action_id}, ensure_ascii=False),
            'vod_name': name,
            'vod_pic': self._get_random_pic(random.randint(1, 999999)),
            'vod_remarks': remarks,
            'vod_tag': 'action',
            'style': {'type': 'list'}
        }

    def _get_action_list(self):
        current_count = MagnetConfigManager.get_max_items()
        current_mode_display = MagnetConfigManager.get_read_mode_display()
        
        return [
            self._create_action_item_with_input('🌐 访问网址', '访问网址', '网址输入', '输入网址，如 baidu.com'),
            self._create_action_item_with_input('🔖 添加书签', '添加书签', '添加书签', '格式: 名称@网址@封面图'),
            self._create_action_item_with_input('🗑️ 删除书签', '删除书签', '删除书签', '输入书签名或网址'),
            self._create_action_item_with_input('✏️ 修改书签名', '修改书签名', '修改书签名', '格式: 原书签|新名称|新封面图'),
            self._create_action_item_with_input('🧲 磁力链接设置', '磁力链接设置', '磁力链接设置', f'当前每次读取 {current_count} 条\n请输入新数量 (10-5000)'),
            self._create_action_item_with_input(f'🔄 磁力读取模式 [{current_mode_display}]', '磁力读取模式', '磁力读取模式', f'当前模式: {current_mode_display}\n点击切换为 {"🎲 随机" if current_mode_display == "📋 顺序" else "📋 顺序"}模式'),
            self._create_action_item('🔎 封面自检', '封面自检', '点一下，逐层检查网络与封面来源'),
            self._create_action_item('📄 封面诊断记录', '封面诊断', '看播放时取封面失败的原因（最近 40 条）'),
            self._create_action_item('🩺 封面缓存体检', '封面缓存体检', '检查缓存目录里的图片是不是真的能打开'),
        ]
    
    def _get_tool_list(self):
        tools = [
            ('📖 PDF阅读器', f'http://localhost:{self.port}/PDF阅读器.php'),
            ('📖 漫画阅读器', f'http://localhost:{self.port}/漫画阅读器.php'),
            ('💽 酷我音乐', f'http://localhost:{self.port}/kuwo_music.php'),
            ('日记本', f'http://localhost:{self.port}/html/日记本.html'),
            ('🎮 喜刷刷', f'http://localhost:{self.port}/html/妹子.html'),
            ('宝宝巴士html源下载', f'http://localhost:{self.port}/b宝宝巴士下载.php'),
            ('🔑 本地解密', f'http://localhost:{self.port}/jm/lgjm.html'),
            ('💢 直播', f'http://localhost:{self.port}/html/index.html'),
            ('🎮 网页小游戏', 'https://www.yikm.net/nes?tag=9'),
            ('刘明野的工具箱', 'https://tools.liumingye.cn/'),
        ]
        return [self._create_url_item(name, url) for name, url in tools]
    
    def _get_bookmark_vod_list(self):
        if not self.bookmarks:
            return {
                'list': [self._create_action_item_with_input('📭 暂无书签，点击添加', '添加书签', '添加书签', '格式: 名称@网址@封面图')],
                'page': 1,
                'pagecount': 1,
                'limit': 1,
                'total': 1
            }
        items = [self._create_bookmark_item(bm) for bm in reversed(self.bookmarks)]
        return {
            'list': items,
            'page': 1,
            'pagecount': 1,
            'limit': len(items),
            'total': len(items)
        }
    
    def get_home_content(self):
        bookmark_count = len(self.bookmarks)
        return {
            'class': [
                {'type_id': 'web_action', 'type_name': '🎯 动作', 'pic': self._get_random_pic(1001)},
                {'type_id': 'web_tool', 'type_name': '🛠 工具', 'pic': self._get_random_pic(1002)},
                {'type_id': 'web_bookmarks', 'type_name': f'🔖 书签({bookmark_count})', 'pic': self._get_random_pic(1003)},
            ]
        }
    
    def get_category_content(self, tid, pg):
        if int(pg) > 1:
            return {'list': [], 'page': pg, 'pagecount': 1}
        if tid == 'web_bookmarks':
            return self._get_bookmark_vod_list()
        if tid == 'web_tool':
            return {'list': self._get_tool_list(), 'page': pg, 'pagecount': 1}
        if tid == 'web_action':
            return {'list': self._get_action_list(), 'page': pg, 'pagecount': 1}
        return {'list': [], 'page': pg, 'pagecount': 1}
    
    def _create_input_response(self, action_id, title, tip):
        return {
            'actionId': '单项输入',
            'id': 'text',
            'type': 'input',
            'title': title,
            'tip': tip,
            'value': '',
            'msg': '请输入'
        }
    
    def _create_result_vod(self, message, success=True):
        color = "#4CAF50" if success else "#F44336"
        icon = "✓" if success else "✗"
        return {
            'list': [{
                'vod_id': 'action_result',
                'vod_name': message,
                'vod_pic': self._generate_colored_icon(color, icon),
                'vod_remarks': '操作完成' if success else '操作失败',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def handle_action(self, action_obj):
        try:
            if isinstance(action_obj, str):
                obj = json.loads(action_obj)
            else:
                obj = action_obj
            action_id = obj.get('actionId', '')
            value = obj.get('value', '')
            input_text = ''
            if isinstance(value, dict):
                input_text = value.get('text', '').strip()
            elif isinstance(value, str):
                input_text = value.strip()
            if action_id == 'OPEN_URL':
                url = obj.get('url', '')
                if url:
                    return self._open_url_action(url, obj.get('title', ''))
            return None
        except:
            return None


# ==================== 游戏大厅 ====================
class GameHall:
    def __init__(self):
        self.host = "https://www.yikm.net"
        self.default_headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    
    def get_game_list(self):
        return [
            {"name": "原神启动！", "url": "https://ys.mihoyo.com/cloud/m/", "pic": "http://bkimg.cdn.bcebos.com/pic/b3fb43166d224f4a20a4a07a33a287529822720e7b06"},
            {"name": "星穹铁道", "url": "https://sr.mihoyo.com/cloud/m/#/", "pic": "https://i0.hdslb.com/bfs/archive/797c2063ea2ff6d4da0eb2d0fc2e6af84823fe1c.jpg"},
            {"name": "cs1.6", "url": "https://cs.yikm.net/", "pic": "http://i0.hdslb.com/bfs/archive/5215e07057f2cb16ae1d0ee3152574e8a5ce86df.jpg"},
            {"name": "好游快爆", "url": "https://m.3839.com/wap.html", "pic": "https://img2.baidu.com/it/u=3047577263,831634823&fm=253&fmt=auto&app=120&f=JPEG?w=800&h=800"},
            {"name": "TapTap", "url": "https://www.taptap.cn/", "pic": "https://i-1.win1img.com/2023/7/19/5521a1a6-26a7-4925-ba25-9f1d9322e9b4.png"},
            {"name": "网易云游戏", "url": "https://cg.163.com/#/game/recommend", "pic": "https://f7.baidu.com/it/u=1780904728,147993274&fm=222&app=106&f=PNG"},
            {"name": "抖音", "url": "https://www.douyin.com/?is_from_mobile_home=1", "pic": "https://img.izhida.com/img/68639897f9e2b45.jpg"},
            {"name": "永劫无间", "url": "https://cloudgame.ds.163.com/yjwj", "pic": "https://img2.baidu.com/it/u=3935699145,3148359625&fm=253&fmt=auto&app=138&f=JPEG?w=800&h=800"},
            {"name": "梦幻西游", "url": "https://xyh5.163.com/game/", "pic": "https://olimg.3dmgame.com/uploads/images/raiders/20211115/1636967876_896503.jpg"},
            {"name": "赛尔号", "url": "https://s.61.com/", "pic": "https://miaobi-lite.cdn.bcebos.com/miaobi/5mao/b%27LV8xNzM2MzYwNzQ5LjYyNTExNzg%3D%27/0.png"},
            {"name": "4399小游戏", "url": "https://h.4399.com/", "pic": "https://bkimg.cdn.bcebos.com/pic/2fdda3cc7cd98d1001e9211b6874af0e7bec54e73acc"},
            {"name": "一千个小游戏", "url": "https://fuun.fun/", "pic": "https://gips1.baidu.com/it/u=880356554,2373818629&fm=3074&app=3074&f=JPEG?w=1080&h=1410&type=normal&func="},
            {"name": "小霸王游戏机", "url": "https://www.yikm.net", "pic": "https://i0.hdslb.com/bfs/archive/5b87d08955493c3cfa64d09198dfc096af296da3.jpg"},
            {"name": "X的世界", "url": "https://bloxd.io", "pic": "https://img0.baidu.com/it/u=421321986,2018594644&fm=253&fmt=auto&app=138&f=JPEG?w=359&h=500"},
            {"name": "红色警戒2", "url": "https://ra2web.com/", "pic": "https://q5.itc.cn/images01/20250302/69c16a5e881f426e99108d7d729dc077.jpeg"},
            {"name": "贪吃蛇", "url": "http://slither.io/", "pic": "https://miaobi-lite.bj.bcebos.com/miaobi/5mao/b%276LSq5ZCD6JuH5ri45oiPXzE3MzI5MDM5NTEuODkzOTE4Mw%3D%3D%27/0.png"},
            {"name": "斗地主(人机)", "url": "https://www.haiwaiqipai.com/games/doudizhus/index.html", "pic": "https://i-1-333ttt.upimgt.com/2025/10/17/6bfe96a4-cf6b-4d24-a983-b21d5920825b.png"},
            {"name": "五子棋", "url": "https://wuziqi.hongton.com", "pic": "http://miaobi-lite.cdn.bcebos.com/miaobi/5mao/b%275LqU5a2Q5qOL5Zu%2B54mHXzE3MzM1MDQ3OTIuMzAzMjI0%27/0.png"},
            {"name": "中国象棋", "url": "https://game.haiyong.site/xiangqi/", "pic": "http://img1.baidu.com/it/u=2872582931,481942876&fm=253&fmt=auto&app=138&f=JPEG?w=800&h=1067"},
            {"name": "俄罗斯方块", "url": "https://v2fy.com/game/tetris/", "pic": "https://wx4.sinaimg.cn/mw690/80f256c3gy1hqfguyrc8lj20m814rafc.jpg"},
        ]
    
    def _build_game_action_item(self, name, url, pic=''):
        config = {'actionId': 'OPEN_URL', 'type': 'browser', 'title': name, 'url': url}
        if not pic:
            pic = f"https://picsum.photos/seed/{random.randint(1, 999)}/200/300"
        return {
            'vod_id': json.dumps(config, ensure_ascii=False),
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': '点击开始游戏',
            'vod_tag': 'action',
            'style': {'type': 'grid', 'ratio': 0.75}
        }
    
    def _request(self, url, headers=None, timeout=10):
        import urllib.request
        if headers is None:
            headers = self.default_headers
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode('utf-8', errors='ignore')
        except Exception as e:
            print(f"游戏大厅请求失败: {url}, {e}")
            return ''
    
    def _parse_game_list(self, html, pg):
        pattern = r'<div class="card-blog">.*?<img[^>]*src="([^"]+)".*?<h4><a href="([^"]+)"[^>]*>([^<]+)</a>'
        matches = re.findall(pattern, html, re.DOTALL)
        videos = []
        for pic, path, name in matches:
            game_url = path if path.startswith('http') else self.host + path
            videos.append(self._build_game_action_item(name.strip(), game_url, pic))
        if not videos:
            pattern2 = r'href="([^"]+)"[^>]*>([^<]+)</a>.*?src="([^"]+)"'
            matches2 = re.findall(pattern2, html, re.DOTALL)
            for path, name, pic in matches2:
                if '/nes' in path or '/play' in path:
                    game_url = path if path.startswith('http') else self.host + path
                    videos.append(self._build_game_action_item(name.strip(), game_url, pic))
        has_next_page = len(videos) >= 20
        return {
            'list': videos,
            'page': pg,
            'pagecount': pg + 1 if has_next_page else pg,
            'limit': len(videos),
            'total': len(videos)
        }
    
    def get_category_content(self, tid, pg, extend):
        pg = int(pg) if pg else 1
        if tid != 'game_hall':
            return None
        platform = 'custom'
        if extend and isinstance(extend, dict):
            platform = extend.get('platform', 'custom')
        if platform == 'custom':
            if pg != 1:
                return {'list': [], 'page': pg, 'pagecount': 1}
            videos = []
            for it in self.get_game_list():
                videos.append(self._build_game_action_item(it['name'], it['url'], it['pic']))
            total = len(videos)
            return {
                'list': videos,
                'page': pg,
                'pagecount': 1,
                'limit': total,
                'total': total
            }
        url_map = {
            'JAVA': 'net/nes?e=8&tag=',
            'fc': '/nes?tag=0&e=0&page=',
            'sfc': '/nes?tag=&e=5&page=',
            'arcade': '/nes?tag=9&e=&page=',
            'gba': '/nes?tag=&e=2&page=',
            'nds': '/nes?tag=&e=7&page=',
            'md': '/nes?tag=&e=3&page=',
            'dos': '/nes?tag=&e=6&page=',
        }
        if platform in url_map:
            target_url = self.host + url_map[platform] + str(pg)
            html = self._request(target_url, headers=self.default_headers)
            if html:
                return self._parse_game_list(html, pg)
        return {'list': [], 'page': pg, 'pagecount': 1}


# ==================== 字母/数字筛选辅助方法 ====================
def _get_chinese_pinyin_initial(chinese_char):
    pinyin_map = {
        '阿': 'A', '啊': 'A', '爱': 'A', '安': 'A', '按': 'A', '暗': 'A', '奥': 'A',
        '八': 'B', '巴': 'B', '把': 'B', '白': 'B', '百': 'B', '班': 'B', '般': 'B', 
        '版': 'B', '办': 'B', '半': 'B', '帮': 'B', '包': 'B', '宝': 'B', '保': 'B',
        '报': 'B', '北': 'B', '被': 'B', '本': 'B', '比': 'B', '必': 'B', '边': 'B',
        '变': 'B', '便': 'B', '别': 'B', '冰': 'B', '并': 'B', '波': 'B', '伯': 'B',
        '博': 'B', '不': 'B', '部': 'B', '吧': 'B', '拜': 'B', '班': 'B', '颁': 'B',
        '才': 'C', '财': 'C', '采': 'C', '彩': 'C', '参': 'C', '残': 'C', '草': 'C',
        '策': 'C', '层': 'C', '曾': 'C', '查': 'C', '产': 'C', '长': 'C', '常': 'C',
        '场': 'C', '唱': 'C', '超': 'C', '朝': 'C', '车': 'C', '陈': 'C', '成': 'C',
        '城': 'C', '程': 'C', '吃': 'C', '持': 'C', '充': 'C', '出': 'C', '初': 'C',
        '除': 'C', '处': 'C', '川': 'C', '传': 'C', '船': 'C', '窗': 'C', '床': 'C',
        '创': 'C', '春': 'C', '此': 'C', '从': 'C', '村': 'C', '存': 'C', '错': 'C',
        '打': 'D', '大': 'D', '代': 'D', '带': 'D', '但': 'D', '当': 'D', '党': 'D',
        '到': 'D', '道': 'D', '得': 'D', '的': 'D', '等': 'D', '邓': 'D', '低': 'D',
        '底': 'D', '地': 'D', '第': 'D', '点': 'D', '电': 'D', '店': 'D', '定': 'D',
        '东': 'D', '冬': 'D', '懂': 'D', '动': 'D', '都': 'D', '读': 'D', '度': 'D',
        '段': 'D', '断': 'D', '队': 'D', '对': 'D', '多': 'D', '董': 'D', '杜': 'D',
        '儿': 'E', '而': 'E', '耳': 'E', '二': 'E', '额': 'E', '俄': 'E', '恩': 'E',
        '发': 'F', '法': 'F', '反': 'F', '方': 'F', '房': 'F', '放': 'F', '非': 'F',
        '飞': 'F', '费': 'F', '分': 'F', '芬': 'F', '丰': 'F', '风': 'F', '冯': 'F',
        '佛': 'F', '夫': 'F', '服': 'F', '福': 'F', '父': 'F', '付': 'F', '负': 'F',
        '富': 'F', '范': 'F', '傅': 'F',
        '改': 'G', '盖': 'G', '干': 'G', '高': 'G', '搞': 'G', '哥': 'G', '歌': 'G',
        '格': 'G', '个': 'G', '给': 'G', '跟': 'G', '更': 'G', '工': 'G', '公': 'G',
        '功': 'G', '共': 'G', '够': 'G', '故': 'G', '顾': 'G', '关': 'G', '观': 'G',
        '管': 'G', '光': 'G', '广': 'G', '归': 'G', '规': 'G', '国': 'G', '果': 'G',
        '过': 'G', '郭': 'G', '龚': 'G',
        '还': 'H', '海': 'H', '含': 'H', '汉': 'H', '好': 'H', '号': 'H', '喝': 'H',
        '和': 'H', '河': 'H', '何': 'H', '合': 'H', '很': 'H', '红': 'H', '后': 'H',
        '胡': 'H', '花': 'H', '话': 'H', '黄': 'H', '回': 'H', '会': 'H', '活': 'H',
        '火': 'H', '或': 'H', '韩': 'H', '郝': 'H',
        '机': 'J', '鸡': 'J', '基': 'J', '及': 'J', '级': 'J', '即': 'J', '己': 'J',
        '几': 'J', '家': 'J', '加': 'J', '佳': 'J', '假': 'J', '间': 'J', '见': 'J',
        '建': 'J', '将': 'J', '江': 'J', '蒋': 'J', '交': 'J', '教': 'J', '叫': 'J',
        '接': 'J', '街': 'J', '节': 'J', '结': 'J', '姐': 'J', '解': 'J', '界': 'J',
        '今': 'J', '金': 'J', '尽': 'J', '进': 'J', '经': 'J', '精': 'J', '景': 'J',
        '净': 'J', '九': 'J', '久': 'J', '就': 'J', '旧': 'J', '局': 'J', '举': 'J',
        '句': 'J', '具': 'J', '俱': 'J', '决': 'J', '觉': 'J', '军': 'J', '开': 'J',
        '看': 'K', '康': 'K', '考': 'K', '科': 'K', '可': 'K', '克': 'K', '刻': 'K',
        '客': 'K', '空': 'K', '孔': 'K', '口': 'K', '哭': 'K', '苦': 'K', '快': 'K',
        '块': 'K', '款': 'K', '狂': 'K', '况': 'K', '困': 'K', '扩': 'K', '柯': 'K',
        '拉': 'L', '来': 'L', '蓝': 'L', '老': 'L', '乐': 'L', '雷': 'L', '类': 'L',
        '冷': 'L', '离': 'L', '李': 'L', '里': 'L', '理': 'L', '力': 'L', '立': 'L',
        '丽': 'L', '利': 'L', '连': 'L', '联': 'L', '脸': 'L', '两': 'L', '亮': 'L',
        '林': 'L', '刘': 'L', '流': 'L', '六': 'L', '龙': 'L', '路': 'L', '旅': 'L',
        '绿': 'L', '乱': 'L', '论': 'L', '罗': 'L', '梁': 'L',
        '妈': 'M', '马': 'M', '吗': 'M', '买': 'M', '满': 'M', '毛': 'M', '么': 'M',
        '没': 'M', '美': 'M', '妹': 'M', '门': 'M', '们': 'M', '梦': 'M', '孟': 'M',
        '迷': 'M', '米': 'M', '面': 'M', '民': 'M', '名': 'M', '明': 'M', '命': 'M',
        '模': 'M', '么': 'M', '没': 'M', '莫': 'M', '木': 'M', '目': 'M', '母': 'M',
        '那': 'N', '男': 'N', '南': 'N', '难': 'N', '脑': 'N', '内': 'N', '能': 'N',
        '你': 'N', '年': 'N', '念': 'N', '娘': 'N', '鸟': 'N', '您': 'N', '牛': 'N',
        '农': 'N', '女': 'N', '暖': 'N', '倪': 'N', '聂': 'N',
        '欧': 'O', '偶': 'O',
        '怕': 'P', '拍': 'P', '排': 'P', '派': 'P', '潘': 'P', '盘': 'P', '旁': 'P',
        '胖': 'P', '跑': 'P', '朋': 'P', '彭': 'P', '朋': 'P', '碰': 'P', '批': 'P',
        '皮': 'P', '片': 'P', '票': 'P', '品': 'P', '平': 'P', '评': 'P', '凭': 'P',
        '苹': 'P', '破': 'P', '普': 'P', '庞': 'P', '裴': 'P',
        '七': 'Q', '期': 'Q', '其': 'Q', '奇': 'Q', '起': 'Q', '气': 'Q', '千': 'Q',
        '前': 'Q', '钱': 'Q', '强': 'Q', '亲': 'Q', '青': 'Q', '清': 'Q', '情': 'Q',
        '请': 'Q', '秋': 'Q', '求': 'Q', '球': 'Q', '区': 'Q', '取': 'Q', '去': 'Q',
        '全': 'Q', '权': 'Q', '却': 'Q', '确': 'Q', '秦': 'Q', '邱': 'Q', '齐': 'Q',
        '然': 'R', '让': 'R', '人': 'R', '日': 'R', '容': 'R', '容': 'R', '如': 'R',
        '入': 'R', '软': 'R', '任': 'R', '阮': 'R', '荣': 'R', '茹': 'R',
        '三': 'S', '散': 'S', '色': 'S', '山': 'S', '上': 'S', '少': 'S', '社': 'S',
        '身': 'S', '深': 'S', '神': 'S', '生': 'S', '声': 'S', '师': 'S', '十': 'S',
        '时': 'S', '实': 'S', '食': 'S', '史': 'S', '使': 'S', '始': 'S', '式': 'S',
        '是': 'S', '事': 'S', '势': 'S', '视': 'S', '试': 'S', '室': 'S', '是': 'S',
        '收': 'S', '手': 'S', '首': 'S', '受': 'S', '书': 'S', '术': 'S', '数': 'S',
        '树': 'S', '双': 'S', '水': 'S', '说': 'S', '司': 'S', '思': 'S', '斯': 'S',
        '四': 'S', '送': 'S', '苏': 'S', '诉': 'S', '速': 'S', '算': 'S', '虽': 'S',
        '随': 'S', '岁': 'S', '孙': 'S', '他': 'S', '它': 'S', '她': 'S', '沈': 'S', '宋': 'S',
        '她': 'T', '他': 'T', '它': 'T', '太': 'T', '谈': 'T', '唐': 'T', '套': 'T',
        '特': 'T', '提': 'T', '题': 'T', '体': 'T', '天': 'T', '田': 'T', '条': 'T',
        '铁': 'T', '听': 'T', '厅': 'T', '通': 'T', '同': 'T', '头': 'T', '投': 'T',
        '透': 'T', '突': 'T', '图': 'T', '土': 'T', '团': 'T', '推': 'T', '退': 'T',
        '脱': 'T', '陶': 'T', '谭': 'T',
        '外': 'W', '完': 'W', '玩': 'W', '晚': 'W', '万': 'W', '王': 'W', '往': 'W',
        '为': 'W', '文': 'W', '问': 'W', '我': 'W', '无': 'W', '五': 'W', '午': 'W',
        '武': 'W', '物': 'W', '务': 'W', '汪': 'W', '魏': 'W', '卫': 'W',
        '西': 'X', '希': 'X', '习': 'X', '系': 'X', '下': 'X', '先': 'X', '现': 'X',
        '相': 'X', '想': 'X', '向': 'X', '像': 'X', '小': 'X', '校': 'X', '笑': 'X',
        '些': 'X', '心': 'X', '新': 'X', '信': 'X', '兴': 'X', '星': 'X', '行': 'X',
        '形': 'X', '幸': 'X', '性': 'X', '休': 'X', '秀': 'X', '须': 'X', '需': 'X',
        '许': 'X', '学': 'X', '雪': 'X', '血': 'X', '寻': 'X', '询': 'X', '徐': 'X', '谢': 'X', '萧': 'X',
        '呀': 'Y', '言': 'Y', '颜': 'Y', '眼': 'Y', '演': 'Y', '验': 'Y', '阳': 'Y',
        '杨': 'Y', '样': 'Y', '要': 'Y', '业': 'Y', '叶': 'Y', '页': 'Y', '夜': 'Y',
        '一': 'Y', '医': 'Y', '依': 'Y', '已': 'Y', '以': 'Y', '意': 'Y', '因': 'Y',
        '阴': 'Y', '音': 'Y', '银': 'Y', '引': 'Y', '印': 'Y', '应': 'Y', '英': 'Y',
        '影': 'Y', '映': 'Y', '永': 'Y', '用': 'Y', '由': 'Y', '有': 'Y', '又': 'Y',
        '于': 'Y', '余': 'Y', '鱼': 'Y', '语': 'Y', '玉': 'Y', '遇': 'Y', '元': 'Y',
        '原': 'Y', '远': 'Y', '院': 'Y', '愿': 'Y', '约': 'Y', '月': 'Y', '乐': 'Y',
        '云': 'Y', '运': 'Y', '袁': 'Y',
        '再': 'Z', '在': 'Z', '咱': 'Z', '早': 'Z', '怎': 'Z', '增': 'Z', '扎': 'Z',
        '摘': 'Z', '张': 'Z', '长': 'Z', '赵': 'Z', '这': 'Z', '真': 'Z', '正': 'Z',
        '之': 'Z', '知': 'Z', '直': 'Z', '只': 'Z', '指': 'Z', '至': 'Z', '志': 'Z',
        '治': 'Z', '中': 'Z', '终': 'Z', '钟': 'Z', '种': 'Z', '周': 'Z', '洲': 'Z',
        '州': 'Z', '朱': 'Z', '诸': 'Z', '主': 'Z', '住': 'Z', '抓': 'Z', '转': 'Z',
        '装': 'Z', '准': 'Z', '子': 'Z', '自': 'Z', '总': 'Z', '走': 'Z', '族': 'Z',
        '组': 'Z', '祖': 'Z', '最': 'Z', '昨': 'Z', '左': 'Z', '作': 'Z', '坐': 'Z',
        '做': 'Z', '郑': 'Z'
    }
    if chinese_char in pinyin_map:
        return pinyin_map[chinese_char]
    if '\u4e00' <= chinese_char <= '\u9fff':
        return 'Z'
    return chinese_char.upper() if chinese_char.isalpha() else '#'


# ==================== 主爬虫类 ====================
# ==================== 网络歌词/封面提供器（移植自 简助手.js） ====================
NET_UA_PC = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
NET_UA_MB = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1'
NET_UA_OK = 'okhttp/3.10.0'
NET_KW_REF = 'http://www.kuwo.cn/'
NET_KG_REF = 'http://m.kugou.com/'
NET_TX_REF = 'https://y.qq.com/'
NET_WY_REF = 'https://music.163.com/'
NET_WY_HOSTS = ['https://music.163.com', 'https://interface.music.163.com', 'https://interface3.music.163.com', 'http://music.163.com']


class NetMusicProvider:
    """按 简助手.js 的接口与算法，从网络获取歌词与封面（JS -> Python 等价移植）"""

    @staticmethod
    def _norm(name):
        s = '' if name is None else str(name)
        s = re.sub(r'[（(【\[].*?[)）】\]]', '', s)
        s = re.sub(r"[\s\-_·、,，.。'\"“”‘’!！?？&+]", '', s)
        return s.lower().strip()

    @staticmethod
    def _strip_tag(s):
        if s is None:
            return ''
        return re.sub(r'</?[^>]+>', '', str(s)).strip()

    @staticmethod
    def _pick(*args):
        for v in args:
            if v is not None and str(v).strip() != '':
                return v
        return ''

    @staticmethod
    def _lrc_time(t):
        try:
            t = float(t)
        except Exception:
            t = 0.0
        if t < 0:
            t = 0.0
        m = int(t // 60)
        sec = t - m * 60
        ss = '%.2f' % sec
        if sec < 10:
            ss = '0' + ss
        return ('%02d' % m) + ':' + ss

    @staticmethod
    def _http_get(url, headers, timeout=15, retry=2, session=None):
        for _ in range(retry + 1):
            try:
                if session is not None:
                    r = session.get(url, headers=headers, timeout=timeout)
                else:
                    r = requests.get(url, headers=headers, timeout=timeout)
                if r is not None and r.status_code == 200:
                    NetMusicProvider._net_ok = getattr(NetMusicProvider, '_net_ok', 0) + 1
                    return r.text
                NetMusicProvider._net_fail = getattr(NetMusicProvider, '_net_fail', 0) + 1
            except Exception:
                NetMusicProvider._net_fail = getattr(NetMusicProvider, '_net_fail', 0) + 1
        data = NetMusicProvider._urllib_fetch(url, headers, timeout)
        if data:
            NetMusicProvider._net_ok = getattr(NetMusicProvider, '_net_ok', 0) + 1
            return data.decode('utf-8', 'replace')
        if url.startswith('https://'):
            data = NetMusicProvider._urllib_fetch('http://' + url[8:], headers, timeout)
            if data:
                NetMusicProvider._net_ok = getattr(NetMusicProvider, '_net_ok', 0) + 1
                return data.decode('utf-8', 'replace')
        return ''

    @staticmethod
    def _urllib_fetch(url, headers=None, timeout=12):
        """标准库兜底通道：宿主里的 requests 残缺、或 Android 上缺 CA 证书导致 HTTPS 校验失败时用它再试一次
        （HTTPS 不校验证书，只用于取封面/歌词这类公开接口）"""
        try:
            import ssl as _ssl
            import urllib.request as _ur
            hdrs = dict(headers or {})
            hdrs.setdefault('User-Agent', NET_UA_PC)
            hdrs.pop('Connection', None)
            req = _ur.Request(url, headers=hdrs)
            ctx = _ssl._create_unverified_context()
            with _ur.urlopen(req, timeout=timeout, context=ctx) as resp:
                data = resp.read()
                enc = (resp.headers.get('Content-Encoding') or '').lower()
                if 'gzip' in enc:
                    import gzip
                    import io as _io
                    data = gzip.GzipFile(fileobj=_io.BytesIO(data)).read()
                elif 'deflate' in enc:
                    import zlib
                    data = zlib.decompress(data, -15)
                return data or b''
        except Exception:
            return b''

    @staticmethod
    def _http_get_bytes(url, headers, timeout=15, retry=1, session=None):
        for _ in range(retry + 1):
            try:
                if session is not None:
                    r = session.get(url, headers=headers, timeout=timeout)
                else:
                    r = requests.get(url, headers=headers, timeout=timeout)
                if r is not None and r.status_code == 200 and r.content:
                    NetMusicProvider._net_ok = getattr(NetMusicProvider, '_net_ok', 0) + 1
                    return r.content
                NetMusicProvider._net_fail = getattr(NetMusicProvider, '_net_fail', 0) + 1
            except Exception:
                NetMusicProvider._net_fail = getattr(NetMusicProvider, '_net_fail', 0) + 1
        data = NetMusicProvider._urllib_fetch(url, headers, timeout)
        if data:
            NetMusicProvider._net_ok = getattr(NetMusicProvider, '_net_ok', 0) + 1
            return data
        if url.startswith('https://'):
            data = NetMusicProvider._urllib_fetch('http://' + url[8:], headers, timeout)
            if data:
                NetMusicProvider._net_ok = getattr(NetMusicProvider, '_net_ok', 0) + 1
                return data
        return b''

    @staticmethod
    def _json_get(url, headers, timeout=15, retry=1, session=None):
        txt = NetMusicProvider._http_get(url, headers, timeout, retry, session)
        if not txt:
            return None
        t = txt.strip().lstrip('\ufeff')
        m = re.match(r'^\s*[\w$.]+\s*\((.*)\)\s*;?\s*$', t, re.S)
        if m:
            t = m.group(1)
        try:
            return json.loads(t)
        except Exception:
            return None

    # ---------- 酷我 Kuwo ----------
    @staticmethod
    def _kw_headers():
        return {'User-Agent': NET_UA_PC, 'Referer': NET_KW_REF,
                'Accept': 'application/json, text/plain, */*', 'Accept-Encoding': 'identity'}

    @staticmethod
    def kw_song(m):
        if not m:
            return None
        rid = str(NetMusicProvider._pick(m.get('rid'), m.get('musicrid'), m.get('MUSICRID'),
                                         m.get('DC_TARGETID'), m.get('id'))).replace('MUSIC_', '')
        name = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('name'), m.get('songname'),
                                                                   m.get('SONGNAME'), m.get('NAME'), m.get('title')))
        if not rid or not name:
            return None
        artist = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('artist'), m.get('ARTIST'),
                                                                    m.get('singername'), m.get('FARTIST')))
        album = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('album'), m.get('ALBUM'), m.get('albumname')))
        pic = NetMusicProvider._pick(m.get('pic'), m.get('albumpic'), m.get('pic120'), m.get('web_albumpic_short'))
        pic = str(pic) if pic else ''
        if pic and not pic.startswith('http'):
            pic = pic.lstrip('/')
            pic = re.sub(r'^120/', '500/', pic)
            pic = 'https://img1.kuwo.cn/star/albumcover/' + pic
        return {'src': 'kw', 'sid': rid, 'name': name, 'artist': artist, 'album': album, 'pic': pic}

    @staticmethod
    def kw_search(wd, session=None):
        if not wd:
            return []
        url = ('https://search.kuwo.cn/r.s?client=kt&all=' + urllib.parse.quote(str(wd)) +
               '&pn=0&rn=30&uid=794762570&ver=kwplayer_ar_9.2.2.1&vipver=1&show_copyright_off=1&newver=1'
               '&ft=music&cluster=0&strategy=2012&encoding=utf8&rformat=json&vermerge=1&mobi=1&issubtitle=1')
        d = NetMusicProvider._json_get(url, NetMusicProvider._kw_headers(), 15, 1, session)
        lst = (d or {}).get('abslist') or []
        out = []
        for m in lst:
            s = NetMusicProvider.kw_song(m)
            if s:
                out.append(s)
        return out

    @staticmethod
    def kw_detail_pic(rid, session=None):
        if not rid:
            return ''
        d = NetMusicProvider._json_get('http://wapi.kuwo.cn/api/www/music/musicInfo?mid=' + str(rid) + '&httpsStatus=1',
                                       NetMusicProvider._kw_headers(), 15, 0, session)
        m = (d or {}).get('data')
        if not m:
            return ''
        s = NetMusicProvider.kw_song(m)
        return (s or {}).get('pic') or ''

    @staticmethod
    def kw_lyric(rid, session=None):
        num = str(rid).replace('MUSIC_', '')
        if not num:
            return ''
        d = NetMusicProvider._json_get('http://wapi.kuwo.cn/openapi/v1/www/lyric/getlyric?musicId=' + num,
                                       NetMusicProvider._kw_headers(), 15, 1, session)
        arr = ((d or {}).get('data') or {}).get('lrclist') or []
        if not arr:
            h = {'User-Agent': NET_UA_MB, 'Referer': 'https://m.kuwo.cn/'}
            d = NetMusicProvider._json_get('https://m.kuwo.cn/newh5/singles/songinfoandlrc?musicId=' + num, h, 15, 1, session)
            arr = ((d or {}).get('data') or {}).get('lrclist') or []
        if not arr:
            return ''
        lines = []
        for l in arr:
            txt = str(l.get('lineLyric') or '').strip()
            if not txt:
                continue
            lines.append('[' + NetMusicProvider._lrc_time(l.get('time')) + ']' + txt)
        return '\n'.join(lines)

    # ---------- 酷狗 Kugou ----------
    @staticmethod
    def _kg_headers():
        return {'User-Agent': NET_UA_MB, 'Referer': NET_KG_REF,
                'Accept': 'application/json, text/plain, */*', 'Accept-Encoding': 'identity'}

    @staticmethod
    def kg_song(m):
        if not m:
            return None
        h = str(NetMusicProvider._pick(m.get('FileHash'), m.get('hash'), m.get('Hash'))).upper()
        name = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('SongName'), m.get('songname'), m.get('song_name')))
        artist = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('SingerName'), m.get('singername'), m.get('author_name')))
        if not name and m.get('filename'):
            parts = str(m.get('filename')).split(' - ')
            if len(parts) >= 2:
                artist = artist or parts[0]
                name = ' - '.join(parts[1:])
            else:
                name = str(m.get('filename'))
        if not artist and m.get('authors'):
            try:
                artist = str(m['authors'][0].get('author_name') or '')
            except Exception:
                pass
        if not h or not name:
            return None
        pic = NetMusicProvider._pick(m.get('Image'), m.get('img'), m.get('album_sizable_cover'), m.get('album_img'))
        if not pic and m.get('trans_param'):
            tp = m['trans_param']
            pic = NetMusicProvider._pick(tp.get('union_cover'), tp.get('album_img'))
        pic = str(pic).replace('{size}', '480') if pic else ''
        album = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('AlbumName'), m.get('album_name'), m.get('remark')))
        return {'src': 'kg', 'sid': h, 'name': name, 'artist': artist, 'album': album, 'pic': pic}

    @staticmethod
    def kg_search(wd, session=None):
        if not wd:
            return []
        url = ('https://songsearch.kugou.com/song_search_v2?keyword=' + urllib.parse.quote(str(wd)) +
               '&page=1&pagesize=30&platform=WebFilter&tag=em&filter=2&iscorrection=1&privilege_filter=0')
        d = NetMusicProvider._json_get(url, NetMusicProvider._kg_headers(), 15, 1, session)
        lst = ((d or {}).get('data') or {}).get('lists') or []
        out = []
        for m in lst:
            s = NetMusicProvider.kg_song(m)
            if s:
                out.append(s)
        return out

    @staticmethod
    def kg_info(h, session=None):
        if not h:
            return None
        d = NetMusicProvider._json_get('http://m.kugou.com/app/i/getSongInfo.php?cmd=playInfo&hash=' + str(h),
                                       NetMusicProvider._kg_headers(), 15, 1, session)
        if not d:
            return None
        return {'name': NetMusicProvider._strip_tag(NetMusicProvider._pick(d.get('songName'))),
                'artist': NetMusicProvider._strip_tag(NetMusicProvider._pick(d.get('choricSinger'), d.get('author_name'))),
                'album': NetMusicProvider._strip_tag(NetMusicProvider._pick(d.get('albumName'), d.get('album_name'))),
                'pic': str(NetMusicProvider._pick(d.get('imgUrl'), d.get('album_img'))).replace('{size}', '480')}

    @staticmethod
    def kg_lyric(h, session=None):
        if not h:
            return ''
        d = NetMusicProvider._json_get('https://krcs.kugou.com/search?ver=1&man=yes&client=mobi&keyword=&duration=&hash=' + str(h),
                                       NetMusicProvider._kg_headers(), 15, 1, session)
        cands = (d or {}).get('candidates') or []
        if not cands:
            return ''
        c = cands[0]
        akey = urllib.parse.quote(str(c.get('accesskey') or ''))
        dl = NetMusicProvider._json_get('https://krcs.kugou.com/download?ver=1&client=mobi&id=' + str(c.get('id')) +
                                        '&accesskey=' + akey + '&fmt=lrc&charset=utf8',
                                        NetMusicProvider._kg_headers(), 15, 1, session)
        content = (dl or {}).get('content')
        if content:
            try:
                return base64.b64decode(content).decode('utf-8', errors='ignore')
            except Exception:
                return ''
        return ''

    # ---------- QQ音乐 ----------
    @staticmethod
    def _tx_headers():
        return {'User-Agent': NET_UA_PC, 'Referer': NET_TX_REF,
                'Accept': 'application/json, text/plain, */*', 'Accept-Encoding': 'identity'}

    @staticmethod
    def tx_api(req_obj, session=None):
        body = dict(req_obj)
        body['comm'] = {'ct': 24, 'cv': 0, 'format': 'json', 'uin': '0', 'platform': 'yqq.json'}
        q = urllib.parse.quote(json.dumps(body, ensure_ascii=False))
        urls = ['https://u.y.qq.com/cgi-bin/musicu.fcg?data=' + q, 'http://u.y.qq.com/cgi-bin/musicu.fcg?data=' + q]
        for u in urls:
            d = NetMusicProvider._json_get(u, NetMusicProvider._tx_headers(), 15, 0, session)
            if d and ('req_0' in d or 'req_1' in d or 'req_2' in d):
                return d
            if d and d.get('code') == 0:
                return d
        return None

    @staticmethod
    def tx_pic(album_mid):
        return ('https://y.gtimg.cn/music/photo_new/T002R300x300M000' + str(album_mid) + '.jpg') if album_mid else ''

    @staticmethod
    def tx_song(m):
        if not m:
            return None
        mid = str(NetMusicProvider._pick(m.get('songmid'), m.get('mid'), m.get('songMid')))
        id0 = str(NetMusicProvider._pick(m.get('songid'), m.get('songId'), m.get('id')))
        name = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('songname'), m.get('name'), m.get('title')))
        if not name:
            return None
        artist = ''
        if m.get('singer'):
            try:
                artist = '/'.join([str(s.get('name', '')) for s in m['singer']])
            except Exception:
                artist = ''
        artist = NetMusicProvider._strip_tag(NetMusicProvider._pick(artist, m.get('singerName')))
        album_mid = str(NetMusicProvider._pick(m.get('albummid'), m.get('albumMid')))
        album_raw = m.get('album') if isinstance(m.get('album'), dict) else None
        album = NetMusicProvider._strip_tag(NetMusicProvider._pick(m.get('albumname'),
                                                                   (album_raw or {}).get('name'), m.get('albumName')))
        sid = mid or id0
        if not sid:
            return None
        return {'src': 'tx', 'sid': sid, 'mid': mid, 'name': name, 'artist': artist,
                'album': album, 'pic': NetMusicProvider.tx_pic(album_mid)}

    @staticmethod
    def tx_search(wd, session=None):
        if not wd:
            return []
        url = 'https://c.y.qq.com/soso/fcgi-bin/search_for_qq_cp?w=' + urllib.parse.quote(str(wd)) + '&format=json&n=30&p=1'
        d = NetMusicProvider._json_get(url, NetMusicProvider._tx_headers(), 15, 1, session)
        lst = (((d or {}).get('data') or {}).get('song') or {}).get('list') or []
        out = []
        for m in lst:
            s = NetMusicProvider.tx_song(m)
            if s:
                out.append(s)
        return out

    @staticmethod
    def tx_lyric(mid, session=None):
        if not mid:
            return ''
        d = NetMusicProvider.tx_api({'req_2': {'module': 'music.musichallSong.PlayLyricInfo',
                                               'method': 'GetPlayLyricInfo',
                                               'param': {'songMID': mid, 'songID': 0, 'format': 1}}}, session)
        dd = ((d or {}).get('req_2') or {}).get('data') or {}
        lyr = dd.get('lyric')
        if lyr:
            try:
                return base64.b64decode(lyr).decode('utf-8', errors='ignore')
            except Exception:
                return ''
        return ''

    # ---------- 网易云 ----------
    @staticmethod
    def _wy_headers():
        return {'User-Agent': NET_UA_PC, 'Referer': NET_WY_REF,
                'Accept': 'application/json, text/plain, */*', 'Accept-Encoding': 'identity'}

    @staticmethod
    def wy_get(url, tries=3, fast=False, session=None):
        path = str(url)
        m = re.match(r'^https?://[^/]+(/.*)$', path)
        if m:
            path = m.group(1)
        for i in range(max(1, tries)):
            host = NET_WY_HOSTS[i % len(NET_WY_HOSTS)]
            d = NetMusicProvider._json_get(host + path, NetMusicProvider._wy_headers(),
                                           2500 if fast else 12000, 0, session)
            if d:
                return d
        return None

    @staticmethod
    def wy_song(t):
        if not t:
            return None
        sid = str(NetMusicProvider._pick(t.get('id'), t.get('songId')))
        name = NetMusicProvider._strip_tag(NetMusicProvider._pick(t.get('name'), t.get('songName')))
        if not sid or not name:
            return None
        artist = ''
        ar = t.get('ar') or t.get('artists') or t.get('singer')
        if ar:
            try:
                artist = '/'.join([str(a.get('name', '')) for a in ar])
            except Exception:
                artist = ''
        al = t.get('al') or t.get('album') or {}
        if not isinstance(al, dict):
            al = {}
        album = NetMusicProvider._strip_tag(NetMusicProvider._pick(al.get('name'), t.get('albumName')))
        pic = str(NetMusicProvider._pick(al.get('picUrl'), t.get('picUrl')) or '')
        return {'src': 'wy', 'sid': sid, 'name': name, 'artist': artist, 'album': album, 'pic': pic}

    @staticmethod
    def wy_search(wd, session=None):
        if not wd:
            return []
        url = 'https://music.163.com/api/search/get?s=' + urllib.parse.quote(str(wd)) + '&type=1&limit=10&offset=0'
        d = NetMusicProvider.wy_get(url, 3, True, session)
        lst = ((d or {}).get('result') or {}).get('songs') or []
        out = []
        for t in lst:
            s = NetMusicProvider.wy_song(t)
            if s:
                out.append(s)
        return out

    @staticmethod
    def wy_lyric(sid, session=None):
        if not sid:
            return ''
        d = NetMusicProvider.wy_get('https://music.163.com/api/song/lyric?id=' + str(sid) + '&lv=1&kv=1&tv=-1',
                                    3, False, session)
        return str(((d or {}).get('lrc') or {}).get('lyric') or '')

    # ---------- 匹配（按 简助手.js kwMatch / kgMatch 的评分规则） ----------
    @staticmethod
    def match_kw(title, artist, session=None):
        title = str(title or '').strip()
        artist = str(artist or '').strip()
        if not title:
            return None
        tries = []
        if artist:
            tries.append(title + ' ' + artist.split('/')[0])
        tries.append(title)
        nt = NetMusicProvider._norm(title)
        na = NetMusicProvider._norm(artist.split('/')[0] if artist else '')
        best = None
        best_score = 0
        for kw in tries:
            for s in NetMusicProvider.kw_search(kw, session):
                nt2 = NetMusicProvider._norm(s['name'])
                na2 = NetMusicProvider._norm(s['artist'])
                if nt2 == nt:
                    sc = 60
                elif nt and (nt in nt2 or nt2 in nt):
                    sc = 35
                else:
                    continue
                if na and na2 and (na in na2 or na2 in na):
                    sc += 40
                if sc > best_score:
                    best_score = sc
                    best = s
            if best_score >= 90:
                break
        return best

    @staticmethod
    def match_kg(title, artist, session=None):
        title = str(title or '').strip()
        artist = str(artist or '').strip()
        if not title:
            return None
        wd = title + (' ' + artist.split('/')[0] if artist else '')
        nt = NetMusicProvider._norm(title)
        na = NetMusicProvider._norm(artist.split('/')[0] if artist else '')
        for s in NetMusicProvider.kg_search(wd, session):
            nt2 = NetMusicProvider._norm(s['name'])
            if nt2 != nt and nt not in nt2:
                continue
            if na and na not in NetMusicProvider._norm(s['artist']):
                continue
            return s
        return None

    @staticmethod
    def match_wy(title, artist, session=None):
        title = str(title or '').strip()
        artist = str(artist or '').strip()
        if not title:
            return None
        nt = NetMusicProvider._norm(title)
        na = NetMusicProvider._norm(artist.split('/')[0] if artist else '')
        wd = title + (' ' + artist.split('/')[0] if artist else '')
        for s in NetMusicProvider.wy_search(wd, session):
            nt2 = NetMusicProvider._norm(s['name'])
            if nt2 != nt and nt not in nt2:
                continue
            if na and na not in NetMusicProvider._norm(s['artist']):
                continue
            return s
        return None

    # ---------- 对外：歌词（酷我 -> 酷狗 -> QQ -> 网易云，等同 简助手.js lyric() 的顺序） ----------
    @staticmethod
    def fetch_lyrics(title, artist, session=None, log=None):
        title = str(title or '').strip()
        artist = str(artist or '').strip()
        if not title:
            return ''
        try:
            s = NetMusicProvider.match_kw(title, artist, session)
            if s:
                lrc = NetMusicProvider.kw_lyric(s['sid'], session)
                if lrc:
                    return lrc
        except Exception as e:
            if log:
                log('⚠️ 酷我歌词失败: %s' % e)
        try:
            s = NetMusicProvider.match_kg(title, artist, session)
            if s:
                lrc = NetMusicProvider.kg_lyric(s['sid'], session)
                if lrc:
                    return lrc
        except Exception as e:
            if log:
                log('⚠️ 酷狗歌词失败: %s' % e)
        try:
            wd = title + (' ' + artist.split('/')[0] if artist else '')
            for s in NetMusicProvider.tx_search(wd, session):
                lrc = NetMusicProvider.tx_lyric(s['sid'], session)
                if lrc:
                    return lrc
                break
        except Exception as e:
            if log:
                log('⚠️ QQ歌词失败: %s' % e)
        try:
            s = NetMusicProvider.match_wy(title, artist, session)
            if s:
                lrc = NetMusicProvider.wy_lyric(s['sid'], session)
                if lrc:
                    return lrc
        except Exception as e:
            if log:
                log('⚠️ 网易云歌词失败: %s' % e)
        return ''

    # ---------- 对外：封面候选（酷我 -> 酷狗 -> QQ -> 网易云，等同 简助手.js resolvePic 的顺序） ----------
    @staticmethod
    def _referer_for_url(url):
        u = str(url or '').lower()
        if 'kuwo' in u or 'kwcdn' in u:
            return NET_KW_REF
        if 'kugou' in u:
            return NET_KG_REF
        if 'gtimg' in u or 'qq.com' in u:
            return NET_TX_REF
        if '126.net' in u or 'music.163' in u or '163.com' in u:
            return NET_WY_REF
        return NET_KW_REF

    @staticmethod
    def _is_image_bytes(data):
        """判断下载结果是否真的是图片，避免把防盗链返回的 HTML/文本当作封面写入"""
        if not data:
            return False
        head = bytes(data[:16])
        if head.startswith(b'\xff\xd8\xff'):
            return True
        if head.startswith(b'\x89PNG\r\n\x1a\n'):
            return True
        if head.startswith(b'GIF8'):
            return True
        if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
            return True
        if head.startswith(b'BM'):
            return True
        if head[4:8] == b'ftyp':
            return True
        return False

    @staticmethod
    def fetch_cover_candidates(title, artist, session=None, log=None):
        """收集封面候选 URL（含每个来源应有的 Referer），逐个下载校验，避免单个来源失效就无封面"""
        title = str(title or '').strip()
        artist = str(artist or '').strip()
        out = []
        seen = set()
        NetMusicProvider._cover_sources_err = 0
        NetMusicProvider._net_ok = 0
        NetMusicProvider._net_fail = 0

        def bad():
            NetMusicProvider._cover_sources_err = getattr(NetMusicProvider, '_cover_sources_err', 0) + 1

        def add(url):
            url = str(url or '').strip()
            if url and url not in seen:
                seen.add(url)
                out.append({'url': url, 'referer': NetMusicProvider._referer_for_url(url)})

        try:
            s = NetMusicProvider.match_kw(title, artist, session)
            if s:
                add(s.get('pic'))
                if not s.get('pic'):
                    add(NetMusicProvider.kw_detail_pic(s['sid'], session))
        except Exception as e:
            bad()
            if log:
                log('⚠️ 酷我封面失败: %s' % e)
        try:
            s = NetMusicProvider.match_kg(title, artist, session)
            if s:
                add(s.get('pic'))
                if not s.get('pic'):
                    info = NetMusicProvider.kg_info(s['sid'], session)
                    if info:
                        add(info.get('pic'))
        except Exception as e:
            bad()
            if log:
                log('⚠️ 酷狗封面失败: %s' % e)
        try:
            wd = title + (' ' + artist.split('/')[0] if artist else '')
            for s in NetMusicProvider.tx_search(wd, session)[:5]:
                add(s.get('pic'))
        except Exception as e:
            bad()
            if log:
                log('⚠️ QQ封面失败: %s' % e)
        try:
            s = NetMusicProvider.match_wy(title, artist, session)
            if s:
                add(s.get('pic'))
        except Exception as e:
            bad()
            if log:
                log('⚠️ 网易云封面失败: %s' % e)
        wd2 = (title + (' ' + artist.split('/')[0] if artist else '')).strip()
        if not out:
            try:
                for mid in NetMusicProvider.tx_soso_albummids(wd2, session)[:5]:
                    add('https://y.gtimg.cn/music/photo_new/T002R300x300M000%s.jpg' % mid)
            except Exception as e:
                if log:
                    log('⚠️ QQ备选封面失败: %s' % e)
        if not out:
            try:
                for pic in NetMusicProvider.wy_search_pics(title, artist, session):
                    add(pic)
            except Exception as e:
                if log:
                    log('⚠️ 网易云备选封面失败: %s' % e)
        return out

    @staticmethod
    def tx_soso_albummids(keyword, session=None):
        """备选来源：QQ 老搜索接口取专辑 mid（拼 y.gtimg.cn 封面）"""
        if not keyword:
            return []
        try:
            url = ('https://c.y.qq.com/soso/fcgi-bin/client_search_cp?format=json&p=1&n=5&w=' +
                   urllib.parse.quote(str(keyword)))
            d = NetMusicProvider._json_get(url, {'User-Agent': NET_UA_PC, 'Referer': NET_TX_REF,
                                                 'Accept': 'application/json, text/plain, */*',
                                                 'Accept-Encoding': 'identity'}, 12, 1, session)
            out = []
            for s in (((d or {}).get('data') or {}).get('song') or {}).get('list', []) or []:
                mid = str(s.get('albummid') or '').strip()
                if mid and mid not in out:
                    out.append(mid)
            return out
        except Exception:
            return []

    @staticmethod
    def wy_search_pics(title, artist='', session=None):
        """备选来源：网易云搜索 -> 歌曲详情里的专辑封面 picUrl"""
        if not title:
            return []
        try:
            kw = (str(title) + (' ' + str(artist).split('/')[0] if artist else '')).strip()
            url = 'https://music.163.com/api/search/get/web?s=' + urllib.parse.quote(kw) + '&type=1&limit=3'
            d = NetMusicProvider._json_get(url, {'User-Agent': NET_UA_PC, 'Referer': NET_WY_REF,
                                                'Accept': 'application/json, text/plain, */*',
                                                'Accept-Encoding': 'identity'}, 12, 1, session)
            ids = []
            for s in (((d or {}).get('result') or {}).get('songs', []) or []):
                sid = s.get('id')
                if sid:
                    ids.append(int(sid))
            pics = []
            for sid in ids[:3]:
                d2 = NetMusicProvider._json_get('https://music.163.com/api/song/detail?ids=[%d]' % sid,
                                                {'User-Agent': NET_UA_PC, 'Referer': NET_WY_REF,
                                                 'Accept': 'application/json, text/plain, */*',
                                                 'Accept-Encoding': 'identity'}, 12, 1, session)
                for s2 in ((d2 or {}).get('songs', []) or []):
                    pic = str((s2.get('album') or {}).get('picUrl') or '').strip()
                    if pic and pic not in pics:
                        pics.append(pic)
            return pics
        except Exception:
            return []

    @staticmethod
    def fetch_cover(title, artist, session=None, log=None):
        cands = NetMusicProvider.fetch_cover_candidates(title, artist, session, log)
        return cands[0]['url'] if cands else ''


class Spider(Spider):
    def getName(self):
        return "本地资源管理"
    
    def init(self, extend=""):
        super().init(extend)
        
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1"
        }
        
        self.root_paths = ROOT_PATHS
        self.path_to_chinese = PATH_TO_CHINESE
        
        self.online_live_sources = ONLINE_LIVE_SOURCES
        self.live_category_id = LIVE_CATEGORY_ID
        self.live_category_name = LIVE_CATEGORY_NAME
        self.live_cache = {}
        self.live_cache_time = {}
        self.live_cache_duration = LIVE_CACHE_DURATION
        
        self.radio_cache = {}
        self.radio_cache_time = {}
        
        self.common_headers_list = COMMON_HEADERS_LIST
        self.domain_specific_headers = DOMAIN_SPECIFIC_HEADERS
        self.successful_headers_cache = {}
        
        self.default_colors = [
            "#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", 
            "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"
        ]
        
        self.media_exts = ['mp4', 'mkv', 'avi', 'rmvb', 'mov', 'wmv', 'flv', 'm4v', 'ts', 'm3u8']
        self.audio_exts = ['mp3', 'm4a', 'aac', 'flac', 'wav', 'ogg', 'wma', 'ape', 'm4b', 'm4p', 'opus']
        self.image_exts = ['jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'ico', 'svg', 'heic', 'heif']
        self.list_exts = ['m3u', 'txt', 'json', 'm3u8']
        self.lrc_exts = ['lrc', 'krc', 'qrc', 'yrc', 'trc']
        self.db_exts = ['db', 'sqlite', 'sqlite3', 'db3']
        self.magnet_exts = ['magnets', 'magnet', 'bt', 'torrent', 'mgt', 'xlsx', 'xls', 'csv']
        self.code_exts = ['php', 'py', 'js', 'css', 'html', 'htm', 'xml', 'sh', 'bash']
        self.archive_exts = ['zip', 'rar', '7z', 'tar', 'gz', 'bz2', 'xz']
        self.comic_exts = ['pdf', 'epub']
        
        self.common_cover_names = ['cover', 'folder', 'album', 'front', 'back', 'disc', 'cd', '封面', '专辑', '文件夹']
        
        self.max_audio_per_scan = 5000
        self.audio_scan_timeout = 10
        self.enable_online_lyrics = True
        self.enable_online_poster = True
        self.enable_online_cover = True
        self.cover_net_retry_interval = 20 * 60
        self.cover_net_retry_max = 6 * 3600
        self.cover_list_inline_limit = 12
        self.cover_list_window_seconds = 5
        self._cover_online_window = 0
        self._cover_online_count = 0
        self._cover_bg_pending = set()
        self.audio_cache_duration = 3600
        
        self.QQ_OFFICIAL_SEARCH = "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg"
        self.QQ_OFFICIAL_LYRIC = "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg"
        
        self.audio_list_cache = {}
        self.audio_list_cache_time = {}
        self.network_lyrics_cache = {}
        self.network_cover_cache = {}
        self.song_info_cache = {}
        
        self.audio_cover_cache = {}
        self.cover_loading = {}
        
        self.video_cache = {}
        self.video_cache_time = {}
        
        self.dir_cache = {}
        self.dir_cache_time = {}
        
        self.debug_mode = False
        
        self.priority_audio_dirs = [
            '/storage/emulated/0/Music/',
            '/storage/emulated/0/Download/KuwoMusic/music/',
            '/storage/emulated/0/netease/cloudmusic/Music/',
            '/storage/emulated/0/qqmusic/song/',
            '/storage/emulated/0/MIUI/music/',
            '/storage/emulated/0/Download/',
        ]
        
        self.live_keywords = ['cctv', '卫视', '频道', '直播', '电视台', 'iptv', 'm3u8', 'live', '咪咕', '央卫', '香港', '台湾', '澳门', '体育', '新闻', '音乐', '综合', '抖音', 'douyin', 'video']
        self.novel_keywords = ['第', '章', '节', '卷', '部', '篇', '集', '小说', '故事', '作者']
        
        self.DEFAULT_AUDIO_ICON = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI5NiIgaGVpZ2h0PSI5NiIgdmlld0JveD0iMCAwIDk2IDk2Ij48cmVjdCB3aWR0aD0iOTYiIGhlaWdodD0iOTYiIGZpbGw9IiM1NTU1NTUiLz48dGV4dCB4PSI0OCIgeT0iNjAiIGZvbnQtc2l6ZT0iNDAiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGZpbGw9IndoaXRlIiBmb250LWZhbWlseT0iQXJpYWwiPsKbPC90ZXh0Pjwvc3ZnPg=="
        
        self.file_icons = {
            'folder': 'https://img2.baidu.com/it/u=551272933,781657751&fm=253&fmt=auto&app=138&f=PNG?w=607&h=457',
            'video': 'https://img0.baidu.com/it/u=3801173794,2209343305&fm=253&fmt=auto&app=138&f=PNG?w=500&h=500',
            'video_playlist': 'http://img1.baidu.com/it/u=3509053159,582518618&fm=253&fmt=auto&app=138&f=PNG?w=500&h=500',
            'audio': self.DEFAULT_AUDIO_ICON,
            'audio_playlist': self.DEFAULT_AUDIO_ICON,
            'image': 'https://img.icons8.com/color/96/000000/image.png',
            'image_playlist': 'https://img.icons8.com/color/96/000000/image-gallery.png',
            'list': 'https://img.icons8.com/color/96/000000/list.png',
            'lrc': 'https://t9.baidu.com/it/u=1923945905,2024042027&fm=193',
            'database': 'https://5b0988e595225.cdn.sohucs.com/images/20190606/35b66fe2e2594fc2b7a5aeaa906d00c9.jpeg',
            'magnet': 'https://photo.xunpic.cn/xt/xiaoniu/00/03/28/pic-32864-E273D26F.png',
            'novel': 'https://5b0988e595225.cdn.sohucs.com/images/20191023/f3822273b017433a90e0ce2e179ec67a.png',
            'text': 'https://t8.baidu.com/it/u=511342002,1512031195&fm=193',
            'file': 'https://img2.baidu.com/it/u=607078189,89725949&fm=253&fmt=auto&app=138&f=PNG?w=558&h=500',
            'json': 'https://pic.cr173.com/up/2016-2/2016218111636.png',
            'music_note': self.DEFAULT_AUDIO_ICON,
            'lyrics': 'https://img.icons8.com/color/96/000000/audio-file.png',
            'cd': 'https://img.icons8.com/color/96/compact-disc.png',
            'song': 'https://img.icons8.com/color/96/song.png',
            'php': 'https://i-blog.csdnimg.cn/blog_migrate/8a0c9cc3844c9496e4ab5a0b525d1ecd.png',
            'python': 'https://img.php.cn/upload/article/000/000/007/e67e7cb33996074462cde1f541c19ab1.png',
            'zip': 'https://bkimg.cdn.bcebos.com/pic/9f2f070828381f3039c1fd27ac014c086f06f060',
            'archive': 'https://img.icons8.com/color/96/archive.png',
            'rar': 'https://bkimg.cdn.bcebos.com/pic/0b46f21fbe096b6300b323f204338744eaf8acee',
            'web': 'https://gd-hbimg.huaban.com/3f3cb2cb947738ed0476579cea4ed04e5e890d483fda-nUc1pe_fw658',
        }
        
        self.TRANSPARENT_GIF = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'
        
        self.V_DIR_PREFIX = 'vdir://'
        self.V_ITEM_PREFIX = 'vitem://'
        self.URL_B64U_PREFIX = 'b64u://'
        self.V_ALL_PREFIX = 'vall://'
        self.A_ALL_PREFIX = 'aall://'
        self.FOLDER_PREFIX = 'folder://'
        self.LIST_PREFIX = 'list://'
        self.PICS_PREFIX = 'pics://'
        self.MP3_PREFIX = 'mp3://'
        self.CAMERA_ALL_PREFIX = 'camall://'
        self.MAGNET_PREFIX = 'magnet://'
        self.LIVE_PREFIX = 'live://'
        self.NOVEL_PREFIX = 'novel://'
        self.TEXT_PREFIX = 'text://'
        self.WEBVIEW_PREFIX = 'webview://'
        self.DB_DIR_PREFIX = 'dbfolder://'
        self.DB_ENTRY_PREFIX = 'dbentry://'
        self.DB_MORE_PREFIX = 'dbmore://'
        self.DB_CAT_PREFIX = 'dbcat://'
        self.db_grid_limit = 50
        # 2026-11-02：db/json 不再铺「分类」格子。分类格子会挤在视频最上面、点进去又没有内容，
        # 用户要求去掉；文件里没有分类的文件本来就不受影响。要恢复分类层把这里改回 True。
        self.db_category_layer = False

        # 2026-11-02：磁力/电驴文件改成和 db/json 一样 —— 点开就是链接网格，50 条一页
        self.MAGNET_ENTRY_PREFIX = 'magnetlink://'
        self.MAGNET_MORE_PREFIX = 'magnetmore://'
        self.magnet_grid_limit = 50
        # 2026-11-02：txt / m3u 本地直播文件也走网格 —— 有分组先出分类，进分类看频道，点频道播放
        self.LIVE_CAT_PREFIX = 'livecat://'
        self.LIVE_CH_PREFIX = 'livech://'
        self.LIVE_MORE_PREFIX = 'livemore://'
        self.live_grid_limit = 50

        self.lrc_cache = {}
        self.m3u8_cache = {}
        self.db_reader = DatabaseReader()
        self.poster_cache = {}
        self.word_lyrics_cache = {}
        self.novel_path_cache = {}
        self.novel_chapters_cache = {}
        self.current_novel = {'encoded_path': None, 'file_path': None, 'chapters': []}
        
        self.preload_executor = ThreadPoolExecutor(max_workers=5, thread_name_prefix="CoverPreload")
        
        self.session = requests.Session()
        retries = Retry(total=2, backoff_factor=0.5)
        adapter = HTTPAdapter(max_retries=retries)
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)
        
        self._init_cache_dirs()
        self._init_comic_dirs()
        
        # 短视频API列表
        self.short_video_apis = [
            {"name": "🎬 小姐姐1", "url": "http://av.npcq.cn/pc.php"},
            {"name": "🎬 小姐姐2", "url": "https://diskgirl.com/get/get2.php"},
            {"name": "🎬 小姐姐3", "url": "https://www.xiaolufx.net/suiji/video.php?_t="},
            {"name": "🎬 小姐姐4", "url": "https://www.cunshao.com/666666/api/web.php"},
            {"name": "🎬 小姐姐5", "url": "http://api.yujn.cn/api/zzxjj.php"},
            {"name": "🎬 小姐姐6", "url": "https://www.cunshao.com/666666/api/pc.php"},
            {"name": "🎬 小姐姐7", "url": "https://v.api.aa1.cn/api/api-dy-girl/index.php?aa1=ajdu987hrjfw"},
            {"name": "🎬小姐姐8", "url": "https://api.ksse.cn/API/sp/sjxjj2.php"},
            {"name": "🎬小姐姐9", "url": "https://api.ksse.cn/API/sp/bs.php"},
            {"name": "🎬随机慢摇视频", "url": "https://api.bi71t5.cn/api/my.php"},
            {"name": "🎬 少妇视频", "url": "http://v.nrzj.vip/video.php?_t=0.9"},
            {"name": "🎬 高质量小姐姐", "url": "http://api.tinise.cn/api/xjjsp"},
            {"name": "🎬 抖音小姐姐", "url": "http://api.qemao.com/api/douyin/"},
            {"name": "🎬 完美身材", "url": "http://api.yujn.cn/api/wmsc.php?type=video"},
            {"name": "🎬 快手变装", "url": "http://api.yujn.cn/api/ksbianzhuang.php?type=video"},
            {"name": "🎬 抖音变装", "url": "http://api.yujn.cn/api/bianzhuang.php?"},
            {"name": "🤍 白丝视频", "url": "http://api.yujn.cn/api/baisis.php?type=video"},
            {"name": "👗 美女穿搭", "url": "http://api.yujn.cn/api/chuanda.php?type=video"},
            {"name": "🎲 随机小姐姐", "url": "http://api.yujn.cn/api/xjj.php?type=video"},
            {"name": "🖤 黑丝视频", "url": "http://api.yujn.cn/api/heisis.php?type=video"},
            {"name": "🎓 女大学生", "url": "https://api.yujn.cn/api/nvda.php?type=video"},
            {"name": "👁️ 抖音瞳瞳", "url": "https://api.yujn.cn/api/tongtong.php?type=video"},
            {"name": "💃 丝滑舞蹈", "url": "http://api.yujn.cn/api/shwd.php?type=video"},
            {"name": "🏮 古风类", "url": "http://api.yujn.cn/api/hanfu.php?type=video"},
            {"name": "🎧 慢摇系列", "url": "http://api.yujn.cn/api/manyao.php?type=video"},
            {"name": "👙 吊带系列", "url": "http://api.yujn.cn/api/diaodai.php?type=video"},
            {"name": "🌸 清纯系列", "url": "http://api.yujn.cn/api/qingchun.php?type=video"},
            {"name": "🎮 COS系列", "url": "http://api.yujn.cn/api/COS.php?type=video"},
            {"name": "🎀 萝莉系列", "url": "http://api.yujn.cn/api/luoli.php?type=video"},
            {"name": "🍬 甜妹系列", "url": "http://api.yujn.cn/api/tianmei.php?type=video"},
        ]
        
        self.video_cover_apis = [
            "https://api.71xk.com/api/picture/v1",
            "https://api.6045833.xyz/wsmeinv",
            "https://api.eyabc.cn/api/picture/beauty",
            "http://api.lbbb.cc/api/baisi",
            "http://api.lbbb.cc/api/heisi",
        ]
        
        self.cached_radio_ids = set()
        self._load_cached_radio_ids()
        
        self.gallery_apis = [
            {"name": "🎨 图源B", "url": "https://api-v2.cenguigui.cn/api/meizi/", "type": "random"},
            {"name": "🎨 图源C", "url": "https://api.bi71t5.cn/api/hs.php", "type": "random"},
            {"name": "🎨 图源D", "url": "http://api.iappht.vip/api/suijixiaojiejietupian", "type": "random"},
            {"name": "🎨 图源E", "url": "https://sucyan.top/api/tupian/jk.php", "type": "random"},
            {"name": "🎨 图源F", "url": "https://a.aa.cab/mn2.api", "type": "random"},
            {"name": "🎨 图源G", "url": "https://a.aa.cab/mn.api", "type": "random"},
            {"name": "🎨 图源H", "url": "https://a.aa.cab/cos.api", "type": "random"},
            {"name": "🎨 图源I", "url": "https://api.71xk.com/api/picture/v1", "type": "random"},
            {"name": "🎨 图源J", "url": "https://api.6045833.xyz/wsbizhi", "type": "random"},
            {"name": "🎨 图源k", "url": "http://api.lbbb.cc/api/heisi?r={time}", "type": "random"},
            {"name": "🎨 图源l", "url": "https://pic.ltywl.top/mn/pe.php?r={time}", "type": "random"},
            {"name": "🎨 图源m", "url": "https://api.6045833.xyz/meinv?r={time}", "type": "random"},
            {"name": "🎨 图源n", "url": "https://pic.ltywl.top/mn/api.php?r={time}", "type": "random"},
            {"name": "👗 丝袜美女", "url": "https://api.6045833.xyz/wsmeinv", "type": "random"},
            {"name": "🎀美女图片", "url": "http://ryapi.sbs/API/beauty.php", "type": "random"},
            {"name": "🌸 唯美图片", "url": "https://api-v2.cenguigui.cn/api/meizi/", "type": "random"},
            {"name": "🖼️ 漫画图库", "url": "https://pic.ltywl.top/mn/pe.php", "type": "random"},
            {"name": "🤍 白丝系列", "url": "http://api.lbbb.cc/api/baisi", "type": "random"},
            {"name": "🖤 黑丝系列", "url": "http://api.lbbb.cc/api/heisi", "type": "random"},
            {"name": "🎇桌面壁纸", "url": "https://api.xunjinlu.fun/api/img/index.php", "type": "random"},
            {"name": "🎊二次元", "url": "https://api.suyanw.cn/api/comic3.php", "type": "random"},
            {"name": "🌁简单壁纸", "url": "https://apis.uctb.cn/api/Moments", "type": "random"},
            {"name": "🦺东篱随机壁纸", "url": "https://tu.ltyuanfang.cn/api/fengjing.php", "type": "random"},
            {"name": "🌁多多壁纸", "url": "https://yydsys.top/bg.php", "type": "random"},
            {"name": "🌅必应每日一图", "url": "https://bing.img.run/rand.php", "type": "random"},
        ]
        
        self.game_hall = GameHall()
        self.web_action_browser = WebActionBrowser()
        
        self.delete_mode_enabled = False
        self.delete_mode_dir = None
        self._pending_return_dir = None
        self._current_page = 1
        
        self.select_mode_enabled = False
        self.select_mode_dir = None
        self.selected_items = []
        self.current_select_index = 0
        self.copy_buffer = None
        self.pending_rename_path = None
        self.pending_rename_is_dir = False
        
        self._current_filter_key = None
        
        self.click_count = {}
        self.click_timer = {}
        
        self.trash_dir = '/storage/emulated/0/tmp/trash/'
        os.makedirs(self.trash_dir, exist_ok=True)
        self.delete_icon = "https://img.icons8.com/color/96/000000/delete-forever.png"
        self.select_icon = "https://img.icons8.com/color/96/000000/checked-checkbox.png"
    
    def _init_cache_dirs(self):
        try:
            tmp_dir = '/storage/emulated/0/tmp/'
            os.makedirs(tmp_dir, exist_ok=True)
            os.makedirs(COVER_CACHE_DIR, exist_ok=True)
            os.makedirs(LYRICS_CACHE_DIR, exist_ok=True)
            os.makedirs(RADIO_COVER_CACHE_DIR, exist_ok=True)
            nomedia_dirs = [tmp_dir, COVER_CACHE_DIR, LYRICS_CACHE_DIR, RADIO_COVER_CACHE_DIR,
                            getattr(self, 'trash_dir', '/storage/emulated/0/tmp/trash/')]
            for dir_path in nomedia_dirs:
                if os.path.exists(dir_path):
                    nomedia_path = os.path.join(dir_path, '.nomedia')
                    if not os.path.exists(nomedia_path):
                        with open(nomedia_path, 'w') as f:
                            f.write('# This file prevents media scanning in this directory\n')
                        print(f"✅ 已创建 .nomedia: {dir_path}")
        except Exception as e:
            print(f"⚠️ 创建 .nomedia 失败: {e}")
    
    def _init_comic_dirs(self):
        try:
            os.makedirs(COMIC_CACHE_DIR, exist_ok=True)
            os.makedirs(COMIC_PREVIEW_DIR, exist_ok=True)
            for dir_path in [COMIC_CACHE_DIR, COMIC_PREVIEW_DIR]:
                nomedia_path = os.path.join(dir_path, '.nomedia')
                if not os.path.exists(nomedia_path):
                    with open(nomedia_path, 'w') as f:
                        f.write('# This file prevents media scanning in this directory\n')
            print("✅ 漫画缓存目录初始化完成")
        except Exception as e:
            print(f"⚠️ 漫画缓存目录初始化失败: {e}")
    
    def log(self, msg):
        if self.debug_mode:
            print(f"🔍 [DEBUG] {msg}")
    
    def b64u_encode(self, data):
        if isinstance(data, str):
            data = data.encode('utf-8')
        encoded = base64.b64encode(data).decode('ascii')
        return encoded.replace('+', '-').replace('/', '_').rstrip('=')
    
    def b64u_decode(self, data):
        data = data.replace('-', '+').replace('_', '/')
        pad = len(data) % 4
        if pad:
            data += '=' * (4 - pad)
        try:
            return base64.b64decode(data).decode('utf-8')
        except:
            return ''
    
    def e64(self, text):
        return base64.b64encode(text.encode("utf-8")).decode("utf-8")
    
    def d64(self, text):
        return base64.b64decode(text.encode("utf-8")).decode("utf-8")
    
    def get_file_ext(self, filename):
        idx = filename.rfind('.')
        if idx == -1:
            return ''
        return filename[idx + 1:].lower()
    
    def is_media_file(self, ext):
        return ext in self.media_exts
    
    def is_audio_file(self, ext):
        return ext in self.audio_exts
    
    def is_image_file(self, ext):
        return ext in self.image_exts
    
    def is_comic_file(self, ext):
        return ext in self.comic_exts
    
    def is_list_file(self, ext):
        return ext in self.list_exts
    
    def is_lrc_file(self, ext):
        return ext in self.lrc_exts
    
    def is_db_file(self, ext):
        return ext in self.db_exts
    
    def is_magnet_file(self, ext):
        return ext in self.magnet_exts
    
    def is_code_file(self, ext):
        return ext in self.code_exts
    
    def is_archive_file(self, ext):
        return ext in self.archive_exts
    
    # ==================== 磁力链接解析方法 ====================
    
    def _parse_magnet_file(self, file_path):
        items = []
        ext = self.get_file_ext(file_path)
        
        if ext == 'xlsx' or ext == 'xls':
            items = XLSXMagnetParser.parse_magnet_from_xlsx(file_path)
            if items:
                self.log(f"XLSX解析到 {len(items)} 条磁力/电驴链接")
                return items
            return items
        
        if ext == 'txt':
            # 使用增强版TXT解析器
            items = MagnetLinkParser.parse_magnet_from_txt(file_path)
            if items:
                return items
            # 备用解析
            return self._parse_magnet_txt_fallback(file_path)
        
        # 其他格式（无扩展名或自定义）
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            magnet_pattern = re.compile(r'magnet:\?[^\s\'"<>《》]+', re.I)
            ed2k_pattern = re.compile(r'ed2k://[^\s\'"<>《》]+', re.I)
            
            all_magnets = list(dict.fromkeys(magnet_pattern.findall(content)))
            all_ed2ks = list(dict.fromkeys(ed2k_pattern.findall(content)))
            
            read_mode = MagnetConfigManager.get_read_mode()
            max_items = MagnetConfigManager.get_max_items()
            
            magnets = []
            ed2ks = []
            
            if read_mode == MAGNET_READ_MODE_RANDOM:
                if len(all_magnets) >= max_items:
                    magnets = random.sample(all_magnets, max_items)
                else:
                    magnets = all_magnets[:]
                    random.shuffle(magnets)
                    remaining = max_items - len(magnets)
                    if len(all_ed2ks) >= remaining:
                        ed2ks = random.sample(all_ed2ks, remaining)
                    else:
                        ed2ks = all_ed2ks[:]
                        random.shuffle(ed2ks)
            else:
                magnets = all_magnets[:max_items]
                remaining = max_items - len(magnets)
                if remaining > 0:
                    ed2ks = all_ed2ks[:remaining]
            
            for magnet in magnets:
                name_match = re.search(r'dn=([^&]+)', magnet)
                if name_match:
                    name = urllib.parse.unquote(name_match.group(1))
                else:
                    xt_match = re.search(r'xt=urn:btih:([^&]+)', magnet)
                    if xt_match:
                        name = f"磁力_{xt_match.group(1)[:16]}"
                    else:
                        name = f"磁力链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                name = re.sub(r'[<>:"/\\|?*]', '_', name)
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': magnet})
                if len(items) >= max_items:
                    break
            
            remaining = max_items - len(items)
            for ed2k in ed2ks[:remaining]:
                name = self._extract_ed2k_name(ed2k)
                if not name or len(name) < 1:
                    name = f"电驴链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': ed2k})
                if len(items) >= max_items:
                    break
            
            if items:
                mode_display = "随机抽取" if read_mode == MAGNET_READ_MODE_RANDOM else "顺序"
                self.log(f"磁力解析完成: {os.path.basename(file_path)}, 共 {len(items)} 条 (模式: {mode_display})")
        except Exception as e:
            self.log(f"解析磁力文件失败: {e}")
        
        return items
    
    def _parse_magnet_txt_fallback(self, file_path):
        """备用TXT解析方法 - 更宽松的匹配"""
        items = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            
            # 更宽松的正则
            magnet_pattern = re.compile(r'magnet:\?[^\s\n\r\'"<>《》]+', re.I)
            ed2k_pattern = re.compile(r'ed2k://[^\s\n\r\'"<>《》]+', re.I)
            
            all_magnets = list(dict.fromkeys(magnet_pattern.findall(content)))
            all_ed2ks = list(dict.fromkeys(ed2k_pattern.findall(content)))
            
            read_mode = MagnetConfigManager.get_read_mode()
            max_items = MagnetConfigManager.get_max_items()
            
            magnets = []
            ed2ks = []
            
            if read_mode == MAGNET_READ_MODE_RANDOM:
                if len(all_magnets) >= max_items:
                    magnets = random.sample(all_magnets, max_items)
                else:
                    magnets = all_magnets[:]
                    random.shuffle(magnets)
                    remaining = max_items - len(magnets)
                    if len(all_ed2ks) >= remaining:
                        ed2ks = random.sample(all_ed2ks, remaining)
                    else:
                        ed2ks = all_ed2ks[:]
                        random.shuffle(ed2ks)
            else:
                magnets = all_magnets[:max_items]
                remaining = max_items - len(magnets)
                if remaining > 0:
                    ed2ks = all_ed2ks[:remaining]
            
            for magnet in magnets:
                name_match = re.search(r'dn=([^&]+)', magnet)
                if name_match:
                    name = urllib.parse.unquote(name_match.group(1))
                else:
                    xt_match = re.search(r'xt=urn:btih:([^&]+)', magnet)
                    if xt_match:
                        name = f"磁力_{xt_match.group(1)[:16]}"
                    else:
                        name = f"磁力链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                name = re.sub(r'[<>:"/\\|?*]', '_', name)
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': magnet})
                if len(items) >= max_items:
                    break
            
            remaining = max_items - len(items)
            for ed2k in ed2ks[:remaining]:
                name = self._extract_ed2k_name(ed2k)
                if not name or len(name) < 1:
                    name = f"电驴链接{len(items)+1}"
                name = name.replace('\n', ' ').replace('\r', ' ').strip()
                if len(name) > 80:
                    name = name[:77] + '...'
                items.append({'name': name, 'url': ed2k})
                if len(items) >= max_items:
                    break
            
            if items:
                mode_display = "随机抽取" if read_mode == MAGNET_READ_MODE_RANDOM else "顺序"
                print(f"✅ 备用解析完成: {os.path.basename(file_path)}, 共 {len(items)} 条 (模式: {mode_display})")
        except Exception as e:
            print(f"❌ 备用解析失败: {e}")
        return items
    
    def _extract_ed2k_name(self, ed2k):
        """提取ed2k链接的文件名"""
        name = None
        file_match = re.search(r'\|file\|([^|]+)\|', ed2k, re.I)
        if file_match:
            name = file_match.group(1)
        else:
            last_slash = ed2k.rfind('/')
            if last_slash != -1:
                temp = ed2k[last_slash + 1:]
                pipe_pos = temp.find('|')
                if pipe_pos != -1:
                    name = temp[:pipe_pos]
                else:
                    name = temp
        if name:
            name = name.replace('\n', ' ').replace('\r', ' ').strip()
            name = urllib.parse.unquote(name)
            name = re.sub(r'[<>:"/\\|?*]', '_', name)
            if len(name) > 80:
                name = name[:77] + '...'
        return name
    
    def _is_magnet_txt_file(self, file_path):
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                preview = f.read(8192)
            if re.search(r'magnet:\?', preview, re.I):
                return True
            if re.search(r'ed2k://', preview, re.I):
                return True
            return False
        except:
            return False
    
    # ==================== 磁力详情处理方法 ====================
    
    # ==================== 磁力/电驴：链接网格层（2026-11-02 与 db/json 统一） ====================

    def _magnet_page_limit(self):
        try:
            n = int(getattr(self, 'magnet_grid_limit', 50) or 50)
        except Exception:
            n = 50
        return max(1, n)

    def _magnet_pic(self):
        try:
            return self.file_icons.get('magnet', self.file_icons.get('list', ''))
        except Exception:
            return ''

    def _magnet_info_item(self, file_path, title, message):
        """磁力这条路的提示格子（沿用 db 的提示样式，只换图标）"""
        item = self._db_info_item(file_path, title, message)
        try:
            item['vod_pic'] = self._magnet_pic()
        except Exception:
            pass
        return item

    def _magnet_entries(self, file_path):
        """读文件里的磁力/电驴链接（名字 + 地址），按文件版本缓存，翻页不重复解析"""
        try:
            st = os.stat(file_path)
            key = (file_path, st.st_mtime, st.st_size)
        except Exception:
            return [], '文件无法访问', 0
        cache = getattr(self, '_magnet_grid_cache', None)
        if cache is None:
            self._magnet_grid_cache = {}
            cache = self._magnet_grid_cache
        if key in cache:
            data = cache[key]
            return data, '', len(data)
        try:
            raw = self._parse_magnet_file(file_path) or []
        except Exception as e:
            return [], '磁力文件读取失败：%s' % e, 0
        out = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            url = str(item.get('url') or '').strip()
            if not url:
                continue
            name = str(item.get('name') or '').strip()
            if not name:
                name = '链接%d' % (len(out) + 1)
            out.append({'name': name, 'url': url})
        cache[key] = out
        if len(cache) > 3:
            for k in list(cache.keys())[:-3]:
                cache.pop(k, None)
        return out, '', len(out)

    def _magnet_more_item(self, file_path, shown, total):
        payload = self.b64u_encode(json.dumps({'f': file_path, 'o': shown}, ensure_ascii=False))
        return {
            'vod_id': self.MAGNET_MORE_PREFIX + payload,
            'vod_name': '➕ 加载更多（剩余 %d 条）' % (total - shown),
            'vod_pic': self._magnet_pic(),
            'vod_remarks': '%d / %d' % (shown, total),
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _magnet_entry_item(self, file_path, idx, entry, total):
        payload = self.b64u_encode(json.dumps({'f': file_path, 'i': idx}, ensure_ascii=False))
        name = entry.get('name') or ('链接%d' % (idx + 1))
        return {
            'vod_id': self.MAGNET_ENTRY_PREFIX + payload,
            'vod_name': name,
            'vod_pic': self._magnet_pic(),
            'vod_remarks': '%d / %d' % (idx + 1, total),
            'vod_tag': 'magnetlink',
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _magnet_grid(self, file_path, pg=1):
        """第一层：文件里的每一条磁力/电驴链接一格，50 条一页"""
        limit = self._magnet_page_limit()
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        file_name = os.path.basename(file_path) if file_path else '磁力文件'
        entries, err, total = self._magnet_entries(file_path)
        if not entries:
            return {'page': 1, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._magnet_info_item(file_path, file_name,
                                                    err or '这个文件里没解析到磁力/电驴链接，点击打开原始文件')]}
        pagecount = max(1, (total + limit - 1) // limit)
        if pg > pagecount:
            pg = pagecount
        start = (pg - 1) * limit
        window = entries[start:start + limit]
        items = [self._magnet_entry_item(file_path, start + i, e, total) for i, e in enumerate(window)]
        return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': total, 'list': items}

    def _magnet_dir_content(self, tid, pg=1):
        """宿主按「文件夹」进来时走这里：返回第 pg 页链接网格"""
        try:
            file_path = self.b64u_decode(tid[len(self.MAGNET_PREFIX):])
        except Exception:
            file_path = ''
        if not file_path or not os.path.exists(file_path):
            return {'page': 1, 'pagecount': 1, 'limit': self._magnet_page_limit(), 'total': 0,
                    'list': [self._magnet_info_item(file_path or '', '磁力文件', '文件不存在或无法访问')]}
        return self._magnet_grid(file_path, pg)

    def _handle_magnet_detail(self, file_path, vod_id):
        """宿主走详情这条路时：第一页链接网格 + 「加载更多」格子（和 db/json 的详情层一致）"""
        if not file_path or not os.path.exists(file_path) or not os.path.isfile(file_path):
            return {'list': [self._magnet_info_item(file_path or '', '磁力文件', '文件不存在或无法访问')]}
        grid = self._magnet_grid(file_path, 1)
        items = list(grid.get('list') or [])
        total = int(grid.get('total') or 0)
        shown = len(items) if total else 0
        if total > shown and items and str(items[0].get('vod_id', '')).startswith(self.MAGNET_ENTRY_PREFIX):
            items.append(self._magnet_more_item(file_path, shown, total))
        return {'list': items}

    def _handle_magnet_more(self, id_val):
        try:
            payload = json.loads(self.b64u_decode(id_val[len(self.MAGNET_MORE_PREFIX):]))
            file_path = payload.get('f')
            offset = max(0, int(payload.get('o', 0)))
        except Exception:
            return {'list': [self._magnet_info_item('', '磁力文件', '分页参数无效，请返回重新进入')]}
        limit = self._magnet_page_limit()
        entries, err, total = self._magnet_entries(file_path)
        if not entries:
            return {'list': [self._magnet_info_item(file_path or '',
                                                   os.path.basename(file_path or '磁力文件'),
                                                   err or '这个文件里没解析到磁力/电驴链接')]}
        window = entries[offset:offset + limit]
        items = [self._magnet_entry_item(file_path, offset + i, e, total) for i, e in enumerate(window)]
        shown = offset + len(window)
        if total > shown:
            items.append(self._magnet_more_item(file_path, shown, total))
        return {'list': items}

    def _handle_magnet_link_detail(self, id_val):
        """点某一条链接：只带这一条去播放（磁力/电驴交给宿主原样处理）"""
        try:
            payload = json.loads(self.b64u_decode(id_val[len(self.MAGNET_ENTRY_PREFIX):]))
            file_path = payload.get('f')
            idx = int(payload.get('i', 0))
        except Exception:
            return {'list': [self._magnet_info_item('', '磁力链接', '条目参数无效，请返回重新进入')]}
        entries, err, total = self._magnet_entries(file_path)
        if not entries or idx < 0 or idx >= len(entries):
            return {'list': [self._magnet_info_item(file_path or '', '磁力链接',
                                                   err or '这条链接已不在文件里，请返回重新进入')]}
        entry = entries[idx]
        url = entry.get('url') or ''
        name = str(entry.get('name') or '').replace('$', ' ').replace('#', ' ').strip()
        if not name:
            name = '链接%d' % (idx + 1)
        return {'list': [{
            'vod_id': id_val,
            'vod_name': name,
            'vod_pic': self._magnet_pic(),
            'vod_play_from': '磁力链接',
            'vod_play_url': '%s$%s' % (name, url),
            'vod_remarks': '第 %d 条 / 共 %d 条' % (idx + 1, total),
            'style': {'type': 'list'}
        }]}


    # ==================== 原有方法继续 ====================
    
    def _should_hide_file(self, filename, dir_path=None, audio_names=None):
        name_lower = filename.lower()
        name_without_ext = os.path.splitext(filename)[0]
        is_image = any(name_lower.endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'])
        is_lyric = any(name_lower.endswith(ext) for ext in ['.lrc', '.krc', '.qrc', '.yrc', '.trc'])
        if not is_image and not is_lyric:
            return False
        if audio_names is not None:
            for audio_name in audio_names:
                if audio_name.lower() == name_without_ext.lower():
                    return True
        if name_without_ext.lower() in self.common_cover_names:
            return True
        return False
    
    def _get_cover_cache_dir(self):
        return COVER_CACHE_DIR
    
    def _valid_cover_file(self, path):
        """封面文件必须真实存在、非空，而且开头确实是图片魔数
        （以前只判断"非空"，0.x KB 的半截图/文本也会被当成封面交给宿主，结果就是路径对、图显示不出来）"""
        try:
            if not path or not os.path.isfile(path):
                return False
            if os.path.getsize(path) < 512:
                return False
            with open(path, 'rb') as f:
                head = f.read(16)
            return bool(NetMusicProvider._is_image_bytes(head))
        except Exception:
            return False

    def _get_cached_cover_path(self, audio_path):
        file_hash = hashlib.md5(audio_path.encode()).hexdigest()
        hidden_file = f"{COVER_CACHE_DIR}.{file_hash}.jpg"
        legacy_file = f"{COVER_CACHE_DIR}{file_hash}.jpg"
        for cache_file in (hidden_file, legacy_file):
            if self._valid_cover_file(cache_file):
                if cache_file == legacy_file:
                    # 老版本的非隐藏文件，顺手改名成隐藏，别让相册再扫到
                    try:
                        os.replace(legacy_file, hidden_file)
                        if self._valid_cover_file(hidden_file):
                            return hidden_file
                    except Exception:
                        pass
                return cache_file
            if os.path.exists(cache_file):
                # 坏图（0 字节/半截/不是图片）留着只会一直显示不出来
                try:
                    os.remove(cache_file)
                except Exception:
                    pass
        return None
    
    def _clear_cover_cache_content(self):
        deleted_count = 0
        deleted_size = 0
        if os.path.exists(COVER_CACHE_DIR) and os.path.isdir(COVER_CACHE_DIR):
            try:
                for filename in os.listdir(COVER_CACHE_DIR):
                    if filename == '.nomedia':
                        continue
                    file_path = os.path.join(COVER_CACHE_DIR, filename)
                    if os.path.isfile(file_path):
                        file_size = os.path.getsize(file_path)
                        os.remove(file_path)
                        deleted_count += 1
                        deleted_size += file_size
            except:
                pass
        CoverScanRecord.clear_record()
        self.audio_cover_cache.clear()
        self.cover_loading.clear()
        self.dir_cache.clear()
        self.dir_cache_time.clear()
        self.audio_list_cache.clear()
        self.audio_list_cache_time.clear()
        if deleted_size > 1024 * 1024:
            size_str = f"{deleted_size / (1024 * 1024):.2f} MB"
        elif deleted_size > 1024:
            size_str = f"{deleted_size / 1024:.2f} KB"
        else:
            size_str = f"{deleted_size} B"
        result_msg = f"✅ 已清除 {deleted_count} 个封面缓存文件\n释放空间: {size_str}\n扫描记录已重置\n\n请重新进入音乐目录刷新封面"
        return {
            'list': [{
                'vod_id': 'clear_result',
                'vod_name': result_msg,
                'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                'vod_remarks': '清除完成',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _clear_lyrics_cache_content(self):
        deleted_count, deleted_size = LyricsCacheManager.delete_lyrics_cache()
        self.network_lyrics_cache.clear()
        self.lrc_cache.clear()
        if deleted_size > 1024 * 1024:
            size_str = f"{deleted_size / (1024 * 1024):.2f} MB"
        elif deleted_size > 1024:
            size_str = f"{deleted_size / 1024:.2f} KB"
        else:
            size_str = f"{deleted_size} B"
        result_msg = f"✅ 已清除 {deleted_count} 个歌词缓存文件\n释放空间: {size_str}\n\n下次播放歌曲时会重新下载歌词"
        return {
            'list': [{
                'vod_id': 'clear_lyrics_result',
                'vod_name': result_msg,
                'vod_pic': self._generate_colored_icon("#2196F3", "🎵"),
                'vod_remarks': '清除完成',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _clear_radio_cover_cache_content(self):
        deleted_count = 0
        deleted_size = 0
        if os.path.exists(RADIO_COVER_CACHE_DIR) and os.path.isdir(RADIO_COVER_CACHE_DIR):
            try:
                for filename in os.listdir(RADIO_COVER_CACHE_DIR):
                    if filename == '.nomedia':
                        continue
                    file_path = os.path.join(RADIO_COVER_CACHE_DIR, filename)
                    if os.path.isfile(file_path):
                        file_size = os.path.getsize(file_path)
                        os.remove(file_path)
                        deleted_count += 1
                        deleted_size += file_size
            except:
                pass
        RadioCoverRecord.clear_record()
        self.cached_radio_ids.clear()
        if deleted_size > 1024 * 1024:
            size_str = f"{deleted_size / (1024 * 1024):.2f} MB"
        elif deleted_size > 1024:
            size_str = f"{deleted_size / 1024:.2f} KB"
        else:
            size_str = f"{deleted_size} B"
        result_msg = f"✅ 已清除 {deleted_count} 个电台封面缓存文件\n释放空间: {size_str}\n\n重新进入电台列表将重新下载封面"
        return {
            'list': [{
                'vod_id': 'clear_radio_result',
                'vod_name': result_msg,
                'vod_pic': self._generate_colored_icon("#FF9800", "📻"),
                'vod_remarks': '清除完成',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _clear_comic_cache_content(self):
        total_count, size_str = ComicReader.clear_all_cache()
        result_msg = f"✅ 已清除漫画缓存\n\n📚 共清除 {total_count} 个文件\n💾 释放空间: {size_str}\n\n重新打开漫画时会重新生成"
        return {
            'list': [{
                'vod_id': 'clear_comic_result',
                'vod_name': result_msg,
                'vod_pic': self._generate_colored_icon("#9C27B0", "📚"),
                'vod_remarks': '清除完成',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _get_radio_cached_cover_path(self, radio_id):
        cache_file1 = f"{RADIO_COVER_CACHE_DIR}.{radio_id}.jpg"
        cache_file2 = f"{RADIO_COVER_CACHE_DIR}{radio_id}.jpg"
        if os.path.exists(cache_file1):
            return cache_file1
        if os.path.exists(cache_file2):
            return cache_file2
        return None
    
    def _cache_radio_cover(self, radio_id, image_url):
        if not image_url:
            return None
        try:
            cache_file = f"{RADIO_COVER_CACHE_DIR}.{radio_id}.jpg"
            if os.path.exists(cache_file):
                self.cached_radio_ids.add(str(radio_id))
                return cache_file
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "http://www.qingting.fm/"
            }
            response = self.session.get(image_url, headers=headers, timeout=15)
            if response.status_code == 200:
                img_data = response.content
                if len(img_data) > 500 * 1024:
                    img_data = UltraFastCoverExtractor._compress_image(img_data, max_size=(300, 300), quality=65)
                with open(cache_file, 'wb') as f:
                    f.write(img_data)
                self.cached_radio_ids.add(str(radio_id))
                RadioCoverRecord.mark_cached(radio_id)
                return cache_file
            return None
        except:
            return None
    
    def _load_cached_radio_ids(self):
        try:
            if os.path.exists(RADIO_COVER_CACHE_DIR):
                for filename in os.listdir(RADIO_COVER_CACHE_DIR):
                    if filename.endswith('.jpg') and not filename == '.nomedia':
                        radio_id = filename.replace('.', '').replace('jpg', '')
                        if radio_id and radio_id.isdigit():
                            self.cached_radio_ids.add(radio_id)
        except:
            pass
    
    def _refresh_cached_radio_ids(self):
        self.cached_radio_ids.clear()
        self._load_cached_radio_ids()
    
    def find_local_cover_image(self, audio_path):
        audio_dir = os.path.dirname(audio_path)
        audio_name = os.path.splitext(os.path.basename(audio_path))[0]
        exact_names = [
            f"{audio_name}.jpg", f"{audio_name}.jpeg", f"{audio_name}.png",
            f"{audio_name}.webp", f"{audio_name}.gif",
            f"{audio_name}.JPG", f"{audio_name}.JPEG", f"{audio_name}.PNG"
        ]
        for cover_name in exact_names:
            cover_path = os.path.join(audio_dir, cover_name)
            if os.path.exists(cover_path) and os.path.isfile(cover_path):
                return cover_path
        common_exts = [".jpg", ".jpeg", ".png", ".webp", ".gif"]
        for base in getattr(self, "common_cover_names", []):
            for ce in common_exts:
                cover_path = os.path.join(audio_dir, base + ce)
                if os.path.exists(cover_path) and os.path.isfile(cover_path):
                    return cover_path
        return None
    
    def _save_cover_bytes(self, audio_path, img_data):
        """把封面字节写入脚本既有的封面缓存目录（非隐藏文件名），返回真实存在的路径；失败返回 None"""
        try:
            if not img_data or len(img_data) < 100:
                return None
            if not NetMusicProvider._is_image_bytes(img_data):
                return None
            if len(img_data) > 500 * 1024:
                img_data = UltraFastCoverExtractor._compress_image(img_data, max_size=(300, 300), quality=65) or img_data
            if not NetMusicProvider._is_image_bytes(img_data) or len(img_data) < 512:
                return None
            os.makedirs(COVER_CACHE_DIR, exist_ok=True)
            file_hash = hashlib.md5(audio_path.encode()).hexdigest()
            cache_file = f"{COVER_CACHE_DIR}.{file_hash}.jpg"
            tmp_file = cache_file + '.part'
            with open(tmp_file, 'wb') as f:
                f.write(img_data)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except Exception:
                    pass
            os.replace(tmp_file, cache_file)
            if self._valid_cover_file(cache_file):
                return cache_file
            try:
                os.remove(cache_file)
            except Exception:
                pass
        except Exception as e:
            self.log('⚠️ 封面写入失败: %s' % e)
        return None

    def cache_cover_image(self, audio_path, source_path):
        try:
            with open(source_path, 'rb') as f:
                img_data = f.read()
            return self._save_cover_bytes(audio_path, img_data)
        except Exception as e:
            self.log('⚠️ 本地封面读取失败: %s' % e)
            return None

    def _extract_embedded_cover(self, file_path):
        """读取音频内嵌封面，返回 data:image/... 字符串或 None"""
        ext = self.get_file_ext(file_path)
        try:
            if ext == 'mp3':
                return UltraFastCoverExtractor.extract_mp3_cover(file_path)
            if ext == 'flac':
                return UltraFastCoverExtractor.extract_flac_cover(file_path)
            if ext in ['m4a', 'mp4', 'm4b', 'm4p', 'aac']:
                return UltraFastCoverExtractor.extract_m4a_cover(file_path)
        except Exception:
            pass
        return None

    def _cover_from_data_uri(self, file_path, cover_url):
        """把内嵌封面 data:image/base64 写成缓存文件，返回真实存在的路径或 None"""
        try:
            if not cover_url or not cover_url.startswith('data:image'):
                return None
            match = re.match(r'data:image/(\w+);base64,(.+)', cover_url)
            if not match:
                return None
            img_data = base64.b64decode(match.group(2))
            return self._save_cover_bytes(file_path, img_data)
        except Exception:
            return None
    
    def get_audio_cover_ultra_fast(self, file_path):
        """单曲（详情/播放）封面：本地优先 -> 缓存优先 -> 网络四来源；返回路径保证文件真实存在且非空"""
        cached_path = self._get_cached_cover_path(file_path)
        if cached_path:
            return f"file://{cached_path}"
        try:
            cover_path = self.find_local_cover_image(file_path)
            if cover_path and self._valid_cover_file(cover_path):
                return f"file://{cover_path}"
            embed_uri = self._embed_cover_ref(file_path)
            if embed_uri:
                return embed_uri
        except Exception as cover_err:
            try:
                self.log('⚠️ 本地封面读取失败: %s' % cover_err)
            except Exception:
                pass
        net_cached = self._get_cached_network_cover(file_path)
        if net_cached:
            return f"file://{net_cached}"
        if self.enable_online_cover and not self._cover_net_skip(file_path):
            net = self._fetch_network_cover_for(file_path)
            if net:
                return net
        return self.DEFAULT_AUDIO_ICON

    def _fetch_network_cover_for(self, file_path):
        """按歌曲身份联网取封面（本地/内嵌都没有时才会走到这里）；成功返回 file://，失败按原因决定要不要记负缓存"""
        base = ''
        try:
            base = os.path.basename(file_path)
            artist, song = self.extract_song_info(base)
            if not song:
                song = os.path.splitext(base)[0]
            net = self.get_network_cover(song, artist, file_path)
            if net:
                return net
            # 没匹配到（多半是「歌名 - 歌手」被当成了「歌手 - 歌名」）：换过来再试一次
            if getattr(self, '_cover_last_reason', '') == 'nomatch' and artist and song and artist != song:
                alt = self.get_network_cover(artist, song, file_path)
                if alt:
                    self.log('✅ 换个顺序匹配到封面: %s' % base)
                    return alt
            reason = getattr(self, '_cover_last_reason', '')
            if reason in ('net', 'disabled'):
                # 网络抖动/下载失败不是「这首歌没有封面」，下次进来还要再试
                self.log('⏳ 网络封面暂时取不到(%s)，不记负缓存: %s' % (reason, base))
                return None
        except Exception as e:
            self.log('⚠️ 网络封面处理失败: %s' % e)
            return None
        self._mark_cover_net_tried(file_path)
        return None

    def _cover_list_online_budget_ok(self):
        """列目录限流：每个时间窗内只允许少量联网取封面，超出丢后台补图，避免列表接口被拖慢"""
        try:
            now = time.time()
            win = getattr(self, '_cover_online_window', 0)
            cnt = getattr(self, '_cover_online_count', 0)
            span = getattr(self, 'cover_list_window_seconds', 5)
            limit = getattr(self, 'cover_list_inline_limit', 12)
            if (now - win) > span:
                self._cover_online_window = now
                self._cover_online_count = 1
                return True
            if cnt < limit:
                self._cover_online_count = cnt + 1
                return True
        except Exception:
            return True
        return False

    def _schedule_cover_preload(self, file_path):
        """把联网补封面丢到已有后台线程池，同一首去重；列表本次先返回默认图"""
        try:
            pending = getattr(self, '_cover_bg_pending', None)
            if pending is None:
                self._cover_bg_pending = set()
                pending = self._cover_bg_pending
            if file_path in pending:
                return
            pending.add(file_path)

            def _job(p):
                try:
                    if not self._get_cached_network_cover(p):
                        self._fetch_network_cover_for(p)
                finally:
                    try:
                        self._cover_bg_pending.discard(p)
                    except Exception:
                        pass

            self.preload_executor.submit(_job, file_path)
        except Exception:
            pass

    def get_list_cover(self, file_path, allow_network=True):
        """目录列表/播放列表封面：本地 -> 已有缓存 -> 内嵌 -> 网络（限流），返回的路径保证真实存在；
        allow_network=False 时只查本地与已有缓存，绝不联网（列表用，保证秒开）；网络封面在播放该曲时再取"""
        cached_path = self._get_cached_cover_path(file_path)
        if cached_path:
            return f"file://{cached_path}"
        try:
            cover_path = self.find_local_cover_image(file_path)
            if cover_path and self._valid_cover_file(cover_path):
                return f"file://{cover_path}"
            embed_uri = self._embed_cover_ref(file_path)
            if embed_uri:
                return embed_uri
        except Exception as cover_err:
            try:
                self.log('⚠️ 本地封面读取失败: %s' % cover_err)
            except Exception:
                pass
        net_cached = self._get_cached_network_cover(file_path)
        if net_cached:
            return f"file://{net_cached}"
        if not allow_network:
            return self.DEFAULT_AUDIO_ICON
        if self.enable_online_cover and not self._cover_net_skip(file_path):
            if self._cover_list_online_budget_ok():
                net = self._fetch_network_cover_for(file_path)
                if net:
                    return net
            else:
                self._schedule_cover_preload(file_path)
        return self.DEFAULT_AUDIO_ICON
    
    def preload_covers_batch(self, file_paths, max_count=500):
        if not file_paths:
            return
        uncached_paths = []
        for file_path in file_paths:
            if not CoverScanRecord.is_cover_cached(file_path):
                uncached_paths.append(file_path)
        if not uncached_paths:
            return
        uncached_paths = uncached_paths[:max_count]
        def load_single(file_path):
            self.get_audio_cover_ultra_fast(file_path)
        for path in uncached_paths:
            self.preload_executor.submit(load_single, path)
    
    def collect_audios_in_dir(self, dir_path, force_refresh=False):
        """收集目录下的音频文件
        force_refresh=True 时跳过缓存，每次实时扫描
        """
        try:
            if not os.path.exists(dir_path) or not os.path.isdir(dir_path):
                return []
            current_time = time.time()
            if not force_refresh and dir_path in self.audio_list_cache:
                cache_time = self.audio_list_cache_time.get(dir_path, 0)
                if current_time - cache_time < self.audio_cache_duration:
                    return self.audio_list_cache[dir_path]
            audios = []
            start_time = current_time
            try:
                for name in os.listdir(dir_path):
                    if time.time() - start_time > self.audio_scan_timeout:
                        break
                    if name.startswith('.'):
                        continue
                    full_path = os.path.join(dir_path, name)
                    if os.path.isdir(full_path):
                        continue
                    ext = self.get_file_ext(name)
                    if ext in self.audio_exts:
                        try:
                            if os.access(full_path, os.R_OK):
                                audios.append({
                                    'name': name,
                                    'path': full_path,
                                    'ext': ext,
                                    'mtime': os.path.getmtime(full_path)
                                })
                        except:
                            pass
                        if len(audios) >= self.max_audio_per_scan:
                            break
            except:
                pass
            audios.sort(key=lambda x: x['name'])
            if not force_refresh:
                self.audio_list_cache[dir_path] = audios
                self.audio_list_cache_time[dir_path] = current_time
            return audios
        except:
            return []

    def extract_song_info(self, filename):
        name = os.path.splitext(filename)[0]
        name = re.sub(r'^\d+\.\s*', '', name)
        patterns_to_remove = [
            r'【.*?】', r'\[.*?\]', r'\{.*?\}', r'（.*?）',
            r'-\s*(?:320k|128k|192k|HQ|SQ|无损|高品质|高音质)',
            r'-\s*(?:Live|现场版|演唱会|歌词版|伴奏版)',
            r'\s*\(feat\..*?\)', r'\s*\(Feat\..*?\)',
            r'\s*ft\..*$', r'\s*Ft\..*$',
            r'-\d{8,}-\d+$',
            r'-\d+$',
        ]
        for pattern in patterns_to_remove:
            name = re.sub(pattern, '', name, flags=re.IGNORECASE)
        name = re.sub(r'\s+', ' ', name).strip()
        artist = ""
        song = name
        for sep in [' - ', '-', '–', '—', '：', ':']:
            if sep in name:
                parts = name.split(sep, 1)
                left = parts[0].strip()
                right = parts[1].strip()
                # 「歌手 - 歌名」是主流命名；歌名只有两个字（如《晴天》）时也算歌名，
                # 不能因为右边短就把它当歌手（旧逻辑会颠倒）
                if left and right and len(left) <= 20 and len(right) <= 40:
                    artist, song = left, right
                    break
        if not artist and ' - ' in name:
            parts = name.split(' - ', 1)
            song, artist = parts[0].strip(), parts[1].strip()
        if not artist:
            feat_match = re.search(r'(.+?)\s*\(feat\.\s*(.+?)\)', name, re.IGNORECASE)
            if feat_match:
                song = feat_match.group(1).strip()
                artist = feat_match.group(2).strip()
        song = re.sub(r'[《》〈〉『』〔〕]', '', song).strip()
        artist = re.sub(r'热门歌曲.*$', '', artist).strip()
        artist = re.sub(r'：.*$', '', artist).strip()
        song = re.sub(r'-\d{8,}-\d+$', '', song)
        song = re.sub(r'-\d+$', '', song)
        if len(artist) > 30 and len(song) < 20:
            common_artists = [
                'G.E.M.', '邓紫棋', '周杰伦', '林俊杰', '陈奕迅', '蔡依林', '张惠妹',
                '王菲', '那英', '孙燕姿', '梁静茹', '洋澜一', '海来阿木', '程响'
            ]
            for ca in common_artists:
                if ca in artist:
                    song = artist.replace(ca, '').strip()
                    artist = ca
                    break
        return artist, song
    
    def search_qq_song(self, song_name, artist_name=""):
        song_name = re.sub(r'-\d{8,}-\d+$', '', song_name)
        song_name = re.sub(r'-\d+$', '', song_name)
        song_name = song_name.strip()
        cache_key = f"qq_search_{song_name}_{artist_name}"
        if cache_key in self.song_info_cache:
            cache_time = self.song_info_cache.get(cache_key + "_time", 0)
            if time.time() - cache_time < 3600:
                return self.song_info_cache[cache_key]
        try:
            if artist_name and artist_name not in song_name:
                keyword = f"{song_name} {artist_name}"
            else:
                keyword = song_name
            keyword = keyword.strip()
            url = f"{self.QQ_OFFICIAL_SEARCH}?is_xml=0&format=json&key={urllib.parse.quote(keyword)}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://y.qq.com/",
                "Accept": "application/json"
            }
            resp = self.session.get(url, headers=headers, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                songs = data.get('data', {}).get('song', {}).get('itemlist', [])
                if songs:
                    best_match = None
                    for song in songs:
                        song_artist = song.get('singer', '')
                        song_name_api = song.get('name', '')
                        if artist_name and artist_name in song_artist:
                            best_match = song
                            break
                        if song_name.lower() in song_name_api.lower():
                            if not best_match:
                                best_match = song
                    if not best_match:
                        best_match = songs[0]
                    song_info = {
                        'name': best_match.get('name', ''),
                        'singer': best_match.get('singer', ''),
                        'mid': best_match.get('mid', ''),
                        'album': best_match.get('album', {}).get('name', '') if isinstance(best_match.get('album'), dict) else best_match.get('album', ''),
                        'interval': best_match.get('interval', 0)
                    }
                    if song_info['mid']:
                        self.song_info_cache[cache_key] = song_info
                        self.song_info_cache[cache_key + "_time"] = time.time()
                        return song_info
        except:
            pass
        return None
    
    def get_qq_song_lyrics(self, song_mid):
        cache_key = f"qq_lyrics_{song_mid}"
        if cache_key in self.network_lyrics_cache:
            cache_time = self.network_lyrics_cache.get(cache_key + "_time", 0)
            if time.time() - cache_time < 86400:
                return self.network_lyrics_cache[cache_key]
        try:
            url = f"{self.QQ_OFFICIAL_LYRIC}?format=json&nobase64=0&songmid={song_mid}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://y.qq.com/",
                "Origin": "https://y.qq.com"
            }
            resp = self.session.get(url, headers=headers, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                if data.get('retcode') == 0:
                    lyrics = data.get('lyric', '')
                    if lyrics:
                        lyrics = base64.b64decode(lyrics).decode('utf-8')
                        if lyrics and len(lyrics) > 50:
                            self.network_lyrics_cache[cache_key] = lyrics
                            self.network_lyrics_cache[cache_key + "_time"] = time.time()
                            return lyrics
        except:
            pass
        return None
    
    def _get_local_lyrics(self, file_path):
        audio_dir = os.path.dirname(file_path)
        audio_name = os.path.splitext(os.path.basename(file_path))[0]
        artist, song = self.extract_song_info(audio_name)
        cached_lyrics = LyricsCacheManager.load_lyrics(song, artist)
        if cached_lyrics:
            return cached_lyrics
        for lrc_ext in self.lrc_exts:
            test_path = os.path.join(audio_dir, f"{audio_name}.{lrc_ext}")
            if os.path.exists(test_path):
                try:
                    with open(test_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                        if content and len(content) > 20:
                            return content
                except:
                    pass
            test_path = os.path.join(audio_dir, f"{audio_name}.{lrc_ext.upper()}")
            if os.path.exists(test_path):
                try:
                    with open(test_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                        if content and len(content) > 20:
                            return content
                except:
                    pass
        for subdir in ['Lyrics', 'lyrics', '歌词', 'LRC', 'lrc']:
            lyrics_dir = os.path.join(audio_dir, subdir)
            if os.path.exists(lyrics_dir) and os.path.isdir(lyrics_dir):
                for name in os.listdir(lyrics_dir):
                    if name.startswith('.'):
                        continue
                    ext = self.get_file_ext(name)
                    if ext in self.lrc_exts:
                        lrc_name = os.path.splitext(name)[0]
                        if lrc_name == audio_name or lrc_name.lower() == audio_name.lower():
                            full_path = os.path.join(lyrics_dir, name)
                            try:
                                with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                                    content = f.read()
                                    if content and len(content) > 20:
                                        return content
                            except:
                                pass
        return None
    
    def _add_audio_info_fast(self, result, file_path):
        filename = os.path.basename(file_path)
        artist, song = self.extract_song_info(filename)
        result["title"] = song or filename
        result["artist"] = artist or ""
        # 如果已经有封面（来自URL传递），不要覆盖
        if 'artwork' not in result or not result['artwork']:
            cover_url = self.get_audio_cover_ultra_fast(file_path)
            if self._is_real_cover(cover_url):
                result["vod_pic"] = cover_url
                result["artwork"] = cover_url
        lyrics = self._get_local_lyrics(file_path)
        if lyrics:
            result["lrc"] = lyrics
        else:
            if song and self.enable_online_lyrics:
                try:
                    net_lyrics = self.get_network_lyrics(song, artist)
                    if net_lyrics:
                        result["lrc"] = net_lyrics
                except:
                    pass
    
    # ==================== 网络歌词/封面（缓存优先，移植自 简助手.js） ====================
    def _cover_cache_file_for_key(self, key):
        """封面缓存一律用点开头的隐藏文件名：相册/文件管理器/其它应用默认扫不到"""
        file_hash = hashlib.md5(key.encode()).hexdigest()
        return "%s.%s.jpg" % (COVER_CACHE_DIR, file_hash)

    def _cover_net_neg_file(self):
        return os.path.join(COVER_CACHE_DIR, 'cover_net_neg.json')

    def _cover_net_neg_key(self, song, artist):
        raw = 'netneg_%s_%s' % ((song or '').strip(), (artist or '').strip())
        return hashlib.md5(raw.encode()).hexdigest()

    def _cover_net_neg_load(self):
        try:
            if os.path.exists(self._cover_net_neg_file()):
                with open(self._cover_net_neg_file(), 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _cover_net_skip(self, file_path):
        """某曲网络封面刚失败过就先不重复联网（负缓存）；首次 20 分钟、连续失败逐次翻倍，最长 6 小时"""
        try:
            base = os.path.basename(file_path)
            artist, song = self.extract_song_info(base)
            if not song:
                song = os.path.splitext(base)[0]
            rec = self._cover_net_neg_load()
            item = rec.get(self._cover_net_neg_key(song, artist))
            if not item:
                return False
            if isinstance(item, dict):
                ts = float(item.get('t') or 0)
                tries = int(item.get('n') or 1)
            else:
                ts = float(item or 0)
                tries = 1
            base_iv = getattr(self, 'cover_net_retry_interval', 20 * 60)
            max_iv = getattr(self, 'cover_net_retry_max', 6 * 3600)
            iv = min(max_iv, base_iv * (2 ** max(0, min(tries, 6) - 1)))
            return (time.time() - ts) < iv
        except Exception:
            return False

    def _mark_cover_net_tried(self, file_path):
        try:
            base = os.path.basename(file_path)
            artist, song = self.extract_song_info(base)
            if not song:
                song = os.path.splitext(base)[0]
            rec = self._cover_net_neg_load()
            key = self._cover_net_neg_key(song, artist)
            old = rec.get(key)
            if isinstance(old, dict):
                tries = int(old.get('n') or 1) + 1
            elif old:
                tries = 2
            else:
                tries = 1
            rec[key] = {'t': time.time(), 'n': tries}
            if len(rec) > 5000:
                rec = dict(list(rec.items())[-3000:])
            os.makedirs(COVER_CACHE_DIR, exist_ok=True)
            with open(self._cover_net_neg_file(), 'w', encoding='utf-8') as f:
                json.dump(rec, f)
        except Exception:
            pass

    def get_network_lyrics(self, song, artist=""):
        """网络歌词：命中歌词缓存直接返回，未命中才联网获取并写入脚本既有的歌词缓存目录"""
        song = (song or '').strip()
        artist = (artist or '').strip()
        if not song:
            return None
        if LyricsCacheManager.is_lyrics_cached(song, artist):
            cached = LyricsCacheManager.load_lyrics(song, artist)
            if cached:
                return cached
        if not self.enable_online_lyrics:
            return None
        try:
            lyrics = NetMusicProvider.fetch_lyrics(song, artist, self.session, self.log)
        except Exception as e:
            self.log('⚠️ 网络歌词获取异常: %s' % e)
            lyrics = ''
        if lyrics and len(lyrics) > 20:
            try:
                LyricsCacheManager.save_lyrics(song, artist, lyrics)
                self.log('✅ 已缓存网络歌词: %s - %s' % (song, artist))
            except Exception:
                pass
            return lyrics
        self.log('⚠️ 未找到网络歌词: %s - %s' % (song, artist))
        return None

    def _net_cover_cache_path(self, song, artist=""):
        return self._cover_cache_file_for_key('netcover_%s_%s' % ((song or '').strip(), (artist or '').strip()))

    def _net_cover_cache_path_legacy(self, song, artist=""):
        """老版本用的非隐藏文件名，只用于迁移"""
        raw = 'netcover_%s_%s' % ((song or '').strip(), (artist or '').strip())
        return "%s%s.jpg" % (COVER_CACHE_DIR, hashlib.md5(raw.encode()).hexdigest())

    def _get_cached_network_cover(self, file_path):
        """按歌曲身份（歌手+歌名）查找已缓存的网络封面；文件缺失或为空则视为未缓存"""
        try:
            base = os.path.basename(file_path)
            artist, song = self.extract_song_info(base)
            if not song:
                song = os.path.splitext(base)[0]
            p = self._net_cover_cache_path(song, artist)
            if self._valid_cover_file(p):
                return p
            legacy = self._net_cover_cache_path_legacy(song, artist)
            if self._valid_cover_file(legacy):
                try:
                    os.replace(legacy, p)
                    if self._valid_cover_file(p):
                        return p
                except Exception:
                    pass
                return legacy
            for stale in (p, legacy):
                if os.path.exists(stale):
                    # 坏图（半截/非图片）留着只会一直显示不出来，删掉让它重下
                    try:
                        os.remove(stale)
                    except Exception:
                        pass
        except Exception:
            pass
        return None

    def _clear_cover_net_neg(self, song, artist=""):
        try:
            rec = self._cover_net_neg_load()
            key = self._cover_net_neg_key(song, artist)
            if key in rec:
                rec.pop(key, None)
                with open(self._cover_net_neg_file(), 'w', encoding='utf-8') as f:
                    json.dump(rec, f)
        except Exception:
            pass

    def get_network_cover(self, song, artist="", audio_path=None):
        """网络封面：按歌曲身份命中封面缓存直接返回；未命中则逐个候选来源下载，校验为真实图片后再落盘"""
        song = (song or '').strip()
        artist = (artist or '').strip()
        if not song:
            return None
        self._cover_last_reason = ''
        cached_path = self._net_cover_cache_path(song, artist)
        if os.path.exists(cached_path) and os.path.getsize(cached_path) > 0:
            self._cover_last_reason = 'cached'
            return 'file://' + cached_path
        if not self.enable_online_cover:
            self._cover_last_reason = 'disabled'
            return None
        try:
            candidates = NetMusicProvider.fetch_cover_candidates(song, artist, self.session, self.log)
        except Exception as e:
            self.log('⚠️ 网络封面获取异常: %s' % e)
            candidates = []
            self._cover_last_reason = 'net'
        if not candidates:
            if not self._cover_last_reason:
                no_net = (getattr(NetMusicProvider, '_net_ok', 0) == 0 and
                          getattr(NetMusicProvider, '_net_fail', 0) > 0)
                if getattr(NetMusicProvider, '_cover_sources_err', 0) >= 4 or no_net:
                    self._cover_last_reason = 'net'
                else:
                    self._cover_last_reason = 'nomatch'
            self.log('⚠️ 未找到网络封面(%s): %s - %s' % (self._cover_last_reason, song, artist))
            return None
        self.log('🔎 封面候选 %d 个: %s - %s' % (len(candidates), song, artist))
        tried = []
        for cand in candidates:
            url = str(cand.get('url') or '')
            if not url or url in tried:
                continue
            tried.append(url)
            headers = {
                'User-Agent': NET_UA_PC,
                'Referer': cand.get('referer') or NetMusicProvider._referer_for_url(url),
                'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                'Accept-Encoding': 'identity',
                'Connection': 'keep-alive'
            }
            try:
                img_data = NetMusicProvider._http_get_bytes(url, headers, 12, 1, self.session)
            except Exception as e:
                self.log('⚠️ 封面下载异常 %s: %s' % (url, e))
                img_data = b''
            if not img_data or not NetMusicProvider._is_image_bytes(img_data):
                self.log('⚠️ 封面无效(非图片或空) 长度=%d 来源=%s' % (len(img_data or b''), url))
                continue
            try:
                if len(img_data) > 500 * 1024:
                    img_data = UltraFastCoverExtractor._compress_image(img_data, max_size=(300, 300), quality=65)
                os.makedirs(COVER_CACHE_DIR, exist_ok=True)
                with open(cached_path, 'wb') as f:
                    f.write(img_data)
                self.log('✅ 已缓存网络封面(%d字节): %s - %s' % (len(img_data), song, artist))
                self._cover_last_reason = 'ok'
                self._clear_cover_net_neg(song, artist)
                return 'file://' + cached_path
            except Exception as e:
                self.log('⚠️ 网络封面保存失败: %s' % e)
        self.log('⚠️ 网络封面全部来源失败: %s - %s' % (song, artist))
        self._cover_last_reason = 'download'
        return None

    def scan_directory(self, dir_path):
        try:
            if not os.path.exists(dir_path) or not os.path.isdir(dir_path):
                return []
            audio_names = []
            all_items = []
            for name in os.listdir(dir_path):
                if name.startswith('.') or name in ['.', '..']:
                    continue
                full_path = os.path.join(dir_path, name)
                is_dir = os.path.isdir(full_path)
                ext = self.get_file_ext(name)
                all_items.append({
                    'name': name,
                    'path': full_path,
                    'is_dir': is_dir,
                    'ext': ext,
                    'mtime': os.path.getmtime(full_path) if not is_dir else 0,
                })
                if not is_dir and ext in self.audio_exts:
                    audio_names.append(os.path.splitext(name)[0])
            files = []
            for item in all_items:
                name = item['name']
                is_dir = item['is_dir']
                if is_dir:
                    files.append(item)
                    continue
                if self._should_hide_file(name, dir_path, audio_names):
                    continue
                files.append(item)
            files.sort(key=lambda x: (not x['is_dir'], x['name'].lower()))
            return files
        except:
            return []
    
    def _scan_directory_simple(self, dir_path):
        try:
            if not os.path.exists(dir_path) or not os.path.isdir(dir_path):
                return []
            files = []
            for name in os.listdir(dir_path):
                if name.startswith('.'):
                    continue
                full_path = os.path.join(dir_path, name)
                is_dir = os.path.isdir(full_path)
                files.append({
                    'name': name,
                    'path': full_path,
                    'is_dir': is_dir,
                    'ext': self.get_file_ext(name),
                })
            files.sort(key=lambda x: (not x['is_dir'], x['name'].lower()))
            return files
        except:
            return []
    
    def _extract_filter_value(self, extend):
        if not extend or not isinstance(extend, dict):
            return None
        letter_keys = ['letter_row1', 'letter_row2', 'letter_row3', 'letter_row4']
        for key in letter_keys:
            if key in extend and extend[key] and extend[key] != '全部':
                return extend[key]
        if 'digit_row' in extend and extend['digit_row'] and extend['digit_row'] != '全部':
            return extend['digit_row']
        return None
    
    def _apply_filter_to_files(self, files, filter_value):
        if not filter_value or filter_value == '全部' or not files:
            for f in files:
                f.pop('match_score', None)
            return files
        for f in files:
            name = f['name']
            f['match_score'] = 0
            if not name:
                continue
            first_char = name[0]
            if filter_value == 'all_digits':
                if first_char.isdigit():
                    f['match_score'] = 1
            elif filter_value.isdigit():
                if first_char.isdigit() and first_char == filter_value:
                    f['match_score'] = 1
            else:
                if first_char.upper() == filter_value.upper():
                    f['match_score'] = 1
                elif '\u4e00' <= first_char <= '\u9fff':
                    pinyin_initial = _get_chinese_pinyin_initial(name[0])
                    if pinyin_initial == filter_value.upper():
                        f['match_score'] = 1
        filtered = [f for f in files if f.get('match_score', 0) == 1]
        if filtered:
            filtered.sort(key=lambda x: (-x.get('match_score', 0), x['name'].lower()))
            return filtered
        files.sort(key=lambda x: (-x.get('match_score', 0), x['name'].lower()))
        return files
    
    def collect_videos_in_dir(self, dir_path):
        files = self.scan_directory(dir_path)
        return [f for f in files if not f['is_dir'] and f['ext'] in self.media_exts]
    
    def collect_images_in_dir(self, dir_path):
        files = self.scan_directory(dir_path)
        return [f for f in files if not f['is_dir'] and f['ext'] in self.image_exts]
    
    def get_file_icon(self, ext, is_dir=False):
        if is_dir:
            return '📁'
        if ext in self.media_exts:
            return '🎬'
        if ext in self.audio_exts:
            return '🎵'
        if ext in self.image_exts:
            return '🖼'
        if ext in self.comic_exts:
            return '📚'
        if ext in self.list_exts:
            return '📋'
        if ext in self.lrc_exts:
            return '📝'
        if ext in self.db_exts:
            return '🗄️'
        if ext in self.magnet_exts:
            return '🧲'
        if ext == 'php':
            return '🐘'
        if ext == 'py':
            return '🐍'
        if ext in self.archive_exts:
            return '🗜️'
        return '📄'
    
    def is_playable_url(self, url):
        u = str(url).lower().strip()
        if not u:
            return False
        protocols = [
            'http://', 'https://', 'rtmp://', 'rtsp://', 'udp://', 'rtp://', 
            'file://', 'pics://', 'mp3://', 'magnet:', 'ed2k://', 'thunder://', 'ftp://',
            'vod://', 'bilibili://', 'youtube://', 'rtmps://', 'rtmpt://', 'hls://',
            'http-live://', 'https-live://', 'tvbus://', 'tvbox://', 'live://', 'novel://', 'text://'
        ]
        if any(u.startswith(p) for p in protocols):
            return True
        exts = [
            '.mp4', '.mkv', '.avi', '.rmvb', '.mov', '.wmv', '.flv', 
            '.m3u8', '.ts', '.mp3', '.m4a', '.aac', '.flac', '.wav', 
            '.webm', '.ogg', '.m4v', '.f4v', '.3gp', '.mpg', '.mpeg',
            '.m3u', '.pls', '.asf', '.asx', '.wmx'
        ]
        if any(ext in u for ext in exts):
            return True
        patterns = [
            'youtu.be/', 'youtube.com/', 'bilibili.com/', 'iqiyi.com/', 
            'v.qq.com/', 'youku.com/', 'tudou.com/', 'mgtv.com/',
            'sohu.com/', 'acfun.cn/', 'douyin.com/', 'kuaishou.com/',
            'huya.com/', 'douyu.com/', 'twitch.tv/', 'live.'
        ]
        return any(p in u for p in patterns)
    
    def _generate_colored_icon(self, color, text):
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">
            <rect width="200" height="200" rx="40" ry="40" fill="{color}"/>
            <circle cx="100" cy="100" r="70" fill="white" opacity="0.3"/>
            <text x="100" y="140" font-size="100" text-anchor="middle" fill="white" font-family="Arial" font-weight="bold">{text}</text>
        </svg>'''
        return f"data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}"
    
    def parse_json_file(self, file_path):
        items = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read(150 * 1024 * 1024)
            if content.startswith('\ufeff'):
                content = content[1:]
            data = json.loads(content)
            if isinstance(data, list):
                item_list = data
            elif isinstance(data, dict):
                if 'vod_play_url' in data:
                    return self._handle_vod_format(data, file_path)
                if 'vod_play_from' in data and 'vod_play_url' in data:
                    return self._handle_multi_line_vod(data, file_path)
                possible_keys = ['list', 'data', 'items', 'videos', 'vod', 'results', 'rows']
                item_list = None
                for key in possible_keys:
                    if key in data and isinstance(data[key], list):
                        item_list = data[key]
                        break
                if item_list is None and all(isinstance(v, dict) for v in data.values()):
                    item_list = list(data.values())
                if item_list is None:
                    item_list = [data]
            else:
                return items
            for idx, item in enumerate(item_list):
                if not isinstance(item, dict):
                    if isinstance(item, str) and self.is_playable_url(item):
                        items.append({
                            'name': f'链接{idx+1}',
                            'url': item,
                            'pic': '',
                            'remarks': ''
                        })
                    continue
                name = self._extract_json_field(item, ['name', 'title', 'vod_name', 'video_name', 'show_name'])
                if not name:
                    name = f"项目{idx+1}"
                url = self._extract_json_field(item, ['url', 'link', 'play_url', 'video_url', 'vod_url', 'vod_play_url'])
                if not url:
                    play_url_raw = self._extract_json_field(item, ['vod_play_url', 'play_url'])
                    if play_url_raw and ('$' in play_url_raw or '#' in play_url_raw):
                        episodes = self._parse_multi_episodes(play_url_raw, name)
                        for ep in episodes:
                            ep_item = {
                                'name': ep['name'],
                                'url': ep['url'],
                                'pic': self._extract_json_field(item, ['pic', 'cover', 'image', 'vod_pic'], True),
                                'remarks': self._extract_json_field(item, ['remarks', 'vod_remarks', 'note'])
                            }
                            items.append(ep_item)
                        continue
                    elif play_url_raw:
                        url = play_url_raw
                if not url or not self.is_playable_url(url):
                    continue
                pic = self._extract_json_field(item, ['pic', 'cover', 'image', 'vod_pic'], True)
                remarks = self._extract_json_field(item, ['remarks', 'vod_remarks', 'note'])
                items.append({
                    'name': name,
                    'url': url,
                    'pic': pic,
                    'remarks': remarks
                })
        except:
            pass
        return items
    
    def _handle_vod_format(self, data, file_path):
        items = []
        name = data.get('vod_name') or data.get('name') or os.path.splitext(os.path.basename(file_path))[0]
        play_url = data.get('vod_play_url', '')
        pic = data.get('vod_pic') or data.get('pic') or ''
        remarks = data.get('vod_remarks', '')
        if play_url and ('$' in play_url or '#' in play_url):
            episodes = self._parse_multi_episodes(play_url, name)
            for ep in episodes:
                items.append({
                    'name': ep['name'],
                    'url': ep['url'],
                    'pic': pic,
                    'remarks': remarks
                })
        else:
            items.append({
                'name': name,
                'url': play_url,
                'pic': pic,
                'remarks': remarks
            })
        return items
    
    def _handle_multi_line_vod(self, data, file_path):
        items = []
        vod_name = data.get('vod_name') or data.get('name') or os.path.splitext(os.path.basename(file_path))[0]
        vod_pic = data.get('vod_pic') or data.get('pic') or ''
        play_from = data.get('vod_play_from', '')
        play_url = data.get('vod_play_url', '')
        from_list = play_from.split('$$$') if play_from else ['默认线路']
        url_list = play_url.split('$$$') if play_url else ['']
        for from_name, url_group in zip(from_list, url_list):
            if url_group and ('$' in url_group or '#' in url_group):
                episodes = self._parse_multi_episodes(url_group, f"{vod_name}[{from_name}]")
                for ep in episodes:
                    items.append({
                        'name': ep['name'],
                        'url': ep['url'],
                        'pic': vod_pic,
                        'remarks': f'线路:{from_name}'
                    })
        return items
    
    def _parse_multi_episodes(self, play_url_raw, base_name):
        episodes = []
        groups = play_url_raw.split('$$$')
        for group in groups:
            if not group:
                continue
            parts = group.split('#')
            for part in parts:
                if not part:
                    continue
                if '$' in part:
                    ep_name, ep_url = part.split('$', 1)
                    episodes.append({
                        'name': ep_name.strip(),
                        'url': ep_url.strip()
                    })
                else:
                    episodes.append({
                        'name': f"{base_name} - 节目{len(episodes)+1}",
                        'url': part.strip()
                    })
        return episodes
    
    def _extract_json_field(self, item, field_names, is_image=False):
        for field in field_names:
            if field in item and item[field]:
                value = item[field]
                if isinstance(value, dict):
                    for url_field in ['url', 'src', 'path', 'file']:
                        if url_field in value and value[url_field]:
                            return str(value[url_field])
                    if is_image:
                        for img_field in ['large', 'medium', 'small', 'thumb']:
                            if img_field in value and value[img_field]:
                                return str(value[img_field])
                    return str(value)
                elif isinstance(value, list) and value:
                    if is_image:
                        first = value[0]
                        if isinstance(first, dict):
                            for url_field in ['url', 'src', 'path']:
                                if url_field in first and first[url_field]:
                                    return str(first[url_field])
                            return str(first)
                        else:
                            return str(first)
                    else:
                        for v in value:
                            if v and isinstance(v, str):
                                return v
                        return str(value[0]) if value else ''
                else:
                    return str(value).strip()
        return ''
    
    def parse_db_file(self, file_path):
        return self.db_reader.read_sqlite(file_path, MAX_DB_RESULTS)
    
    def _get_domain_from_url(self, url):
        try:
            from urllib.parse import urlparse
            domain = urlparse(url).netloc
            return domain.split(':')[0] if ':' in domain else domain
        except:
            return ""
    
    def _fetch_with_auto_headers(self, url, source=None):
        domain = self._get_domain_from_url(url)
        if source:
            custom_headers = {}
            if source.get('ua'):
                custom_headers['User-Agent'] = source['ua']
            if source.get('referer'):
                custom_headers['Referer'] = source['referer']
            if source.get('origin'):
                custom_headers['Origin'] = source['origin']
            if custom_headers:
                custom_headers['Accept'] = '*/*'
                custom_headers['Accept-Language'] = 'zh-CN,zh;q=0.9,en;q=0.8'
                custom_headers['Connection'] = 'keep-alive'
                custom_headers['Accept-Encoding'] = 'gzip, deflate'
                try:
                    print(f"🌐 [UA生效] {source.get('name', '直播源')} 使用 UA: {custom_headers.get('User-Agent', '')[:50]}...")
                    resp = self.session.get(url, headers=custom_headers, timeout=15)
                    if resp.status_code == 200:
                        return resp.text
                    else:
                        print(f"⚠️ UA请求失败，状态码: {resp.status_code}")
                except Exception as e:
                    print(f"❌ UA请求异常: {e}")
        if domain in self.domain_specific_headers:
            for headers_info in self.domain_specific_headers[domain]:
                try:
                    print(f"🌐 [域名专用] {domain} 使用 {headers_info.get('name', '默认')}")
                    resp = self.session.get(url, headers=headers_info['headers'], timeout=15)
                    if resp.status_code == 200:
                        return resp.text
                except:
                    continue
        for headers_info in self.common_headers_list:
            try:
                resp = self.session.get(url, headers=headers_info['headers'], timeout=10)
                if resp.status_code == 200:
                    print(f"🌐 [通用UA] 使用 {headers_info.get('name', '默认')} 成功")
                    return resp.text
            except:
                continue
        try:
            print(f"🌐 [默认UA] 使用默认浏览器UA")
            resp = self.session.get(url, headers=self.headers, timeout=15)
            if resp.status_code == 200:
                return resp.text
        except:
            pass
        print(f"❌ 所有UA尝试均失败: {url}")
        return None
    
    def _get_live_programs(self, source):
        source_id = source['id']
        current_time = time.time()
        if source_id in self.live_cache and current_time - self.live_cache_time.get(source_id, 0) < self.live_cache_duration:
            return self.live_cache[source_id]
        content = self._fetch_with_auto_headers(source['url'], source)
        if not content:
            return []
        programs = self._parse_live_content(content, source)
        if programs:
            self.live_cache[source_id] = programs
            self.live_cache_time[source_id] = current_time
        return programs
    
    def _parse_live_content(self, content, source):
        if source.get('type') == 'txt' or ',#genre#' in content:
            return self._parse_txt_live(content)
        elif content.strip().startswith(('{', '[')):
            return self._parse_json_live(content)
        else:
            return self._parse_m3u_live(content)
    
    def _parse_m3u_live(self, content):
        programs = []
        lines = content.split('\n')
        current_name = None
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if line.startswith('#EXTINF:'):
                name_match = re.search(r',(.+)$', line) or re.search(r'tvg-name="([^"]+)"', line)
                current_name = name_match.group(1).strip() if name_match else None
            elif line and not line.startswith('#') and current_name:
                if self.is_playable_url(line):
                    programs.append({'name': current_name, 'url': line})
                current_name = None
        return programs
    
    def _parse_txt_live(self, content):
        programs = []
        lines = content.split('\n')
        current_cat = None
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if ',#genre#' in line:
                current_cat = line.split(',')[0].strip()
                continue
            if ',' in line:
                parts = line.split(',', 1)
                name = parts[0].strip()
                url = parts[1].strip()
                if self.is_playable_url(url):
                    display_name = f"[{current_cat}] {name}" if current_cat else name
                    programs.append({'name': display_name, 'url': url})
        return programs
    
    def _parse_json_live(self, content):
        programs = []
        try:
            data = json.loads(content)
            items = []
            if isinstance(data, dict):
                for key in ['list', 'data', 'items', 'videos']:
                    if key in data and isinstance(data[key], list):
                        items = data[key]
                        break
                if not items:
                    items = [data]
            else:
                items = data
            for item in items:
                if isinstance(item, dict):
                    name = item.get('name') or item.get('title')
                    url = item.get('url') or item.get('play_url')
                    if name and url and self.is_playable_url(url):
                        programs.append({'name': name, 'url': url})
        except:
            pass
        return programs
    
    def _is_txt_live_source(self, content, file_path=None):
        if ',#genre#' in content.lower():
            return True
        if file_path:
            file_name_lower = os.path.basename(file_path).lower()
            if any(kw in file_name_lower for kw in ['直播', 'live', '抖音', 'douyin', '视频', 'video']):
                url_count = 0
                lines = content.split('\n')[:50]
                for line in lines:
                    if 'http://' in line or 'https://' in line:
                        url_count += 1
                        if url_count >= 2:
                            return True
        url_count = 0
        lines = content.split('\n')[:50]
        for line in lines:
            if 'http://' in line or 'https://' in line:
                url_count += 1
                if url_count >= 3:
                    return True
        return False
    
    def _is_txt_novel(self, content, file_path=None):
        chapter_patterns = [
            r'第[一二三四五六七八九十百千万0-9]+章',
            r'第[一二三四五六七八九十百千万0-9]+节',
            r'序章|楔子|尾声',
            r'Chapter\s+\d+'
        ]
        preview = content[:5000]
        chapter_count = 0
        for pattern in chapter_patterns:
            matches = re.findall(pattern, preview)
            chapter_count += len(matches)
            if chapter_count >= 3:
                return True
        if file_path:
            file_name_lower = os.path.basename(file_path).lower()
            if any(kw in file_name_lower for kw in ['小说', 'novel', 'book', 'txt']):
                url_count = len(re.findall(r'https?://', preview))
                if url_count < 5 and len(preview) > 2000:
                    return True
        return False
    
    def _merge_split_urls(self, content):
        lines = [line.rstrip('\r\n') for line in content.split('\n') if line.strip()]
        merged_lines = []
        current_url = ""
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if re.match(r'^\d+\s*$', line):
                merged_lines.append(line)
                i += 1
                continue
            if line.startswith(('http://', 'https://')):
                current_url = line
                i += 1
                while i < len(lines):
                    next_line = lines[i].strip()
                    if re.match(r'^\d+\s*$', next_line) or next_line.startswith(('http://', 'https://')):
                        break
                    current_url += next_line
                    i += 1
                merged_lines.append(current_url)
                current_url = ""
            elif re.match(r'^\d+\s*[, ]', line):
                merged_lines.append(line)
                i += 1
            else:
                merged_lines.append(line)
                i += 1
        result_lines = []
        for line in merged_lines:
            if 'http://' in line or 'https://' in line:
                line = re.sub(r'(https?://[^\s]*?)\s+([^\s]+)', r'\1\2', line)
                line = line.replace(' ', '').replace('\t', '').replace('\r', '').replace('\n', '')
            result_lines.append(line)
        return '\n'.join(result_lines)
    
    def _parse_txt_file(self, file_path):
        items = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            content = self._merge_split_urls(content)
            is_live = self._is_txt_live_source(content, file_path)
            if not is_live and self._is_txt_novel(content, file_path):
                return []
            lines = []
            for line in content.split('\n'):
                line = line.strip()
                if not line:
                    continue
                lines.append(line)
            current_cat = None
            for line in lines:
                if ',#genre#' in line:
                    current_cat = line.split(',')[0].strip()
                    continue
                if line.startswith(('http://', 'https://')):
                    if self.is_playable_url(line):
                        name = current_cat if current_cat else f"视频{len(items)+1}"
                        items.append({'name': name, 'url': line})
                    continue
                if re.match(r'^\d+\s*[, ]', line):
                    url_match = re.search(r'[, ](https?://.+)', line)
                    if url_match:
                        url = url_match.group(1).strip()
                        url = re.sub(r'\s+', '', url)
                        name_match = re.match(r'^(\d+)\s*[, ]', line)
                        name = f"视频{name_match.group(1)}" if name_match else "视频"
                        if self.is_playable_url(url):
                            display_name = f"[{current_cat}] {name}" if current_cat else name
                            items.append({'name': display_name, 'url': url})
                    continue
                if ',' in line:
                    parts = line.split(',', 1)
                    name = parts[0].strip()
                    url = parts[1].strip()
                    url = re.sub(r'\s+', '', url)
                    if self.is_playable_url(url):
                        display_name = f"[{current_cat}] {name}" if current_cat else name
                        items.append({'name': display_name, 'url': url})
            seen = set()
            unique_items = []
            for item in items:
                key = f"{item['name']}|{item['url']}"
                if key not in seen:
                    seen.add(key)
                    unique_items.append(item)
            return unique_items
        except:
            return []
    
    def _build_game_action_item(self, name, url, pic=''):
        return self.game_hall._build_game_action_item(name, url, pic)

    def _fetch_game_html(self, url):
        return self.game_hall._request(url, headers=self.game_hall.default_headers)

    def _parse_game_list_with_pagination(self, html, pg):
        return self.game_hall._parse_game_list(html, pg)

    def homeContent(self, filter):
        classes = []
        for i, path in enumerate(self.root_paths):
            if os.path.exists(path):
                name = self.path_to_chinese.get(path, os.path.basename(path.rstrip('/')) or f'目录{i}')
                classes.append({"type_id": f"root_{i}", "type_name": name})
        classes.append({"type_id": "recent", "type_name": "最近添加"})
        classes.append({"type_id": self.live_category_id, "type_name": self.live_category_name})
        classes.append({"type_id": "online_radio", "type_name": "📻 网络电台"})
        classes.append({"type_id": "short_video", "type_name": "📱 短视频"})
        classes.append({"type_id": "gallery", "type_name": "🎨 画廊"})
        classes.append({"type_id": "game_hall", "type_name": "🎮 游戏大厅"})
        
        web_home = self.web_action_browser.get_home_content()
        for cls in web_home['class']:
            classes.append(cls)
        
        alphabet_row1 = ['全部', 'A', 'B', 'C', 'D', 'E', 'F']
        alphabet_row2 = ['G', 'H', 'I', 'J', 'K', 'L', 'M']
        alphabet_row3 = ['N', 'O', 'P', 'Q', 'R', 'S', 'T']
        alphabet_row4 = ['U', 'V', 'W', 'X', 'Y', 'Z']
        
        digit_row = [
            {"n": "🔢 全部数字", "v": "all_digits"},
            {"n": "0️⃣ 0", "v": "0"},
            {"n": "1️⃣ 1", "v": "1"},
            {"n": "2️⃣ 2", "v": "2"},
            {"n": "3️⃣ 3", "v": "3"},
            {"n": "4️⃣ 4", "v": "4"},
            {"n": "5️⃣ 5", "v": "5"},
            {"n": "6️⃣ 6", "v": "6"},
            {"n": "7️⃣ 7", "v": "7"},
            {"n": "8️⃣ 8", "v": "8"},
            {"n": "9️⃣ 9", "v": "9"}
        ]
        
        filters = {
            "online_radio": [
                {
                    "key": "category",
                    "name": "📻 电台分类",
                    "value": [
                        {"n": "🎵 音乐电台", "v": "442"},
                        {"n": "🚗 交通电台", "v": "429"},
                        {"n": "📻 江苏电台", "v": "85"},
                        {"n": "📻 广东电台", "v": "217"},
                        {"n": "📻 浙江电台", "v": "99"},
                        {"n": "📻 北京电台", "v": "3"},
                        {"n": "📻 天津电台", "v": "5"},
                        {"n": "📻 河北电台", "v": "7"},
                        {"n": "📻 上海电台", "v": "83"},
                        {"n": "📻 山西电台", "v": "19"},
                        {"n": "📻 内蒙古电台", "v": "31"},
                        {"n": "📻 辽宁电台", "v": "44"},
                        {"n": "📻 吉林电台", "v": "59"},
                        {"n": "📻 黑龙江电台", "v": "69"},
                        {"n": "📻 安徽电台", "v": "111"},
                        {"n": "📻 福建电台", "v": "129"},
                        {"n": "📻 江西电台", "v": "139"},
                        {"n": "📻 山东电台", "v": "151"},
                        {"n": "📻 河南电台", "v": "169"},
                        {"n": "📻 湖北电台", "v": "187"},
                        {"n": "📻 湖南电台", "v": "202"},
                        {"n": "📻 广西电台", "v": "239"},
                        {"n": "📻 海南电台", "v": "254"},
                        {"n": "📻 重庆电台", "v": "257"},
                        {"n": "📻 四川电台", "v": "259"},
                        {"n": "📻 贵州电台", "v": "281"},
                        {"n": "📻 云南电台", "v": "291"},
                        {"n": "📻 陕西电台", "v": "316"},
                        {"n": "📻 甘肃电台", "v": "327"},
                        {"n": "📻 宁夏电台", "v": "351"},
                        {"n": "📻 新疆电台", "v": "357"},
                        {"n": "📻 西藏电台", "v": "308"},
                        {"n": "📻 青海电台", "v": "342"},
                        {"n": "🎤 资讯电台", "v": "433"},
                        {"n": "💰 经济电台", "v": "439"},
                        {"n": "🎭 文艺电台", "v": "432"},
                        {"n": "🏙️ 都市电台", "v": "441"},
                        {"n": "⚽ 体育电台", "v": "430"},
                        {"n": "🌐 双语电台", "v": "431"},
                        {"n": "📰 综合电台", "v": "440"},
                        {"n": "🏠 生活电台", "v": "438"},
                        {"n": "✈️ 旅游电台", "v": "435"},
                        {"n": "🎪 曲艺电台", "v": "436"},
                        {"n": "🗣️ 方言电台", "v": "434"}
                    ]
                }
            ],
            "game_hall": [
                {
                    "key": "platform",
                    "name": "🎮 游戏平台",
                    "value": [
                        {"n": "🎯推荐游戏", "v": "custom"},
                        {"n": "🕹FC游戏", "v": "fc"},
                        {"n": "🕹SFC游戏", "v": "sfc"},
                        {"n": "🕹街机游戏", "v": "arcade"},
                        {"n": "🕹GBA游戏", "v": "gba"},
                        {"n": "🕹NDS游戏", "v": "nds"},
                        {"n": "🕹MD游戏", "v": "md"},
                        {"n": "🕹DOS游戏", "v": "dos"},
                    ]
                }
            ]
        }
        
        for i in range(len(self.root_paths)):
            root_key = f"root_{i}"
            filters[root_key] = [
                {
                    "key": "select_mode",
                    "name": "✅ 选择模式",
                    "value": [
                        {"n": "🟢 开启选择", "v": "on"},
                        {"n": "🔴 关闭选择", "v": "off"},
                        {"n": "⬆️ 上", "v": "up"},
                        {"n": "⬇️ 下", "v": "down"},
                        {"n": "☑️ 选中", "v": "select_current"},
                        {"n": "❌ 取消", "v": "clear_current"},
                        {"n": "📋 复制", "v": "copy"},
                        {"n": "✂️ 剪切", "v": "move"},
                        {"n": "📌 粘贴", "v": "paste"},
                        {"n": "🔄 选择全部", "v": "select_all"},
                        {"n": "✏️ 重命名", "v": "rename"}
                    ]
                },
                {
                    "key": "manage_mode",
                    "name": "🗑️ 删除/缓存管理",
                    "value": [
                        {"n": "🟢 开启删除", "v": "delete_on"},
                        {"n": "🔴 关闭删除", "v": "delete_off"},
                        {"n": "🗑️ 清空回收站", "v": "empty"},
                        {"n": "📚 清除漫画缓存", "v": "clear_comic_cache"},
                        {"n": "🖼️ 清除封面缓存", "v": "clear_cover_cache"},
                        {"n": "📝 清除歌词缓存", "v": "clear_lyrics_cache"},
                        {"n": "📻 清除电台封面", "v": "clear_radio_cover_cache"}
                    ]
                },
                {
                    "key": "letter_row1",
                    "name": "🔤 字母筛选 A-G",
                    "value": [{"n": l, "v": l} for l in alphabet_row1]
                },
                {
                    "key": "letter_row2",
                    "name": "🔤 字母筛选 H-N",
                    "value": [{"n": l, "v": l} for l in alphabet_row2]
                },
                {
                    "key": "letter_row3",
                    "name": "🔤 字母筛选 O-T",
                    "value": [{"n": l, "v": l} for l in alphabet_row3]
                },
                {
                    "key": "letter_row4",
                    "name": "🔤 字母筛选 U-Z",
                    "value": [{"n": l, "v": l} for l in alphabet_row4]
                },
                {
                    "key": "digit_row",
                    "name": "🔢 数字筛选",
                    "value": digit_row
                }
            ]
        
        return {'class': classes, 'filters': filters}
    
    def _online_radio_content(self, category_id, pg):
        pg = int(pg) if pg else 1
        radios = self._get_radios_by_category(category_id)
        if not radios:
            return {'list': [], 'page': pg, 'pagecount': 1}
        vlist = []
        for radio in radios:
            radio_id = str(radio['id'])
            radio_name = radio['name']
            if radio_id in self.cached_radio_ids:
                pic = f"file://{RADIO_COVER_CACHE_DIR}.{radio_id}.jpg"
            else:
                pic = radio.get('pic', '')
                if pic and not RadioCoverRecord.is_cached(radio_id):
                    self.preload_executor.submit(self._cache_radio_cover, radio_id, pic)
            remarks = radio.get('desc', '蜻蜓FM')
            vlist.append({
                'vod_id': radio_id,
                'vod_name': radio_name,
                'vod_pic': pic,
                'vod_remarks': remarks,
                'style': {'type': 'grid', 'ratio': 0.75},
                'vod_player': '听'
            })
        per_page = 30
        total = len(vlist)
        start = (pg - 1) * per_page
        end = min(start + per_page, total)
        pagecount = (total + per_page - 1) // per_page if total > 0 else 1
        return {
            'list': vlist[start:end],
            'page': pg,
            'pagecount': pagecount,
            'limit': per_page,
            'total': total
        }
    
    def _get_radios_by_category(self, category_id):
        cache_key = f"radio_category_{category_id}"
        current_time = time.time()
        if cache_key in self.radio_cache and current_time - self.radio_cache_time.get(cache_key, 0) < 1800:
            return self.radio_cache[cache_key]
        file_cache_path = f"/storage/emulated/0/tmp/radio_list_{category_id}.json"
        if os.path.exists(file_cache_path):
            try:
                mtime = os.path.getmtime(file_cache_path)
                if current_time - mtime < 86400:
                    with open(file_cache_path, 'r', encoding='utf-8') as f:
                        all_radios = json.load(f)
                    self.radio_cache[cache_key] = all_radios
                    self.radio_cache_time[cache_key] = current_time
                    return all_radios
            except:
                pass
        all_radios = []
        page = 1
        while True:
            url = f"http://www.qingting.fm/radiopage/{category_id}/{page}"
            try:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "http://www.qingting.fm/",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
                }
                response = self.session.get(url, headers=headers, timeout=15)
                response.encoding = 'utf-8'
                html = response.text
                if '<div class="radio' not in html and 'class="radio-item"' not in html:
                    break
                radios = self._parse_radio_page(html)
                if not radios:
                    break
                existing_ids = {r['id'] for r in all_radios}
                for radio in radios:
                    if radio['id'] not in existing_ids:
                        all_radios.append(radio)
                        existing_ids.add(radio['id'])
                if len(radios) < 12:
                    break
                page += 1
                time.sleep(0.3)
            except:
                break
        try:
            with open(file_cache_path, 'w', encoding='utf-8') as f:
                json.dump(all_radios, f, ensure_ascii=False, indent=2)
        except:
            pass
        self.radio_cache[cache_key] = all_radios
        self.radio_cache_time[cache_key] = current_time
        return all_radios
    
    def _parse_radio_page(self, html):
        radios = []
        try:
            from pyquery import PyQuery as pq
            doc = pq(html)
            items = doc(".contentSec .radio, .radio-list .radio-item")
            for li in items.items():
                a = li("a").eq(0)
                href = a.attr("href") or ""
                radio_id_match = re.search(r'/radios/(\d+)', href)
                if not radio_id_match:
                    continue
                radio_id = radio_id_match.group(1)
                name = li("span").text() or a.attr("title") or a.text() or li(".name").text()
                if not name:
                    continue
                name = name.strip()
                pic = li("img").attr("src") or ""
                if pic:
                    if pic.startswith('//'):
                        pic = 'http:' + pic
                    elif not pic.startswith('http'):
                        pic = 'http://www.qingting.fm' + pic
                    pic = pic.replace('/160/', '/300/').replace('/120/', '/300/')
                    pic = pic.replace('//', '/').replace('http:/', 'http://')
                desc = li(".descRadio, .desc, .radio-desc").text() or "直播中"
                desc = desc.strip()
                radios.append({
                    'id': radio_id,
                    'name': name,
                    'pic': pic,
                    'desc': desc
                })
        except ImportError:
            pattern = r'<a[^>]*href="/radios/(\d+)"[^>]*>.*?<img[^>]*src="([^"]+)"[^>]*>.*?<span[^>]*>([^<]+)</span>'
            matches = re.findall(pattern, html, re.DOTALL)
            for radio_id, pic, name in matches:
                name = name.strip()
                if name and len(name) > 1:
                    if pic:
                        if pic.startswith('//'):
                            pic = 'http:' + pic
                        elif not pic.startswith('http'):
                            pic = 'http://www.qingting.fm' + pic
                        pic = pic.replace('/160/', '/300/').replace('/120/', '/300/')
                    radios.append({
                        'id': radio_id,
                        'name': name,
                        'pic': pic,
                        'desc': "蜻蜓FM"
                    })
        return radios
    
    def _radio_detail_content(self, radio_id):
        radio_id = str(radio_id)
        if radio_id in self.cached_radio_ids:
            radio_pic_url = f"file://{RADIO_COVER_CACHE_DIR}.{radio_id}.jpg"
        else:
            cached_cover = self._get_radio_cached_cover_path(radio_id)
            if cached_cover:
                self.cached_radio_ids.add(radio_id)
                radio_pic_url = f"file://{cached_cover}"
            else:
                radio_pic_url = ""
        radio_name = f"电台_{radio_id}"
        for cache_key in self.radio_cache:
            for radio in self.radio_cache[cache_key]:
                if str(radio['id']) == radio_id:
                    radio_name = radio['name']
                    break
            if radio_name != f"电台_{radio_id}":
                break
        program_info = RadioProgramFetcher.get_current_program(radio_id)
        play_url = f"http://lhttp.qingting.fm/live/{radio_id}/64k.mp3"
        encoded_play_url = self.e64(f"0@@@@{play_url}")
        program_text = ""
        if program_info:
            program_text = f"🎙️ 正在播放: {program_info.get('current', '加载中')}"
            if program_info.get('current_time'):
                program_text += f" ({program_info['current_time']})"
            if program_info.get('next') and program_info['next'] != '即将播出':
                program_text += f"\n⏩ 下一节目: {program_info['next']}"
        else:
            program_text = "🎙️ 正在播出"
        vod = {
            "vod_id": radio_id,
            "vod_name": radio_name,
            "vod_pic": radio_pic_url,
            "vod_actor": "蜻蜓FM",
            "vod_remarks": program_text,
            "vod_content": program_text,
            "vod_play_from": "蜻蜓FM",
            "vod_play_url": f"播放${encoded_play_url}",
            "style": {"type": "list"},
            "vod_player": "听"
        }
        return {"list": [vod]}
    
    def localProxy(self, param):
        url = param.get("url", "")
        if not url:
            return None
        url = urllib.parse.unquote(url)
        if url.startswith('file://'):
            file_path = url[7:]
            if os.path.exists(file_path) and os.path.isfile(file_path):
                try:
                    with open(file_path, 'rb') as f:
                        content = f.read()
                    content_type = 'application/octet-stream'
                    if file_path.endswith('.jpg') or file_path.endswith('.jpeg'):
                        content_type = 'image/jpeg'
                    elif file_path.endswith('.png'):
                        content_type = 'image/png'
                    elif file_path.endswith('.gif'):
                        content_type = 'image/gif'
                    elif file_path.endswith('.webp'):
                        content_type = 'image/webp'
                    return [200, content_type, content, {}]
                except:
                    return [404, "text/plain", b"File not found", {}]
            return [404, "text/plain", b"File not found", {}]
        if param.get("type") == "img":
            try:
                response = self.session.get(url, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "http://www.qingting.fm/"
                }, timeout=10)
                if response.status_code == 200:
                    content_type = response.headers.get('Content-Type', 'image/jpeg')
                    return [200, content_type, response.content, {}]
            except:
                pass
            return [404, "text/plain", b"Error", {}]
        if url.startswith('http'):
            try:
                headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Referer": "https://www.douyin.com/",
                    "Accept": "video/mp4,video/*;q=0.9,*/*;q=0.8"
                }
                response = self.session.get(url, headers=headers, timeout=15)
                if response.status_code == 200:
                    content_type = response.headers.get('Content-Type', 'video/mp4')
                    return [200, content_type, response.content, {}]
            except:
                pass
        return None
    
    def _get_video_cover(self, api_name):
        cover_apis = self.video_cover_apis
        idx = hash(api_name) % len(cover_apis)
        cover_api = cover_apis[idx]
        return self._make_random_url(cover_api)
    
    def _make_random_url(self, api_url):
        if '?' in api_url:
            return f"{api_url}&_r={random.randint(1, 999999)}&_t={int(time.time())}"
        else:
            return f"{api_url}?_r={random.randint(1, 999999)}&_t={int(time.time())}"
    
    def _get_real_video_url(self, api_url):
        cache_key = f"real_url_{api_url}"
        if cache_key in self.video_cache:
            cache_time = self.video_cache_time.get(cache_key, 0)
            if time.time() - cache_time < 300:
                return self.video_cache[cache_key]
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Accept-Encoding": "gzip, deflate",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
                "Referer": "https://www.douyin.com/"
            }
            resp = self.session.get(api_url, headers=headers, timeout=15, allow_redirects=True)
            final_url = resp.url
            if any(ext in final_url.lower() for ext in ['.mp4', '.m3u8', '.flv', '.mov']):
                self.video_cache[cache_key] = final_url
                self.video_cache_time[cache_key] = time.time()
                return final_url
            content_type = resp.headers.get('Content-Type', '')
            if 'video' in content_type:
                self.video_cache[cache_key] = api_url
                self.video_cache_time[cache_key] = time.time()
                return api_url
            if resp.text:
                patterns = [
                    r'(https?://[^\s"\']+\.mp4[^\s"\']*)',
                    r'(https?://[^\s"\']+\.m3u8[^\s"\']*)',
                    r'(https?://[^\s"\']+\.flv[^\s"\']*)',
                    r'"url"\s*:\s*"([^"]+)"',
                    r'"video_url"\s*:\s*"([^"]+)"',
                    r'"play_url"\s*:\s*"([^"]+)"',
                ]
                for pattern in patterns:
                    match = re.search(pattern, resp.text, re.IGNORECASE)
                    if match:
                        video_url = match.group(1).replace('\\/', '/')
                        self.video_cache[cache_key] = video_url
                        self.video_cache_time[cache_key] = time.time()
                        return video_url
            self.video_cache[cache_key] = api_url
            self.video_cache_time[cache_key] = time.time()
            return api_url
        except:
            return api_url
    
    def _get_video_list(self, api_url, count=30):
        videos = []
        for i in range(count):
            videos.append(self._make_random_url(api_url))
        return videos
    
    def _short_video_category_content(self, pg):
        vlist = []
        for idx, api in enumerate(self.short_video_apis):
            encoded_url = self.b64u_encode(api['url'])
            cover_url = self._get_video_cover(api['name'])
            vlist.append({
                'vod_id': f"short_video_{encoded_url}",
                'vod_name': api['name'],
                'vod_pic': cover_url,
                'vod_remarks': '点击播放短视频',
                'style': {'type': 'grid', 'ratio': 0.75},
                'vod_player': '短'
            })
        return {'list': vlist, 'page': 1, 'pagecount': 1, 'limit': len(vlist), 'total': len(vlist)}
    
    def _short_video_detail(self, encoded_url):
        try:
            api_url = self.b64u_decode(encoded_url)
        except:
            return {'list': []}
        api_name = "短视频源"
        for api in self.short_video_apis:
            if api['url'] == api_url:
                api_name = api['name']
                break
        cover_url = self._get_video_cover(api_name)
        video_urls = self._get_video_list(api_url, 100)
        play_urls = []
        for i, url in enumerate(video_urls):
            play_urls.append(f"视频{i+1}${url}")
        vod = {
            'vod_id': f"short_video_detail_{encoded_url}",
            'vod_name': f"{api_name} (100个视频)",
            'vod_pic': cover_url,
            'vod_play_from': '短视频播放',
            'vod_play_url': '#'.join(play_urls),
            'vod_remarks': f'共100个随机短视频',
            'style': {'type': 'list'},
            'vod_player': '短'
        }
        return {'list': [vod]}
    
    def _handle_short_video_play(self, video_url):
        real_url = self._get_real_video_url(video_url)
        return {
            "parse": 0,
            "playUrl": "",
            "url": real_url,
            "header": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://www.douyin.com/",
                "Accept": "video/mp4,video/*;q=0.9,*/*;q=0.8"
            },
            "vod_player": "短"
        }
    
    def _live_category_content(self, pg):
        vlist = []
        for idx, source in enumerate(self.online_live_sources):
            encoded_id = self.b64u_encode(source['id'])
            cover = source.get('cover', TV_COVER)
            remarks = source.get('remarks', '直播源')
            vlist.append({
                'vod_id': self.LIVE_PREFIX + encoded_id,
                'vod_name': source['name'],
                'vod_pic': cover,
                'vod_remarks': remarks,
                'vod_tag': 'live_source',
                'style': {'type': 'grid', 'ratio': 0.75},
                'type': 'live'
            })
        return {'list': vlist, 'page': pg, 'pagecount': 1, 'limit': len(vlist), 'total': len(vlist)}
    
    def _live_source_detail(self, source_id):
        source = next((s for s in self.online_live_sources if s['id'] == source_id), None)
        if not source:
            return {'list': []}
        cover = source.get('cover', TV_COVER)
        programs = self._get_live_programs(source)
        if not programs:
            return {'list': [{
                'vod_id': self.LIVE_PREFIX + self.b64u_encode(source_id),
                'vod_name': source['name'],
                'vod_pic': cover,
                'vod_play_from': '直播源',
                'vod_play_url': '提示$无法获取直播源，请稍后重试',
                'vod_content': f"直播源: {source['url']}\n状态: 获取失败",
                'style': {'type': 'list'},
                'type': 'live',
                'playerType': source.get('playerType', 2)
            }]}
        channels = {}
        for p in programs:
            name = p['name']
            clean_name = re.sub(r'^\[[^\]]+\]\s*', '', name)
            clean_name = re.sub(r'\s*[\[\(（]\s*\d+\s*[\]\)）]\s*$', '', clean_name)
            if clean_name not in channels:
                channels[clean_name] = []
            channels[clean_name].append(p['url'])
        max_lines = max(len(urls) for urls in channels.values())
        original_max_lines = max_lines
        if max_lines > 1:
            max_lines = 1
        ua = source.get('ua', '')
        referer = source.get('referer', '')
        ua_info = self.b64u_encode(json.dumps({'ua': ua, 'referer': referer}))
        from_list = []
        url_list = []
        for line_idx in range(max_lines):
            line_name = f"线路{line_idx + 1}"
            channel_urls = []
            for channel_name, urls in channels.items():
                if line_idx < len(urls):
                    enhanced_url = urls[line_idx] + f"|UAINFO|{ua_info}"
                    channel_urls.append(f"{channel_name}${enhanced_url}")
            if channel_urls:
                from_list.append(line_name)
                url_list.append('#'.join(channel_urls))
        if not from_list:
            return {'list': [{
                'vod_id': self.LIVE_PREFIX + self.b64u_encode(source_id),
                'vod_name': source['name'],
                'vod_pic': cover,
                'vod_play_from': '直播源',
                'vod_play_url': '提示$没有可用的线路',
                'vod_content': f"直播源: {source['url']}\n状态: 没有可用的线路",
                'style': {'type': 'list'},
                'type': 'live',
                'playerType': source.get('playerType', 2)
            }]}
        current_date = time.strftime('%Y.%m.%d', time.localtime())
        total_channels = len(channels)
        total_programs = sum(len(urls) for urls in channels.values())
        remarks = f'更新时间{current_date}'
        if original_max_lines > 1:
            remarks += f' (仅显示第1条线路)'
        return {'list': [{
            'vod_id': self.LIVE_PREFIX + self.b64u_encode(source_id),
            'vod_name': source['name'],
            'vod_pic': cover,
            'vod_play_from': '$$$'.join(from_list),
            'vod_play_url': '$$$'.join(url_list),
            'vod_remarks': remarks,
            'vod_content': f"共 {total_channels} 个频道，{total_programs} 条节目线路",
            'vod_style': {'type': 'live'},
            'vod_type': 4,
            'vod_class': 'live',
            'type': 'live',
            'playerType': source.get('playerType', 2)
        }]}
    
    def _recent_content(self, pg):
        all_files = []
        for path in self.root_paths:
            if os.path.exists(path):
                self._scan_recent_files(path, all_files)
        all_files.sort(key=lambda x: x['mtime'], reverse=True)
        all_files = all_files[:200]
        per_page = 50
        start = (pg - 1) * per_page
        end = min(start + per_page, len(all_files))
        vlist = []
        for f in all_files[start:end]:
            item = self._create_recent_item(f)
            if item:
                vlist.append(item)
        return {'list': vlist, 'page': pg, 'pagecount': (len(all_files) + per_page - 1) // per_page, 'limit': per_page, 'total': len(all_files)}
    
    def _scan_recent_files(self, path, file_list, depth=0, max_depth=2):
        if depth > max_depth:
            return
        try:
            audio_names = []
            try:
                for name in os.listdir(path):
                    if name.startswith('.'):
                        continue
                    full_path = os.path.join(path, name)
                    if not os.path.isdir(full_path):
                        ext = self.get_file_ext(name)
                        if ext in self.audio_exts:
                            audio_names.append(os.path.splitext(name)[0])
            except:
                pass
            for name in os.listdir(path):
                if name.startswith('.'):
                    continue
                full_path = os.path.join(path, name)
                if os.path.isdir(full_path):
                    self._scan_recent_files(full_path, file_list, depth + 1, max_depth)
                else:
                    ext = self.get_file_ext(name)
                    if self._should_hide_file(name, path, audio_names):
                        continue
                    if (self.is_media_file(ext) or self.is_audio_file(ext) or 
                        self.is_image_file(ext) or self.is_list_file(ext) or
                        self.is_db_file(ext) or self.is_comic_file(ext) or
                        self.is_code_file(ext) or self.is_archive_file(ext) or
                        self.is_magnet_file(ext) or ext == 'txt'):
                        mtime = os.path.getmtime(full_path)
                        if time.time() - mtime < 7 * 24 * 3600:
                            file_list.append({'name': name, 'path': full_path, 'ext': ext, 'mtime': mtime})
        except:
            pass
    
    def _create_recent_item(self, f):
        if ComicReader.is_supported(f['name']):
            cover_url = ComicReader.get_cover_url(f['path'])
            size_bytes = os.path.getsize(f['path'])
            size_mb = f"{size_bytes / 1024 / 1024:.1f}MB" if size_bytes > 0 else ""
            return {
                'vod_id': f['path'],
                'vod_name': f"📚 {f['name']}",
                'vod_pic': cover_url or ComicReader._get_default_comic_icon(f['ext']),
                'vod_play_url': f"阅读${f['path']}",
                'vod_remarks': f"{f['ext'].upper()}漫画 | {size_mb}",
                'style': {'type': 'grid', 'ratio': 0.75},
                'vod_player': '画'
            }
        if self.is_image_file(f['ext']) or f['ext'].lower() in ['heic', 'heif']:
            return {
                'vod_id': self.URL_B64U_PREFIX + self.b64u_encode(self.PICS_PREFIX + "file://" + f['path']),
                'vod_name': f"🖼 {f['name']}",
                'vod_pic': f"file://{f['path']}",
                'vod_play_url': f"查看${self.PICS_PREFIX}file://{f['path']}",
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '画'
            }
        if self.is_audio_file(f['ext']):
            cover_url = self.get_list_cover(f['path'], allow_network=False)
            if self._is_real_cover(cover_url):
                display_pic = cover_url
            else:
                color = self.default_colors[hash(f['name']) % len(self.default_colors)]
                first_char = f['name'][0] if f['name'] else "🎵"
                display_pic = self._generate_colored_icon(color, first_char)
            has_lyrics = False
            audio_dir = os.path.dirname(f['path'])
            audio_name = os.path.splitext(f['name'])[0]
            for lrc_ext in self.lrc_exts:
                if os.path.exists(os.path.join(audio_dir, f"{audio_name}.{lrc_ext}")):
                    has_lyrics = True
                    break
            remarks = self._format_time(f['mtime'])
            if has_lyrics:
                remarks += ' 📝'
            return {
                'vod_id': self.URL_B64U_PREFIX + self.b64u_encode(self.MP3_PREFIX + f['path']),
                'vod_name': f"{f['name']}",
                'vod_pic': display_pic,
                'vod_play_url': f"播放${self.MP3_PREFIX + f['path']}",
                'vod_remarks': remarks,
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '听'
            }
        if self.is_media_file(f['ext']):
            return {
                'vod_id': f['path'],
                'vod_name': f"🎬 {f['name']}",
                'vod_pic': self.file_icons['video'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if self.is_lrc_file(f['ext']):
            return {
                'vod_id': f['path'],
                'vod_name': f"📝 {f['name']}",
                'vod_pic': self.file_icons['lyrics'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'json':
            return {
                'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"📋 {f['name']}",
                'vod_pic': self.file_icons['json'],
                'vod_remarks': self._format_time(f['mtime']),
                'vod_tag': 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'php':
            return {
                'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🐘 {f['name']}",
                'vod_pic': self.file_icons['php'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'py':
            return {
                'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🐍 {f['name']}",
                'vod_pic': self.file_icons['python'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'zip':
            return {
                'vod_id': f['path'],
                'vod_name': f"🗜️ {f['name']}",
                'vod_pic': self.file_icons['zip'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] in ['rar', '7z', 'tar', 'gz', 'bz2', 'xz']:
            icon_key = 'rar' if f['ext'] == 'rar' else 'archive'
            return {
                'vod_id': f['path'],
                'vod_name': f"🗜️ {f['name']}",
                'vod_pic': self.file_icons[icon_key],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] in ['m3u', 'm3u8']:
            colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
            color = colors[hash(f['name']) % len(colors)]
            first_char = f['name'][0].upper() if f['name'] else "M"
            icon_svg = self._generate_colored_icon(color, first_char)
            return {
                'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f['name'],
                'vod_pic': icon_svg,
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if self.is_db_file(f['ext']):
            return {
                'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🗄️ {f['name']}",
                'vod_pic': self.file_icons['database'],
                'vod_remarks': self._format_time(f['mtime']),
                'vod_tag': 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if self.is_magnet_file(f['ext']) or f['ext'] in ['xlsx', 'xls']:
            return {
                'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🧲 {f['name']}",
                'vod_pic': self.file_icons['magnet'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'txt':
            is_live = False
            is_novel = False
            url_count = 0
            try:
                with open(f['path'], 'r', encoding='utf-8', errors='ignore') as ff:
                    preview = ff.read(4096)
                is_live = self._is_txt_live_source(preview, f['path'])
                if not is_live:
                    is_novel = self._is_txt_novel(preview, f['path'])
                url_matches = re.findall(r'https?://[^\s\'"<>]+', preview)
                url_count = len(url_matches)
            except:
                pass
            
            is_magnet_txt = self._is_magnet_txt_file(f['path'])
            if is_magnet_txt:
                return {
                    'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f"🧲 {f['name']}",
                    'vod_pic': self.file_icons['magnet'],
                    'vod_remarks': self._format_time(f['mtime']),
                    'style': {'type': 'grid', 'ratio': 1}
                }
            elif is_live or url_count >= 2:
                colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
                color = colors[hash(f['name']) % len(colors)]
                first_char = f['name'][0].upper() if f['name'] else "T"
                icon_svg = self._generate_colored_icon(color, first_char)
                return {
                    'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f['name'],
                    'vod_pic': icon_svg,
                    'vod_remarks': self._format_time(f['mtime']),
                    'style': {'type': 'grid', 'ratio': 1}
                }
            elif is_novel:
                encoded = self.b64u_encode(f['path'])
                novel_url = f"{self.NOVEL_PREFIX}{encoded}"
                return {
                    'vod_id': novel_url,
                    'vod_name': f"📖 {f['name']}",
                    'vod_pic': self.file_icons['novel'],
                    'vod_remarks': self._format_time(f['mtime']),
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                }
            else:
                return {
                    'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f"📄 {f['name']}",
                    'vod_pic': self.file_icons['text'],
                    'vod_remarks': self._format_time(f['mtime']),
                    'style': {'type': 'grid', 'ratio': 1}
                }
        if f['ext'] in ['xml', 'html', 'htm', 'css', 'js', 'sh', 'bash']:
            return {
                'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"📄 {f['name']}",
                'vod_pic': self.file_icons['text'],
                'vod_remarks': self._format_time(f['mtime']),
                'style': {'type': 'grid', 'ratio': 1}
            }
        return {
            'vod_id': f['path'],
            'vod_name': f"📁 {f['name']}",
            'vod_pic': self.file_icons['file'],
            'vod_remarks': self._format_time(f['mtime']),
            'style': {'type': 'grid', 'ratio': 1}
        }
    
    def _format_time(self, timestamp):
        diff = time.time() - timestamp
        if diff < 3600:
            return f"{int(diff/60)}分钟前"
        elif diff < 86400:
            return f"{int(diff/3600)}小时前"
        else:
            return time.strftime('%m-%d %H:%M', time.localtime(timestamp))
    
    def _gallery_category_content(self, pg):
        vlist = []
        for idx, api in enumerate(self.gallery_apis):
            encoded_url = self.b64u_encode(api['url'])
            if '?' in api['url']:
                preview_url = f"{api['url']}&_r={random.randint(1, 999999)}&_t={int(time.time())}"
            else:
                preview_url = f"{api['url']}?_r={random.randint(1, 999999)}&_t={int(time.time())}"
            vlist.append({
                'vod_id': f"gallery_{api['type']}_{encoded_url}",
                'vod_name': api['name'],
                'vod_pic': preview_url,
                'vod_remarks': '点击查看50张',
                'style': {'type': 'grid', 'ratio': 0.75},
                'vod_player': '画'
            })
        return {'list': vlist, 'page': 1, 'pagecount': 1, 'limit': len(vlist), 'total': len(vlist)}
    
    def _gallery_detail(self, api_type, encoded_url):
        try:
            api_url = self.b64u_decode(encoded_url)
        except:
            return {'list': []}
        api_name = "图库"
        for api in self.gallery_apis:
            if api['url'] == api_url:
                api_name = api['name']
                break
        images = []
        for i in range(50):
            if '?' in api_url:
                rand_url = f"{api_url}&_r={random.randint(1, 999999)}&_t={int(time.time())}"
            else:
                rand_url = f"{api_url}?_r={random.randint(1, 999999)}&_t={int(time.time())}"
            images.append(rand_url)
        pics_protocol = self.PICS_PREFIX + '&&'.join(images)
        vod = {
            'vod_id': f"gallery_{api_type}_{encoded_url}",
            'vod_name': f"{api_name} (50张)",
            'vod_pic': images[0],
            'vod_play_from': '图片浏览',
            'vod_play_url': f"播放${pics_protocol}",
            'vod_remarks': '共50张图片',
            'style': {'type': 'list'},
            'vod_player': '画'
        }
        return {'list': [vod]}
    
    # ==================== 选择模式相关方法 ====================
    
    def _enable_select_mode(self, target_path):
        self.select_mode_enabled = True
        self.select_mode_dir = target_path
        self.selected_items = []
        self.current_select_index = 0
        self._current_filter_key = None
        return True
    
    def _disable_select_mode(self):
        self.select_mode_enabled = False
        self.select_mode_dir = None
        self.selected_items = []
        self.pending_rename_path = None
        self.pending_rename_is_dir = False
        self.current_select_index = 0
        self._current_filter_key = None
        return True
    
    def _clear_selected(self):
        self.selected_items = []
        return True
    
    def _select_all(self, current_path):
        files = self._scan_directory_simple(current_path)
        for f in files:
            if f['path'] not in self.selected_items:
                self.selected_items.append(f['path'])
        return True
    
    def _toggle_selection(self, file_path):
        if file_path in self.selected_items:
            self.selected_items.remove(file_path)
        else:
            self.selected_items.append(file_path)
        return True
    
    def _move_up(self):
        self.current_select_index -= 1
        if self.current_select_index < 0:
            self.current_select_index = 0
        return True
    
    def _move_down(self, max_index):
        self.current_select_index += 1
        if self.current_select_index >= max_index:
            self.current_select_index = max_index - 1 if max_index > 0 else 0
        return True
    
    def _select_current_with_filtered(self, filtered_files):
        if 0 <= self.current_select_index < len(filtered_files):
            file_path = filtered_files[self.current_select_index]['path']
            self._toggle_selection(file_path)
        return True
    
    def _clear_current_with_filtered(self, filtered_files):
        if 0 <= self.current_select_index < len(filtered_files):
            file_path = filtered_files[self.current_select_index]['path']
            if file_path in self.selected_items:
                self.selected_items.remove(file_path)
        return True
    
    def _copy_selected(self, current_dir):
        if not self.selected_items:
            return False, "没有选中任何文件"
        self.copy_buffer = {
            'type': 'copy',
            'paths': self.selected_items.copy(),
            'source_dir': current_dir
        }
        return True, f"📋 已复制 {len(self.selected_items)} 个文件/文件夹"
    
    def _move_selected(self, current_dir):
        if not self.selected_items:
            return False, "没有选中任何文件"
        self.copy_buffer = {
            'type': 'move',
            'paths': self.selected_items.copy(),
            'source_dir': current_dir
        }
        return True, f"✂️ 已标记移动 {len(self.selected_items)} 个文件/文件夹"
    
    def _paste_files(self, target_dir):
        if not self.copy_buffer:
            return False, "剪贴板为空，请先复制或移动文件"
        source_paths = self.copy_buffer['paths']
        operation_type = self.copy_buffer.get('type', 'copy')
        source_dir = self.copy_buffer.get('source_dir', '')
        success_count = 0
        fail_count = 0
        errors = []
        for src_path in source_paths:
            if not os.path.exists(src_path):
                fail_count += 1
                errors.append(f"源文件不存在: {os.path.basename(src_path)}")
                continue
            src_name = os.path.basename(src_path)
            dst_path = os.path.join(target_dir, src_name)
            if os.path.exists(dst_path):
                name, ext = os.path.splitext(src_name)
                counter = 1
                while True:
                    new_name = f"{name}_{counter}{ext}"
                    new_dst = os.path.join(target_dir, new_name)
                    if not os.path.exists(new_dst):
                        dst_path = new_dst
                        break
                    counter += 1
            try:
                if operation_type == 'move':
                    if os.path.isdir(src_path):
                        shutil.move(src_path, dst_path)
                    else:
                        shutil.move(src_path, dst_path)
                    self.dir_cache.pop(f"dir_{source_dir}", None)
                    self.dir_cache_time.pop(f"dir_{source_dir}", None)
                    self.audio_list_cache.pop(source_dir, None)
                    self.audio_list_cache_time.pop(source_dir, None)
                else:
                    if os.path.isdir(src_path):
                        shutil.copytree(src_path, dst_path)
                    else:
                        shutil.copy2(src_path, dst_path)
                success_count += 1
            except Exception as e:
                fail_count += 1
                errors.append(f"操作失败 {src_name}: {str(e)}")
        self.dir_cache.pop(f"dir_{target_dir}", None)
        self.dir_cache_time.pop(f"dir_{target_dir}", None)
        if operation_type == 'move' and success_count > 0:
            self.copy_buffer = None
        op_name = "移动" if operation_type == 'move' else "粘贴"
        result_msg = f"📋 {op_name}完成\n✅ 成功: {success_count} 个\n❌ 失败: {fail_count} 个"
        if errors:
            result_msg += "\n\n" + "\n".join(errors[:3])
        return True, result_msg
    
    def _rename_file(self, file_path, new_name, is_dir=False):
        if not os.path.exists(file_path):
            return False, "文件或文件夹不存在"
        old_dir = os.path.dirname(file_path)
        old_name = os.path.basename(file_path)
        if is_dir:
            new_full_name = new_name
        else:
            ext = os.path.splitext(old_name)[1]
            if '.' in new_name:
                new_full_name = new_name
            else:
                new_full_name = new_name + ext
        new_path = os.path.join(old_dir, new_full_name)
        if os.path.exists(new_path):
            return False, "目标文件或文件夹已存在"
        try:
            os.rename(file_path, new_path)
            self.dir_cache.pop(f"dir_{old_dir}", None)
            self.dir_cache_time.pop(f"dir_{old_dir}", None)
            if is_dir:
                self.dir_cache.pop(f"dir_{file_path}", None)
                self.dir_cache_time.pop(f"dir_{file_path}", None)
                self.audio_list_cache.pop(file_path, None)
                self.audio_list_cache_time.pop(file_path, None)
            if file_path in self.selected_items:
                self.selected_items.remove(file_path)
                self.selected_items.append(new_path)
            if self.select_mode_dir == file_path:
                self.select_mode_dir = new_path
            return True, f"重命名成功: {old_name} -> {new_full_name}"
        except Exception as e:
            return False, f"重命名失败: {str(e)}"
    
    def _rename_current(self, current_path):
        files = self._scan_directory_simple(current_path)
        if 0 <= self.current_select_index < len(files):
            file_path = files[self.current_select_index]['path']
            is_dir = os.path.isdir(file_path)
            return True, "", file_path, is_dir
        return False, "没有选中的文件", None, False
    
    def _get_select_result(self, message):
        return {
            'list': [{
                'vod_id': 'select_result',
                'vod_name': message,
                'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                'vod_remarks': '操作完成',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _get_select_error(self, message):
        return {
            'list': [{
                'vod_id': 'select_result',
                'vod_name': f'❌ {message}',
                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                'vod_remarks': '操作失败',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _delete_to_trash(self, file_path):
        try:
            if not os.path.exists(file_path):
                return False, "文件不存在"
            file_name = os.path.basename(file_path)
            unique_name = f"{int(time.time())}_{file_name}"
            trash_path = os.path.join(self.trash_dir, unique_name)
            os.rename(file_path, trash_path)
            audio_dir = os.path.dirname(file_path)
            audio_name = os.path.splitext(file_name)[0]
            for lrc_ext in self.lrc_exts:
                lrc_path = os.path.join(audio_dir, f"{audio_name}.{lrc_ext}")
                if os.path.exists(lrc_path):
                    lrc_trash_name = f"{int(time.time())}_{audio_name}.{lrc_ext}"
                    lrc_trash_path = os.path.join(self.trash_dir, lrc_trash_name)
                    os.rename(lrc_path, lrc_trash_path)
                lrc_path_upper = os.path.join(audio_dir, f"{audio_name}.{lrc_ext.upper()}")
                if os.path.exists(lrc_path_upper):
                    lrc_trash_name = f"{int(time.time())}_{audio_name}.{lrc_ext.upper()}"
                    lrc_trash_path = os.path.join(self.trash_dir, lrc_trash_name)
                    os.rename(lrc_path_upper, lrc_trash_path)
            cover_exts = ['jpg', 'jpeg', 'png', 'webp', 'gif']
            for cover_ext in cover_exts:
                cover_path = os.path.join(audio_dir, f"{audio_name}.{cover_ext}")
                if os.path.exists(cover_path):
                    cover_trash_name = f"{int(time.time())}_{audio_name}.{cover_ext}"
                    cover_trash_path = os.path.join(self.trash_dir, cover_trash_name)
                    os.rename(cover_path, cover_trash_path)
                cover_path_upper = os.path.join(audio_dir, f"{audio_name}.{cover_ext.upper()}")
                if os.path.exists(cover_path_upper):
                    cover_trash_name = f"{int(time.time())}_{audio_name}.{cover_ext.upper()}"
                    cover_trash_path = os.path.join(self.trash_dir, cover_trash_name)
                    os.rename(cover_path_upper, cover_trash_path)
            file_hash = hashlib.md5(file_path.encode()).hexdigest()
            cache_file = f"{COVER_CACHE_DIR}{file_hash}.jpg"
            if os.path.exists(cache_file):
                os.remove(cache_file)
            cache_file_hidden = f"{COVER_CACHE_DIR}.{file_hash}.jpg"
            if os.path.exists(cache_file_hidden):
                os.remove(cache_file_hidden)
            cover_record = CoverScanRecord.load_record()
            if file_hash in cover_record:
                del cover_record[file_hash]
                CoverScanRecord.save_record(cover_record)
            return True, f"已删除: {file_name} (及关联的封面和歌词)"
        except Exception as e:
            return False, f"删除失败: {e}"
    
    def _empty_trash(self):
        deleted_count = 0
        deleted_size = 0
        if os.path.exists(self.trash_dir):
            for item in os.listdir(self.trash_dir):
                if item == '.nomedia':
                    continue
                item_path = os.path.join(self.trash_dir, item)
                try:
                    if os.path.isfile(item_path):
                        file_size = os.path.getsize(item_path)
                        deleted_size += file_size
                        deleted_count += 1
                    elif os.path.isdir(item_path):
                        for root, dirs, files in os.walk(item_path):
                            for file in files:
                                file_path = os.path.join(root, file)
                                try:
                                    deleted_size += os.path.getsize(file_path)
                                    deleted_count += 1
                                except:
                                    pass
                except:
                    pass
            try:
                shutil.rmtree(self.trash_dir)
                os.makedirs(self.trash_dir, exist_ok=True)
                nomedia_path = os.path.join(self.trash_dir, '.nomedia')
                if not os.path.exists(nomedia_path):
                    with open(nomedia_path, 'w') as f:
                        f.write('# This file prevents media scanning in this directory\n')
            except Exception as e:
                for item in os.listdir(self.trash_dir):
                    if item == '.nomedia':
                        continue
                    item_path = os.path.join(self.trash_dir, item)
                    try:
                        if os.path.isfile(item_path):
                            os.remove(item_path)
                        elif os.path.isdir(item_path):
                            shutil.rmtree(item_path)
                    except:
                        pass
        if deleted_size > 1024 * 1024:
            size_str = f"{deleted_size / (1024 * 1024):.2f} MB"
        elif deleted_size > 1024:
            size_str = f"{deleted_size / 1024:.2f} KB"
        else:
            size_str = f"{deleted_size} B"
        result_msg = f"🗑️ 已清空回收站\n\n✅ 删除 {deleted_count} 个文件/文件夹\n释放空间: {size_str}"
        return {
            'list': [{
                'vod_id': 'empty_trash_result',
                'vod_name': result_msg,
                'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                'vod_remarks': '清空完成',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _create_delete_result(self, message, success=True):
        color = "#4CAF50" if success else "#F44336"
        icon = "✓" if success else "✗"
        return {
            'list': [{
                'vod_id': 'delete_result',
                'vod_name': message,
                'vod_pic': self._generate_colored_icon(color, icon),
                'vod_remarks': '操作完成' if success else '操作失败',
                'style': {'type': 'list'},
                'vod_player': '书'
            }],
            'page': 1,
            'pagecount': 1,
            'limit': 1,
            'total': 1
        }
    
    def _create_delete_result_with_back(self, message, back_path, current_pg=1):
        return {
            'list': [
                {
                    'vod_id': 'delete_result',
                    'vod_name': message,
                    'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                    'vod_remarks': '删除成功，可以继续删除其他文件',
                    'style': {'type': 'list'},
                    'vod_player': '书'
                },
                {
                    'vod_id': self.FOLDER_PREFIX + self.b64u_encode(back_path),
                    'vod_name': '⬅️ 点击返回目录（删除模式保持开启）',
                    'vod_pic': self.file_icons['folder'],
                    'vod_remarks': f'返回后列表已刷新，删除模式仍然开启，当前第{current_pg}页',
                    'style': {'type': 'list'},
                    'vod_player': '书'
                }
            ],
            'page': current_pg,
            'pagecount': 1,
            'limit': 2,
            'total': 2
        }
    
    def _enable_delete_mode(self, target_path):
        self.delete_mode_enabled = True
        self.delete_mode_dir = target_path
        self.select_mode_enabled = False
        self.select_mode_dir = None
        self.selected_items = []
        return True
    
    def _disable_delete_mode(self):
        self.delete_mode_enabled = False
        self.delete_mode_dir = None
        self._pending_return_dir = None
        return True
    
    def _delete_folder_to_trash(self, folder_path):
        try:
            if not os.path.exists(folder_path):
                return False, "文件夹不存在"
            if not os.path.isdir(folder_path):
                return False, "不是文件夹"
            folder_name = os.path.basename(folder_path)
            unique_name = f"{int(time.time())}_{folder_name}"
            trash_path = os.path.join(self.trash_dir, unique_name)
            shutil.move(folder_path, trash_path)
            self.dir_cache.pop(f"dir_{folder_path}", None)
            self.dir_cache_time.pop(f"dir_{folder_path}", None)
            self.audio_list_cache.pop(folder_path, None)
            self.audio_list_cache_time.pop(folder_path, None)
            cache_keys_to_delete = []
            for key in self.dir_cache.keys():
                if key.startswith(f"dir_{folder_path}"):
                    cache_keys_to_delete.append(key)
            for key in cache_keys_to_delete:
                self.dir_cache.pop(key, None)
                self.dir_cache_time.pop(key, None)
            return True, f"已删除文件夹: {folder_name} (及其所有内容)"
        except Exception as e:
            return False, f"删除文件夹失败: {e}"
    
    # ==================== 选择模式界面（修复版）- 所有文件项改为网格 ====================
    
    def _get_category_content_with_select_mode(self, tid, pg, filter, extend, current_path, filter_value=None):
        pg = int(pg) if pg else 1
        raw_files = self._scan_directory_simple(current_path)
        if filter_value:
            filtered_files = self._apply_filter_to_files(raw_files, filter_value)
        else:
            filtered_files = raw_files
        current_filter_key = filter_value or "no_filter"
        if current_filter_key != getattr(self, '_current_filter_key', None):
            print(f"[筛选变化] 旧筛选: {getattr(self, '_current_filter_key', None)} -> 新筛选: {current_filter_key}")
            self.current_select_index = 0
            if filter_value and filter_value != '全部':
                for idx, f in enumerate(filtered_files):
                    if f.get('match_score', 0) == 1:
                        self.current_select_index = idx
                        break
            self._current_filter_key = current_filter_key
        else:
            if self.current_select_index >= len(filtered_files) and filtered_files:
                self.current_select_index = len(filtered_files) - 1
            if self.current_select_index < 0 and filtered_files:
                self.current_select_index = 0
        if not filtered_files:
            if filter_value:
                filter_name = "全部数字" if filter_value == 'all_digits' else (f"数字 {filter_value}" if filter_value.isdigit() else filter_value.upper())
                return {
                    'list': [
                        {
                            'vod_id': 'select_mode_empty',
                            'vod_name': f'🔍 筛选 "{filter_name}" 没有匹配的文件',
                            'vod_pic': self._generate_colored_icon("#FF9800", "🔍"),
                            'vod_remarks': f'当前目录中没有以 {filter_name} 开头的文件',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        },
                        {
                            'vod_id': 'select_mode_status',
                            'vod_name': '✅ 选择模式已开启 | 点击此条关闭',
                            'vod_pic': self.select_icon,
                            'vod_remarks': '请在筛选栏使用 ↑ ↓ 移动光标，✅ 选中当前文件',
                            'vod_remarks_color': '#2196F3',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        }
                    ],
                    'page': pg,
                    'pagecount': 1,
                    'limit': 1,
                    'total': 0
                }
            else:
                return {
                    'list': [
                        {
                            'vod_id': 'select_mode_empty',
                            'vod_name': '📭 当前目录为空',
                            'vod_pic': self._generate_colored_icon("#FF9800", "📭"),
                            'vod_remarks': '没有文件可以操作',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        },
                        {
                            'vod_id': 'select_mode_status',
                            'vod_name': '✅ 选择模式已开启 | 点击此条关闭',
                            'vod_pic': self.select_icon,
                            'vod_remarks': '请在筛选栏使用 ↑ ↓ 移动光标，✅ 选中当前文件',
                            'vod_remarks_color': '#2196F3',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        }
                    ],
                    'page': pg,
                    'pagecount': 1,
                    'limit': 1,
                    'total': 0
                }
        total = len(filtered_files)
        per_page = 500
        start = (pg - 1) * per_page
        end = min(start + per_page, total)
        page_files = filtered_files[start:end]
        if self.current_select_index >= len(page_files) and page_files:
            self.current_select_index = len(page_files) - 1
        if self.current_select_index < 0 and page_files:
            self.current_select_index = 0
        vlist = []
        parent = os.path.dirname(current_path)
        if parent and parent != current_path:
            for i, root in enumerate(self.root_paths):
                if os.path.normpath(parent) == os.path.normpath(root.rstrip('/')):
                    parent_id = f"root_{i}"
                    parent_name = self.path_to_chinese.get(root, os.path.basename(parent))
                    break
            else:
                parent_id = self.FOLDER_PREFIX + self.b64u_encode(parent)
                parent_name = os.path.basename(parent)
            vlist.append({
                'vod_id': parent_id,
                'vod_name': f'⬅️ 返回 {parent_name}',
                'vod_pic': self.file_icons['folder'],
                'vod_remarks': '',
                'style': {'type': 'grid', 'ratio': 1}
            })
        if filter_value:
            filter_name = "全部数字" if filter_value == 'all_digits' else (f"数字 {filter_value}" if filter_value.isdigit() else filter_value.upper())
            matched_count = sum(1 for f in filtered_files if f.get('match_score', 0) == 1)
            vlist.append({
                'vod_id': 'filter_info',
                'vod_name': f'🔍 当前筛选: {filter_name} | 匹配 {matched_count} / {total} 个文件',
                'vod_pic': self._generate_colored_icon("#4CAF50", "🔍"),
                'vod_remarks': f'光标位置: {self.current_select_index + 1}/{len(page_files)} | 使用↑↓移动，☑️选中',
                'style': {'type': 'list'},
                'vod_player': '书'
            })
        selected_count = len(self.selected_items)
        if self.copy_buffer:
            if self.copy_buffer.get('type') == 'move':
                clipboard_info = f"✂️ 待移动 {len(self.copy_buffer['paths'])} 个"
            else:
                clipboard_info = f"📋 待粘贴 {len(self.copy_buffer['paths'])} 个"
        else:
            clipboard_info = "📭 剪贴板为空"
        vlist.append({
            'vod_id': 'select_mode_status',
            'vod_name': f'✅ 已选中 {selected_count} 个 | 光标: {self.current_select_index + 1}/{len(page_files)}',
            'vod_pic': self.select_icon,
            'vod_remarks': f'{clipboard_info} | ☑️选中当前 ❌取消当前 ⭐全部选中 ✂️剪切 📌粘贴 ✏️重命名',
            'vod_remarks_color': '#2196F3',
            'style': {'type': 'list'},
            'vod_player': '书'
        })
        current_file_full = ""
        if 0 <= self.current_select_index < len(page_files):
            current_file_full = page_files[self.current_select_index]['name']
            if len(current_file_full) > 60:
                current_file_full = current_file_full[:57] + "..."
        vlist.append({
            'vod_id': 'current_file_display',
            'vod_name': f'当前光标: ▶️【{current_file_full}】◀️',
            'vod_pic': self.TRANSPARENT_GIF,
            'vod_remarks': '↑ ↓ 移动光标，☑️ 选中当前文件',
            'vod_remarks_color': '#FF9800',
            'style': {'type': 'list'},
            'vod_player': '书'
        })
        for idx, f in enumerate(page_files):
            is_selected = f['path'] in self.selected_items
            is_cursor = (idx == self.current_select_index)
            cursor_mark = "▶️" if is_cursor else "    "
            select_mark = "☑️" if is_selected else "⬜️"
            if is_cursor:
                display_name = f"{cursor_mark} {select_mark} 【{f['name']}】 ◀️"
            else:
                display_name = f"{cursor_mark} {select_mark} {f['name']}"
            if f['is_dir']:
                vlist.append({
                    'vod_id': f['path'],
                    'vod_name': f"📁 {display_name}",
                    'vod_pic': self.file_icons['folder'],
                    'vod_remarks': '文件夹',
                    'style': {'type': 'grid', 'ratio': 1}
                })
            elif self.is_audio_file(f['ext']):
                cover_url = self.get_list_cover(f['path'], allow_network=False)
                if self._is_real_cover(cover_url):
                    display_pic = cover_url
                else:
                    color = self.default_colors[hash(f['name']) % len(self.default_colors)]
                    first_char = f['name'][0] if f['name'] else "🎵"
                    display_pic = self._generate_colored_icon(color, first_char)
                vlist.append({
                    'vod_id': f['path'],
                    'vod_name': f"{display_name}",
                    'vod_pic': display_pic,
                    'vod_play_url': f"播放${self.MP3_PREFIX + f['path']}",
                    'vod_remarks': '音乐 | 点击播放',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '听'
                })
            elif self.is_image_file(f['ext']) or f['ext'].lower() in ['heic', 'heif']:
                vlist.append({
                    'vod_id': f['path'],
                    'vod_name': f"🖼 {display_name}",
                    'vod_pic': f"file://{f['path']}",
                    'vod_play_url': f"查看${self.PICS_PREFIX}file://{f['path']}",
                    'vod_remarks': '图片 | 点击查看',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '画'
                })
            elif self.is_media_file(f['ext']):
                vlist.append({
                    'vod_id': f['path'],
                    'vod_name': f"🎬 {display_name}",
                    'vod_pic': self.file_icons['video'],
                    'vod_remarks': '视频 | 点击播放',
                    'style': {'type': 'grid', 'ratio': 1}
                })
            elif ComicReader.is_supported(f['name']):
                cover_url = ComicReader.get_cover_url(f['path'])
                vlist.append({
                    'vod_id': f['path'],
                    'vod_name': f"📚 {display_name}",
                    'vod_pic': cover_url or ComicReader._get_default_comic_icon(f['ext']),
                    'vod_remarks': '漫画 | 点击阅读',
                    'style': {'type': 'grid', 'ratio': 0.75},
                    'vod_player': '画'
                })
            elif self.is_magnet_file(f['ext']) or f['ext'] in ['xlsx', 'xls']:
                vlist.append({
                    'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f"🧲 {display_name}",
                    'vod_pic': self.file_icons['magnet'],
                    'vod_remarks': '磁力/电驴链接 | 点击查看',
                    'style': {'type': 'grid', 'ratio': 1}
                })
            else:
                is_novel = False
                if f['ext'] == 'txt':
                    try:
                        with open(f['path'], 'r', encoding='utf-8', errors='ignore') as ff:
                            preview = ff.read(4096)
                        is_novel = self._is_txt_novel(preview, f['path'])
                    except:
                        pass
                if is_novel:
                    encoded = self.b64u_encode(f['path'])
                    novel_url = f"{self.NOVEL_PREFIX}{encoded}"
                    vlist.append({
                        'vod_id': novel_url,
                        'vod_name': f"📖 {display_name}",
                        'vod_pic': self.file_icons['novel'],
                        'vod_remarks': '小说 | 点击阅读',
                        'style': {'type': 'grid', 'ratio': 1},
                        'vod_player': '书'
                    })
                else:
                    vlist.append({
                        'vod_id': f['path'],
                        'vod_name': f"📄 {display_name}",
                        'vod_pic': self.file_icons['file'],
                        'vod_remarks': f'{f["ext"].upper()}文件 | 点击打开' if f['ext'] else '文件 | 点击打开',
                        'style': {'type': 'grid', 'ratio': 1}
                    })
        pagecount = (total + per_page - 1) // per_page if total > 0 else 1
        return {
            'list': vlist,
            'page': pg,
            'pagecount': pagecount,
            'limit': per_page,
            'total': total
        }
    
    # ==================== 删除模式界面 - 所有文件项改为网格 ====================
    
    def _get_category_content_with_delete_mode(self, tid, pg, filter, extend, current_path, filter_value=None):
        pg = int(pg) if pg else 1
        files = self._scan_directory_simple(current_path)
        if filter_value:
            files = self._apply_filter_to_files(files, filter_value)
        if not files:
            if filter_value:
                filter_name = "全部数字" if filter_value == 'all_digits' else (f"数字 {filter_value}" if filter_value.isdigit() else filter_value.upper())
                return {
                    'list': [
                        {
                            'vod_id': 'delete_mode_empty',
                            'vod_name': f'🔍 筛选 "{filter_name}" 没有匹配的文件',
                            'vod_pic': self._generate_colored_icon("#FF9800", "🔍"),
                            'vod_remarks': f'当前目录中没有以 {filter_name} 开头的文件',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        },
                        {
                            'vod_id': self.FOLDER_PREFIX + self.b64u_encode(current_path),
                            'vod_name': '⬅️ 点击返回上级目录',
                            'vod_pic': self.file_icons['folder'],
                            'vod_remarks': '返回后删除模式保持开启',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        }
                    ],
                    'page': pg,
                    'pagecount': 1,
                    'limit': 1,
                    'total': 0
                }
            else:
                return {
                    'list': [
                        {
                            'vod_id': 'delete_mode_empty',
                            'vod_name': '📭 当前目录为空',
                            'vod_pic': self._generate_colored_icon("#FF9800", "📭"),
                            'vod_remarks': '没有文件或文件夹可以删除',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        },
                        {
                            'vod_id': self.FOLDER_PREFIX + self.b64u_encode(current_path),
                            'vod_name': '⬅️ 点击返回上级目录',
                            'vod_pic': self.file_icons['folder'],
                            'vod_remarks': '返回后删除模式保持开启',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        }
                    ],
                    'page': pg,
                    'pagecount': 1,
                    'limit': 1,
                    'total': 0
                }
        total = len(files)
        per_page = 500
        start = (pg - 1) * per_page
        end = min(start + per_page, total)
        page_files = files[start:end]
        vlist = []
        parent = os.path.dirname(current_path)
        if parent and parent != current_path:
            for i, root in enumerate(self.root_paths):
                if os.path.normpath(parent) == os.path.normpath(root.rstrip('/')):
                    parent_id = f"root_{i}"
                    parent_name = self.path_to_chinese.get(root, os.path.basename(parent))
                    break
            else:
                parent_id = self.FOLDER_PREFIX + self.b64u_encode(parent)
                parent_name = os.path.basename(parent)
            vlist.append({
                'vod_id': parent_id,
                'vod_name': f'⬅️ 返回 {parent_name}',
                'vod_pic': self.file_icons['folder'],
                'vod_remarks': '',
                'style': {'type': 'grid', 'ratio': 1}
            })
        if filter_value:
            filter_name = "全部数字" if filter_value == 'all_digits' else (f"数字 {filter_value}" if filter_value.isdigit() else filter_value.upper())
            vlist.append({
                'vod_id': 'filter_info',
                'vod_name': f'🔍 当前筛选: {filter_name} | 匹配 {total} 个文件',
                'vod_pic': self._generate_colored_icon("#4CAF50", "🔍"),
                'vod_remarks': '删除模式 + 字母/数字筛选',
                'style': {'type': 'list'},
                'vod_player': '书'
            })
        vlist.append({
            'vod_id': 'delete_mode_status',
            'vod_name': '🔴 删除模式已开启（点击此条关闭）',
            'vod_pic': self.delete_icon,
            'vod_remarks': '⚠️ 点击文件/文件夹将移动到回收站，点击此条关闭',
            'vod_remarks_color': '#F44336',
            'style': {'type': 'list'},
            'vod_player': '书'
        })
        for f in page_files:
            if f['is_dir']:
                vlist.append({
                    'vod_id': f'delete_folder_{self.b64u_encode(f["path"])}',
                    'vod_name': f"📁 {f['name']}",
                    'vod_pic': self.file_icons['folder'],
                    'vod_remarks': '🗑️ 点击删除整个文件夹',
                    'vod_remarks_color': '#F44336',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                })
            elif self.is_audio_file(f['ext']):
                cover_url = self.get_list_cover(f['path'], allow_network=False)
                if self._is_real_cover(cover_url):
                    display_pic = cover_url
                else:
                    color = self.default_colors[hash(f['name']) % len(self.default_colors)]
                    first_char = f['name'][0] if f['name'] else "🎵"
                    display_pic = self._generate_colored_icon(color, first_char)
                vlist.append({
                    'vod_id': f'delete_file_{self.b64u_encode(f["path"])}',
                    'vod_name': f"{f['name']}",
                    'vod_pic': display_pic,
                    'vod_remarks': '🗑️ 点击删除',
                    'vod_remarks_color': '#F44336',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                })
            elif self.is_image_file(f['ext']) or f['ext'].lower() in ['heic', 'heif']:
                vlist.append({
                    'vod_id': f'delete_file_{self.b64u_encode(f["path"])}',
                    'vod_name': f"🖼 {f['name']}",
                    'vod_pic': f"file://{f['path']}",
                    'vod_remarks': '🗑️ 点击删除',
                    'vod_remarks_color': '#F44336',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                })
            elif self.is_media_file(f['ext']):
                vlist.append({
                    'vod_id': f'delete_file_{self.b64u_encode(f["path"])}',
                    'vod_name': f"🎬 {f['name']}",
                    'vod_pic': self.file_icons['video'],
                    'vod_remarks': '🗑️ 点击删除',
                    'vod_remarks_color': '#F44336',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                })
            else:
                vlist.append({
                    'vod_id': f'delete_file_{self.b64u_encode(f["path"])}',
                    'vod_name': f"📄 {f['name']}",
                    'vod_pic': self.file_icons['file'],
                    'vod_remarks': f'🗑️ 点击删除 - {f["ext"].upper()}' if f['ext'] else '🗑️ 点击删除',
                    'vod_remarks_color': '#F44336',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                })
        pagecount = (total + per_page - 1) // per_page if total > 0 else 1
        return {
            'list': vlist,
            'page': pg,
            'pagecount': pagecount,
            'limit': per_page,
            'total': total
        }
    
    # ==================== 普通模式界面 - 所有文件项改为网格 ====================
    
    def _get_category_content_normal(self, tid, pg, filter, extend, current_path, filter_value=None):
        pg = int(pg) if pg else 1
        cache_key = f"dir_{current_path}"
        if cache_key in self.dir_cache and time.time() - self.dir_cache_time.get(cache_key, 0) < 3600:
            files = self.dir_cache[cache_key]
        else:
            files = self.scan_directory(current_path)
            self.dir_cache[cache_key] = files
            self.dir_cache_time[cache_key] = time.time()
        if filter_value and filter_value != '全部':
            for f in files:
                name = f['name']
                f['match_score'] = 0
                if not name:
                    continue
                first_char = name[0]
                if filter_value == 'all_digits':
                    if first_char.isdigit():
                        f['match_score'] = 1
                elif filter_value.isdigit():
                    if first_char.isdigit() and first_char == filter_value:
                        f['match_score'] = 1
                else:
                    if first_char.upper() == filter_value.upper():
                        f['match_score'] = 1
                    elif '\u4e00' <= first_char <= '\u9fff':
                        pinyin_initial = _get_chinese_pinyin_initial(name[0])
                        if pinyin_initial == filter_value.upper():
                            f['match_score'] = 1
            files.sort(key=lambda x: (-x.get('match_score', 0), not x['is_dir'], x['name'].lower()))
        else:
            files.sort(key=lambda x: (not x['is_dir'], x['name'].lower()))
        total = len(files)
        per_page = 500
        start = (pg - 1) * per_page
        end = min(start + per_page, total)
        page_files = files[start:end]
        audio_paths = []
        comic_paths = []
        for f in page_files:
            if not f['is_dir']:
                if self.is_audio_file(f['ext']):
                    audio_paths.append(f['path'])
                elif ComicReader.is_supported(f['name']):
                    comic_paths.append(f['path'])
        # 列表同步只查本地/缓存（秒开）；本页没封面的丢后台限速补齐，退出重进即可看到
        if audio_paths:
            self._bg_preload_page_covers(audio_paths)
        for comic_path in comic_paths[:50]:
            self.preload_executor.submit(ComicReader.get_cover_url, comic_path)
        vlist = []
        parent_item = self._create_parent_item(current_path)
        if parent_item:
            vlist.append(parent_item)
        if filter_value and filter_value != '全部':
            if filter_value == 'all_digits':
                filter_name = '全部数字'
                icon_emoji = "❄️"
                icon_color = "#FF9800"
            elif filter_value.isdigit():
                filter_name = f'数字 {filter_value}'
                icon_emoji = "❄️"
                icon_color = "#FF9800"
            else:
                filter_name = filter_value.upper()
                icon_emoji = "☀️"
                icon_color = "#4CAF50"
            matched_count = sum(1 for f in files if f.get('match_score', 0) == 1)
            info_item = {
                'vod_id': 'filter_info',
                'vod_name': f'{icon_emoji} 筛选: {filter_name}  |  匹配 {matched_count} / 共 {total} 个文件',
                'vod_pic': self._generate_colored_icon(icon_color, "🔍"),
                'vod_remarks': f'📌 匹配的排在前面',
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '书'
            }
            vlist.insert(1 if parent_item else 0, info_item)
        for f in page_files:
            item = self._create_file_item_with_flags(f)
            if item:
                vlist.append(item)
        pagecount = (total + per_page - 1) // per_page if total > 0 else 1
        return {
            'list': vlist,
            'page': pg,
            'pagecount': pagecount,
            'limit': per_page,
            'total': total
        }
    
    def _create_parent_item(self, current_path):
        parent = os.path.dirname(current_path)
        for root in self.root_paths:
            if os.path.normpath(current_path) == os.path.normpath(root.rstrip('/')):
                return None
        if not parent or parent == current_path:
            return None
        for i, root in enumerate(self.root_paths):
            if os.path.normpath(parent) == os.path.normpath(root.rstrip('/')):
                parent_id = f"root_{i}"
                parent_name = self.path_to_chinese.get(root, os.path.basename(parent))
                break
        else:
            parent_id = self.FOLDER_PREFIX + self.b64u_encode(parent)
            parent_name = os.path.basename(parent)
        return {
            'vod_id': parent_id,
            'vod_name': f'⬅️ 返回 {parent_name}',
            'vod_pic': self.file_icons['folder'],
            'vod_remarks': '',
            'vod_tag': 'folder',
            'style': {'type': 'grid', 'ratio': 1}
        }
    
    def _create_file_item_with_flags(self, f):
        icon = self.get_file_icon(f['ext'], f['is_dir'])
        if f['is_dir']:
            return {
                'vod_id': self.FOLDER_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"{icon} {f['name']}",
                'vod_pic': self.file_icons['folder'],
                'vod_remarks': '文件夹',
                'vod_tag': 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if ComicReader.is_supported(f['name']):
            cover_url = ComicReader.get_cover_url(f['path'])
            size_bytes = os.path.getsize(f['path'])
            size_mb = f"{size_bytes / 1024 / 1024:.1f}MB" if size_bytes > 0 else ""
            remarks = f'{f["ext"].upper()}漫画'
            if size_mb:
                remarks += f' | {size_mb}'
            self.preload_executor.submit(ComicReader.get_cover_url, f['path'])
            return {
                'vod_id': f['path'],
                'vod_name': f"📚 {f['name']}",
                'vod_pic': cover_url or ComicReader._get_default_comic_icon(f['ext']),
                'vod_play_url': f"阅读${f['path']}",
                'vod_remarks': remarks,
                'vod_tag': 'comic',
                'style': {'type': 'grid', 'ratio': 0.75},
                'vod_player': '画'
            }
        has_local_lyrics = False
        has_local_cover = False
        if self.is_audio_file(f['ext']):
            audio_dir = os.path.dirname(f['path'])
            audio_name = os.path.splitext(f['name'])[0]
            for lrc_ext in self.lrc_exts:
                if os.path.exists(os.path.join(audio_dir, f"{audio_name}.{lrc_ext}")):
                    has_local_lyrics = True
                    break
                if os.path.exists(os.path.join(audio_dir, f"{audio_name}.{lrc_ext.upper()}")):
                    has_local_lyrics = True
                    break
            exact_names = [
                f"{audio_name}.jpg", f"{audio_name}.jpeg", f"{audio_name}.png",
                f"{audio_name}.webp", f"{audio_name}.gif",
                f"{audio_name}.JPG", f"{audio_name}.JPEG", f"{audio_name}.PNG"
            ]
            for cover_name in exact_names:
                cover_path = os.path.join(audio_dir, cover_name)
                if os.path.exists(cover_path) and os.path.isfile(cover_path):
                    has_local_cover = True
                    break
        if self.is_image_file(f['ext']) or f['ext'].lower() in ['heic', 'heif']:
            return {
                'vod_id': f['path'],
                'vod_name': f"🖼 {f['name']}",
                'vod_pic': f"file://{f['path']}",
                'vod_play_url': f"查看${self.PICS_PREFIX}file://{f['path']}",
                'vod_remarks': '照片',
                'vod_tag': 'image',
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '画'
            }
        if self.is_audio_file(f['ext']):
            cover_url = self.get_list_cover(f['path'], allow_network=False)
            if self._is_real_cover(cover_url):
                display_pic = cover_url
            else:
                color = self.default_colors[hash(f['name']) % len(self.default_colors)]
                first_char = f['name'][0] if f['name'] else "🎵"
                display_pic = self._generate_colored_icon(color, first_char)
            remarks = '音频'
            if has_local_lyrics:
                remarks += ' 📝'
            if has_local_cover:
                remarks += ' 🖼'
            return {
                'vod_id': f['path'],
                'vod_name': f"{f['name']}",
                'vod_pic': display_pic,
                'vod_play_url': f"播放${self.MP3_PREFIX + f['path']}",
                'vod_remarks': remarks,
                'vod_tag': 'audio',
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '听'
            }
        if self.is_media_file(f['ext']):
            if str(f['ext']).lower() == 'm3u8' and self._m3u8_looks_like_channel_list(f['path']):
                # 明明是频道列表的 .m3u8，按本地直播源处理（分类 → 频道）
                return {
                    'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f['name'],
                    'vod_pic': self.file_icons['video'],
                    'vod_remarks': '直播源',
                    'vod_tag': 'folder',
                    'style': {'type': 'grid', 'ratio': 1}
                }
            return {
                'vod_id': f['path'],
                'vod_name': f"🎬 {f['name']}",
                'vod_pic': self.file_icons['video'],
                'vod_remarks': '视频',
                'vod_tag': 'video',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if self.is_lrc_file(f['ext']):
            return {
                'vod_id': f['path'],
                'vod_name': f"📝 {f['name']}",
                'vod_pic': self.file_icons['lyrics'],
                'vod_remarks': '歌词',
                'vod_tag': 'lrc',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'json':
            return {
                'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"📋 {f['name']}",
                'vod_pic': self.file_icons['json'],
                'vod_remarks': 'JSON数据',
                'vod_tag': 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'php':
            return {
                'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🐘 {f['name']}",
                'vod_pic': self.file_icons['php'],
                'vod_remarks': 'PHP文件',
                'vod_tag': 'php',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'py':
            return {
                'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🐍 {f['name']}",
                'vod_pic': self.file_icons['python'],
                'vod_remarks': 'Python文件',
                'vod_tag': 'python',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'zip':
            return {
                'vod_id': f['path'],
                'vod_name': f"🗜️ {f['name']}",
                'vod_pic': self.file_icons['zip'],
                'vod_remarks': 'ZIP压缩包',
                'vod_tag': 'zip',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] in ['rar', '7z', 'tar', 'gz', 'bz2', 'xz']:
            icon_key = 'rar' if f['ext'] == 'rar' else 'archive'
            return {
                'vod_id': f['path'],
                'vod_name': f"🗜️ {f['name']}",
                'vod_pic': self.file_icons[icon_key],
                'vod_remarks': f'{f["ext"].upper()}压缩包',
                'vod_tag': 'archive',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] in ['m3u', 'm3u8']:
            colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
            color = colors[hash(f['name']) % len(colors)]
            first_char = f['name'][0].upper() if f['name'] else "M"
            icon_svg = self._generate_colored_icon(color, first_char)
            return {
                'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f['name'],
                'vod_pic': icon_svg,
                'vod_remarks': '播放列表',
                'vod_tag': 'playlist' if self._m3u_is_media_playlist(f['path']) else 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if self.is_db_file(f['ext']):
            return {
                'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🗄️ {f['name']}",
                'vod_pic': self.file_icons['database'],
                'vod_remarks': '数据库',
                'vod_tag': 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if self.is_magnet_file(f['ext']) or f['ext'] in ['xlsx', 'xls']:
            return {
                'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"🧲 {f['name']}",
                'vod_pic': self.file_icons['magnet'],
                'vod_remarks': '磁力/电驴链接',
                'vod_tag': 'folder',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext'] == 'txt':
            is_live_source = False
            is_novel = False
            url_count = 0
            content_preview = ""
            try:
                with open(f['path'], 'r', encoding='utf-8', errors='ignore') as ff:
                    content_preview = ff.read(4096)
                is_live_source = self._is_txt_live_source(content_preview, f['path'])
                if not is_live_source:
                    is_novel = self._is_txt_novel(content_preview, f['path'])
                url_matches = re.findall(r'https?://[^\s\'"<>]+', content_preview)
                url_count = len(url_matches)
            except:
                pass
            
            if self._is_magnet_txt_file(f['path']):
                return {
                    'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f"🧲 {f['name']}",
                    'vod_pic': self.file_icons['magnet'],
                    'vod_remarks': '磁力/电驴链接',
                    'vod_tag': 'folder',
                    'style': {'type': 'grid', 'ratio': 1}
                }
            elif is_live_source or url_count >= 2:
                colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
                color = colors[hash(f['name']) % len(colors)]
                first_char = f['name'][0].upper() if f['name'] else "T"
                icon_svg = self._generate_colored_icon(color, first_char)
                return {
                    'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']),
                    'vod_name': f['name'],
                    'vod_pic': icon_svg,
                    'vod_remarks': f'直播源 ({url_count}个链接)',
                    'vod_tag': 'folder',
                    'style': {'type': 'grid', 'ratio': 1}
                }
            elif is_novel:
                encoded = self.b64u_encode(f['path'])
                novel_url = f"{self.NOVEL_PREFIX}{encoded}"
                return {
                    'vod_id': novel_url,
                    'vod_name': f"📖 {f['name']}",
                    'vod_pic': self.file_icons['novel'],
                    'vod_play_url': f"阅读${novel_url}",
                    'vod_remarks': '小说',
                    'vod_tag': 'novel',
                    'style': {'type': 'grid', 'ratio': 1},
                    'vod_player': '书'
                }
            else:
                encoded = self.b64u_encode(f['path'])
                return {
                    'vod_id': self.TEXT_PREFIX + encoded,
                    'vod_name': f"📄 {f['name']}",
                    'vod_pic': self.file_icons['text'],
                    'vod_remarks': '文本文件',
                    'vod_tag': 'text',
                    'style': {'type': 'grid', 'ratio': 1}
                }
        if f['ext'] in ['xml', 'html', 'htm', 'css', 'js', 'sh', 'bash']:
            return {
                'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']),
                'vod_name': f"📄 {f['name']}",
                'vod_pic': self.file_icons['text'],
                'vod_remarks': '代码文件',
                'vod_tag': 'code',
                'style': {'type': 'grid', 'ratio': 1}
            }
        if f['ext']:
            return {
                'vod_id': f['path'],
                'vod_name': f"📁 {f['name']}",
                'vod_pic': self.file_icons['file'],
                'vod_remarks': f'{f["ext"].upper()}文件',
                'vod_tag': 'unknown',
                'style': {'type': 'grid', 'ratio': 1}
            }
        else:
            return {
                'vod_id': f['path'],
                'vod_name': f"📁 {f['name']}",
                'vod_pic': self.file_icons['file'],
                'vod_remarks': '无扩展名',
                'vod_tag': 'unknown',
                'style': {'type': 'grid', 'ratio': 1}
            }
    
    # ==================== detailContent ====================
    
    def detailContent(self, ids):
        id_val = ids[0]
        if id_val in ['web_action', 'web_tool', 'web_bookmarks']:
            return self.web_action_browser.get_category_content(id_val, 1)
        if id_val.startswith('{') and ('actionId' in id_val or '"action"' in id_val):
            try:
                result = self.web_action_browser.handle_action(id_val)
                if result:
                    return result
            except:
                pass
        if id_val.startswith('{') and '"actionId":' in id_val:
            try:
                action_config = json.loads(id_val)
                if action_config.get('actionId') == '单项输入':
                    return {'list': []}
            except:
                pass
        if id_val.endswith('.epub') or id_val.endswith('.pdf'):
            if os.path.isfile(id_val) and ComicReader.is_supported(os.path.basename(id_val)):
                result = ComicReader.get_comic_detail(id_val, os.path.basename(id_val))
                if result and result.get('list'):
                    return result
        if id_val == 'select_mode_status':
            self._disable_select_mode()
            if self.select_mode_dir and os.path.isdir(self.select_mode_dir):
                return self.categoryContent(self.select_mode_dir, self._current_page, None, None)
            return {'list': []}
        if id_val == 'delete_mode_status':
            self._disable_delete_mode()
            current_dir = getattr(self, '_pending_return_dir', None)
            if current_dir and os.path.isdir(current_dir):
                return {
                    'list': [{
                        'vod_id': self.FOLDER_PREFIX + self.b64u_encode(current_dir),
                        'vod_name': '🟢 删除模式已关闭，点击返回目录',
                        'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                        'vod_remarks': '返回后删除模式已关闭',
                        'style': {'type': 'list'},
                        'vod_player': '书'
                    }],
                    'page': self._current_page,
                    'pagecount': 1
                }
            else:
                return {
                    'list': [{
                        'vod_id': 'delete_mode_closed',
                        'vod_name': '🟢 删除模式已关闭',
                        'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                        'vod_remarks': '现在点击文件正常打开，不会删除',
                        'style': {'type': 'list'},
                        'vod_player': '书'
                    }],
                    'page': self._current_page,
                    'pagecount': 1
                }
        system_status_ids = [
            'delete_mode_status', 'filter_info', 'clear_result', 
            'clear_lyrics_result', 'clear_radio_result', 'empty_trash_result',
            'delete_result', 'info', 'delete_mode_closed', 'clear_comic_result', 'action_result',
            'select_result', 'select_mode_empty', 'select_mode_status', 'select_mode_error',
            'current_file_display'
        ]
        if id_val in system_status_ids:
            return {'list': [{
                'vod_id': 'info',
                'vod_name': 'ℹ️ 系统状态提示',
                'vod_pic': self._generate_colored_icon("#2196F3", "ℹ️"),
                'vod_remarks': '这是状态提示信息，不可删除',
                'style': {'type': 'list'},
                'vod_player': '书'
            }]}
        if id_val.startswith('delete_file_'):
            encoded_path = id_val[len('delete_file_'):]
            file_path = self.b64u_decode(encoded_path)
            success, msg = self._delete_to_trash(file_path)
            current_pg = self._current_page
            if success:
                dir_path = os.path.dirname(file_path)
                self.dir_cache.pop(f"dir_{dir_path}", None)
                self.dir_cache_time.pop(f"dir_{dir_path}", None)
                self.audio_list_cache.pop(dir_path, None)
                self.audio_list_cache_time.pop(dir_path, None)
                self._pending_return_dir = dir_path
                return self._create_delete_result_with_back(msg, dir_path, current_pg)
            else:
                return self._create_delete_result(msg, False)
        if id_val.startswith('delete_folder_'):
            encoded_path = id_val[len('delete_folder_'):]
            folder_path = self.b64u_decode(encoded_path)
            success, msg = self._delete_folder_to_trash(folder_path)
            current_pg = self._current_page
            if success:
                parent_dir = os.path.dirname(folder_path)
                self.dir_cache.pop(f"dir_{parent_dir}", None)
                self.dir_cache_time.pop(f"dir_{parent_dir}", None)
                self._pending_return_dir = parent_dir
                return self._create_delete_result_with_back(msg, parent_dir, current_pg)
            else:
                return self._create_delete_result(msg, False)
        if id_val.startswith("short_video_"):
            encoded_url = id_val[len("short_video_"):]
            return self._short_video_detail(encoded_url)
        try:
            radio_id = int(id_val)
            if radio_id > 100:
                return self._radio_detail_content(str(radio_id))
        except:
            pass
        if id_val.startswith("radio_play_"):
            radio_id = id_val[len("radio_play_"):]
            return self._radio_detail_content(radio_id)
        if id_val.startswith("gallery_"):
            parts = id_val.split('_', 2)
            if len(parts) >= 3:
                return self._gallery_detail(parts[1], parts[2])
        if id_val == 'add_custom_api':
            return self._handle_add_custom_api()
        if id_val.startswith(self.LIVE_PREFIX):
            source_id = self.b64u_decode(id_val[len(self.LIVE_PREFIX):])
            return self._live_source_detail(source_id)
        if id_val.startswith(self.NOVEL_PREFIX):
            encoded = id_val[len(self.NOVEL_PREFIX):]
            file_path = self.b64u_decode(encoded)
            self.novel_path_cache[encoded] = file_path
            vod_data = self._handle_novel_detail(file_path, id_val, encoded)
            if vod_data and "list" in vod_data and len(vod_data["list"]) > 0:
                vod_data["list"][0]["vod_player"] = "书"
            return vod_data
        if id_val.startswith(self.MAGNET_ENTRY_PREFIX):
            return self._handle_magnet_link_detail(id_val)
        if id_val.startswith(self.MAGNET_MORE_PREFIX):
            return self._handle_magnet_more(id_val)
        if id_val.startswith(self.MAGNET_PREFIX):
            file_path = self.b64u_decode(id_val[len(self.MAGNET_PREFIX):])
            return self._handle_magnet_detail(file_path, id_val)
        if id_val.startswith(self.TEXT_PREFIX):
            encoded = id_val[len(self.TEXT_PREFIX):]
            file_path = self.b64u_decode(encoded)
            vod_data = self._handle_text_detail(file_path, id_val)
            if vod_data and "list" in vod_data and len(vod_data["list"]) > 0:
                vod_data["list"][0]["vod_player"] = "书"
            return vod_data
        if id_val.startswith(self.FOLDER_PREFIX):
            folder_path = self.b64u_decode(id_val[len(self.FOLDER_PREFIX):])
            if os.path.exists(folder_path) and os.path.isdir(folder_path):
                return self.categoryContent(folder_path, 1, None, None)
            return {'list': []}
        if id_val.startswith(self.PICS_PREFIX + 'slideshow/'):
            dir_path = self.b64u_decode(id_val[len(self.PICS_PREFIX + 'slideshow/'):])
            images = self.collect_images_in_dir(dir_path)
            if not images:
                return {'list': []}
            pic_urls = [f"file://{img['path']}" for img in images]
            vod = {
                'vod_id': id_val,
                'vod_name': f"🖼 图片连播 - {os.path.basename(dir_path)} ({len(images)}张)",
                'vod_pic': self.file_icons['image_playlist'],
                'vod_play_from': '图片浏览',
                'vod_play_url': f"浏览${self.PICS_PREFIX + '&&'.join(pic_urls)}",
                'style': {'type': 'list'},
                'vod_player': '画'
            }
            return {'list': [vod]}
        if id_val.startswith(self.URL_B64U_PREFIX):
            decoded = self.b64u_decode(id_val[len(self.URL_B64U_PREFIX):])
            if decoded and decoded.startswith(self.PICS_PREFIX):
                return self._handle_pics_detail(decoded, id_val)
        if id_val.startswith(self.CAMERA_ALL_PREFIX):
            dir_path = self.b64u_decode(id_val[len(self.CAMERA_ALL_PREFIX):])
            images = self.collect_images_in_dir(dir_path)
            if not images:
                return {'list': []}
            pic_urls = [f"file://{img['path']}" for img in images]
            vod = {
                'vod_id': id_val,
                'vod_name': f"🖼 相机照片 ({len(images)}张)",
                'vod_pic': self.file_icons['image_playlist'],
                'vod_play_from': '照片查看',
                'vod_play_url': f"浏览${self.PICS_PREFIX + '&&'.join(pic_urls)}",
                'style': {'type': 'list'},
                'vod_player': '画'
            }
            return {'list': [vod]}
        try:
            if isinstance(id_val, str) and id_val.startswith(self.DB_CAT_PREFIX):
                return self._db_cat_content(id_val, 1)
            if id_val.startswith(self.DB_DIR_PREFIX):
                return self._db_dir_content(id_val, 1)
            if id_val.startswith(self.LIST_PREFIX):
                list_path = self.b64u_decode(id_val[len(self.LIST_PREFIX):])
                if self._is_db_or_json_path(list_path):
                    return self._db_dir_content(self.DB_DIR_PREFIX + self.b64u_encode(list_path), 1)
            if self._is_db_or_json_path(id_val):
                return {'list': [self._db_open_item(id_val)]}
        except Exception as db_err:
            try:
                self.log('⚠️ db/json 详情分支异常，已跳过: %s' % db_err)
            except Exception:
                pass
        if id_val.startswith(self.DB_ENTRY_PREFIX):
            return self._handle_db_entry_detail(id_val)
        if id_val.startswith(self.DB_MORE_PREFIX):
            return self._handle_db_more_page(id_val)
        if id_val.startswith(self.LIVE_CH_PREFIX):
            return self._handle_live_ch_detail(id_val)
        if id_val.startswith(self.LIVE_CAT_PREFIX):
            return {'list': (self._live_cat_content(id_val, 1).get('list') or [])}
        if id_val.startswith(self.LIVE_MORE_PREFIX):
            return self._handle_live_more(id_val)
        if id_val.startswith(self.LIST_PREFIX):
            file_path = self.b64u_decode(id_val[len(self.LIST_PREFIX):])
            return self._handle_list_detail(file_path, id_val)
        if id_val.startswith(self.A_ALL_PREFIX):
            dir_path = self.b64u_decode(id_val[len(self.A_ALL_PREFIX):])
            return self._handle_audio_all_detail(dir_path, id_val)
        if id_val.startswith(self.V_ALL_PREFIX):
            dir_path = self.b64u_decode(id_val[len(self.V_ALL_PREFIX):])
            return self._handle_video_all_detail(dir_path, id_val)
        if os.path.isfile(id_val) and ComicReader.is_supported(os.path.basename(id_val)):
            return ComicReader.get_comic_detail(id_val, os.path.basename(id_val))
        if not os.path.exists(id_val):
            return {'list': []}
        if os.path.isdir(id_val):
            return self.categoryContent(id_val, 1, None, None)
        return self._handle_file_detail(id_val)
    
    def _handle_pics_detail(self, decoded, id_val):
        pics_data = decoded[len(self.PICS_PREFIX):]
        if '&&' in pics_data:
            pic_urls = pics_data.split('&&')
            return {'list': [{
                'vod_id': id_val,
                'vod_name': f'图片相册 ({len(pic_urls)}张)',
                'vod_pic': pic_urls[0],
                'vod_play_from': '图片查看',
                'vod_play_url': f"浏览${self.PICS_PREFIX + '&&'.join(pic_urls)}",
                'style': {'type': 'list'},
                'vod_player': '画'
            }]}
        else:
            file_name = os.path.basename(pics_data.split('?')[0])
            if pics_data.startswith('file://'):
                file_name = os.path.basename(pics_data[7:])
            return {'list': [{
                'vod_id': id_val,
                'vod_name': file_name,
                'vod_pic': pics_data,
                'vod_play_from': '图片查看',
                'vod_play_url': f"查看${self.PICS_PREFIX + pics_data}",
                'style': {'type': 'list'},
                'vod_player': '画'
            }]}
    
    def _handle_add_custom_api(self):
        return {'list': [{
            'vod_id': 'add_custom_api_result',
            'vod_name': '📝 添加自定义API说明',
            'vod_pic': self.file_icons['text'],
            'vod_content': '请在 /storage/emulated/0/custom_video_apis.json 文件中添加自定义API\n\n格式示例：\n[\n  {"name": "我的API", "url": "https://example.com/api"}\n]\n\n添加后重启即可生效。',
            'vod_remarks': '配置文件路径: /storage/emulated/0/custom_video_apis.json',
            'style': {'type': 'list'}
        }]}
    
    def _handle_list_detail(self, file_path, vod_id):
        if not os.path.exists(file_path) or not os.path.isfile(file_path):
            return {'list': []}
        ext = self.get_file_ext(file_path)
        if ext == 'json' or self.is_db_file(ext):
            return self._handle_db_json_grid(file_path, vod_id, ext, 0)
        items = []
        if ext in ['m3u', 'm3u8', 'txt']:
            # 本地直播源：先按「分类 → 频道」铺网格，点频道才播放
            live_grid = self._live_detail_grid(file_path, vod_id)
            if live_grid is not None:
                return live_grid
        if ext in ['m3u', 'm3u8']:
            items = self._parse_m3u_file(file_path)
            if len(items) > 5:
                return self._format_live_source(items, file_path, vod_id, ext)
        elif ext == 'txt':
            items = self._parse_txt_file(file_path)
            if not items:
                return []
            if len(items) > 5:
                return self._format_live_source(items, file_path, vod_id, ext)
        if not items:
            name = os.path.splitext(os.path.basename(file_path))[0]
            return {'list': [self._create_fallback_vod(file_path, 'list', vod_id, name)]}
        play_urls = self._build_play_urls(items)
        if not play_urls:
            return {'list': [self._create_fallback_vod(file_path, 'list', vod_id, os.path.splitext(os.path.basename(file_path))[0])]}
        pic = items[0].get('pic', '') if items else ''
        if not pic:
            pic = self.file_icons['list']
        return {'list': [{
            'vod_id': vod_id,
            'vod_name': os.path.basename(file_path),
            'vod_pic': pic,
            'vod_play_from': '播放列表',
            'vod_play_url': '#'.join(play_urls),
            'vod_remarks': f'共{len(items)}条',
            'style': {'type': 'list'}
        }]}
    
    # ==================== DB / JSON 视频文件：网格浏览 + 点击延迟读取 ====================
    def _detect_db_format(self, file_path):
        try:
            with open(file_path, 'rb') as f:
                head = f.read(8192)
            if head.startswith(b'SQLite format 3\x00'):
                return 'sqlite'
            text = head.decode('utf-8', 'ignore').strip()
            if not text:
                return 'unknown'
            if text.startswith('{') or text.startswith('['):
                return 'json'
            if text.startswith('#EXTM3U') or '#genre#' in text:
                return 'm3u'
            if '\n' in text or '://' in text:
                return 'text'
        except Exception:
            pass
        return 'unknown'

    def _db_info_item(self, file_path, title, message):
        try:
            back_dir = os.path.dirname(file_path) if file_path else ''
        except Exception:
            back_dir = ''
        play_url = ''
        if back_dir:
            play_url = '返回$' + self.FOLDER_PREFIX + self.b64u_encode(back_dir)
        return {
            'vod_id': 'db_info_' + hashlib.md5((str(file_path) + str(message)).encode('utf-8')).hexdigest()[:8],
            'vod_name': title,
            'vod_pic': self.file_icons.get('database', self.file_icons.get('list', '')),
            'vod_content': message,
            'vod_remarks': message,
            'vod_play_from': '提示',
            'vod_play_url': play_url,
            'style': {'type': 'list'}
        }

    def _load_db_json_entries(self, file_path, offset, limit):
        try:
            if not file_path or not os.path.exists(file_path) or not os.path.isfile(file_path):
                return [], '文件不存在或无法访问', 0
            offset = max(0, int(offset or 0))
            limit = max(1, int(limit or 500))
            ext = self.get_file_ext(file_path)
            fmt = self._detect_db_format(file_path) if self.is_db_file(ext) else 'json'
            if fmt == 'sqlite':
                return self._read_db_page(file_path, offset, limit)
            if fmt == 'json':
                return self._read_json_page(file_path, offset, limit)
            if fmt == 'm3u':
                raw_items = self._parse_m3u_file(file_path)
                entries = self._txt_items_to_entries(raw_items)
                if entries:
                    return self._slice_entries(entries, offset, limit)
            return self._slice_entries(self._text_fallback_entries(file_path), offset, limit)
        except Exception as e:
            return [], '读取失败：%s' % e, 0

    def _slice_entries(self, entries, offset, limit):
        if not entries:
            return [{'name': '（无可读条目）', 'url': '', 'play_url': '', 'pic': '',
                     'remarks': '该文件没有解析出可读条目，已保留占位'}], '', 1
        return entries[offset:offset + limit], '', len(entries)

    def _txt_items_to_entries(self, raw_items):
        entries = []
        for item in raw_items or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get('name') or '').strip()
            url = str(item.get('url') or '').strip()
            if not name or not url:
                continue
            entries.append({
                'name': name,
                'url': url,
                'play_url': '',
                'pic': str(item.get('pic') or ''),
                'remarks': str(item.get('remarks') or '')
            })
        return entries

    def _db_row_to_entry(self, row_dict, plan):
        raw = str(row_dict.get(plan.get('url')) or '').strip()
        name = str(row_dict.get(plan.get('title')) or '').strip() or '未命名'
        pic = row_dict.get(plan.get('pic')) if plan.get('pic') else ''
        remarks = row_dict.get(plan.get('remarks')) if plan.get('remarks') else ''
        url, play = '', ''
        if ('$' in raw) or (('$$$' in raw) or ('#' in raw and raw.count('://') > 1)):
            play = raw
        else:
            url = raw
        return {
            'name': name,
            'url': url,
            'play_url': play,
            'pic': '' if pic is None else str(pic).strip(),
            'remarks': '' if remarks is None else str(remarks).strip()
        }

    def _db_plan_for(self, db_path):
        """一次建表计划并缓存；列名匹配不到时该表进入原始模式，照样能出条目"""
        try:
            key = (db_path, os.path.getmtime(db_path), os.path.getsize(db_path))
        except Exception:
            return None, 0
        cache = getattr(self, '_db_plan_cache', None)
        if cache is None:
            self._db_plan_cache = {}
            cache = self._db_plan_cache
        hit = cache.get(key)
        if hit:
            return hit.get('plan'), hit.get('total', 0)
        plan = []
        total = 0
        conn = None
        try:
            uri = 'file:%s?mode=ro' % urllib.parse.quote(db_path)
            conn = sqlite3.connect(uri, uri=True, timeout=5)
            cursor = conn.cursor()
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'android_%'")
            tables = [r[0] for r in cursor.fetchall()]
            skip_tables = set(['android_metadata', 'db_config', 'meta', 'crawl_state', 'sqlite_sequence'])
            for table_name in tables:
                if table_name in skip_tables:
                    continue
                try:
                    cursor.execute('PRAGMA table_info(`%s`)' % table_name)
                    col_names = [c[1] for c in cursor.fetchall()]
                except Exception:
                    continue
                if not col_names:
                    continue
                title_field = self.db_reader.find_best_match(col_names, ['vod_name', 'name', 'title', '视频名称', '名称', '标题', 'filename'])
                url_field = self.db_reader.find_best_match(col_names, ['play_url', 'vod_play_url', 'vod_url', 'url', 'link', 'path', 'src', '地址', '链接'])
                if title_field and url_field:
                    try:
                        cursor.execute("SELECT COUNT(*) FROM `%s` WHERE `%s` IS NOT NULL AND `%s` != ''" % (table_name, url_field, url_field))
                        cnt = int(cursor.fetchone()[0])
                    except Exception:
                        cnt = 0
                    if cnt <= 0:
                        try:
                            cursor.execute('SELECT COUNT(*) FROM `%s`' % table_name)
                            cnt2 = int(cursor.fetchone()[0])
                        except Exception:
                            cnt2 = 0
                        if cnt2 <= 0:
                            continue
                    pic_field = self.db_reader.find_best_match(col_names, ['image', 'vod_pic', 'pic', 'cover', '封面'])
                    remarks_field = self.db_reader.find_best_match(col_names, ['vod_remarks', 'remarks', 'note', 'desc'])
                    plan.append({'table': table_name, 'mode': 'mapped', 'title': title_field, 'url': url_field,
                                 'pic': pic_field, 'remarks': remarks_field, 'count': cnt, 'cols': col_names})
                    total += cnt
                else:
                    try:
                        cursor.execute('SELECT COUNT(*) FROM `%s`' % table_name)
                        cnt = int(cursor.fetchone()[0])
                    except Exception:
                        continue
                    if cnt <= 0:
                        continue
                    plan.append({'table': table_name, 'mode': 'raw', 'title': None, 'url': None,
                                 'pic': None, 'remarks': None, 'count': cnt, 'cols': col_names})
                    total += cnt
        except Exception:
            return None, 0
        finally:
            try:
                if conn:
                    conn.close()
            except Exception:
                pass
        cache[key] = {'plan': plan, 'total': total}
        if len(cache) > 3:
            for k in list(cache.keys())[:-3]:
                cache.pop(k, None)
        return plan, total

    def _db_row_to_entry_raw(self, row_dict, cols, table):
        vals = []
        for k in cols:
            v = row_dict.get(k)
            if v is None:
                continue
            if isinstance(v, (str, int, float)):
                s = str(v).strip()
                if s:
                    vals.append(s)
        play = ''
        url = ''
        for s in vals:
            if ('$' in s) and ('://' in s):
                play = s
                break
        if not play:
            for s in vals:
                if '://' in s:
                    url = s
                    break
        name = ''
        for s in vals:
            if s == play or s == url:
                continue
            if len(s) <= 120 and not s.startswith(('http://', 'https://', '{', '[')) and not s.isdigit():
                name = s
                break
        if not name and vals:
            name = vals[0][:60]
        return {'name': name or '未命名', 'url': url, 'play_url': play, 'pic': '', 'remarks': '原始表 %s' % table}

    def _read_db_page(self, db_path, offset, limit):
        plan, total = self._db_plan_for(db_path)
        if plan is None:
            return [], '数据库无法打开，或不是有效的 SQLite 文件', 0
        if total == 0:
            return [], '该数据库里没有读到任何数据行', 0
        entries = []
        remain = offset
        conn = None
        try:
            uri = 'file:%s?mode=ro' % urllib.parse.quote(db_path)
            conn = sqlite3.connect(uri, uri=True, timeout=5)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            for p in plan:
                if remain >= p['count']:
                    remain -= p['count']
                    continue
                need = limit - len(entries)
                if need <= 0:
                    break
                rows = []
                if p.get('mode') == 'mapped':
                    cols = [p['title'], p['url']]
                    if p.get('pic'):
                        cols.append(p['pic'])
                    if p.get('remarks'):
                        cols.append(p['remarks'])
                    sel = ', '.join('`%s`' % c for c in cols)
                    sql = "SELECT %s FROM `%s` WHERE `%s` IS NOT NULL AND `%s` != '' ORDER BY rowid LIMIT %d OFFSET %d" % (
                        sel, p['table'], p['url'], p['url'], int(need), int(remain))
                    try:
                        cursor.execute(sql)
                        rows = cursor.fetchall()
                    except Exception:
                        rows = []
                else:
                    cols = list(p.get('cols') or [])
                    sel = ', '.join('`%s`' % c for c in cols)
                    sql = "SELECT %s FROM `%s` LIMIT %d OFFSET %d" % (sel, p['table'], int(need), int(remain))
                    try:
                        cursor.execute(sql)
                        rows = cursor.fetchall()
                    except Exception:
                        rows = []
                for row in rows:
                    row_dict = {}
                    try:
                        row_dict = dict(row)
                    except Exception:
                        for i, k in enumerate(cols):
                            try:
                                row_dict[k] = row[i]
                            except Exception:
                                row_dict[k] = ''
                    try:
                        if p.get('mode') == 'mapped':
                            entries.append(self._db_row_to_entry(row_dict, p))
                        else:
                            entries.append(self._db_row_to_entry_raw(row_dict, cols, p['table']))
                    except Exception:
                        entries.append({'name': '未命名', 'url': '', 'play_url': '', 'pic': '', 'remarks': '该条目解析失败'})
                remain = 0
            return entries, '', total
        except sqlite3.DatabaseError as e:
            return [], '数据库格式错误或文件已损坏：%s' % e, 0
        except Exception as e:
            return [], '读取数据库失败：%s' % e, 0
        finally:
            try:
                if conn:
                    conn.close()
            except Exception:
                pass

    def _looks_playable_string(self, s):
        if not isinstance(s, str):
            return False
        t = s.strip()
        if len(t) < 6:
            return False
        low = t.lower()
        if '://' in low or low.startswith(('magnet:', 'ed2k:', 'thunder:', 'ftp:')):
            return True
        return False

    def _build_play_lines(self, raw, from_hint=''):
        """把 「线路名$地址$$$线路名$地址」/「第1集$地址#第2集$地址」/单地址 统一拆成 (vod_play_from, vod_play_url)"""
        raw = str(raw or '').strip()
        if not raw:
            return '', ''
        groups = [g.strip() for g in raw.split('$$$') if g and g.strip()]
        if not groups:
            return '', ''
        line_order = []
        line_eps = {}
        for gi, g in enumerate(groups):
            parts = [x.strip() for x in g.split('#') if x and x.strip()] if '#' in g else [g]
            parsed = []
            for part in parts:
                if '$' in part:
                    nm, u = part.split('$', 1)
                    parsed.append((nm.strip(), u.strip()))
                else:
                    parsed.append(('', part))
            names = set([n for n, u in parsed if n])
            same_name = bool(names) and len(names) == 1 and all(n for n, u in parsed)
            if same_name:
                line = list(names)[0]
                eps = [('第%d集' % (i + 1), u) for i, (n, u) in enumerate(parsed) if u]
            else:
                base = str(from_hint or '').strip()
                if base.upper() in ('JSON', 'DB', 'SQLITE', 'TXT', 'TEXT', '数据库', '文件'):
                    base = ''
                line = base or ('线路%d' % (gi + 1) if len(groups) > 1 else '默认线路')
                if line in line_eps:
                    n = gi + 1
                    while ('%s-%d' % (line, n)) in line_eps:
                        n += 1
                    line = '%s-%d' % (line, n)
                eps = []
                for i, (n, u) in enumerate(parsed):
                    if not u:
                        continue
                    eps.append((n or ('第%d集' % (i + 1)), u))
            if not eps:
                continue
            if line in line_eps:
                line_eps[line].extend(eps)
            else:
                line_eps[line] = eps
                line_order.append(line)
        if not line_order:
            return (from_hint or '默认线路'), '播放$' + raw
        for line in list(line_order):
            eps = line_eps.get(line) or []
            names = [n for n, u in eps]
            if len(eps) > 1 and (len(set(names)) != len(names) or len(set(names)) == 1):
                line_eps[line] = [('第%d集' % (i + 1), u) for i, (n, u) in enumerate(eps)]
        from_str = '$$$'.join(line_order)
        url_str = '$$$'.join('#'.join('%s$%s' % (n, u) for n, u in line_eps[l]) for l in line_order)
        return from_str, url_str

    def _json_item_to_entry(self, item, idx):
        """把一个对象尽量转成条目：字段名不设限，先找播放串，再找普通地址"""
        if not isinstance(item, dict):
            return None
        name = ''
        for k in ['vod_name', 'name', 'title', 'video_name', 'show_name', '文件名', '名称', '标题', 'filename', 'fileName', 'label', 'caption']:
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                name = v.strip()
                break
        play_raw = ''
        plain_url = ''
        preferred = ['vod_play_url', 'play_url', 'playurl', 'vod_url', 'video_url', 'url', 'link', 'm3u8', 'video', 'src', 'path', 'file', '地址', '链接']
        for k in preferred:
            v = item.get(k)
            if isinstance(v, (list, dict)):
                flat = self._flatten_play_field(v)
                if flat and (('$' in flat) or ('#' in flat) or ('://' in flat)):
                    play_raw = flat
                    break
                continue
            if not isinstance(v, str):
                continue
            s = v.strip()
            if not s:
                continue
            if ('$' in s) or (('#' in s) and ('://' in s)):
                play_raw = s
                break
            if (not plain_url) and ('://' in s):
                plain_url = s
        if not play_raw and not plain_url:
            skip = set(['api', 'ext', 'jar', 'spider', 'logo', 'wallpaper', 'icon', 'click', 'header', 'ua', 'referer'])
            for k, v in item.items():
                if k in skip or not isinstance(v, str):
                    continue
                s = v.strip()
                if ('$' in s) and ('://' in s):
                    play_raw = s
                    break
                if (not plain_url) and ('://' in s):
                    plain_url = s
        if not play_raw and not plain_url:
            cfg_keys = set(['api', 'ext', 'jar', 'spider', 'type', 'searchable', 'quickSearch', 'filter', 'logo', 'wallpaper'])
            if name and len(item) >= 2 and not (set(item.keys()) & cfg_keys):
                return {'name': name, 'url': '', 'play_url': '', 'pic': '', 'remarks': '未识别到播放地址'}
            return None
        pic = ''
        for k in ['vod_pic', 'pic', 'cover', 'image', 'img', 'thumb', 'thumbnail', 'poster', '封面']:
            v = self._extract_json_field(item, [k], True)
            if v:
                pic = v
                break
        remarks = ''
        for k in ['vod_remarks', 'remarks', 'note', 'desc', 'description', '简介']:
            v = self._extract_json_field(item, [k])
            if v:
                remarks = v
                break
        return {'name': name or ('项目%d' % (idx + 1)), 'url': plain_url, 'play_url': play_raw, 'pic': pic, 'remarks': remarks}

    def _json_walk_collect(self, node, out, depth=0):
        """递归兜底：任何带协议头的对象/字符串都收成条目，宁冗余不空页"""
        if depth > 6 or len(out) >= 3000:
            return
        if isinstance(node, dict):
            entry = self._json_item_to_entry(node, len(out))
            if entry:
                out.append(entry)
                return
            for v in node.values():
                self._json_walk_collect(v, out, depth + 1)
        elif isinstance(node, list):
            for v in node:
                self._json_walk_collect(v, out, depth + 1)
        elif isinstance(node, str):
            s = node.strip()
            if self._looks_playable_string(s):
                if ('$' in s) or (('#' in s) and ('://' in s)):
                    out.append({'name': '字符串条目%d' % (len(out) + 1), 'url': '', 'play_url': s, 'pic': '', 'remarks': ''})
                else:
                    out.append({'name': '字符串条目%d' % (len(out) + 1), 'url': s, 'play_url': '', 'pic': '', 'remarks': ''})

    def _normalize_json_text(self, text):
        """去 // 与 /* */ 注释（不动字符串里的内容）、去尾逗号，让非标准 json 也能解析"""
        out = []
        i = 0
        n = len(text)
        in_str = False
        quote = ''
        while i < n:
            ch = text[i]
            if in_str:
                out.append(ch)
                if ch == '\\' and i + 1 < n:
                    out.append(text[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    in_str = False
                i += 1
                continue
            if ch in ('"', "'"):
                in_str = True
                quote = ch
                out.append('"' if ch == "'" else ch)
                i += 1
                continue
            if ch == '/' and i + 1 < n and text[i + 1] == '/':
                j = text.find('\n', i)
                i = n if j < 0 else j
                continue
            if ch == '/' and i + 1 < n and text[i + 1] == '*':
                j = text.find('*/', i + 2)
                i = n if j < 0 else j + 2
                continue
            out.append(ch)
            i += 1
        txt = ''.join(out)
        import re as _re
        txt = _re.sub(r',\s*([}\]])', r'\1', txt)
        return txt

    def _text_scan_entries(self, content):
        """把任意文本里形如 URL / file 路径的串扫成条目"""
        import re as _re
        found = []
        try:
            pat = _re.compile(r'(?:https?|rtsp|rtmps|rtmp|ftp|file|tvbox|tvbus|hls)://[^\s"\'<>,\)\]\}]+', _re.I)
            for m in pat.finditer(content or ''):
                u = m.group(0).strip()
                if u and u not in found:
                    found.append(u)
        except Exception:
            pass
        try:
            pat2 = _re.compile(r'(?:magnet|ed2k|thunder):\?[^\s"\'<>]+', _re.I)
            for m in pat2.finditer(content or ''):
                u = m.group(0).strip()
                if u and u not in found:
                    found.append(u)
        except Exception:
            pass
        entries = []
        for i, u in enumerate(found):
            entries.append({'name': '链接%d' % (i + 1), 'url': u, 'play_url': '', 'pic': '', 'remarks': '兜底模式：按文件内的地址列出'})
        return entries

    def _text_fallback_entries(self, file_path):
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read(150 * 1024 * 1024)
        except Exception:
            return []
        if content.startswith('\ufeff'):
            content = content[1:]
        entries = self._text_scan_entries(content)
        if entries:
            return entries
        lines = [l.strip() for l in content.splitlines() if l.strip()][:5000]
        out = []
        for i, l in enumerate(lines):
            if l.startswith(('{', '[')):
                try:
                    v = json.loads(l)
                    tmp = []
                    self._json_walk_collect(v, tmp, 0)
                    if tmp:
                        out.extend(tmp)
                        continue
                except Exception:
                    pass
            if ',' in l or '|' in l:
                sep = ',' if ',' in l else '|'
                parts = [x.strip() for x in l.split(sep)]
                nm = parts[0][:80]
                url = ''
                for x in parts[1:]:
                    if '://' in x:
                        url = x
                        break
                out.append({'name': nm or ('第%d行' % (i + 1)), 'url': url, 'play_url': '', 'pic': '', 'remarks': '兜底模式：按行解析'})
            else:
                out.append({'name': l[:80], 'url': '', 'play_url': '', 'pic': '', 'remarks': '兜底模式：原始行'})
        return out

    def _json_entry_index(self, file_path):
        """只做列表所需：快路径（标准结构）优先，拿不到才轻量兜底；索引按文件版本缓存"""
        try:
            st = os.stat(file_path)
            key = (file_path, st.st_mtime, st.st_size, st.st_size)
        except Exception:
            return None, '文件无法访问', [], {}
        cache = getattr(self, '_json_index_cache', None)
        if cache is None:
            self._json_index_cache = {}
            cache = self._json_index_cache
        if key in cache:
            hit = cache[key]
            if isinstance(hit, dict):
                return hit.get('entries'), '', hit.get('cats') or [], hit.get('map') or {}
            return hit, '', [], {}
        try:
            size = os.path.getsize(file_path)
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read(32 * 1024 * 1024)
        except Exception as e:
            return None, '文件读取失败：%s' % e, [], {}
        if content.startswith('\ufeff'):
            content = content[1:]
        oversized = size > 32 * 1024 * 1024
        if '\x00' in content[:400]:
            try:
                content = content.decode('utf-16', 'ignore') if isinstance(content, bytes) else content
            except Exception:
                pass
        entries = []
        entry_cats = []
        item_list = None
        item_cats = None
        cats_found = []
        data = None
        if not oversized:
            try:
                data = json.loads(content)
            except Exception:
                data = None
            if data is None and size <= 4 * 1024 * 1024:
                try:
                    data = json.loads(self._normalize_json_text(content))
                except Exception:
                    data = None
        if data is not None:
            item_list, item_cats, cats_found = self._json_pick_structure(data)
            if not getattr(self, 'db_category_layer', False) and item_list:
                item_list = self._json_drop_cat_shells(item_list)
                item_cats, cats_found = None, []
        if item_list:
            if not item_cats or len(item_cats) != len(item_list):
                item_cats = [''] * len(item_list)
            for idx, item in enumerate(item_list[:50000]):
                cat_key = item_cats[idx] if idx < len(item_cats) else ''
                try:
                    if isinstance(item, str):
                        s = item.strip()
                        if not s:
                            continue
                        if self._looks_playable_string(s):
                            if ('$' in s) or (('#' in s) and ('://' in s)):
                                entries.append(('字符串条目%d' % (len(entries) + 1), '', s, '', ''))
                                entry_cats.append(cat_key)
                            else:
                                entries.append(('字符串条目%d' % (len(entries) + 1), s, '', '', ''))
                                entry_cats.append(cat_key)
                        continue
                    if isinstance(item, (list, tuple)):
                        vals = [str(x).strip() for x in item if isinstance(x, (str, int, float)) and str(x).strip()]
                        addr = ''
                        for v in vals:
                            if self._looks_playable_string(v):
                                addr = v
                                break
                        if not addr:
                            continue
                        nm = ''
                        for v in vals:
                            if v != addr and len(v) <= 120 and not v.startswith(('http://', 'https://')):
                                nm = v
                                break
                        if ('$' in addr) or (('#' in addr) and ('://' in addr)):
                            entries.append((nm or ('项目%d' % (idx + 1)), '', addr, '', ''))
                            entry_cats.append(cat_key)
                        else:
                            entries.append((nm or ('项目%d' % (idx + 1)), addr, '', '', ''))
                            entry_cats.append(cat_key)
                        continue
                    entry = self._json_item_to_entry(item, idx)
                    if not entry:
                        continue
                    entries.append((entry.get('name') or ('项目%d' % (idx + 1)), entry.get('url') or '',
                                    entry.get('play_url') or '', entry.get('pic') or '', entry.get('remarks') or ''))
                    entry_cats.append(cat_key)
                except Exception:
                    entries.append(('项目%d' % (idx + 1), '', '', '', '该条目解析失败'))
                    entry_cats.append(cat_key)
                    continue
        if not entries:
            # 轻量兜底一：递归（限深限量）
            if data is not None:
                tmp = []
                self._json_walk_collect(data, tmp, 0)
                for e in tmp:
                    entries.append((e.get('name') or '未命名', e.get('url') or '', e.get('play_url') or '', e.get('pic') or '', e.get('remarks') or ''))
            if not entries:
                # 轻量兜底二：逐行 json（ndjson）
                for line in content.splitlines():
                    line = line.strip().rstrip(',').rstrip(';')
                    if not line or line[0] not in '{[':
                        continue
                    obj = None
                    try:
                        obj = json.loads(line)
                    except Exception:
                        obj = None
                    if obj is not None:
                        tmp = []
                        self._json_walk_collect(obj, tmp, 0)
                        for e in tmp:
                            entries.append((e.get('name') or '未命名', e.get('url') or '', e.get('play_url') or '', e.get('pic') or '', e.get('remarks') or ''))
                    if len(entries) >= 3000:
                        break
            if not entries:
                # 轻量兜底三：扫 URL
                for e in self._text_scan_entries(content):
                    entries.append((e.get('name') or '未命名', e.get('url') or '', e.get('play_url') or '', e.get('pic') or '', e.get('remarks') or ''))
            if not entries and not oversized:
                # 轻量兜底四：逐行
                lines = [l.strip() for l in content.splitlines() if l.strip()][:2000]
                for i, l in enumerate(lines):
                    entries.append((l[:80] or ('第%d行' % (i + 1)), '', '', '', '兜底模式：原始行'))
            if not entries:
                entries.append((os.path.basename(file_path) or '空文件', '', '', '', '该文件为空或无法识别，已保留占位'))
        if cats_found:
            cats_found, cat_map = self._json_build_cat_map(entries, entry_cats, cats_found)
        else:
            cats_found, cat_map = [], {}
        cache[key] = {'entries': entries, 'cats': cats_found, 'map': cat_map}
        if len(cache) > 2:
            for k in list(cache.keys())[:-2]:
                cache.pop(k, None)
        return entries, '', cats_found, cat_map

    # ==================== db / json 分类层：结构识别与分组 ====================

    CAT_CONTAINER_KEYS = ['list', 'data', 'items', 'videos', 'vod', 'results', 'rows', 'records', 'resource']
    CAT_TABLE_KEYS = ['class', 'classes', 'categories', 'category_list', 'type_list', 'group_list',
                      'tabs', 'columns', '分类', '类型', '类别', '栏目']
    CAT_CONFIG_KEYS = ['urls', 'sites', 'lives', 'parses', 'flags', 'rules', 'walls', 'spider', 'headers',
                       'proxy', 'ads', 'iptv', 'epg', 'hosts']

    def _json_class_table(self, d):
        """分类名称表：把 {type_id:type_name} / [分类名] 这类字段收集起来，用于给条目归类后的显示名"""
        tbl = {}
        try:
            if not isinstance(d, dict):
                return tbl
            for k in self.CAT_TABLE_KEYS:
                v = d.get(k)
                if not isinstance(v, list) or not v:
                    continue
                for it in v:
                    if isinstance(it, dict):
                        tid = ''
                        for kk in ('type_id', 'typeId', 'class_id', 'category_id', 'cat_id', 'cid', 'id', 'key'):
                            vv = it.get(kk)
                            if isinstance(vv, (str, int)) and str(vv).strip():
                                tid = str(vv).strip()
                                break
                        tn = ''
                        for kk in ('type_name', 'typeName', 'class_name', 'category', 'categories',
                                   'name', 'title', 'label', 'text'):
                            vv = it.get(kk)
                            if isinstance(vv, str) and vv.strip():
                                tn = vv.strip()
                                break
                        if tid and tn:
                            tbl[tid] = tn
                        elif tn:
                            tbl[tn] = tn
                    elif isinstance(it, (str, int)) and str(it).strip():
                        s = str(it).strip()
                        tbl[s] = s
                if tbl:
                    break
        except Exception:
            pass
        return tbl

    def _json_item_cat(self, item, table):
        """从单个条目里取分类 (key, 显示名)；取不到返回 ('', '')"""
        if not isinstance(item, dict):
            return '', ''
        tid = ''
        for k in ('type_id', 'typeId', 'class_id', 'category_id', 'cat_id', 'cid'):
            v = item.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                tid = str(v).strip()
                break
        name = ''
        for k in ('type_name', 'typeName', 'vod_class', 'class', 'category', 'categories',
                  'group', 'group_name', '栏目', '分类', '类别', '类型'):
            v = item.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                name = str(v).strip()
                break
        if tid and table and tid in table:
            name = table[tid]
        if not name and not tid:
            return '', ''
        key = ('@id:%s' % tid) if tid else ('@c:%s' % name)
        return key, (name or tid)

    def _json_group_items(self, items, table):
        """按条目自带分类字段分组；分类数 <2 时视为无分类（保持平铺，避免多一层点击）"""
        try:
            items = list(items or [])
        except Exception:
            return [], None, []
        names = {}
        item_cats = []
        order = []
        for it in items:
            key, name = self._json_item_cat(it, table)
            item_cats.append(key)
            if key:
                if key not in names:
                    names[key] = name
                    order.append(key)
        if len(order) < 2:
            return items, None, []
        if table:
            # 有分类表时，分类顺序按文件声明的顺序（更贴近站点的分类顺序）
            tkeys = list(table.keys())

            def _rank(k):
                if k.startswith('@id:') and k[4:] in tkeys:
                    return (0, tkeys.index(k[4:]))
                return (1, 0)
            order = sorted(order, key=_rank)
        if any(not k for k in item_cats):
            names['@other'] = '其他'
            item_cats = [k or '@other' for k in item_cats]
            order.append('@other')
        cats = [(k, names.get(k) or k) for k in order]
        return items, item_cats, cats

    def _json_subcat_name(self, sub, i):
        try:
            for it in sub[:3]:
                if isinstance(it, dict):
                    _k, n = self._json_item_cat(it, {})
                    if n:
                        return n
                    for kk in ('type_name', 'vod_name', 'title', 'name'):
                        v = it.get(kk)
                        if isinstance(v, str) and v.strip():
                            return v.strip()
        except Exception:
            pass
        return '分类 %d' % (i + 1)

    def _json_config_like_list(self, v):
        """像 TVBox 站点配置那种列表（api/ext/jar）不当分类"""
        try:
            first = None
            for it in v[:2]:
                if isinstance(it, dict):
                    first = it
                    break
            if not first:
                return False
            keys = set(str(k) for k in first.keys())
            if keys & set(['api', 'ext', 'jar', 'spider', 'searchable']) and not (keys & set(['vod_name', 'play_url', 'vod_play_url'])):
                return True
        except Exception:
            pass
        return False

    def _json_keyed_lists(self, d):
        """顶层（或一层嵌套里）以自定义键挂列表的结构：键就是分类名"""
        out = []
        try:
            if not isinstance(d, dict):
                return out
            for k, v in d.items():
                if not isinstance(v, list) or not v:
                    continue
                ks = str(k)
                if ks in self.CAT_CONTAINER_KEYS or ks in self.CAT_TABLE_KEYS or ks in self.CAT_CONFIG_KEYS:
                    continue
                if self._json_config_like_list(v):
                    continue
                out.append((ks, v))
        except Exception:
            pass
        return out

    def _json_find_container(self, d):
        """标准条目容器：list/data/items/...（支持 data.list 这种一层嵌套）"""
        try:
            if not isinstance(d, dict):
                return None
            for k in self.CAT_CONTAINER_KEYS:
                v = d.get(k)
                if isinstance(v, list) and v:
                    return v
            for k in self.CAT_CONTAINER_KEYS:
                v = d.get(k)
                if isinstance(v, dict):
                    for k2 in self.CAT_CONTAINER_KEYS:
                        v2 = v.get(k2)
                        if isinstance(v2, list) and v2:
                            return v2
        except Exception:
            pass
        return None

    def _json_looks_like_entry(self, d):
        """粗判一个 dict 是不是「视频条目」，用于区分「分类对象」和「条目」"""
        try:
            if not isinstance(d, dict):
                return False
            for k in ('url', 'vod_play_url', 'play_url', 'playurl', 'vod_url', 'video_url', 'm3u8',
                      'video', 'src', 'path', 'file', 'link', '地址', '链接'):
                v = d.get(k)
                if isinstance(v, str) and v.strip():
                    return True
                if isinstance(v, (list, dict)) and v:
                    return True
        except Exception:
            pass
        return False

    def _json_nested_entry_list(self, d):
        """不挑键名，从 dict 里找出它自带的条目列表"""
        try:
            if not isinstance(d, dict):
                return None
            for _k, v in d.items():
                if isinstance(v, list) and v:
                    return v
            for _k, v in d.items():
                if isinstance(v, dict):
                    for _k2, v2 in v.items():
                        if isinstance(v2, list) and v2:
                            return v2
        except Exception:
            pass
        return None

    def _json_cat_object_name(self, d, fallback):
        try:
            for kk in ('name', 'title', 'type_name', 'class', 'category', 'vod_name', '分类', '名称', '标题', '栏目', 'label'):
                v = d.get(kk)
                if isinstance(v, str) and v.strip():
                    return v.strip()
        except Exception:
            pass
        return fallback

    def _json_cat_objects(self, data):
        """[[分类对象, ...]] 形态：每个对象自带一个子列表，对象名当分类名；凑不到两个分类就返回 None"""
        try:
            if not isinstance(data, list) or len(data) < 2:
                return None
            picked = []
            for i, x in enumerate(data):
                if not isinstance(x, dict):
                    return None
                if self._json_looks_like_entry(x):
                    return None
                sub = self._json_nested_entry_list(x)
                if sub is None:
                    return None
                picked.append((self._json_cat_object_name(x, '分类 %d' % (i + 1)), sub))
            if len(picked) < 2:
                return None
            items, item_cats, cats = [], [], []
            for i, (nm, sub) in enumerate(picked):
                key = '@obj:%d' % i
                cats.append((key, nm))
                for it in sub:
                    items.append(it)
                    item_cats.append(key)
            return items, item_cats, cats
        except Exception:
            return None

    def _json_keyed_cat_objects(self, d):
        """{分类名: {子列表}} 形态：外层键当分类名"""
        try:
            if not isinstance(d, dict):
                return None
            picked = []
            for k, v in d.items():
                if not isinstance(v, dict) or self._json_looks_like_entry(v):
                    continue
                sub = self._json_nested_entry_list(v)
                if not sub:
                    continue
                picked.append((str(k), v, sub))
            if len(picked) < 2:
                return None
            items, item_cats, cats = [], [], []
            for k, v, sub in picked:
                key = '@key:%s' % k
                cats.append((key, k))
                for it in sub:
                    items.append(it)
                    item_cats.append(key)
            return items, item_cats, cats
        except Exception:
            return None

    def _json_flatten_container(self, items):
        """容器里混着「分类对象」或点了没东西的空壳时：把里面的视频摊平、把空壳去掉，
        免得分类和视频挤在同一张网格里、点进去又没有东西"""
        try:
            if not isinstance(items, list) or len(items) < 1:
                return None
            changed = False
            out = []
            for x in items:
                if not isinstance(x, dict) or self._json_looks_like_entry(x):
                    out.append(x)
                    continue
                sub = self._json_nested_entry_list(x)
                if sub:
                    changed = True
                    out.extend(sub)
                    continue
                vals = list(x.values())
                if vals and all(isinstance(v, (list, dict)) for v in vals):
                    changed = True
                    continue
                out.append(x)
            if not changed or not out:
                return None
            objs = self._json_cat_objects(out)
            if objs is not None:
                return objs
            return out, None, []
        except Exception:
            return None

    CAT_SHELL_KEYS = set(['name', 'title', 'type_name', 'type_id', 'class', 'classes', 'category',
                          'categories', '分类', '类别', '类型', '名称', '标题', '栏目', 'label', 'icon',
                          'pic', 'cover', 'image', 'img', 'count', 'total', 'id', 'desc', 'description',
                          'remark', 'remarks', 'note', 'sort', 'order', 'index'])

    _JSON_IMG_KEYS = set(['pic', 'cover', 'image', 'img', 'thumb', 'thumbnail', 'poster', 'logo',
                          'wallpaper', 'icon', 'vod_pic', '封面', '封面图', '海报'])

    def _json_has_own_addr(self, d):
        """这个对象自己带不带可播放地址（带 :// 或 magnet: 等协议头才算；封面图不算）"""
        try:
            for k, v in d.items():
                if str(k).lower() in self._JSON_IMG_KEYS:
                    continue
                if isinstance(v, str):
                    t = v.strip()
                    if '://' in t or t.lower().startswith(('magnet:', 'ed2k:', 'thunder:', 'ftp:')):
                        return True
        except Exception:
            pass
        return False

    def _json_drop_cat_shells(self, items, depth=0):
        """分类层关掉以后：把还嵌在列表里的「分类对象」摊平成视频、
        把只剩名字/封面这类字段的空壳（点了没反应的那种格子）直接丢掉"""
        try:
            if not isinstance(items, list) or depth > 4:
                return items
            out = []
            for x in items:
                if not isinstance(x, dict):
                    out.append(x)
                    continue
                sub = self._json_nested_entry_list(x)
                if sub and not self._json_has_own_addr(x):
                    out.extend(self._json_drop_cat_shells(sub, depth + 1))
                    continue
                if not self._json_has_own_addr(x):
                    keys = set(str(k) for k in x.keys())
                    if keys and keys <= self.CAT_SHELL_KEYS:
                        continue
                out.append(x)
            return out
        except Exception:
            return items

    def _json_pick_structure(self, data):
        """返回 (items, item_cats, cats)：cats 为空表示没有分类，按平铺走旧逻辑"""
        if data is None:
            return None, None, []
        try:
            if isinstance(data, list):
                # 列表的列表：每个子列表算一个分类
                if len(data) >= 2 and all(isinstance(x, list) for x in data) and sum(1 for x in data if x) >= 2:
                    items, item_cats, cats = [], [], []
                    for i, sub in enumerate(data):
                        if not isinstance(sub, list) or not sub:
                            continue
                        key = '@sub:%d' % i
                        cats.append((key, self._json_subcat_name(sub, i)))
                        for it in sub:
                            items.append(it)
                            item_cats.append(key)
                    if len(cats) >= 2:
                        return items, item_cats, cats
                objs = self._json_cat_objects(data)
                if objs is not None:
                    return objs
                return self._json_flat_with_cats(data)
            if not isinstance(data, dict):
                return self._json_flat_with_cats(data)
            container = self._json_find_container(data)
            if container is not None:
                objs = self._json_cat_objects(container)
                if objs is not None:
                    return objs
                flat = self._json_flatten_container(container)
                if flat is not None:
                    return flat
                return self._json_group_items(container, self._json_class_table(data))
            objcats = self._json_keyed_cat_objects(data)
            if objcats is not None:
                return objcats
            keyed = self._json_keyed_lists(data)
            if keyed:
                items, item_cats, cats = [], [], []
                for k, v in keyed:
                    key = '@key:%s' % k
                    cats.append((key, k))
                    for it in v:
                        items.append(it)
                        item_cats.append(key)
                return items, item_cats, cats
            # 字典套字典：内层再挂分类列表的，按内层键分分类
            for k, v in data.items():
                if not isinstance(v, dict):
                    continue
                inner = self._json_keyed_lists(v)
                if inner:
                    items, item_cats, cats = [], [], []
                    for k2, v2 in inner:
                        key = '@key:%s.%s' % (k, k2)
                        cats.append((key, k2))
                        for it in v2:
                            items.append(it)
                            item_cats.append(key)
                    return items, item_cats, cats
                sub = self._json_find_container(v)
                if sub is not None:
                    items, item_cats, cats = self._json_group_items(sub, self._json_class_table(v))
                    if cats:
                        return items, item_cats, cats
                    return items, None, []
        except Exception:
            pass
        return self._json_flat_with_cats(data)

    def _json_build_cat_map(self, entries, entry_cats, cats):
        """把每条的分类键汇总成 {分类键: [全局下标...]}；分类太碎时放弃分类层"""
        cat_map = {}
        if not cats or not entry_cats or len(entry_cats) != len(entries):
            return [], {}
        for i, ck in enumerate(entry_cats):
            if ck:
                cat_map.setdefault(ck, []).append(i)
        out = []
        for k, nm in cats:
            idxs = cat_map.get(k) or []
            if not idxs:
                continue
            out.append({'key': k, 'name': nm or k, 'count': len(idxs)})
        if len(out) < 1:
            return [], {}
        # 只有「按条目字段分组」才防碎片化：分类数接近条目数说明这个字段不是分类
        if len(out) >= 2 and all(c['key'].startswith('@c:') for c in out):
            if len(entries) >= 10 and len(out) > max(30, len(entries) // 2):
                return [], {}
        keep = set(c['key'] for c in out)
        cat_map = dict((k, v) for k, v in cat_map.items() if k in keep)
        return out, cat_map

    def _db_table_categories(self, db_path):
        """SQLite：多个有数据的表 = 分类"""
        cats, cat_map = [], {}
        try:
            plan, _total = self._db_plan_for(db_path)
            if not plan:
                return [], {}
            start = 0
            for p in plan:
                try:
                    n = int(p.get('count') or 0)
                except Exception:
                    n = 0
                if n <= 0:
                    continue
                key = '@table:%s' % p.get('table')
                cats.append({'key': key, 'name': str(p.get('table') or '表'), 'count': n})
                cat_map[key] = list(range(start, start + n))
                start += n
            if len(cats) < 2:
                return [], {}
        except Exception:
            return [], {}
        return cats, cat_map

    def _db_categories(self, file_path):
        """返回 (cats, cat_map, err)。cats 为空 = 该文件没有分类层，走旧的条目平铺

        2026-11-02：默认不再产出分类层（db_category_layer=False）——点开 db/json 文件
        直接就是文件里的全部视频条目，分类格子一个都不出现。
        """
        if not getattr(self, 'db_category_layer', False):
            return [], {}, ''
        try:
            if not file_path or not os.path.exists(file_path) or not os.path.isfile(file_path):
                return [], {}, '文件不存在或无法访问'
            ext = self.get_file_ext(file_path)
            fmt = self._detect_db_format(file_path) if self.is_db_file(ext) else 'json'
            if fmt == 'sqlite':
                cats, cat_map = self._db_table_categories(file_path)
                if cats:
                    return cats, cat_map, ''
                return [], {}, ''
            if fmt == 'json':
                index, err, cats, cat_map = self._json_entry_index(file_path)
                if index is None:
                    return [], {}, err
                return cats or [], cat_map or {}, ''
        except Exception as e:
            return [], {}, '分类读取失败：%s' % e
        return [], {}, ''

    def _json_flat_with_cats(self, data):
        """文件没有声明式分类时，才按条目自带的分类字段（分类/类型/栏目…）分组"""
        try:
            items = self._json_pick_items(data)
        except Exception:
            items = None
        if items:
            try:
                table = self._json_class_table(data) if isinstance(data, dict) else {}
                got = self._json_group_items(items, table)
                if got[2]:
                    return got
            except Exception:
                pass
        return items, None, []

    def _entry_field_categories(self, file_path):
        """次选：条目自带的分类字段（含地区），与脚本里原有「🏷️ 分类」筛选同一口径"""
        fn = getattr(self, '_entry_full_rows', None)
        if not fn:
            return [], {}
        try:
            rows = fn(file_path)
        except Exception:
            rows = None
        if not rows or len(rows) < 2:
            return [], {}
        counter = {}
        cat_map = {}
        for i, pair in enumerate(rows):
            try:
                cat = (pair[1] or '').strip()
            except Exception:
                cat = ''
            if not cat:
                continue
            key = '@f:%s' % cat
            counter[cat] = counter.get(cat, 0) + 1
            cat_map.setdefault(key, []).append(i)
        if len(counter) < 2:
            return [], {}
        if len(counter) > max(30, len(rows) // 2):
            return [], {}
        cats = []
        for cat, cnt in counter.items():
            cats.append({'key': '@f:%s' % cat, 'name': cat, 'count': cnt})
        return cats, cat_map

    def _db_cat_item(self, file_path, cat):
        try:
            payload = self.b64u_encode(json.dumps({'f': file_path, 'c': cat.get('key')}, ensure_ascii=False))
        except Exception:
            payload = ''
        return {
            'vod_id': self.DB_CAT_PREFIX + payload,
            'vod_name': cat.get('name') or '分类',
            'vod_pic': self.file_icons.get('folder', self.file_icons.get('list', '')),
            'vod_remarks': '%d 条' % int(cat.get('count') or 0),
            'vod_tag': 'folder',
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _db_cat_grid(self, file_path, pg=1):
        """第一层：该文件的所有分类，网格排列（没有分类返回 None，交回旧逻辑）"""
        cats, _cat_map, err = self._db_categories(file_path)
        if not cats:
            return None
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        limit = getattr(self, 'db_grid_limit', 50)
        try:
            limit = max(1, int(limit or 50))
        except Exception:
            limit = 50
        total = len(cats)
        pagecount = max(1, (total + limit - 1) // limit)
        if pg > pagecount:
            pg = pagecount
        window = cats[(pg - 1) * limit: pg * limit]
        items = [self._db_cat_item(file_path, c) for c in window]
        return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': total, 'list': items}

    def _db_entries_at(self, file_path, idxs):
        """按全局下标取条目：连续下标一次取完，离散下标逐个取（json 有内存索引，代价很小）"""
        if not idxs:
            return []
        try:
            contiguous = (len(idxs) == 1) or (idxs == list(range(idxs[0], idxs[0] + len(idxs))))
        except Exception:
            contiguous = False
        if contiguous:
            try:
                entries, _err, _total = self._load_db_json_entries(file_path, idxs[0], len(idxs))
                if entries:
                    return entries
            except Exception:
                pass
        if len(idxs) > 1:
            try:
                rows = self._entry_full_rows(file_path)
            except Exception:
                rows = None
            if rows and len(rows) >= max(idxs) + 1:
                probe = None
                try:
                    probe, _e, _t = self._load_db_json_entries(file_path, idxs[0], 1)
                except Exception:
                    probe = None
                if probe and (probe[0].get('name') == rows[idxs[0]][0].get('name')
                              and probe[0].get('url') == rows[idxs[0]][0].get('url')):
                    picked = []
                    for i in idxs:
                        try:
                            picked.append(rows[i][0])
                        except Exception:
                            pass
                    if len(picked) == len(idxs):
                        return picked
        out = []
        for i in idxs:
            try:
                entries, _err, _total = self._load_db_json_entries(file_path, i, 1)
            except Exception:
                entries = []
            if entries:
                out.extend(entries)
        return out

    def _db_cat_content(self, tid, pg=1):
        """第二层：某个分类下的所有视频条目，网格排列（点击条目才在这里之上的第三层解析地址）

        分类层已关闭时，旧的 dbcat:// 链接（宿主缓存）直接落到这个文件的平铺网格。
        """
        if not getattr(self, 'db_category_layer', False):
            try:
                payload = json.loads(self.b64u_decode(tid[len(self.DB_CAT_PREFIX):]))
                file_path = payload.get('f')
            except Exception:
                file_path = ''
            if file_path:
                return self._db_entries_content(file_path, pg)
        try:
            self._entry_cover_req_used = 0
        except Exception:
            pass
        limit = getattr(self, 'db_grid_limit', 50)
        try:
            limit = max(1, int(limit or 50))
        except Exception:
            limit = 50
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        try:
            payload = json.loads(self.b64u_decode(tid[len(self.DB_CAT_PREFIX):]))
            file_path = payload.get('f')
            cat_key = payload.get('c')
        except Exception:
            return {'page': pg, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._db_info_item('', '分类', '分类参数无效，请返回重新进入')]}
        if not file_path or not os.path.exists(file_path):
            return {'page': pg, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._db_info_item(file_path or '', '分类', '原文件不存在或无法访问')]}
        cats, cat_map, err = self._db_categories(file_path)
        if err and not cat_map:
            return {'page': pg, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._db_info_item(file_path, os.path.basename(file_path), err)]}
        cat_name = os.path.basename(file_path)
        for c in cats or []:
            if c.get('key') == cat_key:
                cat_name = c.get('name') or cat_name
                break
        idxs = list((cat_map or {}).get(cat_key) or [])
        if not idxs:
            return {'page': pg, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._db_info_item(file_path, cat_name, '该分类下没有条目，请返回上一页')]}
        total = len(idxs)
        pagecount = max(1, (total + limit - 1) // limit)
        if pg > pagecount:
            pg = pagecount
        offset = (pg - 1) * limit
        window = idxs[offset:offset + limit]
        entries = self._db_entries_at(file_path, window)
        if not entries:
            return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': total,
                    'list': [self._db_info_item(file_path, cat_name, '这一页没有读到条目，请返回上一页')]}
        items = []
        for pos, entry in enumerate(entries):
            if pos >= len(window):
                break
            gi = window[pos]
            try:
                payload2 = self.b64u_encode(json.dumps({'f': file_path, 'i': gi}, ensure_ascii=False))
            except Exception:
                payload2 = ''
            items.append({
                'vod_id': self.DB_ENTRY_PREFIX + payload2,
                'vod_name': entry.get('name') or ('条目%d' % (gi + 1)),
                'vod_pic': self._resolve_entry_cover(entry, file_path),
                'vod_remarks': entry.get('remarks') or ('%d / %d' % (offset + pos + 1, total)),
                'vod_tag': 'dbentry',
                'style': {'type': 'grid', 'ratio': 1}
            })
        return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': total, 'list': items}

    def _json_pick_items(self, data):
        """快路径：找出条目列表，只认一层包裹，不做深挖"""
        if isinstance(data, list):
            return data
        if not isinstance(data, dict):
            return None
        if isinstance(data.get('vod_play_url'), str) and data.get('vod_play_url'):
            return [data]
        keys = ['list', 'data', 'items', 'videos', 'vod', 'results', 'rows', 'records', 'resource']
        for k in keys:
            v = data.get(k)
            if isinstance(v, list) and v:
                return v
            if isinstance(v, dict):
                for k2 in keys:
                    v2 = v.get(k2)
                    if isinstance(v2, list) and v2:
                        return v2
        if data and all(isinstance(v, dict) for v in data.values()):
            return list(data.values())
        if data and all(isinstance(v, str) for v in data.values()) and any('://' in v for v in data.values()):
            return [{'name': k, 'url': v} for k, v in data.items()]
        return [data]

    def _read_json_page(self, file_path, offset, limit):
        index, err, _cats, _cat_map = self._json_entry_index(file_path)
        if index is None:
            return [{'name': os.path.basename(file_path) or '文件', 'url': '', 'play_url': '', 'pic': '', 'remarks': err or '读取失败'}], '', 0
        if not index:
            return [{'name': os.path.basename(file_path) or '文件', 'url': '', 'play_url': '', 'pic': '', 'remarks': '未解析出条目'}], '', 0
        window = index[offset:offset + limit]
        entries = [{'name': t[0], 'url': t[1], 'play_url': t[2], 'pic': t[3], 'remarks': t[4]} for t in window]
        return entries, '', len(index)

    def _entry_default_pic(self, entry, file_path):
        try:
            url = str((entry or {}).get('url') or '')
            if url.startswith('file://'):
                url = url[7:]
            if url and os.path.isfile(url):
                return self.get_list_cover(url)
        except Exception:
            pass
        return self.file_icons.get('video', self.file_icons.get('list', ''))

    def _cache_remote_cover(self, url):
        try:
            if not url or not url.startswith(('http://', 'https://')):
                return None
            failed = getattr(self, '_entry_cover_failed', None)
            if failed is None:
                self._entry_cover_failed = set()
                failed = self._entry_cover_failed
            if url in failed:
                return None
            cached = self._cover_cache_file_for_key('extcover_%s' % url)
            if os.path.exists(cached) and os.path.isfile(cached) and os.path.getsize(cached) > 0:
                return cached
            if not self._cover_list_online_budget_ok():
                return None
            headers = {
                'User-Agent': NET_UA_PC,
                'Referer': NetMusicProvider._referer_for_url(url),
                'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                'Accept-Encoding': 'identity',
                'Connection': 'keep-alive'
            }
            data = NetMusicProvider._http_get_bytes(url, headers, 10, 1, self.session)
            if not data or not NetMusicProvider._is_image_bytes(data):
                failed.add(url)
                return None
            if len(data) > 500 * 1024:
                data = UltraFastCoverExtractor._compress_image(data, max_size=(300, 300), quality=65)
            os.makedirs(COVER_CACHE_DIR, exist_ok=True)
            with open(cached, 'wb') as f:
                f.write(data)
            if os.path.exists(cached) and os.path.getsize(cached) > 0:
                return cached
        except Exception as e:
            self.log('⚠️ 条目封面缓存失败: %s' % e)
        return None

    def _resolve_entry_cover(self, entry, file_path):
        """列表层封面：本地优先 -> 已缓存 -> 直接把 URL 交给宿主；列表阶段不下载、不搬迁"""
        pic = str((entry or {}).get('pic') or '').strip()
        if pic:
            if pic.startswith('data:'):
                return pic
            if pic.startswith(('http://', 'https://')):
                return pic
            local = pic[7:] if pic.startswith('file://') else pic
            try:
                if os.path.isfile(local) and os.path.getsize(local) > 0:
                    return 'file://' + local
                base_dir = os.path.dirname(file_path) if file_path else ''
                rel = os.path.join(base_dir, pic)
                if base_dir and os.path.isfile(rel) and os.path.getsize(rel) > 0:
                    return 'file://' + rel
            except Exception:
                pass
        try:
            url = str((entry or {}).get('url') or '')
            if url.startswith('file://'):
                url = url[7:]
            if url and os.path.isfile(url):
                return self._cover_local_only(url, allow_embed=False)
        except Exception:
            pass
        return self.file_icons.get('video', self.file_icons.get('list', ''))

    def _cover_local_only(self, file_path, allow_embed=True):
        """只查本地：缓存文件 -> 同目录同名图/常见封面名 -> 内嵌（转 data uri，不落盘）；不联网"""
        try:
            cached_path = self._get_cached_cover_path(file_path)
            if cached_path:
                return f"file://{cached_path}"
        except Exception:
            pass
        try:
            cover_path = self.find_local_cover_image(file_path)
            if cover_path and self._valid_cover_file(cover_path):
                return "file://" + cover_path
        except Exception:
            pass
        if allow_embed:
            try:
                uri = self._embed_cover_ref(file_path)
                if uri:
                    return uri
            except Exception:
                pass
        return self.DEFAULT_AUDIO_ICON

    def _embed_cover_ref(self, file_path):
        """内嵌封面：解出来落盘成 jpg 再返回 file://
        （原来直接返回 data URI，几十到几百 KB 的 base64 超出宿主对 data URI 的长度上限，列表里就显示成空白/占位）"""
        try:
            uri = self._extract_embedded_cover(file_path)
        except Exception:
            return None
        if not uri or not uri.startswith('data:image'):
            return None
        match = re.match(r'data:image/(\w+);base64,(.+)', uri, re.S)
        if not match:
            return None
        try:
            mtime = int(os.path.getmtime(file_path))
        except Exception:
            mtime = 0
        try:
            cache_path = self._cover_cache_file_for_key('embed_%s_%s' % (file_path, mtime))
        except Exception:
            return None
        try:
            if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
                return 'file://' + cache_path
        except Exception:
            pass
        try:
            data = base64.b64decode(match.group(2))
        except Exception:
            return None
        if not data:
            return None
        small = None
        try:
            small = UltraFastCoverExtractor._compress_image(data, max_size=(400, 400), quality=78)
        except Exception:
            small = None
        if not small:
            small = data
        try:
            if not NetMusicProvider._is_image_bytes(small) or len(small) < 512:
                return None
            os.makedirs(COVER_CACHE_DIR, exist_ok=True)
            tmp_file = cache_path + '.part'
            with open(tmp_file, 'wb') as f:
                f.write(small)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except Exception:
                    pass
            os.replace(tmp_file, cache_path)
            if not self._valid_cover_file(cache_path):
                try:
                    os.remove(cache_path)
                except Exception:
                    pass
                return None
            return 'file://' + cache_path
        except Exception:
            return None

    def _flatten_play_field(self, v, depth=0):
        """把 [{'name':..,'url':..}] / {'线路':[...]} 这类播放字段摊平成 名$地址#名$地址 串"""
        try:
            if depth > 4:
                return ''
            if isinstance(v, str):
                return v.strip()
            if isinstance(v, list):
                parts = []
                for x in v:
                    if isinstance(x, str):
                        if '://' in x:
                            parts.append(x.strip())
                    elif isinstance(x, dict):
                        nm = ''
                        for kk in ('name', 'title', 'episode', '集数', '名称'):
                            if isinstance(x.get(kk), str) and x.get(kk).strip():
                                nm = x[kk].strip()
                                break
                        u = ''
                        for kk in ('url', 'play_url', 'link', 'src', '地址'):
                            if isinstance(x.get(kk), str) and '://' in x.get(kk):
                                u = x[kk].strip()
                                break
                        if not u:
                            u = self._flatten_play_field(x, depth + 1)
                        if u and '://' in u:
                            parts.append(('%s$%s' % (nm, u)) if (nm and '$' not in u) else u)
                return '#'.join(parts)
            if isinstance(v, dict):
                vals = list(v.values())
                if vals and all(isinstance(x, str) and '://' in x for x in vals):
                    return '#'.join('%s$%s' % (kk, vv) for kk, vv in v.items())
                groups = []
                for kk, vv in v.items():
                    sub = self._flatten_play_field(vv, depth + 1)
                    if not sub:
                        continue
                    if ('$' in sub) or ('#' in sub):
                        groups.append(sub)
                    elif '://' in sub:
                        groups.append('%s$%s' % (kk, sub))
                return '$$$'.join(groups)
            return ''
        except Exception:
            return ''

    def _tidy_cover_cache_once(self):
        """每次启动做一次轻量清理：删 0 字节、删与可见文件重复的隐藏文件；后台线程跑，不阻塞列表"""
        if getattr(self, '_cover_tidy_done', False):
            return
        self._cover_tidy_done = True
        try:
            import threading as _th
            t = _th.Thread(target=self._tidy_cover_cache_worker)
            t.setDaemon(True)
            t.start()
            return
        except Exception:
            pass
        try:
            self._tidy_cover_cache_worker()
        except Exception:
            pass

    def _tidy_cover_cache_worker(self):
        try:
            if not os.path.isdir(COVER_CACHE_DIR):
                return
            names = os.listdir(COVER_CACHE_DIR)[:3000]
            removed = 0
            for name in names:
                fp = os.path.join(COVER_CACHE_DIR, name)
                try:
                    if not os.path.isfile(fp):
                        continue
                    if name.startswith('.') and name.endswith('.jpg'):
                        visible = os.path.join(COVER_CACHE_DIR, name[1:])
                        if os.path.exists(visible):
                            os.remove(fp)
                            removed += 1
                            continue
                    if os.path.getsize(fp) == 0:
                        os.remove(fp)
                        removed += 1
                except Exception:
                    continue
            if removed:
                self.log('🧹 封面缓存清理：删除 %d 个重复或空文件' % removed)
        except Exception:
            pass

    def _is_db_or_json_path(self, p):
        """只在「看起来是本地 db/json 文件且真实存在」时为真；任何异常一律返回假，绝不影响列表"""
        try:
            if not isinstance(p, str) or not p:
                return False
            low = p.lower()
            if low.startswith(('http://', 'https://', 'dbentry://', 'dbfolder://', 'dbmore://', 'list://', 'folder://')):
                return False
            ext = self.get_file_ext(p).lower()
            if ext not in ('db', 'sqlite', 'sqlite3', 'db3', 'json'):
                return False
            return os.path.isfile(p)
        except Exception:
            return False

    def _db_open_item(self, file_path):
        name = os.path.basename(file_path) if file_path else '文件'
        ext = self.get_file_ext(file_path)
        icon = self.file_icons.get('database' if self.is_db_file(ext) else 'json', self.file_icons.get('list', ''))
        return {'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(file_path),
                'vod_name': name, 'vod_pic': icon, 'vod_remarks': '',
                'vod_tag': 'folder', 'style': {'type': 'grid', 'ratio': 1}}

    def _db_dir_content(self, tid, pg=1):
        """第一层：点开 db/json 文件 → 文件里的各个分类（网格）；文件里没有分类就照旧直接平铺条目"""
        if isinstance(tid, str) and tid.startswith(self.DB_CAT_PREFIX):
            return self._db_cat_content(tid, pg)
        self._tidy_cover_cache_once()
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        limit = getattr(self, 'db_grid_limit', 50)
        try:
            file_path = self.b64u_decode(tid[len(self.DB_DIR_PREFIX):])
        except Exception:
            return {'page': pg, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._db_info_item('', '文件', '路径无效，请返回重新进入')]}
        try:
            grid = self._db_cat_grid(file_path, pg)
        except Exception as cat_err:
            grid = None
            try:
                self.log('⚠️ 分类层异常，已回退到条目列表: %s' % cat_err)
            except Exception:
                pass
        if grid is not None:
            return grid
        return self._db_entries_content(file_path, pg)

    def _db_entries_content(self, file_path, pg=1):
        """文件里所有视频条目的网格（没有分类的文件就是这一层）；点了条目才在下一层解析地址"""
        self._tidy_cover_cache_once()
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        limit = getattr(self, 'db_grid_limit', 50)
        file_name = os.path.basename(file_path) if file_path else '文件'
        offset = (pg - 1) * limit
        entries, err, total = self._load_db_json_entries(file_path, offset, limit)
        if err and not entries:
            return {'page': pg, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._db_info_item(file_path, file_name, err)]}
        pagecount = max(1, (int(total) + limit - 1) // limit) if total else 1
        if pg > pagecount:
            pg = pagecount
            offset = (pg - 1) * limit
            entries, err, total = self._load_db_json_entries(file_path, offset, limit)
        if not entries:
            return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': int(total or 0),
                    'list': [self._db_info_item(file_path, file_name, '这一页没有条目，请返回上一页')]}
        items = []
        for i, entry in enumerate(entries):
            idx = offset + i
            payload = self.b64u_encode(json.dumps({'f': file_path, 'i': idx}, ensure_ascii=False))
            items.append({
                'vod_id': self.DB_ENTRY_PREFIX + payload,
                'vod_name': entry.get('name') or ('条目%d' % (idx + 1)),
                'vod_pic': self._resolve_entry_cover(entry, file_path),
                'vod_remarks': entry.get('remarks') or ('%d / %d' % (idx + 1, int(total or 0))),
                'vod_tag': 'dbentry',
                'style': {'type': 'grid', 'ratio': 1}
            })
        return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': int(total or 0), 'list': items}

    def _handle_db_json_grid(self, file_path, vod_id, ext=None, offset=0):
        if not offset:
            try:
                grid = self._db_cat_grid(file_path, 1)
            except Exception as cat_err:
                grid = None
                try:
                    self.log('⚠️ 分类层异常，已回退到条目列表: %s' % cat_err)
                except Exception:
                    pass
            if grid is not None:
                return {'list': grid.get('list') or []}
        file_name = os.path.basename(file_path) if file_path else '文件'
        limit = getattr(self, 'db_grid_limit', 500)
        entries, err, total = self._load_db_json_entries(file_path, offset, limit)
        if err and not entries:
            return {'list': [self._db_info_item(file_path, file_name, err)]}
        if not entries:
            return {'list': [self._db_info_item(file_path, file_name, '未在该文件中找到可播放的视频条目')]}
        items = []
        for i, entry in enumerate(entries):
            idx = offset + i
            payload = self.b64u_encode(json.dumps({'f': file_path, 'i': idx}, ensure_ascii=False))
            items.append({
                'vod_id': self.DB_ENTRY_PREFIX + payload,
                'vod_name': entry.get('name') or ('条目%d' % (idx + 1)),
                'vod_pic': self._resolve_entry_cover(entry, file_path),
                'vod_remarks': entry.get('remarks') or '',
                'vod_tag': 'dbentry',
                'style': {'type': 'grid', 'ratio': 1}
            })
        shown = offset + len(entries)
        if total > shown:
            payload = self.b64u_encode(json.dumps({'f': file_path, 'o': shown}, ensure_ascii=False))
            items.append({
                'vod_id': self.DB_MORE_PREFIX + payload,
                'vod_name': '➕ 加载更多（剩余 %d 条）' % (total - shown),
                'vod_pic': self.file_icons.get('database', self.file_icons.get('list', '')),
                'vod_remarks': '%d / %d' % (shown, total),
                'style': {'type': 'grid', 'ratio': 1}
            })
        return {'list': items}

    def _handle_db_more_page(self, id_val):
        try:
            payload = json.loads(self.b64u_decode(id_val[len(self.DB_MORE_PREFIX):]))
            file_path = payload.get('f')
            offset = int(payload.get('o', 0))
        except Exception:
            return {'list': [self._db_info_item('', '数据库条目', '分页参数无效，请返回重新进入文件列表')]}
        return self._handle_db_json_grid(file_path, id_val, None, offset)

    def _handle_db_entry_detail(self, id_val):
        try:
            payload = json.loads(self.b64u_decode(id_val[len(self.DB_ENTRY_PREFIX):]))
            file_path = payload.get('f')
            index = int(payload.get('i', 0))
        except Exception:
            return {'list': [self._db_info_item('', '数据库条目', '条目参数无效，请返回重新进入文件列表')]}
        if not file_path or not os.path.exists(file_path):
            return {'list': [self._db_info_item(file_path or '', '数据库条目', '原文件不存在或无法访问')]}
        entries, err, total = self._load_db_json_entries(file_path, index, 1)
        if not entries:
            return {'list': [self._db_info_item(file_path, os.path.basename(file_path), err or '该条目没有可播放地址')]}
        entry = entries[0]
        name = entry.get('name') or ('条目%d' % (index + 1))
        play_url = entry.get('play_url') or ''
        url = entry.get('url') or ''
        ext = self.get_file_ext(file_path)
        from_name = '数据库' if self.is_db_file(ext) else ''
        if play_url:
            vod_play_from, vod_play_url = self._build_play_lines(play_url, from_name)
            if not vod_play_url:
                return {'list': [self._db_info_item(file_path, name, '该条目的播放地址无法解析，原始内容：%s' % str(play_url)[:200])]}
        elif url:
            vod_play_from, vod_play_url = '默认线路', '播放$' + url
        elif play_url == '' and not url:
            return {'list': [self._db_info_item(file_path, name, '该条目没有可播放的视频地址')]}
        else:
            return {'list': [self._db_info_item(file_path, name, '该条目没有可播放的视频地址')]}
        return {'list': [{
            'vod_id': id_val,
            'vod_name': name,
            'vod_pic': self._resolve_entry_cover(entry, file_path),
            'vod_play_from': vod_play_from,
            'vod_play_url': vod_play_url,
            'vod_remarks': entry.get('remarks') or ('第 %d 条 / 共 %d 条' % (index + 1, total)),
            'style': {'type': 'list'}
        }]}

    def _format_live_source(self, items, file_path, vod_id, ext):
        channels = {}
        for item in items:
            name = item.get('name', '').strip()
            url = item.get('url', '')
            if not name or not url:
                continue
            clean_name = re.sub(r'^\[[^\]]+\]\s*', '', name)
            clean_name = re.sub(r'\s*[\[\(（]\s*\d+\s*[\]\)）]\s*$', '', clean_name)
            clean_name = re.sub(r'\s*[线|L|l]ine?\s*\d+$', '', clean_name, flags=re.I)
            clean_name = clean_name.strip()
            if clean_name not in channels:
                channels[clean_name] = []
            channels[clean_name].append(url)
        if not channels:
            play_urls = self._build_play_urls(items)
            pic = items[0].get('pic', '') if items else self.file_icons['list']
            return {'list': [{
                'vod_id': vod_id,
                'vod_name': os.path.basename(file_path),
                'vod_pic': pic,
                'vod_play_from': '播放列表',
                'vod_play_url': '#'.join(play_urls),
                'vod_remarks': f'共{len(items)}条',
                'style': {'type': 'list'}
            }]}
        max_lines = max(len(urls) for urls in channels.values())
        original_max_lines = max_lines
        if max_lines > 1:
            max_lines = 1
        from_list = []
        url_list = []
        for line_idx in range(max_lines):
            line_name = f"线路{line_idx + 1}"
            channel_urls = []
            for channel_name, urls in channels.items():
                if line_idx < len(urls):
                    channel_urls.append(f"{channel_name}${urls[line_idx]}")
            if channel_urls:
                from_list.append(line_name)
                url_list.append('#'.join(channel_urls))
        if not from_list:
            play_urls = self._build_play_urls(items)
            pic = items[0].get('pic', '') if items else self.file_icons['list']
            return {'list': [{
                'vod_id': vod_id,
                'vod_name': os.path.basename(file_path),
                'vod_pic': pic,
                'vod_play_from': '播放列表',
                'vod_play_url': '#'.join(play_urls),
                'vod_remarks': f'共{len(items)}条',
                'style': {'type': 'list'}
            }]}
        colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
        color = colors[hash(os.path.basename(file_path)) % len(colors)]
        first_char = os.path.basename(file_path)[0].upper() if os.path.basename(file_path) else "L"
        icon_svg = self._generate_colored_icon(color, first_char)
        current_date = time.strftime('%Y.%m.%d', time.localtime())
        total_channels = len(channels)
        total_programs = sum(len(urls) for urls in channels.values())
        remarks = f'更新时间{current_date}'
        if original_max_lines > 1:
            remarks += f' (仅显示第1条线路)'
        return {'list': [{
            'vod_id': vod_id,
            'vod_name': os.path.basename(file_path),
            'vod_pic': icon_svg,
            'vod_play_from': '$$$'.join(from_list),
            'vod_play_url': '$$$'.join(url_list),
            'vod_remarks': remarks,
            'vod_content': f'共 {total_channels} 个频道，{total_programs} 条节目线路',
            'style': {'type': 'list'},
            'type': 'live',
            'vod_type': 4,
            'vod_class': 'live',
            'vod_style': {'type': 'live'},
            'playerType': 2
        }]}
    
    # ==================== 本地直播（txt / m3u）：分类 → 频道 → 点击播放 ====================

    def _live_page_limit(self):
        try:
            n = int(getattr(self, 'live_grid_limit', 50) or 50)
        except Exception:
            n = 50
        return max(1, n)

    def _live_icon(self):
        """m3u/txt 里的频道/视频条目：封面用外面普通视频文件那一张
        （原来用 file_icons['list']，那张 icons8 图只有 255 字节，手机上等于加载不出来，整屏都是灰底占位）"""
        try:
            return self.file_icons.get('video') or self.file_icons.get('video_playlist') or self.file_icons.get('list', '')
        except Exception:
            return ''

    def _live_info_item(self, file_path, title, message):
        item = self._db_info_item(file_path, title, message)
        try:
            item['vod_pic'] = self._live_icon()
        except Exception:
            pass
        return item

    def _live_entries(self, file_path):
        """读本地直播源里的频道（名字/地址/分组），按文件版本缓存，翻页不重复解析"""
        try:
            st = os.stat(file_path)
            key = (file_path, st.st_mtime, st.st_size)
        except Exception:
            return [], '文件无法访问'
        cache = getattr(self, '_live_grid_cache', None)
        if cache is None:
            self._live_grid_cache = {}
            cache = self._live_grid_cache
        if key in cache:
            return cache[key], ''
        try:
            ext = self.get_file_ext(file_path).lower()
            if ext in ('m3u', 'm3u8'):
                entries = self._parse_live_m3u_entries(file_path)
            else:
                entries = self._parse_live_txt_entries(file_path)
        except Exception as e:
            return [], '直播源读取失败：%s' % e
        seen = set()
        out = []
        for e in entries:
            url = str(e.get('url') or '').strip()
            name = str(e.get('name') or '').strip()
            if not url or not name:
                continue
            sig = (name, url)
            if sig in seen:
                continue
            seen.add(sig)
            out.append({'name': name, 'url': url, 'group': str(e.get('group') or '').strip() or '未分组'})
        cache[key] = out
        if len(cache) > 3:
            for k in list(cache.keys())[:-3]:
                cache.pop(k, None)
        return out, ''

    def _m3u8_looks_like_channel_list(self, file_path):
        """扩展名是 .m3u8 但内容是「一堆频道」的，也按本地直播源铺网格；切片播放单不动"""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                head = f.read(256 * 1024)
        except Exception:
            return False
        if '#EXT-X-TARGETDURATION' in head or '#EXT-X-MEDIA-SEQUENCE' in head:
            return False
        return head.count('#EXTINF') > 5 and head.count('://') > 5

    def _m3u_is_media_playlist(self, file_path):
        """切片播放单（#EXT-X-TARGETDURATION 这类）不是频道列表，按原样当播放列表处理"""
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                head = f.read(8192)
            if '#EXT-X-TARGETDURATION' in head or '#EXT-X-MEDIA-SEQUENCE' in head or '#EXT-X-STREAM-INF' in head:
                return True
        except Exception:
            pass
        return False

    def _parse_live_m3u_entries(self, file_path):
        """m3u/m3u8：取 group-title / EXTGRP 当分组；HLS 切片播放单不当频道列表"""
        out = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read(4 * 1024 * 1024)
        except Exception:
            return out
        if '#EXT-X-TARGETDURATION' in content or '#EXT-X-MEDIA-SEQUENCE' in content:
            return out
        group = ''
        name = ''
        for raw in content.split('\n')[:40000]:
            line = raw.strip()
            if not line:
                continue
            upper = line.upper()
            if upper.startswith('#EXTINF:'):
                g = re.search(r'group-title="([^"]*)"', line, re.I) or re.search(r'tvg-group="([^"]*)"', line, re.I)
                if g:
                    group = g.group(1).strip()
                nm = re.search(r',([^,]+)$', line)
                if not nm:
                    nm = re.search(r'tvg-name="([^"]+)"', line, re.I)
                name = nm.group(1).strip() if nm else ''
            elif upper.startswith('#EXTGRP:'):
                group = line.split(':', 1)[1].strip()
            elif line.startswith('#'):
                continue
            else:
                url = re.sub(r'\s+', '', line)
                if self.is_playable_url(url):
                    out.append({'name': name or ('频道%d' % (len(out) + 1)), 'url': url,
                                'group': group or '未分组'})
                name = ''
        return out

    def _entry_name_from_url(self, url, idx):
        """裸链接没有名字：用链接里的 video_id/id 尾巴凑一个能区分开的名字"""
        try:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            for k in ('video_id', 'vid', 'id', 'tid', 'file_id', 'fileid', 'item_id'):
                v = (q.get(k) or [''])[0]
                if v:
                    return '视频 %d · %s' % (idx, v[-8:])
            host = urllib.parse.urlparse(url).netloc
            if host:
                return '视频 %d · %s' % (idx, host.split('.')[-2] if '.' in host else host)
        except Exception:
            pass
        return '视频 %d' % idx

    def _parse_live_txt_entries(self, file_path):
        """txt 直播源：`分类,#genre#` 与 `[分类]` 都当分组，`频道名,地址` 当频道"""
        out = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        except Exception:
            return out
        if not content:
            return out
        is_live = False
        try:
            is_live = self._is_txt_live_source(content, file_path)
        except Exception:
            is_live = False
        group = ''
        for raw in content.split('\n'):
            line = raw.strip()
            if not line:
                continue
            if ',#genre#' in line:
                group = line.split(',', 1)[0].strip()
                is_live = True
                continue
            if line.startswith('#'):
                continue
            bracket = re.match(r'^\[(.+)\]$', line)
            if bracket:
                group = bracket.group(1).strip()
                continue
            if ',' in line:
                name, rest = line.split(',', 1)
                name = name.strip().strip('"').strip()
                if not name:
                    continue
                url = ''
                for cand in re.split(r'[,\s]+', rest.strip()):
                    cand = cand.strip().strip('"')
                    if cand and self.is_playable_url(cand):
                        url = cand
                        break
                if not url:
                    continue
                out.append({'name': name, 'url': url, 'group': group or '未分组'})
                is_live = True
                continue
            m = re.match(r'^(.+?)\s+(https?://\S+)$', line)
            if m:
                out.append({'name': m.group(1).strip(), 'url': m.group(2).strip(),
                            'group': group or '未分组'})
                is_live = True
                continue
            # 整行只有一个链接（抖音直链那种），没有名称也要读出来，按序号+链接 id 自动起名
            if self.is_playable_url(line) and ' ' not in line:
                out.append({'name': self._entry_name_from_url(line, len(out) + 1), 'url': line,
                            'group': group or '未分组'})
                is_live = True
        if not is_live:
            return []
        return out

    def _live_groups(self, entries):
        """把频道按分组汇总（保持文件里的顺序）；不到两个分组就当没有分类"""
        order = []
        counts = {}
        for e in entries or []:
            g = str(e.get('group') or '').strip() or '未分组'
            if g not in counts:
                order.append(g)
                counts[g] = 0
            counts[g] += 1
        if len(order) < 2:
            return []
        groups = []
        for g in order:
            groups.append({'name': g, 'count': counts[g]})
        return groups

    def _live_cat_item(self, file_path, group):
        payload = self.b64u_encode(json.dumps({'f': file_path, 'g': group['name']}, ensure_ascii=False))
        return {
            'vod_id': self.LIVE_CAT_PREFIX + payload,
            'vod_name': group['name'],
            'vod_pic': self.file_icons.get('folder', self._live_icon()),
            'vod_remarks': '%d 个频道' % int(group.get('count') or 0),
            'vod_tag': 'folder',
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _live_ch_item(self, file_path, idx, entry, total):
        payload = self.b64u_encode(json.dumps({'f': file_path, 'i': idx}, ensure_ascii=False))
        name = entry.get('name') or ('频道%d' % (idx + 1))
        return {
            'vod_id': self.LIVE_CH_PREFIX + payload,
            'vod_name': name,
            'vod_pic': self._live_icon(),
            'vod_remarks': '%d / %d' % (idx + 1, total),
            'vod_tag': 'livech',
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _live_more_item(self, file_path, group, shown, total):
        payload = self.b64u_encode(json.dumps({'f': file_path, 'g': group, 'o': shown}, ensure_ascii=False))
        return {
            'vod_id': self.LIVE_MORE_PREFIX + payload,
            'vod_name': '➕ 加载更多（剩余 %d 条）' % (total - shown),
            'vod_pic': self._live_icon(),
            'vod_remarks': '%d / %d' % (shown, total),
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _live_cat_grid(self, file_path, pg=1):
        """第一层：文件里的分组（分类）网格，50 个一页"""
        entries, err = self._live_entries(file_path)
        if not entries:
            return {'page': 1, 'pagecount': 1, 'limit': self._live_page_limit(), 'total': 0,
                    'list': [self._live_info_item(file_path, os.path.basename(file_path) if file_path else '直播源',
                                                  err or '这个文件里没读到直播频道')]}
        groups = self._live_groups(entries)
        if not groups:
            return None
        limit = self._live_page_limit()
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        total = len(groups)
        pagecount = max(1, (total + limit - 1) // limit)
        if pg > pagecount:
            pg = pagecount
        start = (pg - 1) * limit
        window = groups[start:start + limit]
        items = [self._live_cat_item(file_path, g) for g in window]
        return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': total, 'list': items}

    def _live_ch_grid(self, file_path, group=None, pg=1):
        """频道网格：group 为空时是文件里的全部频道"""
        limit = self._live_page_limit()
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1
        entries, err = self._live_entries(file_path)
        targets = []
        for i, e in enumerate(entries):
            if group and (e.get('group') or '未分组') != group:
                continue
            targets.append((i, e))
        if not targets:
            return {'page': 1, 'pagecount': 1, 'limit': limit, 'total': 0,
                    'list': [self._live_info_item(file_path, group or (os.path.basename(file_path) if file_path else '直播源'),
                                                  err or '这里没有频道，请返回上一页')]}
        total = len(targets)
        pagecount = max(1, (total + limit - 1) // limit)
        if pg > pagecount:
            pg = pagecount
        start = (pg - 1) * limit
        window = targets[start:start + limit]
        items = [self._live_ch_item(file_path, idx, e, total) for idx, e in window]
        return {'page': pg, 'pagecount': pagecount, 'limit': limit, 'total': total, 'list': items}

    def _live_dir_content(self, tid, pg=1):
        """点开本地直播文件：有分组先出分类，没有分组直接出频道"""
        try:
            file_path = self.b64u_decode(tid[len(self.LIST_PREFIX):])
        except Exception:
            file_path = ''
        if not file_path or not os.path.exists(file_path):
            return {'page': 1, 'pagecount': 1, 'limit': self._live_page_limit(), 'total': 0,
                    'list': [self._live_info_item(file_path or '', '直播源', '文件不存在或无法访问')]}
        grid = self._live_cat_grid(file_path, pg)
        if grid is not None:
            return grid
        return self._live_ch_grid(file_path, None, pg)

    def _live_cat_content(self, tid, pg=1):
        """某个分类里的频道"""
        try:
            payload = json.loads(self.b64u_decode(tid[len(self.LIVE_CAT_PREFIX):]))
            file_path = payload.get('f')
            group = payload.get('g')
        except Exception:
            return {'page': 1, 'pagecount': 1, 'limit': self._live_page_limit(), 'total': 0,
                    'list': [self._live_info_item('', '分类', '分类参数无效，请返回重新进入')]}
        if not file_path or not os.path.exists(file_path):
            return {'page': 1, 'pagecount': 1, 'limit': self._live_page_limit(), 'total': 0,
                    'list': [self._live_info_item(file_path or '', '分类', '原文件不存在或无法访问')]}
        return self._live_ch_grid(file_path, group, pg)

    def _live_detail_grid(self, file_path, vod_id):
        """宿主走详情这条路时：第一页（分类或频道）+「加载更多」格子"""
        if not file_path or not os.path.exists(file_path) or not os.path.isfile(file_path):
            return None
        grid = self._live_cat_grid(file_path, 1)
        group = None
        if grid is None:
            grid = self._live_ch_grid(file_path, None, 1)
            if not int(grid.get('total') or 0):
                return None
        items = list(grid.get('list') or [])
        total = int(grid.get('total') or 0)
        shown = len(items) if total else 0
        if total > shown and items:
            if str(items[0].get('vod_id', '')).startswith(self.LIVE_CAT_PREFIX):
                items.append(self._live_cat_more_item(file_path, shown, total))
            else:
                items.append(self._live_more_item(file_path, '', shown, total))
        return {'list': items}

    def _live_cat_more_item(self, file_path, shown, total):
        payload = self.b64u_encode(json.dumps({'f': file_path, 'g': None, 'o': shown}, ensure_ascii=False))
        return {
            'vod_id': self.LIVE_MORE_PREFIX + payload,
            'vod_name': '➕ 加载更多（剩余 %d 条）' % (total - shown),
            'vod_pic': self._live_icon(),
            'vod_remarks': '%d / %d' % (shown, total),
            'style': {'type': 'grid', 'ratio': 1}
        }

    def _handle_live_more(self, id_val):
        try:
            payload = json.loads(self.b64u_decode(id_val[len(self.LIVE_MORE_PREFIX):]))
            file_path = payload.get('f')
            group = payload.get('g')
            offset = max(0, int(payload.get('o', 0)))
        except Exception:
            return {'list': [self._live_info_item('', '直播源', '分页参数无效，请返回重新进入')]}
        limit = self._live_page_limit()
        if group:
            grid = self._live_ch_grid(file_path, group, 1)
        else:
            grid = self._live_cat_grid(file_path, 1)
            if grid is None:
                grid = self._live_ch_grid(file_path, None, 1)
        total = int(grid.get('total') or 0)
        if group:
            entries, _err = self._live_entries(file_path)
            targets = [(i, e) for i, e in enumerate(entries) if (e.get('group') or '未分组') == group]
        else:
            entries, _err = self._live_entries(file_path)
            groups = self._live_groups(entries)
            if groups:
                window = groups[offset:offset + limit]
                items = [self._live_cat_item(file_path, g) for g in window]
                shown = offset + len(items)
                if total > shown:
                    items.append(self._live_cat_more_item(file_path, shown, total))
                return {'list': items}
            targets = [(i, e) for i, e in enumerate(entries)]
        window = targets[offset:offset + limit]
        items = [self._live_ch_item(file_path, idx, e, total) for idx, e in window]
        shown = offset + len(items)
        if total > shown:
            items.append(self._live_more_item(file_path, group or '', shown, total))
        return {'list': items}

    def _handle_live_ch_detail(self, id_val):
        """点某个频道：只带这一条地址去播放"""
        try:
            payload = json.loads(self.b64u_decode(id_val[len(self.LIVE_CH_PREFIX):]))
            file_path = payload.get('f')
            idx = int(payload.get('i', 0))
        except Exception:
            return {'list': [self._live_info_item('', '频道', '频道参数无效，请返回重新进入')]}
        entries, err = self._live_entries(file_path)
        if not entries or idx < 0 or idx >= len(entries):
            return {'list': [self._live_info_item(file_path or '', '频道', err or '这条频道已不在文件里，请返回重新进入')]}
        entry = entries[idx]
        name = str(entry.get('name') or '').replace('$', ' ').replace('#', ' ').strip() or ('频道%d' % (idx + 1))
        return {'list': [{
            'vod_id': id_val,
            'vod_name': name,
            'vod_pic': self._live_icon(),
            'vod_play_from': '直播',
            'vod_play_url': '%s$%s' % (name, entry.get('url') or ''),
            'vod_remarks': (entry.get('group') or '未分组'),
            'style': {'type': 'list'}
        }]}


    def _parse_m3u_file(self, file_path):
        items = []
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                lines = f.readlines()
            current_name = None
            for line in lines[:10000]:
                line = line.strip()
                if line.startswith('#EXTINF:'):
                    name_match = re.search(r',(.+)$', line) or re.search(r'tvg-name="([^"]+)"', line)
                    current_name = name_match.group(1).strip() if name_match else None
                elif line and not line.startswith('#'):
                    if self.is_playable_url(line):
                        items.append({'name': current_name or f"线路{len(items)+1}", 'url': line})
                    current_name = None
        except:
            pass
        return items
    
    def _handle_novel_detail(self, file_path, vod_id, encoded):
        if not os.path.isfile(file_path):
            return {'list': []}
        cache_key = f"chapters_{encoded}"
        if cache_key in self.novel_chapters_cache:
            chapters = self.novel_chapters_cache[cache_key]
        else:
            chapters = NovelParser.parse_txt_novel(file_path)
            self.novel_chapters_cache[cache_key] = chapters
        self.current_novel = {'encoded_path': encoded, 'file_path': file_path, 'chapters': chapters}
        urls = []
        for i, c in enumerate(chapters):
            title = c['title']
            if title and len(title) > 2 and not title.strip().isdigit():
                urls.append(f"{title}$chapter{i}")
        return {'list': [{
            'vod_id': vod_id,
            'vod_name': os.path.basename(file_path),
            'vod_pic': self.file_icons['novel'],
            'vod_play_from': '小说章节',
            'vod_play_url': '#'.join(urls),
            'vod_remarks': f'共{len(chapters)}章',
            'style': {'type': 'list'}
        }]}
    
    def _handle_text_detail(self, file_path, vod_id):
        if not os.path.isfile(file_path):
            return {'list': []}
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            return {'list': [{
                'vod_id': vod_id,
                'vod_name': os.path.basename(file_path),
                'vod_pic': self.file_icons['text'],
                'vod_play_from': '文本阅读',
                'vod_play_url': f"阅读${vod_id}",
                'vod_content': content[:5000],
                'vod_remarks': f'共{len(content)}字',
                'style': {'type': 'list'}
            }]}
        except:
            return {'list': []}
    
    def _create_fallback_vod(self, file_path, file_type, vod_id, name=None):
        return {
            'vod_id': vod_id,
            'vod_name': os.path.basename(file_path),
            'vod_pic': self.file_icons[file_type],
            'vod_play_from': file_type,
            'vod_play_url': f"{name or os.path.splitext(os.path.basename(file_path))[0]}$file://{file_path}",
            'style': {'type': 'list'}
        }
    
    def _build_play_urls(self, items):
        play_urls = []
        for item in items:
            url = item.get('url') or item.get('play_url', '')
            if url:
                name = item.get('name', '').strip()
                if not name:
                    name = f"节目{len(play_urls)+1}"
                name = re.sub(r'[#$]', '', name)
                if '$$$' in url:
                    first_url = url.split('$$$')[0]
                    if '$' in first_url:
                        url_parts = first_url.split('$', 1)
                        if len(url_parts) == 2:
                            play_urls.append(f"{name}${url_parts[1]}")
                        else:
                            play_urls.append(f"{name}${first_url}")
                    else:
                        play_urls.append(f"{name}${first_url}")
                else:
                    play_urls.append(f"{name}${url}")
        return play_urls
    
    # ==================== 修改后的 _handle_audio_all_detail - 每首歌携带封面信息 ====================
    
    def _build_audio_playlist(self, dir_path, clicked_path=None):
        """
        生成音频播放列表：
        - 强制刷新，不用缓存
        - 从 clicked_path 开始循环排列
        - 每首歌 URL 带 session 时间戳，避免播放器续播
        - 每首歌带封面参数
        """
        audios = self.collect_audios_in_dir(dir_path, force_refresh=True)
        if not audios:
            return []
        audios.sort(key=lambda x: x['name'])

        if clicked_path:
            clicked_index = -1
            for i, audio in enumerate(audios):
                if audio['path'] == clicked_path:
                    clicked_index = i
                    break
            if clicked_index >= 0:
                reordered = audios[clicked_index:] + audios[:clicked_index]
            else:
                reordered = audios
        else:
            reordered = audios

        MAX_AUDIO_PLAYLIST = 500
        if len(reordered) > MAX_AUDIO_PLAYLIST:
            reordered = reordered[:MAX_AUDIO_PLAYLIST]

        # ⭐ 每次调用生成一个新 session（毫秒时间戳）
        session = int(time.time() * 1000)

        play_urls = []
        for idx, audio in enumerate(reordered):
            name = os.path.splitext(audio['name'])[0]
            if len(name) > 50:
                name = name[:47] + '...'
            cover_url = self.get_list_cover(audio['path'])

            params = ["s=%d" % session, "i=%d" % idx]
            if self._is_real_cover(cover_url):
                try:
                    encoded_cover = self.b64u_encode(cover_url)
                    params.append("cover=%s" % encoded_cover)
                except:
                    pass
            query = "&".join(params)
            audio_url = "%s%s?%s" % (self.MP3_PREFIX, audio['path'], query)
            play_urls.append("%s$%s" % (name, audio_url))
        return play_urls

    def _handle_audio_all_detail(self, dir_path, vod_id):
        """处理"全部音乐"入口 - 不缓存"""
        play_urls = self._build_audio_playlist(dir_path, clicked_path=None)
        if not play_urls:
            return {'list': []}
        all_audios = self.collect_audios_in_dir(dir_path, force_refresh=True)
        first_cover = None
        if all_audios:
            first_cover = self.get_list_cover(all_audios[0]['path'])
        if first_cover and first_cover != self.DEFAULT_AUDIO_ICON:
            display_pic = first_cover
        else:
            color = self.default_colors[hash(dir_path) % len(self.default_colors)]
            first_char = os.path.basename(dir_path)[0] if os.path.basename(dir_path) else "🎵"
            display_pic = self._generate_colored_icon(color, first_char)
        return {'list': [{
            'vod_id': vod_id,
            'vod_name': "🎵 %s (%d首)" % (os.path.basename(dir_path), len(all_audios)),
            'vod_pic': display_pic,
            'vod_play_from': '本地音乐',
            'vod_play_url': '#'.join(play_urls),
            'vod_remarks': "共%d首" % len(all_audios),
            'style': {'type': 'list'},
            'vod_player': '听'
        }]}

    def _handle_video_all_detail(self, dir_path, vod_id):
        videos = self.collect_videos_in_dir(dir_path)
        if not videos:
            return {'list': []}
        play_urls = [f"{os.path.splitext(v['name'])[0]}$file://{v['path']}" for v in videos]
        return {'list': [{
            'vod_id': vod_id,
            'vod_name': f"🎬 视频播放列表 - {os.path.basename(dir_path)} ({len(videos)}集)",
            'vod_pic': self.file_icons['video_playlist'],
            'vod_play_from': '本地视频',
            'vod_play_url': '#'.join(play_urls),
            'vod_remarks': f'共{len(videos)}集',
            'style': {'type': 'list'}
        }]}
    
    def _handle_file_detail(self, file_path):
        name = os.path.basename(file_path)
        ext = self.get_file_ext(name)
        vod = {'vod_id': file_path, 'vod_name': name, 'vod_play_from': '本地播放', 'vod_play_url': '', 'style': {'type': 'list'}}
        if self.is_audio_file(ext):
            return self._handle_audio_file_detail(file_path, name, vod)
        if ComicReader.is_supported(name):
            return ComicReader.get_comic_detail(file_path, name)
        if self.is_image_file(ext) or ext.lower() in ['heic', 'heif']:
            dir_path = os.path.dirname(file_path)
            all_images = self.collect_images_in_dir(dir_path)
            if len(all_images) > 1:
                clicked_index = -1
                for i, img in enumerate(all_images):
                    if img['path'] == file_path:
                        clicked_index = i
                        break
                reordered_images = []
                if clicked_index >= 0:
                    for i in range(clicked_index, len(all_images)):
                        reordered_images.append(all_images[i])
                    for i in range(0, clicked_index):
                        reordered_images.append(all_images[i])
                else:
                    reordered_images = all_images
                pic_urls = [f"file://{img['path']}" for img in reordered_images]
                vod.update({
                    'vod_play_url': f"浏览${self.PICS_PREFIX + '&&'.join(pic_urls)}",
                    'vod_name': f"🖼 {name} (当前目录 {len(all_images)}张)",
                    'vod_pic': f"file://{file_path}",
                    'vod_play_from': '图片浏览',
                    'vod_remarks': f'共{len(all_images)}张照片，循环播放',
                    'vod_player': '画'
                })
            else:
                vod.update({
                    'vod_play_url': f"查看${self.PICS_PREFIX}file://{file_path}",
                    'vod_pic': f"file://{file_path}",
                    'vod_name': f"🖼️ {name}",
                    'vod_player': '画'
                })
        elif self.is_media_file(ext):
            dir_path = os.path.dirname(file_path)
            all_videos = self.collect_videos_in_dir(dir_path)
            if len(all_videos) > 1:
                clicked_index = -1
                for i, video in enumerate(all_videos):
                    if video['path'] == file_path:
                        clicked_index = i
                        break
                reordered_videos = []
                if clicked_index >= 0:
                    for i in range(clicked_index, len(all_videos)):
                        reordered_videos.append(all_videos[i])
                    for i in range(0, clicked_index):
                        reordered_videos.append(all_videos[i])
                else:
                    reordered_videos = all_videos
                play_urls = [f"{os.path.splitext(v['name'])[0]}$file://{v['path']}" for v in reordered_videos]
                vod.update({
                    'vod_play_url': '#'.join(play_urls),
                    'vod_name': f"🎬 {name} (当前目录 {len(all_videos)}集)",
                    'vod_pic': self.file_icons['video_playlist'],
                    'vod_play_from': '本地视频',
                    'vod_remarks': f'共{len(all_videos)}集，循环播放'
                })
            else:
                vod.update({
                    'vod_play_url': f"{os.path.splitext(name)[0]}$file://{file_path}",
                    'vod_name': f"🎬 {name}",
                    'vod_pic': self.file_icons['video']
                })
        elif ext == 'json' or self.is_db_file(ext):
            return {'list': [self._db_open_item(file_path)]}
        elif self.is_list_file(ext) or self.is_db_file(ext) or self.is_magnet_file(ext) or ext in ['xlsx', 'xls']:
            prefix = self.MAGNET_PREFIX if (self.is_magnet_file(ext) or ext in ['xlsx', 'xls']) else self.LIST_PREFIX
            return self.detailContent([prefix + self.b64u_encode(file_path)])
        elif ext == 'php' or ext == 'py':
            return self.detailContent([self.TEXT_PREFIX + self.b64u_encode(file_path)])
        elif ext == 'zip' or ext in ['rar', '7z', 'tar', 'gz', 'bz2', 'xz']:
            vod.update({
                'vod_play_url': f"{os.path.splitext(name)[0]}$file://{file_path}",
                'vod_name': f"🗜️ {name}",
                'vod_pic': self.file_icons['zip'] if ext == 'zip' else self.file_icons['archive'],
                'vod_remarks': f'{ext.upper()}压缩包'
            })
        elif ext == 'txt':
            preview = ''
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    preview = f.read(4096)
            except:
                pass
            is_live = self._is_txt_live_source(preview, file_path)
            is_novel = self._is_txt_novel(preview, file_path) if not is_live else False
            is_magnet = self._is_magnet_txt_file(file_path)
            
            if is_magnet:
                return self.detailContent([self.MAGNET_PREFIX + self.b64u_encode(file_path)])
            elif is_live:
                return self.detailContent([self.LIST_PREFIX + self.b64u_encode(file_path)])
            elif is_novel:
                return self.detailContent([self.NOVEL_PREFIX + self.b64u_encode(file_path)])
            else:
                return self.detailContent([self.TEXT_PREFIX + self.b64u_encode(file_path)])
        else:
            return {'list': [vod]}
        return {'list': [vod]}
    
    def _handle_audio_file_detail(self, file_path, name, vod):
        """处理单个音频文件详情 - 从点击的歌开始循环"""
        dir_path = os.path.dirname(file_path)
        play_urls = self._build_audio_playlist(dir_path, clicked_path=file_path)
        all_audios = self.collect_audios_in_dir(dir_path, force_refresh=True)

        if not play_urls:
            cover_url = self.get_audio_cover_ultra_fast(file_path)
            if self._is_real_cover(cover_url):
                display_pic = cover_url
            else:
                color = self.default_colors[hash(name) % len(self.default_colors)]
                first_char = name[0] if name else "🎵"
                display_pic = self._generate_colored_icon(color, first_char)
            vod.update({
                'vod_play_url': "%s$%s%s" % (os.path.splitext(name)[0], self.MP3_PREFIX, file_path),
                'vod_name': "🎵 %s" % name,
                'vod_pic': display_pic,
                'vod_player': '听'
            })
            return {'list': [vod]}

        cover_url = self.get_audio_cover_ultra_fast(file_path)
        if self._is_real_cover(cover_url):
            display_pic = cover_url
        else:
            color = self.default_colors[hash(name) % len(self.default_colors)]
            first_char = name[0] if name else "🎵"
            display_pic = self._generate_colored_icon(color, first_char)

        vod.update({
            'vod_play_url': '#'.join(play_urls),
            'vod_name': "🎵 %s (共%d首)" % (name, len(all_audios)),
            'vod_pic': display_pic,
            'vod_play_from': '本地音乐',
            'vod_remarks': "从当前歌曲开始循环",
            'vod_player': '听'
        })
        return {'list': [vod]}

    def _diag_cover_fail(self, name, reason):
        """播放时取封面失败就追加一行到诊断文件，便于事后定位（不打扰界面）"""
        try:
            os.makedirs('/storage/emulated/0/tmp', exist_ok=True)
            with open('/storage/emulated/0/tmp/cover_diag.txt', 'a', encoding='utf-8') as f:
                f.write('%s\t%s\t%s\n' % (time.strftime('%m-%d %H:%M:%S'), name, reason))
        except Exception:
            pass

    def _bg_preload_page_covers(self, audio_paths):
        """后台给本页缺封面的音频逐个补网络封面（列表已秒开，不阻塞）
        每首间隔 0.2s 限速；失败的按原因短退避，不写长期黑名单；补完退出目录重进就是真封面"""
        try:
            pending = getattr(self, '_cover_bg_pending', None)
            if pending is None:
                self._cover_bg_pending = set()
                pending = self._cover_bg_pending
            todo = []
            for p in audio_paths:
                if p in pending:
                    continue
                try:
                    if self._get_cached_network_cover(p):
                        continue
                    # 已有本地同名封面 / 内嵌封面 / 已缓存封面：本来就有图，不必再联网，也不重复缓存
                    if self.get_list_cover(p, allow_network=False) != self.DEFAULT_AUDIO_ICON:
                        continue
                except Exception:
                    pass
                todo.append(p)
            todo = todo[:120]
            if not todo:
                return
            pending.update(todo)

            def _worker(paths):
                try:
                    for p in paths:
                        try:
                            if not self._get_cached_network_cover(p):
                                artist, song = self.extract_song_info(os.path.basename(p))
                                if not song:
                                    song = os.path.splitext(os.path.basename(p))[0]
                                self._clear_cover_net_neg(song, artist)
                                self._fetch_network_cover_for(p)
                        except Exception:
                            pass
                        time.sleep(0.2)
                finally:
                    try:
                        pending.difference_update(paths)
                    except Exception:
                        pass

            self.preload_executor.submit(_worker, todo)
        except Exception:
            pass

    def _is_real_cover(self, url):
        """判断一个封面字段是不是真的图（而不是默认占位）；不要用长度猜，短路径会误判"""
        try:
            u = str(url or '')
        except Exception:
            return False
        if not u or u == self.DEFAULT_AUDIO_ICON:
            return False
        return (u.startswith('file://') or u.startswith('http://') or u.startswith('https://')
                or u.startswith('data:image'))

    def _cover_for_play(self, file_path):
        """播放这首歌时才取封面：本地同名图 -> 内嵌 -> 已有缓存 -> 当场联网一次（跳过负缓存与限流）
        取到就落盘缓存，下次进目录直接命中；取不到返回 None 并记一行诊断"""
        try:
            c = self._get_cached_cover_path(file_path)
            if c:
                return 'file://' + c
        except Exception:
            pass
        try:
            cover_path = self.find_local_cover_image(file_path)
            if cover_path and self._valid_cover_file(cover_path):
                return 'file://' + cover_path
        except Exception:
            pass
        try:
            uri = self._embed_cover_ref(file_path)
            if uri:
                return uri
        except Exception:
            pass
        try:
            c = self._get_cached_network_cover(file_path)
            if c:
                return 'file://' + c
        except Exception:
            pass
        if not self.enable_online_cover:
            return None
        base = os.path.basename(file_path)
        try:
            artist, song = self.extract_song_info(base)
            if not song:
                song = os.path.splitext(base)[0]
            self._clear_cover_net_neg(song, artist)
            net = self._fetch_network_cover_for(file_path)
            if net:
                self.log('✅ 播放后已缓存封面: %s' % base)
                return net
            self._diag_cover_fail(base, getattr(self, '_cover_last_reason', '') or 'unknown')
        except Exception as e:
            self._diag_cover_fail(base, 'exception:%s' % str(e)[:50])
        return None

    def _handle_mp3_play(self, id):
        """处理MP3播放
        解析 ?s=xxx&i=xxx&cover=xxx 参数
        返回包含 artwork 字段，确保切歌时封面更新
        """
        # 如果 id 是 "歌曲名$路径" 格式，提取路径部分
        if '$' in str(id):
            parts = str(id).split('$', 1)
            if len(parts) == 2:
                id = parts[1]

        cover_url = None
        file_path = id.replace(self.MP3_PREFIX, '')

        # 解析 query 参数
        if '?' in file_path:
            file_path, query_str = file_path.split('?', 1)
        else:
            query_str = ''

        if query_str:
            params = {}
            for kv in query_str.split('&'):
                if '=' in kv:
                    k, v = kv.split('=', 1)
                    params[k] = v
            if 'cover' in params:
                try:
                    decoded = self.b64u_decode(params['cover'])
                    if decoded and '?cover=' in decoded:
                        decoded = decoded.split('?cover=')[0]
                    if decoded and decoded.startswith(('http://', 'https://', 'file://', 'data:image')):
                        cover_url = decoded
                except Exception as e:
                    print("⚠️ 解码封面失败: %s" % e)

        # 查找文件
        if not os.path.exists(file_path):
            test_paths = [
                file_path,
                '/storage/emulated/0/' + file_path.lstrip('/'),
                file_path.replace('//', '/')
            ]
            found = False
            for test_path in test_paths:
                if os.path.exists(test_path):
                    file_path = test_path
                    found = True
                    break
            if not found:
                return {"parse": 0, "playUrl": "", "url": "", "header": {}, "error": "文件不存在"}

        if not os.access(file_path, os.R_OK):
            return {"parse": 0, "playUrl": "", "url": "", "header": {}, "error": "文件无法读取"}

        play_url = "file://%s" % file_path
        result = {"parse": 0, "playUrl": "", "url": play_url, "header": {}, "vod_player": "听"}

        filename = os.path.basename(file_path)
        artist, song = self.extract_song_info(filename)
        result["title"] = song or filename
        result["artist"] = artist or ""

        # 封面
        if self._is_real_cover(cover_url):
            result["vod_pic"] = cover_url
            result["artwork"] = cover_url
            print("🎵 [播放] 使用URL封面: %s" % filename)
        else:
            auto_cover = self._cover_for_play(file_path)
            if auto_cover and auto_cover != self.DEFAULT_AUDIO_ICON:
                result["vod_pic"] = auto_cover
                result["artwork"] = auto_cover
                print("🎵 [播放] 自动提取封面: %s" % filename)
            else:
                color = self.default_colors[hash(filename) % len(self.default_colors)]
                first_char = filename[0] if filename else "🎵"
                fallback_cover = self._generate_colored_icon(color, first_char)
                result["vod_pic"] = fallback_cover
                result["artwork"] = fallback_cover
                print("🎵 [播放] 备用彩色封面: %s" % filename)

        # 歌词
        lyrics = self._get_local_lyrics(file_path)
        if lyrics:
            result["lrc"] = lyrics
        elif song and self.enable_online_lyrics:
            try:
                net_lyrics = self.get_network_lyrics(song, artist)
                if net_lyrics:
                    result["lrc"] = net_lyrics
            except Exception as e:
                print("⚠️ 获取歌词失败: %s" % e)

        return result

    def playerContent(self, flag, id, vipFlags):
        try:
            if isinstance(id, str) and (id.startswith(self.DB_DIR_PREFIX) or id.startswith(self.DB_MORE_PREFIX)
                                        or id.startswith(self.DB_CAT_PREFIX)):
                return {'parse': 0, 'playUrl': '', 'url': '', 'header': ''}
            if isinstance(id, str) and id.startswith(self.DB_ENTRY_PREFIX):
                item = (self._handle_db_entry_detail(id).get('list') or [{}])[0]
                pu = str(item.get('vod_play_url') or '')
                pu = pu.split('$$$')[0].split('#')[0]
                pu = pu.split('$', 1)[1] if '$' in pu else pu
                if pu:
                    return {'parse': 0, 'playUrl': '', 'url': pu, 'header': self._build_headers(flag, pu), 'vod_pic': item.get('vod_pic', '')}
                return {'parse': 0, 'playUrl': '', 'url': '', 'header': ''}
            if isinstance(id, str) and (id.startswith(self.MAGNET_ENTRY_PREFIX)
                                        or id.startswith(self.MAGNET_MORE_PREFIX)):
                return {'parse': 0, 'playUrl': '', 'url': '', 'header': ''}
            if isinstance(id, str) and (id.startswith(self.LIVE_CAT_PREFIX)
                                        or id.startswith(self.LIVE_CH_PREFIX)
                                        or id.startswith(self.LIVE_MORE_PREFIX)):
                return {'parse': 0, 'playUrl': '', 'url': '', 'header': ''}
            if isinstance(id, str) and self._is_db_or_json_path(id):
                return {'parse': 0, 'playUrl': '', 'url': '', 'header': ''}
        except Exception:
            pass
        if id and id.startswith('ed2k://'):
            return {
                "parse": 0,
                "playUrl": "",
                "url": id,
                "header": {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "*/*"
                }
            }
        
        if id.startswith('pics://'):
            return {"parse": 0, "playUrl": "", "url": id, "header": {}, "vod_player": "画"}
        if '|UAINFO|' in id:
            parts = id.split('|UAINFO|')
            real_url = parts[0]
            ua_info_json = parts[1]
            try:
                ua_info = json.loads(self.b64u_decode(ua_info_json))
                custom_ua = ua_info.get('ua', '')
                custom_referer = ua_info.get('referer', '')
                headers = {
                    "User-Agent": custom_ua if custom_ua else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Accept": "*/*",
                    "Connection": "keep-alive"
                }
                if custom_referer:
                    headers["Referer"] = custom_referer
                if custom_ua:
                    print(f"🎬 [直播播放UA生效] {custom_ua[:50]}...")
                else:
                    print(f"🎬 [直播播放] 使用默认UA")
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": real_url,
                    "header": headers
                }
            except Exception as e:
                print(f"❌ 解析UA信息失败: {e}")
                id = id.split('|UAINFO|')[0]
        
        # 处理本地音乐播放 - 支持播放列表切换
        if id.startswith(self.MP3_PREFIX) or (isinstance(id, str) and '$' in id and self.MP3_PREFIX in id):
            result = self._handle_mp3_play(id)
            # 确保 artwork 字段存在（兼容不同播放器）
            if result and 'artwork' not in result and 'vod_pic' in result:
                result['artwork'] = result['vod_pic']
            return result
        
        if flag == '蜻蜓FM':
            try:
                raw = self.d64(id).split("@@@@")[-1]
                url = raw.split("|||")[0] if "|||" in raw else raw
                url = url.replace(r"\/", "/")
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": url,
                    "header": {
                        "User-Agent": self.headers["User-Agent"],
                        "Referer": "http://www.qingting.fm/",
                        "Accept": "*/*"
                    },
                    "vod_player": "听"
                }
            except:
                return {"parse": 0, "playUrl": "", "url": "", "header": self.headers}
        if flag == '短视频播放':
            return self._handle_short_video_play(id)
        if flag in ['PDF漫画', 'EPUB漫画']:
            return {"parse": 0, "playUrl": "", "url": id, "header": {}, "vod_player": "画"}
        if id.startswith(self.PICS_PREFIX):
            return {"parse": 0, "playUrl": "", "url": id, "header": {}, "vod_player": "画"}
        if id.startswith(self.TEXT_PREFIX):
            encoded = id[len(self.TEXT_PREFIX):]
            file_path = self.b64u_decode(encoded)
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                data = {"title": os.path.basename(file_path), "content": content}
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": self.TEXT_PREFIX + json.dumps(data, ensure_ascii=False),
                    "header": "",
                    "content": content,
                    "vod_player": "书"
                }
            except:
                return {"parse": 0, "playUrl": "", "url": "", "header": ""}
        if id.startswith(self.NOVEL_PREFIX):
            full_id = id[len(self.NOVEL_PREFIX):]
            chapter_index = 0
            encoded_path = full_id
            if '#chapter' in full_id:
                parts = full_id.split('#chapter', 1)
                encoded_path = parts[0]
                try:
                    chapter_index = int(parts[1])
                except:
                    chapter_index = 0
            if encoded_path in self.novel_path_cache:
                file_path = self.novel_path_cache[encoded_path]
            else:
                file_path = self.b64u_decode(encoded_path)
                self.novel_path_cache[encoded_path] = file_path
            try:
                cache_key = f"chapters_{encoded_path}"
                if cache_key in self.novel_chapters_cache:
                    chapters = self.novel_chapters_cache[cache_key]
                else:
                    chapters = NovelParser.parse_txt_novel(file_path)
                    self.novel_chapters_cache[cache_key] = chapters
                if chapters and 0 <= chapter_index < len(chapters):
                    title = chapters[chapter_index]['title']
                    content = chapters[chapter_index]['content']
                else:
                    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                        content = f.read()
                    title = os.path.basename(file_path)
                data = {"title": title, "content": content}
                return {
                    "parse": 0,
                    "playUrl": "",
                    "url": "novel://" + json.dumps(data, ensure_ascii=False),
                    "header": "",
                    "content": content,
                    "vod_player": "书"
                }
            except:
                return {"parse": 0, "playUrl": "", "url": "", "header": ""}
        if id.startswith('chapter') and flag == '小说章节' and self.current_novel['chapters']:
            try:
                idx = int(id.replace('chapter', ''))
                if 0 <= idx < len(self.current_novel['chapters']):
                    c = self.current_novel['chapters'][idx]
                    data = {"title": c['title'], "content": c['content']}
                    return {
                        "parse": 0,
                        "playUrl": "",
                        "url": "novel://" + json.dumps(data, ensure_ascii=False),
                        "header": "",
                        "vod_player": "书"
                    }
            except:
                pass
        url = id
        if '$' in url:
            parts = url.split('$', 1)
            if len(parts) == 2:
                url = parts[1]
        if url.startswith(('http://', 'https://', 'file://')):
            pass
        else:
            try:
                decoded = base64.b64decode(url).decode('utf-8')
                if decoded.startswith(('http://', 'https://', 'file://')):
                    url = decoded
            except:
                pass
        if 'dytt-' in url and '/share/' in url and not url.endswith('.m3u8'):
            real_url = self._extract_real_m3u8_url(url)
            if real_url:
                url = real_url
        headers = self._build_headers(flag, url)
        result = {"parse": 0, "playUrl": "", "url": url, "header": headers}
        if url.startswith('file://'):
            file_path = url[7:]
            if os.path.exists(file_path) and self.is_audio_file(self.get_file_ext(file_path)):
                self._add_audio_info_fast(result, file_path)
        if url.startswith('file://'):
            ext = self.get_file_ext(url[7:])
            if self.is_image_file(ext) or ext.lower() in ['heic', 'heif'] or ComicReader.is_supported(url[7:]):
                result["vod_player"] = "画"
        return result
    
    def _extract_real_m3u8_url(self, page_url):
        if page_url in self.m3u8_cache:
            return self.m3u8_cache[page_url]
        try:
            from urllib.parse import urlparse
            parsed = urlparse(page_url)
            base_url = f"{parsed.scheme}://{parsed.netloc}"
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": base_url + "/"}
            response = self.session.get(page_url, headers=headers, timeout=10)
            if response.status_code != 200:
                return None
            html = response.text
            patterns = [
                r'(https?://[^\s"\']+\.m3u8[^\s"\']*)',
                r'(//[^\s"\']+\.m3u8[^\s"\']*)',
                r'url["\']?\s*[:=]\s*["\']([^"\']+\.m3u8[^"\']*)["\']',
            ]
            for pattern in patterns:
                matches = re.findall(pattern, html, re.IGNORECASE)
                if matches:
                    url = matches[0]
                    if url.startswith('//'):
                        url = 'https:' + url
                    elif url.startswith('/'):
                        url = base_url + url
                    self.m3u8_cache[page_url] = url
                    return url
            return None
        except:
            return None
    
    def _build_headers(self, flag, url):
        from urllib.parse import urlparse
        domain = urlparse(url).netloc
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Accept": "*/*"}
        if flag == 'migu_live':
            headers.update({"User-Agent": "com.android.chrome/3.7.0 (Linux;Android 15)", "Referer": "https://www.miguvideo.com/"})
        elif flag == 'gongdian_live':
            headers.update({"Referer": "https://gongdian.top/"})
        if 't.061899.xyz' in domain:
            headers.update({"User-Agent": "okhttp/3.12.11", "Referer": "http://t.061899.xyz/"})
        elif 'rihou.cc' in domain:
            headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": "https://rihou.cc:555/"})
        elif 'miguvideo.com' in domain:
            headers.update({"User-Agent": "com.android.chrome/3.7.0 (Linux;Android 15)", "Referer": "https://www.miguvideo.com/"})
        elif 'gongdian.top' in domain:
            headers.update({"Referer": "https://gongdian.top/"})
        elif domain:
            headers["Referer"] = f"https://{domain}/"
        return headers
    
    def searchContent(self, key, quick, pg="1"):
        pg = int(pg)
        results = []
        clean_key = re.sub(r'^[📁📂🎬🎵🖼📋📝🗄️🧲📄🖼️🎞️⬅️📚\s]+', '', key.lower())
        for path in self.root_paths:
            if not os.path.exists(path):
                continue
            all_files = []
            self._scan_for_search(path, all_files)
            for f in all_files:
                if clean_key in f['name'].lower():
                    item = self._create_search_item(f)
                    if item:
                        results.append(item)
        results.sort(key=lambda x: (clean_key not in x['vod_name'].lower(), x['vod_name']))
        per_page = 50
        start = (pg - 1) * per_page
        end = min(start + per_page, len(results))
        return {'list': results[start:end], 'page': pg, 'pagecount': (len(results) + per_page - 1) // per_page, 'limit': per_page, 'total': len(results)}
    
    def _scan_for_search(self, path, file_list, depth=0, max_depth=3):
        if depth > max_depth:
            return
        try:
            audio_names = []
            try:
                for name in os.listdir(path):
                    if name.startswith('.'):
                        continue
                    full_path = os.path.join(path, name)
                    if not os.path.isdir(full_path):
                        ext = self.get_file_ext(name)
                        if ext in self.audio_exts:
                            audio_names.append(os.path.splitext(name)[0])
            except:
                pass
            for name in os.listdir(path):
                if name.startswith('.'):
                    continue
                full_path = os.path.join(path, name)
                if os.path.isdir(full_path):
                    self._scan_for_search(full_path, file_list, depth + 1, max_depth)
                else:
                    if self._should_hide_file(name, path, audio_names):
                        continue
                    file_list.append({'name': name, 'path': full_path, 'ext': self.get_file_ext(name)})
        except:
            pass
    
    def _create_search_item(self, f):
        if ComicReader.is_supported(f['name']):
            cover_url = ComicReader.get_cover_url(f['path'])
            return {
                'vod_id': f['path'],
                'vod_name': f"📚 {f['name']}",
                'vod_pic': cover_url or ComicReader._get_default_comic_icon(f['ext']),
                'vod_play_url': f"阅读${f['path']}",
                'vod_remarks': f'{f["ext"].upper()}漫画',
                'style': {'type': 'grid', 'ratio': 0.75},
                'vod_player': '画'
            }
        if self.is_image_file(f['ext']) or f['ext'].lower() in ['heic', 'heif']:
            return {
                'vod_id': self.URL_B64U_PREFIX + self.b64u_encode(self.PICS_PREFIX + "file://" + f['path']),
                'vod_name': f"🖼 {f['name']}",
                'vod_pic': f"file://{f['path']}",
                'vod_play_url': f"查看${self.PICS_PREFIX}file://{f['path']}",
                'vod_remarks': '',
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '画'
            }
        if self.is_audio_file(f['ext']):
            cover_url = self.get_list_cover(f['path'], allow_network=False)
            if self._is_real_cover(cover_url):
                display_pic = cover_url
            else:
                color = self.default_colors[hash(f['name']) % len(self.default_colors)]
                first_char = f['name'][0] if f['name'] else "🎵"
                display_pic = self._generate_colored_icon(color, first_char)
            return {
                'vod_id': self.URL_B64U_PREFIX + self.b64u_encode(self.MP3_PREFIX + f['path']),
                'vod_name': f"{f['name']}",
                'vod_pic': display_pic,
                'vod_play_url': f"播放${self.MP3_PREFIX + f['path']}",
                'vod_remarks': '',
                'style': {'type': 'grid', 'ratio': 1},
                'vod_player': '听'
            }
        if self.is_media_file(f['ext']):
            return {'vod_id': f['path'], 'vod_name': f"🎬 {f['name']}", 'vod_pic': self.file_icons['video'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if self.is_lrc_file(f['ext']):
            return {'vod_id': f['path'], 'vod_name': f"📝 {f['name']}", 'vod_pic': self.file_icons['lyrics'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] == 'json':
            return {'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"📋 {f['name']}", 'vod_pic': self.file_icons['json'], 'vod_remarks': '', 'vod_tag': 'folder', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] == 'php':
            return {'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"🐘 {f['name']}", 'vod_pic': self.file_icons['php'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] == 'py':
            return {'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"🐍 {f['name']}", 'vod_pic': self.file_icons['python'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] == 'zip':
            return {'vod_id': f['path'], 'vod_name': f"🗜️ {f['name']}", 'vod_pic': self.file_icons['zip'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] in ['rar', '7z', 'tar', 'gz', 'bz2', 'xz']:
            icon_key = 'rar' if f['ext'] == 'rar' else 'archive'
            return {'vod_id': f['path'], 'vod_name': f"🗜️ {f['name']}", 'vod_pic': self.file_icons[icon_key], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] in ['m3u', 'm3u8']:
            colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
            color = colors[hash(f['name']) % len(colors)]
            first_char = f['name'][0].upper() if f['name'] else "M"
            icon_svg = self._generate_colored_icon(color, first_char)
            return {'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']), 'vod_name': f['name'], 'vod_pic': icon_svg, 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if self.is_db_file(f['ext']):
            return {'vod_id': self.DB_DIR_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"🗄️ {f['name']}", 'vod_pic': self.file_icons['database'], 'vod_remarks': '', 'vod_tag': 'folder', 'style': {'type': 'grid', 'ratio': 1}}
        if self.is_magnet_file(f['ext']) or f['ext'] in ['xlsx', 'xls']:
            return {'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"🧲 {f['name']}", 'vod_pic': self.file_icons['magnet'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        if f['ext'] == 'txt':
            is_live = any(kw in f['name'].lower() for kw in self.live_keywords)
            is_magnet = self._is_magnet_txt_file(f['path'])
            if is_magnet:
                return {'vod_id': self.MAGNET_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"🧲 {f['name']}", 'vod_pic': self.file_icons['magnet'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
            elif is_live:
                colors = ["#FF6B6B", "#4ECDC4", "#FFD93D", "#6BCB77", "#9D65C9", "#FF8C42", "#A2D729", "#FF6B8B", "#45B7D1", "#96CEB4"]
                color = colors[hash(f['name']) % len(colors)]
                first_char = f['name'][0].upper() if f['name'] else "T"
                icon_svg = self._generate_colored_icon(color, first_char)
                return {'vod_id': self.LIST_PREFIX + self.b64u_encode(f['path']), 'vod_name': f['name'], 'vod_pic': icon_svg, 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
            else:
                encoded = self.b64u_encode(f['path'])
                return {'vod_id': f"{self.NOVEL_PREFIX}{encoded}", 'vod_name': f"📖 {f['name']}", 'vod_pic': self.file_icons['novel'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}, 'vod_player': '书'}
        if f['ext'] in ['xml', 'html', 'htm', 'css', 'js', 'sh', 'bash']:
            return {'vod_id': self.TEXT_PREFIX + self.b64u_encode(f['path']), 'vod_name': f"📄 {f['name']}", 'vod_pic': self.file_icons['text'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
        return {'vod_id': f['path'], 'vod_name': f"📁 {f['name']}", 'vod_pic': self.file_icons['file'], 'vod_remarks': '', 'style': {'type': 'grid', 'ratio': 1}}
    
    def clear_audio_cache(self):
        self.audio_list_cache.clear()
        self.audio_list_cache_time.clear()
        self.audio_cover_cache.clear()
        keys_to_delete = [k for k in self.lrc_cache if k.startswith('fast_lrc_')]
        for key in keys_to_delete:
            del self.lrc_cache[key]
    
    def clear_network_cache(self):
        self.network_lyrics_cache.clear()
        self.network_cover_cache.clear()
        self.song_info_cache.clear()
    
    def shutdown(self):
        self.preload_executor.shutdown(wait=False)
        ComicReader.shutdown_render_executor()
    
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if pg else 1
        self._current_page = pg
        if tid in ['web_action', 'web_tool', 'web_bookmarks']:
            return self.web_action_browser.get_category_content(tid, pg)
        if tid == "game_hall":
            return self.game_hall.get_category_content(tid, pg, extend)
        if tid == "online_radio":
            cat_id = extend.get("category", "442") if extend and isinstance(extend, dict) else "442"
            return self._online_radio_content(cat_id, pg)
        if tid == "short_video":
            return self._short_video_category_content(pg)
        if tid == "gallery":
            return self._gallery_category_content(pg)
        if tid.startswith("short_video_"):
            return self._short_video_detail(tid[len("short_video_"):])
        if tid == self.live_category_id:
            return self._live_category_content(pg)
        if tid == 'recent':
            return self._recent_content(pg)
        try:
            if isinstance(tid, str) and tid.startswith(self.DB_CAT_PREFIX):
                return self._db_cat_content(tid, pg)
            if isinstance(tid, str) and tid.startswith(self.MAGNET_PREFIX):
                return self._magnet_dir_content(tid, pg)
            if isinstance(tid, str) and tid.startswith(self.LIVE_CAT_PREFIX):
                return self._live_cat_content(tid, pg)
            if isinstance(tid, str) and tid.startswith(self.DB_DIR_PREFIX):
                return self._db_dir_content(tid, pg)
            if isinstance(tid, str) and tid.startswith(self.LIST_PREFIX):
                db_list_path = self.b64u_decode(tid[len(self.LIST_PREFIX):])
                if self._is_db_or_json_path(db_list_path):
                    return self._db_dir_content(self.DB_DIR_PREFIX + self.b64u_encode(db_list_path), pg)
                try:
                    live_ext = self.get_file_ext(db_list_path).lower()
                except Exception:
                    live_ext = ''
                if live_ext in ('m3u', 'm3u8', 'txt'):
                    live_entries, _live_err = self._live_entries(db_list_path)
                    if live_entries:
                        return self._live_dir_content(tid, pg)
                    # 不是频道列表（切片播放单、普通文本等）：按原来那条路给播放列表
                    return self._handle_list_detail(db_list_path, tid)
            if self._is_db_or_json_path(tid):
                return self._db_dir_content(self.DB_DIR_PREFIX + self.b64u_encode(tid), pg)
        except Exception as db_err:
            try:
                self.log('⚠️ db/json 目录分支异常，已跳过并按普通目录处理: %s' % db_err)
            except Exception:
                pass
        current_path = None
        if tid.startswith("root_"):
            try:
                idx = int(tid[5:])
                if idx < len(self.root_paths):
                    current_path = self.root_paths[idx]
            except:
                pass
        elif tid.startswith(self.FOLDER_PREFIX):
            current_path = self.b64u_decode(tid[len(self.FOLDER_PREFIX):])
        elif not tid.startswith(('online_', 'short_video', 'gallery', self.live_category_id, 'recent', 'web_action', 'web_tool', 'web_bookmarks', 'game_hall')):
            current_path = tid if os.path.exists(tid) else None
        filter_value = None
        if extend and isinstance(extend, dict):
            select_action = extend.get("select_mode", "")
            if select_action:
                print(f"选择模式操作: {select_action}")
                if select_action == "on":
                    if current_path and os.path.isdir(current_path):
                        self.delete_mode_enabled = False
                        self.delete_mode_dir = None
                        self._enable_select_mode(current_path)
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
                    else:
                        return {
                            'list': [{
                                'vod_id': 'select_mode_error',
                                'vod_name': '❌ 无法在当前目录开启选择模式',
                                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                'vod_remarks': f'当前路径无效: {current_path}',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': pg,
                            'pagecount': 1
                        }
                elif select_action == "off":
                    self._disable_select_mode()
                    if current_path and os.path.isdir(current_path):
                        return self._get_category_content_normal(tid, pg, filter, extend, current_path, filter_value)
                    else:
                        return {
                            'list': [{
                                'vod_id': 'select_mode_closed',
                                'vod_name': '🟢 选择模式已关闭',
                                'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                                'vod_remarks': '现在点击文件正常打开',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': pg,
                            'pagecount': 1
                        }
                elif select_action == "clear":
                    self._clear_selected()
                    if current_path and os.path.isdir(current_path):
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
                elif select_action == "clear_current":
                    if current_path and os.path.isdir(current_path):
                        filtered_files = self._scan_directory_simple(current_path)
                        if filter_value:
                            filtered_files = self._apply_filter_to_files(filtered_files, filter_value)
                        self._clear_current_with_filtered(filtered_files)
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
                elif select_action == "select_all":
                    if current_path and os.path.isdir(current_path):
                        files = self._scan_directory_simple(current_path)
                        for f in files:
                            if f['path'] not in self.selected_items:
                                self.selected_items.append(f['path'])
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
                elif select_action == "copy":
                    if current_path and os.path.isdir(current_path):
                        success, msg = self._copy_selected(current_path)
                        if success:
                            return self._get_select_result(msg)
                        else:
                            return self._get_select_error(msg)
                elif select_action == "move":
                    if current_path and os.path.isdir(current_path):
                        success, msg = self._move_selected(current_path)
                        if success:
                            return self._get_select_result(msg)
                        else:
                            return self._get_select_error(msg)
                elif select_action == "paste":
                    if current_path and os.path.isdir(current_path):
                        success, msg = self._paste_files(current_path)
                        if success:
                            self._clear_selected()
                            return self._get_select_result(msg)
                        else:
                            return self._get_select_error(msg)
                elif select_action == "rename":
                    if current_path and os.path.isdir(current_path):
                        files = self._scan_directory_simple(current_path)
                        if 0 <= self.current_select_index < len(files):
                            file_path = files[self.current_select_index]['path']
                            is_dir = os.path.isdir(file_path)
                            self.pending_rename_path = file_path
                            self.pending_rename_is_dir = is_dir
                            old_name = os.path.basename(file_path)
                            if is_dir:
                                old_base = old_name
                                tip_text = f"原文件夹: {old_name}\n请输入新文件夹名"
                                msg_text = "请输入新文件夹名"
                                title_text = "重命名文件夹"
                            else:
                                old_base = os.path.splitext(old_name)[0]
                                old_ext = os.path.splitext(old_name)[1]
                                tip_text = f"原文件: {old_name}\n请输入新文件名（扩展名 {old_ext} 会自动保留）"
                                msg_text = f"请输入新文件名（扩展名 {old_ext} 会自动保留）"
                                title_text = "重命名文件"
                            action_config = {
                                "actionId": "单项输入",
                                "id": "text",
                                "type": "input",
                                "title": title_text,
                                "tip": tip_text,
                                "value": old_base,
                                "msg": msg_text
                            }
                            return {
                                "page": 1,
                                "pagecount": 1,
                                "limit": 1,
                                "total": 1,
                                "list": [{
                                    "vod_id": json.dumps(action_config, ensure_ascii=False),
                                    "vod_name": f"✏️ 重命名: {old_name}",
                                    "vod_pic": self._generate_colored_icon("#4CAF50", "✏️"),
                                    "vod_remarks": "点击后弹出输入框",
                                    "vod_tag": "action",
                                    "style": {"type": "list"}
                                }]
                            }
                        else:
                            return self._get_select_error("没有选中的文件")
                    else:
                        return self._get_select_error("路径无效")
                elif select_action == "up":
                    if current_path and os.path.isdir(current_path):
                        self._move_up()
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
                elif select_action == "down":
                    if current_path and os.path.isdir(current_path):
                        filtered_files = self._scan_directory_simple(current_path)
                        if filter_value:
                            filtered_files = self._apply_filter_to_files(filtered_files, filter_value)
                        self._move_down(len(filtered_files))
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
                elif select_action == "select_current":
                    if current_path and os.path.isdir(current_path):
                        filtered_files = self._scan_directory_simple(current_path)
                        if filter_value:
                            filtered_files = self._apply_filter_to_files(filtered_files, filter_value)
                        self._select_current_with_filtered(filtered_files)
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
            manage_action = extend.get("manage_mode", "")
            if manage_action:
                if manage_action == "delete_on":
                    if current_path and os.path.isdir(current_path):
                        self.select_mode_enabled = False
                        self.select_mode_dir = None
                        self.selected_items = []
                        self._enable_delete_mode(current_path)
                        filter_value = self._extract_filter_value(extend)
                        return self._get_category_content_with_delete_mode(tid, pg, filter, extend, current_path, filter_value)
                    else:
                        return {
                            'list': [{
                                'vod_id': 'delete_mode_error',
                                'vod_name': '❌ 无法在当前目录开启删除模式',
                                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                'vod_remarks': f'当前路径: {current_path}',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': pg,
                            'pagecount': 1
                        }
                elif manage_action == "delete_off":
                    self._disable_delete_mode()
                    if current_path and os.path.isdir(current_path):
                        return self._get_category_content_normal(tid, pg, filter, extend, current_path, filter_value)
                    else:
                        return {
                            'list': [{
                                'vod_id': 'delete_mode_closed',
                                'vod_name': '🟢 删除模式已关闭',
                                'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                                'vod_remarks': '现在点击文件正常打开，不会删除',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': pg,
                            'pagecount': 1
                        }
                elif manage_action == "empty":
                    return self._empty_trash()
                elif manage_action == "clear_comic_cache":
                    return self._clear_comic_cache_content()
                elif manage_action == "clear_cover_cache":
                    return self._clear_cover_cache_content()
                elif manage_action == "clear_lyrics_cache":
                    return self._clear_lyrics_cache_content()
                elif manage_action == "clear_radio_cover_cache":
                    return self._clear_radio_cover_cache_content()
            filter_value = self._extract_filter_value(extend)
        if not current_path or not os.path.isdir(current_path):
            return {'list': [], 'page': pg, 'pagecount': 1}
        if self.select_mode_enabled and self.select_mode_dir == current_path:
            return self._get_category_content_with_select_mode(tid, pg, filter, extend, current_path, filter_value)
        elif self.delete_mode_enabled and self.delete_mode_dir == current_path:
            return self._get_category_content_with_delete_mode(tid, pg, filter, extend, current_path, filter_value)
        else:
            return self._get_category_content_normal(tid, pg, filter, extend, current_path, filter_value)
    
    # ==================== action 接口 ====================
    
    def _probe_net(self, url, timeout=8):
        """同一个地址分别用 requests 和标准库试一次，用来判断是不是缺证书/requests 残缺"""
        out = []
        try:
            r = self.session.get(url, headers={'User-Agent': NET_UA_PC, 'Accept-Encoding': 'identity'}, timeout=timeout)
            out.append('requests %s/%d字节' % (getattr(r, 'status_code', '?'), len(getattr(r, 'content', b'') or b'')))
        except Exception as e:
            out.append('requests 失败:%s' % str(e)[:70])
        data = NetMusicProvider._urllib_fetch(url, {'Accept-Encoding': 'identity'}, timeout)
        out.append('urllib %d字节' % len(data or b''))
        return ' / '.join(out)

    def _cover_cache_audit(self):
        """体检封面缓存目录：每个文件多大、真实格式是什么、能不能当封面用"""
        items = []

        def add(name, remark=''):
            items.append({
                'vod_id': 'cover_audit_%d' % len(items),
                'vod_name': name,
                'vod_pic': self._generate_colored_icon('#009688', '医'),
                'vod_remarks': remark,
                'style': {'type': 'list'},
                'vod_player': '书'
            })

        try:
            names = [f for f in os.listdir(COVER_CACHE_DIR)
                     if f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif'))]
        except Exception as e:
            add('读不到封面缓存目录: %s\n%s' % (e, COVER_CACHE_DIR))
            return {'list': items, 'page': 1, 'pagecount': 1}
        total = len(names)
        bad = zero = 0
        total_size = 0
        kinds = {}
        samples = []
        for nm in names[:300]:
            p = os.path.join(COVER_CACHE_DIR, nm)
            try:
                size = os.path.getsize(p)
                total_size += size
                if size == 0:
                    zero += 1
                with open(p, 'rb') as f:
                    head = f.read(16)
                if head.startswith(b'\xff\xd8\xff'):
                    kind = 'JPEG'
                elif head.startswith(b'\x89PNG'):
                    kind = 'PNG'
                elif head[:4] == b'RIFF' and head[8:12] == b'WEBP':
                    kind = 'WebP'
                elif head.startswith(b'GIF8'):
                    kind = 'GIF'
                elif head.startswith(b'BM'):
                    kind = 'BMP'
                else:
                    kind = '未知(%s)' % head[:4].hex()
                kinds[kind] = kinds.get(kind, 0) + 1
                ok = self._valid_cover_file(p)
                if not ok:
                    bad += 1
                if len(samples) < 10:
                    samples.append('%s… | %d 字节 | %s | %s' % (
                        nm[:10], size, kind, '可用' if ok else '判为坏图'))
            except Exception:
                pass
        add('目录: %s' % COVER_CACHE_DIR)
        add('共 %d 个封面文件，合计 %.1f MB' % (total, total_size / 1024.0 / 1024.0))
        add('按真实格式: ' + ('、'.join('%s %d 个' % (k, v) for k, v in sorted(kinds.items(), key=lambda x: -x[1])) or '无'))
        add('可用 %d 个 / 判为坏图 %d 个 / 0 字节 %d 个' % (total - bad, bad, zero))
        if total - bad == 0 and total > 0:
            add('结论: 全是坏图 → 写入环节有问题，点封面诊断看失败原因')
        elif total - bad == total and total > 0 and all(k.startswith(('JPEG', 'PNG', 'WebP')) for k in kinds):
            add('结论: 文件本身都是正常图片 → 图片加载的问题在宿主侧，不在缓存')
        for line in samples:
            add(line)
        return {'list': items, 'page': 1, 'pagecount': 1}

    def _cover_diag_list(self):
        """把播放时取封面失败的记录列出来（/storage/emulated/0/tmp/cover_diag.txt 尾部）"""
        lines = []
        try:
            with open('/storage/emulated/0/tmp/cover_diag.txt', 'r', encoding='utf-8', errors='ignore') as f:
                lines = [x.rstrip('\n') for x in f.readlines() if x.strip()][-40:]
        except Exception as e:
            lines = []
            self.log('⚠️ 读取封面诊断失败: %s' % e)
        if not lines:
            lines = ['还没有失败记录：说明播放过的歌都拿到封面了（或者还没播放过）']
        items = []
        for i, line in enumerate(reversed(lines)):
            parts = line.split('\t')
            if len(parts) >= 3:
                name, reason = parts[1], parts[2]
                show = '%s\n原因: %s' % (name, reason)
            else:
                show = line
            items.append({
                'vod_id': 'cover_diag_%d' % i,
                'vod_name': show,
                'vod_pic': self._generate_colored_icon('#FF9800', '!'),
                'vod_remarks': '',
                'style': {'type': 'list'},
                'vod_player': '书'
            })
        return {'list': items, 'page': 1, 'pagecount': 1}

    def _cover_selftest(self):
        """封面自检：把「能不能联网 -> 各来源能不能搜到 -> 能不能下到图」逐层打出来"""
        lines = []
        try:
            lines.append('① 运行环境\nrequests %s / Python %s' % (
                getattr(requests, '__version__', '?'), sys.version.split()[0]))
        except Exception as e:
            lines.append('① 运行环境\n读取失败: %s' % e)
        try:
            import certifi
            lines.append('证书包 certifi: 有 (%s)' % ('存在' if os.path.exists(certifi.where()) else '路径不存在'))
        except Exception as e:
            lines.append('证书包 certifi: 缺失（Android 上常见，HTTPS 会失败）%s' % str(e)[:40])
        try:
            os.makedirs(COVER_CACHE_DIR, exist_ok=True)
            probe = os.path.join(COVER_CACHE_DIR, '.w')
            with open(probe, 'wb') as f:
                f.write(b'1')
            os.remove(probe)
            lines.append('封面目录可写: 是\n%s' % COVER_CACHE_DIR)
        except Exception as e:
            lines.append('封面目录可写: 否\n%s\n%s' % (COVER_CACHE_DIR, str(e)[:60]))
        lines.append('② 直连测试\n酷我: %s' % self._probe_net('https://search.kuwo.cn/r.s?client=kt&all=test&pn=0&rn=1&ft=music&rformat=json'))
        lines.append('网易云: %s' % self._probe_net('https://music.163.com/api/search/get/web?s=test&type=1&limit=1'))
        lines.append('QQ图: %s' % self._probe_net('https://y.gtimg.cn/music/photo_new/T002R300x300M000003j3NMw1ZBpsv.jpg'))
        lines.append('③ 各来源搜「晴天 周杰伦」')
        probes = [
            ('酷我', lambda: NetMusicProvider.kw_search('晴天 周杰伦', self.session)),
            ('酷狗', lambda: NetMusicProvider.kg_search('晴天 周杰伦', self.session)),
            ('QQ', lambda: NetMusicProvider.tx_search('晴天 周杰伦', self.session)),
            ('网易云', lambda: [NetMusicProvider.match_wy('晴天', '周杰伦', self.session)]),
            ('QQ备选', lambda: NetMusicProvider.tx_soso_albummids('晴天 周杰伦', self.session)),
            ('网易备选', lambda: NetMusicProvider.wy_search_pics('晴天', '周杰伦', self.session)),
        ]
        for label, fn in probes:
            try:
                v = fn()
                n = len([x for x in (v or []) if x])
                lines.append('%s: %d 条' % (label, n))
            except Exception as e:
                lines.append('%s: 异常 %s' % (label, str(e)[:50]))
        try:
            cands = NetMusicProvider.fetch_cover_candidates('晴天', '周杰伦', self.session, None)
            lines.append('候选合计: %d 个' % len(cands))
        except Exception as e:
            cands = []
            lines.append('候选合计: 异常 %s' % str(e)[:50])
        lines.append('④ 下载测试')
        got = 0
        for cand in cands[:3]:
            url = cand.get('url') or ''
            data = NetMusicProvider._http_get_bytes(url, {'User-Agent': NET_UA_PC,
                                                         'Referer': cand.get('referer') or NET_KW_REF,
                                                         'Accept-Encoding': 'identity'}, 10, 0, self.session)
            ok = bool(data) and NetMusicProvider._is_image_bytes(data)
            got += 1 if ok else 0
            lines.append('%s %s %d字节' % ('✅' if ok else '❌', url[:38], len(data or b'')))
        lines.append('可下载: %d/%d' % (got, min(3, len(cands))))
        lines.append('⑤ 你库里的第一首歌')
        first = ''
        for d in getattr(self, 'priority_audio_dirs', []) or []:
            try:
                for name in sorted(os.listdir(d)):
                    if self.get_file_ext(name) in self.audio_exts:
                        first = os.path.join(d, name)
                        break
            except Exception:
                continue
            if first:
                break
        if not first:
            lines.append('没在常用音乐目录里找到音频文件')
        else:
            a, sg = self.extract_song_info(os.path.basename(first))
            lines.append('文件: %s\n解析: 歌手=%s 歌名=%s' % (os.path.basename(first)[:40], a or '空', sg or '空'))
            before = self._cover_last_reason if hasattr(self, '_cover_last_reason') else ''
            res = self.get_list_cover(first)
            lines.append('结果: %s\n原因: %s' % ('已拿到' if str(res).startswith('file://') else '仍无封面',
                                              getattr(self, '_cover_last_reason', before) or '无'))
        try:
            os.makedirs('/storage/emulated/0/tmp', exist_ok=True)
            with open('/storage/emulated/0/tmp/cover_diag.txt', 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))
            lines.append('以上内容也存到了 /storage/emulated/0/tmp/cover_diag.txt')
        except Exception:
            pass
        items = []
        for i, line in enumerate(lines):
            items.append({
                'vod_id': 'cover_diag_%d' % i,
                'vod_name': line,
                'vod_pic': self._generate_colored_icon('#2196F3', str(i + 1)),
                'vod_remarks': '',
                'style': {'type': 'list'},
                'vod_player': '书'
            })
        return {'list': items, 'page': 1, 'pagecount': 1}

    def action(self, action_str):
        try:
            if isinstance(action_str, str):
                try:
                    obj = json.loads(action_str)
                except:
                    if action_str.startswith(('http://', 'https://')):
                        return self.web_action_browser._open_url_action(action_str)
                    obj = {"action": action_str}
            else:
                obj = action_str
            act = obj.get('action', '') or obj.get('actionId', '')
            
            # ========== 封面自检 ==========
            if act == '封面自检':
                return self._cover_selftest()

            if act == '封面诊断':
                return self._cover_diag_list()

            if act == '封面缓存体检':
                return self._cover_cache_audit()

            # ========== 磁力链接设置 ==========
            if act == '磁力链接设置':
                input_text = obj.get('url', '') or obj.get('value', '')
                if isinstance(input_text, dict):
                    input_text = input_text.get('text', '')
                if input_text and input_text.strip():
                    try:
                        new_count = int(input_text.strip())
                        if 10 <= new_count <= 5000:
                            global MAX_MAGNET_ITEMS
                            MAX_MAGNET_ITEMS = new_count
                            MagnetConfigManager.set_max_items(new_count)
                            self.dir_cache.clear()
                            self.dir_cache_time.clear()
                            return {
                                'list': [{
                                    'vod_id': 'action_result',
                                    'vod_name': f'✅ 磁力链接数量已设置为: {new_count} 条',
                                    'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                                    'vod_remarks': f'每次最多读取 {new_count} 条磁力链接\n已保存到配置文件，重启后仍然有效',
                                    'style': {'type': 'list'},
                                    'vod_player': '书'
                                }],
                                'page': 1,
                                'pagecount': 1
                            }
                        else:
                            return {
                                'list': [{
                                    'vod_id': 'action_result',
                                    'vod_name': '❌ 数量范围: 10 ~ 5000',
                                    'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                    'vod_remarks': '请输入 10-5000 之间的数字',
                                    'style': {'type': 'list'},
                                    'vod_player': '书'
                                }],
                                'page': 1,
                                'pagecount': 1
                            }
                    except ValueError:
                        return {
                            'list': [{
                                'vod_id': 'action_result',
                                'vod_name': '❌ 请输入有效的数字',
                                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                'vod_remarks': f'当前值: {MagnetConfigManager.get_max_items()}',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': 1,
                            'pagecount': 1
                        }
                else:
                    return {
                        'actionId': '单项输入',
                        'id': 'text',
                        'type': 'input',
                        'title': '🧲 磁力链接设置',
                        'tip': f'当前每次读取 {MagnetConfigManager.get_max_items()} 条\n请输入新数量 (10-5000)',
                        'value': str(MagnetConfigManager.get_max_items()),
                        'msg': '请输入磁力链接最大读取数量'
                    }
            
            # ========== 磁力读取模式切换 ==========
            if act == '磁力读取模式':
                current_mode = MagnetConfigManager.get_read_mode()
                if current_mode == MAGNET_READ_MODE_ORDER:
                    MagnetConfigManager.set_read_mode(MAGNET_READ_MODE_RANDOM)
                    new_mode_display = "🎲 随机"
                    mode_desc = "每次打开磁力文件时，从所有链接中随机抽取指定数量的链接"
                else:
                    MagnetConfigManager.set_read_mode(MAGNET_READ_MODE_ORDER)
                    new_mode_display = "📋 顺序"
                    mode_desc = "每次打开磁力文件时，从开头顺序读取指定数量的链接"
                
                global MAGNET_READ_MODE
                MAGNET_READ_MODE = MagnetConfigManager.get_read_mode()
                
                self.dir_cache.clear()
                self.dir_cache_time.clear()
                self.audio_list_cache.clear()
                self.audio_list_cache_time.clear()
                
                return {
                    'list': [{
                        'vod_id': 'action_result',
                        'vod_name': f'✅ 磁力读取模式已切换为: {new_mode_display}',
                        'vod_pic': self._generate_colored_icon("#4CAF50", "🔄"),
                        'vod_remarks': f'{mode_desc}\n当前数量: {MagnetConfigManager.get_max_items()} 条\n已保存到配置文件，重启后仍然有效',
                        'style': {'type': 'list'},
                        'vod_player': '书'
                    }],
                    'page': 1,
                    'pagecount': 1
                }
            
            # ========== 其他动作 ==========
            if act == '单项输入':
                if self.pending_rename_path:
                    new_name = obj.get('url', '') or obj.get('value', '')
                    if isinstance(new_name, dict):
                        new_name = new_name.get('text', '')
                    elif isinstance(new_name, str):
                        new_name = new_name.strip()
                    if new_name:
                        old_path = self.pending_rename_path
                        old_name = os.path.basename(old_path)
                        is_dir = self.pending_rename_is_dir
                        if is_dir:
                            new_full_name = new_name
                        else:
                            old_ext = os.path.splitext(old_name)[1]
                            new_full_name = new_name + old_ext
                        new_path = os.path.join(os.path.dirname(old_path), new_full_name)
                        if os.path.exists(new_path):
                            self.pending_rename_path = None
                            self.pending_rename_is_dir = False
                            return {
                                "action": {
                                    "actionId": "toast",
                                    "msg": f"❌ 目标已存在: {new_full_name}"
                                }
                            }
                        try:
                            os.rename(old_path, new_path)
                            old_dir = os.path.dirname(old_path)
                            self.dir_cache.pop(f"dir_{old_dir}", None)
                            self.dir_cache_time.pop(f"dir_{old_dir}", None)
                            if is_dir:
                                self.dir_cache.pop(f"dir_{old_path}", None)
                                self.dir_cache_time.pop(f"dir_{old_path}", None)
                                self.audio_list_cache.pop(old_path, None)
                                self.audio_list_cache_time.pop(old_path, None)
                            if old_path in self.selected_items:
                                self.selected_items.remove(old_path)
                                self.selected_items.append(new_path)
                            if self.select_mode_dir == old_path:
                                self.select_mode_dir = new_path
                            self.pending_rename_path = None
                            self.pending_rename_is_dir = False
                            type_text = "文件夹" if is_dir else "文件"
                            return {
                                "action": {
                                    "actionId": "重命名成功",
                                    "msg": f"✅ 重命名{type_text}成功: {old_name} → {new_full_name}"
                                }
                            }
                        except Exception as e:
                            self.pending_rename_path = None
                            self.pending_rename_is_dir = False
                            return {
                                "action": {
                                    "actionId": "toast",
                                    "msg": f"❌ 重命名失败: {str(e)}"
                                }
                            }
                    else:
                        self.pending_rename_path = None
                        self.pending_rename_is_dir = False
                        return {
                            "action": {
                                "actionId": "toast",
                                "msg": "❌ 名称不能为空"
                            }
                        }
                else:
                    url = obj.get('url', '') or obj.get('value', '')
                    if isinstance(url, dict):
                        url = url.get('text', '')
                    if url and url.strip():
                        if not url.startswith(('http://', 'https://')):
                            url = 'https://' + url
                        return self.web_action_browser._open_url_action(url, '打开的网页')
                    else:
                        tip = obj.get('tip', '请输入网址')
                        title = obj.get('title', '🌐 访问网址')
                        return {
                            'actionId': '单项输入',
                            'id': 'text',
                            'type': 'input',
                            'title': title,
                            'tip': tip,
                            'value': '',
                            'msg': '请输入'
                        }
            
            if act == 'OPEN_URL':
                url = obj.get('url', '')
                if url:
                    return self.web_action_browser._open_url_action(url, obj.get('title', ''))
            
            if act == '访问网址':
                url = obj.get('url', '') or obj.get('value', '')
                if isinstance(url, dict):
                    url = url.get('text', '')
                if url and url.strip():
                    if not url.startswith(('http://', 'https://')):
                        url = 'https://' + url
                    return self.web_action_browser._open_url_action(url, '访问的网页')
                else:
                    return {
                        'actionId': '单项输入',
                        'id': 'text',
                        'type': 'input',
                        'title': '🌐 访问网址',
                        'tip': '输入网址，如 baidu.com',
                        'value': '',
                        'msg': '请输入网址'
                    }
            
            if act == '添加书签':
                input_text = obj.get('url', '') or obj.get('value', '')
                if isinstance(input_text, dict):
                    input_text = input_text.get('text', '')
                if input_text and input_text.strip():
                    parts = input_text.split('@')
                    if len(parts) >= 2:
                        title = parts[0].strip()
                        url = parts[1].strip()
                        cover = parts[2].strip() if len(parts) >= 3 else ''
                        for bm in self.web_action_browser.bookmarks:
                            if bm['url'] == url:
                                return {
                                    'list': [{
                                        'vod_id': 'action_result',
                                        'vod_name': f'❌ 书签已存在\n\n📌 {bm["title"]}\n🔗 {bm["url"]}',
                                        'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                        'vod_remarks': '添加失败',
                                        'style': {'type': 'list'},
                                        'vod_player': '书'
                                    }],
                                    'page': 1,
                                    'pagecount': 1
                                }
                        self.web_action_browser.bookmarks.append({
                            'id': hashlib.md5(url.encode()).hexdigest()[:8],
                            'url': url,
                            'title': title,
                            'cover': cover,
                            'add_time': time.time()
                        })
                        self.web_action_browser._save_bookmarks()
                        return {
                            'list': [{
                                'vod_id': 'action_result',
                                'vod_name': f'✅ 添加成功！\n\n📌 {title}\n🔗 {url[:50]}...',
                                'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                                'vod_remarks': '添加成功',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': 1,
                            'pagecount': 1
                        }
                    else:
                        return {
                            'list': [{
                                'vod_id': 'action_result',
                                'vod_name': '❌ 格式错误\n\n请使用: 名称@网址\n或 名称@网址@封面图',
                                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                'vod_remarks': '添加失败',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': 1,
                            'pagecount': 1
                        }
                else:
                    return {
                        'actionId': '单项输入',
                        'id': 'text',
                        'type': 'input',
                        'title': '📌 添加书签',
                        'tip': '格式: 名称@网址\n或 名称@网址@封面图',
                        'value': '',
                        'msg': '请输入书签信息'
                    }
            
            if act == '删除书签':
                input_text = obj.get('url', '') or obj.get('value', '')
                if isinstance(input_text, dict):
                    input_text = input_text.get('text', '')
                if input_text and input_text.strip():
                    for bm in self.web_action_browser.bookmarks[:]:
                        if bm['title'] == input_text or bm['url'] == input_text or input_text in bm['url']:
                            title = bm['title']
                            url = bm['url']
                            self.web_action_browser.bookmarks.remove(bm)
                            self.web_action_browser._save_bookmarks()
                            return {
                                'list': [{
                                    'vod_id': 'action_result',
                                    'vod_name': f'✅ 删除成功！\n\n📌 {title}\n🔗 {url[:50]}...',
                                    'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                                    'vod_remarks': '删除成功',
                                    'style': {'type': 'list'},
                                    'vod_player': '书'
                                }],
                                'page': 1,
                                'pagecount': 1
                            }
                    return {
                        'list': [{
                            'vod_id': 'action_result',
                            'vod_name': '❌ 未找到书签\n\n请输入正确的书签名或网址',
                            'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                            'vod_remarks': '删除失败',
                            'style': {'type': 'list'},
                            'vod_player': '书'
                        }],
                        'page': 1,
                        'pagecount': 1
                    }
                else:
                    return {
                        'actionId': '单项输入',
                        'id': 'text',
                        'type': 'input',
                        'title': '🗑️ 删除书签',
                        'tip': '输入书签名或网址',
                        'value': '',
                        'msg': '请输入书签名'
                    }
            
            if act == '修改书签名':
                input_text = obj.get('url', '') or obj.get('value', '')
                if isinstance(input_text, dict):
                    input_text = input_text.get('text', '')
                if input_text and input_text.strip():
                    parts = input_text.split('|')
                    if len(parts) >= 2:
                        old = parts[0].strip()
                        new = parts[1].strip()
                        new_cover = parts[2].strip() if len(parts) >= 3 else ""
                        for bm in self.web_action_browser.bookmarks:
                            if bm['title'] == old or bm['url'] == old:
                                old_title = bm['title']
                                old_url = bm['url']
                                bm['title'] = new
                                if new_cover:
                                    bm['cover'] = new_cover
                                self.web_action_browser._save_bookmarks()
                                return {
                                    'list': [{
                                        'vod_id': 'action_result',
                                        'vod_name': f'✅ 修改成功！\n\n📌 {old_title} → {new}\n🔗 {old_url[:50]}...',
                                        'vod_pic': self._generate_colored_icon("#4CAF50", "✓"),
                                        'vod_remarks': '修改成功',
                                        'style': {'type': 'list'},
                                        'vod_player': '书'
                                    }],
                                    'page': 1,
                                    'pagecount': 1
                                }
                        return {
                            'list': [{
                                'vod_id': 'action_result',
                                'vod_name': '❌ 未找到书签\n\n请输入正确的原书签名或网址',
                                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                'vod_remarks': '修改失败',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': 1,
                            'pagecount': 1
                        }
                    else:
                        return {
                            'list': [{
                                'vod_id': 'action_result',
                                'vod_name': '❌ 格式错误\n\n请使用: 原书签|新名称\n或 原书签|新名称|新封面图',
                                'vod_pic': self._generate_colored_icon("#F44336", "✗"),
                                'vod_remarks': '修改失败',
                                'style': {'type': 'list'},
                                'vod_player': '书'
                            }],
                            'page': 1,
                            'pagecount': 1
                        }
                else:
                    return {
                        'actionId': '单项输入',
                        'id': 'text',
                        'type': 'input',
                        'title': '✏️ 修改书签名',
                        'tip': '格式: 原书签|新名称\n或 原书签|新名称|新封面图',
                        'value': '',
                        'msg': '请输入修改信息'
                    }
            
            return None
        except Exception as e:
            print(f"❌ action 错误: {e}")
            import traceback
            traceback.print_exc()
        return None
    
    def destroy(self):
        self.shutdown()