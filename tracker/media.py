# video bilan ishlash qismi
import json
import logging
import os
import subprocess
import tempfile

import requests

logger = logging.getLogger(__name__)

# rels chegarasi
MIN_DURATION, MAX_DURATION = 3, 90


class VideoError(Exception):
    pass


def probe(path: str) -> dict:
    try:
        res = subprocess.run(
            ['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,codec_name,width,height',
             '-show_entries', 'format=duration', '-of', 'json', path],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(res.stdout or '{}')
    except (subprocess.SubprocessError, ValueError) as exc:
        raise VideoError(f"Vvdeoni o'qib bo'lmadi: {exc}") from exc

    streams = data.get('streams', [])
    video = next((s for s in streams if s.get('codec_type') == 'video'), None)
    audio = next((s for s in streams if s.get('codec_type') == 'audio'), None)
    if not video:
        raise VideoError('Faylda video topilmadi.')
    return {
        'width': int(video.get('width') or 0),
        'height': int(video.get('height') or 0),
        'duration': float(data.get('format', {}).get('duration') or 0),
        'video_codec': video.get('codec_name', ''),
        'audio_codec': audio.get('codec_name', '') if audio else '',
    }

# instagram videoni vaqtinchalik faylga saqlash
def download(url: str) -> str:
    fd, path = tempfile.mkstemp(suffix='.mp4')
    with os.fdopen(fd, 'wb') as f, requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        for chunk in r.iter_content(1024 * 256):
            f.write(chunk)
    return path

# rels tayyorlanash
def prepare(path: str) -> dict:

    info = probe(path)
    if not MIN_DURATION <= info['duration'] <= MAX_DURATION:
        raise VideoError(f"Davomiylik {info['duration']:.0f} soniya, {MIN_DURATION}–{MAX_DURATION} bo'lishi kerak.")
    if info['video_codec'] == 'h264' and info['audio_codec'] == 'aac':
        return info

    fd, tmp = tempfile.mkstemp(suffix='.mp4', dir=os.path.dirname(path))
    os.close(fd)
    cmd = ['ffmpeg', '-y', '-i', path]
    if not info['audio_codec']:
        cmd += ['-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100', '-shortest']
    cmd += ['-map', '0:v:0', '-map', '0:a:0' if info['audio_codec'] else '1:a:0',
            '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p',
            '-vf', "scale='min(1080,iw)':-2", '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', tmp]
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=600)
        if res.returncode != 0:
            raise VideoError("Videoni Reels formatiga o'girib bo'lmadi.")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return probe(path)
