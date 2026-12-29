"""Public catalogs and their mapping to VoxCPM2 generation parameters."""

import unicodedata
from pathlib import Path

MAX_TEXT_LENGTH = 1000
VOICE_DIR = Path(__file__).resolve().parent / "assets" / "voices"
QUALITY_STEPS = {"standard": 10, "high": 20, "ultra": 30}
DEFAULT_VOICE = "default"
VOICES = {
    "default": {
        "name": "Automática",
        "description": "O modelo escolhe a voz a cada geração.",
        "type": "generated",
        "reference_language": None,
    },
    "clara": {
        "name": "Clara",
        "description": "Voz feminina, clara e descontraída.",
        "type": "synthetic_reference",
        "reference_language": "pt-BR",
    },
    "davi": {
        "name": "Davi",
        "description": "Voz masculina, grave, em tom de narração.",
        "type": "synthetic_reference",
        "reference_language": "pt-BR",
    },
    "maya": {
        "name": "Maya",
        "description": "Voz feminina, animada e enfática.",
        "type": "synthetic_reference",
        "reference_language": "en",
    },
    "noah": {
        "name": "Noah",
        "description": "Voz masculina, suave e pausada.",
        "type": "synthetic_reference",
        "reference_language": "en",
    },
}
LANGUAGES = {
    "ar": ("Árabe", "Arabic"),
    "my": ("Birmanês", "Burmese"),
    "zh": ("Chinês", "Chinese"),
    "da": ("Dinamarquês", "Danish"),
    "nl": ("Holandês", "Dutch"),
    "en": ("Inglês", "English"),
    "fi": ("Finlandês", "Finnish"),
    "fr": ("Francês", "French"),
    "de": ("Alemão", "German"),
    "el": ("Grego", "Greek"),
    "he": ("Hebraico", "Hebrew"),
    "hi": ("Hindi", "Hindi"),
    "id": ("Indonésio", "Indonesian"),
    "it": ("Italiano", "Italian"),
    "ja": ("Japonês", "Japanese"),
    "km": ("Khmer", "Khmer"),
    "ko": ("Coreano", "Korean"),
    "lo": ("Laociano", "Lao"),
    "ms": ("Malaio", "Malay"),
    "no": ("Norueguês", "Norwegian"),
    "pl": ("Polonês", "Polish"),
    "pt": ("Português", "Portuguese"),
    "ru": ("Russo", "Russian"),
    "es": ("Espanhol", "Spanish"),
    "sw": ("Suaíli", "Swahili"),
    "sv": ("Sueco", "Swedish"),
    "tl": ("Tagalo", "Tagalog"),
    "th": ("Tailandês", "Thai"),
    "tr": ("Turco", "Turkish"),
    "vi": ("Vietnamita", "Vietnamese"),
}
VARIANTS = {
    "pt-BR": ("Português do Brasil", "Brazilian Portuguese"),
    "pt-PT": ("Português de Portugal", "European Portuguese"),
    "en-US": ("Inglês americano", "American English"),
    "en-GB": ("Inglês britânico", "British English"),
}


def _language_key(value: str) -> str:
    normalized = unicodedata.normalize("NFD", value.strip().casefold().replace("_", "-"))
    return "".join(char for char in normalized if not unicodedata.combining(char))


LANGUAGE_HINTS = {
    _language_key(alias): english
    for code, (name, english) in (LANGUAGES | VARIANTS).items()
    for alias in (code, name, english)
}


def language_catalog() -> dict:
    def entries(options):
        return [{"code": code, "name": name, "english_name": english} for code, (name, english) in options.items()]

    return {"languages": entries(LANGUAGES), "variants": entries(VARIANTS), "automatic": "auto"}


def voice_catalog() -> dict:
    return {"default": DEFAULT_VOICE, "voices": [{"id": key, **info} for key, info in VOICES.items()]}


def speech_prompt(text: str, language: str) -> str:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT_LENGTH:
        raise ValueError(f"text must contain 1 to {MAX_TEXT_LENGTH} characters.")
    if not isinstance(language, str):
        raise ValueError("language must be a string, e.g. pt-BR.")
    key = _language_key(language)
    if key == "auto":
        return text.strip()
    if key not in LANGUAGE_HINTS:
        raise ValueError("Unsupported language. See GET /languages.")
    # VoxCPM2 infers language from text. Voice Design can guide pronunciation but cannot translate.
    return f"(A native speaker of {LANGUAGE_HINTS[key]}){text.strip()}"


def generation_options(payload: dict) -> dict:
    prompt = speech_prompt(payload.get("text"), payload.get("language"))
    quality = payload.get("quality", "standard")
    if isinstance(quality, str):
        quality = quality.strip().casefold().replace("_", " ").replace("-", " ")
        if quality == "high quality":
            quality = "high"
    if not isinstance(quality, str) or quality not in QUALITY_STEPS:
        raise ValueError("quality must be standard, high, high quality or ultra.")

    voice = payload.get("voice", DEFAULT_VOICE)
    if isinstance(voice, str):
        voice = voice.strip().casefold()
    if not isinstance(voice, str) or voice not in VOICES:
        raise ValueError("Unsupported voice. Use an id from GET /voices.")
    options = {"text": prompt, "inference_timesteps": QUALITY_STEPS[quality]}
    if voice != DEFAULT_VOICE:
        options["reference_wav_path"] = str(VOICE_DIR / f"{voice}.wav")
    return options
