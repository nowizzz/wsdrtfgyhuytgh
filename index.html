#!/usr/bin/env python3
"""
Velo Web App — Built-in Cinema Player + AAC Audio Proxy + Embedded & External Subtitles (Catbox Hosted)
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
# 1. Persistent Configuration Manager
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

    TIMEOUT = 20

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
        if "TORBOX_API_KEY" in data and data["TORBOX_API_KEY"].strip():
            cls.TORBOX_API_KEY = data["TORBOX_API_KEY"].strip()
        if "TMDB_API_KEY" in data and data["TMDB_API_KEY"].strip():
            cls.TMDB_API_KEY = data["TMDB_API_KEY"].strip()
        if "SUBDL_API_KEY" in data and data["SUBDL_API_KEY"].strip():
            cls.SUBDL_API_KEY = data["SUBDL_API_KEY"].strip()
        if "SUBSOURCE_API_KEY" in data and data["SUBSOURCE_API_KEY"].strip():
            cls.SUBSOURCE_API_KEY = data["SUBSOURCE_API_KEY"].strip()
        if "AIOSTREAMS_MANIFEST_URL" in data and data["AIOSTREAMS_MANIFEST_URL"].strip():
            cls.AIOSTREAMS_MANIFEST_URL = data["AIOSTREAMS_MANIFEST_URL"].strip()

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
TASK_STATE: Dict[str, Dict] = {}
SUB_CATALOG_CACHE: Dict[str, Dict] = {}


# ==========================================
# 2. Release & Fingerprint Analyzer
# ==========================================
class ReleaseAnalyzer:
    @staticmethod
    def detect_quality(text: str) -> str:
        t = text.upper()
        if "2160P" in t or "4K" in t or "UHD" in t:
            return "4K"
        if "1080P" in t or "FHD" in t:
            return "1080p"
        if "720P" in t or re.search(r"\bHD\b", t):
            return "720p"
        if any(k in t for k in ["480P", "576P", "DVDRIP", "LOW QUALITY"]):
            return "480p"
        return "Other"

    @staticmethod
    def detect_source_type(text: str) -> str:
        t = text.upper()
        for src in ["REMUX", "BLURAY", "BLU-RAY", "WEB-DL", "WEBRIP", "HDTV"]:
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
    def extract_prism_addon(description: str, fallback_source: str) -> str:
        m = re.search(r"🔍\s*([A-Za-z0-9._-]+)", description)
        if m:
            return m.group(1).strip()
        return fallback_source

    @classmethod
    def score_similarity(cls, candidate: Dict, template: Dict, is_cached: bool) -> float:
        score = 0.0
        if candidate["quality"] == template["quality"]:
            score += 120.0
        t_grp = template.get("release_group", "")
        c_grp = candidate.get("release_group", "")
        if t_grp and c_grp and t_grp == c_grp:
            score += 90.0
        if candidate["addon"].lower() == template["addon"].lower():
            score += 45.0
        if template.get("source_type") and candidate.get("source_type") == template["source_type"]:
            score += 35.0
        if candidate.get("meta_ar_hint"):
            score += 30.0
        if is_cached or candidate.get("direct_url"):
            score += 25.0
        return score


# ==========================================
# 3. TMDB Catalog Engine
# ==========================================
class CatalogEngine:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    def _format_tmdb_item(self, item: Dict, force_type: Optional[str] = None) -> Optional[Dict]:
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
            "year": date[:4] if date else "2026",
            "rating": round(float(item.get("vote_average", 7.5)), 1),
            "overview": item.get("overview") or "No description available.",
            "poster": poster,
            "backdrop": backdrop
        }

    async def get_home_feed(self) -> Dict:
        urls = {
            "trending_movies": f"{Config.TMDB_BASE}/trending/movie/week?api_key={Config.TMDB_API_KEY}",
            "trending_series": f"{Config.TMDB_BASE}/trending/tv/week?api_key={Config.TMDB_API_KEY}",
            "popular_movies": f"{Config.TMDB_BASE}/movie/popular?api_key={Config.TMDB_API_KEY}",
            "popular_series": f"{Config.TMDB_BASE}/tv/popular?api_key={Config.TMDB_API_KEY}",
        }

        async def _get(u):
            try:
                async with self.session.get(u, timeout=Config.TIMEOUT) as r:
                    return await r.json()
            except Exception:
                return {}

        res = await asyncio.gather(*(_get(u) for u in urls.values()))
        data_map = dict(zip(urls.keys(), res))

        t_movies = [x for x in (self._format_tmdb_item(i, "movie") for i in data_map["trending_movies"].get("results", [])[:10]) if x]
        t_series = [x for x in (self._format_tmdb_item(i, "tv") for i in data_map["trending_series"].get("results", [])[:10]) if x]
        p_movies = [x for x in (self._format_tmdb_item(i, "movie") for i in data_map["popular_movies"].get("results", [])[:14]) if x]
        p_series = [x for x in (self._format_tmdb_item(i, "tv") for i in data_map["popular_series"].get("results", [])[:14]) if x]

        hero = t_series[0] if t_series else (t_movies[0] if t_movies else None)
        return {
            "hero": hero,
            "top10_movies": t_movies,
            "top10_series": t_series,
            "popular_movies": p_movies,
            "popular_series": p_series,
        }

    async def search_titles(self, query: str) -> List[Dict]:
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
                    fmt = self._format_tmdb_item(item)
                    if not fmt:
                        continue
                    key = f"{fmt['type']}_{fmt['tmdb_id']}"
                    if key not in seen:
                        seen.add(key)
                        results.append(fmt)
        except Exception:
            pass
        return results[:18]

    async def get_media_details(self, media_type: str, tmdb_id: Optional[int], imdb_id: Optional[str]) -> Dict:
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
                    for s in tv_data.get("seasons", []):
                        s_num = s.get("season_number", 0)
                        if s_num == 0:
                            continue
                        async with self.session.get(
                            f"{Config.TMDB_BASE}/tv/{tmdb_id}/season/{s_num}",
                            params={"api_key": Config.TMDB_API_KEY},
                            timeout=10
                        ) as sr:
                            s_data = await sr.json()
                            eps = [
                                {
                                    "episode": ep["episode_number"],
                                    "name": ep.get("name", f"Episode {ep['episode_number']}"),
                                    "air_date": ep.get("air_date", "")
                                }
                                for ep in s_data.get("episodes", [])
                            ]
                            if eps:
                                seasons_map[str(s_num)] = eps
            except Exception:
                pass

        return {"imdb_id": imdb_id, "seasons": seasons_map}


# ==========================================
# 4. Stremio AIOStreams (Prism) + Addons Engine
# ==========================================
class StremioPrismEngine:
    ARABIC_HINTS = [
        r"\barabic\b", r"\bara\b", r"\barab\b", r"\bmulti[\s._-]*sub",
        r"\bmulti[\s._-]*lang", r"\bhsub\b", r"\bhardcoded\b", r"\bsubbed\b",
        r"🇸🇦", r"🇦🇪", r"🇪🇬", r"🇰🇼", r"🇶🇦", r"🇯🇴", r"🇱🇧", r"🇲🇦"
    ]

    @staticmethod
    def extract_hash(stream_obj: Dict) -> Optional[str]:
        if stream_obj.get("infoHash"):
            return stream_obj["infoHash"].lower()
        url = stream_obj.get("url", "")
        m = re.search(r"\b([a-fA-F0-9]{40})\b", url)
        if m:
            return m.group(1).lower()
        bg = stream_obj.get("behaviorHints", {}).get("bingeGroup", "")
        m2 = re.search(r"\b([a-fA-F0-9]{40})\b", bg)
        return m2.group(1).lower() if m2 else None

    @classmethod
    def detect_arabic_from_description(cls, full_text: str) -> Tuple[bool, str]:
        sub_line_m = re.search(r"📝([^\n]+)", full_text)
        if sub_line_m:
            sub_line = sub_line_m.group(1)
            if any(flag in sub_line for flag in ["🇸🇦", "🇦🇪", "🇪🇬", "🇰🇼", "🇶🇦", "🇯🇴", "🇱🇧", "🇲🇦"]):
                return True, f"Embedded Arabic Subtitles in Prism ({sub_line.strip()})"

        for pat in cls.ARABIC_HINTS:
            if re.search(pat, full_text, flags=re.I):
                return True, "Arabic Subtitles / Multi-Sub Indicated"
        return False, ""

    async def _query_stremio_endpoint(
        self, session: aiohttp.ClientSession, source_label: str, url: str, is_aiostreams: bool = False
    ) -> List[Dict]:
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
                    addon_name = (
                        ReleaseAnalyzer.extract_prism_addon(raw_desc, source_label)
                        if is_aiostreams else source_label
                    )
                    h = self.extract_hash(s)
                    ar_flag, ar_reason = self.detect_arabic_from_description(full_text)
                    qual = ReleaseAnalyzer.detect_quality(full_text)
                    bh_fname = s.get("behaviorHints", {}).get("filename", "")
                    combined_meta = f"{bh_fname} {raw_desc}"

                    out.append({
                        "addon": addon_name,
                        "via_aiostreams": is_aiostreams,
                        "prism_name": raw_name.replace("\n", " "),
                        "description": raw_desc,
                        "quality": qual,
                        "source_type": ReleaseAnalyzer.detect_source_type(combined_meta),
                        "hash": h,
                        "direct_url": s.get("url", ""),
                        "bh_filename": bh_fname,
                        "meta_ar_hint": ar_flag,
                        "meta_ar_reason": ar_reason,
                        "release_group": ReleaseAnalyzer.extract_release_group(combined_meta)
                    })
                return out
        except Exception:
            return []

    async def fetch_all_streams(self, session: aiohttp.ClientSession, media_type: str, stremio_id: str) -> List[Dict]:
        tb_key = Config.TORBOX_API_KEY
        comet_cfg = base64.b64encode(json.dumps({
            "debridService": "torbox",
            "debridApiKey": tb_key,
            "Languages": ["Arabic", "English"]
        }).encode()).decode()

        streamthru_cfg = base64.b64encode(json.dumps({
            "stores": [{"c": "tb", "t": tb_key}]
        }).encode()).decode()

        endpoints = [
            ("AIOStreams", f"{Config.aiostreams_base()}/stream/{media_type}/{stremio_id}.json", True),
            ("Torrentio", f"{Config.TORRENTIO_BASE}/torbox={tb_key}/stream/{media_type}/{stremio_id}.json", False),
            ("Comet", f"{Config.COMET_BASE}/{comet_cfg}/stream/{media_type}/{stremio_id}.json", False),
            ("MediaFusion", f"{Config.MEDIAFUSION_BASE}/stream/{media_type}/{stremio_id}.json", False),
            ("StreamThru", f"{Config.STREAMTHRU_BASE}/stremio/torz/{streamthru_cfg}/stream/{media_type}/{stremio_id}.json", False),
        ]

        groups = await asyncio.gather(*(
            self._query_stremio_endpoint(session, label, url, is_aio)
            for label, url, is_aio in endpoints
        ))

        merged: List[Dict] = []
        seen_keys = set()
        for g in groups:
            for item in g:
                dedup_key = f"{item['addon'].lower()}::{item['hash'] or item['direct_url'] or item['description'][:60]}"
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                merged.append(item)
        return merged


# ==========================================
# 5. TorBox Resolver & FFprobe Stream Inspector
# ==========================================
class TorBoxVerifier:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    @property
    def headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {Config.TORBOX_API_KEY}"}

    async def check_cached_batch(self, hashes: List[str]) -> set:
        valid = list({h for h in hashes if h})
        if not valid:
            return set()
        cached_all = set()
        for i in range(0, len(valid), 45):
            chunk = valid[i:i + 45]
            try:
                async with self.session.get(
                    f"{Config.TORBOX_BASE}/torrents/checkcached",
                    headers=self.headers,
                    params={"hash": ",".join(chunk), "format": "list"},
                    timeout=12
                ) as r:
                    d = await r.json()
                    if d.get("success") and isinstance(d.get("data"), list):
                        cached_all.update(x.get("hash", "").lower() for x in d["data"])
            except Exception:
                pass
        return cached_all

    @staticmethod
    def _probe_media_streams(stream_url: str) -> Dict:
        result = {"subtitles": [], "audio_tracks": [], "duration": 0}
        if not shutil.which("ffprobe"):
            return result
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_format", "-show_streams",
            stream_url
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=18)
            if p.returncode != 0 or not p.stdout:
                return result
            info = json.loads(p.stdout)
            dur = float(info.get("format", {}).get("duration", 0) or 0)
            result["duration"] = dur

            sub_idx = 0
            aud_idx = 0
            for s in info.get("streams", []):
                ctype = s.get("codec_type", "")
                tags = s.get("tags", {})
                lang = tags.get("language", "und")
                title = tags.get("title", "")
                codec = s.get("codec_name", "")

                if ctype == "subtitle":
                    result["subtitles"].append({
                        "sub_index": sub_idx,
                        "lang": lang,
                        "title": title,
                        "codec": codec,
                        "label": f"{lang.upper()} — {title}" if title else lang.upper()
                    })
                    sub_idx += 1
                elif ctype == "audio":
                    ch = s.get("channels", 2)
                    lbl = f"{lang.upper()} ({codec.upper()} {ch}ch)"
                    if title:
                        lbl += f" — {title}"
                    result["audio_tracks"].append({
                        "audio_index": aud_idx,
                        "lang": lang,
                        "codec": codec,
                        "label": lbl
                    })
                    aud_idx += 1
            return result
        except Exception:
            return result

    @staticmethod
    def extract_embedded_srt(stream_url: str, sub_index: int) -> Optional[str]:
        if not shutil.which("ffmpeg"):
            return None
        cmd = [
            "ffmpeg", "-v", "quiet",
            "-i", stream_url,
            "-map", f"0:s:{sub_index}",
            "-f", "srt", "pipe:1"
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if p.returncode == 0 and len(p.stdout.strip()) > 60:
                return p.stdout
        except Exception:
            pass
        return None

    @staticmethod
    def _match_episode_files(videos: List[Dict], season: Optional[int], episode: Optional[int], allow_multi_pack: bool = False) -> List[Dict]:
        if season is None:
            return [max(videos, key=lambda x: x.get("size", 0))]

        s_pat = rf"S0?{season}"
        if allow_multi_pack:
            matched = [
                v for v in videos
                if re.search(rf"{s_pat}[\s._-]*E\d{{1,3}}", Path(v["name"]).name, flags=re.I)
            ]
            def _ep_num(v):
                m = re.search(r"E(\d{1,3})", Path(v["name"]).name, flags=re.I)
                return int(m.group(1)) if m else 999
            matched.sort(key=_ep_num)
            if len(matched) > 1:
                return matched

        if episode is not None:
            exact = [
                v for v in videos
                if re.search(rf"{s_pat}[\s._-]*E0?{episode}(?!\d)", Path(v["name"]).name, flags=re.I)
            ]
            if exact:
                return [max(exact, key=lambda x: x.get("size", 0))]

        return [max(videos, key=lambda x: x.get("size", 0))]

    async def inspect_and_resolve(
        self,
        item: Dict,
        season: Optional[int] = None,
        episode: Optional[int] = None,
        allow_multi_pack: bool = False,
        task_id: Optional[str] = None
    ) -> Dict:
        out = {
            "embedded_ar": item.get("meta_ar_hint", False),
            "embed_reason": item.get("meta_ar_reason") or "External Subtitles Ready",
            "direct_url": item.get("direct_url", ""),
            "filename": item.get("bh_filename", ""),
            "tracks_info": [],
            "audio_tracks": [],
            "duration": 0,
            "bundled_subs": [],
            "resolved_files": []
        }

        if out["direct_url"] and out["direct_url"].startswith("http") and not item.get("hash"):
            fname = out["filename"] or Path(out["direct_url"].split("?")[0]).name or "video.mkv"
            out["filename"] = fname
            out["resolved_files"] = [{
                "filename": fname,
                "direct_url": out["direct_url"],
                "episode_num": episode,
                "size_gb": 0
            }]
            probe = await asyncio.to_thread(self._probe_media_streams, out["direct_url"])
            out["tracks_info"] = probe["subtitles"]
            out["audio_tracks"] = probe["audio_tracks"]
            out["duration"] = probe["duration"]
            ar_tracks = [tr["label"] for tr in probe["subtitles"] if any(k in tr["label"].lower() for k in ["ara", "arabic"])]
            if ar_tracks:
                out["embedded_ar"] = True
                out["embed_reason"] = f"Embedded Track: {', '.join(ar_tracks)}"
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
                torrent_id = cr["data"].get("torrent_id")

            t_data = None
            for _ in range(120):
                async with self.session.get(f"{Config.TORBOX_BASE}/torrents/mylist", headers=self.headers, params={"id": torrent_id}, timeout=15) as r:
                    ml = await r.json()
                    td = ml.get("data")
                    if isinstance(td, list) and td:
                        td = td[0]
                    if td and td.get("download_present"):
                        t_data = td
                        break
                    if td and task_id and task_id in TASK_STATE:
                        prog = round(td.get("progress", 0) * 100, 1)
                        TASK_STATE[task_id]["status"] = f"TorBox Cloud Caching: {prog}%"
                await asyncio.sleep(2.5)

            if not t_data:
                return out

            files = t_data.get("files", [])
            sidecars = [
                f for f in files
                if Path(f["name"]).suffix.lower() in {".srt", ".ass", ".vtt"}
            ]
            for sc in sidecars:
                params = {
                    "token": Config.TORBOX_API_KEY,
                    "torrent_id": torrent_id,
                    "file_id": sc["id"],
                    "zip_link": "false"
                }
                async with self.session.get(f"{Config.TORBOX_BASE}/torrents/requestdl", headers=self.headers, params=params, timeout=10) as rdl:
                    dl_j = await rdl.json()
                    if dl_j.get("success"):
                        out["bundled_subs"].append({
                            "name": Path(sc["name"]).name,
                            "url": dl_j["data"]
                        })

            videos = [
                f for f in files
                if Path(f["name"]).suffix.lower() in {".mkv", ".mp4", ".avi", ".mov"}
                and "sample" not in Path(f["name"]).name.lower()
            ]
            if not videos:
                return out

            target_videos = self._match_episode_files(videos, season, episode, allow_multi_pack)
            resolved_list = []

            for vid in target_videos:
                fname = Path(vid["name"]).name
                ep_m = re.search(r"S\d{1,2}E(\d{1,3})", fname, flags=re.I)
                ep_num = int(ep_m.group(1)) if ep_m else episode

                params = {
                    "token": Config.TORBOX_API_KEY,
                    "torrent_id": torrent_id,
                    "file_id": vid["id"],
                    "zip_link": "false"
                }
                dl_url = ""
                async with self.session.get(f"{Config.TORBOX_BASE}/torrents/requestdl", headers=self.headers, params=params, timeout=15) as rdl:
                    dl_j = await rdl.json()
                    if dl_j.get("success"):
                        dl_url = dl_j["data"]

                resolved_list.append({
                    "filename": fname,
                    "direct_url": dl_url,
                    "episode_num": ep_num,
                    "size_gb": round(vid.get("size", 0) / (1024**3), 2)
                })

            out["resolved_files"] = resolved_list
            first = resolved_list[0]
            out["filename"] = first["filename"]
            out["direct_url"] = first["direct_url"]

            if first["direct_url"]:
                probe = await asyncio.to_thread(self._probe_media_streams, first["direct_url"])
                out["tracks_info"] = probe["subtitles"]
                out["audio_tracks"] = probe["audio_tracks"]
                out["duration"] = probe["duration"]
                ar_tracks = [tr["label"] for tr in probe["subtitles"] if any(k in tr["label"].lower() for k in ["ara", "arabic"])]
                if ar_tracks:
                    out["embedded_ar"] = True
                    out["embed_reason"] = f"Embedded Track: {', '.join(ar_tracks)}"
                elif item.get("meta_ar_hint"):
                    out["embedded_ar"] = True
                    out["embed_reason"] = item.get("meta_ar_reason") or "Verified via Addon Tag"

        except Exception:
            pass
        return out


# ==========================================
# 6. Subdl + Subsource Search, Sync & Catbox Upload Engine
# ==========================================
class SubdlSubsourceSyncEngine:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    @staticmethod
    def repair_arabic_encoding(raw: bytes) -> str:
        for enc in ("utf-8-sig", "utf-8", "cp1256", "iso-8859-6"):
            try:
                return raw.decode(enc).replace("\r\n", "\n")
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    @staticmethod
    def srt_to_vtt(srt_text: str) -> str:
        txt = srt_text.replace("\r\n", "\n").strip()
        if txt.startswith("WEBVTT"):
            return txt
        txt = re.sub(r"(\d{2}:\d{2}:\d{2}),(\d{3})", r"\1.\2", txt)
        return "WEBVTT\n\n" + txt + "\n"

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
    def shift_srt_text(cls, srt_text: str, offset_ms: int, scale: float = 1.0) -> str:
        pat = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")

        def _repl(m):
            h, mi, s, ms = map(int, m.groups())
            orig = (h * 3600 + mi * 60 + s) * 1000 + ms
            return cls._ms_to_ts((orig * scale) + offset_ms)

        return pat.sub(_repl, srt_text)

    @classmethod
    def fast_sync_text(cls, ar_text: str, en_ref_text: str) -> Tuple[str, str]:
        """
        Matches Arabic subtitle timestamps to an English reference (Embedded or Subdl).
        Returns (synced_srt_text, sync_note).
        """
        ar_blocks = cls.parse_srt_ms(ar_text)
        en_blocks = cls.parse_srt_ms(en_ref_text)
        if len(ar_blocks) < 5 or len(en_blocks) < 5:
            return ar_text, "Raw timestamps kept"

        spam = (
            "subdl", "subsource", "opensubtitles", "subscene",
            "ترجمة", "تعديل", "مزامنة", "تقديم", "www.", "http", "@"
        )
        valid_ar = [b for b in ar_blocks if not any(k in b[2].lower() for k in spam)] or ar_blocks
        valid_en = [b for b in en_blocks if not any(k in b[2].lower() for k in spam)] or en_blocks

        ar_start = valid_ar[min(2, len(valid_ar) - 1)][0]
        ar_end = valid_ar[max(0, len(valid_ar) - 3)][0]
        en_start = valid_en[min(2, len(valid_en) - 1)][0]
        en_end = valid_en[max(0, len(valid_en) - 3)][0]

        scale = 1.0
        if (ar_end - ar_start) > 60000 and (en_end - en_start) > 60000:
            ratio = (en_end - en_start) / (ar_end - ar_start)
            if 0.93 <= ratio <= 1.07 and abs(ratio - 1.0) > 0.0015:
                scale = ratio

        offset = int(round(en_start - (ar_start * scale)))
        if abs(offset) > 100 or scale != 1.0:
            synced = cls.shift_srt_text(ar_text, offset_ms=offset, scale=scale)
            return synced, f"Synced ({offset:+d}ms, {scale:.4f}x)"
        return ar_text, "Already in sync"

    async def upload_to_catbox(self, srt_text: str, filename: str = "arabic_synced.srt") -> Optional[str]:
        """Uploads the synced SRT file directly to catbox.moe and returns the permanent .srt URL."""
        try:
            form = aiohttp.FormData()
            form.add_field("reqtype", "fileupload")
            form.add_field(
                "fileToUpload",
                srt_text.encode("utf-8"),
                filename=filename,
                content_type="application/x-subrip"
            )
            async with self.session.post("https://catbox.moe/user/api.php", data=form, timeout=18) as r:
                if r.status == 200:
                    url = (await r.text()).strip()
                    if url.startswith("http"):
                        return url
        except Exception:
            pass
        return None

    async def search_subdl(self, imdb_id: str, lang: str, season: Optional[int], episode: Optional[int]) -> List[Dict]:
        params = {
            "api_key": Config.SUBDL_API_KEY,
            "imdb_id": imdb_id,
            "languages": lang.upper(),
            "subs_per_page": 30
        }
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
                "https://api.subsource.net/api/searchMovie",
                headers=headers,
                json={"query": imdb_id or title},
                timeout=Config.TIMEOUT
            ) as r:
                sd = await r.json()
                found = sd.get("found", [])
                if not found:
                    return []
                link_name = found[0].get("linkName")

            payload = {"movieName": link_name, "langs": [t_lang]}
            if season is not None:
                payload["season"] = f"season-{season}"

            async with self.session.post("https://api.subsource.net/api/getMovie", headers=headers, json=payload, timeout=Config.TIMEOUT) as r:
                md = await r.json()
                out = []
                for s in md.get("subs", []):
                    rel = s.get("releaseName", "")
                    if episode is not None:
                        ep_m = re.search(r"[Ss](\d{1,2})[Ee](\d{1,3})", rel)
                        if ep_m and (int(ep_m.group(1)) != season or int(ep_m.group(2)) != episode):
                            continue
                    out.append({
                        "provider": "Subsource",
                        "lang": lang,
                        "release": rel,
                        "sub_id": s.get("subId"),
                        "movie": link_name,
                        "t_lang": t_lang
                    })
                return out
        except Exception:
            return []

    async def download_subtitle_text(self, sub: Dict, target_episode: Optional[int] = None) -> Optional[str]:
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
                        return self.repair_arabic_encoding(await r.read())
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
                    ep_matches = [
                        n for n in srts
                        if re.search(rf"E0?{target_episode}(?!\d)", Path(n).name, flags=re.I)
                    ]
                    if ep_matches:
                        return self.repair_arabic_encoding(zf.read(ep_matches[0]))
                return self.repair_arabic_encoding(zf.read(srts[0]))
        except zipfile.BadZipFile:
            return self.repair_arabic_encoding(zbytes)

    @staticmethod
    def _score_release_match(sub_release: str, release_group: str, video_filename: str, provider: str = "") -> int:
        sc = 10 if provider == "Subsource" else 6
        rel_up = (sub_release or "").upper()
        vid_up = (video_filename or "").upper()

        if release_group and release_group.upper() in rel_up:
            sc += 120

        for tag in ["WEB-DL", "WEBRIP", "BLURAY", "BLU-RAY", "REMUX", "HDTV", "BDRIP"]:
            norm = "BLURAY" if tag == "BLU-RAY" else tag
            if norm in vid_up and (tag in rel_up or norm in rel_up):
                sc += 35

        for q in ["2160P", "1080P", "720P"]:
            if q in vid_up and q in rel_up:
                sc += 15

        return sc

    async def _finalize_and_host(self, srt_text: str, prefix: str, video_filename: str, label_prefix: str) -> Tuple[str, Optional[str], str]:
        cid = f"{prefix}_{int(asyncio.get_event_loop().time() * 1000)}"
        Config.SUBS_DIR.mkdir(parents=True, exist_ok=True)
        (Config.SUBS_DIR / f"{cid}.srt").write_text(srt_text, encoding="utf-8")
        SUB_CATALOG_CACHE[cid] = {"kind": "ready", "srt_text": srt_text}

        clean_stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(video_filename or cid).stem)[:45]
        catbox_url = await self.upload_to_catbox(srt_text, f"{clean_stem}_ar.srt")
        status = f"{label_prefix} · Catbox Hosted" if catbox_url else label_prefix
        return cid, catbox_url, status

    async def prepare_best_arabic_subtitle(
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
    ) -> Tuple[Optional[str], Optional[str], str]:
        """
        1. Checks embedded Arabic subtitle track first.
        2. Checks bundled torrent Arabic subtitle files.
        3. Fetches Arabic subtitles from Subdl & Subsource, syncs timestamps against
           embedded English track or Subdl English reference, and uploads to catbox.moe.
        Returns (sub_id, catbox_url, status_description).
        """
        text_codecs = ("subrip", "ass", "ssa", "mov_text", "webvtt", "text")

        # 1) فحص الترجمة العربية المدمجة في الفيديو أولاً
        emb_ar_tracks = [
            tr for tr in tracks_info
            if tr.get("codec") in text_codecs
            and any(k in (tr.get("lang", "") + " " + tr.get("title", "")).lower() for k in ["ara", "arabic", "عرب"])
        ]
        if emb_ar_tracks and stream_url:
            chosen_tr = emb_ar_tracks[0]
            extracted_ar = await asyncio.to_thread(
                TorBoxVerifier.extract_embedded_srt, stream_url, chosen_tr["sub_index"]
            )
            if extracted_ar:
                return await self._finalize_and_host(
                    extracted_ar, "ar_emb", video_filename, f"🇸🇦 Embedded Track ({chosen_tr['label']})"
                )

        # 2) فحص ملفات الترجمة المرفقة داخل التورنت نفسه
        for b in bundled_subs:
            if any(k in b["name"].lower() for k in ["arab", "ara", ".ar.", "_ar."]):
                dl_txt = await self.download_subtitle_text(
                    {"provider": "TorBoxBundled", "url": b["url"], "release": b["name"]},
                    episode
                )
                if dl_txt:
                    return await self._finalize_and_host(
                        dl_txt, "ar_bnd", video_filename, f"🇸🇦 Torrent Sub ({b['name']})"
                    )

        # 3) عدم وجود ترجمة مدمجة -> التوجه إلى Subdl و Subsource
        if not imdb_id:
            return None, None, "No IMDb ID available for external subtitle search"

        ar_subdl, ar_subsrc, en_subdl = await asyncio.gather(
            self.search_subdl(imdb_id, "ar", season, episode),
            self.search_subsource(imdb_id, title, "ar", season, episode),
            self.search_subdl(imdb_id, "en", season, episode),
        )

        ar_candidates = ar_subdl + ar_subsrc
        if not ar_candidates:
            return None, None, "No Arabic subtitles found on Subdl or Subsource"

        ar_candidates.sort(
            key=lambda s: self._score_release_match(s.get("release", ""), release_group, video_filename, s["provider"]),
            reverse=True
        )

        best_ar_text = None
        best_ar_meta = None
        for cand in ar_candidates[:5]:
            txt = await self.download_subtitle_text(cand, episode)
            if txt and len(txt.strip()) > 60:
                best_ar_text = txt
                best_ar_meta = cand
                break

        if not best_ar_text or not best_ar_meta:
            return None, None, "Failed to download Arabic subtitle from Subdl/Subsource"

        # 4) جلب المرجع الأجنبي للمزامنة (أولاً من الترجمة المدمجة، وإلا من Subdl)
        en_ref_text = None
        ref_source_label = ""

        emb_en_tracks = [
            tr for tr in tracks_info
            if tr.get("codec") in text_codecs
            and any(k in (tr.get("lang", "") + " " + tr.get("title", "")).lower() for k in ["eng", "english"])
        ]
        if not emb_en_tracks:
            emb_en_tracks = [tr for tr in tracks_info if tr.get("codec") in text_codecs]

        if emb_en_tracks and stream_url:
            en_ref_text = await asyncio.to_thread(
                TorBoxVerifier.extract_embedded_srt, stream_url, emb_en_tracks[0]["sub_index"]
            )
            if en_ref_text:
                ref_source_label = f"Embedded {emb_en_tracks[0]['lang'].upper()}"

        if not en_ref_text and en_subdl:
            en_subdl.sort(
                key=lambda s: self._score_release_match(s.get("release", ""), release_group, video_filename, "Subdl"),
                reverse=True
            )
            for en_cand in en_subdl[:3]:
                en_txt = await self.download_subtitle_text(en_cand, episode)
                if en_txt and len(en_txt.strip()) > 60:
                    en_ref_text = en_txt
                    ref_source_label = f"Subdl EN ({en_cand['release'][:25]})"
                    break

        sync_note = "Exact Release Match"
        if en_ref_text:
            best_ar_text, sync_note = self.fast_sync_text(best_ar_text, en_ref_text)
            sync_note = f"{sync_note} via {ref_source_label}"

        label_prefix = f"🇸🇦 [{best_ar_meta['provider']}] {best_ar_meta['release'][:34]} · {sync_note}"
        return await self._finalize_and_host(best_ar_text, "ar_sync", video_filename, label_prefix)


# ==========================================
# 7. Web REST API + Audio-Compatible Stream Proxy
# ==========================================
routes = web.RouteTableDef()


@routes.get("/")
async def serve_index(request: web.Request):
    html_path = resource_path("index.html")
    if not html_path.exists():
        return web.Response(text="index.html not found", status=404)
    return web.FileResponse(html_path)


@routes.get("/api/settings")
async def api_get_settings(request: web.Request):
    return web.json_response(Config.to_dict())


@routes.post("/api/settings")
async def api_save_settings(request: web.Request):
    body = await request.json()
    Config.save(body)
    return web.json_response({"ok": True, "settings": Config.to_dict()})


@routes.get("/api/home")
async def api_home(request: web.Request):
    catalog: CatalogEngine = request.app["catalog"]
    return web.json_response(await catalog.get_home_feed())


@routes.get("/api/search")
async def api_search(request: web.Request):
    q = request.query.get("q", "").strip()
    if not q:
        return web.json_response({"results": []})
    catalog: CatalogEngine = request.app["catalog"]
    return web.json_response({"results": await catalog.search_titles(q)})


@routes.get("/api/details")
async def api_details(request: web.Request):
    mtype = request.query.get("type", "movie")
    tmdb_id = request.query.get("tmdb_id")
    imdb_id = request.query.get("imdb_id")
    catalog: CatalogEngine = request.app["catalog"]
    details = await catalog.get_media_details(
        mtype,
        int(tmdb_id) if (tmdb_id and tmdb_id.isdigit()) else None,
        imdb_id or None
    )
    return web.json_response(details)


@routes.get("/api/streams")
async def api_streams(request: web.Request):
    mtype = request.query.get("type", "movie")
    stremio_id = request.query.get("stremio_id", "")
    if not stremio_id:
        return web.json_response({"streams": []})

    stremio_engine: StremioPrismEngine = request.app["stremio"]
    verifier: TorBoxVerifier = request.app["verifier"]
    session: aiohttp.ClientSession = request.app["session"]

    streams = await stremio_engine.fetch_all_streams(session, mtype, stremio_id)
    cached_hashes = await verifier.check_cached_batch([s["hash"] for s in streams])

    for s in streams:
        s["is_cached"] = (s["hash"] in cached_hashes) or bool(s["direct_url"])

    streams.sort(
        key=lambda x: (x["meta_ar_hint"], x["is_cached"], x["via_aiostreams"]),
        reverse=True
    )
    return web.json_response({"streams": streams})


@routes.get("/api/stream_proxy")
async def api_stream_proxy(request: web.Request):
    video_url = request.query.get("url", "").strip()
    start_sec = float(request.query.get("start", "0") or 0)
    audio_idx = int(request.query.get("audio", "0") or 0)

    if not video_url:
        return web.Response(text="Missing URL", status=400)

    if not shutil.which("ffmpeg"):
        raise web.HTTPFound(video_url)

    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if start_sec > 0.5:
        cmd += ["-ss", f"{start_sec:.2f}"]

    cmd += [
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5",
        "-i", video_url,
        "-map", "0:v:0",
        "-map", f"0:a:{audio_idx}?",
        "-c:v", "copy",
        "-c:a", "aac",
        "-ac", "2",
        "-b:a", "192k",
        "-movflags", "frag_keyframe+empty_moov+default_base_moof",
        "-f", "mp4",
        "pipe:1"
    ]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL
    )

    resp = web.StreamResponse(
        status=200,
        headers={
            "Content-Type": "video/mp4",
            "Cache-Control": "no-cache",
            "Access-Control-Allow-Origin": "*"
        }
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


@routes.get("/api/sub_vtt/{sub_id}")
async def api_serve_sub_vtt(request: web.Request):
    sub_id = re.sub(r"[^A-Za-z0-9_.-]", "", request.match_info["sub_id"])
    fmt = request.query.get("fmt", "vtt").lower()
    sub_engine: SubdlSubsourceSyncEngine = request.app["sub_engine"]
    cached_srt_path = Config.SUBS_DIR / f"{sub_id}.srt"

    try:
        srt_text = ""
        if cached_srt_path.exists():
            srt_text = cached_srt_path.read_text(encoding="utf-8", errors="replace")
        else:
            entry = SUB_CATALOG_CACHE.get(sub_id)
            if entry and entry.get("srt_text"):
                srt_text = entry["srt_text"]
                Config.SUBS_DIR.mkdir(parents=True, exist_ok=True)
                cached_srt_path.write_text(srt_text, encoding="utf-8")

        if not srt_text.strip():
            return web.Response(
                text="Subtitle not found in local fallback cache.",
                content_type="text/plain; charset=utf-8",
                status=404
            )

        if fmt == "srt":
            return web.Response(
                text=srt_text,
                content_type="text/plain; charset=utf-8",
                headers={
                    "Content-Disposition": f'attachment; filename="{sub_id}.srt"',
                    "Access-Control-Allow-Origin": "*"
                }
            )

        vtt_text = sub_engine.srt_to_vtt(srt_text)
        return web.Response(
            text=vtt_text,
            content_type="text/vtt; charset=utf-8",
            headers={"Access-Control-Allow-Origin": "*"}
        )
    except Exception as e:
        return web.Response(text=f"Subtitle error: {e}", content_type="text/plain; charset=utf-8", status=500)


@routes.get("/api/vlc_playlist")
async def api_vlc_playlist(request: web.Request):
    video_url = request.query.get("url", "").strip()
    title = request.query.get("title", "Velo Stream").strip()
    sub_url = request.query.get("sub", "").strip()
    if not video_url:
        return web.Response(text="Missing URL", status=400)

    lines = ["#EXTM3U", f"#EXTINF:-1,{title}"]
    if sub_url:
        lines.append(f"#EXTVLCOPT:sub-file={sub_url}")
    lines.append(video_url)
    m3u_content = "\n".join(lines) + "\n"

    return web.Response(
        text=m3u_content,
        content_type="audio/x-mpegurl",
        headers={"Content-Disposition": 'attachment; filename="play_in_vlc.m3u"'}
    )


@routes.post("/api/action")
async def api_action(request: web.Request):
    body = await request.json()
    action = body.get("action", "play")
    media = body.get("media", {})
    stream = body.get("stream", {})
    season = body.get("season")
    episode = body.get("episode")
    episodes_list = body.get("episodes_list", [])

    verifier: TorBoxVerifier = request.app["verifier"]
    sub_engine: SubdlSubsourceSyncEngine = request.app["sub_engine"]
    stremio_engine: StremioPrismEngine = request.app["stremio"]
    session: aiohttp.ClientSession = request.app["session"]

    base_origin = f"{request.scheme}://{request.host}"
    task_id = f"task_{int(asyncio.get_event_loop().time() * 1000)}"
    TASK_STATE[task_id] = {
        "id": task_id,
        "title": f"{media.get('title', 'Media')}",
        "action": action,
        "done": False,
        "progress": 15,
        "status": "Resolving stream via TorBox...",
        "error": None,
        "items": [],
        "sub_url": None,
        "sub_status": ""
    }

    async def _run_job():
        try:
            if action == "full_season" and media.get("type") == "series" and episodes_list:
                total_eps = len(episodes_list)
                generated_items = []

                for idx, ep_obj in enumerate(episodes_list):
                    ep_num = ep_obj["episode"]
                    ep_code = f"S{int(season):02d}E{int(ep_num):02d}"
                    TASK_STATE[task_id]["progress"] = int(((idx + 1) / total_eps) * 90)
                    TASK_STATE[task_id]["status"] = f"[{idx+1}/{total_eps}] Resolving, Syncing & Uploading {ep_code}..."

                    if idx == 0:
                        ep_stream = stream
                    else:
                        ep_sid = f"{media['imdb_id']}:{season}:{ep_num}"
                        cands = await stremio_engine.fetch_all_streams(session, "series", ep_sid)
                        if not cands:
                            continue
                        c_cached = await verifier.check_cached_batch([c["hash"] for c in cands])
                        cands.sort(
                            key=lambda c: ReleaseAnalyzer.score_similarity(
                                c, stream, (c["hash"] in c_cached) or bool(c["direct_url"])
                            ),
                            reverse=True
                        )
                        ep_stream = cands[0]

                    res = await verifier.inspect_and_resolve(
                        ep_stream, season=int(season), episode=int(ep_num), allow_multi_pack=True, task_id=task_id
                    )
                    r_files = res.get("resolved_files", [])
                    if not r_files and res.get("direct_url"):
                        r_files = [{
                            "filename": f"{media['title']}.{ep_code}.mkv",
                            "direct_url": res["direct_url"],
                            "episode_num": ep_num
                        }]
                    if not r_files:
                        continue

                    target_list = r_files if (idx == 0 and len(r_files) > 1) else [r_files[0]]
                    for tf in target_list:
                        curr_ep = tf.get("episode_num") or ep_num
                        curr_code = f"S{int(season):02d}E{int(curr_ep):02d}"
                        sub_id, catbox_url, _ = await sub_engine.prepare_best_arabic_subtitle(
                            imdb_id=media.get("imdb_id", ""),
                            title=media.get("title", ""),
                            release_group=ep_stream.get("release_group", ""),
                            video_filename=tf["filename"],
                            stream_url=tf["direct_url"],
                            tracks_info=res.get("tracks_info", []) if len(target_list) == 1 else [],
                            bundled_subs=res.get("bundled_subs", []),
                            season=int(season),
                            episode=int(curr_ep)
                        )
                        final_sub_url = catbox_url or (f"{base_origin}/api/sub_vtt/{sub_id}?fmt=srt" if sub_id else None)
                        generated_items.append({
                            "label": f"{curr_code} — {tf['filename']}",
                            "direct_url": tf["direct_url"],
                            "sub_url": final_sub_url
                        })

                    if idx == 0 and len(r_files) > 1:
                        break

                TASK_STATE[task_id]["items"] = generated_items
                TASK_STATE[task_id]["progress"] = 100
                TASK_STATE[task_id]["status"] = f"Ready! Generated {len(generated_items)} synced episode links."
                TASK_STATE[task_id]["done"] = True
                return

            res = await verifier.inspect_and_resolve(
                stream,
                season=int(season) if season else None,
                episode=int(episode) if episode else None,
                allow_multi_pack=False,
                task_id=task_id
            )
            r_files = res.get("resolved_files", [])
            if not r_files and res.get("direct_url"):
                r_files = [{
                    "filename": res["filename"] or f"{media.get('title', 'video')}.mkv",
                    "direct_url": res["direct_url"]
                }]

            if not r_files or not r_files[0].get("direct_url"):
                TASK_STATE[task_id]["error"] = "Could not resolve direct playable URL from TorBox. Check your TorBox API key in Settings."
                TASK_STATE[task_id]["done"] = True
                return

            tf = r_files[0]
            direct_url = tf["direct_url"]
            fname = tf["filename"]

            TASK_STATE[task_id]["progress"] = 75
            TASK_STATE[task_id]["status"] = "Syncing Arabic Subtitle & Uploading to Catbox.moe..."

            sub_id, catbox_url, sub_status = await sub_engine.prepare_best_arabic_subtitle(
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

            final_sub_url = catbox_url or (f"{base_origin}/api/sub_vtt/{sub_id}?fmt=srt" if sub_id else None)

            TASK_STATE[task_id]["direct_url"] = direct_url
            TASK_STATE[task_id]["filename"] = fname
            TASK_STATE[task_id]["sub_url"] = final_sub_url
            TASK_STATE[task_id]["sub_status"] = sub_status
            TASK_STATE[task_id]["progress"] = 100
            TASK_STATE[task_id]["status"] = f"Ready! {sub_status}"
            TASK_STATE[task_id]["done"] = True

        except Exception as e:
            TASK_STATE[task_id]["error"] = str(e)
            TASK_STATE[task_id]["done"] = True

    asyncio.create_task(_run_job())
    return web.json_response({"task_id": task_id})


@routes.get("/api/task/{task_id}")
async def api_task_status(request: web.Request):
    tid = request.match_info["task_id"]
    return web.json_response(TASK_STATE.get(tid, {"done": True, "error": "Unknown task"}))


# ==========================================
# 8. Server Startup
# ==========================================
async def on_startup(app: web.Application):
    app["session"] = aiohttp.ClientSession(headers={"User-Agent": "Stremio/4.4.168 (VeloWeb/2.2)"})
    app["catalog"] = CatalogEngine(app["session"])
    app["stremio"] = StremioPrismEngine()
    app["verifier"] = TorBoxVerifier(app["session"])
    app["sub_engine"] = SubdlSubsourceSyncEngine(app["session"])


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
