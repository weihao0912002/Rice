# Changelog

## 0.2.0 - 2026-05-31

- Improved denoising with a two-pass flow that builds a noise profile from non-speech segments.
- Added optional SpeechBrain SepFormer source separation for overlapping speech.
- Added `requirements-separation.txt`.
- Documented the difference between diarization outputs and source-separated outputs.

## 0.1.0 - 2026-05-30

- Added denoising and speech-only extraction with Silero VAD.
- Added optional two-speaker diarization with pyannote.audio.
- Added split dependency files for basic extraction and diarization.
- Added PowerShell setup and run scripts.
- Added Git version control hygiene with ignored venvs, audio artifacts, caches, and secrets.

## Current Quality Notes

- Background noise is still audible after denoising.
- Speaker diarization can separate the two speakers into different tracks when they speak at different times.
- Overlapping speech is not handled well because diarization separates by time ranges; it does not perform true source separation.
