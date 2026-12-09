"""Private, read-only cinematic presentation of an authorized saved match.

This module has no database or combat mutation calls. The caller must obtain
the journal from an authenticated CombatStore train/accept/replay operation.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import io
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import discord

from services import arena_intro,broadcast_art
from services.live_banner_art import NPC_BY_ID,entrant_banner_key
from services.live_sprite_renderer import render_live_pass
from services.shared_replay import replay_inputs
from services.sprite_engine import AssetCatalog

LOG = logging.getLogger("joust.playback")
MAX_BYTES = 7500*1024
# One full cinematic per process. Busy players still receive their saved result.
_RENDER_SLOT = asyncio.Semaphore(1)


@dataclass(frozen=True)
class Cinematic:
    journal: dict
    reduced_motion: bool = False


def prepare(journal):
    result,a,b,arena = replay_inputs(journal)
    # Explicit result-side metadata avoids ambiguous duplicate display names.
    result.winner_side = "a" if result.score_a>result.score_b else "b" if result.score_b>result.score_a else "draw"
    counts = {s:sum(1 for event in journal.get("injuries",[]) if event["user_id"]==f.user_id)
              for s,f in (("a",a),("b",b))}
    def horse(side,fighter):
        raw = journal[side]
        return SimpleNamespace(name=fighter.horse_name,breed=fighter.horse_breed,
                               sprite_coat=raw.get("visual_coat"))
    prepared = SimpleNamespace(arena_key=arena,mode=journal["mode"],guild_id=None,
        fighter_a=a,fighter_b=b,horse_a=horse("a",a),horse_b=horse("b",b),
        knight_a=SimpleNamespace(name=a.knight_name),knight_b=SimpleNamespace(name=b.knight_name),
        banner_a=journal["a"].get("banner_key"),banner_b=journal["b"].get("banner_key"),
        scorecard_injuries=counts,intro_event_type=journal.get("intro_event_type",""))
    return result,prepared


def final_embed(journal,result,note=""):
    a,b=journal["a"],journal["b"]
    winner="Draw" if result.winner_side=="draw" else f"{result.winner} ({'Red' if result.winner_side=='a' else 'Blue'})"
    e=discord.Embed(title="🏆 The Grand Lists — Final Result",colour=0xB78B48,
        description=f"**Red: {a['knight']} — {a['score']}**\n**Blue: {b['knight']} — {b['score']}**\nWinner: **{winner}**\n{result.arena_name}")
    e.add_field(name="Recorded passes",value="\n".join(f"Pass {p.pass_no}: {p.result} (+{p.points_a}/+{p.points_b})" for p in result.passes)[:1000],inline=False)
    wounds=journal.get("injuries",[])
    if wounds:
        e.add_field(name="New injuries",value="\n".join(f"{'Red' if w['user_id']==a['user_id'] else 'Blue'}: {w['key'].replace('_',' ')}" for w in wounds)[:1000],inline=False)
    if journal.get("tournament_tiebreak"):
        e.add_field(name="Marshal decision",value=f"Knight #{journal['advancing_knight_id']} advances by seeded tiebreak.",inline=False)
    if note:
        e.add_field(name="Playback",value=note,inline=False)
    e.set_footer(text="Match ID: "+str(journal["id"]))
    return e


async def edit_screen(it,embed,data=None,filename="lists.png",view=None):
    files=[]
    try:
        if data and len(data)<=MAX_BYTES:
            files=[discord.File(io.BytesIO(data),filename=filename)]
            embed.set_image(url="attachment://"+filename)
        await it.edit_original_response(content=None,embed=embed,attachments=files,view=view)
    finally:
        for f in files:
            f.close()


def _clip(result,prepared,atlas,log,before,after,reduced):
    a,b=prepared.fighter_a,prepared.fighter_b
    # Temporary directory is owned by the synchronous worker, including
    # cancellation/error cases. No shared render files can be orphaned.
    with TemporaryDirectory(prefix="joust-pass-") as tmp:
        clip=render_live_pass(result,a,b,prepared.arena_key,log,before,after,
            atlas=atlas,horse_a=prepared.horse_a,horse_b=prepared.horse_b,
            reduced_motion=reduced,max_kib=7500,render_dir=Path(tmp),
            banner_a=entrant_banner_key(a,None) if a.user_id in NPC_BY_ID else prepared.banner_a,
            banner_b=entrant_banner_key(b,None) if b.user_id in NPC_BY_ID else prepared.banner_b,
            npc_a=a.user_id in NPC_BY_ID,npc_b=b.user_id in NPC_BY_ID)
        data=clip.path.read_bytes()
        if len(data)>MAX_BYTES:
            raise ValueError("Oversize pass")
        return data,clip.duration_ms,"png" if reduced else "gif"


async def play(it,request,*,view=None,sleep=asyncio.sleep):
    journal=request.journal
    result,prepared=prepare(journal)
    reduced=request.reduced_motion or os.getenv("JOUST_BROADCAST_REDUCED_MOTION","").lower() in ("1","true","yes","on")
    note=""
    final_data=None
    if _RENDER_SLOT.locked():
        note="Cinematic renderer busy. The saved result is shown below; replay later."
    else:
        async with _RENDER_SLOT:
            try:
                atlas=AssetCatalog()
                # Hosted IDs are not legacy Discord IDs; never apply the local
                # visual_mapping player overrides to an internal knight ID.
                atlas.player_coat.clear()
                intro=await asyncio.to_thread(arena_intro.render,prepared,banner_a=prepared.banner_a,banner_b=prepared.banner_b)
                if intro:
                    e=discord.Embed(title="🏰 The Challengers",description=f"Red: **{result.fighter_a}** vs Blue: **{result.fighter_b}**\n{result.arena_name}",colour=0xB78B48)
                    await edit_screen(it,e,intro,"lists_intro.png")
                    await sleep(1.0 if reduced else 2.7)
                before=(0,0)
                for log in result.passes:
                    after=(before[0]+log.points_a,before[1]+log.points_b)
                    data,ms,ext=await asyncio.to_thread(_clip,result,prepared,atlas,log,before,after,reduced)
                    e=discord.Embed(title=f"🏇 The Grand Lists — Pass {log.pass_no}",
                        description=f"Red: **{result.fighter_a}** vs Blue: **{result.fighter_b}**\n{result.arena_name}",
                        colour=0xB78B48)
                    await edit_screen(it,e,data,f"lists_pass_{log.pass_no}.{ext}")
                    await sleep(ms/1000+.9)
                    before=after
            except Exception as exc:
                LOG.warning("Cinematic interrupted (%s)",type(exc).__name__)
                note="Animation interrupted. The recorded match result is unchanged."
            try:
                final_data=await asyncio.to_thread(broadcast_art.final,result,prepared)
            except Exception as exc:
                LOG.warning("Scorecard unavailable (%s)",type(exc).__name__)
                note=note or "Artwork unavailable; recorded result shown."
    e=final_embed(journal,result,note)
    try:
        await edit_screen(it,e,final_data,"lists_final.png",view)
    except Exception as exc:
        LOG.warning("Final screen edit failed (%s)",type(exc).__name__)
        # No second combat or reward call; one recovery-only private recap.
        e.set_image(url=None)
        await it.followup.send(embed=e,view=view,ephemeral=True)
