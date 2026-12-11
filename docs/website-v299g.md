# v2.9.9g — The Cinematic Jousting Experience

Website match playback is driven by the immutable saved journal. Original
arena introductions, layered sprites, horse coats, banners, crowd masks,
barrier and props, collision effects and final scorecards are reused.
Each pass is a 26-frame 640x360-per-frame WebP sheet with original phase
timings; the canvas player can truly pause, jump between passes, restart,
skip to final and enter full screen where supported. The score changes at
the recorded outcome phase. Reduced motion uses a single static outcome
image and respects the OS preference. The full text recap stays available,
even without JavaScript or when artwork is unavailable.

Media endpoints authorize membership via the shared replay service on every
request, including cached responses and after rendering. No combat, rewards
or DB mutation during playback. The cache is process-local, private,
24 MiB / 32 entries, with one render worker, 7.5 MiB per response limit.
Busy renders return 503 with retry guidance; clients load one chapter at a
time. No video encoder, new art or schema migration. Existing Discord
renderer stays unchanged. Fixed website winner text to use recorded scores
rather than treating a knight name as a seat identifier.

Acceptance includes synthetic original art render, all five coats, score
manifest, invalid journal fallback, cache limits, private HTTP media,
revoked sessions and browser playback controls on desktop/mobile. Live
visual review and Railway latency tests are still required before public
release. Preserve the prior private QA deployment until verified.
