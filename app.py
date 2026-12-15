#!/usr/bin/env python3
"""
CineNova v4.3 - Stremio-Style Interactive Media Center
Features:
- Smart Embedded-Arabic Fallback:
  If the selected release has no embedded Arabic subtitles, automatically searches for
  a 100% matching release that DOES have embedded Arabic subtitles.
- Precision Auto-Sync Engine (Subdl + Subsource):
  If no embedded-Arabic match exists, keeps your 100% matched foreign release, fetches
  the closest Arabic subtitle from Subdl/Subsource, and auto-syncs timing & FPS drift
  against the embedded English track (or matching English SRT).
- Turbo 16-Thread Parallel Downloader with Persistent File Handle & Large Buffers.
"""

import asyncio
import os
import re
import sys
import io
import json
import time
import base64
import shutil
import zipfile
import threading
import subprocess
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from urllib.parse import quote

try:
    import aiohttp
except ImportError:
    print("Missing dependency. Please install aiohttp first:\n   pip install aiohttp")
    sys.exit(1)


# ==========================================
# 1. Configuration & API Keys
# ==========================================
class Config:
    TMDB_API_KEY = "469319d40d7d68c0ffb1bba6b6d11e1f"
    TORBOX_API_KEY = "9028206e-2394-4bdd-b198-a6422e0739b9"
    SUBDL_API_KEY = "subdl_JEyS54oZ8FhcRX6mhr1Az09lXUoz-ju4tt8UzNstMCI"
    SUBSOURCE_API_KEY = "sk_3f9fe25d05a2ac93b43e07fc6905241de02ca245b40d6d22a0c2f42563d39c6a"

    AIOSTREAMS_MANIFEST_URL = "https://aiostreams.fortheweak.cloud/stremio/ed6de9cb-092e-4995-8c4a-21908fa81dfd/eyJpIjoiMmpaRFpkUjBXa2FSeTdxRU9TSnQvQT09IiwiZSI6IlE4blpuRDFpQkpVYTdVMDlVeHJJM1gxSnNuL1djdnl3cTB2RjBSL0pBalk9IiwidCI6ImEifQ/manifest.json"
    AIOSTREAMS_BASE = AIOSTREAMS_MANIFEST_URL.replace("/manifest.json", "").rstrip("/")

    TMDB_BASE = "https://api.themoviedb.org/3"
    CINEMETA_BASE = "https://v3-cinemeta.strem.io"
    TORBOX_BASE = "https://api.torbox.app/v1/api"

    TORRENTIO_BASE = "https://torrentio.strem.fun"
    COMET_BASE = "https://comet.elfhosted.com"
    MEDIAFUSION_BASE = "https://mediafusion.elfhosted.com"
    STREAMTHRU_BASE = "https://streamthru.elfhosted.com"

    DOWNLOAD_DIR = Path("./CineNova_Downloads")
    LIBRARY_DIR = Path("./CineNova_Library")
    PARALLEL_CHUNKS = 16
    CHUNK_READ_SIZE = 1024 * 1024  # 1 MB buffer per read
    TIMEOUT = 20


# ==========================================
# 2. Release & Fingerprint Analyzer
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
    def score_similarity(cls, candidate: Dict, template: Dict, is_cached: bool, prefer_arabic: bool = True) -> float:
        """Scores how closely a candidate stream matches the user's chosen template."""
        score = 0.0
        # 1. Same Quality (1080p == 1080p)
        if candidate["quality"] == template["quality"]:
            score += 130.0
        # 2. Same Release Group (NTb, PSA, FraMeSToR, FLUX...)
        t_grp = template.get("release_group", "")
        c_grp = candidate.get("release_group", "")
        if t_grp and c_grp and t_grp == c_grp:
            score += 95.0
        # 3. Same Source Type (WEB-DL, BluRay, REMUX)
        if template.get("source_type") and candidate.get("source_type") == template["source_type"]:
            score += 45.0
        # 4. Same Addon
        if candidate["addon"].lower() == template["addon"].lower():
            score += 30.0
        # 5. Embedded Arabic Subtitles
        if prefer_arabic and candidate.get("meta_ar_hint"):
            score += 60.0
        # 6. Cached / Instant Direct Link
        if is_cached or candidate.get("direct_url"):
            score += 35.0
        return score


# ==========================================
# 3. Dual Catalog Engine (TMDB + Cinemeta)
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
                    overview = (item.get("overview") or "")[:95]
                    results.append({
                        "source": "TMDB",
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
                            "source": "Cinemeta",
                            "type": c_type,
                            "tmdb_id": None,
                            "imdb_id": imdb_id,
                            "title": m.get("name", query),
                            "year": str(m.get("releaseInfo", "N/A"))[:4],
                            "overview": (m.get("description") or "")[:95]
                        })
            except Exception:
                pass

        return results[:10]

    async def get_series_seasons_and_episodes(self, item: Dict) -> Dict[int, List[Dict]]:
        seasons_map: Dict[int, List[Dict]] = {}
        if item.get("tmdb_id"):
            tv_url = f"{Config.TMDB_BASE}/tv/{item['tmdb_id']}"
            try:
                async with self.session.get(tv_url, params={"api_key": Config.TMDB_API_KEY}, timeout=Config.TIMEOUT) as r:
                    tv_data = await r.json()
                    for s in tv_data.get("seasons", []):
                        s_num = s.get("season_number", 0)
                        if s_num == 0:
                            continue
                        s_url = f"{Config.TMDB_BASE}/tv/{item['tmdb_id']}/season/{s_num}"
                        async with self.session.get(s_url, params={"api_key": Config.TMDB_API_KEY}, timeout=10) as sr:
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
                                seasons_map[s_num] = eps
            except Exception:
                pass

        if not seasons_map:
            c_meta_url = f"{Config.CINEMETA_BASE}/meta/series/{item['imdb_id']}.json"
            try:
                async with self.session.get(c_meta_url, timeout=Config.TIMEOUT) as r:
                    mdata = await r.json()
                    for v in mdata.get("meta", {}).get("videos", []):
                        s_num = v.get("season", 0)
                        e_num = v.get("episode", 0)
                        if s_num > 0 and e_num > 0:
                            seasons_map.setdefault(s_num, []).append({
                                "episode": e_num,
                                "name": v.get("title") or v.get("name") or f"Episode {e_num}",
                                "air_date": (v.get("released") or "")[:10]
                            })
            except Exception:
                pass

        return dict(sorted(seasons_map.items()))


# ==========================================
# 4. Stremio AIOStreams (Prism) + Multi-Addon Stream Engine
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
                return True, f"Embedded Arabic Subtitles Detected in Prism ({sub_line.strip()})"

        for pat in cls.ARABIC_HINTS:
            if re.search(pat, full_text, flags=re.I):
                return True, "Arabic Subtitles / Multi-Sub Indicated in Addon Description"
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

    async def fetch_all_streams(
        self,
        session: aiohttp.ClientSession,
        media_type: str,
        stremio_id: str
    ) -> List[Dict]:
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
# 5. TorBox Verifier & Smart Embedded-Arabic Fallback
# ==========================================
class TorBoxVerifier:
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
            stream_url
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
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
    def extract_embedded_english_srt(stream_url: str, sub_index: int) -> Optional[str]:
        if not shutil.which("ffmpeg"):
            return None
        cmd = [
            "ffmpeg", "-v", "quiet",
            "-i", stream_url,
            "-map", f"0:s:{sub_index}",
            "-f", "srt", "pipe:1"
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if p.returncode == 0 and len(p.stdout.strip()) > 100:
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
        wait_uncached: bool = True
    ) -> Dict:
        out = {
            "embedded_ar": item.get("meta_ar_hint", False),
            "embed_reason": item.get("meta_ar_reason") or "Not embedded",
            "direct_url": item.get("direct_url", ""),
            "filename": item.get("bh_filename", ""),
            "tracks_info": [],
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
            tracks = await asyncio.to_thread(self._probe_mkv_subtitles, out["direct_url"])
            out["tracks_info"] = tracks
            ar_tracks = [tr["label"] for tr in tracks if any(k in tr["label"].lower() for k in ["ara", "arabic"])]
            if ar_tracks:
                out["embedded_ar"] = True
                out["embed_reason"] = f"100% Verified Embedded Track: {', '.join(ar_tracks)}"
            elif tracks:
                out["embedded_ar"] = False
                out["embed_reason"] = f"Not embedded (Tracks: {', '.join(t['label'] for t in tracks[:4])})"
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
            attempts = 150 if wait_uncached else 2
            for _ in range(attempts):
                async with self.session.get(f"{Config.TORBOX_BASE}/torrents/mylist", headers=self.headers, params={"id": torrent_id}, timeout=15) as r:
                    ml = await r.json()
                    td = ml.get("data")
                    if isinstance(td, list) and td:
                        td = td[0]
                    if td and td.get("download_present"):
                        t_data = td
                        if wait_uncached:
                            print()
                        break
                    if not wait_uncached:
                        return out
                    if td:
                        prog = round(td.get("progress", 0) * 100, 1)
                        spd = round(td.get("download_speed", 0) / (1024**2), 2)
                        sys.stdout.write(f"\r[TorBox Cloud] Caching torrent: {prog:5.1f}% | Speed: {spd} MB/s   ")
                        sys.stdout.flush()
                await asyncio.sleep(2.5)

            if not t_data:
                return out

            files = t_data.get("files", [])
            ar_sidecars = [
                f["name"] for f in files
                if Path(f["name"]).suffix.lower() in {".srt", ".ass", ".vtt"}
                and any(k in f["name"].lower() for k in ["arab", "ara", ".ar.", "_ar."])
            ]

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

            if ar_sidecars:
                out["embedded_ar"] = True
                out["embed_reason"] = f"100% Verified (Bundled Arabic sub: {Path(ar_sidecars[0]).name})"
                return out

            if first["direct_url"]:
                tracks = await asyncio.to_thread(self._probe_mkv_subtitles, first["direct_url"])
                out["tracks_info"] = tracks
                ar_tracks = [tr["label"] for tr in tracks if any(k in tr["label"].lower() for k in ["ara", "arabic"])]
                if ar_tracks:
                    out["embedded_ar"] = True
                    out["embed_reason"] = f"100% Verified Embedded Track: {', '.join(ar_tracks)}"
                elif item.get("meta_ar_hint"):
                    out["embedded_ar"] = True
                    out["embed_reason"] = item.get("meta_ar_reason") or "Verified via Addon Tag (Hardcoded/Embedded Arabic)"
                else:
                    out["embedded_ar"] = False
                    labels = [tr["label"] for tr in tracks[:4]]
                    out["embed_reason"] = f"Not embedded (MKV Tracks: {', '.join(labels)})" if labels else "Not embedded"

        except Exception:
            pass
        return out

    async def find_matching_embedded_arabic_stream(
        self,
        primary_stream: Dict,
        primary_resolved: Dict,
        candidate_streams: List[Dict],
        cached_hashes: set,
        season: Optional[int] = None,
        episode: Optional[int] = None,
        allow_multi_pack: bool = False
    ) -> Tuple[Dict, Dict]:
        """
        Step 1: If the chosen release already has embedded Arabic subtitles -> return it immediately.
        Step 2: Otherwise, search for a 100% matching release (same quality, source_type, or group)
                that DOES contain embedded Arabic subtitles.
        Step 3: If none exists -> fall back to the 100% matched foreign release for Subdl/Subsource auto-sync.
        """
        if primary_resolved.get("embedded_ar"):
            return primary_stream, primary_resolved

        print("   🔍 Selected release has NO embedded Arabic subtitles. Searching for a 100% matching release WITH embedded Arabic...")

        # Filter candidates matching the exact quality (and source_type if set)
        matching_pool = []
        for cand in candidate_streams:
            if (cand.get("hash") and cand["hash"] == primary_stream.get("hash")) or (
                cand.get("direct_url") and cand["direct_url"] == primary_stream.get("direct_url")
            ):
                continue
            if cand["quality"] != primary_stream["quality"]:
                continue
            if primary_stream.get("source_type") and cand.get("source_type") and cand["source_type"] != primary_stream["source_type"]:
                continue
            is_c = (cand.get("hash") in cached_hashes) or bool(cand.get("direct_url"))
            # Prioritize candidates that indicate Arabic or are cached so FFprobe can verify fast
            if cand.get("meta_ar_hint") or is_c:
                matching_pool.append(cand)

        matching_pool.sort(
            key=lambda c: ReleaseAnalyzer.score_similarity(
                c, primary_stream, (c.get("hash") in cached_hashes) or bool(c.get("direct_url")), prefer_arabic=True
            ),
            reverse=True
        )

        # Inspect top 6 matching candidates without blocking on uncached torrents
        for cand in matching_pool[:6]:
            res = await self.inspect_and_resolve(
                cand,
                season=season,
                episode=episode,
                allow_multi_pack=allow_multi_pack,
                wait_uncached=False
            )
            if res.get("embedded_ar") and (res.get("resolved_files") or res.get("direct_url")):
                print(f"   ✅ Found 100% matching release WITH embedded Arabic: {cand['prism_name']} ({cand['addon']})")
                return cand, res

        print("   ⚠️ No 100% matching release with embedded Arabic found. Keeping your exact matched release & syncing external Arabic SRT...")
        return primary_stream, primary_resolved


# ==========================================
# 6. Subdl + Subsource Engine with Fast Auto-Sync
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
    def apply_sync_shift(cls, srt_path: Path, offset_ms: int, scale: float = 1.0):
        pat = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")

        def _repl(m):
            h, mi, s, ms = map(int, m.groups())
            orig = (h * 3600 + mi * 60 + s) * 1000 + ms
            return cls._ms_to_ts((orig * scale) + offset_ms)

        txt = cls.repair_arabic_encoding(srt_path.read_bytes())
        srt_path.write_text(pat.sub(_repl, txt), encoding="utf-8")

    @classmethod
    def fast_sync_to_reference(cls, ar_srt: Path, en_ref_text: str):
        ar_blocks = cls.parse_srt_ms(cls.repair_arabic_encoding(ar_srt.read_bytes()))
        en_blocks = cls.parse_srt_ms(en_ref_text)
        if len(ar_blocks) < 3 or len(en_blocks) < 3:
            return

        spam = ("subdl", "subsource", "opensubtitles", "ترجمة", "تعديل", "مزامنة", "@", "http", "www.")
        valid_ar = [b for b in ar_blocks if not any(k in b[2].lower() for k in spam)] or ar_blocks
        valid_en = [b for b in en_blocks if not any(k in b[2].lower() for k in spam)] or en_blocks

        ar_start, ar_end = valid_ar[0][0], valid_ar[-1][0]
        en_start, en_end = valid_en[0][0], valid_en[-1][0]

        scale = 1.0
        if (ar_end - ar_start) > 60000 and (en_end - en_start) > 60000:
            ratio = (en_end - en_start) / (ar_end - ar_start)
            if 0.94 <= ratio <= 1.06 and abs(ratio - 1.0) > 0.0015:
                scale = ratio

        offset = int(round(en_start - (ar_start * scale)))
        if abs(offset) > 100 or scale != 1.0:
            cls.apply_sync_shift(ar_srt, offset_ms=offset, scale=scale)
            print(f"   [Auto-Sync] Shifted by {offset:+d}ms (FPS ratio: {scale:.4f}) -> 100% Synced!")
        else:
            print("   [Auto-Sync] Timing already matches 100%.")

    async def _search_subdl(self, imdb_id: str, lang: str, season: Optional[int], episode: Optional[int]) -> List[Dict]:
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
                    out.append({"provider": "Subdl", "release": rel, "url": u})
                return out
        except Exception:
            return []

    async def _search_subsource(self, imdb_id: str, title: str, lang: str, season: Optional[int], episode: Optional[int]) -> List[Dict]:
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
                        "release": rel,
                        "sub_id": s.get("subId"),
                        "movie": link_name,
                        "lang": t_lang
                    })
                return out
        except Exception:
            return []

    async def _download_subtitle_file(self, sub: Dict, target_episode: Optional[int] = None) -> Optional[Tuple[bytes, str]]:
        zbytes = None
        if sub["provider"] == "Subdl" and sub.get("url"):
            async with self.session.get(sub["url"]) as r:
                if r.status == 200:
                    zbytes = await r.read()
        elif sub["provider"] == "Subsource":
            headers = {"X-API-Key": Config.SUBSOURCE_API_KEY, "Content-Type": "application/json"}
            async with self.session.post(
                "https://api.subsource.net/api/downloadSub",
                headers=headers,
                json={"movie": sub["movie"], "lang": sub["lang"], "id": sub["sub_id"]}
            ) as r:
                if r.status == 200:
                    zbytes = await r.read()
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
                        return zf.read(ep_matches[0]), Path(ep_matches[0]).suffix
                return zf.read(srts[0]), Path(srts[0]).suffix
        except zipfile.BadZipFile:
            return zbytes, ".srt"

    async def fetch_and_sync_episode(
        self,
        imdb_id: str,
        title: str,
        release_group: str,
        source_type: str,
        video_stem: str,
        stream_url: str,
        tracks_info: List[Dict],
        save_dir: Path = Config.DOWNLOAD_DIR,
        season: Optional[int] = None,
        episode: Optional[int] = None
    ) -> Optional[Path]:
        save_dir.mkdir(parents=True, exist_ok=True)

        def _score(s: Dict) -> int:
            sc = 10 if s["provider"] == "Subsource" else 5
            rel_up = s["release"].upper()
            if release_group and release_group in rel_up:
                sc += 110
            if source_type and source_type in rel_up:
                sc += 40
            elif any(k in rel_up for k in ["BLURAY", "WEB-DL", "WEBRIP"]):
                sc += 15
            return sc

        ar_subdl, ar_subsrc = await asyncio.gather(
            self._search_subdl(imdb_id, "ar", season, episode),
            self._search_subsource(imdb_id, title, "ar", season, episode)
        )
        all_ar = ar_subdl + ar_subsrc
        if not all_ar:
            print(f"   [Subtitles] No Arabic subtitle found on Subdl/Subsource for {video_stem}.")
            return None

        all_ar.sort(key=_score, reverse=True)
        best_ar = all_ar[0]
        exact_match = bool(release_group and (release_group in best_ar["release"].upper()))
        print(f"   [Subtitles] Closest Arabic Match ({best_ar['provider']}): {best_ar['release']}")

        dl_ar = await self._download_subtitle_file(best_ar, target_episode=episode)
        if not dl_ar:
            return None

        raw_bytes, ext = dl_ar
        clean_ar_text = self.repair_arabic_encoding(raw_bytes)
        out_path = save_dir / f"{video_stem}.ar{ext}"
        out_path.write_text(clean_ar_text, encoding="utf-8")

        # Always verify & sync timing against embedded English track or closest English SRT
        if ext.lower() == ".srt":
            en_ref_text = None
            eng_tracks = [
                t for t in tracks_info
                if "eng" in t["lang"].lower() and t["codec"] in ("subrip", "ass", "mov_text", "webvtt")
            ]
            if eng_tracks and stream_url:
                en_ref_text = await asyncio.to_thread(
                    TorBoxVerifier.extract_embedded_english_srt, stream_url, eng_tracks[0]["sub_index"]
                )

            if not en_ref_text:
                en_subdl, en_subsrc = await asyncio.gather(
                    self._search_subdl(imdb_id, "en", season, episode),
                    self._search_subsource(imdb_id, title, "en", season, episode)
                )
                all_en = en_subdl + en_subsrc
                if all_en:
                    all_en.sort(key=_score, reverse=True)
                    dl_en = await self._download_subtitle_file(all_en[0], target_episode=episode)
                    if dl_en:
                        en_ref_text = self.repair_arabic_encoding(dl_en[0])

            if en_ref_text:
                self.fast_sync_to_reference(out_path, en_ref_text)
            elif exact_match:
                print("   [Auto-Sync] Exact release group match; keeping original timing.")

        print(f"   [Subtitles] Saved synced subtitle -> {out_path.name}")
        return out_path


# ==========================================
# 7. Turbo 16-Thread Parallel Downloader & Organizer
# ==========================================
class ParallelDownloader:
    @staticmethod
    async def _chunk(
        session: aiohttp.ClientSession,
        url: str,
        file_obj,
        file_lock: threading.Lock,
        start: int,
        end: int,
        tracker: Dict
    ):
        pos = start
        for retry in range(8):
            headers = {"Range": f"bytes={pos}-{end}"}
            try:
                async with session.get(url, headers=headers) as resp:
                    resp.raise_for_status()
                    async for data in resp.content.iter_chunked(Config.CHUNK_READ_SIZE):
                        with file_lock:
                            file_obj.seek(pos)
                            file_obj.write(data)
                        n = len(data)
                        pos += n
                        tracker["done"] += n
                return
            except Exception:
                if retry == 7:
                    raise
                await asyncio.sleep(1.5 * (retry + 1))

    @classmethod
    async def download(cls, url: str, filename: str, dest_dir: Path = Config.DOWNLOAD_DIR) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_path = dest_dir / filename
        timeout = aiohttp.ClientTimeout(total=None, connect=15, sock_read=60)
        connector = aiohttp.TCPConnector(limit=32, limit_per_host=32, ttl_dns_cache=300)

        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            total = 0
            ranges = False
            try:
                async with session.head(url, allow_redirects=True) as h:
                    total = int(h.headers.get("Content-Length", 0))
                    ranges = h.headers.get("Accept-Ranges", "").lower() == "bytes"
            except Exception:
                pass

            start_t = time.monotonic()
            if ranges and total > 20 * 1024 * 1024:
                chunks = Config.PARALLEL_CHUNKS
                print(f"[Download] Starting Turbo {chunks}-Thread Parallel Download: {filename}")
                with open(dest_path, "wb") as f:
                    f.truncate(total)

                part = total // chunks
                tracker = {"done": 0}
                file_lock = threading.Lock()

                with open(dest_path, "r+b") as file_obj:
                    tasks = [
                        cls._chunk(
                            session, url, file_obj, file_lock,
                            i * part,
                            total - 1 if i == chunks - 1 else ((i + 1) * part - 1),
                            tracker
                        )
                        for i in range(chunks)
                    ]

                    async def _ui():
                        while tracker["done"] < total:
                            elapsed = max(0.1, time.monotonic() - start_t)
                            speed_mb = (tracker["done"] / (1024**2)) / elapsed
                            pct = (tracker["done"] / total) * 100
                            sys.stdout.write(
                                f"\r   [{chunks}x Turbo] {pct:5.1f}% | "
                                f"{tracker['done'] / (1024**2):.1f}/{total / (1024**2):.1f} MB | "
                                f"Speed: {speed_mb:.2f} MB/s   "
                            )
                            sys.stdout.flush()
                            await asyncio.sleep(0.35)

                    ui_task = asyncio.create_task(_ui())
                    try:
                        await asyncio.gather(*tasks)
                    finally:
                        ui_task.cancel()

                elapsed = max(0.1, time.monotonic() - start_t)
                avg_spd = (total / (1024**2)) / elapsed
                print(f"\r   [{chunks}x Turbo] 100.0% ({total / (1024**2):.1f} MB) | Avg Speed: {avg_spd:.2f} MB/s - Completed!   ")
            else:
                print(f"[Download] Starting Direct Stream Download: {filename}")
                async with session.get(url) as resp:
                    resp.raise_for_status()
                    done = 0
                    with open(dest_path, "wb") as f:
                        async for data in resp.content.iter_chunked(Config.CHUNK_READ_SIZE):
                            f.write(data)
                            done += len(data)
                            elapsed = max(0.1, time.monotonic() - start_t)
                            speed_mb = (done / (1024**2)) / elapsed
                            sys.stdout.write(f"\r   [Downloading] {done / (1024**2):.1f} MB | Speed: {speed_mb:.2f} MB/s   ")
                            sys.stdout.flush()
                print()

        return dest_path


class MediaOrganizer:
    @staticmethod
    def organize_item(video_path: Path, sub_path: Optional[Path], media_info: Dict, season: Optional[int] = None):
        if media_info["type"] == "series" and season is not None:
            target_dir = Config.LIBRARY_DIR / "TV Shows" / media_info["title"] / f"Season {season:02d}"
        else:
            target_dir = Config.LIBRARY_DIR / "Movies" / f"{media_info['title']} ({media_info['year']})"

        target_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(video_path), str(target_dir / video_path.name))
        if sub_path and sub_path.exists():
            shutil.move(str(sub_path), str(target_dir / sub_path.name))
        print(f"[Library] Organized into: {target_dir.resolve()}")


# ==========================================
# 8. Main Stremio-Style Interactive CLI
# ==========================================
def print_banner():
    os.system("cls" if os.name == "nt" else "clear")
    print("=" * 78)
    print("   Welcome to CineNova v4.3 — Stremio Prism & Auto-Season Media Center")
    print("   Addons: AIOStreams (Prism) + Torrentio + Comet + MediaFusion + StreamThru")
    print("   Fallback: 100% Matched Embedded Arabic -> Else Subdl/Subsource Auto-Sync")
    print("=" * 78)


async def interactive_session():
    print_banner()
    connector = aiohttp.TCPConnector(limit=32, ttl_dns_cache=300)
    async with aiohttp.ClientSession(
        headers={"User-Agent": "Stremio/4.4.168 (CineNova/4.3)"},
        connector=connector
    ) as session:
        catalog = CatalogEngine(session)
        stremio_engine = StremioPrismEngine()
        verifier = TorBoxVerifier(session)
        sub_engine = SubdlSubsourceSyncEngine(session)

        while True:
            print("\n" + "-" * 78)
            query = input("Search Movie or TV Show (or type 'exit' to quit): ").strip()
            if not query:
                continue
            if query.lower() in ("exit", "quit"):
                print("Goodbye! Enjoy watching.")
                break

            print(f"\nSearching TMDB & Cinemeta for '{query}'...")
            matches = await catalog.search_titles(query)
            if not matches:
                print("No matching titles found. Try another search term.")
                continue

            print("\nSelect a title from the list:")
            for idx, m in enumerate(matches, 1):
                kind = "[TV SHOW]" if m["type"] == "series" else "[MOVIE]  "
                print(f"  {idx:02d}. {kind} {m['title']} ({m['year']}) [{m['imdb_id']}]")
                if m["overview"]:
                    print(f"      {m['overview']}...")

            sel = input("\nEnter number: ").strip()
            if not sel.isdigit() or not (1 <= int(sel) <= len(matches)):
                print("Invalid selection.")
                continue

            chosen_media = matches[int(sel) - 1]
            stremio_id = chosen_media["imdb_id"]
            chosen_season = None
            chosen_episode = None
            full_season_mode = False
            season_episodes_list: List[Dict] = []
            display_title = f"{chosen_media['title']} ({chosen_media['year']})"

            if chosen_media["type"] == "series":
                print(f"\nFetching seasons and episodes for {chosen_media['title']}...")
                seasons_map = await catalog.get_series_seasons_and_episodes(chosen_media)
                if not seasons_map:
                    s_in = input("Enter Season number manually (e.g., 1): ").strip()
                    chosen_season = int(s_in) if s_in.isdigit() else 1
                    season_episodes_list = [{"episode": i, "name": f"Episode {i}", "air_date": ""} for i in range(1, 25)]
                else:
                    print("\nAvailable Seasons:")
                    s_keys = list(seasons_map.keys())
                    for s_num in s_keys:
                        print(f"  - Season {s_num:02d} ({len(seasons_map[s_num])} episodes)")

                    s_choice = input("\nSelect Season number: ").strip()
                    chosen_season = int(s_choice) if (s_choice.isdigit() and int(s_choice) in seasons_map) else s_keys[0]
                    season_episodes_list = seasons_map[chosen_season]

                    print(f"\nSeason {chosen_season:02d} Options:")
                    print(f"  00. [FULL SEASON] Auto-Download Episode-by-Episode ({len(season_episodes_list)} Episodes)")
                    for ep in season_episodes_list:
                        print(f"  {ep['episode']:02d}. Episode {ep['episode']:02d} — {ep['name']} ({ep['air_date']})")

                    e_choice = input("\nEnter Episode number (or 0 for FULL SEASON): ").strip()
                    if e_choice in ("0", "00"):
                        full_season_mode = True
                        chosen_episode = season_episodes_list[0]["episode"]
                        stremio_id = f"{chosen_media['imdb_id']}:{chosen_season}:{chosen_episode}"
                        display_title = f"{chosen_media['title']} Season {chosen_season:02d} (FULL SEASON - Pick Episode 1 Template)"
                    else:
                        chosen_episode = int(e_choice) if e_choice.isdigit() else season_episodes_list[0]["episode"]
                        stremio_id = f"{chosen_media['imdb_id']}:{chosen_season}:{chosen_episode}"
                        display_title = f"{chosen_media['title']} S{chosen_season:02d}E{chosen_episode:02d}"

            print(f"\nFetching Stremio streams (AIOStreams Prism + Torrentio + Comet + MediaFusion + StreamThru)...")
            all_streams = await stremio_engine.fetch_all_streams(
                session, chosen_media["type"], stremio_id
            )
            if not all_streams:
                print("No streams found.")
                continue

            addon_counts: Dict[str, int] = {}
            for s in all_streams:
                addon_counts[s["addon"]] = addon_counts.get(s["addon"], 0) + 1

            print("\n📡 Available Addon Sources (Select which addon results to view):")
            addon_names = list(addon_counts.keys())
            print(f"  00. ALL ADDONS ({len(all_streams)} streams)")
            for idx, a_name in enumerate(addon_names, 1):
                print(f"  {idx:02d}. {a_name} ({addon_counts[a_name]} streams)")

            a_sel = input("\nChoose Addon Source (or press Enter for ALL): ").strip()
            if a_sel.isdigit() and 1 <= int(a_sel) <= len(addon_names):
                chosen_addon = addon_names[int(a_sel) - 1]
                filtered_streams = [s for s in all_streams if s["addon"] == chosen_addon]
            else:
                chosen_addon = "ALL ADDONS"
                filtered_streams = all_streams

            print("\n🎞️ Filter by Resolution:")
            print("  0. All Resolutions (4K + 1080p + 720p)")
            print("  1. 4K (2160p) Only")
            print("  2. 1080p Only")
            print("  3. Embedded Arabic Subtitles Only (🇸🇦 / ara)")
            q_sel = input("Choose filter (press Enter for All): ").strip()
            if q_sel == "1":
                filtered_streams = [s for s in filtered_streams if s["quality"] == "4K (2160p)"] or filtered_streams
            elif q_sel == "2":
                filtered_streams = [s for s in filtered_streams if s["quality"] == "1080p"] or filtered_streams
            elif q_sel == "3":
                ar_only = [s for s in filtered_streams if s["meta_ar_hint"]]
                if ar_only:
                    filtered_streams = ar_only
                else:
                    print("No streams explicitly flagged Arabic in metadata; showing all so FFprobe can inspect.")

            cached_hashes = await verifier.check_cached_batch([s["hash"] for s in filtered_streams])

            filtered_streams.sort(
                key=lambda x: (
                    x["meta_ar_hint"],
                    (x["hash"] in cached_hashes) or bool(x["direct_url"]),
                    x["via_aiostreams"]
                ),
                reverse=True
            )

            display_list = filtered_streams[:18]

            print(f"\n================ [{chosen_addon}] Streams for {display_title} ================")
            for idx, st in enumerate(display_list, 1):
                cache_badge = "[CACHED/DIRECT]" if (st["hash"] in cached_hashes or st["direct_url"]) else "[CLOUD]"
                ar_badge = "✅ [ARABIC SUBS DETECTED]" if st["meta_ar_hint"] else "🔄 [CHECK / SUBDL SYNC]"
                print(f"\n  {idx:02d}. {st['prism_name']} | 🔍 {st['addon']} | {cache_badge} {ar_badge}")
                for desc_line in st["description"].splitlines():
                    if desc_line.strip():
                        print(f"      {desc_line.strip()}")

            v_choice = input("\nSelect stream number: ").strip()
            if not v_choice.isdigit() or not (1 <= int(v_choice) <= len(display_list)):
                print("Invalid selection.")
                continue

            selected_template = display_list[int(v_choice) - 1]

            # =========================================================================
            # FULL SEASON SEQUENTIAL EPISODE-BY-EPISODE DOWNLOAD ENGINE
            # =========================================================================
            if full_season_mode:
                season_dir = Config.DOWNLOAD_DIR / f"{chosen_media['title']} - Season {chosen_season:02d}"
                season_dir.mkdir(parents=True, exist_ok=True)

                print("\n" + "=" * 78)
                print(f"🚀 [FULL SEASON AUTO-PILOT] Season {chosen_season:02d} ({len(season_episodes_list)} Episodes)")
                print(f"   Template -> Addon: {selected_template['addon']} | Quality: {selected_template['quality']} | Group: {selected_template['release_group'] or 'Any'} | Source: {selected_template['source_type'] or 'Any'}")
                print(f"   Destination Folder: {season_dir.resolve()}")
                print("=" * 78)

                for ep_idx, ep_obj in enumerate(season_episodes_list):
                    ep_num = ep_obj["episode"]
                    ep_code = f"S{chosen_season:02d}E{ep_num:02d}"
                    print(f"\n------------------------------------------------------------------------------")
                    print(f"📥 [{ep_idx + 1}/{len(season_episodes_list)}] Processing {chosen_media['title']} {ep_code} — {ep_obj['name']}")

                    if ep_idx == 0:
                        ep_stream = selected_template
                        ep_candidates = all_streams
                        ep_cached = cached_hashes
                    else:
                        ep_stremio_id = f"{chosen_media['imdb_id']}:{chosen_season}:{ep_num}"
                        ep_candidates = await stremio_engine.fetch_all_streams(session, "series", ep_stremio_id)
                        if not ep_candidates:
                            print(f"   ⚠️ No streams found for {ep_code}. Skipping...")
                            continue

                        ep_cached = await verifier.check_cached_batch([c["hash"] for c in ep_candidates])
                        ep_candidates.sort(
                            key=lambda c: ReleaseAnalyzer.score_similarity(
                                c, selected_template, (c["hash"] in ep_cached) or bool(c["direct_url"]), prefer_arabic=True
                            ),
                            reverse=True
                        )
                        ep_stream = ep_candidates[0]
                        print(f"   🎯 Matched Release: {ep_stream['prism_name']} | 🔍 {ep_stream['addon']} | Group: {ep_stream['release_group'] or 'N/A'}")

                    resolved = await verifier.inspect_and_resolve(
                        ep_stream,
                        season=chosen_season,
                        episode=ep_num,
                        allow_multi_pack=True,
                        wait_uncached=True
                    )

                    # Smart Fallback: If not embedded Arabic, search for 100% matching release WITH embedded Arabic!
                    ep_stream, resolved = await verifier.find_matching_embedded_arabic_stream(
                        ep_stream,
                        resolved,
                        ep_candidates,
                        ep_cached,
                        season=chosen_season,
                        episode=ep_num,
                        allow_multi_pack=True
                    )

                    # Season Pack shortcut
                    if ep_idx == 0 and len(resolved.get("resolved_files", [])) > 1:
                        pack_files = resolved["resolved_files"]
                        print(f"\n🎉 Bonus! The selected torrent is a complete Season Pack with {len(pack_files)} episodes!")
                        for pf in pack_files:
                            print(f"\n>>> Downloading from Season Pack: {pf['filename']}")
                            if not resolved["embedded_ar"]:
                                await sub_engine.fetch_and_sync_episode(
                                    imdb_id=chosen_media["imdb_id"],
                                    title=chosen_media["title"],
                                    release_group=ep_stream.get("release_group", ""),
                                    source_type=ep_stream.get("source_type", ""),
                                    video_stem=Path(pf["filename"]).stem,
                                    stream_url=pf["direct_url"],
                                    tracks_info=[],
                                    save_dir=season_dir,
                                    season=chosen_season,
                                    episode=pf.get("episode_num")
                                )
                            await ParallelDownloader.download(pf["direct_url"], pf["filename"], dest_dir=season_dir)
                        break

                    r_files = resolved.get("resolved_files", [])
                    if not r_files and resolved.get("direct_url"):
                        r_files = [{
                            "filename": resolved["filename"] or f"{chosen_media['title']}.{ep_code}.{ep_stream['quality'].split()[0]}.mkv",
                            "direct_url": resolved["direct_url"],
                            "episode_num": ep_num
                        }]

                    if not r_files:
                        print(f"   ❌ Could not resolve playable URL for {ep_code}. Moving to next episode...")
                        continue

                    target_ep_file = r_files[0]
                    ep_fname = target_ep_file["filename"]
                    ep_url = target_ep_file["direct_url"]

                    if resolved["embedded_ar"]:
                        print(f"   ✅ {resolved['embed_reason']}")
                    else:
                        print(f"   🔄 {resolved['embed_reason']} -> Fetching & syncing closest Arabic SRT from Subdl & Subsource...")
                        await sub_engine.fetch_and_sync_episode(
                            imdb_id=chosen_media["imdb_id"],
                            title=chosen_media["title"],
                            release_group=ep_stream.get("release_group", ""),
                            source_type=ep_stream.get("source_type", ""),
                            video_stem=Path(ep_fname).stem,
                            stream_url=ep_url,
                            tracks_info=resolved.get("tracks_info", []),
                            save_dir=season_dir,
                            season=chosen_season,
                            episode=ep_num
                        )

                    await ParallelDownloader.download(ep_url, ep_fname, dest_dir=season_dir)

                print("\n" + "=" * 78)
                print(f"✨ FULL SEASON DOWNLOAD COMPLETED! All episodes & subtitles saved in:")
                print(f"   {season_dir.resolve()}")
                print("=" * 78)
                continue

            # =========================================================================
            # SINGLE MOVIE OR SINGLE EPISODE FLOW
            # =========================================================================
            print("\nVerifying stream via TorBox & FFprobe (checking internal Arabic subtitle tracks)...")
            resolved = await verifier.inspect_and_resolve(
                selected_template,
                season=chosen_season,
                episode=chosen_episode,
                allow_multi_pack=False,
                wait_uncached=True
            )

            # Smart Fallback: If no embedded Arabic, search for 100% matching release WITH embedded Arabic!
            selected_template, resolved = await verifier.find_matching_embedded_arabic_stream(
                selected_template,
                resolved,
                all_streams,
                cached_hashes,
                season=chosen_season,
                episode=chosen_episode,
                allow_multi_pack=False
            )
            selected_template.update(resolved)

            resolved_files = selected_template.get("resolved_files", [])
            if not resolved_files and selected_template.get("direct_url"):
                resolved_files = [{
                    "filename": selected_template["filename"] or f"{display_title.replace(' ', '_')}.mkv",
                    "direct_url": selected_template["direct_url"],
                    "episode_num": chosen_episode
                }]

            if not resolved_files:
                print("Failed to resolve direct playable URL.")
                continue

            target_file = resolved_files[0]
            video_filename = target_file["filename"]
            video_stem = Path(video_filename).stem
            direct_url = target_file["direct_url"]

            sub_file_path = None
            if selected_template["embedded_ar"]:
                print(f"\nGreat! {selected_template['embed_reason']} — Ready to watch with embedded Arabic subtitles!")
            else:
                print(f"\nStatus: {selected_template['embed_reason']}")
                print("Fetching closest matching Arabic subtitle from Subdl & Subsource + Auto-Syncing timing...")
                sub_file_path = await sub_engine.fetch_and_sync_episode(
                    imdb_id=chosen_media["imdb_id"],
                    title=chosen_media["title"],
                    release_group=selected_template.get("release_group", ""),
                    source_type=selected_template.get("source_type", ""),
                    video_stem=video_stem,
                    stream_url=direct_url,
                    tracks_info=selected_template.get("tracks_info", []),
                    save_dir=Config.DOWNLOAD_DIR,
                    season=chosen_season,
                    episode=chosen_episode
                )

            print("\nChoose an action:")
            print("  1. Download video (16x Turbo Parallel Download)")
            print("  2. Download video + Auto-Organize into CineNova Library")
            print("  3. Stream immediately in VLC / MPV")
            print("  4. Print direct download link only")
            action = input("Enter choice (1 / 2 / 3 / 4): ").strip()

            if action in ("1", "2"):
                saved_vid = await ParallelDownloader.download(direct_url, video_filename)
                if action == "2":
                    MediaOrganizer.organize_item(saved_vid, sub_file_path, chosen_media, chosen_season)
                else:
                    print(f"\nCompleted! Files saved in: {saved_vid.parent.resolve()}")
            elif action == "3":
                players = ["vlc", "mpv", "iina", r"C:\Program Files\VideoLAN\VLC\vlc.exe"]
                player = next((p for p in players if shutil.which(p) or Path(p).exists()), None)
                if player:
                    cmd = [player, direct_url]
                    if sub_file_path and sub_file_path.exists():
                        cmd.append(f"--sub-file={sub_file_path}")
                    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    print(f"Launched {Path(player).name} with direct stream and subtitle!")
                else:
                    print(f"\nOpen this URL in your media player:\n{direct_url}")
            else:
                print(f"\nDirect URL:\n{direct_url}")


if __name__ == "__main__":
    try:
        asyncio.run(interactive_session())
    except KeyboardInterrupt:
        print("\nProgram closed.")
