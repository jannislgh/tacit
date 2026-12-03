<p align="center">
  <img src="app/web/icon.png" width="128" height="128" alt="Tacit logo">
</p>

<h1 align="center">Tacit</h1>

<p align="center">
  <b>Type without saying a word.</b><br>
  Silent dictation for macOS: Tacit reads your lips through the camera and types what you mouth into any app. Fully local.
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/welcome-dark.png">
    <img src="docs/screenshots/welcome-light.png" width="820" alt="Tacit welcome screen">
  </picture>
</p>

---

## What it does

Tacit works like a voice dictation app, except you don't use your voice. You **hold a key, silently mouth a sentence, and let go**. The text appears at your cursor in whatever app you're using, whether that's Mail, Slack, Notes or a browser.

It's useful wherever speaking out loud isn't an option: open-plan offices, libraries, late at night, on a train, or for people who can't use their voice.

- **Works in any app.** Text goes straight into the focused text field. Without accessibility access, it goes to the clipboard.
- **Runs entirely on your Mac.** No cloud, no account, and no image or text ever leaves the machine.
- **Learns your lips.** Silently read 12 sentences and Tacit fine-tunes a personal model to the way you speak.
- **Local AI correction.** A tiny language model fixes typical lip-reading mix-ups ("send be" → "send me").
- **Native macOS feel.** A menu bar app with onboarding, live camera feedback, and English and German UI.

> **Note:** The lip-reading model currently understands **English only**. The interface is available in English and German.

## Screenshots

<table>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/overview-dark.png">
        <img src="docs/screenshots/overview-light.png" alt="Overview with status and dictation history">
      </picture>
      <p align="center"><sub><b>Overview</b>: status and dictation history</sub></p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/personal-model-dark.png">
        <img src="docs/screenshots/personal-model-light.png" alt="Personal model training">
      </picture>
      <p align="center"><sub><b>Personal Model</b>: read sentences silently, then train</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/ai-correction-dark.png">
        <img src="docs/screenshots/ai-correction-light.png" alt="AI correction settings">
      </picture>
      <p align="center"><sub><b>AI Correction</b>: local LLM with your own vocabulary</sub></p>
    </td>
    <td width="50%">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/settings-dark.png">
        <img src="docs/screenshots/settings-light.png" alt="Settings">
      </picture>
      <p align="center"><sub><b>Settings</b>: shortcut, accuracy, permissions</sub></p>
    </td>
  </tr>
</table>

<sub>The screenshots use sample data.</sub>

## How to use it

| Action | What happens |
|---|---|
| **Hold right ⌥ Option** | Records while you hold the key. Release it to insert the text. |
| **Tap right ⌥ Option** | Hands-free mode. Tap again to insert. |
| **esc** | Cancels the recording. |

You can switch the shortcut to the right ⌘ Command key or **fn** in Settings. Normal shortcuts that use ⌥ (such as ⌥+L for @) keep working: the recording is cancelled quietly.

**Tips for good results:** keep your face well lit and facing the camera, articulate a little more than usual, speak slightly slower, and say whole sentences of 2 to 10 seconds. Single words are harder to read.

## How it works

```
Camera ─► face & mouth detection ─► lip-reading model ─► AI correction ─► text at your cursor
           (MediaPipe)               (Auto-AVSR, LRS3)    (LFM 2.5, MLX)
```

1. **Mouth tracking.** While the shortcut is held, the camera is on and [MediaPipe](https://github.com/google-ai-edge/mediapipe) finds your face. Tacit crops a 96×96 grayscale region around your mouth. The camera is off at all other times.
2. **Lip reading.** The mouth crops go into the **Auto-AVSR visual speech recognition model** trained on the [LRS3](https://mmai.io/datasets/lip_reading/) dataset (about 19% word error rate on the benchmark, roughly 250M parameters). A beam search with a subword language model turns them into text. You can trade speed for accuracy in Settings (beam size 8 / 16 / 40).
3. **Personal model (optional).** You record 12 phonetically varied sentences, and Tacit fine-tunes the visual front end of the model (about 11.6M of 250M parameters) on your recordings. Training takes about two minutes on the Mac. The model is measured on held-out sentences before and after, and the personal version is only used if it actually performs better.
4. **AI correction (optional).** [LFM 2.5 by Liquid AI](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-MLX-4bit) (1.2B parameters, 4-bit, about 660 MB, running on [MLX](https://github.com/ml-explore/mlx)) cleans up the output in two strictly limited steps so it can't invent content:
   - **Lip look-alikes.** Some sounds look identical on the lips (p/b/m, f/v, t/d/n, k/g, s/z). Tacit generates the candidate sentences, and the LLM only *scores* which one is most likely, e.g. "by bother" → "my mother". It also takes your personal mix-ups from training, your own vocabulary (names, terms) and, if you allow it, the name of the active app into account.
   - **Punctuation and capitalization.** If the model changes a word at this step, the change is discarded.
5. **Insertion.** The text is pasted at the cursor through the macOS accessibility API.

### Models used

The model weights are **not included in this repository or the app**. `start.sh`, or the release app on its first launch, downloads them:

| Model | Purpose | Size | Source |
|---|---|---|---|
| Auto-AVSR `LRS3_V_WER19.1` | Visual speech recognition | ~1 GB | [Hugging Face](https://huggingface.co/Amanvir/LRS3_V_WER19.1) |
| `lm_en_subword` | Language model for beam search | small | [Hugging Face](https://huggingface.co/Amanvir/lm_en_subword) |
| LFM 2.5 1.2B Instruct (MLX 4-bit) | AI correction (optional) | ~660 MB | [Hugging Face](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-MLX-4bit) |

The AI correction model is only downloaded when you turn on AI correction in the app.

## Download

The easiest way to get Tacit is the prebuilt app:

1. Download **`Tacit-macOS-arm64.zip`** from the [latest release](https://github.com/jannislgh/tacit/releases/latest) and unzip it.
2. Move **Tacit.app** to your Applications folder.
3. Open it. Tacit isn't notarized by Apple, so macOS blocks it the first time. Go to **System Settings → Privacy & Security**, scroll down and click **Open Anyway**. Alternatively, run:
   ```bash
   xattr -dr com.apple.quarantine /Applications/Tacit.app
   ```
4. On first launch, Tacit downloads the lip-reading model (~1 GB) to `~/Library/Application Support/Tacit/`. After that it works offline.

The app bundles its own Python runtime and all dependencies, so you don't need to install anything else. It needs a Mac with Apple Silicon running macOS 13 or newer.

## Build from source

### Requirements

- A Mac with **Apple Silicon** (M1 or newer). The AI correction uses MLX.
- **macOS 13** or newer
- A built-in or external camera
- **Xcode Command Line Tools** to build the native app launcher: `xcode-select --install`
- About **3 GB** of free disk space

### Install & run

```bash
git clone https://github.com/jannislgh/tacit.git
cd tacit
./start.sh
```

On first launch, `start.sh` does the following:

1. Installs [`uv`](https://github.com/astral-sh/uv), the Python package manager, with Homebrew if available and the official installer otherwise.
2. Downloads the lip-reading models from Hugging Face into `benchmarks/` (~1 GB).
3. Creates a Python 3.12 virtual environment in `.venv/` and installs `requirements.txt`.
4. Builds **`Tacit.app`** in the project folder: a small native launcher written in C ([`app/launcher/`](app/launcher)) that embeds Python. With the launcher, permissions show up as "Tacit" instead of "Terminal", and the window gets the current macOS look.
5. Launches the app. A short onboarding walks you through permissions, a camera check, speaking tips and a first practice sentence.

The first run takes a few minutes. After that, Tacit lives in the **menu bar**, and you can open it again by double-clicking `Tacit.app`.

### Building the release app

To build a self-contained `Tacit.app`, like the one in the releases, run:

```bash
app/launcher/build_release.sh
```

This copies a standalone Python runtime (via `uv`) and all packages into the bundle, compiles the native launcher, signs the app ad hoc and writes `dist/Tacit-macOS-arm64.zip`. The model weights are not bundled. The app downloads them on first launch ([`app/models.py`](app/models.py)).

### Permissions

macOS asks for these the first time:

| Permission | Why |
|---|---|
| **Camera** | To see your lips. The camera is only on while you record (or while you turn on a preview). |
| **Accessibility** | To insert the text at your cursor. Without it, the text goes to the clipboard. |
| **Input Monitoring** | For the global shortcut. You may need to restart the app after granting it. |

### Other ways to run it

```bash
./start.sh --hier                            # run in the terminal with full log output
./start.sh --terminal                        # the original Chaplin-style terminal version
TACIT_DEBUG=1 .venv/bin/python -m app        # log window content and JS errors to the terminal
```

When Tacit is launched via `Tacit.app`, logs go to `~/Library/Logs/Tacit.log`.

## Your data

Settings, dictation history, training recordings (mouth crops only, 96×96 grayscale) and the personal model are stored locally in:

```
~/Library/Application Support/Tacit/
```

You can delete the recordings and the personal model at any time under **Personal Model → Reset**.

## Project structure

```
app/                  The Tacit app
├── main.py           Window, menu bar, JS ↔ Python bridge (pywebview)
├── controller.py     Recording flow, calibration, training
├── camera.py         Camera capture, face/mouth detection, live quality feedback
├── vsr.py            Lip-reading model wrapper and personal fine-tuning
├── llm.py            Local AI correction (LFM 2.5 via MLX)
├── macos.py          Global shortcut, text insertion, permissions (PyObjC)
├── server.py         Local web server for the UI and camera preview (127.0.0.1 only)
├── settings.py       Settings and history storage
├── i18n.py           German / English strings
├── models.py         First-launch model download (release app)
├── launcher/         Native C launcher and build scripts (dev app and release app)
└── web/              The UI (HTML, CSS, JS, translations, icon)
pipelines/, espnet/   Auto-AVSR model code (from Chaplin)
configs/              Model configuration
chaplin.py, main.py   Original terminal version
start.sh              One-command setup & launch
```

## Limitations

- English only, because the LRS3 model was trained on English TED videos.
- Lip reading is hard even for humans, so expect some errors, especially with single words or poor lighting. The personal model and AI correction help a lot.
- macOS only.

## Credits

Tacit is built on **[Chaplin](https://github.com/amanvirparhar/chaplin)** by Amanvir Parhar (MIT License). Chaplin provides the original real-time lip-reading pipeline that Tacit extends with a native macOS app, personalization and local AI correction.

The lip-reading model comes from [Auto-AVSR](https://github.com/mpc001/auto_avsr) by Pingchuan Ma et al., trained on the [LRS3](https://mmai.io/datasets/lip_reading/) dataset, via [Visual Speech Recognition for Multiple Languages](https://github.com/mpc001/Visual_Speech_Recognition_for_Multiple_Languages). The beam search code is from [ESPnet](https://github.com/espnet/espnet). The AI correction uses [LFM 2.5](https://www.liquid.ai/) by Liquid AI.

## License

[MIT](LICENSE)
