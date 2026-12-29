"""Keep the importable OpenAPI document in sync with the local HTTP contract."""

import json
import unittest
from pathlib import Path

from tts_api import AUDIO_FORMATS, requested_format
from tts_options import MAX_TEXT_LENGTH, QUALITY_STEPS, generation_options, language_catalog, voice_catalog

SPEC_PATH = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"


class OpenApiTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SPEC_PATH.is_file(), "Missing importable OpenAPI document")
        self.spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.tts = self.spec["paths"]["/tts"]["post"]

    def test_references_resolve_without_network_access(self):
        def check(node):
            if isinstance(node, dict):
                if "$ref" in node:
                    reference = node["$ref"]
                    self.assertTrue(reference.startswith("#/"), reference)
                    target = self.spec
                    for part in reference[2:].split("/"):
                        self.assertIn(part, target, reference)
                        target = target[part]
                for child in node.values():
                    check(child)
            elif isinstance(node, list):
                for child in node:
                    check(child)

        check(self.spec)

    def test_catalog_examples_match_api_responses(self):
        for path, catalog in (("/voices", voice_catalog()), ("/languages", language_catalog())):
            with self.subTest(path=path):
                response = self.spec["paths"][path]["get"]["responses"]["200"]
                self.assertEqual(response["content"]["application/json"]["example"], catalog)

    def test_request_schema_matches_supported_options(self):
        schema = self.spec["components"]["schemas"]["SpeechRequest"]
        fields = schema["properties"]
        self.assertCountEqual(schema["required"], ["text", "language"])
        self.assertEqual(fields["text"]["maxLength"], MAX_TEXT_LENGTH)
        self.assertCountEqual(fields["voice"]["enum"], [v["id"] for v in voice_catalog()["voices"]])
        self.assertEqual(fields["voice"]["default"], voice_catalog()["default"])
        self.assertCountEqual(fields["quality"]["enum"], [*QUALITY_STEPS, "high quality"])
        self.assertCountEqual(fields["format"]["enum"], AUDIO_FORMATS)
        self.assertEqual(fields["format"]["default"], requested_format({}))
        self.assertNotIn("default", fields["download"])  # Omitting the field differs from false.

    def test_all_speech_examples_are_valid_and_cover_the_output_formats(self):
        examples = self.tts["requestBody"]["content"]["application/json"]["examples"]
        formats = set()
        for name, example in examples.items():
            with self.subTest(example=name):
                payload = example["value"]
                generation_options(payload)
                formats.add(requested_format(payload))
                if "download" in payload:
                    self.assertIsInstance(payload["download"], bool)
        self.assertEqual(formats, set(AUDIO_FORMATS))

    def test_binary_responses_and_error_statuses_are_documented(self):
        responses = self.tts["responses"]
        self.assertTrue({"400", "404", "405", "413", "415", "422", "500"} <= responses.keys())
        content = responses["200"]["content"]
        expected = {item.content_type for item in AUDIO_FORMATS.values()} | {"application/octet-stream"}
        self.assertEqual(set(content), expected)
        for media in content.values():
            self.assertEqual(media["schema"]["format"], "binary")
        self.assertIn("Content-Disposition", responses["200"]["headers"])
