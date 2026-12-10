# v2.9.9e — The Royal Armoury

All 28 original catalogue entries across eight equipment slots. Free
non-unlock equipment remains available; 11 progression unlocks retain their
original costs and verified career requirements. Merchant confirmation is
a read-only page; POST purchases use server-side item key, price, history,
balance and ownership. Repeated purchases cannot deduct gold twice. Purchase
does not equip an item. Slot-specific comparison shows raw catalogue
modifiers and differences, not estimated win probabilities. Horse equipment
is selected by owned horse; stable links reach all mounts even if the
armoury overview shows only the first 50. Existing R2 scenes are reused;
there are no individual equipment illustrations or simulated gear overlays.

Three original presets (Balanced, Defensive, Speed) save all eight slots,
bound horse and preferred tactics. Apply requires the original bound horse.
Replace/delete use explicitly labelled buttons, with shared server checks.
Existing accounts, gold and inventories remain in schema 6. All mutations
use the session-bound account lock, CSRF, exact origin, shared challenge
guards and existing economy service. No new migrations or changes to the
pinned Discord deployment. Rate limits are private-QA single-instance only.

HTTP integration tests exercise actual earned gold via six server-generated
competitive matches in a disposable schema, purchase and duplicate rejection,
forged price, wrong slot/horse, equipment presets and revoked sessions.
Browser fixtures cover the merchant, equipment slots, comparison, confirmation
and preset ledger on desktop/mobile using pinned artwork. Live acceptance
and public backup policy remain outstanding. Deploy only web after verification.
