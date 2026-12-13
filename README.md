# 🎨 ASCII Album Cover Generator

Turns album artwork into **true-color ASCII art** in your terminal and generates a **centered desktop wallpaper** with vertical track metadata.

---

## ✨ What It Does

- **🔄 Weekly Top Played Rotation** — Pulls weekly listening history from **Libre.fm** (with recent-track and fallback support) and cycles through tracks over a 7-day window using `state.json`.
- **🖼️ Cover Art Lookup** — Downloads album artwork and automatically falls back to the **iTunes Search API** when needed.
- **🔍 Manual Song Search** — Lets you search any song or artist on demand with back-navigation in the CLI menu.
- **🎛️ Adaptive ASCII + Wallpaper Engine** — Tunes contrast, brightness, and character density (`CURATED_CHAR_LIST` vs. `DENSE_CHAR_LIST`) and renders a clean wallpaper image with vertical song and artist labels.

---

## 🚀 How to Run

1. **Install Pillow:**
   ```bash
   pip install Pillow
   ```

2. **Run the interactive CLI:**
   ```bash
   python cover_art_generator.py
   ```

3. **Useful CLI Flags:**

   | Flag | Description |
   | :--- | :--- |
   | `--no-set` | Generate the wallpaper image without changing your live desktop background. |
   | `--auto-wallpaper` | Run non-interactively for today's track (great for scheduled tasks). |

---

## 🗺️ Future Updates

- [ ] **Modular Architecture** — Split the ASCII grid engine, data fetchers, and wallpaper/CLI renderers into cleaner modules.
- [ ] **Cross-Platform Support** — Support additional OSes (such as **macOS** and **Linux**) alongside Windows wallpaper setting.
- [ ] **Customization Options** — Add configurable wallpaper resolution, font selection, and custom color/ramp presets.
- [ ] **Web & Shareable Exports** — Build a lightweight web UI or shareable card exporter on top of the core ASCII grid output.
