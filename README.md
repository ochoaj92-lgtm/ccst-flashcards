# Cisco CCST Networking (100-150) Flashcards

Cross-platform desktop flashcard application for **Windows** and **Linux** (plus a zero-dependency local web fallback), containing **300 four-option multiple-choice flashcards** mapped across all six official Cisco CCST Networking (100-150) exam domains.

## Quick Start

### Windows
Requires **Python 3.10+** from [python.org](https://www.python.org/downloads/) (standard installer includes Tkinter — no `pip install` packages required).

- **Double-click:** `launch_windows.bat` or `ccst-flashcards.pyw`
- **Command Prompt / PowerShell:**
  ```powershell
  python -m ccst_flashcards.cli
  ```
- **Install globally via pip (optional):**
  ```powershell
  pip install .
  ccst-flashcards-gui
  ```
- **Build standalone `.exe` (optional):**
  ```powershell
  .\scripts\build_windows_exe.ps1
  ```

### Linux (GTK4 + Libadwaita)
- **Application Menu (KDE/GNOME):** Search for **Cisco CCST Networking Flashcards**
- **Terminal:**
  ```bash
  ccst-flashcards
  ```
  *(Or run directly from the repo with `./ccst-flashcards` or `python3 -m ccst_flashcards.cli`.)*

### Browser / Fallback Mode (Any OS)
If neither GTK4 nor Tkinter is available — or if you prefer studying in a browser — launch the local web UI:
```bash
python -m ccst_flashcards.cli --ui web
```

### CLI Utilities
```bash
python -m ccst_flashcards.cli --stats   # Show overall & per-domain study progress
python -m ccst_flashcards.cli --verify  # Validate the 300-card deck
```

## Features

- **300 Exam-Aligned Cards** across all 6 domains:
  1. `1.0 Standards and Concepts` (55 cards)
  2. `2.0 Addressing and Subnet Formats` (55 cards)
  3. `3.0 Endpoints and Media Types` (45 cards)
  4. `4.0 Infrastructure` (45 cards)
  5. `5.0 Diagnosing Problems` (55 cards)
  6. `6.0 Security` (45 cards)
- **Study Modes:** All Cards (300), Unanswered Only, Needs Review (Missed), Flagged Only, Quick Quiz (25 Cards), and Exam Simulation (50 Cards).
- **Persistent Progress:** SQLite database stored in `%LOCALAPPDATA%\ccst-flashcards\progress.db` on Windows and `~/.local/share/ccst-flashcards/progress.db` on Linux/macOS.
- **Keyboard Shortcuts:**
  - `1`–`4` or `A`–`D`: Answer option A/B/C/D
  - `Space` / `Enter`: Reveal answer (if unanswered) or advance to next card
  - `Left` / `Right` (or `P` / `N`): Previous / Next card
  - `F`: Flag / unflag card
  - `S`: Toggle deck shuffle
  - `Ctrl+F`: Search cards by keyword or ID
  - `Ctrl+D`: View domain breakdown & statistics
  - `Ctrl+Q`: Quit

## Run Tests

```bash
python -m unittest discover -s tests -v
```
