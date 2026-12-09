# v2.9.8g4 — Achievements, Banners & Daily Objectives

Schema 5 adds equipped titles, daily claim receipts and loadout presets.
Original 30 title rules and eight non-equippable tournament achievements
are evaluated against verified SQL journals and event snapshots, with earned
dates materialized on honours access/equip. No training credit for competitive
titles. One earned title may be equipped; banners are snapshotted before
match completion and reused on replays. Older journals remain bannerless.
NPC heraldry remains independent.

Daily goals use the original UTC rotation, 3/5/8 cosmetic renown; claim once
per goal per day, no currency or combat gains. Balanced/Defensive/Speed
presets store gear, mount and preferred tactics, revalidate ownership and
require original bound mount; apply atomically. Menus expose title previews,
trophies, daily goals, presets, eight leaderboards, House missions, arena
champions and Circuit Chronicle. No public gateway activation. Original
30 R2 PNGs reused. Live rendering and Discord acceptance remain pending.
Legacy honorary progression standards and stat respec remain future parity
work. No production migration until CI and explicit deployment.
