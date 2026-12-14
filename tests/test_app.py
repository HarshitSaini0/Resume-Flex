"""Run with a throwaway database:
   DATABASE_URL=postgresql://... python -m pytest -q tests
"""
import io, os, subprocess, sys, time
import pyotp, pytest
from cryptography.fernet import Fernet

os.environ.setdefault("MASTER_KEY", Fernet.generate_key().decode())
os.environ.update(EMBEDDINGS="hash", COOKIE_SECURE="0", ALLOW_PRIVATE_LLM="1")
from fastapi.testclient import TestClient
from PIL import Image
from app import db, main, providers, rag, security

H = {"X-Requested-With": "resume"}
PW = "correct horse battery"


@pytest.fixture(scope="module")
def env():
    fake = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(__file__), "fake_ai.py")])
    time.sleep(1)
    with TestClient(main.app, headers=H) as a:
        db.q("TRUNCATE users RESTART IDENTITY CASCADE")
        for email in ("a@x.com", "b@x.com"):
            db.q("INSERT INTO users(email,password_hash) VALUES(%s,%s)", email, security.hash_password(PW))
        b = TestClient(main.app, headers=H)
        for c, email in ((a, "a@x.com"), (b, "b@x.com")):
            assert c.post("/api/login", json={"email": email, "password": PW}).status_code == 200
        yield a, b
    fake.kill()


def test_signed_out_and_cross_site_blocked(env):
    anon = TestClient(main.app)
    for path in ("/api/me", "/api/docs", "/api/apps", "/api/providers", "/api/avatar"):
        assert anon.get(path).status_code == 401
    assert anon.post("/api/login", json={"email": "a@x.com", "password": PW}).status_code == 403
    r = anon.get("/")
    assert r.status_code == 200 and "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_full_flow(env):
    a, _ = env
    assert a.put("/api/profile", json={"name": "Test Person", "email": "t@example.com", "phone": "555-0100"}).status_code == 200
    assert a.get("/api/me").json()["profile"]["name"] == "Test Person"
    assert a.post("/api/upload", files={"file": ("old resume.txt", b"Lab Monitor at UFV. Java tutoring.")}).status_code == 200
    bad = {"type": "openai", "label": "Broken", "key": "sk-test-0000", "model": "m", "base_url": "http://127.0.0.1:8099/bad", "priority": 1}
    good = {"type": "anthropic", "label": "Backup", "key": "sk-test-SECRET99", "model": "m", "base_url": "http://127.0.0.1:8099", "priority": 2}
    assert a.post("/api/providers", json=bad).status_code == 200
    assert a.post("/api/providers", json=good).status_code == 200
    listed = a.get("/api/providers").text
    assert "SECRET99" not in listed and "ET99" in listed
    assert b"sk-test" not in bytes(db.one("SELECT key_enc FROM providers WHERE label='Backup'")["key_enc"])

    aid = a.post("/api/apps", json={"role": "IT Support", "posting": "Java support " * 20}).json()["id"]
    r = a.post(f"/api/apps/{aid}/generate", json={"message": ""}).json()
    assert r["provider"] == "Backup" and r["failed"][0].startswith("Broken")
    assert r["data"]["resume"].startswith("Test Person") and len(r["data"]["chat"]) == 2
    check = a.get(f"/api/apps/{aid}/check").json()
    assert check["pages"] == 1 and not check["stale"]
    assert [k["used"] for k in check["keywords"]] == [True, False]

    a.put(f"/api/apps/{aid}", json={"resume": r["data"]["resume"] + "\n- Passionate about Kubernetes"})
    check = a.get(f"/api/apps/{aid}/check").json()
    assert check["stale"] and check["keywords"][1]["used"] and "passionate" in check["stock"]
    assert not a.post(f"/api/apps/{aid}/review").json()["data"]["reviewedHash"] == ""
    assert not a.get(f"/api/apps/{aid}/check").json()["stale"]
    assert a.post(f"/api/apps/{aid}/generate", json={"message": "shorter"}).status_code == 200
    assert a.get(f"/api/apps/{aid}").json()["data"]["undo"]["resume"]
    for fmt, magic in (("pdf", b"%PDF"), ("docx", b"PK"), ("txt", b"Test")):
        out = a.post("/api/export", json={"text": r["data"]["resume"], "kind": "resume", "format": fmt})
        assert out.content.startswith(magic)


def test_users_cannot_reach_each_other(env):
    a, b = env
    aid, doc = a.get("/api/apps").json()[0]["id"], a.get("/api/docs").json()[0]["id"]
    pid = a.get("/api/providers").json()[0]["id"]
    assert b.get("/api/docs").json() == [] and b.get("/api/apps").json() == []
    assert b.get(f"/api/apps/{aid}").status_code == 404
    assert b.put(f"/api/apps/{aid}", json={"resume": "x"}).status_code == 404
    assert b.post(f"/api/apps/{aid}/generate", json={}).status_code == 404
    assert b.put(f"/api/docs/{doc}", json={"title": "x", "kind": "Other", "body": "x"}).status_code == 404
    assert b.post(f"/api/providers/{pid}/test").status_code == 404
    b.delete(f"/api/docs/{doc}"); b.delete(f"/api/providers/{pid}")
    assert a.get("/api/docs").json() and len(a.get("/api/providers").json()) == 2


def test_uploads_are_checked(env):
    a, _ = env
    assert a.post("/api/avatar", files={"file": ("x.png", b"<svg onload=alert(1)>")}).status_code == 400
    img = io.BytesIO(); Image.new("RGB", (600, 300), "red").save(img, "JPEG")
    assert a.post("/api/avatar", files={"file": ("x.jpg", img.getvalue())}).status_code == 200
    assert a.get("/api/avatar").content.startswith(b"\x89PNG")
    assert a.post("/api/upload", files={"file": ("x.exe", b"MZ")}).status_code == 400


def test_retrieval_when_documents_are_large(env, monkeypatch):
    a, _ = env
    monkeypatch.setattr(rag, "FULL_LIMIT", 100)
    monkeypatch.setattr(rag, "TOP_K", 1)
    a.post("/api/docs", json={"title": "Pi", "kind": "Project notes", "body": "Raspberry Pi smart home sensors. " * 5})
    a.post("/api/docs", json={"title": "Cook", "kind": "Other", "body": "Baking bread and pastry at home. " * 5})
    text, used = rag.context(1, "raspberry sensors")
    assert "retrieved" in used and "Raspberry" in text and "Baking" not in text


def test_private_addresses_refused(monkeypatch):
    monkeypatch.setenv("ALLOW_PRIVATE_LLM", "0")
    for url in ("http://example.com", "https://127.0.0.1/v1", "https://169.254.169.254/x", "https://10.0.0.5"):
        with pytest.raises(providers.ProviderError):
            providers.check_base_url(url)


def test_two_step_and_lockout(env):
    a, _ = env
    secret = a.post("/api/totp/setup").json()["secret"]
    code = pyotp.TOTP(secret).now()
    assert a.post("/api/totp/enable", json={"code": code}).status_code == 200
    c = TestClient(main.app, headers=H)
    assert c.post("/api/login", json={"email": "a@x.com", "password": PW}).status_code == 401
    assert c.post("/api/login", json={"email": "a@x.com", "password": PW, "code": code}).status_code == 401  # reused
    for _ in range(5):
        c.post("/api/login", json={"email": "b@x.com", "password": "wrong-password"})
    assert c.post("/api/login", json={"email": "b@x.com", "password": PW}).status_code == 429


def test_fetch_job_fills_only_empty_fields(env, monkeypatch):
    _, b = env
    aid = b.post("/api/apps", json={"link": "https://example.com/job", "role": "My own title"}).json()["id"]
    monkeypatch.setattr(providers, "web", lambda uid, action, value: "page text " * 30)
    info = {"company": "Acme", "role": "Other title", "posting": "Support users. " * 10, "questions": ""}
    monkeypatch.setattr(providers, "llm_json", lambda *a: (info, "x", []))
    d = b.post(f"/api/apps/{aid}/fetch").json()["data"]
    assert d["company"] == "Acme" and d["role"] == "My own title" and d["posting"] and d["research"]


def test_web_services_reply_formats(monkeypatch):
    long = "A real job description. " * 10
    replies = {"/extract": {"results": [{"raw_content": long}]}, "/scrape": {"data": {"markdown": long}}}
    monkeypatch.setattr(providers, "_post", lambda url, *a: replies["/" + url.rsplit("/", 1)[1]])
    for kind in ("tavily", "firecrawl"):
        p = {"type": kind, "key_enc": security.encrypt("key-12345678")}
        assert providers._web(p, "read", "https://example.com") == long.strip()
