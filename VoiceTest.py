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
OUTPUT_SOURCE_SPEAKER_1 = VOICE_DIR / "source_speaker_1.wav"
OUTPUT_SOURCE_SPEAKER_2 = VOICE_DIR / "source_speaker_2.wav"
OUTPUT_CLEANED_FOR_DIARIZATION = VOICE_DIR / "_cleaned_for_diarization.wav"

SAMPLE_RATE = 16000
NUM_SPEAKERS = 2
ENABLE_SOURCE_SEPARATION = True

# VAD tuning. Lower threshold keeps softer speech but may keep more noise.
VAD_THRESHOLD = 0.42
MIN_SPEECH_DURATION_MS = 200
MIN_SILENCE_DURATION_MS = 350
SPEECH_PAD_MS = 100

# Noise reduction tuning. Higher prop_decrease removes more noise, but can make
# speech sound metallic if pushed too far.
FIRST_PASS_NOISE_REDUCTION_STRENGTH = 0.72
PROFILE_NOISE_REDUCTION_STRENGTH = 0.92
FINAL_NOISE_REDUCTION_STRENGTH = 0.82
MIN_NOISE_PROFILE_SECONDS = 0.8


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
        OUTPUT_SOURCE_SPEAKER_1.name.lower(),
        OUTPUT_SOURCE_SPEAKER_2.name.lower(),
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


def normalize_audio(audio: np.ndarray, peak: float = 0.98) -> np.ndarray:
    max_abs = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if max_abs <= peak or max_abs == 0.0:
        return audio.astype(np.float32)
    return (audio * (peak / max_abs)).astype(np.float32)


def reduce_noise_once(
    audio: np.ndarray,
    sample_rate: int,
    strength: float,
    noise_profile: np.ndarray | None = None,
    stationary: bool = False,
) -> np.ndarray:
    kwargs = {
        "y": audio,
        "sr": sample_rate,
        "stationary": stationary,
        "prop_decrease": strength,
    }
    if noise_profile is not None and len(noise_profile):
        kwargs["y_noise"] = noise_profile

    try:
        cleaned_audio = nr.reduce_noise(
            **kwargs,
            time_mask_smooth_ms=80,
            freq_mask_smooth_hz=500,
        )
    except TypeError:
        cleaned_audio = nr.reduce_noise(**kwargs)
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


def build_noise_profile(
    audio: np.ndarray,
    speech_timestamps: list[dict[str, int]],
    sample_rate: int,
) -> np.ndarray | None:
    if not speech_timestamps:
        return None

    noise_parts = []
    cursor = 0
    for segment in speech_timestamps:
        start = max(0, segment["start"])
        end = min(len(audio), segment["end"])
        if start > cursor:
            noise_parts.append(audio[cursor:start])
        cursor = max(cursor, end)

    if cursor < len(audio):
        noise_parts.append(audio[cursor:])

    noise_parts = [part for part in noise_parts if len(part) >= int(0.15 * sample_rate)]
    if not noise_parts:
        return None

    noise_profile = np.concatenate(noise_parts).astype(np.float32)
    if len(noise_profile) < int(MIN_NOISE_PROFILE_SECONDS * sample_rate):
        return None

    return noise_profile


def reduce_noise(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    filtered = speech_band_filter(audio, sample_rate)

    first_pass = reduce_noise_once(
        filtered,
        sample_rate,
        strength=FIRST_PASS_NOISE_REDUCTION_STRENGTH,
        stationary=False,
    )
    first_segments = detect_speech_segments(first_pass, sample_rate)
    noise_profile = build_noise_profile(filtered, first_segments, sample_rate)

    if noise_profile is None:
        print("No reliable noise-only profile found; using single-pass noise reduction.")
        return normalize_audio(first_pass)

    profiled = reduce_noise_once(
        filtered,
        sample_rate,
        strength=PROFILE_NOISE_REDUCTION_STRENGTH,
        noise_profile=noise_profile,
        stationary=True,
    )
    final = reduce_noise_once(
        profiled,
        sample_rate,
        strength=FINAL_NOISE_REDUCTION_STRENGTH,
        stationary=False,
    )
    return normalize_audio(final)


def concatenate_segments(audio: np.ndarray, segments: list[dict[str, int]]) -> np.ndarray:
    parts = [audio[segment["start"] : segment["end"]] for segment in segments]
    if not parts:
        return np.array([], dtype=np.float32)
    return np.concatenate(parts).astype(np.float32)


def save_audio(file_path: Path, audio: np.ndarray, sample_rate: int) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(file_path, audio, sample_rate)


def save_source_separated_speakers(audio: np.ndarray, sample_rate: int) -> bool:
    if not ENABLE_SOURCE_SEPARATION:
        return False

    try:
        from speechbrain.inference.separation import SepformerSeparation
        from speechbrain.utils.fetching import LocalStrategy
    except ImportError:
        print("speechbrain is not installed; skipped overlap-aware source separation.")
        print("Install it with: pip install -r requirements-separation.txt")
        return False

    print("Loading speech source separation model...")
    try:
        separator = SepformerSeparation.from_hparams(
            source="speechbrain/sepformer-wsj02mix",
            savedir=str(VOICE_DIR / "_speechbrain_sepformer"),
            local_strategy=LocalStrategy.COPY,
        )
    except Exception as exc:
        print("Could not load the SpeechBrain source separation model.")
        print(f"Source separation skipped: {exc}")
        return False

    print("Separating overlapping speech...")
    waveform = torch.from_numpy(audio).float().unsqueeze(0)
    with torch.inference_mode():
        separated = separator.separate_batch(waveform)

    separated = separated.detach().cpu().numpy()
    if separated.ndim == 3:
        separated = separated[0]

    if separated.shape[-1] < NUM_SPEAKERS and separated.shape[0] >= NUM_SPEAKERS:
        separated = separated.T

    if separated.shape[-1] < NUM_SPEAKERS:
        print("Source separation did not return two speaker streams.")
        return False

    speaker_a = normalize_audio(separated[:, 0].astype(np.float32))
    speaker_b = normalize_audio(separated[:, 1].astype(np.float32))

    save_audio(OUTPUT_SOURCE_SPEAKER_1, speaker_a, sample_rate)
    save_audio(OUTPUT_SOURCE_SPEAKER_2, speaker_b, sample_rate)
    print(f"Saved source-separated speaker 1 to {OUTPUT_SOURCE_SPEAKER_1}")
    print(f"Saved source-separated speaker 2 to {OUTPUT_SOURCE_SPEAKER_2}")
    return True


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

    save_source_separated_speakers(voice_only_audio, sr)
    save_speaker_tracks_with_pyannote(voice_only_audio, sr)


if __name__ == "__main__":
    main()
