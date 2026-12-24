"""Multilingual evaluation and multi-provider failover tests for Mimo."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mimo_curriculum.db import apply_migrations, get_connection
from mimo_curriculum.language import detect_language_request, validate_response_language
from mimo_curriculum.llm_gateway import GatewayConfig, LLMGateway, ProviderUnavailableError
from mimo_curriculum.teaching_engine import TeachingEngine


class TestMultiProviderAndMultilingualEval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name

    def tearDown(self):
        try:
            os.unlink(self.db_path)
        except OSError:
            pass

    def test_multi_provider_ordered_failover_groq_secondary_sarvam(self):
        mode = {"groq": "quota", "secondary": "ok", "sarvam": "ok"}

        class MultiStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/sarvam30b"):
                    body = json.dumps({"data": [{"id": "sarvamai/sarvam-30b", "object": "model", "active": True}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                model_id = "allam-2-7b" if self.path.startswith("/groq") else "free/sec-model:free"
                body = json.dumps({"data": [{"id": model_id, "is_free": True}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                if self.path.startswith("/groq"):
                    if mode["groq"] == "quota":
                        self.send_response(402)
                        self.end_headers()
                        self.wfile.write(b'{"error":"insufficient_quota"}')
                        return
                    if mode["groq"] == "bad_req":
                        self.send_response(400)
                        self.end_headers()
                        self.wfile.write(b"bad request")
                        return
                    txt = "From Groq"
                elif self.path.startswith("/secondary"):
                    if mode["secondary"] == "down":
                        self.send_response(503)
                        self.end_headers()
                        self.wfile.write(b"secondary down")
                        return
                    txt = "From Secondary"
                else:
                    if req.get("stream"):
                        sse = (
                            b'data: {"choices":[{"delta":{"content":"\xe0\xa4\xaa\xe0\xa5\x8c\xe0\xa4\xa7\xe0\xa5\x87 "}}]}\n\n'
                            b'data: {"choices":[{"delta":{"content":"\xe0\xa4\xb8\xe0\xa5\x82\xe0\xa4\xb0\xe0\xa5\x8d\xe0\xa4\xaf \xe0\xa4\xb8\xe0\xa5\x87 \xe0\xa4\xad\xe0\xa5\x8b\xe0\xa4\x9c\xe0\xa4\xa8 \xe0\xa4\xac\xe0\xa4\xa8\xe0\xa4\xbe\xe0\xa4\xa4\xe0\xa5\x87 \xe0\xa4\xb9\xe0\xa5\x88\xe0\xa4\x82\xe0\xa5\xa4"}}]}\n\n'
                            b"data: [DONE]\n\n"
                        )
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.send_header("Content-Length", str(len(sse)))
                        self.end_headers()
                        self.wfile.write(sse)
                        return
                    txt = "पौधे सूर्य के प्रकाश से भोजन बनाते हैं।"

                body = json.dumps({"choices": [{"message": {"content": txt}}]}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), MultiStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        try:
            groq_gw = LLMGateway(
                GatewayConfig(base_url=f"http://127.0.0.1:{port}/groq", api_key="k1"),
                secondary_gateways=[
                    LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}/secondary", api_key="k2"), secondary_gateways=[]),
                    LLMGateway(
                        GatewayConfig(
                            base_url=f"http://127.0.0.1:{port}/sarvam30b",
                            api_key="k3",
                            primary_model="sarvamai/sarvam-30b",
                            lightweight_model="sarvamai/sarvam-30b",
                            allow_paid=False,
                            allow_unknown_pricing=True,
                        ),
                        secondary_gateways=[],
                    ),
                ],
            )

            # 1. Groq quota_exhausted -> falls over to Secondary
            r1 = groq_gw.chat_completion([{"role": "user", "content": "hi"}])
            self.assertEqual(r1["content"], "From Secondary")
            st1 = groq_gw.status_summary()
            self.assertIsNotNone(st1["last_provider_fallback_event"])
            self.assertEqual(st1["last_provider_fallback_event"]["reason"], "quota_exhausted")
            self.assertEqual(len(st1["providers"]), 3)

            # 2. Secondary also 503 -> falls over to open-weight sarvamai/sarvam-30b
            mode["secondary"] = "down"
            r2 = groq_gw.chat_completion([{"role": "user", "content": "hi"}])
            self.assertEqual(r2["model_used"], "sarvamai/sarvam-30b")
            self.assertIn("पौधे", r2["content"])

            # 2b. Streaming failover to sarvamai/sarvam-30b
            streamed = "".join(
                chunk["delta"]
                for chunk in groq_gw.chat_completion_stream([{"role": "user", "content": "hi"}])
            )
            self.assertIn("पौधे सूर्य", streamed)

            # 3. invalid_request (400) does NOT fail over across providers
            mode["groq"] = "bad_req"
            with self.assertRaises(ProviderUnavailableError) as ctx:
                groq_gw.chat_completion([{"role": "user", "content": "hi"}])
            self.assertEqual(ctx.exception.code, "invalid_request")
        finally:
            srv.shutdown()

    def test_ten_language_educational_eval_and_script_distinction(self):
        # Verify Hindi vs Marathi & Urdu vs Arabic distinction
        self.assertEqual(detect_language_request("प्रकाश संश्लेषण क्या है? इसे आसान भाषा में समझाओ।"), "Hindi")
        self.assertEqual(detect_language_request("प्रकाशसंश्लेषण सोप्या भाषेत समजावून सांगा."), "Marathi")
        self.assertEqual(detect_language_request("مجھے کششِ ثقل آسان الفاظ میں سمجھائیں۔"), "Urdu")

        ok_ar_for_ur, reason_ur = validate_response_language(
            "مرحبا طلابي العزيز، أنا مساعد ذكاء اصطناعي هنا للمساعدة في فهم موضوع الثقل بأسهل طريقة.", "Urdu"
        )
        self.assertFalse(ok_ar_for_ur)
        self.assertEqual(reason_ur, "arabic_instead_of_urdu")

        ok_real_ur, _ = validate_response_language(
            "پودے سورج کی روشنی کی مدد سے اپنی خوراک بناتے ہیں، جسے فوٹوسنتھیسز (Photosynthesis) کہتے ہیں۔", "Urdu"
        )
        self.assertTrue(ok_real_ur)

        # Identical educational topic evaluated across all 10 languages
        canned_by_lang = {
            "English": "Photosynthesis is how plants use sunlight, water, and carbon dioxide to make food and release oxygen.",
            "Hindi": "प्रकाश संश्लेषण (Photosynthesis) वह प्रक्रिया है जिससे पौधे सूरज की रोशनी, पानी और हवा की मदद से अपना भोजन बनाते हैं।",
            "Hinglish": "Photosynthesis woh process hai jisme plants sunlight aur water ki help se apna food banate hain.",
            "Urdu": "فوٹوسنتھیسز (Photosynthesis) وہ عمل ہے جس میں پودے سورج کی روشنی اور پانی سے اپنی خوراک بناتے ہیں۔",
            "Bengali": "সালোকসংশ্লেষণ (Photosynthesis) হলো এমন একটি প্রক্রিয়া যার মাধ্যমে উদ্ভিদ সূর্যের আলো ও জল ব্যবহার করে নিজের খাদ্য তৈরি করে।",
            "Tamil": "ஒளிச்சேர்க்கை (Photosynthesis) என்பது தாவரங்கள் சூரிய ஒளி மற்றும் நீரைப் பயன்படுத்தி உணவு தயாரிக்கும் செயல்முறையாகும்.",
            "Telugu": "కిరణజన్య సంయోగక్రియ (Photosynthesis) ద్వారా మొక్కలు సూర్యరశ్మి మరియు నీటి సహాయంతో ఆహారాన్ని తయారు చేస్తాయి.",
            "Marathi": "प्रकाशसंश्लेषण (Photosynthesis) ही अशी प्रक्रिया आहे ज्याद्वारे वनस्पती सूर्यप्रकाश आणि पाण्याच्या मदतीने अन्न तयार करतात.",
            "Spanish": "La fotosíntesis es el proceso por el cual las plantas usan la luz solar y el agua para producir su alimento.",
            "French": "La photosynthèse est le processus par lequel les plantes utilisent la lumière du soleil et l'eau pour produire leur nourriture.",
        }

        class TenLangStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                body = json.dumps({"data": [{"id": "free/eval-model:free", "is_free": True}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                sys_msg = req["messages"][0]["content"]
                chosen = canned_by_lang["English"]
                if "Devanagari" in sys_msg and "Marathi" not in sys_msg:
                    chosen = canned_by_lang["Hindi"]
                for lang_name in canned_by_lang:
                    if lang_name in sys_msg and lang_name != "English":
                        chosen = canned_by_lang[lang_name]
                        break
                body = json.dumps({"choices": [{"message": {"content": chosen}}]}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(("127.0.0.1", 0), TenLangStubHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        conn = get_connection(self.db_path)
        try:
            apply_migrations(conn)
            gw = LLMGateway(GatewayConfig(base_url=f"http://127.0.0.1:{port}", api_key="k"), secondary_gateways=[])
            eng = TeachingEngine(gw)
            for lang_name in canned_by_lang:
                res = eng.answer_tutor_question(
                    conn,
                    question="What is photosynthesis and why is it important for plants?",
                    grade="Grade 7",
                    subject="Science",
                    preferred_language=lang_name,
                )
                self.assertEqual(res["preferred_language"], lang_name)
                self.assertNotEqual(res["response_kind"], "language_unsupported_by_model")
                self.assertTrue(len(res["reply"]) > 30)
        finally:
            conn.close()
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
