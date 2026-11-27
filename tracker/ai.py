"""
AI tekshiruv:
  1) transcribe(): video ovozi -> matn. Whisper shu serverning o'zida (faster-whisper) ishlaydi,
     tashqi kalit kerak emas. OPENAI_API_KEY berilsa OpenAI Whisper API ishlatiladi.
  2) analyze(): matn + caption -> Claude har bir mavzu bo'yicha 0–100% va izoh beradi.
  3) decide(): foizlar + admin chegaralari -> o'tdi / o'tmadi (admin keyin qo'lda o'zgartira oladi).
"""
import logging
import os
import subprocess
import tempfile

import anthropic
import numpy
import requests
from django.conf import settings
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class AiError(Exception):
    """retry=True — vaqtinchalik (tarmoq, limit), keyinroq qayta urinish mumkin."""

    def __init__(self, message, retry=False):
        super().__init__(message)
        self.retry = retry


# ---------- 1. Ovoz -> matn ----------

_whisper = None


def _local_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel  # og'ir import — faqat ai worker'da kerak
        _whisper = WhisperModel(settings.WHISPER_MODEL, device='cpu', compute_type='int8')
    return _whisper


def _extract_audio(video_path: str, out_path: str) -> bool:
    res = subprocess.run(
        ['ffmpeg', '-y', '-i', video_path, '-vn', '-ac', '1', '-ar', '16000', '-b:a', '64k', out_path],
        capture_output=True, timeout=300,
    )
    return res.returncode == 0 and os.path.getsize(out_path) > 0


def _hint() -> str:
    """Whisper'ga ishora: brend nomlari, mavzular, majburiy so'zlar — shu so'zlar to'g'ri yoziladi."""
    from .models import AiConfig, Topic
    parts = list(Topic.objects.filter(is_active=True).values_list('name', flat=True)) + AiConfig.get().words()
    return ', '.join(parts)[:400]


# def transcribe(video_path: str) -> str:  # eski: ishorasiz
def transcribe(video_path: str) -> str:
    """Videodagi nutqni matnga aylantiradi. Ovoz bo'lmasa ''. """
    with tempfile.NamedTemporaryFile(suffix='.mp3') as audio:
        if not _extract_audio(video_path, audio.name):
            return ''  # ovoz yo'lagi yo'q
        if settings.OPENAI_API_KEY:
            try:
                with open(audio.name, 'rb') as f:
                    r = requests.post(
                        'https://api.openai.com/v1/audio/transcriptions',
                        headers={'Authorization': f'Bearer {settings.OPENAI_API_KEY}'},
                        files={'file': ('audio.mp3', f, 'audio/mpeg')},
                        data={'model': 'whisper-1', **({'language': settings.WHISPER_LANGUAGE} if settings.WHISPER_LANGUAGE else {})},
                        timeout=180,
                    )
                r.raise_for_status()
                return r.json().get('text', '').strip()
            except requests.RequestException as exc:
                raise AiError(f'Whisper API xatosi: {exc}', retry=True) from exc
        try:
            # audio ffmpeg bilan 16 kHz float massivga o'qiladi (PyAV versiyalariga bog'liq bo'lmaslik uchun)
            raw = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', audio.name, '-f', 'f32le', '-ac', '1',
                                  '-ar', '16000', '-'], capture_output=True, timeout=300, check=True).stdout
            samples = numpy.frombuffer(raw, dtype=numpy.float32)
            # segments, _info = _local_whisper().transcribe(
            #     samples, language=settings.WHISPER_LANGUAGE or None, vad_filter=True, beam_size=5)  # eski
            segments, _info = _local_whisper().transcribe(
                samples, language=settings.WHISPER_LANGUAGE or None, vad_filter=True, beam_size=5,
                initial_prompt=_hint() or None)  # brend/mavzu so'zlari aniqroq taniladi
            return ' '.join(s.text.strip() for s in segments).strip()
        except Exception as exc:  # noqa: BLE001 — model yuklanmasa ham post "xato" bo'lib qoladi
            raise AiError(f'Transkripsiya xatosi: {exc}', retry=True) from exc


# ---------- 2. Claude tahlili ----------

class TopicScore(BaseModel):
    topic_id: int
    percent: int
    reason: str


class Analysis(BaseModel):
    topics: list[TopicScore]
    caption_percent: int
    caption_reason: str
    summary: str


SYSTEM = """Siz marketing aksiyasi uchun qisqa videolarni (Instagram Reels) tekshiruvchi moderatorsiz.
Sizga videodagi nutqning avtomatik transkripsiyasi (nutqni aniqlash xatolari bo'lishi mumkin; matn \
o'zbek, rus yoki ingliz tilida bo'lishi mumkin) va user yozgan caption beriladi.

Har bir mavzu uchun video mazmuni shu mavzuga necha foiz mos ekanini 0 dan 100 gacha butun son bilan \
baholang. Asosan nutqqa qarang, caption'ni qo'shimcha dalil sifatida hisobga oling. Mavzu umuman \
tilga olinmasa 0–10, yuzaki eslatilsa 30–60, asosiy mavzu bo'lsa 70–100.
Caption'ni alohida baholang: mavzularga qanchalik mos va aksiya uchun yaroqli (haqoratsiz, \
aldamchi emas) — 0–100.

Izohlar (reason, caption_reason, summary) o'zbek tilida, har biri bitta qisqa gap bo'lsin. \
Har bir mavzuni topic_id si bilan qaytaring."""

_client = None


def _claude():
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY or None, max_retries=3)
    return _client


def analyze(transcript: str, caption: str, topics: list, instructions: str = '') -> dict:
    """Claude'dan har mavzu bo'yicha foiz oladi. Qaytaradi: ai_result lug'ati (decide() dan oldin)."""
    if not settings.ANTHROPIC_API_KEY:
        raise AiError("ANTHROPIC_API_KEY sozlanmagan (.env)")
    if not settings.ANTHROPIC_API_KEY.startswith('sk-ant-'):
        raise AiError("ANTHROPIC_API_KEY noto'g'ri: Anthropic kaliti 'sk-ant-' bilan boshlanadi "
                      "(console.anthropic.com -> API Keys)")

    topic_lines = '\n'.join(f'- topic_id={t.id}: {t.name}' + (f' — {t.description}' if t.description else '')
                            for t in topics)
    extra = f'\n\nAdmin ko\'rsatmasi:\n{instructions}' if instructions.strip() else ''
    content = (f'Mavzular:\n{topic_lines}{extra}\n\n'
               f'<transcript>\n{transcript or "(videoda nutq yo`q)"}\n</transcript>\n\n'
               f'<caption>\n{caption or "(caption yozilmagan)"}\n</caption>')
    try:
        response = _claude().beta.messages.parse(
            model=settings.CLAUDE_MODEL,
            max_tokens=4000,
            system=SYSTEM,
            messages=[{'role': 'user', 'content': content}],
            output_config={'effort': 'low'},  # oddiy baholash — kam token
            output_format=Analysis,
            # model xavfsizlik sababli rad etsa, server boshqa modelda qayta urinadi
            betas=['server-side-fallback-2026-07-01'],
            fallbacks='default',
        )
    except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError) as exc:
        raise AiError(f'Claude vaqtincha javob bermadi: {exc}', retry=True) from exc
    except anthropic.APIStatusError as exc:
        raise AiError(f'Claude xatosi ({exc.status_code}): {exc.message}') from exc

    if response.stop_reason == 'refusal':
        raise AiError('Claude bu videoni baholashdan bosh tortdi')
    parsed = response.parsed_output
    if parsed is None:
        raise AiError(f'Claude javobi tushunarsiz (stop_reason={response.stop_reason})')

    by_id = {s.topic_id: s for s in parsed.topics}
    clamp = lambda v: max(0, min(100, int(v)))  # noqa: E731
    return {
        'topics': [{
            'topic_id': t.id, 'name': t.name, 'min_percent': t.min_percent,
            'percent': clamp(by_id[t.id].percent) if t.id in by_id else 0,
            'reason': by_id[t.id].reason if t.id in by_id else 'AI baho bermadi',
            'edited': False,
        } for t in topics],
        'caption': {'percent': clamp(parsed.caption_percent), 'reason': parsed.caption_reason},
        'summary': parsed.summary,
        'model': response.model,
        'tokens': {'input': response.usage.input_tokens, 'output': response.usage.output_tokens},
    }


# ---------- 3. Qaror ----------

def missing_words(caption: str, words: list[str]) -> list[str]:
    low = (caption or '').lower()
    return [w for w in words if w.lower() not in low]


def decide(result: dict, caption: str, words: list[str]) -> tuple[float | None, bool]:
    """(o'rtacha foiz, o'tdimi). O'tish: har mavzu o'z chegarasidan yuqori va caption'da majburiy so'zlar bor."""
    topics = result.get('topics') or []
    missing = missing_words(caption, words)
    result.setdefault('caption', {})['missing_words'] = missing
    score = round(sum(t['percent'] for t in topics) / len(topics), 1) if topics else None
    passed = all(t['percent'] >= t['min_percent'] for t in topics) and not missing
    return score, passed
