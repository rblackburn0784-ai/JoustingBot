# v2.9.8e — Graphical Asset Infrastructure

The original PNGs stay unchanged, including transparency, dimensions and
case-sensitive sprite paths. The existing Pillow renderers continue using
their original local directories and scene layout. This release adds a
content-addressed distribution pack and opt-in startup hydration. The
website can later use the same manifest object URLs; no public routes yet.

## Prepare the full original art

From the current local checkout after pulling main and installing requirements:

    python tools/audit_assets_v294.py --strict
    python tools/export_art_v298e.py --output ../joust-art-v1

The exporter refuses missing required art unless explicitly given
--allow-incomplete. The audit checks 126 minimum required slots, not all
possible optional numbered frames. Only approved public PNG paths are copied;
no JSON player mappings, secrets, code, logs or storage. Keep the existing
scene_layout.json and visual_mapping.json in source control (do not publish
private player mappings). The exporter prints the manifest SHA-256.

## R2 publication (manual until Cloudflare account access is available)

Create a dedicated Jousting Bot R2 bucket and enable an HTTPS public custom
domain (development r2.dev can be used for testing). Upload the contents of
joust-art-v1 under a new prefix such as joust-v1, preserving objects/ and
manifest.json. Use your local R2 credentials via your chosen S3 tool, never
paste credentials in chat or commit them. Object paths are SHA-256 addressed;
set Content-Type image/png and Cache-Control public,max-age=31536000,immutable
for objects. Set the manifest Content-Type application/json and no-cache.
Never overwrite an immutable release prefix; use a new prefix for updates.
Publish only original artwork intended for public viewing.

Set these service variables on each renderer host (only the web foundation
currently runs):

    JOUST_ASSET_BASE_URL=https://YOUR-ART-HOST/joust-v1
    JOUST_ASSET_MANIFEST_SHA256=<printed digest>
    JOUST_REQUIRE_FULL_ART=true

With both origin and pin set, startup validates the manifest and downloads
missing/different files, with size, path, format, transparency and checksum
verification. Redirects are disabled. A download failure prevents startup
before any downloaded files are installed; individual local replacements
are atomic. Existing matching bytes are reused. No artwork is deleted.
Do not configure an untrusted origin. A fresh ephemeral Railway container
will hydrate again; caching persists only within its filesystem lifetime.
Without R2 variables, bundled art and existing fallbacks remain available.
No R2 credentials are required for reading public art.

## Replay integration

The read-only journal adapter validates pass order, scores and equipment, then
uses the existing broadcast planner and sprite renderer. Adapters must first
authorize via CombatStore.replay. Hosted title banners and final cinematic
UI integration still require work. Generated replays are not uploaded to
public object storage. No gameplay state is written, and no new combat is run.
Visual calibration with the actual full art set remains a manual acceptance
requirement. No live R2 bucket was provisioned by this code change.
