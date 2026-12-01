# 🧠 DAK Test Bot — Telegram quiz bot

A Telegram quiz bot built from your DAK test banks (7 subjects, **1303 questions**).

- 📚 Subject menu
- 🔢 Choose how many questions (10 / 25 / 50 / all)
- 🎲 Questions **and** answer options are reshuffled on every run — no repeating order or pattern
- ✅ / ❌ instant feedback showing the correct answer
- ⭐ live running score + progress (`Savol 3/10`)
- 🚪 **Tugatish** quits any time and shows the score
- 🔁 retry / back-to-menu at the end
- 👥 many users can play at the same time

---

## Subjects included

| Subject | Questions |
|---|---|
| 🧠 Sotsial psixologiya | 190 |
| 📘 Umumiy pedagogika (o‘zbekcha) | 198 |
| 📗 Umumiy pedagogika (qozoqcha) | 187 |
| 🎓 Pedagogik mahorat | 154 |
| 📚 Pedagogika nazariyasi va tarixi | 199 |
| 📝 TFOM | 200 |
| ⏳ Psixologiya tarixi | 175 |

---

## 1. Get a bot token (2 minutes)

1. Open Telegram and message **[@BotFather](https://t.me/BotFather)**.
2. Send `/newbot`, pick a name and a username ending in `bot`.
3. BotFather replies with a token like `8123456789:AAE...`. **Copy it.**

---

## 2. Run it locally (optional, to test on your computer)

You have VS Code, so:

```bash
# in the project folder, in the VS Code terminal
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt

# set your token for this terminal session, then run:
# Windows (PowerShell):
$env:BOT_TOKEN="PASTE_YOUR_TOKEN"
# macOS/Linux:
export BOT_TOKEN="PASTE_YOUR_TOKEN"

python bot.py
```

Open your bot in Telegram and send `/start`. Stop it with `Ctrl+C`.

> Only **one** copy of the bot may run at a time (local **or** Railway, not both),
> otherwise Telegram will throw a `Conflict: terminated by other getUpdates` error.

---

## 3. Push to GitHub

In VS Code's terminal, inside the project folder:

```bash
git init
git add .
git commit -m "DAK Telegram quiz bot"
git branch -M main
git remote add origin https://github.com/<your-username>/<your-repo>.git
git push -u origin main
```

`.gitignore` already keeps your `.env` / token out of the repo.

---

## 4. Deploy on Railway

1. Go to **[railway.app](https://railway.app)** → **New Project** → **Deploy from GitHub repo**.
2. Pick this repository. Railway auto-detects Python (Nixpacks) and installs `requirements.txt`.
3. Open the service → **Variables** tab → **New Variable**:
   - Name: `BOT_TOKEN`
   - Value: *your BotFather token*
4. Railway builds and starts `python bot.py` (from `railway.json` / `Procfile`).
   The bot uses **long polling**, so you do **not** need a public domain or webhook.
5. Open the **Deploy Logs** — you should see `Bot is live.` Message your bot `/start` 🎉

The bot restarts automatically on failure (configured in `railway.json`).

---

## 5. Updating or adding questions

All questions live in **`questions.json`**. To change the bank:

- Edit `questions.json` directly, **or**
- Drop new/updated source files into `source/` and regenerate:
  ```bash
  pip install openpyxl python-docx   # one-time
  python build_questions.py
  ```
  (Old `.doc` files are auto-converted if LibreOffice is installed; `.docx`/`.xlsx` work out of the box.)

Then `git commit` + `git push`. Railway redeploys automatically.

---

## Project layout

```
bot.py               # the bot
questions.json       # the question bank the bot reads at runtime
build_questions.py   # regenerates questions.json from the files in source/
source/              # original test files (docx / xlsx)
requirements.txt     # python-telegram-bot
Procfile             # worker: python bot.py   (Railway/Heroku)
railway.json         # Railway build + start + restart config
runtime.txt          # Python version pin
.env.example         # template for the BOT_TOKEN variable
.gitignore
```

---

## How the "correct answer" is decided

Each source used a different layout; the parser handles all of them:

- **Social psychology (.docx)** and **Umumiy pedagogika (.xlsx)** have an explicit
  *"To‘g‘ri javob"* column — that column is the correct answer.
- **Pedagogika nazariyasi (.xlsx)** marks correct vs *"Noto‘g‘ri javob"* columns.
- **Pedagogik mahorat** and **TFOM** store the correct answer as the **first option**
  (the standard for these DAK banks); the bot shuffles it at display time.
- **Psixologiya tarixi (.doc)** marks the correct option with a leading `#`.

Duplicate questions (the same question repeated with reshuffled options in the source)
are collapsed to a single entry, since the bot shuffles options anyway.
