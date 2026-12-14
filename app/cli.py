"""Account management. There is no public sign-up.

  python -m app.cli adduser you@example.com
  python -m app.cli passwd  you@example.com
  python -m app.cli reset2fa you@example.com
  python -m app.cli deluser you@example.com
"""
import getpass, sys
from . import db, security


def ask_password():
    p = getpass.getpass("New password (12+ characters): ")
    if p != getpass.getpass("Again: "):
        sys.exit("Passwords don't match.")
    try:
        return security.hash_password(p)
    except ValueError as e:
        sys.exit(str(e))


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("adduser", "passwd", "reset2fa", "deluser"):
        sys.exit(__doc__)
    cmd, email = sys.argv[1], sys.argv[2].strip().lower()
    db.init()
    user = db.one("SELECT id FROM users WHERE email=%s", email)
    if cmd == "adduser":
        if user:
            sys.exit("That account already exists.")
        db.q("INSERT INTO users(email,password_hash) VALUES(%s,%s)", email, ask_password())
    else:
        if not user:
            sys.exit("No such account.")
        if cmd == "passwd":
            db.q("UPDATE users SET password_hash=%s WHERE id=%s", ask_password(), user["id"])
        elif cmd == "reset2fa":
            db.q("UPDATE users SET totp_on=false, totp_enc=NULL WHERE id=%s", user["id"])
        else:
            db.q("DELETE FROM users WHERE id=%s", user["id"])
        db.q("DELETE FROM sessions WHERE user_id=%s", user["id"])
    print("Done.")
    db.pool.close()


if __name__ == "__main__":
    main()
