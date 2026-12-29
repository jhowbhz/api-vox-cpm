"""Run the local, single-model VoxCPM2 HTTP endpoint."""

import io
import json
import logging
import os
import tempfile
from http import HTTPStatus
from pathlib import Path
from typing import NamedTuple
from wsgiref.simple_server import make_server

from tts_options import generation_options, language_catalog, voice_catalog

logger = logging.getLogger(__name__)
MODEL_DIR = Path(__file__).resolve().parent / "models" / "VoxCPM2"
DOWNLOAD_DIR = Path(__file__).resolve().parent / "output" / "downloads"
DOCS_DIR = Path(__file__).resolve().parent / "docs"
MAX_BODY_BYTES = 64 * 1024

# Only explicitly published files are accessible, even inside docs/.
DOCUMENTS = {
    "/docs": ("index.html", "text/html"),
    "/openapi.json": ("openapi.json", "application/json"),
    "/docs/postman.json": ("postman.json", "application/json"),
    "/docs/insomnia.json": ("insomnia.json", "application/json"),
    "/docs/requests.http": ("requests.http", "text/plain"),
    "/docs/swagger-ui/swagger-ui-bundle.js": ("swagger-ui/swagger-ui-bundle.js", "text/javascript"),
    "/docs/swagger-ui/swagger-ui.css": ("swagger-ui/swagger-ui.css", "text/css"),
}
CLIENT_FILES = {"postman.json", "insomnia.json", "requests.http"}


class AudioFormat(NamedTuple):
    subtype: str
    content_type: str


AUDIO_FORMATS = {
    "wav": AudioFormat("PCM_16", "audio/wav"),
    "mp3": AudioFormat("MPEG_LAYER_III", "audio/mpeg"),
    "ogg": AudioFormat("VORBIS", "audio/ogg"),
}


def requested_format(payload: dict) -> str:
    value = payload.get("format", "wav")
    if isinstance(value, str):
        value = value.strip().lower()
        if value in AUDIO_FORMATS:
            return value
    raise ValueError("format must be wav, mp3 or ogg.")


def synthesize_audio(model, options: dict, extension: str) -> bytes:
    # Contract checks can run without loading native audio libraries.
    import numpy as np
    import soundfile as sf

    samples = model.generate(**options)
    if not np.any(samples) or not np.isfinite(samples).all():
        raise ValueError("Invalid audio returned by VoxCPM2")
    output = io.BytesIO()
    sf.write(
        output,
        samples,
        model.tts_model.sample_rate,
        format=extension.upper(),
        subtype=AUDIO_FORMATS[extension].subtype,
    )
    return output.getvalue()


def save_download(audio: bytes, extension: str) -> str:
    """Save locally because Postman's regular Send can preview attachments without saving them."""
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    output = tempfile.NamedTemporaryFile(dir=DOWNLOAD_DIR, prefix="voxcpm-", suffix=".part", delete=False)
    pending = Path(output.name)
    target = pending.with_suffix(f".{extension}")
    try:
        with output:
            output.write(audio)
        pending.rename(target)
    finally:
        pending.unlink(missing_ok=True)
    return target.name


def create_app(model):
    catalogs = {"/voices": voice_catalog(), "/languages": language_catalog()}

    def app(environ, start_response):
        def json_response(status, data, extra_headers=()):
            headers = [("Content-Type", "application/json; charset=utf-8"), *extra_headers]
            start_response(f"{status.value} {status.phrase}", headers)
            return [json.dumps(data, ensure_ascii=False).encode("utf-8")]

        def error(status, message):
            return json_response(status, {"error": message})

        path = environ["PATH_INFO"]
        if path in ("/docs/", "/swagger", "/swagger/"):
            path = "/docs"
        if path != "/tts" and path not in catalogs and path not in DOCUMENTS:
            return error(HTTPStatus.NOT_FOUND, "Use POST /tts, GET /voices or GET /languages.")
        allowed = "POST" if path == "/tts" else "GET"
        if environ["REQUEST_METHOD"] != allowed:
            return json_response(
                HTTPStatus.METHOD_NOT_ALLOWED, {"error": f"Use {allowed} {path}."}, [("Allow", allowed)]
            )
        if path in catalogs:
            return json_response(HTTPStatus.OK, catalogs[path])
        if path in DOCUMENTS:
            filename, content_type = DOCUMENTS[path]
            try:
                content = (DOCS_DIR / filename).read_bytes()
            except OSError:
                logger.exception("Could not read %s", filename)
                return error(HTTPStatus.INTERNAL_SERVER_ERROR, "Documentation unavailable.")
            headers = [
                ("Content-Type", f"{content_type}; charset=utf-8"),
                ("X-Content-Type-Options", "nosniff"),
                ("Cache-Control", "no-cache"),
            ]
            if filename in CLIENT_FILES:
                headers.append(("Content-Disposition", f'attachment; filename="{filename}"'))
            start_response("200 OK", headers)
            return [content]

        if environ.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/json":
            return error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Use Content-Type: application/json.")
        try:
            size = int(environ.get("CONTENT_LENGTH") or "0")
        except ValueError:
            return error(HTTPStatus.BAD_REQUEST, "Invalid Content-Length.")
        if size <= 0:
            return error(HTTPStatus.BAD_REQUEST, "A JSON request body is required.")
        if size > MAX_BODY_BYTES:
            return error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request exceeds 64 KiB.")
        try:
            payload = json.loads(environ["wsgi.input"].read(size).decode("utf-8"))
        except (ValueError, RecursionError):
            return error(HTTPStatus.BAD_REQUEST, "Invalid UTF-8 JSON.")
        if not isinstance(payload, dict):
            return error(HTTPStatus.UNPROCESSABLE_ENTITY, "Expected a JSON object with text and language.")
        download = payload.get("download", False)
        if not isinstance(download, bool):
            return error(HTTPStatus.UNPROCESSABLE_ENTITY, "download must be a boolean (true or false).")
        try:
            extension = requested_format(payload)
            options = generation_options(payload)
        except ValueError as exc:
            return error(HTTPStatus.UNPROCESSABLE_ENTITY, str(exc))

        try:
            audio = synthesize_audio(model, options, extension)
        except Exception:
            logger.exception("VoxCPM2 synthesis failed")
            return error(HTTPStatus.INTERNAL_SERVER_ERROR, "Speech synthesis failed.")
        if download:
            try:
                filename = save_download(audio, extension)
            except OSError:
                logger.exception("Could not save the audio download")
                return error(HTTPStatus.INTERNAL_SERVER_ERROR, "Could not save the audio download.")
            headers = [
                ("Content-Type", "application/octet-stream"),
                ("Content-Disposition", f'attachment; filename="{filename}"'),
                ("X-Content-Type-Options", "nosniff"),
                ("Cache-Control", "no-store"),
            ]
        else:
            disposition = "inline" if "download" in payload else "attachment"
            headers = [
                ("Content-Type", AUDIO_FORMATS[extension].content_type),
                ("Content-Disposition", f'{disposition}; filename="speech.{extension}"'),
            ]
        start_response("200 OK", headers)
        return [audio]

    return app


def main():
    from src.voxcpm import VoxCPM

    if os.name == "nt":
        os.environ.setdefault("VOXCPM_STREAM_WEIGHTS", "1")
    model = VoxCPM.from_pretrained(
        str(MODEL_DIR),
        local_files_only=True,
        load_denoiser=False,
        optimize=False,
        device=os.environ.get("VOXCPM_DEVICE", "auto"),
    )
    # One request at a time because generate() mutates the model's shared attention cache.
    with make_server("127.0.0.1", 8000, create_app(model)) as server:
        print("Ready: POST http://127.0.0.1:8000/tts", flush=True)
        print("Docs: http://127.0.0.1:8000/docs", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
