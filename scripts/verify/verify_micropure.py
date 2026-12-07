#!/usr/bin/env python3
"""Verify the MicroPure member account routes (api/micropure.py) end to end.

Runs the real app against a throwaway SQLite database.

Usage:  python scripts/verify/verify_micropure.py        (from the repo root)
Exit:   0 all checks passed, 1 otherwise.
"""
import os, secrets, sys, tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
os.chdir(REPO)
sys.path.insert(0, REPO)
os.environ.setdefault("SECRET_KEY", "verify-micropure")

ORIGIN = "https://mpg.opencodingsociety.com"
PASSWORD = "Aa1!" + secrets.token_urlsafe(16)
LOGIN, SIGNUP, QUIZ, PROFILE = "/api/login", "/api/micropure/signup", "/api/micropure/quiz", "/api/micropure/profile"
PAGES = {"technology/", "research/", "calendar/", "team/", "partner/"}  # the only ones memberProfile.js links to
_failures = []


def check(label, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + label + (f"   [{detail}]" if detail and not cond else ""))
    if not cond:
        _failures.append(label)


def main():
    import __init__ as pkg
    from sqlalchemy import create_engine
    app, db = pkg.app, pkg.db
    with app.app_context():
        db.engines[None] = create_engine(f"sqlite:///{os.path.join(tempfile.mkdtemp(prefix='micropure-'), 'new.db')}")
    import main  # noqa: F401  registers every model and blueprint
    from model.micropure import MicropureProfile, RECOMMENDATIONS, QUIZ as QUESTIONS
    from model.user import User
    app.config["TESTING"] = True

    with app.app_context():
        db.create_all()
    web = lambda: app.test_client()
    member = web()

    r = member.get(LOGIN, headers={"Origin": ORIGIN})
    check("the login check names the service, and says there are no accounts yet",
          r.get_json() == {"service": "micropure-accounts", "status": "ready", "accounts_available": False}, r.get_json())
    check("the frontend may read it with cookies", r.headers.get("Access-Control-Allow-Origin") == ORIGIN
          and r.headers.get("Access-Control-Allow-Credentials") == "true")
    r = member.options(PROFILE, headers={"Origin": ORIGIN, "Access-Control-Request-Method": "PUT",
                                         "Access-Control-Request-Headers": "content-type,x-origin"})
    check("a profile save passes the CORS preflight", r.status_code == 200 and "PUT" in r.headers.get("Access-Control-Allow-Methods", ""))
    check("the profile needs a login", web().get(PROFILE).status_code == 401 and web().put(PROFILE, json={}).status_code == 401)

    good = {"name": "Ada Example", "uid": "zz_ada", "password": PASSWORD}
    for label, change in {"short name": {"name": " a "}, "name that is not text": {"name": 5}, "short username": {"uid": "ab"},
                          "username with a space": {"uid": "a b c"}, "username with a line break": {"uid": "zz_ada\n"},
                          "missing username": {"uid": None}, "11-character password": {"password": "Aa1!aaaaaaa"},
                          "password with no symbol": {"password": "Aa1aaaaaaaaaa"}, "password that is not text": {"password": 1},
                          "password written as a hash": {"password": "pbkdf2:sha256:1$Aa1!$abc"}}.items():
        r = web().post(SIGNUP, json={**good, **change})
        check(f"sign-up refuses a {label}", r.status_code == 400 and r.get_json().get("message"), r.status_code)
    check("sign-up refuses a body that is not an object", web().post(SIGNUP, json=[1]).status_code == 400)

    r = member.post(SIGNUP, json={**good, "role": "Admin"})
    check("sign-up creates a member, whatever role is asked for", r.status_code == 201 and r.get_json()["account_role"] == "Member", r.get_json())
    check("the answer holds no password", "password" not in r.get_data(as_text=True))
    check("a username is taken in any letter case", web().post(SIGNUP, json={**good, "uid": "ZZ_Ada"}).status_code == 409)
    check("now there are accounts", member.get(LOGIN).get_json()["accounts_available"] is True)

    check("a wrong password is a 401", web().post(LOGIN, json={"uid": "zz_ada", "password": "wrong"}).status_code == 401)
    check("a password that is not text is a 400", web().post(LOGIN, json={"uid": "zz_ada", "password": 5}).status_code == 400)
    r = member.post(LOGIN, json={"uid": "zz_ada", "password": PASSWORD})
    check("the member signs in, with MicroPure's own cookie", r.status_code == 200
          and r.headers.get("Set-Cookie", "").startswith(app.config["JWT_TOKEN_NAME"] + "="), r.status_code)

    p = member.get(PROFILE).get_json()
    check("a new profile is empty and not completed", p["uid"] == "zz_ada" and p["answers"] == {} and p["completed"] is False
          and p["recommendations"] == [] and p["updated_at"] is None, p)

    questions = member.get(QUIZ).get_json()["questions"]
    check("the quiz has a multiple-choice interests question", any(q["id"] == "interests" and q["multiple"] for q in questions))
    interests = next(q for q in QUESTIONS if q["id"] == "interests")
    check("every interest suggests a page the frontend links to", all(RECOMMENDATIONS[o["value"]]["path"] in PAGES for o in interests["options"]))

    answers = {"interests": ["research", "technology", "research"], "participation": "researcher"}
    r = member.put(PROFILE, json={"name": "  Ada L  ", "answers": {**answers, "extra": "x"}})
    p = r.get_json()
    check("saving returns the finished profile", r.status_code == 200 and p["name"] == "Ada L" and p["completed"] is True
          and p["answers"] == {"interests": ["technology", "research"], "participation": "researcher"}
          and p["participation_role"] == "Researcher" and p["updated_at"].endswith("Z")
          and [x["path"] for x in p["recommendations"]] == ["technology/", "research/"], p)
    check("it is still there on the next visit", member.get(PROFILE).get_json() == p)
    for label, bad in {"no interests": {"interests": []}, "unknown interest": {"interests": ["nope"]},
                       "interests that are not a list": {"interests": "research"}, "a nested interest": {"interests": [["research"]]},
                       "unknown participation": {"participation": "boss"}, "a list for participation": {"participation": ["researcher"]}}.items():
        check(f"saving refuses {label}", member.put(PROFILE, json={"name": "Ada L", "answers": {**answers, **bad}}).status_code == 400)
    check("saving refuses missing answers", member.put(PROFILE, json={"name": "Ada L"}).status_code == 400)
    check("a refused save changed nothing", member.get(PROFILE).get_json() == p)
    member.put(PROFILE, json={"name": "Ada L", "answers": {**answers, "interests": ["news"]}})
    with app.app_context():
        check("a second save updates the same row", MicropureProfile.query.count() == 1)

    for method, path in (("post", "/run/python"), ("get", "/api/user"), ("put", "/api/user"), ("post", "/api/groq"), ("get", "/api/export/all")):
        check(f"a member may not {method.upper()} {path}", getattr(member, method)(path, json={}).status_code == 403)
    pages = web()
    pages.post("/login", data={"username": "zz_ada", "password": PASSWORD})
    check("nor see the accounts table with a session login", pages.get("/users/table2").status_code == 403)

    other = web()
    other.post(SIGNUP, json={**good, "uid": "zz_bob", "name": "Bob"})
    other.post(LOGIN, json={"uid": "zz_bob", "password": PASSWORD})
    check("another member does not see these answers", other.get(PROFILE).get_json()["answers"] == {})

    check("signing out ends the login", member.delete(LOGIN).status_code == 200 and member.get(PROFILE).status_code == 401)
    with app.app_context():
        User.query.filter_by(_uid="zz_ada").first().delete()
        check("deleting a member deletes their answers", MicropureProfile.query.count() == 0)

    print(f"\n{'ALL PASSED' if not _failures else f'{len(_failures)} FAILED'}")
    return 0 if not _failures else 1


if __name__ == "__main__":
    sys.exit(main())
