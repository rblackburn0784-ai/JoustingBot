"""Private administrator entry point."""
import asyncio
from services.hosted_menu import Session

async def open_admin(client,it):
    if not client.policy.permits(it.guild_id,it.user.id):
        await it.response.send_message("Private QA only.",ephemeral=True)
        return
    await it.response.defer(ephemeral=True,thinking=True)
    try:
        await Session(client.policy,client.store,it.user.id).show(it,"admin",{})
    except Exception:
        await it.edit_original_response(content="Royal Administration unavailable or administrator access required.",embed=None,view=None,attachments=[])
