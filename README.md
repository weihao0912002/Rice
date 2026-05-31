# Voice extraction and two-speaker split

This project processes a noisy audio file, extracts the main speech, and can optionally split two speakers into separate WAV files.

Current version: `0.2.0`

## Current status

- Basic denoising and main speech extraction work.
- Two-speaker diarization works on `voice_only_output.wav`.
- Background noise is reduced with a two-pass profile-based denoising flow, but may still be audible.
- Overlapping speech can optionally be processed with source separation, but quality depends heavily on the recording.

The default speaker split is diarization. It identifies who is speaking at each time range and writes each speaker's ranges to a separate WAV. For overlapping speech, the script can also try SpeechBrain SepFormer source separation and write separate source streams.

## Directory layout

This project intentionally uses `.voice` as both:

- the Python virtual environment
- the audio working folder

So the runnable Python is:

```text
D:\Grandsys\.voice\Scripts\python.exe
```

Input and output audio files also live directly under:

```text
D:\Grandsys\.voice
```

Do not delete `.voice` unless you have backed up the audio files inside it.

## Version control

This project uses Git for version control.

Ignored by default:

- `.voice/`: local virtual environment, input audio, and generated audio
- `.codex-venv/` and `.codex-python/`: Codex-only local runtime
- audio files such as `.mp3`, `.wav`, `.m4a`, `.flac`
- token and environment files such as `.env` and `*.token`
- Python caches and editor folders

Useful commands:

```powershell
git status
git add VoiceTest.py README.md requirements*.txt Setup-VoiceEnv.ps1 Run-VoiceTest.ps1 .gitignore VERSION CHANGELOG.md
git commit -m "Add voice extraction pipeline"
```

## Outputs

Running `VoiceTest.py` writes:

- `.voice\voice_only_output.wav`: denoised speech-only audio from Silero VAD
- `.voice\speaker_1.wav`: first detected speaker, if speaker diarization is available
- `.voice\speaker_2.wav`: second detected speaker, if speaker diarization is available
- `.voice\source_speaker_1.wav`: first source-separated stream, if SpeechBrain is available
- `.voice\source_speaker_2.wav`: second source-separated stream, if SpeechBrain is available
- `.voice\_cleaned_for_diarization.wav`: temporary cleaned WAV used by pyannote

The script automatically picks the latest input audio file in `.voice` with one of these extensions:

- `.mp3`
- `.wav`
- `.m4a`
- `.flac`

Generated output files are ignored when picking the input.

## Setup or repair `.voice`

Use the included setup script:

```powershell
cd D:\Grandsys
.\Setup-VoiceEnv.ps1
```

The script:

- finds Python 3.11 from the Microsoft Store AppX install location if available
- creates `.voice` if it does not exist
- repairs `.voice` with `python -m venv --upgrade .voice` if it already exists
- upgrades pip
- installs `requirements-basic.txt`
- checks `VoiceTest.py` syntax

It does not delete `.voice`, so existing audio files are preserved.

If PowerShell blocks scripts, run this once:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Manual setup

If you prefer manual commands:

```powershell
cd D:\Grandsys
python -m venv --upgrade .voice
.\.voice\Scripts\python.exe -m pip install --upgrade pip
.\.voice\Scripts\python.exe -m pip install -r requirements-basic.txt
.\.voice\Scripts\python.exe -m py_compile VoiceTest.py
```

Install the two-speaker split dependency only when needed:

```powershell
.\.voice\Scripts\python.exe -m pip install -r requirements-diarization.txt
```

Install overlap-aware source separation only when needed:

```powershell
.\.voice\Scripts\python.exe -m pip install -r requirements-separation.txt
```

## Hugging Face token for speaker split

Two-speaker splitting uses `pyannote/speaker-diarization-3.1`.

With `pyannote.audio` 4.x, model loading can also require access to:

- `pyannote/speaker-diarization-community-1`

You need:

1. A Hugging Face account.
2. Access accepted for `pyannote/speaker-diarization-3.1`.
3. Access accepted for `pyannote/speaker-diarization-community-1`.
4. A token stored in `HF_TOKEN`.

Set the token in PowerShell:

```powershell
$env:HF_TOKEN="your_hugging_face_token"
```

For a persistent user environment variable:

```powershell
[Environment]::SetEnvironmentVariable("HF_TOKEN", "your_hugging_face_token", "User")
```

Open a new terminal after setting it persistently.

## Run

Put the input audio file in:

```text
D:\Grandsys\.voice
```

Then run:

```powershell
cd D:\Grandsys
.\Run-VoiceTest.ps1
```

This is equivalent to:

```powershell
.\.voice\Scripts\python.exe VoiceTest.py
```

If `pyannote.audio` or `HF_TOKEN` is missing, the script still creates `voice_only_output.wav` and skips the two-speaker split.

## Tuning

Open `VoiceTest.py` and adjust these values near the top:

```python
VAD_THRESHOLD = 0.42
FIRST_PASS_NOISE_REDUCTION_STRENGTH = 0.72
PROFILE_NOISE_REDUCTION_STRENGTH = 0.92
FINAL_NOISE_REDUCTION_STRENGTH = 0.82
MIN_SPEECH_DURATION_MS = 200
MIN_SILENCE_DURATION_MS = 350
SPEECH_PAD_MS = 100
```

Useful changes:

- More speech kept: lower `VAD_THRESHOLD`, for example `0.35`.
- Less background noise: raise `PROFILE_NOISE_REDUCTION_STRENGTH`, for example `0.95`.
- Less metallic speech: lower `PROFILE_NOISE_REDUCTION_STRENGTH` or `FINAL_NOISE_REDUCTION_STRENGTH`.
- Fewer tiny fragments: raise `MIN_SPEECH_DURATION_MS`.
- Less silence between clips: lower `MIN_SILENCE_DURATION_MS`.

## Important limitation

The `speaker_*.wav` files are diarization outputs: they separate speakers by time ranges.

The `source_speaker_*.wav` files are source separation outputs: they attempt to separate overlapping voices. This can help with simultaneous speech, but the model is not guaranteed to perform well on every real-world noisy recording.
