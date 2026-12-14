"""A stand-in AI provider for tests: speaks both API styles. /bad always fails."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY = {"resume": "Test Person\nAbbotsford, BC | 555-0100 | t@example.com\n\nSUMMARY\nIT student.\n\nEXPERIENCE\nLab Monitor | UFV | Sept 2026 - Present\n- Help students debug Java labs",
         "cover": "Dear team,\n\nI help students debug labs.\n\nTest Person", "answers": "", "reply": "Drafted.",
         "keywords": [{"term": "Java", "supported": True}, {"term": "Kubernetes", "supported": False}],
         "gaps": ["Kubernetes"], "fitNote": "A fair match."}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.startswith("/bad"):
            self.send_response(500); self.end_headers(); return
        import time; time.sleep(1.5)
        text = json.dumps(REPLY)
        body = {"content": [{"type": "text", "text": text}]} if "/messages" in self.path else {"choices": [{"message": {"content": text}}]}
        out = json.dumps(body).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8099), H).serve_forever()
