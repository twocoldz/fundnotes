#!/usr/bin/env python3
"""
Synthesize warm, gentle Chinese New Year narration for「80号慢巴士」V03
via edge-tts (zh-CN-YunxiNeural, rate="+4%"), compose a copyright-free
G-major / C-major warm music-box & electric-piano BGM with exact sample count,
and output timeline.json + subtitles.srt + dual audio masters.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import wave
from pathlib import Path

import edge_tts
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
DIST_DIR = BASE_DIR / "dist"
SEG_DIR = AUDIO_DIR / "segments"

for d in (DATA_DIR, AUDIO_DIR, DIST_DIR, SEG_DIR):
    d.mkdir(parents=True, exist_ok=True)

VOICE = "zh-CN-YunxiNeural"
RATE = "+4%"
SAMPLE_RATE = 44100

LEAD_IN = 0.35
GAP_LINE = 0.22
TAIL_OUT = 0.60
FINAL_OUTRO_PAD = 1.40


def build_scenes_script() -> list[dict]:
    return [
        {
            "id": "scene_01",
            "title": "驶向2027：新年快乐开场",
            "lines": [
                "各位乘客大家好，这里是八十号慢巴士，我是阿慢车长。",
                "二零二六年的最后一站，马上就要到站了。",
                "今天不聊任何复杂的事，只想认真祝你，二零二七，新年快乐。",
            ],
        },
        {
            "id": "scene_02",
            "title": "告别2026：穿过四季，谢谢自己",
            "lines": [
                "这一年，我们一起走过了春天的忙碌、夏天的滚烫，也迎来了秋天的微风和冬天的安静。",
                "不管今年顺不顺利，能平平安安走到岁末，其实就已经很了不起了。",
                "先给自己泡一杯热茶，轻轻说一句，这一年，辛苦了。",
            ],
        },
        {
            "id": "scene_03",
            "title": "2027三个生活小愿望",
            "lines": [
                "新的一年，阿慢车长有三个小小的生活愿望，想送给你。",
                "第一，好好吃饭，早点睡觉，把身体照顾得暖暖和和。",
                "第二，偶尔放下手机，多去看看窗外的云，吹吹傍晚的风。",
                "第三，把更多时间留给真正在乎的人，好好吃一顿热乎的饭。",
            ],
        },
        {
            "id": "scene_04",
            "title": "不必事事满分：允许慢半拍",
            "lines": [
                "二零二七年，不必追着别人的速度往前赶，也不用事事都考一百分。",
                "允许自己偶尔慢半拍，发发呆，晒晒太阳。",
                "生活本来就不是赶路，而是好好感受窗外的风景。",
            ],
        },
        {
            "id": "scene_05",
            "title": "检票登车2027：许愿收尾",
            "lines": [
                "二零二七年的专属车票已经为你备好了，座位依然是靠窗晒太阳的好位置。",
                "新的一年，你最想完成哪一件生活小事呢？欢迎在评论区许个愿。",
                "八十号慢巴士和阿慢车长，祝你新年快乐，平安喜乐，我们二零二七见。",
            ],
        },
    ]


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


async def synth_line(text: str, out_mp3: Path) -> None:
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(text=text, voice=VOICE, rate=RATE)
            await comm.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed for '{text[:20]}...': {last_err}")


def trim_silence(arr: np.ndarray, thresh: int = 300, pad_sec: float = 0.065) -> np.ndarray:
    """Trim dead leading/trailing TTS padding while keeping soft natural breaths."""
    mono_abs = np.max(np.abs(arr), axis=1)
    idx = np.where(mono_abs > thresh)[0]
    if len(idx) == 0:
        return arr
    pad = int(round(pad_sec * SAMPLE_RATE))
    i0 = max(0, int(idx[0]) - pad)
    i1 = min(len(arr), int(idx[-1]) + pad)
    return arr[i0:i1]


def format_srt_time(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_voice_track(scenes: list[dict]) -> tuple[np.ndarray, list[dict], float]:
    for f in SEG_DIR.glob("*"):
        f.unlink(missing_ok=True)

    chunks: list[np.ndarray] = []
    timeline_scenes: list[dict] = []
    cur_t = 0.0

    def silence(dur: float) -> np.ndarray:
        return np.zeros((int(round(dur * SAMPLE_RATE)), 2), dtype=np.int16)

    for si, sc in enumerate(scenes):
        sc_start = cur_t
        subtitles: list[dict] = []
        chunks.append(silence(LEAD_IN))
        cur_t += LEAD_IN

        for li, text in enumerate(sc["lines"]):
            mp3_path = SEG_DIR / f"{sc['id']}_{li:02d}.mp3"
            wav_path = SEG_DIR / f"{sc['id']}_{li:02d}.wav"
            asyncio.run(synth_line(text, mp3_path))
            subprocess.check_call(
                [
                    "ffmpeg", "-y", "-loglevel", "error",
                    "-i", str(mp3_path),
                    "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le",
                    str(wav_path),
                ]
            )
            with wave.open(str(wav_path), "rb") as wf:
                frames = wf.readframes(wf.getnframes())
                arr = np.frombuffer(frames, dtype=np.int16).reshape(-1, 2)
            arr = trim_silence(arr)
            dur = len(arr) / SAMPLE_RATE
            chunks.append(arr)
            subtitles.append({
                "text": text,
                "start": round(cur_t, 3),
                "end": round(cur_t + dur, 3),
            })
            cur_t += dur
            if li < len(sc["lines"]) - 1:
                chunks.append(silence(GAP_LINE))
                cur_t += GAP_LINE

        out_pad = TAIL_OUT + (FINAL_OUTRO_PAD if si == len(scenes) - 1 else 0.0)
        chunks.append(silence(out_pad))
        cur_t += out_pad
        timeline_scenes.append({
            "id": sc["id"],
            "title": sc["title"],
            "start": round(sc_start, 3),
            "end": round(cur_t, 3),
            "duration": round(cur_t - sc_start, 3),
            "subtitles": subtitles,
        })
        print(f"  [{sc['id']}] {sc_start:6.2f}s -> {cur_t:6.2f}s ({cur_t - sc_start:.2f}s, {len(subtitles)} cues)")

    full_voice = np.vstack(chunks).astype(np.float64) / 32768.0
    rms = float(np.sqrt(np.mean(full_voice ** 2) + 1e-12))
    gain = min(0.18 / rms, 0.88 / max(float(np.max(np.abs(full_voice))), 1e-6))
    full_voice = np.tanh(full_voice * gain * 1.04) / np.tanh(1.04)
    total_dur = len(full_voice) / SAMPLE_RATE
    return full_voice, timeline_scenes, total_dur


def compose_newyear_bgm(duration_sec: float, n_samples: int) -> np.ndarray:
    """
    Bright, cozy G-major / C-major New Year music-box & warm electric-piano bed
    with gentle chime harmonics on each bar downbeat. Exact sample count.
    """
    t = np.arange(n_samples, dtype=np.float64) / SAMPLE_RATE
    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    # Warm uplifting progression: Gmaj9 -> Em7 -> Cmaj9 -> D6/9 (alternating bridge warmth)
    chords = [
        [196.00, 246.94, 293.66, 369.99, 440.00],  # Gmaj9
        [164.81, 246.94, 293.66, 329.63, 392.00],  # Em7
        [130.81, 196.00, 246.94, 293.66, 329.63],  # Cmaj9
        [146.83, 220.00, 246.94, 329.63, 369.99],  # D6/9
    ]
    # Gentle music-box / celesta arpeggio notes (bright, festive, non-cluttered)
    melody = [
        [587.33, 493.88, 739.99, 587.33],
        [493.88, 392.00, 587.33, 493.88],
        [523.25, 493.88, 587.33, 659.25],
        [587.33, 523.25, 493.88, 440.00],
    ]
    chimes = [783.99, 659.25, 1046.50, 880.00]  # G5, E5, C6, A5

    bar_dur = 2.8
    num_bars = int(np.ceil(duration_sec / bar_dur))
    for bar in range(num_bars):
        ci = bar % len(chords)
        b_start = int(bar * bar_dur * SAMPLE_RATE)
        b_len = min(int(bar_dur * SAMPLE_RATE), n_samples - b_start)
        if b_len <= 0:
            break
        lt = np.arange(b_len, dtype=np.float64) / SAMPLE_RATE
        env_pad = np.minimum(lt / 0.24, 1.0) * np.exp(-lt * 0.52)
        pad_l = np.zeros(b_len, dtype=np.float64)
        pad_r = np.zeros(b_len, dtype=np.float64)
        for ni, freq in enumerate(chords[ci]):
            pan = 0.30 + 0.40 * (ni / max(len(chords[ci]) - 1, 1))
            tone = (
                np.sin(2 * np.pi * freq * lt) * 0.84
                + np.sin(2 * np.pi * freq * 2.0 * lt) * 0.14 * np.exp(-lt * 1.5)
                + np.sin(2 * np.pi * freq * 1.0015 * lt) * 0.10
            )
            amp = 0.145 if ni == 0 else 0.095
            pad_l += tone * amp * (1.0 - pan * 0.45)
            pad_r += tone * amp * (0.55 + pan * 0.45)
        left[b_start : b_start + b_len] += pad_l * env_pad
        right[b_start : b_start + b_len] += pad_r * env_pad

        # Soft downbeat festive chime bell
        cf = chimes[ci]
        c_len = min(int(2.2 * SAMPLE_RATE), n_samples - b_start)
        if c_len > 0:
            ct = np.arange(c_len, dtype=np.float64) / SAMPLE_RATE
            env_c = np.minimum(ct / 0.008, 1.0) * np.exp(-ct * 2.3)
            bell = (
                np.sin(2 * np.pi * cf * ct)
                + 0.28 * np.sin(2 * np.pi * cf * 2.0 * ct) * np.exp(-ct * 3.8)
                + 0.10 * np.sin(2 * np.pi * cf * 3.0 * ct) * np.exp(-ct * 6.0)
            ) * 0.052 * env_c
            pan_c = 0.38 if bar % 2 == 0 else 0.62
            left[b_start : b_start + c_len] += bell * (1.0 - pan_c * 0.45)
            right[b_start : b_start + c_len] += bell * (0.55 + pan_c * 0.45)

        # Warm music-box / celesta melody plucks
        beat_step = bar_dur / 4.0
        for bi, mfreq in enumerate(melody[ci]):
            m_start = b_start + int(bi * beat_step * SAMPLE_RATE)
            m_len = min(int(1.5 * SAMPLE_RATE), n_samples - m_start)
            if m_len <= 0:
                continue
            mt = np.arange(m_len, dtype=np.float64) / SAMPLE_RATE
            env_m = np.minimum(mt / 0.012, 1.0) * np.exp(-mt * 3.4)
            pluck = (
                np.sin(2 * np.pi * mfreq * mt)
                + 0.22 * np.sin(2 * np.pi * mfreq * 2.0 * mt) * np.exp(-mt * 5.2)
            ) * 0.068 * env_m
            if bi % 2 == 0:
                left[m_start : m_start + m_len] += pluck * 0.85
                right[m_start : m_start + m_len] += pluck * 0.55
            else:
                left[m_start : m_start + m_len] += pluck * 0.55
                right[m_start : m_start + m_len] += pluck * 0.85

    fade_in = np.minimum(t / 1.4, 1.0)
    fade_out = np.minimum(np.maximum((duration_sec - t) / 2.6, 0.0), 1.0)
    env = fade_in * fade_out
    left *= env
    right *= env
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    return np.stack([left * (0.66 / peak), right * (0.66 / peak)], axis=1)


def save_wav(stereo_f64: np.ndarray, path: Path) -> None:
    pcm = np.clip(stereo_f64 * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())


def wav_to_m4a(wav_path: Path, m4a_path: Path, bitrate: str = "192k") -> None:
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(wav_path),
            "-c:a", "aac", "-b:a", bitrate, "-ar", str(SAMPLE_RATE),
            str(m4a_path),
        ]
    )


def main() -> None:
    scenes = build_scenes_script()

    print(f"Synthesizing warm New Year narration with {VOICE} (rate={RATE}, silence-trimmed)...")
    voice_f64, timeline_scenes, total_dur = build_voice_track(scenes)
    n_samples = len(voice_f64)
    print(f"Total narration timeline duration: {total_dur:.3f}s ({n_samples} samples)")

    timeline = {
        "voice": VOICE,
        "rate": RATE,
        "total_duration": round(total_dur, 3),
        "scenes": timeline_scenes,
    }
    (DATA_DIR / "timeline.json").write_text(
        json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    srt_lines: list[str] = []
    idx = 1
    for sc in timeline_scenes:
        for sub in sc["subtitles"]:
            srt_lines.append(str(idx))
            srt_lines.append(f"{format_srt_time(sub['start'])} --> {format_srt_time(sub['end'])}")
            srt_lines.append(sub["text"])
            srt_lines.append("")
            idx += 1
    (DIST_DIR / "subtitles.srt").write_text("\n".join(srt_lines), encoding="utf-8")

    print("Composing original warm New Year music-box BGM (exact sample match)...")
    bgm_f64 = compose_newyear_bgm(total_dur, n_samples)

    voice_wav = AUDIO_DIR / "voice_full.wav"
    bgm_wav = AUDIO_DIR / "bgm.wav"
    mix_wav = AUDIO_DIR / "mix_voice_bgm.wav"
    save_wav(voice_f64, voice_wav)
    save_wav(bgm_f64 * 0.48, bgm_wav)

    # Voice at 100%, warm New Year BGM bed at 15%
    mixed = np.clip(voice_f64 + bgm_f64 * 0.15, -0.96, 0.96)
    save_wav(mixed, mix_wav)

    master_voice_bgm = AUDIO_DIR / "master_voice_bgm.m4a"
    master_bgm_only = AUDIO_DIR / "master_bgm_only.m4a"
    wav_to_m4a(mix_wav, master_voice_bgm, "192k")
    wav_to_m4a(bgm_wav, master_bgm_only, "160k")
    mix_wav.unlink(missing_ok=True)

    print(
        f"Audio ready:\n"
        f"  - {master_voice_bgm} ({ffprobe_duration(master_voice_bgm):.3f}s)\n"
        f"  - {master_bgm_only} ({ffprobe_duration(master_bgm_only):.3f}s)\n"
        f"  - {DIST_DIR / 'subtitles.srt'} ({idx - 1} cues)"
    )


if __name__ == "__main__":
    main()
