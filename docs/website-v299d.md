# v2.9.9d — Royal Stables

Website horse creation uses the original free creation, 24-point pool and
1–10 bounds, with breed suggestions and all five original coat images.
Coat selection is cosmetic and does not modify base attributes. Creation
receipts are recorded in existing horse details to prevent duplicate form
submissions; existing Discord creation is unchanged. Owned stable list is
paginated, with per-mount records, explicit active mount selection and
equipment inspection. No horse deletion or equipment purchasing is added.

Grooming uses the original shared daily UTC restriction (+3 bond); completed
jousts add +2, score caps at 100, and 40 bond grants +1 obedience. The
mount's chronicle uses the same verified competitive history as Discord;
NPC training counts toward bond, not competitive results. All writes
require active account/session, CSRF and exact origin, and reuse existing
ownership and active-challenge guards. Horse IDs are never trusted for
authorization. No schema migration. Current throttler remains private QA
in-memory. No live production changes made by this build alone.

Tests include duplicate creation form submission, invalid allocations,
ownership attacks, grooming across both interfaces, shared bound mount,
revocation and desktop/mobile visual fixtures using pinned art. Actual
live authenticated browser interactions remain for QA. Deploy only web
service and retain dual-stack listener and HTTPS origin.
