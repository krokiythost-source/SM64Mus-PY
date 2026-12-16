# sm64mus_python

A standalone Python alternative to [SM64Mus](https://github.com/dylanpdx/SM64Mus) (+ `m64lab`) for converting **MIDI ↔ M64** (Super Mario 64 music sequences) and rendering `.m64` sequences directly to **MP3 / WAV** using the game's original sound banks and samples.

Zero external Python dependencies — built entirely with the Python 3 standard library.

---

## Features

* **MIDI → M64 (`--mid2m64`):** Converts standard `.mid` files into SM64 `.m64` sequences, automatically mapping General MIDI instruments to the selected level sound bank (`--style`).
* **M64 → MIDI (`--m64tomid`):** Parses binary `.m64` sequences back into multi-track `.mid` files with tempo, volume, pan, pitch bend, and instrument mappings.
* **M64 → MP3 / WAV (`--m64tomp3`):** Built-in software synthesizer that decodes `.aifc` (VADPCM) / `.aiff` samples and renders `.m64` sequences with envelopes, vibrato, portamento, and N64-style echo reverb.
* **Bank & Style Lookup (`bank.py`):** Quickly check which sound bank (`.json`) and `--style` ID correspond to any original SM64 sequence.

---

## Requirements

* **Python 3.6+** (no `pip install` or `requirements.txt` needed — only built-in modules are used).
* **FFmpeg** or **LAME** *(optional)*: required only if you want `.mp3` output when rendering audio. If neither is installed, the script automatically falls back to lossless `.wav`.

---

## Sound Assets Setup (Optional)

Due to copyright, original Nintendo audio assets are **not included** in this repository.

* **If you only need `MIDI ↔ M64` conversion:** You do **not** need to extract any samples or sequences. Everything works out of the box.
* **If you want to render `M64 → MP3 / WAV`:**
  1. Extract the audio assets from your legally dumped Super Mario 64 USA ROM (e.g., via [`n64decomp/sm64`](https://github.com/n64decomp/sm64)).
  2. Place the extracted sample folders (`.aifc` / `.aiff` files) into `sound/samples/`.
  3. *(Optional)* Place extracted `.m64` sequence files into `sound/sequences/us/`.

---

## Usage

### 1. MIDI → M64
```bash
# Interactive style prompt
python sm64mus.py song.mid output.m64

# Specify a style directly (e.g., 34 = Bob-Omb Battlefield)
python sm64mus.py song.mid output.m64 --style 34

# Manually override instruments for specific MIDI channels (1-16)
python sm64mus.py song.mid output.m64 --style 34 --inst 1=5 --inst 3=6
```

### 2. M64 → MIDI
```bash
python sm64mus.py sequence.m64 output.mid

# With a specific style for accurate GM instrument mapping
python sm64mus.py 03_level_grass.m64 grass.mid --style 34
```

### 3. M64 → MP3 / WAV *(requires `sound/samples/`)*
```bash
# Auto-detects style from standard SM64 filenames (e.g., 03_level_grass.m64)
python sm64mus.py sound/sequences/us/03_level_grass.m64 grass.mp3

# Custom .m64 file with explicit style and custom sound folder path
python sm64mus.py custom.m64 output.mp3 --m64tomp3 --style 34 --sound-dir path/to/sound

# Render as lossless WAV without reverb, looping twice
python sm64mus.py 03_level_grass.m64 grass.wav --loops 2 --no-reverb
```

### 4. Inspect Styles, Instruments & Banks
```bash
# List all available style IDs
python sm64mus.py --list-styles

# List instruments inside style 34
python sm64mus.py --list-instruments 34

# Look up the bank and style ID for an SM64 sequence using bank.py
python bank.py 17_cutscene_collect_key.m64
python bank.py puzzle
python bank.py 1B
```

---

## Credits & Disclaimer

* Inspired by [dylanpdx/SM64Mus](https://github.com/dylanpdx/SM64Mus) and `m64lab`.
* Sound bank definitions (`sound/sound_banks/`) originate from the [`n64decomp/sm64`](https://github.com/n64decomp/sm64) project.
* This is an unofficial fan-made tool and is not affiliated with or endorsed by Nintendo.