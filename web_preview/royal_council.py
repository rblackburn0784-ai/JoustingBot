"""Restricted administrator views using the shared RoyalStore."""
import re
from services.identity import IdentityError
from web_preview.site import esc,image
from web_preview.knight_quarters import hidden
from web_preview.royal_stables import horse_id
from web_preview.tournament_hall import table,event_path

PATH="/hall/council"
PLAYERS=PATH+"/players"
INVITES=PATH+"/invitations"
RESETS=PATH+"/recovery"
AUDIT=PATH+"/audit"
DIAG=PATH+"/diagnostics"
PLAYER=re.compile(PLAYERS+r"/([1-9][0-9]{0,18})")
CURSOR=re.compile(PLAYERS+r"/after/([1-9][0-9]{0,18})")
ACTIONS={INVITES+"/issue":{"seal","recipient","confirm"},INVITES+"/revoke":{"seal","reference","confirm"},
    RESETS+"/decide":{"seal","request","decision","verified","confirm"},
    PLAYERS+"/access":{"seal","target","action","confirm"}}

def protected(path):
    return path in (PATH,PLAYERS,INVITES,RESETS,AUDIT,DIAG) or bool(PLAYER.fullmatch(path) or CURSOR.fullmatch(path))

def heading(title,copy):
    return f'<section class="knight-heading">{image("tournament","Royal council chamber",eager=True)}<div><p class="eyebrow">PRIVATE · ROYAL COUNCIL</p><h1>{esc(title)}</h1><p>{esc(copy)}</p></div></section>'

def form(seal,path,values,label,disabled=False):
    fields="".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k,v in values.items())
    return f'<form method="post" action="{path}">{hidden(seal)}{fields}<button class="royal-button"{" disabled" if disabled else ""}>{esc(label)}</button></form>'

def confirmation(seal,path,values,label,disabled=False):
    return '<details><summary>'+esc(label)+'</summary>'+form(seal,path,{**values,"confirm":"yes"},"Confirm "+label.lower(),disabled)+'</details>'

def render(d,seal,path,notice=""):
    toolbar='<section class="stable-toolbar">'+"".join(f'<a class="secondary" href="{p}">{n}</a>' for p,n in (("/hall","Great Hall"),(PATH,"Council"),(PLAYERS,"Players"),(INVITES,"Invitations"),(RESETS,"Recovery"),(AUDIT,"Audit"),(DIAG,"Diagnostics"),("/hall/tournaments","Marshal")))+'</section>'
    toolbar+=form(seal,"/logout",{},"Sign out")
    message=f'<p class="decree" role="status">{esc(notice)}</p>' if notice else ""
    def page(title,copy,body):return heading(title,copy)+toolbar+message+body
    if path==PLAYERS or CURSOR.fullmatch(path):
        rows="".join(f'<article class="parchment knight-panel"><p class="eyebrow">{esc(a["role"])} · {esc(a["status"])}</p><h2>{esc(a["knight"] or a["player_id"] or "Unsworn account")}</h2><p>Player ID: {esc(a["player_id"] or "Not set")} · Discord: {"Linked" if a["discord_id"] else "Not linked"}</p><a href="{PLAYERS}/{a["id"]}">Inspect account ›</a></article>' for a in d)
        nextlink=f'<p><a href="{PLAYERS}/after/{d[-1]["id"]}">Next 20 accounts ›</a></p>' if len(d)==20 else ""
        return page("Player registry","Accounts in registry order.",f'<p><a href="{PLAYERS}">First page</a></p><div class="gear-grid">'+(rows or "<p>No further accounts.</p>")+'</div>'+nextlink)
    if PLAYER.fullmatch(path):
        a=d
        rows=[("Player ID",a["player_id"] or "Not set"),("Discord","Linked" if a["discord_id"] else "Not linked"),("Role",a["role"]),("Status",a["status"]),("Knight",a["knight"] or "Not created"),("Gold",a["gold"] if a["gold"] is not None else "—"),("Yard XP",a["xp"] if a["xp"] is not None else "—")]
        body='<section class="parchment knight-panel"><h2>Account ledger</h2>'+table(("Field","Value"),rows)
        if a["role"]=="admin":body+='<p>Administrator accounts cannot be suspended or have access revoked through the Council.</p>'
        else:
            suspended=a["status"]=="suspended"
            body+='<p>Suspension revokes sessions and outstanding access seals, cancels pending recovery and open challenges. Existing character and history are preserved. Tournament participation may require review.</p>'
            body+=confirmation(seal,PLAYERS+"/access",{"target":a["id"],"action":"reactivate" if suspended else "suspend"},"Reactivate account" if suspended else "Suspend account")
            body+=confirmation(seal,PLAYERS+"/access",{"target":a["id"],"action":"revoke"},"Revoke access seals and sessions")
        return page("Player inspection","Read-only player progress; no manual gold or attribute editing.",body+'</section>')
    if path==INVITES:
        body=f'<section class="parchment knight-panel"><h2>Issue an invitation</h2><p>Single-use, valid seven days. Share only privately. Use a short recipient reference, not sensitive information.</p><form method="post" action="{INVITES}/issue">{hidden(seal)}<input type="hidden" name="confirm" value="yes"><label>Recipient reference<input name="recipient" required maxlength="200"></label><button class="royal-button">Generate invitation</button></form></section>'
        cards="".join(f'<article class="parchment knight-panel"><p class="eyebrow">{esc(v["state"])}</p><h2>{esc(v["recipient"])}</h2><p>Expires {esc(v["expires"])} UTC</p>'+confirmation(seal,INVITES+"/revoke",{"reference":v["ref"]},"Revoke invitation",v["state"]!="open")+'</article>' for v in d)
        return page("Invitation ledger","Latest 20 invitations. Raw seals are never stored in this ledger.",body+'<div class="gear-grid">'+cards+'</div>')
    if path==RESETS:
        cards=[]
        for v in d:
            cards.append(f'<article class="parchment knight-panel"><h2>{esc(v["player_id"])}</h2><p>Requested {esc(v["requested"])} UTC</p><details><summary>Approve recovery</summary><p>Verify the requester independently through a trusted channel first. A player ID alone is not proof of identity.</p><form method="post" action="{RESETS}/decide">{hidden(seal)}<input type="hidden" name="request" value="{v["id"]}"><input type="hidden" name="decision" value="approve"><input type="hidden" name="confirm" value="yes"><label><input type="checkbox" name="verified" value="yes" required> I have independently verified the identity of this player.</label><button class="royal-button">Issue 30-minute recovery seal</button></form></details>'+confirmation(seal,RESETS+"/decide",{"request":v["id"],"decision":"deny","verified":"no"},"Deny recovery")+'</article>')
        return page("Recovery petitions","Latest 20 pending requests. No email or automatic reset.",'<div class="gear-grid">'+("".join(cards) or '<p>No pending recovery requests.</p>')+'</div>')
    if path==AUDIT:
        return page("Royal audit","Latest 20 administrative events; no bearer tokens or passwords.",'<section class="parchment knight-panel">'+table(("UTC time","Actor account","Action","Subject account"),[(a["at"],a["actor"] if a["actor"] is not None else "System",a["action"].replace("_"," "),a["subject"] if a["subject"] is not None else "—") for a in d])+'</section>')
    if path==DIAG:
        return page("Realm diagnostics","Read-only private QA readiness.",'<section class="parchment knight-panel">'+table(("Metric","Value"),[(k.replace("_"," ").title(),v) for k,v in d.items()])+'<h2>Backup and release safeguards</h2><p>Schema and artwork counts are local checks, not proof of a recoverable production backup. Confirm an off-service backup and a restore test before public launch. Backup status is not verified here. No reset, restore, service restart, public registration or deployment controls are exposed to the browser.</p></section>')
    overview=d["overview"];metrics=d["metrics"]
    cells=[("Accounts",overview["accounts"]),("Knights",overview["knights"]),("Matches",overview["matches"]),("Suspended",overview["suspended"]),("Pending recovery",overview["pending_resets"]),("Valid web session accounts",metrics["sessions"]),("Matches in last 24h",metrics["recent_matches"]),("Total held gold",metrics["gold"]),("Total yard XP",metrics["xp"])]
    body='<section class="knight-metrics council-metrics">'+"".join(f'<div><small>{esc(k)}</small><strong>{v}</strong></div>' for k,v in cells)+'</section>'
    body+='<div class="knight-grid"><section class="parchment knight-panel"><h2>Gameplay activity</h2>'+table(("Match mode","Count"),sorted(metrics["modes"].items()))+'<p>Session count is not an online-player count.</p></section><section class="parchment knight-panel"><h2>Tournament review</h2>'
    body+="".join(f'<p>{esc(v["name"])} — suspended entrant. <a href="{PLAYERS}/{v["account"]}">Inspect account</a> · <a href="{event_path(v["event"])}">Inspect event</a></p>' for v in metrics["blocked"]) or "<p>No suspended entrants in active events.</p>"
    body+='<p>Use existing marshal controls. A suspended rider may need review and reactivation before the bout can proceed. No fabricated match results, forfeits or manual advancement.</p><a href="/hall/tournaments">Royal Marshal ›</a></section></div>'
    return page("Royal Council","Restricted administration and operational oversight.",body)

def secret_receipt(token,kind,origin):
    path="/register" if kind=="invitation" else "/reset"
    expiry="seven days" if kind=="invitation" else "30 minutes"
    url=origin+path+"#"+token
    return heading("Private "+kind+" seal","Copy and deliver privately.")+f'<section class="parchment knight-panel"><h2>One-time receipt</h2><p>This seal expires in {expiry}. It cannot be retrieved from the ledger later. Do not post it in public channels or screenshots.</p><p class="council-secret"><code>{esc(url)}</code></p><p><a href="{INVITES if kind=="invitation" else RESETS}">Return to the ledger</a></p></section>'

def execute(store,actor,path,v):
    if v["confirm"]!="yes":raise IdentityError("Confirm the action first")
    if path==INVITES+"/issue":return INVITES,store.issue_invite(actor,v["recipient"]),"invitation"
    if path==INVITES+"/revoke":
        store.revoke_invite_ref(actor,v["reference"]);return INVITES,None,None
    if path==RESETS+"/decide":
        if v["decision"] not in ("approve","deny") or v["verified"] not in ("yes","no"):raise IdentityError("Invalid recovery decision")
        token=store.decide_reset(actor,horse_id(v["request"]),v["decision"]=="approve",identity_verified=v["verified"]=="yes")
        return RESETS,token,"recovery"
    target=horse_id(v["target"])
    if v["action"]=="revoke":store.revoke_access(actor,target)
    elif v["action"] in ("suspend","reactivate"):store.set_suspended(actor,target,v["action"]=="suspend")
    else:raise IdentityError("Invalid account action")
    return PLAYERS+"/"+str(target),None,None
