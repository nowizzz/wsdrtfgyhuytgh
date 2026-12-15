#!/usr/bin/env python3
import asyncio
import os
import re
import io
import json
import time
import base64
import shutil
import zipfile
import subprocess
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from urllib.parse import quote

import aiohttp
from aiohttp import web


# ==========================================
# Configuration
# ==========================================
class Config:
    TMDB_API_KEY = os.getenv("TMDB_API_KEY", "469319d40d7d68c0ffb1bba6b6d11e1f")
    TORBOX_API_KEY = os.getenv("TORBOX_API_KEY", "9028206e-2394-4bdd-b198-a6422e0739b9")
    SUBDL_API_KEY = os.getenv("SUBDL_API_KEY", "subdl_JEyS54oZ8FhcRX6mhr1Az09lXUoz-ju4tt8UzNstMCI")
    SUBSOURCE_API_KEY = os.getenv("SUBSOURCE_API_KEY", "sk_3f9fe25d05a2ac93b43e07fc6905241de02ca245b40d6d22a0c2f42563d39c6a")

    AIOSTREAMS_MANIFEST_URL = os.getenv(
        "AIOSTREAMS_MANIFEST_URL",
        "https://aiostreams.fortheweak.cloud/stremio/ed6de9cb-092e-4995-8c4a-21908fa81dfd/eyJpIjoiMmpaRFpkUjBXa2FSeTdxRU9TSnQvQT09IiwiZSI6IlE4blpuRDFpQkpVYTdVMDlVeHJJM1gxSnNuL1djdnl3cTB2RjBSL0pBalk9IiwidCI6ImEifQ/manifest.json"
    )
    AIOSTREAMS_BASE = AIOSTREAMS_MANIFEST_URL.replace("/manifest.json", "").rstrip("/")

    SUBSOURCE_ADDON_BASE = "https://subsource.strem.top/c2tfM2Y5ZmUyNWQwNWEyYWM5M2I0M2UwN2ZjNjkwNTI0MWRlMDJjYTI0NWI0MGQ2ZDIyYTBjMmY0MjU2M2QzOWM2YS9hcmFiaWMvaGlJbmNsdWRlL3R5cGU6MC8"
    SUBSOURCE_EN_ADDON_BASE = "https://subsource.strem.top/c2tfM2Y5ZmUyNWQwNWEyYWM5M2I0M2UwN2ZjNjkwNTI0MWRlMDJjYTI0NWI0MGQ2ZDIyYTBjMmY0MjU2M2QzOWM2YS9lbmdsaXNoL2hpSW5jbHVkZS90eXBlOjAv"
    SUBDL_ADDON_BASE = "https://subdl.strem.top/c3ViZGxfSkV5UzU0b1o4RmhjUlg2bWhyMUF6MDlsWFVvei1qdTR0dDhVek5zdE1DSS9BUi9oaUluY2x1ZGUv"
    SUBDL_EN_ADDON_BASE = "https://subdl.strem.top/c3ViZGxfSkV5UzU0b1o4RmhjUlg2bWhyMUF6MDlsWFVvei1qdTR0dDhVek5zdE1DSS9FTi9oaUluY2x1ZGUv"
    OPENSUBS_ADDON_BASE = "https://opensubtitles-v3.strem.io"
    CATBOX_API_URL = "https://catbox.moe/user/api.php"

    TMDB_BASE = "https://api.themoviedb.org/3"
    CINEMETA_BASE = "https://v3-cinemeta.strem.io"
    TORBOX_BASE = "https://api.torbox.app/v1/api"

    TORRENTIO_BASE = "https://torrentio.strem.fun"
    COMET_BASE = "https://comet.elfhosted.com"
    MEDIAFUSION_BASE = "https://mediafusion.elfhosted.com"
    STREAMTHRU_BASE = "https://streamthru.elfhosted.com"

    TIMEOUT = 20


# ==========================================
# Release Analyzer
# ==========================================
class ReleaseAnalyzer:
    @staticmethod
    def detect_quality(text: str) -> str:
        t = text.upper()
        if "2160P" in t or "4K" in t or "UHD" in t:
            return "4K (2160p)"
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
        clean = re.sub(r"\.(mkv|mp4|avi|srt|ass|vtt)$", "", text, flags=re.I)
        m = re.search(r"-([A-Za-z0-9]+)(?:\[.*\])?$", clean.strip())
        if m:
            grp = m.group(1).upper()
            if grp not in {"MKV", "MP4", "X264", "X265", "HEVC", "AAC", "DDP5", "ATMOS"}:
                return grp
        b = re.search(r"\[(YTS|RARBG|EZTV|TGx|PSA|QxR|FLUX|NTb|SPARKS|BTM|OEP|FraMeSToR|CMRG|TEPES|Kitsune|SubsPlease)\]", text, flags=re.I)
        return b.group(1).upper() if b else ""


# ==========================================
# Catalog Engine (TMDB + Cinemeta)
# ==========================================
class CatalogEngine:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    async def search_titles(self, query: str) -> List[Dict]:
        results = []
        seen_ids = set()

        tmdb_url = f"{Config.TMDB_BASE}/search/multi"
        params = {"api_key": Config.TMDB_API_KEY, "query": query, "language": "en-US"}
        try:
            async with self.session.get(tmdb_url, params=params, timeout=Config.TIMEOUT) as r:
                data = await r.json()
                for item in data.get("results", []):
                    mtype = item.get("media_type")
                    if mtype not in ("movie", "tv"):
                        continue
                    tmdb_id = item["id"]
                    ext_url = f"{Config.TMDB_BASE}/{mtype}/{tmdb_id}/external_ids"
                    async with self.session.get(ext_url, params={"api_key": Config.TMDB_API_KEY}, timeout=10) as er:
                        ext_data = await er.json()
                        imdb_id = ext_data.get("imdb_id")

                    if not imdb_id or imdb_id in seen_ids:
                        continue
                    seen_ids.add(imdb_id)

                    title = item.get("title") or item.get("name")
                    date = item.get("release_date") or item.get("first_air_date") or ""
                    year = date[:4] if date else "N/A"
                    overview = (item.get("overview") or "")[:140]
                    results.append({
                        "type": "series" if mtype == "tv" else "movie",
                        "tmdb_id": tmdb_id,
                        "imdb_id": imdb_id,
                        "title": title,
                        "year": year,
                        "overview": overview
                    })
        except Exception:
            pass

        for c_type in ("movie", "series"):
            c_url = f"{Config.CINEMETA_BASE}/catalog/{c_type}/top/search={quote(query)}.json"
            try:
                async with self.session.get(c_url, timeout=10) as r:
                    cdata = await r.json()
                    for m in cdata.get("metas", [])[:5]:
                        imdb_id = m.get("imdb_id") or m.get("id")
                        if not imdb_id or not imdb_id.startswith("tt") or imdb_id in seen_ids:
                            continue
                        seen_ids.add(imdb_id)
                        results.append({
                            "type": c_type,
                            "tmdb_id": None,
                            "imdb_id": imdb_id,
                            "title": m.get("name", query),
                            "year": str(m.get("releaseInfo", "N/A"))[:4],
                            "overview": (m.get("description") or "")[:140]
                        })
            except Exception:
                pass

        return results[:12]

    async def get_seasons(self, imdb_id: str, tmdb_id: Optional[str] = None) -> Dict[int, List[Dict]]:
        seasons_map: Dict[int, List[Dict]] = {}
        if tmdb_id and str(tmdb_id).isdigit():
            tv_url = f"{Config.TMDB_BASE}/tv/{tmdb_id}"
            try:
                async with self.session.get(tv_url, params={"api_key": Config.TMDB_API_KEY}, timeout=Config.TIMEOUT) as r:
                    tv_data = await r.json()
                    for s in tv_data.get("seasons", []):
                        s_num = s.get("season_number", 0)
                        if s_num == 0:
                            continue
                        s_url = f"{Config.TMDB_BASE}/tv/{tmdb_id}/season/{s_num}"
                        async with self.session.get(s_url, params={"api_key": Config.TMDB_API_KEY}, timeout=10) as sr:
                            s_data = await sr.json()
                            eps = [
                                {
                                    "episode": ep["episode_number"],
                                    "name": ep.get("name", f"Episode {ep['episode_number']}")
                                }
                                for ep in s_data.get("episodes", [])
                            ]
                            if eps:
                                seasons_map[s_num] = eps
            except Exception:
                pass

        if not seasons_map:
            c_meta_url = f"{Config.CINEMETA_BASE}/meta/series/{imdb_id}.json"
            try:
                async with self.session.get(c_meta_url, timeout=Config.TIMEOUT) as r:
                    mdata = await r.json()
                    for v in mdata.get("meta", {}).get("videos", []):
                        s_num = v.get("season", 0)
                        e_num = v.get("episode", 0)
                        if s_num > 0 and e_num > 0:
                            seasons_map.setdefault(s_num, []).append({
                                "episode": e_num,
                                "name": v.get("title") or v.get("name") or f"Episode {e_num}"
                            })
            except Exception:
                pass

        return dict(sorted(seasons_map.items()))


# ==========================================
# Stream Aggregator
# ==========================================
class StreamAggregator:
    ARABIC_HINTS = [
        r"\barabic\b", r"\bara\b", r"\barab\b", r"\bmulti[\s._-]*sub",
        r"\bmulti[\s._-]*lang", r"\bhsub\b", r"\bhardcoded\b", r"\bsubbed\b",
        r"🇸🇦", r"🇦🇪", r"🇪🇬", r"🇰🇼", r"🇶🇦", r"🇯🇴", r"🇱🇧", r"🇲🇦"
    ]

    @staticmethod
    def strip_emojis(text: str) -> str:
        return re.sub(r'[^\w\s\.\-\(\)\[\]/:|+_,&@#%!?\'"]', '', text).strip()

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
    def detect_arabic_hint(cls, full_text: str) -> bool:
        for pat in cls.ARABIC_HINTS:
            if re.search(pat, full_text, flags=re.I):
                return True
        return False

    async def _query_endpoint(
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
                    h = self.extract_hash(s)
                    ar_flag = self.detect_arabic_hint(full_text)
                    qual = ReleaseAnalyzer.detect_quality(full_text)
                    bh_fname = s.get("behaviorHints", {}).get("filename", "")
                    combined_meta = f"{bh_fname} {raw_desc}"

                    clean_title = self.strip_emojis(raw_name.replace("\n", " ")) or source_label
                    clean_desc = self.strip_emojis(raw_desc.replace("\n", " | "))

                    out.append({
                        "addon": source_label,
                        "via_aiostreams": is_aiostreams,
                        "title": clean_title,
                        "description": clean_desc,
                        "quality": qual,
                        "source_type": ReleaseAnalyzer.detect_source_type(combined_meta),
                        "hash": h or "",
                        "direct_url": s.get("url", ""),
                        "bh_filename": bh_fname,
                        "meta_ar_hint": ar_flag,
                        "release_group": ReleaseAnalyzer.extract_release_group(combined_meta)
                    })
                return out
        except Exception:
            return []

    async def fetch_all_streams(self, session: aiohttp.ClientSession, media_type: str, stremio_id: str) -> List[Dict]:
        comet_cfg = base64.b64encode(json.dumps({
            "debridService": "torbox",
            "debridApiKey": Config.TORBOX_API_KEY,
            "Languages": ["Arabic", "English"]
        }).encode()).decode()

        streamthru_cfg = base64.b64encode(json.dumps({
            "stores": [{"c": "tb", "t": Config.TORBOX_API_KEY}]
        }).encode()).decode()

        endpoints = [
            ("AIOStreams", f"{Config.AIOSTREAMS_BASE}/stream/{media_type}/{stremio_id}.json", True),
            ("Torrentio", f"{Config.TORRENTIO_BASE}/torbox={Config.TORBOX_API_KEY}/stream/{media_type}/{stremio_id}.json", False),
            ("Comet", f"{Config.COMET_BASE}/{comet_cfg}/stream/{media_type}/{stremio_id}.json", False),
            ("MediaFusion", f"{Config.MEDIAFUSION_BASE}/stream/{media_type}/{stremio_id}.json", False),
            ("StreamThru", f"{Config.STREAMTHRU_BASE}/stremio/torz/{streamthru_cfg}/stream/{media_type}/{stremio_id}.json", False),
        ]

        groups = await asyncio.gather(*(
            self._query_endpoint(session, label, url, is_aio)
            for label, url, is_aio in endpoints
        ))

        merged: List[Dict] = []
        seen_keys = set()
        for g in groups:
            for item in g:
                dedup_key = f"{item['hash'] or item['direct_url'] or item['description'][:70]}"
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)
                merged.append(item)
        return merged


# ==========================================
# TorBox Stream Resolver & Full-File HTTP Subtitle Extractor
# ==========================================
class TorBoxResolver:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session
        self.headers = {"Authorization": f"Bearer {Config.TORBOX_API_KEY}"}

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
    def _probe_mkv_subtitles(stream_url: str) -> List[Dict]:
        if not shutil.which("ffprobe"):
            return []
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_streams", "-select_streams", "s",
            str(stream_url)
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if p.returncode != 0 or not p.stdout:
                return []
            info = json.loads(p.stdout)
            tracks = []
            for idx, s in enumerate(info.get("streams", [])):
                tags = s.get("tags", {})
                lang = tags.get("language", "und")
                title = tags.get("title", "")
                codec = s.get("codec_name", "")
                tracks.append({
                    "sub_index": idx,
                    "lang": lang,
                    "title": title,
                    "codec": codec,
                    "label": f"{lang} ({title})" if title else lang
                })
            return tracks
        except Exception:
            return []

    @staticmethod
    def extract_embedded_subtitle_srt(stream_url: str, sub_index: int) -> Optional[str]:
        """Extracts full subtitle stream over HTTP Range without truncating the ending."""
        if not shutil.which("ffmpeg"):
            return None
        cmd = [
            "ffmpeg", "-v", "quiet",
            "-reconnect", "1",
            "-reconnect_streamed", "1",
            "-reconnect_delay_max", "5",
            "-i", str(stream_url),
            "-map", f"0:s:{sub_index}",
            "-c:s", "srt",
            "-f", "srt", "pipe:1"
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            out = (p.stdout or "").strip()
            if p.returncode == 0 and len(out) > 100 and "-->" in out:
                return out
        except Exception:
            pass
        return None

    @staticmethod
    def _match_episode_file(videos: List[Dict], season: Optional[int], episode: Optional[int]) -> Dict:
        if season is None or episode is None:
            return max(videos, key=lambda x: x.get("size", 0))
        s_pat = rf"S0?{season}"
        exact = [
            v for v in videos
            if re.search(rf"{s_pat}[\s._-]*E0?{episode}(?!\d)", Path(v["name"]).name, flags=re.I)
        ]
        if exact:
            return max(exact, key=lambda x: x.get("size", 0))
        return max(videos, key=lambda x: x.get("size", 0))

    async def _request_torbox_file_url(self, torrent_id: int, file_id: int) -> str:
        params = {
            "token": Config.TORBOX_API_KEY,
            "torrent_id": torrent_id,
            "file_id": file_id,
            "zip_link": "false"
        }
        try:
            async with self.session.get(f"{Config.TORBOX_BASE}/torrents/requestdl", headers=self.headers, params=params, timeout=15) as rdl:
                dl_j = await rdl.json()
                if dl_j.get("success"):
                    return dl_j["data"]
        except Exception:
            pass
        return ""

    async def resolve_stream_only(
        self,
        item: Dict,
        season: Optional[int] = None,
        episode: Optional[int] = None,
        wait_uncached: bool = True
    ) -> Dict:
        out = {
            "stream_url": "",
            "filename": item.get("bh_filename", ""),
            "embedded_ar": item.get("meta_ar_hint", False),
            "embed_reason": "Checking tracks...",
            "tracks_info": [],
            "torbox_ar_sub_url": "",
            "torbox_foreign_sub_url": ""
        }

        if item.get("direct_url") and item["direct_url"].startswith("http") and not item.get("hash"):
            out["stream_url"] = item["direct_url"]
            out["filename"] = out["filename"] or Path(item["direct_url"].split("?")[0]).name or "stream.mkv"
            tracks = await asyncio.to_thread(self._probe_mkv_subtitles, out["stream_url"])
            out["tracks_info"] = tracks
            ar_tracks = [tr["label"] for tr in tracks if any(k in tr["label"].lower() for k in ["ara", "arabic"])]
            if ar_tracks:
                out["embedded_ar"] = True
                out["embed_reason"] = f"Embedded Arabic track: {', '.join(ar_tracks)}"
            else:
                out["embedded_ar"] = False
                out["embed_reason"] = "No embedded Arabic track"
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
            attempts = 30 if wait_uncached else 2
            for _ in range(attempts):
                async with self.session.get(f"{Config.TORBOX_BASE}/torrents/mylist", headers=self.headers, params={"id": torrent_id}, timeout=15) as r:
                    ml = await r.json()
                    td = ml.get("data")
                    if isinstance(td, list) and td:
                        td = td[0]
                    if td and td.get("download_present"):
                        t_data = td
                        break
                    if not wait_uncached:
                        return out
                await asyncio.sleep(2.5)

            if not t_data:
                return out

            files = t_data.get("files", [])
            sub_files = [f for f in files if Path(f["name"]).suffix.lower() in {".srt", ".ass", ".vtt"}]
            if episode is not None and season is not None:
                ep_subs = [
                    f for f in sub_files
                    if re.search(rf"S0?{season}[\s._-]*E0?{episode}(?!\d)", Path(f["name"]).name, flags=re.I)
                ]
                if ep_subs:
                    sub_files = ep_subs

            ar_sidecars = [f for f in sub_files if any(k in Path(f["name"]).name.lower() for k in ["arab", "ara", ".ar.", "_ar."])]
            foreign_sidecars = [f for f in sub_files if f not in ar_sidecars]
            foreign_sidecars.sort(
                key=lambda f: any(k in Path(f["name"]).name.lower() for k in ["eng", ".en.", "_en.", "english"]),
                reverse=True
            )

            if ar_sidecars:
                out["torbox_ar_sub_url"] = await self._request_torbox_file_url(torrent_id, ar_sidecars[0]["id"])
            if foreign_sidecars:
                out["torbox_foreign_sub_url"] = await self._request_torbox_file_url(torrent_id, foreign_sidecars[0]["id"])

            videos = [
                f for f in files
                if Path(f["name"]).suffix.lower() in {".mkv", ".mp4", ".avi", ".mov"}
                and "sample" not in Path(f["name"]).name.lower()
            ]
            if not videos:
                return out

            target_vid = self._match_episode_file(videos, season, episode)
            out["filename"] = Path(target_vid["name"]).name
            out["stream_url"] = await self._request_torbox_file_url(torrent_id, target_vid["id"])

            if out["stream_url"]:
                tracks = await asyncio.to_thread(self._probe_mkv_subtitles, out["stream_url"])
                out["tracks_info"] = tracks
                ar_tracks = [tr["label"] for tr in tracks if any(k in tr["label"].lower() for k in ["ara", "arabic"])]
                if ar_tracks:
                    out["embedded_ar"] = True
                    out["embed_reason"] = f"Embedded Arabic track in MKV: {', '.join(ar_tracks)}"
                elif out["torbox_ar_sub_url"]:
                    out["embedded_ar"] = True
                    out["embed_reason"] = "Bundled Arabic SRT found in release"
                else:
                    out["embedded_ar"] = False
                    labels = [tr["label"] for tr in tracks[:3]]
                    out["embed_reason"] = f"Reference tracks: {', '.join(labels)}" if labels else "External reference mode"
        except Exception:
            pass
        return out


# ==========================================
# Zero-Drop Frame-Locked DP Subtitle Sync & Catbox Uploader
# ==========================================
class AlassDynamicSyncEngine:
    TEXT_SUB_CODECS = ("subrip", "ass", "ssa", "mov_text", "webvtt", "srt")

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    @staticmethod
    def repair_arabic_encoding(raw: bytes) -> str:
        if not raw:
            return ""
        for enc in ("utf-8-sig", "utf-8", "cp1256", "iso-8859-6"):
            try:
                txt = raw.decode(enc)
                txt = txt.replace("\r\n", "\n").replace("\r", "\n")
                return txt.strip()
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n").strip()

    @staticmethod
    def parse_srt_blocks(text: str) -> List[Dict]:
        """Parses every subtitle cue without dropping any lines."""
        if not text:
            return []
        norm = text.replace("\r\n", "\n").replace("\r", "\n")
        pat = re.compile(
            r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})[^\n]*\n(.*?)(?=\n\s*\n|\Z)",
            re.DOTALL
        )
        blocks = []
        for m in pat.finditer(norm):
            h1, m1, s1, ms1, h2, m2, s2, ms2, body = m.groups()
            st = ((int(h1) * 3600 + int(m1) * 60 + int(s1)) * 1000) + int(ms1)
            en = ((int(h2) * 3600 + int(m2) * 60 + int(s2)) * 1000) + int(ms2)
            # Keep line structure intact while stripping HTML/ASS tags
            clean_body = re.sub(r"\{[^}]+\}", "", body)
            clean_body = re.sub(r"<[^>]+>", "", clean_body).strip()
            if clean_body:
                if en < st:
                    en = st + 1200
                blocks.append({
                    "start": st,
                    "end": en,
                    "dur": max(200, en - st),
                    "text": clean_body
                })
        return blocks

    @staticmethod
    def _ms_to_ts(ms: int) -> str:
        ms = max(0, int(round(ms)))
        h, rem = divmod(ms, 3600000)
        m, rem = divmod(rem, 60000)
        s, mmm = divmod(rem, 1000)
        return f"{h:02}:{m:02}:{s:02},{mmm:03}"

    @staticmethod
    def _is_credit_banner(text: str) -> bool:
        spam = (
            "subdl", "subsource", "opensubtitles", "subscene", "addic7ed",
            "جميع الحقوق", "synced by", "encoded by", "www.", "http://", "https://"
        )
        t_low = text.lower()
        return any(k in t_low for k in spam)

    @classmethod
    def dp_align_subtitles(cls, ar_blocks: List[Dict], ref_blocks: List[Dict]) -> Tuple[List[Dict], Dict]:
        """
        Zero-drop Dynamic Programming alignment:
        - Preserves 100% of original Arabic lines (never deletes dialogue).
        - Detects FPS drift (23.976 / 24 / 25 / custom ratio) + global offset.
        - Aligns across a wide 120-cue band and locks start/end timestamps directly to the reference track.
        """
        if len(ar_blocks) < 4 or len(ref_blocks) < 4:
            return ar_blocks, {"offset_ms": 0, "scale": 1.0, "matched_ratio": 0.0}

        ar_diag = [b for b in ar_blocks if not cls._is_credit_banner(b["text"])] or ar_blocks
        ref_diag = [b for b in ref_blocks if not cls._is_credit_banner(b["text"])] or ref_blocks

        ar_span = max(1, ar_diag[-1]["start"] - ar_diag[0]["start"])
        ref_span = max(1, ref_diag[-1]["start"] - ref_diag[0]["start"])
        direct_ratio = ref_span / ar_span

        candidate_scales = [1.0, 23.976 / 25.0, 25.0 / 23.976, 24.0 / 25.0, 25.0 / 24.0, 23.976 / 24.0, 24.0 / 23.976]
        if 0.92 <= direct_ratio <= 1.08:
            candidate_scales.append(direct_ratio)

        step = max(1, len(ar_diag) // 80)
        sample_ar = ar_diag[::step][:80]
        ref_starts = [r["start"] for r in ref_diag]

        best_scale = 1.0
        best_global_off = 0
        best_hits = -1

        for scale in candidate_scales:
            offsets = set()
            ratio_len = len(ref_diag) / len(ar_diag)
            for idx_s, a_blk in enumerate(sample_ar):
                approx_r = int((idx_s * step) * ratio_len)
                for r_idx in range(max(0, approx_r - 35), min(len(ref_diag), approx_r + 36)):
                    offsets.add(int(round(ref_starts[r_idx] - (a_blk["start"] * scale))))

            for off in offsets:
                hits = 0
                r_cur = 0
                n_r = len(ref_starts)
                for a_blk in sample_ar:
                    t_target = (a_blk["start"] * scale) + off
                    while r_cur < n_r - 1 and ref_starts[r_cur] < t_target - 300:
                        r_cur += 1
                    if abs(ref_starts[r_cur] - t_target) <= 280 or (r_cur > 0 and abs(ref_starts[r_cur - 1] - t_target) <= 280):
                        hits += 1
                if hits > best_hits:
                    best_hits = hits
                    best_scale = scale
                    best_global_off = off

        N = len(ar_blocks)
        M = len(ref_blocks)
        BAND = 120
        GAP_PENALTY = 0.85
        SPLIT_PENALTY = 1.25

        a_scaled_start = [(b["start"] * best_scale) + best_global_off for b in ar_blocks]
        a_scaled_dur = [b["dur"] * best_scale for b in ar_blocks]
        r_start = [b["start"] for b in ref_blocks]
        r_end = [b["end"] for b in ref_blocks]
        r_dur = [b["dur"] for b in ref_blocks]

        dp: List[Dict[int, float]] = [{} for _ in range(N)]
        backptr: List[Dict[int, Optional[int]]] = [{} for _ in range(N)]
        ratio_nm = M / max(1, N)

        for i in range(N):
            center_j = int(i * ratio_nm)
            j_lo = max(0, center_j - BAND)
            j_hi = min(M - 1, center_j + BAND)

            for j in range(j_lo, j_hi + 1):
                dur_err = abs(a_scaled_dur[i] - r_dur[j])
                dur_score = max(0.0, 1.6 - (dur_err / 700.0))
                time_err = abs(a_scaled_start[i] - r_start[j])
                time_score = max(0.0, 1.8 - (time_err / 2200.0))
                match_reward = dur_score + time_score

                if i == 0:
                    dp[i][j] = match_reward
                    backptr[i][j] = None
                    continue

                best_prev_val = -1e9
                best_prev_j = None
                prev_row = dp[i - 1]
                cur_offset_ij = r_start[j] - a_scaled_start[i]

                for j_prev in range(max(0, j - 12), j):
                    if j_prev not in prev_row:
                        continue
                    prev_offset = r_start[j_prev] - a_scaled_start[i - 1]
                    offset_jump = abs(cur_offset_ij - prev_offset)
                    jump_pen = 0.0 if offset_jump <= 220 else SPLIT_PENALTY
                    gap_pen = (j - j_prev - 1) * 0.18
                    cand_val = prev_row[j_prev] + match_reward - jump_pen - gap_pen
                    if cand_val > best_prev_val:
                        best_prev_val = cand_val
                        best_prev_j = j_prev

                if best_prev_j is not None:
                    dp[i][j] = best_prev_val
                    backptr[i][j] = best_prev_j
                else:
                    dp[i][j] = match_reward - GAP_PENALTY
                    backptr[i][j] = None

        last_row = dp[N - 1]
        if not last_row:
            return ar_blocks, {"offset_ms": best_global_off, "scale": best_scale, "matched_ratio": 0.0}

        cur_j = max(last_row, key=lambda k: last_row[k])
        matched_j: List[Optional[int]] = [None] * N
        for i in range(N - 1, -1, -1):
            matched_j[i] = cur_j
            prev_j = backptr[i].get(cur_j) if cur_j is not None else None
            if prev_j is None and i > 0 and dp[i - 1]:
                prev_j = max(dp[i - 1], key=lambda k: dp[i - 1][k])
            cur_j = prev_j

        raw_offsets = [
            (r_start[matched_j[i]] - (ar_blocks[i]["start"] * best_scale))
            if matched_j[i] is not None else float(best_global_off)
            for i in range(N)
        ]

        synced_blocks = []
        exact_snaps = 0
        for i in range(N):
            # Local median smoothing (window of 5) prevents single-line jitter while tracking scene cuts
            win = sorted(raw_offsets[max(0, i - 2):min(N, i + 3)])
            local_off = win[len(win) // 2]

            new_start = int(round((ar_blocks[i]["start"] * best_scale) + local_off))
            new_end = int(round((ar_blocks[i]["end"] * best_scale) + local_off))

            j = matched_j[i]
            if j is not None and abs(new_start - r_start[j]) <= 450:
                # Direct frame-lock to reference start timestamp
                new_start = r_start[j]
                # Lock end timestamp if duration is close, otherwise keep natural reading duration
                if abs(new_end - r_end[j]) <= 650:
                    new_end = r_end[j]
                else:
                    new_end = new_start + int(round(ar_blocks[i]["dur"] * best_scale))
                exact_snaps += 1

            # Prevent overlap with previous subtitle block
            if synced_blocks and new_start < synced_blocks[-1]["end"]:
                if synced_blocks[-1]["end"] - new_start <= 150:
                    synced_blocks[-1]["end"] = max(synced_blocks[-1]["start"] + 250, new_start - 10)
                else:
                    new_start = synced_blocks[-1]["end"] + 10

            new_end = max(new_start + 350, new_end)
            synced_blocks.append({
                "start": max(0, new_start),
                "end": new_end,
                "text": ar_blocks[i]["text"]
            })

        matched_ratio = (exact_snaps / max(1, N)) * 100.0
        median_total_off = int(round(sorted(raw_offsets)[len(raw_offsets) // 2]))
        return synced_blocks, {
            "offset_ms": median_total_off,
            "scale": best_scale,
            "matched_ratio": matched_ratio,
            "total_lines": N
        }

    @classmethod
    def render_srt_string(cls, blocks: List[Dict]) -> str:
        return "\n".join(
            f"{idx}\n{cls._ms_to_ts(b['start'])} --> {cls._ms_to_ts(b['end'])}\n{b['text']}\n"
            for idx, b in enumerate(blocks, 1)
        ).strip() + "\n"

    async def upload_text_to_catbox(self, subtitle_text: str, filename: str) -> Optional[str]:
        """Uploads non-empty UTF-8 subtitle text to catbox.moe and verifies size > 0 bytes."""
        clean_body = (subtitle_text or "").strip()
        if len(clean_body) < 80:
            return None

        payload_bytes = ("\ufeff" + clean_body + "\n").encode("utf-8")
        safe_fn = re.sub(r'[^A-Za-z0-9._-]', '_', filename)
        if not safe_fn.lower().endswith((".srt", ".vtt", ".ass")):
            safe_fn += ".srt"

        for _ in range(3):
            try:
                bio = io.BytesIO(payload_bytes)
                form = aiohttp.FormData()
                form.add_field("reqtype", "fileupload")
                form.add_field(
                    "fileToUpload",
                    bio,
                    filename=safe_fn,
                    content_type="text/plain; charset=utf-8"
                )
                async with self.session.post(Config.CATBOX_API_URL, data=form, timeout=30) as r:
                    if r.status == 200:
                        cat_url = (await r.text()).strip()
                        if cat_url.startswith("https://"):
                            async with self.session.head(cat_url, timeout=10) as hr:
                                remote_size = int(hr.headers.get("Content-Length", 0))
                                if hr.status == 200 and remote_size > 50:
                                    return cat_url
            except Exception:
                await asyncio.sleep(0.8)
        return None

    async def _query_stremio_sub_addon(
        self, provider_name: str, addon_base: str, imdb_id: str, title: str, lang: str,
        season: Optional[int], episode: Optional[int]
    ) -> List[Dict]:
        media_type = "series" if (season is not None and episode is not None) else "movie"
        sub_id = f"{imdb_id}:{season}:{episode}" if media_type == "series" else imdb_id
        url = f"{addon_base}/subtitles/{media_type}/{sub_id}.json"
        target_langs = {"ara", "ar", "arabic"} if lang == "ar" else {"eng", "en", "english"}
        out = []
        try:
            async with self.session.get(url, timeout=Config.TIMEOUT) as r:
                if r.status != 200:
                    return []
                data = await r.json(content_type=None)
                for s in data.get("subtitles", []):
                    s_lang = str(s.get("lang", "")).lower().strip()
                    if s_lang and s_lang not in target_langs:
                        continue
                    s_url = s.get("url", "")
                    if not s_url:
                        continue
                    rel_label = s.get("title") or s.get("release") or s.get("id") or f"{title} ({provider_name})"
                    if media_type == "series" and episode is not None:
                        ep_m = re.search(r"[Ss](\d{1,2})[Ee](\d{1,3})", str(rel_label))
                        if ep_m and (int(ep_m.group(1)) != season or int(ep_m.group(2)) != episode):
                            continue
                    out.append({"provider": provider_name, "release": str(rel_label), "url": s_url})
        except Exception:
            pass
        return out

    async def _download_direct_subtitle(self, sub: Dict) -> Optional[Tuple[bytes, str]]:
        url = sub.get("url", "")
        if not url:
            return None
        try:
            async with self.session.get(url, allow_redirects=True, timeout=Config.TIMEOUT) as r:
                if r.status != 200:
                    return None
                raw = await r.read()
                if not raw or len(raw) < 80 or raw.lstrip().startswith((b"<!DOCTYPE", b"<html")):
                    return None
                if raw[:2] == b"PK":
                    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                        srts = [
                            n for n in zf.namelist()
                            if not n.endswith("/") and Path(n).suffix.lower() in {".srt", ".ass", ".vtt"}
                        ]
                        if srts:
                            extracted = zf.read(srts[0])
                            if len(extracted) >= 80:
                                return extracted, Path(srts[0]).suffix
                    return None
                ext = ".vtt" if raw.lstrip().startswith(b"WEBVTT") else ".srt"
                return raw, ext
        except Exception:
            return None

    async def _fallback_extract_arabic_from_cached_streams(
        self, resolver: TorBoxResolver, all_streams: List[Dict], season: Optional[int], episode: Optional[int]
    ) -> Optional[Tuple[bytes, str]]:
        """Layer 3 Fallback: Extracts Arabic track from any cached release of the same episode/movie."""
        ar_candidates = [s for s in all_streams if s.get("meta_ar_hint") and s.get("hash")]
        if not ar_candidates:
            return None
        cached_set = await resolver.check_cached_batch([c["hash"] for c in ar_candidates])
        cached_ar = [c for c in ar_candidates if c["hash"] in cached_set]
        if not cached_ar:
            return None

        for donor in cached_ar[:3]:
            res = await resolver.resolve_stream_only(donor, season=season, episode=episode, wait_uncached=False)
            if res.get("torbox_ar_sub_url"):
                async with self.session.get(res["torbox_ar_sub_url"], timeout=Config.TIMEOUT) as r:
                    if r.status == 200:
                        b = await r.read()
                        if len(b) >= 80:
                            return b, ".srt"
            tracks = res.get("tracks_info", [])
            ar_tracks = [t for t in tracks if any(k in t["label"].lower() for k in ["ara", "arabic"])]
            if ar_tracks and res.get("stream_url"):
                srt_txt = await asyncio.to_thread(
                    TorBoxResolver.extract_embedded_subtitle_srt, res["stream_url"], ar_tracks[0]["sub_index"]
                )
                if srt_txt and len(srt_txt.strip()) >= 80:
                    return srt_txt.encode("utf-8"), ".srt"
        return None

    async def process_and_upload_subtitle(
        self,
        imdb_id: str,
        title: str,
        release_group: str,
        source_type: str,
        quality: str,
        video_filename: str,
        stream_url: str,
        tracks_info: List[Dict],
        torbox_ar_sub_url: str = "",
        torbox_foreign_sub_url: str = "",
        season: Optional[int] = None,
        episode: Optional[int] = None,
        resolver: Optional[TorBoxResolver] = None,
        all_streams: Optional[List[Dict]] = None
    ) -> Dict:
        stem = Path(video_filename).stem or "subtitle"
        safe_stem = re.sub(r'[<>:"/\\|?*]', '_', stem)

        # ==============================================================
        # LAYER 1: Direct Embedded / Bundled Arabic Track in Selected Release
        # ==============================================================
        if torbox_ar_sub_url:
            try:
                async with self.session.get(torbox_ar_sub_url, timeout=Config.TIMEOUT) as r:
                    if r.status == 200:
                        clean_txt = self.repair_arabic_encoding(await r.read())
                        if len(clean_txt) >= 80:
                            cat_url = await self.upload_text_to_catbox(clean_txt, f"{safe_stem}.ar.srt")
                            if cat_url:
                                return {
                                    "catbox_url": cat_url,
                                    "sync_info": f"Layer 1: Bundled Arabic SRT ({len(clean_txt.encode('utf-8'))} bytes)"
                                }
            except Exception:
                pass

        ar_tracks = [
            t for t in tracks_info
            if any(k in t["label"].lower() for k in ["ara", "arabic"])
            and t["codec"].lower() in self.TEXT_SUB_CODECS
        ]
        if ar_tracks and stream_url:
            extracted_ar = await asyncio.to_thread(
                TorBoxResolver.extract_embedded_subtitle_srt, stream_url, ar_tracks[0]["sub_index"]
            )
            if extracted_ar and len(extracted_ar.strip()) >= 80:
                cat_url = await self.upload_text_to_catbox(extracted_ar, f"{safe_stem}.ar.srt")
                if cat_url:
                    return {
                        "catbox_url": cat_url,
                        "sync_info": f"Layer 1: Embedded Arabic Track ({ar_tracks[0]['label']}) | {len(extracted_ar.encode('utf-8'))} bytes"
                    }

        # ==============================================================
        # LAYER 2 & 3: External Arabic Subtitles (Subsource/SubDL/OpenSubs) + Cloud Donor
        # ==============================================================
        q_tag = quality.split()[0].upper() if quality and quality != "Other" else ""

        def _score(s: Dict) -> int:
            sc = 25 if "Subsource" in s["provider"] else (20 if "Subdl" in s["provider"] else 15)
            rel_up = s["release"].upper()
            if release_group and release_group in rel_up:
                sc += 180
            if source_type and source_type in rel_up:
                sc += 75
            if q_tag and q_tag in rel_up:
                sc += 40
            return sc

        ar_subsrc, ar_subdl, ar_os = await asyncio.gather(
            self._query_stremio_sub_addon("Subsource", Config.SUBSOURCE_ADDON_BASE, imdb_id, title, "ar", season, episode),
            self._query_stremio_sub_addon("Subdl", Config.SUBDL_ADDON_BASE, imdb_id, title, "ar", season, episode),
            self._query_stremio_sub_addon("OpenSubtitles", Config.OPENSUBS_ADDON_BASE, imdb_id, title, "ar", season, episode),
        )
        all_ar = ar_subsrc + ar_subdl + ar_os
        all_ar.sort(key=_score, reverse=True)

        dl_ar = None
        sub_source_name = ""
        for cand in all_ar[:10]:
            dl_ar = await self._download_direct_subtitle(cand)
            if dl_ar:
                txt_check = self.repair_arabic_encoding(dl_ar[0])
                if len(txt_check) >= 80:
                    sub_source_name = f"{cand['provider']} ({cand['release'][:40]})"
                    break
                dl_ar = None

        if not dl_ar and resolver and all_streams:
            dl_ar = await self._fallback_extract_arabic_from_cached_streams(resolver, all_streams, season, episode)
            if dl_ar:
                sub_source_name = "Layer 3: TorBox Cloud Donor Release"

        if not dl_ar:
            return {"catbox_url": "", "sync_info": "No Arabic subtitle found across any layer"}

        raw_bytes, ext = dl_ar
        clean_ar_text = self.repair_arabic_encoding(raw_bytes)
        final_sub_text = clean_ar_text
        sync_note = f"Source: {sub_source_name} (Direct Match)"

        # ==============================================================
        # MULTI-RULER PRECISION DP SYNC (Ruler 1 -> Ruler 2 -> Ruler 3)
        # ==============================================================
        if ext.lower() == ".srt":
            ref_text = None
            ref_label = ""

            # Ruler 1: Embedded English/Foreign track inside the video stream itself
            text_tracks = [t for t in tracks_info if t["codec"].lower() in self.TEXT_SUB_CODECS]
            if text_tracks and stream_url:
                text_tracks.sort(key=lambda t: ("eng" in t["lang"].lower(), "sdh" not in t["title"].lower()), reverse=True)
                ref_text = await asyncio.to_thread(
                    TorBoxResolver.extract_embedded_subtitle_srt, stream_url, text_tracks[0]["sub_index"]
                )
                if ref_text and len(ref_text.strip()) >= 80:
                    ref_label = f"Ruler 1: Embedded {text_tracks[0]['label']}"
                else:
                    ref_text = None

            # Ruler 2: Bundled foreign SRT sidecar in TorBox release
            if not ref_text and torbox_foreign_sub_url:
                try:
                    async with self.session.get(torbox_foreign_sub_url, timeout=Config.TIMEOUT) as r:
                        if r.status == 200:
                            candidate_ref = self.repair_arabic_encoding(await r.read())
                            if len(candidate_ref) >= 80:
                                ref_text = candidate_ref
                                ref_label = "Ruler 2: Bundled Release SRT"
                except Exception:
                    pass

            # Ruler 3: Exact-release English subtitle from OpenSubtitles / Subsource / SubDL
            if not ref_text:
                en_os, en_subsrc, en_subdl = await asyncio.gather(
                    self._query_stremio_sub_addon("OpenSubtitles", Config.OPENSUBS_ADDON_BASE, imdb_id, title, "en", season, episode),
                    self._query_stremio_sub_addon("Subsource", Config.SUBSOURCE_EN_ADDON_BASE, imdb_id, title, "en", season, episode),
                    self._query_stremio_sub_addon("Subdl", Config.SUBDL_EN_ADDON_BASE, imdb_id, title, "en", season, episode),
                )
                all_en = en_os + en_subsrc + en_subdl
                all_en.sort(key=_score, reverse=True)
                for best_en in all_en[:5]:
                    dl_en = await self._download_direct_subtitle(best_en)
                    if dl_en:
                        candidate_ref = self.repair_arabic_encoding(dl_en[0])
                        if len(candidate_ref) >= 80:
                            ref_text = candidate_ref
                            ref_label = f"Ruler 3: {best_en['provider']} EN"
                            break

            if ref_text:
                ar_blocks = self.parse_srt_blocks(clean_ar_text)
                ref_blocks = self.parse_srt_blocks(ref_text)
                if len(ar_blocks) >= 4 and len(ref_blocks) >= 4:
                    synced_blocks, stats = self.dp_align_subtitles(ar_blocks, ref_blocks)
                    rendered = self.render_srt_string(synced_blocks)
                    if len(rendered.strip()) >= 80 and len(synced_blocks) == len(ar_blocks):
                        final_sub_text = rendered
                        sync_note = (
                            f"Synced via [{ref_label}] | Lines: {len(synced_blocks)}/{len(ar_blocks)} (0 Dropped) | "
                            f"Shift: {stats['offset_ms']:+d}ms | FPS: {stats['scale']:.5f} | "
                            f"Frame-Locked: {stats['matched_ratio']:.0f}%"
                        )

        cat_url = await self.upload_text_to_catbox(final_sub_text, f"{safe_stem}.ar{ext}")
        byte_len = len(final_sub_text.encode("utf-8"))
        return {
            "catbox_url": cat_url or "",
            "sync_info": f"{sync_note} | Size: {byte_len} bytes"
        }


# ==========================================
# Minimalist Dark-Grey Web UI
# ==========================================
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>VLC Direct Stream & Catbox Arabic Subtitles</title>
<style>
  :root {
    --bg: #16171a;
    --panel: #1f2126;
    --panel-alt: #262930;
    --border: #32363f;
    --text: #e6e8ec;
    --muted: #9aa0ac;
    --accent: #4c8bf5;
    --accent-hover: #3b7ae0;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  body { background: var(--bg); color: var(--text); padding: 28px 16px; line-height: 1.5; }
  .container { max-width: 920px; margin: 0 auto; }
  h1 { font-size: 20px; font-weight: 600; margin-bottom: 6px; letter-spacing: -0.2px; }
  .subhead { color: var(--muted); font-size: 13px; margin-bottom: 22px; }
  .card { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 18px; margin-bottom: 16px; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; }
  input, select, button {
    background: var(--panel-alt); border: 1px solid var(--border); color: var(--text);
    padding: 10px 14px; border-radius: 6px; font-size: 14px; outline: none;
  }
  input { flex: 1; min-width: 220px; }
  input:focus, select:focus { border-color: var(--accent); }
  button { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 500; cursor: pointer; }
  button:hover { background: var(--accent-hover); }
  .list-item {
    padding: 12px 14px; border: 1px solid var(--border); border-radius: 6px; margin-top: 10px;
    background: var(--panel-alt); cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 12px;
  }
  .list-item:hover { border-color: var(--accent); }
  .tag { font-size: 11px; padding: 2px 7px; border-radius: 4px; background: #2d313a; color: var(--muted); text-transform: uppercase; font-weight: 600; }
  .tag.instant { color: #7bcba0; background: #1e3329; }
  .tag.ar { color: #8bb4ff; background: #1f2b42; }
  .meta { font-size: 12px; color: var(--muted); margin-top: 4px; }
  .output-box { margin-top: 12px; }
  .output-label { font-size: 12px; color: var(--muted); margin-bottom: 4px; display: block; }
  .copy-row { display: flex; gap: 8px; }
  .copy-row input { font-family: Consolas, monospace; font-size: 13px; color: #cfd6e4; }
  .status { font-size: 13px; color: var(--muted); margin-top: 10px; }
  .hidden { display: none; }
</style>
</head>
<body>
<div class="container">
  <h1>Direct VLC Stream &amp; Catbox.moe Arabic Subtitle Sync</h1>
  <div class="subhead">Zero local video download. Multi-layer Arabic subtitle extraction, zero-drop DP sync &amp; Catbox.moe upload.</div>

  <div class="card">
    <div class="row">
      <input id="q" type="text" placeholder="Search movie or series title..." onkeydown="if(event.key==='Enter') searchMedia()">
      <button onclick="searchMedia()">Search</button>
    </div>
    <div id="searchStatus" class="status"></div>
    <div id="resultsList"></div>
  </div>

  <div id="seriesCard" class="card hidden">
    <div class="row">
      <select id="seasonSelect" onchange="renderEpisodes()"></select>
      <select id="episodeSelect"></select>
      <button onclick="loadStreams()">Fetch Streams</button>
    </div>
  </div>

  <div id="streamsCard" class="card hidden">
    <div class="row" style="justify-content: space-between; align-items: center; margin-bottom: 8px;">
      <strong id="streamsHeader" style="font-size:15px;">Available Releases</strong>
      <select id="qualityFilter" onchange="renderStreams()">
        <option value="ALL">All Qualities</option>
        <option value="4K (2160p)">4K (2160p)</option>
        <option value="1080p">1080p</option>
      </select>
    </div>
    <div id="streamsStatus" class="status"></div>
    <div id="streamsList"></div>
  </div>

  <div id="resultCard" class="card hidden">
    <strong style="font-size:15px;">Ready for VLC Playback</strong>
    <div id="syncSummary" class="meta" style="margin-top:6px;"></div>

    <div class="output-box">
      <span class="output-label">1. Video Stream URL (VLC: Media -&gt; Open Network Stream)</span>
      <div class="copy-row">
        <input id="streamUrlOut" type="text" readonly>
        <button onclick="copyField('streamUrlOut', this)">Copy Stream</button>
      </div>
    </div>

    <div class="output-box">
      <span class="output-label">2. Synced Arabic Subtitle URL (Catbox.moe)</span>
      <div class="copy-row">
        <input id="catboxUrlOut" type="text" readonly>
        <button onclick="copyField('catboxUrlOut', this)">Copy Subtitle</button>
      </div>
    </div>
  </div>
</div>

<script>
let selectedMedia = null;
let seasonsData = {};
let allStreams = [];

async function searchMedia() {
  const q = document.getElementById('q').value.trim();
  if (!q) return;
  document.getElementById('searchStatus').textContent = 'Searching...';
  document.getElementById('resultsList').innerHTML = '';
  document.getElementById('seriesCard').classList.add('hidden');
  document.getElementById('streamsCard').classList.add('hidden');
  document.getElementById('resultCard').classList.add('hidden');

  const res = await fetch('/api/search?q=' + encodeURIComponent(q));
  const data = await res.json();
  document.getElementById('searchStatus').textContent = data.length ? '' : 'No results found.';
  const box = document.getElementById('resultsList');
  data.forEach(item => {
    const div = document.createElement('div');
    div.className = 'list-item';
    div.innerHTML = `<div><strong>${item.title}</strong> (${item.year})<div class="meta">${item.overview || ''}</div></div><span class="tag">${item.type}</span>`;
    div.onclick = () => selectTitle(item);
    box.appendChild(div);
  });
}

async function selectTitle(item) {
  selectedMedia = item;
  document.getElementById('streamsCard').classList.add('hidden');
  document.getElementById('resultCard').classList.add('hidden');

  if (item.type === 'movie') {
    document.getElementById('seriesCard').classList.add('hidden');
    loadStreams();
    return;
  }

  document.getElementById('searchStatus').textContent = 'Loading seasons...';
  const res = await fetch(`/api/seasons?imdb_id=${encodeURIComponent(item.imdb_id)}&tmdb_id=${encodeURIComponent(item.tmdb_id || '')}`);
  seasonsData = await res.json();
  document.getElementById('searchStatus').textContent = '';

  const sSel = document.getElementById('seasonSelect');
  sSel.innerHTML = '';
  Object.keys(seasonsData).forEach(s => {
    const opt = document.createElement('option');
    opt.value = s;
    opt.textContent = 'Season ' + String(s).padStart(2, '0');
    sSel.appendChild(opt);
  });
  renderEpisodes();
  document.getElementById('seriesCard').classList.remove('hidden');
}

function renderEpisodes() {
  const s = document.getElementById('seasonSelect').value;
  const eSel = document.getElementById('episodeSelect');
  eSel.innerHTML = '';
  (seasonsData[s] || []).forEach(ep => {
    const opt = document.createElement('option');
    opt.value = ep.episode;
    opt.textContent = `Episode ${String(ep.episode).padStart(2, '0')} - ${ep.name}`;
    eSel.appendChild(opt);
  });
}

async function loadStreams() {
  document.getElementById('streamsCard').classList.remove('hidden');
  document.getElementById('resultCard').classList.add('hidden');
  document.getElementById('streamsStatus').textContent = 'Fetching streams & checking TorBox cache...';
  document.getElementById('streamsList').innerHTML = '';

  let url = `/api/streams?type=${selectedMedia.type}&imdb_id=${encodeURIComponent(selectedMedia.imdb_id)}`;
  if (selectedMedia.type === 'series') {
    const s = document.getElementById('seasonSelect').value;
    const e = document.getElementById('episodeSelect').value;
    url += `&season=${s}&episode=${e}`;
    document.getElementById('streamsHeader').textContent = `${selectedMedia.title} S${String(s).padStart(2,'0')}E${String(e).padStart(2,'0')}`;
  } else {
    document.getElementById('streamsHeader').textContent = `${selectedMedia.title} (${selectedMedia.year})`;
  }

  const res = await fetch(url);
  allStreams = await res.json();
  document.getElementById('streamsStatus').textContent = allStreams.length ? '' : 'No streams found.';
  renderStreams();
}

function renderStreams() {
  const qFilter = document.getElementById('qualityFilter').value;
  const box = document.getElementById('streamsList');
  box.innerHTML = '';
  const list = qFilter === 'ALL' ? allStreams : allStreams.filter(s => s.quality === qFilter);

  list.forEach(st => {
    const div = document.createElement('div');
    div.className = 'list-item';
    const cachedBadge = st.cached ? '<span class="tag instant">Cached</span>' : '<span class="tag">Cloud</span>';
    const arBadge = st.meta_ar_hint ? '<span class="tag ar">Embedded AR</span>' : '<span class="tag">Auto-Sync AR</span>';
    div.innerHTML = `
      <div style="flex:1;">
        <strong>${st.title}</strong>
        <div class="meta">${st.description}</div>
      </div>
      <div style="display:flex; gap:6px; flex-shrink:0;">${cachedBadge}${arBadge}</div>
    `;
    div.onclick = () => resolveAndSync(st);
    box.appendChild(div);
  });
}

async function resolveAndSync(streamObj) {
  document.getElementById('streamsStatus').textContent = 'Resolving stream link, aligning full Arabic subtitle & uploading to catbox.moe...';
  document.getElementById('resultCard').classList.add('hidden');

  const payload = {
    media: selectedMedia,
    season: selectedMedia.type === 'series' ? parseInt(document.getElementById('seasonSelect').value) : null,
    episode: selectedMedia.type === 'series' ? parseInt(document.getElementById('episodeSelect').value) : null,
    stream: streamObj,
    all_streams: allStreams
  };

  const res = await fetch('/api/resolve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  document.getElementById('streamsStatus').textContent = '';

  if (data.error) {
    document.getElementById('streamsStatus').textContent = 'Error: ' + data.error;
    return;
  }

  document.getElementById('syncSummary').textContent = `${data.filename} | ${data.sync_info}`;
  document.getElementById('streamUrlOut').value = data.stream_url || '';
  document.getElementById('catboxUrlOut').value = data.catbox_url || 'No Arabic subtitle available';
  document.getElementById('resultCard').classList.remove('hidden');
}

function copyField(id, btn) {
  const el = document.getElementById(id);
  el.select();
  navigator.clipboard.writeText(el.value);
  const old = btn.textContent;
  btn.textContent = 'Copied';
  setTimeout(() => btn.textContent = old, 1500);
}
</script>
</body>
</html>
"""


# ==========================================
# Web Routes
# ==========================================
async def index_handler(request: web.Request) -> web.Response:
    return web.Response(text=HTML_PAGE, content_type="text/html")


async def api_search(request: web.Request) -> web.Response:
    q = request.query.get("q", "").strip()
    if not q:
        return web.json_response([])
    catalog = CatalogEngine(request.app["session"])
    results = await catalog.search_titles(q)
    return web.json_response(results)


async def api_seasons(request: web.Request) -> web.Response:
    imdb_id = request.query.get("imdb_id", "").strip()
    tmdb_id = request.query.get("tmdb_id", "").strip()
    catalog = CatalogEngine(request.app["session"])
    seasons = await catalog.get_seasons(imdb_id, tmdb_id or None)
    return web.json_response(seasons)


async def api_streams(request: web.Request) -> web.Response:
    m_type = request.query.get("type", "movie")
    imdb_id = request.query.get("imdb_id", "")
    season = request.query.get("season")
    episode = request.query.get("episode")

    stremio_id = f"{imdb_id}:{season}:{episode}" if (m_type == "series" and season and episode) else imdb_id
    session = request.app["session"]
    agg = StreamAggregator()
    resolver = TorBoxResolver(session)

    streams = await agg.fetch_all_streams(session, m_type, stremio_id)
    cached_set = await resolver.check_cached_batch([s["hash"] for s in streams])

    for s in streams:
        s["cached"] = (s["hash"] in cached_set) or bool(s["direct_url"])

    streams.sort(key=lambda x: (x["cached"], x["meta_ar_hint"], x["via_aiostreams"]), reverse=True)
    return web.json_response(streams[:25])


async def api_resolve(request: web.Request) -> web.Response:
    body = await request.json()
    media = body.get("media", {})
    season = body.get("season")
    episode = body.get("episode")
    stream_item = body.get("stream", {})
    all_streams = body.get("all_streams", [])

    session = request.app["session"]
    resolver = TorBoxResolver(session)
    sub_engine = AlassDynamicSyncEngine(session)

    resolved = await resolver.resolve_stream_only(stream_item, season=season, episode=episode, wait_uncached=True)
    if not resolved.get("stream_url"):
        return web.json_response({"error": "Could not resolve TorBox stream URL."})

    sub_result = await sub_engine.process_and_upload_subtitle(
        imdb_id=media.get("imdb_id", ""),
        title=media.get("title", ""),
        release_group=stream_item.get("release_group", ""),
        source_type=stream_item.get("source_type", ""),
        quality=stream_item.get("quality", ""),
        video_filename=resolved.get("filename", "video.mkv"),
        stream_url=resolved["stream_url"],
        tracks_info=resolved.get("tracks_info", []),
        torbox_ar_sub_url=resolved.get("torbox_ar_sub_url", ""),
        torbox_foreign_sub_url=resolved.get("torbox_foreign_sub_url", ""),
        season=season,
        episode=episode,
        resolver=resolver,
        all_streams=all_streams
    )

    return web.json_response({
        "filename": resolved.get("filename", ""),
        "stream_url": resolved["stream_url"],
        "catbox_url": sub_result.get("catbox_url", ""),
        "sync_info": sub_result.get("sync_info", "")
    })


async def on_startup(app: web.Application):
    connector = aiohttp.TCPConnector(limit=48, ttl_dns_cache=600)
    app["session"] = aiohttp.ClientSession(
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
        connector=connector
    )


async def on_cleanup(app: web.Application):
    await app["session"].close()


def create_app() -> web.Application:
    app = web.Application()
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    app.router.add_get("/", index_handler)
    app.router.add_get("/api/search", api_search)
    app.router.add_get("/api/seasons", api_seasons)
    app.router.add_get("/api/streams", api_streams)
    app.router.add_post("/api/resolve", api_resolve)
    return app


if __name__ == "__main__":
    port = int(os.getenv("PORT", 8080))
    web.run_app(create_app(), host="0.0.0.0", port=port)
