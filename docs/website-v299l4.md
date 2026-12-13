# v2.9.9l4 — Continuous Minstrel

The original player restored its playhead but recreated audio on every full
page navigation. The new fixed bottom-left cabinet keeps the original audio
element mounted when switching authenticated chambers (including account and
Royal Council) and submitting same-origin gameplay forms. Back/forward also
fetch fresh server-rendered pages. A small allowlist reinitializes page-local
scripts; cinematic playback is stopped and cleaned up before navigation.
No client-side rewards or cached private HTML. POSTs are never automatically
retried, and native form validation, CSRF, roles and DB checks remain enforced.
Authentication, logout, external links and hard reloads are full navigations;
music does not persist across those boundaries. An unsuccessful POST reports
that the record must be checked before retrying.

First authenticated page attempts playback at 30%; autoplay restrictions
can block sound, in which case Play or the next trusted chamber click starts
it. Explicit pause and mute persist during navigation. New v2 preference key
applies the new default once; subsequent volume changes are remembered.
The cabinet retains the actual 15-track R2 catalogue and cover art. No
Discord, OAuth, R2 configuration or database schema changes.
Browser tests use silent synthetic audio and a simulated gameplay POST.
Real-device and live listening remain required.
