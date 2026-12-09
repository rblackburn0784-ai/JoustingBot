# v2.9.8g1 — Cinematic Jousting Experience

The hosted Discord menu and train/accept/replay slash commands now consume
the same saved PostgreSQL match journal. Presentation is independent of
combat, economy and injury writes. Validate pass order, points and winner
before rendering. Use original six intro templates, original five-phase
per-pass choreography, calibrated side-on sprite renderer and original red
or blue victory artwork. Neutral draw/missing-art scorecard remains. The
winning seat is derived from validated scores, not duplicate display names.
Use recorded horse appearance and injury events, not the current profile.
Disable legacy player coat overrides and legacy guild title lookup; NPC
heraldry remains, player achievement standards await hosted title migration.

Private QA only: edits the same ephemeral response, removes controls during
playback, and restores home/replay controls for menu-origin matches. Slash
commands remain accessible. Reduced motion is selectable per menu session or
slash invocation, or enforced by JOUST_BROADCAST_REDUCED_MOTION. Static
outcome frames replace animated passes in reduced motion. No public broadcast
yet. One cinematic per process limits CPU/memory contention; busy requests
receive text results. Render each pass off-thread, use an isolated temporary
directory, remove clips, cap attachments at 7500 KiB. No pre-rendered future
pass spoilers. An interrupted animation advances to the saved final result;
if editing fails, attempt a private recovery recap. Never rerun combat.

Automated tests cover journal validation, duplicate display names, recorded
coats and injuries, same-message transitions, reduced-motion selection and
render failure recovery. Mocked transport is not live Discord acceptance.
Original graphics are verified on the running web foundation, but actual
gateway image alignment/timing, accessibility and upload behavior must be
checked in private QA. Do not start the gateway or open public registration.
