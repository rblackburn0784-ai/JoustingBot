"""Disposable CI backup/restore acceptance fixture. Never accepts a production DSN."""
import argparse
import os
from psycopg.conninfo import conninfo_to_dict,make_conninfo
from db.migrate import migrate,SCHEMA_VERSION
from services.royal_admin import RoyalStore
from services.tactics import TacticPlan
from services.account_security import verify_password

SCHEMA="acceptance_backup"
KS=dict(strength=4,control=4,endurance=3,agility=3,resolve=3,tactics=3)
HS=dict(speed=5,stamina=5,power=5,obedience=5,courage=4)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("seed","verify"))
    phase=parser.parse_args().phase
    config=conninfo_to_dict(os.environ["JOUST_TEST_DATABASE_URL"])
    if config.get("host")!="127.0.0.1" or config.get("dbname")!="joust_test" or config.get("user")!="joust_test":
        raise SystemExit("Disposable CI database required")
    if phase=="verify":config["dbname"]="joust_restore"
    dsn=make_conninfo(**config)
    migrate(dsn,schema=SCHEMA)
    g=RoyalStore(dsn,schema=SCHEMA)
    if phase=="seed":
        admin=g.bootstrap_admin(101)
        actor=g.redeem_invite(g.issue_invite(admin,"Restore fixture"),"restore_test","disposable password 123").id
        g.create_knight(actor,"Restore Rider",KS)
        g.bind_horse(actor,g.create_horse(actor,"Restore Mount","courser",HS))
        g.train(actor,"osric","royal_lists",TacticPlan())
        g.claim_goal(actor,"training")
        g.preset_action(actor,"balanced","save")
    else:
        with g.transaction() as conn:
            assert conn.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]==SCHEMA_VERSION
            admin=conn.execute("SELECT id FROM accounts WHERE role='admin'").fetchone()[0]
            actor,hashed=conn.execute("SELECT id,password_hash FROM accounts WHERE player_id='restore_test'").fetchone()
            assert verify_password("disposable password 123",hashed)
            assert conn.execute("SELECT count(*) FROM invitations WHERE consumed_by=%s",(actor,)).fetchone()[0]==1
            assert conn.execute("SELECT count(*) FROM match_rewards").fetchone()[0]==1
            mid=conn.execute("SELECT id FROM matches").fetchone()[0]
        p=g.profile(actor)
        assert p["name"]=="Restore Rider" and p["xp"]==3 and p["gold"]==0
        assert p["horses"][0]["name"]=="Restore Mount"
        assert g.daily(actor)["renown"]==3
        assert "balanced" in g.presets(actor)
        assert g.replay(actor,mid)["id"]==str(mid)
        assert g.admin_overview(admin)["accounts"]==2
        print("Isolated logical backup restore verified: identity, knight, mount, ledger, replay, renown and presets")
if __name__=="__main__":main()
