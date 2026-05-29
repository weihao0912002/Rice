from __future__ import annotations

import os
import warnings
from pathlib import Path

import librosa
import noisereduce as nr
import numpy as np
import soundfile as sf
import torch
from scipy.signal import butter, sosfiltfilt
from silero_vad import get_speech_timestamps, load_silero_vad


BASE_DIR = Path(__file__).resolve().parent
VOICE_DIR = BASE_DIR / ".voice"

# Leave INPUT_FILE as None to automatically use the first mp3/wav/m4a/flac file
# found in .voice, ignoring generated output files.
INPUT_FILE: str | None = None

OUTPUT_VOICE_ONLY = VOICE_DIR / "voice_only_output.wav"
OUTPUT_SPEAKER_1 = VOICE_DIR / "speaker_1.wav"
OUTPUT_SPEAKER_2 = VOICE_DIR / "speaker_2.wav"
OUTPUT_CLEANED_FOR_DIARIZATION = VOICE_DIR / "_cleaned_for_diarization.wav"

SAMPLE_RATE = 16000
NUM_SPEAKERS = 2

# VAD tuning. Lower threshold keeps softer speech but may keep more noise.
VAD_THRESHOLD = 0.42
MIN_SPEECH_DURATION_MS = 200
MIN_SILENCE_DURATION_MS = 350
SPEECH_PAD_MS = 100

# Noise reduction tuning. Higher prop_decrease removes more noise, but can make
# speech sound metallic if pushed too far.
NOISE_REDUCTION_STRENGTH = 0.88


def resolve_input_file() -> Path:
    if INPUT_FILE:
        return Path(INPUT_FILE)

    candidates = []
    for pattern in ("*.mp3", "*.wav", "*.m4a", "*.flac"):
        candidates.extend(VOICE_DIR.glob(pattern))

    generated = {
        OUTPUT_VOICE_ONLY.name.lower(),
        OUTPUT_SPEAKER_1.name.lower(),
        OUTPUT_SPEAKER_2.name.lower(),
        OUTPUT_CLEANED_FOR_DIARIZATION.name.lower(),
    }
    candidates = [p for p in candidates if p.name.lower() not in generated]

    if not candidates:
        raise FileNotFoundError(f"No input audio file found in {VOICE_DIR}")

    return sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def load_audio(file_path: Path, sample_rate: int = SAMPLE_RATE) -> tuple[np.ndarray, int]:
    audio, sr = librosa.load(file_path, sr=sample_rate, mono=True)
    return audio.astype(np.float32), sr


def speech_band_filter(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    nyquist = sample_rate / 2
    low = 80 / nyquist
    high = min(7600 / nyquist, 0.99)
    sos = butter(6, [low, high], btype="bandpass", output="sos")
    return sosfiltfilt(sos, audio).astype(np.float32)


def reduce_noise(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    filtered = speech_band_filter(audio, sample_rate)
    try:
        cleaned_audio = nr.reduce_noise(
            y=filtered,
            sr=sample_rate,
            stationary=False,
            prop_decrease=NOISE_REDUCTION_STRENGTH,
            time_mask_smooth_ms=80,
            freq_mask_smooth_hz=500,
        )
    except TypeError:
        cleaned_audio = nr.reduce_noise(
            y=filtered,
            sr=sample_rate,
            stationary=False,
            prop_decrease=NOISE_REDUCTION_STRENGTH,
        )
    return cleaned_audio.astype(np.float32)


def detect_speech_segments(audio: np.ndarray, sample_rate: int) -> list[dict[str, int]]:
    model = load_silero_vad()
    audio_tensor = torch.from_numpy(audio).float()

    return get_speech_timestamps(
        audio_tensor,
        model,
        sampling_rate=sample_rate,
        threshold=VAD_THRESHOLD,
        min_speech_duration_ms=MIN_SPEECH_DURATION_MS,
        min_silence_duration_ms=MIN_SILENCE_DURATION_MS,
        speech_pad_ms=SPEECH_PAD_MS,
    )


def concatenate_segments(audio: np.ndarray, segments: list[dict[str, int]]) -> np.ndarray:
    parts = [audio[segment["start"] : segment["end"]] for segment in segments]
    if not parts:
        return np.array([], dtype=np.float32)
    return np.concatenate(parts).astype(np.float32)


def save_audio(file_path: Path, audio: np.ndarray, sample_rate: int) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(file_path, audio, sample_rate)


def save_speaker_tracks_with_pyannote(
    diarization_audio: np.ndarray,
    sample_rate: int,
) -> bool:
    token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN")
    if not token:
        print("HF_TOKEN is not set; skipped two-speaker extraction.")
        print("Set a Hugging Face token that has access to pyannote/speaker-diarization-3.1.")
        return False

    try:
        warnings.filterwarnings(
            "ignore",
            message="(?s).*torchcodec is not installed correctly.*",
            category=UserWarning,
        )
        from pyannote.audio import Pipeline
    except ImportError:
        print("pyannote.audio is not installed; skipped two-speaker extraction.")
        print("Install it with: pip install pyannote.audio")
        return False

    print("Loading speaker diarization model...")
    try:
        pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            token=token,
        )
    except TypeError:
        pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-3.1",
            use_auth_token=token,
        )
    except Exception as exc:
        message = str(exc)
        if "gated repo" in message.lower() or "403" in message:
            print("Could not access the pyannote gated model repository.")
            print("Accept access for pyannote/speaker-diarization-community-1, then rerun.")
            return False
        raise

    print("Detecting two speakers...")
    save_audio(OUTPUT_CLEANED_FOR_DIARIZATION, diarization_audio, sample_rate)
    waveform = torch.from_numpy(diarization_audio).float().unsqueeze(0)
    diarization = pipeline(
        {"waveform": waveform, "sample_rate": sample_rate},
        num_speakers=NUM_SPEAKERS,
    )

    speaker_diarization = getattr(diarization, "exclusive_speaker_diarization", None)
    if speaker_diarization is None:
        speaker_diarization = getattr(diarization, "speaker_diarization", diarization)

    speaker_segments: dict[str, list[dict[str, int]]] = {}
    for turn, _, speaker in speaker_diarization.itertracks(yield_label=True):
        start = max(0, int(turn.start * sample_rate))
        end = min(len(diarization_audio), int(turn.end * sample_rate))
        if end <= start:
            continue
        speaker_segments.setdefault(speaker, []).append({"start": start, "end": end})

    ranked_speakers = sorted(
        speaker_segments,
        key=lambda speaker: sum(
            segment["end"] - segment["start"] for segment in speaker_segments[speaker]
        ),
        reverse=True,
    )[:NUM_SPEAKERS]

    if len(ranked_speakers) < NUM_SPEAKERS:
        print(f"Only detected {len(ranked_speakers)} speaker(s); speaker files were not written.")
        return False

    for output_path, speaker in zip((OUTPUT_SPEAKER_1, OUTPUT_SPEAKER_2), ranked_speakers):
        speaker_audio = concatenate_segments(diarization_audio, speaker_segments[speaker])
        save_audio(output_path, speaker_audio, sample_rate)
        duration = len(speaker_audio) / sample_rate
        print(f"Saved {speaker} to {output_path} ({duration:.1f}s)")

    return True


def main() -> None:
    input_file = resolve_input_file()

    print(f"Input: {input_file}")
    print("Loading audio...")
    audio, sr = load_audio(input_file, SAMPLE_RATE)

    print("Reducing noise...")
    cleaned_audio = reduce_noise(audio, sr)

    print("Detecting speech...")
    speech_timestamps = detect_speech_segments(cleaned_audio, sr)
    print(f"Detected {len(speech_timestamps)} speech segment(s).")

    if not speech_timestamps:
        print("No speech was detected. Try lowering VAD_THRESHOLD, for example 0.35.")
        return

    print("Saving voice-only track...")
    voice_only_audio = concatenate_segments(cleaned_audio, speech_timestamps)
    save_audio(OUTPUT_VOICE_ONLY, voice_only_audio, sr)
    print(f"Saved: {OUTPUT_VOICE_ONLY}")

    save_speaker_tracks_with_pyannote(voice_only_audio, sr)


if __name__ == "__main__":
    main()
