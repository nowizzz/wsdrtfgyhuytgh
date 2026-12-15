#!/usr/bin/env python3
"""
Velo — Ultra-Light Media Resolver, Smart Subtitle Sync & Direct VLC Muxer
"""

import asyncio
import os
import re
import io
import json
import base64
import shutil
import zipfile
import subprocess
from pathlib import Path
from typing import List, Dict, Optional, Tuple

import aiohttp
from aiohttp import web


def resource_path(relative_name: str) -> Path:
    return Path(__file__).parent / relative_name


# ==========================================
# 1. Configuration
# ==========================================
class Config:
    HOST = "0.0.0.0"
    PORT = int(os.environ.get("PORT", 8765))
    CONFIG_FILE = Path("/tmp/.velo_config.json")
    SUBS_DIR = Path(__file__).parent / "subs_cache"

    TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "469319d40d7d68c0ffb1bba6b6d11e1f")
    TORBOX_API_KEY = os.environ.get("TORBOX_API_KEY", "9028206e-2394-4bdd-b198-a6422e0739b9")
    SUBDL_API_KEY = os.environ.get("SUBDL_API_KEY", "subdl_JEyS54oZ8FhcRX6mhr1Az09lXUoz-ju4tt8UzNstMCI")
    SUBSOURCE_API_KEY = os.environ.get("SUBSOURCE_API_KEY", "sk_3f9fe25d05a2ac93b43e07fc6905241de02ca245b40d6d22a0c2f42563d39c6a")

    AIOSTREAMS_MANIFEST_URL = os.environ.get(
        "AIOSTREAMS_MANIFEST_URL",
        "https://aiostreams.fortheweak.cloud/stremio/ed6de9cb-092e-4995-8c4a-21908fa81dfd/eyJpIjoiMmpaRFpkUjBXa2FSeTdxRU9TSnQvQT09IiwiZSI6IlE4blpuRDFpQkpVYTdVMDlVeHJJM1gxSnNuL1djdnl3cTB2RjBSL0pBalk9IiwidCI6ImEifQ/manifest.json"
    )

    TMDB_BASE = "https://api.themoviedb.org/3"
    TMDB_IMG = "https://image.tmdb.org/t/p"
    TORBOX_BASE = "https://api.torbox.app/v1/api"
    TORRENTIO_BASE = "https://torrentio.strem.fun"
    COMET_BASE = "https://comet.elfhosted.com"
    MEDIAFUSION_BASE = "https://mediafusion.elfhosted.com"
    STREAMTHRU_BASE = "https://streamthru.elfhosted.com"
    TIMEOUT = 16

    @classmethod
    def aiostreams_base(cls) -> str:
        return cls.AIOSTREAMS_MANIFEST_URL.replace("/manifest.json", "").rstrip("/")

    @classmethod
    def load(cls):
        if cls.CONFIG_FILE.exists():
            try:
                data = json.loads(cls.CONFIG_FILE.read_text(encoding="utf-8"))
                cls.TORBOX_API_KEY = data.get("TORBOX_API_KEY", cls.TORBOX_API_KEY)
                cls.TMDB_API_KEY = data.get("TMDB_API_KEY", cls.TMDB_API_KEY)
                cls.SUBDL_API_KEY = data.get("SUBDL_API_KEY", cls.SUBDL_API_KEY)
                cls.SUBSOURCE_API_KEY = data.get("SUBSOURCE_API_KEY", cls.SUBSOURCE_API_KEY)
                cls.AIOSTREAMS_MANIFEST_URL = data.get("AIOSTREAMS_MANIFEST_URL", cls.AIOSTREAMS_MANIFEST_URL)
            except Exception:
                pass

    @classmethod
    def save(cls, data: Dict):
        for k in ("TORBOX_API_KEY", "TMDB_API_KEY", "SUBDL_API_KEY", "SUBSOURCE_API_KEY", "AIOSTREAMS_MANIFEST_URL"):
            if k in data and data[k].strip():
                setattr(cls, k, data[k].strip())
        cls.CONFIG_FILE.write_text(json.dumps(cls.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def to_dict(cls) -> Dict:
        return {
            "TORBOX_API_KEY": cls.TORBOX_API_KEY,
            "TMDB_API_KEY": cls.TMDB_API_KEY,
            "SUBDL_API_KEY": cls.SUBDL_API_KEY,
            "SUBSOURCE_API_KEY": cls.SUBSOURCE_API_KEY,
            "AIOSTREAMS_MANIFEST_URL": cls.AIOSTREAMS_MANIFEST_URL,
        }


Config.load()
Config.SUBS_DIR.mkdir(parents=True, exist_ok=True)
SUB_MEMORY_STORE: Dict[str, str] = {}


# ==========================================
# 2. Release Analyzer
# ==========================================
class ReleaseAnalyzer:
    @staticmethod
    def detect_quality(text: str) -> str:
        t = text.upper()
        if any(k in t for k in ("2160P", "4K", "UHD")):
            return "4K"
        if "1080P" in t or "FHD" in t:
            return "1080p"
        if "720P" in t or re.search(r"\bHD\b", t):
            return "720p"
        return "Other"

    @staticmethod
    def detect_source_type(text: str) -> str:
        t = text.upper()
        for src in ("REMUX", "BLURAY", "BLU-RAY", "WEB-DL", "WEBRIP", "HDTV"):
            if src in t:
                return "BLURAY" if src == "BLU-RAY" else src
        return ""

    @staticmethod
    def extract_release_group(text: str) -> str:
        m_prism = re.search(r"🏷️\s*([A-Za-z0-9._-]+)", text)
        if m_prism and m_prism.group(1).upper() != "GROUP":
            return m_prism.group(1).upper()
        clean = re.sub(r"\.(mkv|mp4|avi|srt)$", "", text, flags=re.I)
        m = re.search(r"-([A-Za-z0-9]+)(?:\[.*\])?$", clean.strip())
        if m:
            return m.group(1).upper()
        b = re.search(r"\[(YTS|RARBG|EZTV|TGx|PSA|QxR|FLUX|NTb|SPARKS|BTM|OEP|FraMeSToR)\]", text, flags=re.I)
        return b.group(1).upper() if b else ""

    @staticmethod
    def extract_prism_addon(description: str, fallback: str) -> str:
        m = re.search(r"🔍\s*([A-Za-z0-9._-]+)", description)
        return m.group(1).strip() if m else fallback


# ==========================================
# 3. Lightweight TMDB Catalog
# ==========================================
class CatalogEngine:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    def _format_item(self, item: Dict, force_type: Optional[str] = None) -> Optional[Dict]:
        mtype = force_type or item.get("media_type")
        if mtype not in ("movie", "tv", "series"):
            return None
        norm_type = "series" if mtype in ("tv", "series") else "movie"
        title = item.get("title") or item.get("name") or ""
        date = item.get("release_date") or item.get("first_air_date") or ""
        poster = f"{Config.TMDB_IMG}/w500{item['poster_path']}" if item.get("poster_path") else ""
        backdrop = f"{Config.TMDB_IMG}/w1280{item['backdrop_path']}" if item.get("backdrop_path") else poster
        return {
            "tmdb_id": item.get("id"),
            "imdb_id": item.get("imdb_id"),
            "type": norm_type,
            "title": title,
            "year": date[:4] if date else "",
            "rating": round(float(item.get("vote_average", 0)), 1),
            "overview": item.get("overview") or "No description available.",
            "poster": poster,
            "backdrop": backdrop,
        }

    async def search(self, query: str) -> List[Dict]:
        results = []
        seen = set()
        try:
            async with self.session.get(
                f"{Config.TMDB_BASE}/search/multi",
                params={"api_key": Config.TMDB_API_KEY, "query": query},
                timeout=Config.TIMEOUT
            ) as r:
                data = await r.json()
                for item in data.get("results", []):
                    fmt = self._format_item(item)
                    if not fmt:
                        continue
                    key = f"{fmt['type']}_{fmt['tmdb_id']}"
                    if key not in seen:
                        seen.add(key)
                        results.append(fmt)
        except Exception:
            pass
        return results[:24]

    async def details(self, media_type: str, tmdb_id: Optional[int], imdb_id: Optional[str]) -> Dict:
        mtype = "tv" if media_type == "series" else "movie"
        if tmdb_id and not imdb_id:
            try:
                async with self.session.get(
                    f"{Config.TMDB_BASE}/{mtype}/{tmdb_id}/external_ids",
                    params={"api_key": Config.TMDB_API_KEY},
                    timeout=10
                ) as r:
                    ext = await r.json()
                    imdb_id = ext.get("imdb_id")
            except Exception:
                pass

        seasons_map: Dict[str, List[Dict]] = {}
        if media_type == "series" and tmdb_id:
            try:
                async with self.session.get(
                    f"{Config.TMDB_BASE}/tv/{tmdb_id}",
                    params={"api_key": Config.TMDB_API_KEY},
                    timeout=Config.TIMEOUT
                ) as r:
                    tv_data = await r.json()
                    season_nums = [s["season_number"] for s in tv_data.get("seasons", []) if s.get("season_number", 0) > 0]

                    async def _fetch_season(sn: int):
                        try:
                            async with self.session.get(
                                f"{Config.TMDB_BASE}/tv/{tmdb_id}/season/{sn}",
                                params={"api_key": Config.TMDB_API_KEY},
                                timeout=10
                            ) as sr:
                                sd = await sr.json()
                                return str(sn), [
                                    {"episode": ep["episode_number"], "name": ep.get("name", f"Episode {ep['episode_number']}")}
                                    for ep in sd.get("episodes", [])
                                ]
                        except Exception:
                            return str(sn), []

                    pairs = await asyncio.gather(*(_fetch_season(sn) for sn in season_nums))
                    for k, eps in pairs:
                        if eps:
                            seasons_map[k] = eps
            except Exception:
                pass

        return {"imdb_id": imdb_id, "seasons": seasons_map}


# ==========================================
# 4. Stream Addons Fetcher
# ==========================================
class StreamFetcher:
    ARABIC_HINTS = [
        r"\barabic\b", r"\bara\b", r"\barab\b", r"\bmulti[\s._-]*sub",
        r"\bmulti[\s._-]*lang", r"\bhsub\b", r"\bhardcoded\b", r"\bsubbed\b",
        r"🇸🇦", r"🇦🇪", r"🇪🇬", r"🇰🇼", r"🇶🇦", r"🇯🇴", r"🇱🇧", r"🇲🇦"
    ]

    @staticmethod
    def extract_hash(stream_obj: Dict) -> Optional[str]:
        if stream_obj.get("infoHash"):
            return stream_obj["infoHash"].lower()
        for field in (stream_obj.get("url", ""), stream_obj.get("behaviorHints", {}).get("bingeGroup", "")):
            m = re.search(r"\b([a-fA-F0-9]{40})\b", field)
            if m:
                return m.group(1).lower()
        return None

    @classmethod
    def has_arabic_hint(cls, full_text: str) -> bool:
        sub_line_m = re.search(r"📝([^\n]+)", full_text)
        if sub_line_m and any(f in sub_line_m.group(1) for f in ("🇸🇦", "🇦🇪", "🇪🇬", "🇰🇼", "🇶🇦", "🇯🇴", "🇱🇧", "🇲🇦")):
            return True
        return any(re.search(pat, full_text, flags=re.I) for pat in cls.ARABIC_HINTS)

    async def _query(self, session: aiohttp.ClientSession, label: str, url: str, is_aio: bool) -> List[Dict]:
        try:
            async with session.get(url, timeout=Config.TIMEOUT) as r:
                if r.status != 200:
                    return []
                data = await r.json(content_type=None)
                out = []
                for s in data.get("streams", []):
                    raw_name = s.get("name", "").strip()
                    raw_desc = (s.get("description") or s.get("title") or "").strip()
                    full_text = f"{raw_name}\n{raw_desc}"
                    bh_fname = s.get("behaviorHints", {}).get("filename", "")
                    combined = f"{bh_fname} {raw_desc}"

                    out.append({
                        "addon": ReleaseAnalyzer.extract_prism_addon(raw_desc, label) if is_aio else label,
                        "via_aiostreams": is_aio,
                        "prism_name": raw_name.replace("\n", " "),
                        "description": raw_desc,
                        "quality": ReleaseAnalyzer.detect_quality(full_text),
                        "source_type": ReleaseAnalyzer.detect_source_type(combined),
                        "hash": self.extract_hash(s),
                        "direct_url": s.get("url", ""),
                        "bh_filename": bh_fname,
                        "meta_ar_hint": self.has_arabic_hint(full_text),
                        "release_group": ReleaseAnalyzer.extract_release_group(combined),
                    })
                return out
        except Exception:
            return []

    async def fetch_all(self, session: aiohttp.ClientSession, media_type: str, stremio_id: str) -> List[Dict]:
        tb = Config.TORBOX_API_KEY
        comet_cfg = base64.b64encode(json.dumps({
            "debridService": "torbox", "debridApiKey": tb, "Languages": ["Arabic", "English"]
        }).encode()).decode()
        st_cfg = base64.b64encode(json.dumps({"stores": [{"c": "tb", "t": tb}]}).encode()).decode()

        endpoints = [
            ("AIOStreams", f"{Config.aiostreams_base()}/stream/{media_type}/{stremio_id}.json", True),
            ("Torrentio", f"{Config.TORRENTIO_BASE}/torbox={tb}/stream/{media_type}/{stremio_id}.json", False),
            ("Comet", f"{Config.COMET_BASE}/{comet_cfg}/stream/{media_type}/{stremio_id}.json", False),
            ("MediaFusion", f"{Config.MEDIAFUSION_BASE}/stream/{media_type}/{stremio_id}.json", False),
            ("StreamThru", f"{Config.STREAMTHRU_BASE}/stremio/torz/{st_cfg}/stream/{media_type}/{stremio_id}.json", False),
        ]

        groups = await asyncio.gather(*(self._query(session, l, u, a) for l, u, a in endpoints))
        merged, seen = [], set()
        for g in groups:
            for item in g:
                k = f"{item['addon'].lower()}::{item['hash'] or item['direct_url'] or item['description'][:50]}"
                if k not in seen:
                    seen.add(k)
                    merged.append(item)
        return merged


# ==========================================
# 5. TorBox Cloud & Embedded Track Inspector
# ==========================================
class TorBoxResolver:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    @property
    def headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {Config.TORBOX_API_KEY}"}

    async def check_cached(self, hashes: List[str]) -> set:
        valid = list({h for h in hashes if h})
        cached = set()
        for i in range(0, len(valid), 45):
            chunk = valid[i:i + 45]
            try:
                async with self.session.get(
                    f"{Config.TORBOX_BASE}/torrents/checkcached",
                    headers=self.headers,
                    params={"hash": ",".join(chunk), "format": "list"},
                    timeout=10
                ) as r:
                    d = await r.json()
                    if d.get("success") and isinstance(d.get("data"), list):
                        cached.update(x.get("hash", "").lower() for x in d["data"])
            except Exception:
                pass
        return cached

    @staticmethod
    def probe_subtitles(stream_url: str) -> List[Dict]:
        if not shutil.which("ffprobe"):
            return []
        cmd = [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_entries", "stream=index,codec_type,codec_name:stream_tags=language,title",
            stream_url
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=14)
            if p.returncode != 0 or not p.stdout:
                return []
            info = json.loads(p.stdout)
            subs = []
            sub_idx = 0
            for s in info.get("streams", []):
                if s.get("codec_type") == "subtitle":
                    tags = s.get("tags", {})
                    lang = tags.get("language", "und")
                    title = tags.get("title", "")
                    subs.append({
                        "sub_index": sub_idx,
                        "lang": lang,
                        "title": title,
                        "codec": s.get("codec_name", ""),
                        "label": f"{lang.upper()} — {title}" if title else lang.upper()
                    })
                    sub_idx += 1
            return subs
        except Exception:
            return []

    @staticmethod
    def extract_embedded_srt(stream_url: str, sub_index: int) -> Optional[str]:
        if not shutil.which("ffmpeg"):
            return None
        cmd = ["ffmpeg", "-v", "quiet", "-i", stream_url, "-map", f"0:s:{sub_index}", "-f", "srt", "pipe:1"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if p.returncode == 0 and len(p.stdout.strip()) > 60:
                return p.stdout
        except Exception:
            pass
        return None

    async def resolve_stream(self, item: Dict, season: Optional[int] = None, episode: Optional[int] = None) -> Dict:
        out = {
            "direct_url": item.get("direct_url", ""),
            "filename": item.get("bh_filename", ""),
            "tracks_info": [],
            "bundled_subs": []
        }

        if out["direct_url"] and out["direct_url"].startswith("http") and not item.get("hash"):
            out["filename"] = out["filename"] or Path(out["direct_url"].split("?")[0]).name or "video.mkv"
            out["tracks_info"] = await asyncio.to_thread(self.probe_subtitles, out["direct_url"])
            return out

        h = item.get("hash")
        if not h:
            return out

        form = aiohttp.FormData()
        form.add_field("magnet", f"magnet:?xt=urn:btih:{h}")
        form.add_field("seed", "1")

        try:
            async with self.session.post(f"{Config.TORBOX_BASE}/torrents/createtorrent", headers=self.headers, data=form, timeout=15) as r:
                cr = await r.json()
                if not cr.get("success"):
                    return out
                tid = cr["data"].get("torrent_id")

            t_data = None
            for _ in range(90):
                async with self.session.get(f"{Config.TORBOX_BASE}/torrents/mylist", headers=self.headers, params={"id": tid}, timeout=12) as r:
                    ml = await r.json()
                    td = ml.get("data")
                    if isinstance(td, list) and td:
                        td = td[0]
                    if td and td.get("download_present"):
                        t_data = td
                        break
                await asyncio.sleep(2.0)

            if not t_data:
                return out

            files = t_data.get("files", [])
            for sc in [f for f in files if Path(f["name"]).suffix.lower() in {".srt", ".ass", ".vtt"}]:
                async with self.session.get(
                    f"{Config.TORBOX_BASE}/torrents/requestdl",
                    headers=self.headers,
                    params={"token": Config.TORBOX_API_KEY, "torrent_id": tid, "file_id": sc["id"], "zip_link": "false"},
                    timeout=10
                ) as rdl:
                    dj = await rdl.json()
                    if dj.get("success"):
                        out["bundled_subs"].append({"name": Path(sc["name"]).name, "url": dj["data"]})

            videos = [
                f for f in files
                if Path(f["name"]).suffix.lower() in {".mkv", ".mp4", ".avi", ".mov"}
                and "sample" not in Path(f["name"]).name.lower()
            ]
            if not videos:
                return out

            chosen_vid = max(videos, key=lambda x: x.get("size", 0))
            if season is not None and episode is not None:
                exact = [
                    v for v in videos
                    if re.search(rf"S0?{season}[\s._-]*E0?{episode}(?!\d)", Path(v["name"]).name, flags=re.I)
                ]
                if exact:
                    chosen_vid = max(exact, key=lambda x: x.get("size", 0))

            out["filename"] = Path(chosen_vid["name"]).name
            async with self.session.get(
                f"{Config.TORBOX_BASE}/torrents/requestdl",
                headers=self.headers,
                params={"token": Config.TORBOX_API_KEY, "torrent_id": tid, "file_id": chosen_vid["id"], "zip_link": "false"},
                timeout=12
            ) as rdl:
                dj = await rdl.json()
                if dj.get("success"):
                    out["direct_url"] = dj["data"]

            if out["direct_url"]:
                out["tracks_info"] = await asyncio.to_thread(self.probe_subtitles, out["direct_url"])

        except Exception:
            pass
        return out


# ==========================================
# 6. Smart Cross-Release Subtitle Sync Engine
# ==========================================
class SmartSubtitleEngine:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    @staticmethod
    def decode_arabic(raw: bytes) -> str:
        for enc in ("utf-8-sig", "utf-8", "cp1256", "iso-8859-6"):
            try:
                return raw.decode(enc).replace("\r\n", "\n")
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    @staticmethod
    def parse_srt_ms(text: str) -> List[Tuple[int, int, str]]:
        pat = re.compile(
            r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*\n(.*?)(?=\n\s*\n|\Z)",
            re.DOTALL
        )
        blocks = []
        for m in pat.finditer(text):
            h1, m1, s1, ms1, h2, m2, s2, ms2, body = m.groups()
            st = ((int(h1) * 3600 + int(m1) * 60 + int(s1)) * 1000) + int(ms1)
            en = ((int(h2) * 3600 + int(m2) * 60 + int(s2)) * 1000) + int(ms2)
            clean = re.sub(r"<[^>]+>", "", body).strip()
            if clean:
                blocks.append((st, en, clean))
        return blocks

    @staticmethod
    def _ms_to_ts(ms: int) -> str:
        ms = max(0, int(round(ms)))
        h, rem = divmod(ms, 3600000)
        m, rem = divmod(rem, 60000)
        s, mmm = divmod(rem, 1000)
        return f"{h:02}:{m:02}:{s:02},{mmm:03}"

    @classmethod
    def shift_srt(cls, srt_text: str, offset_ms: int, scale: float = 1.0) -> str:
        pat = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")

        def _repl(m):
            h, mi, s, ms = map(int, m.groups())
            orig = (h * 3600 + mi * 60 + s) * 1000 + ms
            return cls._ms_to_ts((orig * scale) + offset_ms)

        return pat.sub(_repl, srt_text)

    @classmethod
    def sync_against_english_reference(cls, ar_text: str, en_ref_text: str) -> Tuple[str, str]:
        """
        Aligns any Arabic subtitle (even from a different release) to the exact
        timestamps of a 100% matching English reference subtitle.
        """
        ar_blocks = cls.parse_srt_ms(ar_text)
        en_blocks = cls.parse_srt_ms(en_ref_text)
        if len(ar_blocks) < 5 or len(en_blocks) < 5:
            return ar_text, "Kept original timing"

        spam = (
            "subdl", "subsource", "opensubtitles", "subscene",
            "ترجمة", "تعديل", "مزامنة", "تقديم", "www.", "http", "@"
        )
        valid_ar = [b for b in ar_blocks if not any(k in b[2].lower() for k in spam)] or ar_blocks
        valid_en = [b for b in en_blocks if not any(k in b[2].lower() for k in spam)] or en_blocks

        # تجاهل أول سطرين وآخر سطرين لتفادي شارات البداية والنهاية المضافة
        ar_start = valid_ar[min(2, len(valid_ar) - 1)][0]
        ar_end = valid_ar[max(0, len(valid_ar) - 3)][0]
        en_start = valid_en[min(2, len(valid_en) - 1)][0]
        en_end = valid_en[max(0, len(valid_en) - 3)][0]

        scale = 1.0
        if (ar_end - ar_start) > 60000 and (en_end - en_start) > 60000:
            ratio = (en_end - en_start) / (ar_end - ar_start)
            if 0.92 <= ratio <= 1.08 and abs(ratio - 1.0) > 0.0012:
                scale = ratio

        offset = int(round(en_start - (ar_start * scale)))
        if abs(offset) > 80 or scale != 1.0:
            synced = cls.shift_srt(ar_text, offset_ms=offset, scale=scale)
            return synced, f"Synced ({offset:+d}ms, {scale:.4f}x)"
        return ar_text, "Exact timing match"

    @staticmethod
    def score_match(sub_release: str, release_group: str, video_filename: str, provider: str = "") -> Tuple[int, bool]:
        """Returns (score, is_exact_release_match)."""
        sc = 10 if provider == "Subsource" else 6
        rel_up = (sub_release or "").upper()
        vid_up = (video_filename or "").upper()
        exact_group = False

        if release_group and release_group.upper() in rel_up:
            sc += 150
            exact_group = True

        source_match = False
        for tag in ("WEB-DL", "WEBRIP", "BLURAY", "BLU-RAY", "REMUX", "HDTV"):
            norm = "BLURAY" if tag == "BLU-RAY" else tag
            if norm in vid_up and (tag in rel_up or norm in rel_up):
                sc += 45
                source_match = True

        for q in ("2160P", "1080P", "720P"):
            if q in vid_up and q in rel_up:
                sc += 15

        return sc, (exact_group and source_match)

    async def search_subdl(self, imdb_id: str, lang: str, season: Optional[int], episode: Optional[int]) -> List[Dict]:
        params = {"api_key": Config.SUBDL_API_KEY, "imdb_id": imdb_id, "languages": lang.upper(), "subs_per_page": 35}
        if season is not None:
            params["season_number"] = season
        if episode is not None:
            params["episode_number"] = episode
        try:
            async with self.session.get("https://api.subdl.com/api/v1/subtitles", params=params, timeout=Config.TIMEOUT) as r:
                d = await r.json()
                out = []
                for s in d.get("subtitles", []):
                    rel = s.get("release_name", s.get("name", ""))
                    if episode is not None:
                        ep_m = re.search(r"[Ss](\d{1,2})[Ee](\d{1,3})", rel)
                        if ep_m and (int(ep_m.group(1)) != season or int(ep_m.group(2)) != episode):
                            continue
                    u = s.get("url", "")
                    if u and not u.startswith("http"):
                        u = f"https://dl.subdl.com{u}"
                    out.append({"provider": "Subdl", "lang": lang, "release": rel, "url": u})
                return out
        except Exception:
            return []

    async def search_subsource(self, imdb_id: str, title: str, lang: str, season: Optional[int], episode: Optional[int]) -> List[Dict]:
        t_lang = "arabic" if lang == "ar" else "english"
        headers = {"X-API-Key": Config.SUBSOURCE_API_KEY, "Content-Type": "application/json"}
        try:
            async with self.session.post(
                "https://api.subsource.net/api/searchMovie", headers=headers, json={"query": imdb_id or title}, timeout=Config.TIMEOUT
            ) as r:
                found = (await r.json()).get("found", [])
                if not found:
                    return []
                link_name = found[0].get("linkName")

            payload = {"movieName": link_name, "langs": [t_lang]}
            if season is not None:
                payload["season"] = f"season-{season}"

            async with self.session.post("https://api.subsource.net/api/getMovie", headers=headers, json=payload, timeout=Config.TIMEOUT) as r:
                out = []
                for s in (await r.json()).get("subs", []):
                    rel = s.get("releaseName", "")
                    if episode is not None:
                        ep_m = re.search(r"[Ss](\d{1,2})[Ee](\d{1,3})", rel)
                        if ep_m and (int(ep_m.group(1)) != season or int(ep_m.group(2)) != episode):
                            continue
                    out.append({
                        "provider": "Subsource", "lang": lang, "release": rel,
                        "sub_id": s.get("subId"), "movie": link_name, "t_lang": t_lang
                    })
                return out
        except Exception:
            return []

    async def download_sub(self, sub: Dict, target_episode: Optional[int] = None) -> Optional[str]:
        zbytes = None
        try:
            if sub["provider"] == "Subdl" and sub.get("url"):
                async with self.session.get(sub["url"], timeout=Config.TIMEOUT) as r:
                    if r.status == 200:
                        zbytes = await r.read()
            elif sub["provider"] == "Subsource":
                headers = {"X-API-Key": Config.SUBSOURCE_API_KEY, "Content-Type": "application/json"}
                async with self.session.post(
                    "https://api.subsource.net/api/downloadSub",
                    headers=headers,
                    json={"movie": sub["movie"], "lang": sub["t_lang"], "id": sub["sub_id"]},
                    timeout=Config.TIMEOUT
                ) as r:
                    if r.status == 200:
                        zbytes = await r.read()
            elif sub["provider"] == "TorBoxBundled" and sub.get("url"):
                async with self.session.get(sub["url"], timeout=Config.TIMEOUT) as r:
                    if r.status == 200:
                        return self.decode_arabic(await r.read())
        except Exception:
            return None

        if not zbytes:
            return None

        try:
            with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                srts = [n for n in zf.namelist() if n.lower().endswith((".srt", ".ass", ".vtt"))]
                if not srts:
                    return None
                if target_episode is not None and len(srts) > 1:
                    ep_m = [n for n in srts if re.search(rf"E0?{target_episode}(?!\d)", Path(n).name, flags=re.I)]
                    if ep_m:
                        return self.decode_arabic(zf.read(ep_m[0]))
                return self.decode_arabic(zf.read(srts[0]))
        except zipfile.BadZipFile:
            return self.decode_arabic(zbytes)

    def _save_sub(self, srt_text: str, prefix: str) -> str:
        sub_id = f"{prefix}_{int(asyncio.get_event_loop().time() * 1000)}"
        SUB_MEMORY_STORE[sub_id] = srt_text
        Config.SUBS_DIR.mkdir(parents=True, exist_ok=True)
        (Config.SUBS_DIR / f"{sub_id}.srt").write_text(srt_text, encoding="utf-8")
        return sub_id

    async def get_synced_arabic_subtitle(
        self,
        imdb_id: str,
        title: str,
        release_group: str,
        video_filename: str,
        stream_url: str,
        tracks_info: List[Dict],
        bundled_subs: List[Dict],
        season: Optional[int] = None,
        episode: Optional[int] = None
    ) -> Tuple[Optional[str], str, bool]:
        """
        Returns (sub_id, status_message, is_embedded_in_video).
        1. If video already has embedded Arabic track -> extract & use directly.
        2. Else search Subdl & Subsource for exact Arabic release.
        3. If no exact Arabic release -> pick closest Arabic subtitle + fetch 100% matching
           English subtitle (embedded ENG or exact Subdl EN) and sync Arabic timestamps to it.
        """
        text_codecs = ("subrip", "ass", "ssa", "mov_text", "webvtt", "text")

        # 1) فحص الترجمة العربية المدمجة داخل الفيديو
        emb_ar = [
            tr for tr in tracks_info
            if tr.get("codec") in text_codecs
            and any(k in (tr.get("lang", "") + " " + tr.get("title", "")).lower() for k in ("ara", "arabic", "عرب"))
        ]
        if emb_ar and stream_url:
            extracted = await asyncio.to_thread(TorBoxResolver.extract_embedded_srt, stream_url, emb_ar[0]["sub_index"])
            if extracted:
                sid = self._save_sub(extracted, "ar_emb")
                return sid, f"Embedded Arabic ({emb_ar[0]['label']})", True

        # 2) فحص ملفات الترجمة المرفقة بالتورنت
        for b in bundled_subs:
            if any(k in b["name"].lower() for k in ("arab", "ara", ".ar.", "_ar.")):
                txt = await self.download_sub({"provider": "TorBoxBundled", "url": b["url"]}, episode)
                if txt:
                    sid = self._save_sub(txt, "ar_bnd")
                    return sid, f"Torrent Arabic Sub ({b['name']})", False

        if not imdb_id:
            return None, "No IMDb ID for subtitle search", False

        # 3) البحث في Subdl و Subsource عن الترجمة العربية + الإنجليزية المرجعية
        ar_subdl, ar_subsrc, en_subdl = await asyncio.gather(
            self.search_subdl(imdb_id, "ar", season, episode),
            self.search_subsource(imdb_id, title, "ar", season, episode),
            self.search_subdl(imdb_id, "en", season, episode),
        )

        ar_all = ar_subdl + ar_subsrc
        if not ar_all:
            return None, "No Arabic subtitles found", False

        scored_ar = [
            (self.score_match(s.get("release", ""), release_group, video_filename, s["provider"]), s)
            for s in ar_all
        ]
        scored_ar.sort(key=lambda x: x[0][0], reverse=True)

        best_ar_text = None
        best_ar_meta = None
        is_exact_ar = False
        for (sc, exact_flag), cand in scored_ar[:5]:
            txt = await self.download_sub(cand, episode)
            if txt and len(txt.strip()) > 60:
                best_ar_text = txt
                best_ar_meta = cand
                is_exact_ar = exact_flag
                break

        if not best_ar_text or not best_ar_meta:
            return None, "Could not download Arabic subtitle", False

        # إذا وجدنا نسخة عربية مطابقة 100% لإصدار الفيديو
        if is_exact_ar:
            sid = self._save_sub(best_ar_text, "ar_exact")
            return sid, f"Exact Match [{best_ar_meta['provider']}]: {best_ar_meta['release'][:40]}", False

        # 4) لم نجد نسخة عربية طبق الأصل -> نحمل أقرب نسخة عربية + نسخة أجنبية مطابقة 100% ونطابق التوقيت
        en_ref_text = None
        ref_label = ""

        # الأولوية للمسار الإنجليزي المدمج داخل الفيديو نفسه (توقيته مطابق 100% للصورة)
        emb_en = [
            tr for tr in tracks_info
            if tr.get("codec") in text_codecs
            and any(k in (tr.get("lang", "") + " " + tr.get("title", "")).lower() for k in ("eng", "english"))
        ] or [tr for tr in tracks_info if tr.get("codec") in text_codecs]

        if emb_en and stream_url:
            en_ref_text = await asyncio.to_thread(TorBoxResolver.extract_embedded_srt, stream_url, emb_en[0]["sub_index"])
            if en_ref_text:
                ref_label = f"Embedded {emb_en[0]['lang'].upper()}"

        # إذا لم يوجد مسار أجنبي مدمج، نحمل النسخة الأجنبية المطابقة من Subdl
        if not en_ref_text and en_subdl:
            en_subdl.sort(key=lambda s: self.score_match(s.get("release", ""), release_group, video_filename, "Subdl")[0], reverse=True)
            for en_cand in en_subdl[:3]:
                en_txt = await self.download_sub(en_cand, episode)
                if en_txt and len(en_txt.strip()) > 60:
                    en_ref_text = en_txt
                    ref_label = f"Subdl EN ({en_cand['release'][:28]})"
                    break

        sync_note = "Closest Arabic Release"
        if en_ref_text:
            best_ar_text, sync_note = self.sync_against_english_reference(best_ar_text, en_ref_text)
            sync_note = f"{sync_note} via {ref_label}"

        sid = self._save_sub(best_ar_text, "ar_sync")
        return sid, f"Synced [{best_ar_meta['provider']}] {best_ar_meta['release'][:32]} · {sync_note}", False


# ==========================================
# 7. Fast REST API & Live VLC Muxing Stream
# ==========================================
routes = web.RouteTableDef()


@routes.get("/")
async def index(request: web.Request):
    html_path = resource_path("index.html")
    if not html_path.exists():
        return web.Response(text="index.html missing", status=404)
    return web.FileResponse(html_path)


@routes.get("/api/settings")
async def api_get_settings(request: web.Request):
    return web.json_response(Config.to_dict())


@routes.post("/api/settings")
async def api_save_settings(request: web.Request):
    Config.save(await request.json())
    return web.json_response({"ok": True})


@routes.get("/api/search")
async def api_search(request: web.Request):
    q = request.query.get("q", "").strip()
    if not q:
        return web.json_response({"results": []})
    catalog: CatalogEngine = request.app["catalog"]
    return web.json_response({"results": await catalog.search(q)})


@routes.get("/api/details")
async def api_details(request: web.Request):
    mtype = request.query.get("type", "movie")
    tmdb_id = request.query.get("tmdb_id")
    imdb_id = request.query.get("imdb_id")
    catalog: CatalogEngine = request.app["catalog"]
    return web.json_response(await catalog.details(
        mtype,
        int(tmdb_id) if (tmdb_id and tmdb_id.isdigit()) else None,
        imdb_id or None
    ))


@routes.get("/api/streams")
async def api_streams(request: web.Request):
    mtype = request.query.get("type", "movie")
    stremio_id = request.query.get("stremio_id", "")
    if not stremio_id:
        return web.json_response({"streams": []})

    fetcher: StreamFetcher = request.app["fetcher"]
    resolver: TorBoxResolver = request.app["resolver"]
    session: aiohttp.ClientSession = request.app["session"]

    streams = await fetcher.fetch_all(session, mtype, stremio_id)
    cached = await resolver.check_cached([s["hash"] for s in streams])
    for s in streams:
        s["is_cached"] = (s["hash"] in cached) or bool(s["direct_url"])

    streams.sort(key=lambda x: (x["meta_ar_hint"], x["is_cached"], x["via_aiostreams"]), reverse=True)
    return web.json_response({"streams": streams})


@routes.get("/api/sub/{sub_id}.srt")
async def api_download_srt(request: web.Request):
    sub_id = re.sub(r"[^A-Za-z0-9_.-]", "", request.match_info["sub_id"])
    srt_text = SUB_MEMORY_STORE.get(sub_id, "")
    if not srt_text:
        p = Config.SUBS_DIR / f"{sub_id}.srt"
        if p.exists():
            srt_text = p.read_text(encoding="utf-8", errors="replace")

    if not srt_text:
        return web.Response(text="Subtitle expired. Please resolve again.", status=404)

    return web.Response(
        text=srt_text,
        content_type="application/x-subrip; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{sub_id}_arabic.srt"',
            "Access-Control-Allow-Origin": "*"
        }
    )


@routes.get("/api/vlc_stream")
async def api_vlc_stream(request: web.Request):
    """
    Soft-muxes the synced Arabic .srt directly into the live video stream
    using ffmpeg (-c:v copy -c:a copy -c:s mov_text) so VLC plays both video
    and Arabic subtitles immediately with one click and zero downloads.
    """
    video_url = request.query.get("url", "").strip()
    sub_id = re.sub(r"[^A-Za-z0-9_.-]", "", request.query.get("sub_id", "").strip())

    if not video_url:
        return web.Response(text="Missing video URL", status=400)

    sub_path = Config.SUBS_DIR / f"{sub_id}.srt" if sub_id else None
    if sub_id and (not sub_path or not sub_path.exists()) and sub_id in SUB_MEMORY_STORE:
        Config.SUBS_DIR.mkdir(parents=True, exist_ok=True)
        sub_path.write_text(SUB_MEMORY_STORE[sub_id], encoding="utf-8")

    if not sub_path or not sub_path.exists() or not shutil.which("ffmpeg"):
        raise web.HTTPFound(video_url)

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
        "-i", video_url,
        "-sub_charenc", "UTF-8", "-i", str(sub_path),
        "-map", "0:v:0",
        "-map", "0:a?",
        "-map", "1:0",
        "-c:v", "copy",
        "-c:a", "copy",
        "-c:s", "mov_text",
        "-metadata:s:s:0", "language=ara",
        "-metadata:s:s:0", "title=Arabic (Velo Synced)",
        "-disposition:s:0", "default",
        "-movflags", "frag_keyframe+empty_moov+default_base_moof",
        "-f", "mp4",
        "pipe:1"
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )

    resp = web.StreamResponse(
        status=200,
        headers={"Content-Type": "video/mp4", "Cache-Control": "no-cache"}
    )
    await resp.prepare(request)

    try:
        while True:
            chunk = await proc.stdout.read(65536)
            if not chunk:
                break
            await resp.write(chunk)
    except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
        pass
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            await resp.write_eof()
        except Exception:
            pass

    return resp


@routes.post("/api/prepare")
async def api_prepare(request: web.Request):
    body = await request.json()
    media = body.get("media", {})
    stream = body.get("stream", {})
    season = body.get("season")
    episode = body.get("episode")

    resolver: TorBoxResolver = request.app["resolver"]
    sub_engine: SmartSubtitleEngine = request.app["sub_engine"]
    base_origin = f"{request.scheme}://{request.host}"

    res = await resolver.resolve_stream(
        stream,
        season=int(season) if season else None,
        episode=int(episode) if episode else None
    )

    direct_url = res.get("direct_url", "")
    if not direct_url:
        return web.json_response({"ok": False, "error": "Could not resolve direct video URL from TorBox."})

    fname = res.get("filename") or f"{media.get('title', 'video')}.mkv"
    sub_id, sub_status, is_embedded = await sub_engine.get_synced_arabic_subtitle(
        imdb_id=media.get("imdb_id", ""),
        title=media.get("title", ""),
        release_group=stream.get("release_group", ""),
        video_filename=fname,
        stream_url=direct_url,
        tracks_info=res.get("tracks_info", []),
        bundled_subs=res.get("bundled_subs", []),
        season=int(season) if season else None,
        episode=int(episode) if episode else None
    )

    # إذا كانت الترجمة مدمجة أصلاً في الفيديو نمرر الرابط المباشر لـ VLC، وإلا نمرر رابط الدمج اللحظي
    if is_embedded or not sub_id:
        vlc_stream_url = direct_url
    else:
        from urllib.parse import quote
        vlc_stream_url = f"{base_origin}/api/vlc_stream?url={quote(direct_url, safe='')}&sub_id={sub_id}"

    vlc_protocol_url = "vlc://" + re.sub(r"^https?://", "", vlc_stream_url, flags=re.I)
    srt_download_url = f"{base_origin}/api/sub/{sub_id}.srt" if sub_id else None

    return web.json_response({
        "ok": True,
        "filename": fname,
        "direct_url": direct_url,
        "vlc_url": vlc_protocol_url,
        "srt_url": srt_download_url,
        "sub_status": sub_status,
        "is_embedded": is_embedded
    })


# ==========================================
# 8. App Lifecycle
# ==========================================
async def on_startup(app: web.Application):
    app["session"] = aiohttp.ClientSession(headers={"User-Agent": "Stremio/4.4.168 (VeloLite/3.0)"})
    app["catalog"] = CatalogEngine(app["session"])
    app["fetcher"] = StreamFetcher()
    app["resolver"] = TorBoxResolver(app["session"])
    app["sub_engine"] = SmartSubtitleEngine(app["session"])


async def on_cleanup(app: web.Application):
    await app["session"].close()


def main():
    app = web.Application()
    app.add_routes(routes)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    web.run_app(app, host=Config.HOST, port=Config.PORT)


if __name__ == "__main__":
    main()
