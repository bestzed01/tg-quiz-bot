#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram Quiz Bot
=================
A clean, multi-user quiz bot that serves the DAK test banks.

Features
--------
* 📚 Subject menu (inline buttons)
* 🔢 Choose how many questions (10 / 25 / 50 / all)
* 🎲 Question order AND answer order are reshuffled every single run,
  so no two attempts share the same pattern
* ✅ / ❌ instant feedback that also reveals the correct answer
* ⭐ live running score + progress (Savol 3/10)
* 🚪 "Tugatish" quits any time and shows the score
* 🔁 one-tap retry / back to menu at the end
* 👥 fully per-user state — many people can play at once

Runtime
-------
Reads the bot token from the BOT_TOKEN environment variable
(TELEGRAM_BOT_TOKEN / TOKEN also accepted). Runs with long polling,
so no public URL or webhook is needed — ideal for a Railway worker.
"""

import json
import logging
import os
import random
import html

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

# --------------------------------------------------------------------------- #
# Setup
# --------------------------------------------------------------------------- #
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
# Telegram's own HTTP logs are noisy; quiet them down.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("quizbot")

HERE = os.path.dirname(os.path.abspath(__file__))
LETTERS = ["A", "B", "C", "D", "E", "F"]
COUNT_CHOICES = [10, 25, 50]          # + "Hammasi" (all)
OPTION_DISPLAY_LIMIT = 300            # trim absurdly long options for display


def load_questions():
    with open(os.path.join(HERE, "questions.json"), encoding="utf-8") as f:
        data = json.load(f)
    subjects = {s["id"]: s for s in data["subjects"] if s.get("questions")}
    log.info(
        "Loaded %d subjects, %d questions total",
        len(subjects),
        sum(len(s["questions"]) for s in subjects.values()),
    )
    return subjects


SUBJECTS = load_questions()


# --------------------------------------------------------------------------- #
# UI builders
# --------------------------------------------------------------------------- #
def main_menu_markup():
    rows = []
    for sid, s in SUBJECTS.items():
        rows.append(
            [InlineKeyboardButton(
                f'{s["emoji"]} {s["title"]}  ·  {len(s["questions"])}',
                callback_data=f"subj:{sid}",
            )]
        )
    return InlineKeyboardMarkup(rows)


def count_menu_markup(sid):
    s = SUBJECTS[sid]
    total = len(s["questions"])
    buttons = []
    row = []
    for n in COUNT_CHOICES:
        if n <= total:
            row.append(InlineKeyboardButton(f"{n} ta", callback_data=f"start:{sid}:{n}"))
    row.append(InlineKeyboardButton(f"Hammasi ({total})", callback_data=f"start:{sid}:all"))
    # chunk into rows of 2
    for i in range(0, len(row), 2):
        buttons.append(row[i:i + 2])
    buttons.append([InlineKeyboardButton("⬅️ Orqaga", callback_data="menu")])
    return InlineKeyboardMarkup(buttons)


def question_markup(n_options):
    letter_buttons = [
        InlineKeyboardButton(LETTERS[i], callback_data=f"ans:{i}")
        for i in range(n_options)
    ]
    rows = [letter_buttons[i:i + 2] for i in range(0, len(letter_buttons), 2)]
    rows.append([InlineKeyboardButton("🚪 Tugatish", callback_data="quit")])
    return InlineKeyboardMarkup(rows)


def after_answer_markup(is_last):
    label = "🏁 Natija" if is_last else "➡️ Keyingi savol"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(label, callback_data="next")],
            [InlineKeyboardButton("🚪 Tugatish", callback_data="quit")],
        ]
    )


def result_markup(sid):
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔁 Qayta boshlash", callback_data=f"subj:{sid}")],
            [InlineKeyboardButton("📚 Fanlar menyusi", callback_data="menu")],
        ]
    )


def esc(t):
    return html.escape(str(t))


def render_question(quiz):
    """Build the HTML text for the current (unanswered) question."""
    q = quiz["items"][quiz["idx"]]
    subject = SUBJECTS[quiz["sid"]]
    header = (
        f'{subject["emoji"]} <b>{esc(subject["title"])}</b>\n'
        f'Savol {quiz["idx"] + 1}/{len(quiz["items"])}'
        f'   ·   ⭐ Ball: {quiz["score"]}\n'
        f'{"─" * 18}\n'
    )
    body = f'<b>{esc(q["q"])}</b>\n\n'
    for i, opt in enumerate(q["opts"]):
        text = opt[:OPTION_DISPLAY_LIMIT]
        body += f'<b>{LETTERS[i]})</b> {esc(text)}\n'
    return header + body


def render_answered(quiz, chosen):
    """Question text after the user answered: mark ✅ correct & ❌ their pick."""
    q = quiz["items"][quiz["idx"]]
    subject = SUBJECTS[quiz["sid"]]
    correct = q["correct"]
    got_it = chosen == correct
    header = (
        f'{subject["emoji"]} <b>{esc(subject["title"])}</b>\n'
        f'Savol {quiz["idx"] + 1}/{len(quiz["items"])}'
        f'   ·   ⭐ Ball: {quiz["score"]}\n'
        f'{"─" * 18}\n'
    )
    body = f'<b>{esc(q["q"])}</b>\n\n'
    for i, opt in enumerate(q["opts"]):
        text = esc(opt[:OPTION_DISPLAY_LIMIT])
        if i == correct:
            body += f'✅ <b>{LETTERS[i]})</b> {text}\n'
        elif i == chosen:
            body += f'❌ <b>{LETTERS[i]})</b> <s>{text}</s>\n'
        else:
            body += f'<b>{LETTERS[i]})</b> {text}\n'
    verdict = "✅ <b>To‘g‘ri!</b>" if got_it else "❌ <b>Noto‘g‘ri.</b>"
    body += f'\n{verdict}'
    return header + body


def build_quiz(sid, count):
    """Pick & shuffle questions, and shuffle each question's options."""
    pool = SUBJECTS[sid]["questions"]
    n = len(pool) if count == "all" else min(int(count), len(pool))
    chosen = random.sample(pool, n)            # random subset, random order
    items = []
    for q in chosen:
        opts = [q["correct"]] + list(q["wrong"])
        random.shuffle(opts)                   # random answer order
        items.append({
            "q": q["q"],
            "opts": opts,
            "correct": opts.index(q["correct"]),
        })
    return {"sid": sid, "items": items, "idx": 0, "score": 0, "answered": False}


# --------------------------------------------------------------------------- #
# Handlers
# --------------------------------------------------------------------------- #
WELCOME = (
    "👋 <b>Assalomu alaykum!</b>\n\n"
    "Bu — DAK test boti. Fan tanlang, nechta savol yechishni belgilang "
    "va bilimingizni sinang.\n\n"
    "🎲 Har safar savollar va javoblar tasodifiy tartibda chiqadi.\n"
    "🚪 Istalgan paytda <b>Tugatish</b> tugmasi orqali to‘xtatib, "
    "ballingizni ko‘rishingiz mumkin.\n\n"
    "👇 <b>Fanni tanlang:</b>"
)


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("quiz", None)
    await update.effective_message.reply_text(
        WELCOME, parse_mode=ParseMode.HTML, reply_markup=main_menu_markup()
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        "ℹ️ <b>Yordam</b>\n\n"
        "/start — botni boshlash\n"
        "/menu — fanlar menyusi\n\n"
        "Fanni tanlang → savol sonini belgilang → javob tugmalarini bosing. "
        "Har bir savoldan keyin to‘g‘ri javob ko‘rsatiladi. "
        "Yakunda umumiy ballingiz chiqadi.",
        parse_mode=ParseMode.HTML,
    )


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("quiz", None)
    await update.effective_message.reply_text(
        "📚 <b>Fanni tanlang:</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_markup(),
    )


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    await query.answer()  # stop the loading spinner

    # ---- main menu ---------------------------------------------------------
    if data == "menu":
        context.user_data.pop("quiz", None)
        await query.edit_message_text(
            "📚 <b>Fanni tanlang:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_markup(),
        )
        return

    # ---- subject chosen -> ask for count -----------------------------------
    if data.startswith("subj:"):
        sid = data.split(":", 1)[1]
        if sid not in SUBJECTS:
            await query.edit_message_text("Fan topilmadi. /menu")
            return
        s = SUBJECTS[sid]
        await query.edit_message_text(
            f'{s["emoji"]} <b>{esc(s["title"])}</b>\n'
            f'Jami {len(s["questions"])} ta savol.\n\n'
            "🔢 Nechta savol yechamiz?",
            parse_mode=ParseMode.HTML,
            reply_markup=count_menu_markup(sid),
        )
        return

    # ---- start the quiz ----------------------------------------------------
    if data.startswith("start:"):
        _, sid, count = data.split(":", 2)
        if sid not in SUBJECTS:
            await query.edit_message_text("Fan topilmadi. /menu")
            return
        context.user_data["quiz"] = build_quiz(sid, count)
        await send_current_question(query, context)
        return

    # ---- answer a question -------------------------------------------------
    if data.startswith("ans:"):
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text("Sessiya topilmadi. /menu bosing.")
            return
        if quiz["answered"]:
            return  # ignore double taps on an already-answered question
        chosen = int(data.split(":", 1)[1])
        q = quiz["items"][quiz["idx"]]
        quiz["answered"] = True
        if chosen == q["correct"]:
            quiz["score"] += 1
        is_last = quiz["idx"] + 1 >= len(quiz["items"])
        await query.edit_message_text(
            render_answered(quiz, chosen),
            parse_mode=ParseMode.HTML,
            reply_markup=after_answer_markup(is_last),
        )
        return

    # ---- next question -----------------------------------------------------
    if data == "next":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text("Sessiya topilmadi. /menu bosing.")
            return
        if not quiz["answered"]:
            return
        quiz["idx"] += 1
        quiz["answered"] = False
        if quiz["idx"] >= len(quiz["items"]):
            await show_result(query, context, finished=True)
        else:
            await send_current_question(query, context)
        return

    # ---- quit --------------------------------------------------------------
    if data == "quit":
        quiz = context.user_data.get("quiz")
        if not quiz:
            await query.edit_message_text(
                "📚 <b>Fanni tanlang:</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=main_menu_markup(),
            )
            return
        await show_result(query, context, finished=False)
        return


async def send_current_question(query, context):
    quiz = context.user_data["quiz"]
    await query.edit_message_text(
        render_question(quiz),
        parse_mode=ParseMode.HTML,
        reply_markup=question_markup(len(quiz["items"][quiz["idx"]]["opts"])),
    )


async def show_result(query, context, finished):
    quiz = context.user_data.get("quiz")
    sid = quiz["sid"]
    answered = quiz["idx"] + (1 if quiz["answered"] else 0)
    if finished:
        answered = len(quiz["items"])
    total = len(quiz["items"])
    score = quiz["score"]
    pct = round(score / answered * 100) if answered else 0

    if pct >= 90:
        mood = "🏆 A’lo natija!"
    elif pct >= 70:
        mood = "👍 Yaxshi!"
    elif pct >= 50:
        mood = "🙂 O‘rtacha. Yana mashq qiling."
    else:
        mood = "📖 Ko‘proq tayyorgarlik kerak."

    subject = SUBJECTS[sid]
    head = "🏁 <b>Test yakunlandi!</b>" if finished else "🚪 <b>Test to‘xtatildi.</b>"
    text = (
        f"{head}\n"
        f'{"─" * 18}\n'
        f'{subject["emoji"]} <b>{esc(subject["title"])}</b>\n\n'
        f"✅ To‘g‘ri javoblar: <b>{score}</b>\n"
        f"📊 Yechilgan savollar: <b>{answered}</b> / {total}\n"
        f"🎯 Natija: <b>{pct}%</b>\n\n"
        f"{mood}"
    )
    context.user_data.pop("quiz", None)
    await query.edit_message_text(
        text, parse_mode=ParseMode.HTML, reply_markup=result_markup(sid)
    )


async def on_error(update, context):
    log.exception("Unhandled error", exc_info=context.error)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def get_token():
    for key in ("BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "TOKEN"):
        val = os.environ.get(key)
        if val:
            return val.strip()
    raise SystemExit(
        "ERROR: Bot token not set. Add an environment variable BOT_TOKEN "
        "with the token from @BotFather."
    )


async def _post_init(app: Application):
    await app.bot.set_my_commands(
        [
            BotCommand("start", "Botni boshlash"),
            BotCommand("menu", "Fanlar menyusi"),
            BotCommand("help", "Yordam"),
        ]
    )
    log.info("Bot commands registered. Bot is live.")


def main():
    token = get_token()
    app = Application.builder().token(token).post_init(_post_init).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_error_handler(on_error)

    log.info("Starting polling...")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
