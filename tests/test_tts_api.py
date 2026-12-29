"""Exercise the local HTTP contract without downloading or loading a checkpoint."""

import io
import json
import tempfile
import unittest
import wave
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from wsgiref.simple_server import make_server

import soundfile as sf

from tts_api import create_app
from tts_options import speech_prompt


class StubModel:
    tts_model = SimpleNamespace(sample_rate=24000)

    def generate(self, *, text, inference_timesteps=10, reference_wav_path=None):
        if text == "sample":
            return [0.0, 0.25, 0.0, -0.25] * 1200
        if text == "error":
            raise RuntimeError("private checkpoint path")
        if text == "invalid":
            return [float("nan")]
        if text == "silent":
            return [0.0, 0.0]
        return [0.25, -0.25, 0.0]


class TTSApiTests(unittest.TestCase):
    def setUp(self):
        self.downloads = Path(self.enterContext(tempfile.TemporaryDirectory())) / "downloads"
        self.enterContext(patch("tts_api.DOWNLOAD_DIR", self.downloads))

    def request(self, body, *, content_type="application/json", method="POST", path="/tts"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        with make_server("127.0.0.1", 0, create_app(StubModel())) as server:
            thread = Thread(target=server.handle_request)
            thread.start()
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                client.request(method, path, body, {"Content-Type": content_type})
                response = client.getresponse()
                return response.status, response.headers, response.read()
            finally:
                client.close()
                thread.join(timeout=5)

    def test_docs_are_local_and_do_not_run_inference(self):
        with patch.object(StubModel, "generate") as generate:
            for route in ("/docs", "/docs/"):
                status, headers, html = self.request(b"", method="GET", path=route)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get_content_type(), "text/html")
                self.assertIn(b"/openapi.json", html)
                self.assertIn(b'lang="pt-BR"', html)
                self.assertNotIn(b'src="https://', html)
            generate.assert_not_called()

    def test_documentation_downloads_match_repository_files(self):
        folder = Path(__file__).resolve().parents[1] / "docs"
        for name in ("openapi.json", "postman.json", "insomnia.json", "requests.http"):
            path = "/openapi.json" if name == "openapi.json" else f"/docs/{name}"
            with self.subTest(path=path):
                status, headers, content = self.request(b"", method="GET", path=path)
                self.assertEqual(status, 200)
                mime = "application/json" if name.endswith(".json") else "text/plain"
                self.assertEqual(headers.get_content_type(), mime)
                self.assertEqual(content, (folder / name).read_bytes())
                if name != "openapi.json":
                    self.assertEqual(headers.get_filename(), name)

    def test_swagger_ui_uses_bundled_assets_and_no_remote_validator(self):
        _, _, html = self.request(b"", method="GET", path="/swagger")
        self.assertIn(b"SwaggerUIBundle(", html)
        self.assertIn(b"validatorUrl: null", html)
        for filename, mime in (("swagger-ui-bundle.js", "text/javascript"), ("swagger-ui.css", "text/css")):
            url = f"/docs/swagger-ui/{filename}"
            self.assertIn(url.encode(), html)
            status, headers, content = self.request(b"", method="GET", path=url)
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), mime)
            self.assertGreater(len(content), 1000)

    def test_docs_reject_writes_and_do_not_serve_arbitrary_files(self):
        for path in ("/docs", "/openapi.json", "/docs/postman.json"):
            status, headers, _ = self.request({}, path=path)
            self.assertEqual(status, 405)
            self.assertEqual(headers["Allow"], "GET")
        for path in ("/docs/../tts_api.py", "/docs/%2e%2e/.git/config", "/docs/README.md"):
            status, _, _ = self.request(b"", method="GET", path=path)
            self.assertEqual(status, 404)

    def test_post_returns_pcm_wav_at_the_model_sample_rate(self):
        status, headers, data = self.request(
            {"text": "Olá, mundo!", "language": "pt-BR"}, content_type="application/json; charset=utf-8"
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "audio/wav")
        with wave.open(io.BytesIO(data)) as audio:
            self.assertEqual(audio.getframerate(), 24000)
            self.assertEqual(audio.getnchannels(), 1)
            self.assertEqual(audio.getsampwidth(), 2)
            self.assertEqual(audio.readframes(3), b"\x00\x20\x00\xe0\x00\x00")

    def test_download_saves_each_wav_and_returns_the_same_bytes_as_an_attachment(self):
        payload = {"text": "Bom dia!", "language": "pt", "voice": "clara", "quality": "high quality", "download": True}
        names = set()
        for _ in range(2):
            status, headers, data = self.request(payload)
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), "application/octet-stream")
            self.assertEqual(headers.get_content_disposition(), "attachment")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            name = headers.get_filename()
            self.assertRegex(name, r"^voxcpm-[a-zA-Z0-9_-]+\.wav$")
            self.assertEqual((self.downloads / name).read_bytes(), data)
            with wave.open(io.BytesIO(data)) as audio:
                self.assertEqual(audio.getnframes(), 3)
            names.add(name)
        self.assertEqual(len(names), 2)
        self.assertEqual({item.name for item in self.downloads.iterdir()}, names)

    def test_preview_does_not_save_a_file(self):
        for options in ({}, {"download": False}):
            status, headers, _ = self.request({"text": "Olá!", "language": "pt", **options})
            self.assertEqual(status, 200)
            self.assertEqual(headers.get_content_type(), "audio/wav")
            self.assertEqual(headers.get_content_disposition(), "inline" if options else "attachment")
            self.assertFalse(self.downloads.exists())

    def test_format_controls_the_encoded_audio_and_filename_in_all_delivery_modes(self):
        for requested, extension, mime, subtype in [
            ("wav", "wav", "audio/wav", "PCM_16"),
            (" MP3 ", "mp3", "audio/mpeg", "MPEG_LAYER_III"),
            ("ogg", "ogg", "audio/ogg", "VORBIS"),
        ]:
            for delivery in ({}, {"download": False}, {"download": True}):
                with self.subTest(format=requested, delivery=delivery):
                    before = set(self.downloads.glob("*"))
                    status, headers, data = self.request(
                        {"text": "sample", "language": "auto", "format": requested, **delivery}
                    )
                    self.assertEqual(status, 200)
                    filename = headers.get_filename()
                    if delivery.get("download"):
                        self.assertEqual(headers.get_content_type(), "application/octet-stream")
                        self.assertEqual(headers.get_content_disposition(), "attachment")
                        self.assertTrue(filename.endswith("." + extension))
                        saved = self.downloads / filename
                        self.assertEqual(set(self.downloads.glob("*")) - before, {saved})
                        self.assertEqual(saved.read_bytes(), data)
                    else:
                        self.assertEqual(headers.get_content_type(), mime)
                        self.assertEqual(headers.get_content_disposition(), "inline" if delivery else "attachment")
                        self.assertEqual(filename, "speech." + extension)
                        self.assertEqual(set(self.downloads.glob("*")), before)
                    with sf.SoundFile(io.BytesIO(data)) as audio:
                        self.assertEqual(audio.format, extension.upper())
                        self.assertEqual(audio.subtype, subtype)
                        self.assertEqual(audio.samplerate, 24000)
                        self.assertEqual(audio.channels, 1)
                        self.assertGreater(abs(audio.read()).max(), 0.01)

    def test_invalid_format_fails_before_generation_or_disk_access(self):
        for value in ("flac", "", "../wav", "audio/mpeg", None, False, 1, [], {}):
            with self.subTest(format=value), patch.object(StubModel, "generate") as generate:
                status, headers, data = self.request(
                    {"text": "Olá!", "language": "pt", "format": value, "download": True}
                )
                self.assertEqual(status, 422)
                self.assertEqual(headers.get_content_type(), "application/json")
                self.assertIn("format", json.loads(data)["error"])
                generate.assert_not_called()
                self.assertFalse(self.downloads.exists())

    def test_download_rejects_non_boolean_values_before_synthesis(self):
        for value in ("true", "false", 1, 0, None, [], {}):
            with self.subTest(value=value), patch.object(StubModel, "generate") as generate:
                status, _, data = self.request({"text": "Olá!", "language": "pt", "download": value})
                self.assertEqual(status, 422)
                self.assertIn("download", json.loads(data)["error"])
                generate.assert_not_called()

    def test_failed_download_returns_an_error_without_exposing_paths(self):
        self.downloads.touch()
        with self.assertLogs("tts_api", level="ERROR"):
            status, headers, data = self.request({"text": "Olá!", "language": "pt", "download": True})
        self.assertEqual(status, 500)
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertNotIn("Content-Disposition", headers)
        self.assertNotIn(str(self.downloads), json.loads(data)["error"])

    def test_language_guides_pronunciation_and_auto_keeps_the_original_text(self):
        self.assertIn("Brazilian Portuguese", speech_prompt("Olá!", "pt-BR"))
        self.assertIn("English", speech_prompt("Hello!", "en"))
        self.assertTrue(speech_prompt("Olá!", "pt").endswith("Olá!"))
        self.assertEqual(speech_prompt("こんにちは", "auto"), "こんにちは")

    def test_language_names_are_accepted_in_portuguese_and_english(self):
        for name, code in [
            ("Português", "pt"),
            (" INGLES ", "en"),
            ("inglês", "en"),
            ("English", "en"),
            ("português do Brasil", "pt-BR"),
            ("pt_br", "pt-BR"),
            ("Portuguese", "pt"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(speech_prompt("Test", name), speech_prompt("Test", code))

    def test_quality_and_voice_reach_the_model_together(self):
        for quality, steps in [("high quality", 20), ("high_quality", 20), ("high", 20), ("Ultra", 30)]:
            with self.subTest(quality=quality), patch.object(StubModel, "generate", return_value=[0.25]) as generate:
                status, _, _ = self.request({"text": "Olá", "language": "pt-BR", "voice": "Clara", "quality": quality})
                self.assertEqual(status, 200)
                options = generate.call_args.kwargs
                self.assertEqual(options["inference_timesteps"], steps)
                self.assertIn("Brazilian Portuguese", options["text"])
                self.assertTrue(options["text"].endswith("Olá"))
                self.assertEqual(Path(options["reference_wav_path"]).name, "clara.wav")

    def test_legacy_payload_keeps_the_default_steps_and_no_reference(self):
        with patch.object(StubModel, "generate", return_value=[0.25]) as generate:
            status, _, _ = self.request({"text": "Hello!", "language": "auto"})
            self.assertEqual(status, 200)
            self.assertEqual(generate.call_args.kwargs["text"], "Hello!")
            self.assertEqual(generate.call_args.kwargs["inference_timesteps"], 10)
            self.assertIsNone(generate.call_args.kwargs.get("reference_wav_path"))

    def test_voice_catalog_points_to_distinct_readable_references(self):
        status, headers, body = self.request(b"", method="GET", path="/voices")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        catalog = json.loads(body)
        self.assertEqual(catalog["default"], "default")
        self.assertNotIn(b".wav", body)
        self.assertTrue(all(voice.get("description") for voice in catalog["voices"]))
        ids = {voice["id"] for voice in catalog["voices"]}
        self.assertEqual(ids, {"default", "clara", "davi", "maya", "noah"})
        paths = set()
        for voice in ids:
            with self.subTest(voice=voice), patch.object(StubModel, "generate", return_value=[0.25]) as generate:
                status, _, _ = self.request({"text": "Hi", "language": "auto", "voice": voice})
                self.assertEqual(status, 200)
                reference = generate.call_args.kwargs.get("reference_wav_path")
                if voice == "default":
                    self.assertIsNone(reference)
                else:
                    with wave.open(reference) as wav:
                        self.assertGreater(wav.getnframes(), wav.getframerate())
                    paths.add(reference)
        self.assertEqual(len(paths), 4)

    def test_language_catalog_separates_languages_from_regional_hints(self):
        status, headers, body = self.request(b"", method="GET", path="/languages")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        catalog = json.loads(body)
        self.assertEqual(catalog["automatic"], "auto")
        self.assertEqual(len({item["code"] for item in catalog["languages"]}), 30)
        self.assertEqual({item["code"] for item in catalog["variants"]}, {"pt-BR", "pt-PT", "en-GB", "en-US"})
        for item in catalog["languages"] + catalog["variants"]:
            expected = speech_prompt("Test", item["code"])
            self.assertEqual(speech_prompt("Test", item["name"]), expected)
            self.assertEqual(speech_prompt("Test", item["english_name"]), expected)

    def test_unsupported_options_are_rejected_before_synthesis(self):
        for field, value in [
            ("quality", "best"), ("quality", None), ("quality", 30), ("quality", []),
            ("voice", "../example.wav"), ("voice", "unknown"), ("voice", {}), ("voice", None),
        ]:
            with self.subTest(field=field, value=value), patch.object(StubModel, "generate") as generate:
                status, _, data = self.request({"text": "Hello!", "language": "en", field: value})
                self.assertEqual(status, 422)
                self.assertIn(field, json.loads(data)["error"])
                generate.assert_not_called()

    def test_catalogs_are_read_only(self):
        for path in ("/voices", "/languages"):
            status, headers, _ = self.request({}, path=path)
            self.assertEqual(status, 405)
            self.assertEqual(headers["Allow"], "GET")

    def test_invalid_inputs_return_json_instead_of_audio(self):
        for body in [
            {},
            [],
            {"text": "hello"},
            {"language": "pt"},
            {"language": "pt", "text": "  "},
            {"language": "pt", "text": 123},
            {"language": "pt", "text": "x" * 1001},
            {"language": "xx", "text": "hello"},
            {"language": ["en"], "text": "hello"},
        ]:
            with self.subTest(body=body):
                status, headers, data = self.request(body)
                self.assertEqual(status, 422)
                self.assertEqual(headers.get_content_type(), "application/json")
                self.assertTrue(json.loads(data)["error"])

    def test_http_errors(self):
        self.assertEqual(self.request(b"{")[0], 400)
        self.assertEqual(self.request(b"{}", content_type="text/plain")[0], 415)
        self.assertEqual(self.request(b"x" * 65537)[0], 413)
        self.assertEqual(self.request(b"", method="GET")[0], 405)
        self.assertEqual(self.request(b"", path="/other")[0], 404)

    def test_inference_errors_do_not_leak_server_details(self):
        for text in ["error", "invalid", "silent"]:
            with self.subTest(text=text):
                with self.assertLogs("tts_api", level="ERROR"):
                    status, _, data = self.request({"text": text, "language": "auto"})
                self.assertEqual(status, 500)
                self.assertTrue(json.loads(data)["error"])
                self.assertNotIn(b"private checkpoint path", data)
