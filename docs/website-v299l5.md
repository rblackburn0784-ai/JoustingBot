# v2.9.9l5 — Royal Minstrel cabinet and cache-safe assets

Live feedback showed the previous full-width in-flow panel after v2.9.9l4
was deployed. Railway confirmed the corrected release and chamber script were
running; the old stylesheet used the same URL and one-hour cache lifetime,
making stale client CSS the likely explanation, not a verified client trace.
The new HTML requests distinct versioned stylesheet and player/navigation
script URLs; older URLs still work with revalidation. Music is now after
the main content in DOM order, in a fixed single-row 390px maximum strip.
The separate scrollable oak/brass cabinet opens above it, with a close
button and Escape support. New loads start collapsed regardless of prior
expanded setting. Existing playback intent, current song, volume, mute and
repeat preferences are preserved. Navigation still uses the original audio
element and server-validated requests. No OAuth, data or R2 changes.
Browser acceptance checks the actual bottom and left geometry, collapsed
height, upward panel opening, stable strip position, close control, old
stylesheet cache isolation, and continuous playback on desktop and mobile.
