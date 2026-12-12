# v2.9.9k1 — The Minstrel's Collection

An optional medieval songbook on authenticated gameplay pages. Previous,
next, play/pause, track selection, cover artwork, seeking, volume, mute,
shuffle and repeat. Starts silent on a fresh tab. Same-tab sessionStorage
remembers track, playhead and settings; on a page navigation it attempts to
resume previously requested playback. There is a short interruption during
full-page loads, and autoplay restrictions may require pressing Play again.
No account data in browser storage, no gameplay calls or schema changes.
Sign-out clears the playback state. No music on login or Council pages.

## Install your Suno soundtrack

1. Export the tracks you have permission to use as MP3 and their square
   covers as PNG/WebP/JPG. Use a dedicated public R2 bucket, not the pinned
   gameplay artwork manifest. Use a short lowercase filename with no spaces.
2. Upload e.g. tracks/royal_lists.mp3 and covers/royal_lists.webp. Set the
   correct audio/mpeg and image content types and allow range requests.
3. On **jousting-web only**, set JOUST_MUSIC_BASE_URL to the exact public
   HTTPS pub-<32 lowercase hex digits>.r2.dev origin. Set
   JOUST_MUSIC_CATALOGUE to the JSON array described by the sample file.
   Only the declared origin is added to media/image CSP. No external script,
   unsafe-eval, server proxy, or broad wildcard is allowed. Up to 30 tracks.
4. Redeploy the website. Verify actual track playback, seeking, cover
   rendering, mobile controls and resource use. R2 objects are public.

The example catalogue lists illustrative titles only, not actual uploaded
songs. Replace it with your real tracks before setting the variable.
Without valid configuration the player stays hidden (unless the old optional
local realm.mp3 exists). Local fallback supports bounded single HTTP ranges,
maximum 8 MiB. Browser volume behavior depends on the device. No audio assets,
R2 bucket or live credentials are created in this release. Sound effects,
uninterrupted persistent shell playback and a live listening test remain
separate tasks. No changes to Discord or PostgreSQL.
