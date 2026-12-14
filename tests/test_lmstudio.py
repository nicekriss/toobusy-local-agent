# -*- coding: utf-8 -*-
import http.server, json, os, pathlib, sys, threading, unittest
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from local_agent import lmstudio

SCHEMA = {"type": "object"}


class Fake(http.server.BaseHTTPRequestHandler):
    """LM Studio 서버 흉내: 받은 모델 A·B, 올린 모델 표, 받은 요청 기록"""
    have, loaded, log, cut, status = ("A", "B"), {}, [], 0, 200

    def log_message(self, *_):
        pass

    def send(self, code, body):
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        if 300 <= code < 400:
            self.send_header("Location", "/redirected")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/redirected":
            Fake.log.append(("redirected", None))
            return self.send(200, {"models": []})
        models = [{"key": k, "type": "llm", "loaded_instances": [{"id": i} for i, m in Fake.loaded.items() if m == k]} for k in self.have]
        self.send(Fake.status, {"models": models + [{"key": "emb", "type": "embedding", "loaded_instances": []}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        what = self.path.rsplit("/", 1)[-1]
        Fake.log.append((what, body.get("model") or body.get("instance_id")))
        if what == "completions" and Fake.redirect_chat:
            return self.send(307, {})
        if what == "load":
            if body["model"] not in self.have:
                return self.send(404, {"error": {"type": "model_not_found", "message": "x"}})
            name = body["model"]
            while name in Fake.loaded:
                name += ":2"
            Fake.loaded[name] = body["model"]
            return self.send(200, {"instance_id": name, "status": "loaded"})
        if what == "unload":
            Fake.loaded.pop(body["instance_id"], None)
            return self.send(200, {"instance_id": body["instance_id"]})
        if Fake.cut:  # 답하는 중에 서버가 다시 켜진 경우: 연결이 끊기고 올린 모델도 사라진다
            Fake.cut -= 1
            Fake.loaded.clear()
            self.close_connection = True
            return self.connection.close()
        self.send(200, {"choices": [{"message": {"content": '{"ok": true}'}}]})


class LMStudioTest(unittest.TestCase):
    def setUp(self):
        Fake.loaded, Fake.log, Fake.cut, Fake.status = {}, [], 0, 200
        Fake.redirect_chat = False
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        port = patch.object(lmstudio, "_PORT", self.server.server_port)
        port.start()
        self.addCleanup(port.stop)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        sleep, lmstudio.time.sleep = lmstudio.time.sleep, lambda _: None
        self.addCleanup(setattr, lmstudio.time, "sleep", sleep)

    def llm(self, model="A", swap=True):
        return lmstudio.LMStudio(model, swap=swap)

    def test_connection_is_direct_to_loopback_even_with_proxy_configured(self):
        connect = http.client.HTTPConnection
        with patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:9", "no_proxy": ""}), \
                patch.object(http.client, "HTTPConnection", wraps=connect) as opened:
            self.assertEqual(lmstudio.models(), ["A", "B"])
            opened.assert_called_once_with("127.0.0.1", self.server.server_port, timeout=3)

    def test_model_and_chat_redirects_are_not_followed(self):
        Fake.status = 302
        self.assertEqual(lmstudio.models(), [])
        with self.assertRaisesRegex(lmstudio.LLMError, "다른 주소"):
            self.llm().up()
        self.assertEqual(Fake.log, [])
        Fake.status, Fake.redirect_chat = 200, True
        llm = self.llm()
        with self.assertRaisesRegex(lmstudio.LLMError, "다른 주소"):
            llm.ask("s", "u", SCHEMA)
        llm.down()
        self.assertEqual(Fake.log, [("load", "A"), ("completions", "A"), ("unload", "A")])

    def test_swap_loads_asks_and_unloads(self):
        llm = self.llm()
        self.assertEqual(llm.ask("s", "u", SCHEMA)[0], {"ok": True})
        llm.down()
        self.assertEqual((Fake.log, Fake.loaded), ([("load", "A"), ("completions", "A"), ("unload", "A")], {}))

    def test_swap_leaves_the_users_own_model_alone(self):
        Fake.loaded = {"A": "A", "B": "B"}
        llm = self.llm()
        llm.ask("s", "u", SCHEMA)
        llm.down()
        self.assertEqual(Fake.loaded, {"A": "A", "B": "B"})
        self.assertIn(("unload", "A:2"), Fake.log)

    def test_keep_uses_the_loaded_model_and_never_unloads(self):
        Fake.loaded = {"mine": "A", "other": "B"}
        llm = self.llm(swap=False)
        llm.ask("s", "u", SCHEMA)
        llm.down()
        self.assertEqual((Fake.log, Fake.loaded), ([("completions", "mine")], {"mine": "A", "other": "B"}))

    def test_keep_says_what_to_do_when_nothing_is_loaded(self):
        Fake.loaded = {"other": "B"}
        with self.assertRaisesRegex(lmstudio.LLMError, "먼저 올려"):
            self.llm(swap=False).ask("s", "u", SCHEMA)
        self.assertEqual(Fake.log, [])

    def test_answer_cut_by_a_server_restart_is_asked_again(self):
        Fake.cut = 1
        llm = self.llm()
        self.assertEqual(llm.ask("s", "u", SCHEMA)[0], {"ok": True})
        llm.down()
        self.assertEqual((Fake.log.count(("load", "A")), Fake.loaded), (2, {}))

    def test_errors_tell_the_user_what_to_do(self):
        with self.assertRaisesRegex(lmstudio.LLMError, "먼저 받아"):
            self.llm("C").ask("s", "u", SCHEMA)
        Fake.status = 401
        with self.assertRaisesRegex(lmstudio.LLMError, "인증"):
            self.llm().ask("s", "u", SCHEMA)
        Fake.status = 404
        with self.assertRaisesRegex(lmstudio.LLMError, "업데이트"):
            self.llm().ask("s", "u", SCHEMA)
        with patch.object(http.client.HTTPConnection, "connect", side_effect=ConnectionRefusedError):
            with self.assertRaisesRegex(lmstudio.LLMError, "서버가 꺼져"):
                self.llm().ask("s", "u", SCHEMA)

    def test_model_list_skips_embeddings_and_survives_a_stopped_server(self):
        self.assertEqual(lmstudio.models(), ["A", "B"])
        with patch.object(http.client.HTTPConnection, "connect", side_effect=ConnectionRefusedError):
            self.assertEqual(lmstudio.models(), [])


if __name__ == "__main__":
    unittest.main()
