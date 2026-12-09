"""Versioned static PNG distribution, independent of player data.

Build a manifest from the original local art. Pin its SHA-256 in Railway and
hydrate original renderer paths at startup. No remote URL comes from a player.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit, quote
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPRedirectHandler, Request

from PIL import Image
from services.asset_health import _specs, audit_assets, BASE

MAX_FILE = 50_000_000
MAX_TOTAL = 2_000_000_000
MAX_ENTRIES = 3000
MAX_MANIFEST = 2_000_000
SHA = re.compile(r"[0-9a-f]{64}")
EXACT = {p for _, paths, _, _ in _specs() for p in paths}
EXTRA = (
    re.compile(r"assets/ui/arenas/(royal_lists|muddy_field|frozen_ground|wind_swept|festival_arena|war_torn)\.png"),
    re.compile(r"assets/jousting/horses/(Bay|Black|Chestnut|Grey|White)/(Idle|Gallop|Rear|Refusal|Slip)/[a-z]+_[0-9]{2,3}\.png"),
    re.compile(r"assets/jousting/knights/(red|blue)_knight/(gallop|impact|lower_lance|unhorsed)/(red|blue)_knight_(gallop|impact|lower_lance|unhorsed)_(left|right)_[0-9]{2,3}\.png"),
    re.compile(r"assets/jousting/effects/animation_frames/(dust_1|dust_2|splinter|impact_flash|stars)/[a-z0-9_]+_[0-9]{2,3}\.png"),
    re.compile(r"assets/jousting/crowd_masks/(left|centre|right)\.png"),
    re.compile(r"assets/jousting/props/variants/[a-z0-9_]+\.png"),
    re.compile(r"assets/broadcast/(intro|final|arena_[a-z_]+)\.png"),
)


class AssetError(ValueError):
    pass


class AssetDownloadError(AssetError):
    """Safe public object diagnostic; never includes response bodies or headers."""
    def __init__(self, url, status):
        path = urlsplit(url).path
        # Only the public manifest or content-addressed filename may be logged.
        match = re.search(r"(?:^|/)(manifest\.json|objects/[0-9a-f]{64}\.png)$", path)
        label = match.group(1) if match else "artwork object"
        super().__init__(f"{status} for {label}")


def allowed_path(path):
    if not isinstance(path,str) or len(path)>200:
        return False
    if path in EXACT:
        return True
    if not any(pattern.fullmatch(path) for pattern in EXTRA):
        return False
    parts = path.split("/")
    if parts[2]=="horses":
        return parts[-1].startswith(parts[-2].lower()+"_")
    if parts[2]=="knights":
        return parts[-1].startswith(parts[-3]+"_"+parts[-2]+"_")
    if parts[2]=="effects":
        return parts[-1].startswith(parts[-2]+"_")
    return True


def safe_path(root, relative):
    if not allowed_path(relative):
        raise AssetError("Disallowed artwork path")
    root = Path(root).resolve()
    current = root
    for part in relative.split("/"):
        current = current / part
        if current.is_symlink():
            raise AssetError("Symlink artwork path")
    return current


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inspect_png(data, relative):
    if not 0<len(data)<=MAX_FILE:
        raise AssetError("Artwork size outside limits")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format!="PNG" or not 0<im.width<=8192 or not 0<im.height<=8192:
                raise AssetError("Invalid PNG or dimensions")
            dims = im.size
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            if any(relative in paths and alpha for _,paths,alpha,_ in _specs()) or (
                "/horses/" in relative or "/knights/" in relative or "/effects/" in relative
                or "/props/variants/" in relative
            ):
                if "A" not in im.getbands() or im.getchannel("A").getextrema()[0]==255:
                    raise AssetError("Sprite requires transparency")
    except (OSError,RuntimeError,SyntaxError,Image.DecompressionBombError) as exc:
        raise AssetError("Invalid artwork PNG") from exc
    return dims


def manifest_for(root=BASE):
    root = Path(root)
    report = audit_assets(root)
    if report["errors"]:
        raise AssetError("Original artwork audit contains errors")
    entries = []
    for folder in ("assets","title_banners"):
        for path in sorted((root/folder).rglob("*.png")):
            relative = path.relative_to(root).as_posix()
            if not allowed_path(relative):
                continue
            source = safe_path(root,relative)
            if source.stat().st_size>MAX_FILE:
                raise AssetError("Artwork exceeds size limit")
            data = source.read_bytes()
            width,height = inspect_png(data,relative)
            entries.append({"path":relative,"sha256":digest(data),"bytes":len(data),
                            "width":width,"height":height})
    manifest = {"format":1,"files":sorted(entries,key=lambda item:item["path"])}
    validate_manifest(manifest)
    return manifest,report


def validate_manifest(manifest):
    if not isinstance(manifest,dict) or manifest.get("format")!=1 or not isinstance(manifest.get("files"),list):
        raise AssetError("Unknown artwork manifest")
    entries = manifest["files"]
    if len(entries)>MAX_ENTRIES:
        raise AssetError("Too many artwork entries")
    seen,total = set(),0
    for item in entries:
        if not isinstance(item,dict):
            raise AssetError("Invalid artwork entry")
        path = item.get("path")
        sha = item.get("sha256")
        size = item.get("bytes")
        if not allowed_path(path) or path in seen or not isinstance(sha,str) or not SHA.fullmatch(sha):
            raise AssetError("Invalid artwork path or checksum")
        if type(size) is not int or not 0<size<=MAX_FILE:
            raise AssetError("Invalid artwork size")
        if any(type(item.get(k)) is not int or not 0<item[k]<=8192 for k in ("width","height")):
            raise AssetError("Invalid artwork dimensions")
        seen.add(path)
        total += size
    if total>MAX_TOTAL:
        raise AssetError("Artwork pack exceeds size limit")
    return entries


def manifest_bytes(manifest):
    validate_manifest(manifest)
    return (json.dumps(manifest,sort_keys=True,separators=(",",":"))+"\n").encode()


def base_url(value):
    try:
        u = urlsplit(value)
        if (u.scheme!="https" or not u.hostname or u.username or u.password
                or u.port not in (None,443) or u.query or u.fragment
                or not re.fullmatch(r"(/[A-Za-z0-9_-]+)*/?",u.path)):
            raise AssetError("Invalid HTTPS artwork origin")
        return value.rstrip("/")
    except (ValueError,TypeError,AttributeError):
        raise AssetError("Invalid HTTPS artwork origin") from None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def fetch(url,limit):
    request = Request(url,headers={"User-Agent":"JoustingBot-Assets/2.9.8e"})
    try:
        with build_opener(NoRedirect()).open(request,timeout=20) as response:
            data = response.read(limit+1)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise AssetDownloadError(url, f"HTTP {code}") from None
    except (URLError, TimeoutError):
        raise AssetDownloadError(url, "Network failure") from None
    if len(data)>limit:
        raise AssetError("Artwork download exceeds size limit")
    return data


def load_remote(origin,pin,*,reader=fetch):
    origin = base_url(origin)
    if not isinstance(pin,str) or not SHA.fullmatch(pin):
        raise AssetError("Pinned manifest SHA-256 required")
    raw = reader(origin+"/manifest.json",MAX_MANIFEST)
    if digest(raw)!=pin:
        raise AssetError("Manifest checksum mismatch")
    try:
        manifest = json.loads(raw)
    except (ValueError,UnicodeError):
        raise AssetError("Invalid manifest JSON") from None
    validate_manifest(manifest)
    return manifest


def object_url(origin,item):
    if not allowed_path(item.get("path")) or not SHA.fullmatch(str(item.get("sha256",""))):
        raise AssetError("Invalid artwork entry")
    # Immutable content-addressed URLs shared by browsers and server cache.
    return base_url(origin)+"/objects/"+item["sha256"]+".png"


def verify_entry(data,item):
    if len(data)!=item["bytes"] or digest(data)!=item["sha256"]:
        raise AssetError("Artwork checksum mismatch")
    if inspect_png(data,item["path"])!=(item["width"],item["height"]):
        raise AssetError("Artwork dimensions mismatch")


def hydrate(root,origin,pin,*,reader=fetch):
    manifest = load_remote(origin,pin,reader=reader)
    entries = validate_manifest(manifest)
    root = Path(root)
    # Stage every changed object before modifying the renderer tree. A failed
    # download cannot overwrite any original asset. Never delete local art.
    installed,cached = 0,0
    with tempfile.TemporaryDirectory(prefix="joust-art-") as tmp:
        pending = []
        staged_objects = {}
        for index,item in enumerate(entries):
            dest = safe_path(root,item["path"])
            if dest.is_file() and dest.stat().st_size==item["bytes"] and digest(dest.read_bytes())==item["sha256"]:
                cached += 1
                continue
            sha = item["sha256"]
            staged = staged_objects.get(sha)
            if staged is None:
                data = reader(object_url(origin,item),item["bytes"])
                verify_entry(data,item)
                staged = Path(tmp)/str(index)
                staged.write_bytes(data)
                staged_objects[sha] = staged
            else:
                verify_entry(staged.read_bytes(),item)
            pending.append((staged,item))
        for staged,item in pending:
            dest = safe_path(root,item["path"])
            dest.parent.mkdir(parents=True,exist_ok=True)
            # Temp file on target filesystem, then atomic per-file rename.
            with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as out:
                temp = Path(out.name)
                try:
                    out.write(staged.read_bytes())
                    out.close()
                    os.replace(temp,dest)
                finally:
                    temp.unlink(missing_ok=True)
            installed += 1
    return {"downloaded":installed,"cached":cached,"audit":audit_assets(root)}


def export_pack(root,destination,*,strict=True):
    manifest,report = manifest_for(root)
    if strict and not report["ready_for_full_graphics"]:
        raise AssetError("Original artwork incomplete; run the asset audit")
    destination = Path(destination)
    if destination.exists():
        raise AssetError("Use a new empty export directory")
    destination.mkdir(parents=True)
    (destination/"objects").mkdir()
    for item in manifest["files"]:
        data = safe_path(root,item["path"]).read_bytes()
        verify_entry(data,item)
        (destination/"objects"/(item["sha256"]+".png")).write_bytes(data)
    raw = manifest_bytes(manifest)
    (destination/"manifest.json").write_bytes(raw)
    return digest(raw),report
