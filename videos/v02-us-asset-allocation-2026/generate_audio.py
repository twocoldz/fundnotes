#!/usr/bin/env python3
"""
Synthesize crisp Chinese AI narration for V02 (US market 2026 asset allocation)
via edge-tts (zh-CN-YunxiNeural, rate=+12%), trim dead TTS silence, normalize
exact sample length via numpy (no loudnorm truncation), compose a warm copyright-
free F-major lo-fi BGM track, and export timeline.json + subtitles.srt + dual
audio masters.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import wave
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import edge_tts
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
DIST_DIR = BASE_DIR / "dist"
SEG_DIR = AUDIO_DIR / "segments"

for d in (AUDIO_DIR, DIST_DIR, SEG_DIR):
    d.mkdir(parents=True, exist_ok=True)

VOICE = "zh-CN-YunxiNeural"
RATE = "+12%"
SAMPLE_RATE = 44100

LEAD_IN = 0.25
GAP_LINE = 0.14
TAIL_OUT = 0.42


def r1(val: float) -> float:
    """Standard ROUND_HALF_UP to 1 decimal place (matches Chinese financial convention)."""
    return float(Decimal(str(val)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def build_scenes_script(metrics: dict) -> list[dict]:
    m26 = metrics["y2026"]["metrics"]
    m2y = metrics["y2025_2026"]["metrics"]
    corr2y = metrics["y2025_2026"]["correlations"]

    corr_sp_ndx = corr2y["sp500"]["nasdaq100"]

    gold_mdd26 = abs(r1(m26["gold"]["max_drawdown_pct"]))
    gold_hi26 = r1(m26["gold"]["high_ret_pct"])
    gold_ret26 = abs(r1(m26["gold"]["return_pct"]))
    gold_vol26 = r1(m26["gold"]["annual_vol_pct"])

    ndx_mdd26 = abs(r1(m26["nasdaq100"]["max_drawdown_pct"]))
    ndx_vol26 = r1(m26["nasdaq100"]["annual_vol_pct"])
    sp_vol26 = r1(m26["sp500"]["annual_vol_pct"])
    div_ret26 = r1(m26["us_div"]["return_pct"])

    tlt_mdd26 = abs(r1(m26["us_long_bond"]["max_drawdown_pct"]))
    tlt_ret26 = abs(r1(m26["us_long_bond"]["return_pct"]))
    shy_ret26 = r1(m26["us_short_bond"]["return_pct"])

    eq_mdd26 = abs(r1(m26["equal_25"]["max_drawdown_pct"]))
    bal_ret26 = r1(m26["balanced_q"]["return_pct"])
    bal_mdd26 = abs(r1(m26["balanced_q"]["max_drawdown_pct"]))
    bal_vol26 = r1(m26["balanced_q"]["annual_vol_pct"])
    vol_drop = r1((1.0 - m26["balanced_q"]["annual_vol_pct"] / m26["gold"]["annual_vol_pct"]) * 100.0)

    bal_ret2y = r1(m2y["balanced_q"]["return_pct"])
    rebal_bonus = r1(m2y["balanced_q"]["return_pct"] - m2y["balanced_bh"]["return_pct"])
    bal_mdd2y = abs(r1(m2y["balanced_q"]["max_drawdown_pct"]))

    return [
        {
            "id": "scene_01",
            "title": "开场：2026美股三大过山车",
            "lines": [
                "2026年，很多投资美股的人，同样坐了一趟过山车。",
                f"去年大涨的国际黄金，今年从高点回撤了{gold_mdd26:.1f}%。",
                f"纳斯达克100年中回撤了{ndx_mdd26:.1f}%，就连被当作避险工具的超长期美债，也回撤了{tlt_mdd26:.1f}%。",
                "美股市场怎么搭配才能真正降波动？今天用真实日线数据跑一遍回测。",
            ],
        },
        {
            "id": "scene_02",
            "title": "2026单资产走势回放",
            "lines": [
                "我们把2025年底净值统一设为100，逐日回放2026年美国市场六大资产的真实走势。",
                f"国际黄金一月底冲到{100 + gold_hi26:.0f}后持续回落，全年收跌{gold_ret26:.1f}%。",
                "纳斯达克100与标普500虽然全年收涨，但中途都经历过两位数回撤。",
                f"反倒是去年不起眼的美股红利指数，今年大涨了{div_ret26:.1f}%。",
                f"而在债市里，二十年以上超长期美债全年跌了{tlt_ret26:.1f}%，一至三年短期美债稳稳收涨{shy_ret26:.1f}%，最大回撤不到1%。",
            ],
        },
        {
            "id": "scene_03",
            "title": "反面案例：各买25%",
            "lines": [
                "很多人觉得，把标普500、纳斯达克100、国际黄金和超长期美债各买四分之一，就算很分散了。",
                f"看这条红色虚线：全年收益几乎原地踏步，最大回撤依然高达{eq_mdd26:.1f}%。",
                f"原因有两个：一是标普500和纳斯达克100高度重叠，近两年日收益相关性高达{corr_sp_ndx:.2f}，回调时几乎同步下跌；",
                "二是黄金和科技股吃掉了九成以上的波动风险，而超长期美债自身波动超过10%，根本没起到稳压作用。",
            ],
        },
        {
            "id": "scene_04",
            "title": "均衡组合登场",
            "lines": [
                "现在换成按风险分工的美股示范组合：五成短期美债压舱，三成美股由标普500和美股红利平分，",
                "再搭配一成纳斯达克100和一成国际黄金，每季度再平衡一次。",
                "看这条森林绿的粗实线，稳稳穿过了2026年的剧烈震荡。",
                f"全年稳健收涨{bal_ret26:.1f}%，最大回撤直接压到{bal_mdd26:.1f}%。",
            ],
        },
        {
            "id": "scene_05",
            "title": "波动率与回撤大考",
            "lines": [
                f"把数字摆出来对比：国际黄金波动率{gold_vol26:.1f}%，纳斯达克100达到{ndx_vol26:.1f}%，标普500也有{sp_vol26:.1f}%。",
                f"而均衡组合直接压到{bal_vol26:.1f}%，比单买黄金整整降了{vol_drop:.1f}%。",
                "最大回撤也从三成多压进6%以内，这就是短债压舱加上红利互补的减震效果。",
            ],
        },
        {
            "id": "scene_06",
            "title": "两年周期与再平衡彩蛋",
            "lines": [
                "配五成短期美债会错过牛市吗？拉长到2025至2026两年完整周期看一眼。",
                "这两年经历过2025年四月暴跌与2026年黄金回调，超长期美债两年几乎没涨，纳斯达克100最大回撤超过22%。",
                "而均衡组合依靠季度再平衡，在黄金冲高时自动止盈，顺手补进低估的美股红利，",
                f"两年累计稳赚{bal_ret2y:.1f}%，比不调仓多留{rebal_bonus:.1f}%，全期最大回撤依然锁在{bal_mdd2y:.1f}%。",
            ],
        },
        {
            "id": "scene_07",
            "title": "三步总结与互动收尾",
            "lines": [
                "美股配置同样不是买得多就分散，而是短债压舱避开长债坑、避开标普与纳指高度重叠，再靠红利和定期再平衡平滑起伏。",
                "如果给你一万美元做2027年美股配置，你会放几成在短期美债里？评论区聊聊吧。",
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


def trim_silence(arr: np.ndarray, thresh: int = 320, pad_sec: float = 0.055) -> np.ndarray:
    """Trim dead leading/trailing silence added by edge-tts while keeping tiny natural padding."""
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

    for sc in scenes:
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

        chunks.append(silence(TAIL_OUT))
        cur_t += TAIL_OUT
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
    full_voice = np.tanh(full_voice * gain * 1.05) / np.tanh(1.05)
    total_dur = len(full_voice) / SAMPLE_RATE
    return full_voice, timeline_scenes, total_dur


def compose_warm_bgm(duration_sec: float, n_samples: int) -> np.ndarray:
    """Warm copyright-free F-major lo-fi electric-piano & marimba bed with exact sample count."""
    t = np.arange(n_samples, dtype=np.float64) / SAMPLE_RATE
    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    # Fmaj7 -> Dm7 -> Bbmaj7 -> C6
    chords = [
        [174.61, 220.00, 261.63, 329.63, 392.00],  # Fmaj9
        [146.83, 220.00, 261.63, 329.63, 349.23],  # Dm9
        [116.54, 174.61, 220.00, 293.66, 349.23],  # Bbmaj7
        [130.81, 196.00, 220.00, 261.63, 329.63],  # C6
    ]
    melody_notes = [
        [440.00, 523.25, 493.88, 392.00],
        [440.00, 392.00, 349.23, 392.00],
        [349.23, 392.00, 440.00, 523.25],
        [440.00, 392.00, 329.63, 349.23],
    ]

    bar_dur = 3.2
    num_bars = int(np.ceil(duration_sec / bar_dur))
    for bar in range(num_bars):
        ci = bar % len(chords)
        b_start = int(bar * bar_dur * SAMPLE_RATE)
        b_len = min(int(bar_dur * SAMPLE_RATE), n_samples - b_start)
        if b_len <= 0:
            break
        lt = np.arange(b_len, dtype=np.float64) / SAMPLE_RATE
        env_pad = np.minimum(lt / 0.28, 1.0) * np.exp(-lt * 0.55)
        pad_l = np.zeros(b_len, dtype=np.float64)
        pad_r = np.zeros(b_len, dtype=np.float64)
        for ni, freq in enumerate(chords[ci]):
            pan = 0.35 + 0.30 * (ni / max(len(chords[ci]) - 1, 1))
            tone = (
                np.sin(2 * np.pi * freq * lt) * 0.85
                + np.sin(2 * np.pi * freq * 2.0 * lt) * 0.12 * np.exp(-lt * 1.4)
                + np.sin(2 * np.pi * freq * 0.999 * lt) * 0.10
            )
            amp = 0.16 if ni == 0 else 0.10
            pad_l += tone * amp * (1.0 - pan * 0.5)
            pad_r += tone * amp * (0.5 + pan * 0.5)
        left[b_start : b_start + b_len] += pad_l * env_pad
        right[b_start : b_start + b_len] += pad_r * env_pad

        beat_step = bar_dur / 4.0
        for bi, mfreq in enumerate(melody_notes[ci]):
            m_start = b_start + int(bi * beat_step * SAMPLE_RATE)
            m_len = min(int(1.6 * SAMPLE_RATE), n_samples - m_start)
            if m_len <= 0:
                continue
            mt = np.arange(m_len, dtype=np.float64) / SAMPLE_RATE
            env_m = np.minimum(mt / 0.018, 1.0) * np.exp(-mt * 3.1)
            pluck = (
                np.sin(2 * np.pi * mfreq * mt)
                + 0.18 * np.sin(2 * np.pi * mfreq * 2.0 * mt) * np.exp(-mt * 5.0)
            ) * 0.075 * env_m
            if bi % 2 == 0:
                left[m_start : m_start + m_len] += pluck * 0.85
                right[m_start : m_start + m_len] += pluck * 0.55
            else:
                left[m_start : m_start + m_len] += pluck * 0.55
                right[m_start : m_start + m_len] += pluck * 0.85

    fade_in = np.minimum(t / 1.4, 1.0)
    fade_out = np.minimum(np.maximum((duration_sec - t) / 2.2, 0.0), 1.0)
    env = fade_in * fade_out
    left *= env
    right *= env
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    return np.stack([left * (0.65 / peak), right * (0.65 / peak)], axis=1)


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
    metrics = json.loads((DATA_DIR / "summary_metrics.json").read_text(encoding="utf-8"))
    scenes = build_scenes_script(metrics)

    print(f"Synthesizing V02 narration with {VOICE} (rate={RATE}, silence-trimmed)...")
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

    print("Composing original F-major warm lo-fi BGM (exact sample match)...")
    bgm_f64 = compose_warm_bgm(total_dur, n_samples)

    voice_wav = AUDIO_DIR / "voice_full.wav"
    bgm_wav = AUDIO_DIR / "bgm.wav"
    mix_wav = AUDIO_DIR / "mix_voice_bgm.wav"
    save_wav(voice_f64, voice_wav)
    save_wav(bgm_f64 * 0.45, bgm_wav)

    mixed = np.clip(voice_f64 + bgm_f64 * 0.14, -0.96, 0.96)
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
