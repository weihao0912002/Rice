# 人聲提取與雙人聲分離

目前版本：`0.2.0`

這個專案用來處理有背景雜音的音訊，先提取主要人聲，再可選擇把兩位說話者分別輸出成 WAV 檔。

## 目前狀態

- 基本降噪與主要人聲提取已可運作。
- 已可對 `voice_only_output.wav` 做兩人聲 diarization。
- 已加入兩段式降噪：先用 VAD 找非語音片段當噪音樣本，再做 profile-based 降噪。
- 已加入可選的 source separation，用來嘗試處理兩人同時說話。
- 提取後的人聲仍可能聽到背景雜音，實際效果取決於錄音品質。
- 兩人同時說話或聲音重疊時，source separation 可能改善，但不保證完全乾淨。

預設的兩人分離是 speaker diarization，也就是判斷每個時間段是誰在說話，再把不同說話者的片段輸出到不同 WAV。若要處理重疊說話，腳本會在 SpeechBrain 可用時額外嘗試 source separation。

## 目錄結構

本專案刻意使用 `.voice` 同時作為：

- Python 虛擬環境
- 音訊工作資料夾

可執行的 Python 位置是：

```text
D:\Grandsys\.voice\Scripts\python.exe
```

輸入音檔與輸出音檔也都放在：

```text
D:\Grandsys\.voice
```

不要刪除 `.voice`，除非已經備份裡面的音檔。

## 版本管控

本專案使用 Git 做版本管控。

預設忽略：

- `.voice/`：本地虛擬環境、輸入音檔、輸出音檔
- `.codex-venv/` 和 `.codex-python/`：Codex 專用本地執行環境
- `.mp3`、`.wav`、`.m4a`、`.flac` 等音檔
- `.env`、`*.token` 等 token 或環境設定檔
- Python cache 與編輯器資料夾

常用指令：

```powershell
git status
git add VoiceTest.py README.md README-zh.md requirements*.txt Setup-VoiceEnv.ps1 Run-VoiceTest.ps1 .gitignore VERSION CHANGELOG.md
git commit -m "Update voice extraction pipeline"
```

## 輸出檔案

執行 `VoiceTest.py` 後會在 `.voice` 裡輸出：

- `.voice\voice_only_output.wav`：經降噪與 Silero VAD 提取後的人聲
- `.voice\speaker_1.wav`：第一位偵測到的說話者
- `.voice\speaker_2.wav`：第二位偵測到的說話者
- `.voice\source_speaker_1.wav`：第一個 source-separated 聲音流
- `.voice\source_speaker_2.wav`：第二個 source-separated 聲音流
- `.voice\_cleaned_for_diarization.wav`：給 pyannote 使用的暫存清理音訊

腳本會自動選取 `.voice` 中最新的輸入音檔，支援：

- `.mp3`
- `.wav`
- `.m4a`
- `.flac`

產生出的輸出檔會被排除，不會被當成下一次輸入。

## 建立或修復 `.voice`

使用內附的 PowerShell 腳本：

```powershell
cd D:\Grandsys
.\Setup-VoiceEnv.ps1
```

這個腳本會：

- 尋找可用的 Python 3.11
- 如果 `.voice` 不存在就建立它
- 如果 `.voice` 已存在，就用 `python -m venv --upgrade .voice` 修復
- 升級 pip
- 安裝 `requirements-basic.txt`
- 檢查 `VoiceTest.py` 語法

它不會刪除 `.voice`，所以現有音檔會保留。

如果 PowerShell 擋住腳本執行，先執行一次：

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## 手動安裝

如果想手動執行：

```powershell
cd D:\Grandsys
python -m venv --upgrade .voice
.\.voice\Scripts\python.exe -m pip install --upgrade pip
.\.voice\Scripts\python.exe -m pip install -r requirements-basic.txt
.\.voice\Scripts\python.exe -m py_compile VoiceTest.py
```

只有需要兩人聲分離時，再安裝：

```powershell
.\.voice\Scripts\python.exe -m pip install -r requirements-diarization.txt
```

只有需要處理重疊說話時，再安裝 source separation 依賴：

```powershell
.\.voice\Scripts\python.exe -m pip install -r requirements-separation.txt
```

## Hugging Face token

兩人聲分離使用 `pyannote/speaker-diarization-3.1`。

使用 `pyannote.audio` 4.x 時，模型載入也可能需要：

- `pyannote/speaker-diarization-community-1`

你需要：

1. Hugging Face 帳號。
2. 已接受 `pyannote/speaker-diarization-3.1` 的存取條款。
3. 已接受 `pyannote/speaker-diarization-community-1` 的存取條款。
4. 將 token 放在 `HF_TOKEN` 環境變數。

在 PowerShell 暫時設定 token：

```powershell
$env:HF_TOKEN="your_hugging_face_token"
```

永久設定使用者環境變數：

```powershell
[Environment]::SetEnvironmentVariable("HF_TOKEN", "your_hugging_face_token", "User")
```

永久設定後請重新開啟終端機。

## 執行

把輸入音檔放到：

```text
D:\Grandsys\.voice
```

接著執行：

```powershell
cd D:\Grandsys
.\Run-VoiceTest.ps1
```

等同於：

```powershell
.\.voice\Scripts\python.exe VoiceTest.py
```

如果沒有安裝 `pyannote.audio` 或沒有設定 `HF_TOKEN`，腳本仍會產生 `voice_only_output.wav`，但會跳過兩人聲分離。

## 可調參數

在 `VoiceTest.py` 開頭附近可以調整：

```python
VAD_THRESHOLD = 0.42
FIRST_PASS_NOISE_REDUCTION_STRENGTH = 0.72
PROFILE_NOISE_REDUCTION_STRENGTH = 0.92
FINAL_NOISE_REDUCTION_STRENGTH = 0.82
MIN_SPEECH_DURATION_MS = 200
MIN_SILENCE_DURATION_MS = 350
SPEECH_PAD_MS = 100
```

常見調整：

- 想保留更多較小聲的人聲：降低 `VAD_THRESHOLD`，例如 `0.35`。
- 想壓更多背景音：提高 `PROFILE_NOISE_REDUCTION_STRENGTH`，例如 `0.95`。
- 如果人聲變得太金屬或不自然：降低 `PROFILE_NOISE_REDUCTION_STRENGTH` 或 `FINAL_NOISE_REDUCTION_STRENGTH`。
- 想減少太短的片段：提高 `MIN_SPEECH_DURATION_MS`。
- 想減少片段間空白：降低 `MIN_SILENCE_DURATION_MS`。

## 重要限制

`speaker_*.wav` 是 diarization 輸出：依照時間範圍分辨說話者。

`source_speaker_*.wav` 是 source separation 輸出：嘗試把重疊的人聲分成兩路。這對同時說話可能有幫助，但模型不一定適合每一種真實場域錄音。
