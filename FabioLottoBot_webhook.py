#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import os
import math
import itertools
from datetime import datetime
from typing import List, Tuple, Dict, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from fpdf import FPDF

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

# ====== ENV ======
BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("Missing BOT_TOKEN env var")
PORT = int(os.environ.get("PORT", "8000"))
WEBHOOK_BASE = os.environ.get("WEBHOOK_BASE")  # e.g. https://mio-bot.onrender.com
WEBHOOK_PATH = os.environ.get("WEBHOOK_PATH", "/webhook")  # keep simple
WEBHOOK_URL = (WEBHOOK_BASE.rstrip("/") + WEBHOOK_PATH) if WEBHOOK_BASE else None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "storico.csv")
LOGO_FILE = os.path.join(BASE_DIR, "logo.png")
REPORT_FILE = os.path.join(BASE_DIR, "report.pdf")

RUOTE = [
    "Bari", "Cagliari", "Firenze", "Genova", "Milano", "Napoli",
    "Palermo", "Roma", "Torino", "Venezia", "Nazionale",
]

TOP_N = 10
DEFAULT_PROB_TARGET = 0.5

# ====== DATA I/O ======
def salva_estrazione(ruota: str, numeri: List[int]) -> None:
    df = pd.DataFrame([{
        "data": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ruota": ruota.strip(),
        "numeri": ",".join(map(str, numeri)),
    }])
    write_header = not os.path.exists(DATA_FILE)
    df.to_csv(DATA_FILE, mode="a" if not write_header else "w", index=False, header=write_header)

def leggi_storico() -> pd.DataFrame:
    if os.path.exists(DATA_FILE):
        try:
            return pd.read_csv(DATA_FILE)
        except Exception:
            return pd.DataFrame(columns=["data", "ruota", "numeri"])
    return pd.DataFrame(columns=["data", "ruota", "numeri"])

def draw_list_per_ruota(ruota: str) -> List[List[int]]:
    df = leggi_storico()
    if df.empty:
        return []
    df = df[df["ruota"].str.lower() == ruota.lower()].copy()
    if df.empty:
        return []
    def _parse_date(s: str):
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M"):
            try:
                from datetime import datetime
                return datetime.strptime(str(s), fmt)
            except ValueError:
                continue
        from datetime import datetime
        return datetime.fromtimestamp(0)
    df["__dt"] = df["data"].apply(_parse_date)
    df = df.sort_values("__dt", ascending=True)

    draws = []
    for row in df["numeri"]:
        try:
            ns = [int(x) for x in str(row).replace(";", ",").replace(" ", ",").split(",") if x.strip()]
            ns = [n for n in ns if 1 <= n <= 90]
            if ns:
                ns = sorted(set(ns))
                draws.append(ns)
        except Exception:
            continue
    return draws

# ====== STATS ======
def number_frequencies(ruota: str):
    draws = draw_list_per_ruota(ruota)
    freq = {i: 0 for i in range(1, 91)}
    for d in draws:
        for n in d:
            freq[n] += 1
    return sorted(freq.items(), key=lambda x: (-x[1], x[0]))

def number_delays(ruota: str):
    draws = draw_list_per_ruota(ruota)
    last_seen = {i: None for i in range(1, 91)}
    for idx, d in enumerate(draws):
        for n in d:
            last_seen[n] = idx
    total = len(draws)
    delays = []
    for n in range(1, 91):
        delays.append((n, None if last_seen[n] is None else total - 1 - last_seen[n]))
    def _key(item):
        num, delay = item
        return (delay is not None, -(delay or 10**9), num)
    return sorted(delays, key=_key)

def k_from_label(label: str) -> int:
    return {"ambo": 2, "terno": 3, "quaterna": 4, "cinquina": 5}[label]

def combinations_frequency(ruota: str, comb_label: str):
    k = k_from_label(comb_label)
    draws = draw_list_per_ruota(ruota)
    counter = {}
    for d in draws:
        if len(d) < k:
            continue
        import itertools
        for combo in itertools.combinations(sorted(d), k):
            counter[combo] = counter.get(combo, 0) + 1
    return sorted(counter.items(), key=lambda x: (-x[1], x[0]))

def co_partner_counts(ruota: str, seed: List[int]):
    draws = draw_list_per_ruota(ruota)
    seed_set = set(seed)
    counter = {}
    for d in draws:
        s = set(d)
        if seed_set.issubset(s):
            for x in s - seed_set:
                counter[x] = counter.get(x, 0) + 1
    return dict(sorted(counter.items(), key=lambda x: (-x[1], x[0])))

def top_ruote_for_numbers(nums: List[int], max_ruote: int = 3):
    results = []
    for r in RUOTE:
        draws = draw_list_per_ruota(r)
        count = 0
        nset = set(nums)
        for d in draws:
            s = set(d)
            if len(nums) == 1:
                if nums[0] in s:
                    count += 1
            else:
                if nset.issubset(s):
                    count += 1
        results.append((r, count))
    results.sort(key=lambda x: (-x[1], x[0]))
    return [x for x in results if x[1] > 0][:max_ruote]

def single_draw_success_prob(comb_label: str) -> float:
    from math import comb
    k = k_from_label(comb_label)
    total = comb(90, 5)
    success = comb(90 - k, 5 - k)
    return success / total

def plays_for_probability(p_single: float, target: float = 0.5) -> int:
    import math
    if p_single <= 0 or target <= 0:
        return 10**9
    n = math.log(1 - target) / math.log(1 - p_single)
    return max(1, math.ceil(n))

def genera_report() -> None:
    df = leggi_storico()
    pdf = FPDF()
    pdf.add_page()
    if os.path.exists(LOGO_FILE):
        try:
            pdf.image(LOGO_FILE, 10, 8, 33)
        except Exception:
            pass
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "Report FabioLottoBot", ln=True, align="C")
    pdf.ln(10)

    if df.empty:
        pdf.set_font("Arial", "", 12)
        pdf.cell(0, 10, "Nessun dato disponibile.", ln=True)
    else:
        pdf.set_font("Arial", "", 12)
        pdf.cell(0, 10, f"Estr. registrate: {len(df)}", ln=True)
        freq: Dict[int, int] = {}
        for nums in df["numeri"]:
            try:
                for n in map(int, str(nums).split(",")):
                    freq[n] = freq.get(n, 0) + 1
            except ValueError:
                continue
        if freq:
            keys = sorted(freq.keys())
            values = [freq[k] for k in keys]
            plt.figure(figsize=(10, 5))
            plt.bar(keys, values)
            plt.title("Frequenza numeri")
            plt.xlabel("Numero")
            plt.ylabel("Occorrenze")
            plt.tight_layout()
            img_path = os.path.join(BASE_DIR, "grafico_tmp.png")
            plt.savefig(img_path)
            plt.close()
            try:
                pdf.image(img_path, x=10, y=None, w=180)
            except Exception:
                pass
            try:
                os.remove(img_path)
            except OSError:
                pass
    pdf.output(REPORT_FILE)

# ====== UI ======
def kb(rows: list[list[str]], prefix: str = "") -> InlineKeyboardMarkup:
    keyboard = []
    for r in rows:
        row = []
        for label in r:
            row.append(InlineKeyboardButton(label, callback_data=f"{prefix}{label}"))
        keyboard.append(row)
    return InlineKeyboardMarkup(keyboard)

def ruote_keyboard(prefix: str) -> InlineKeyboardMarkup:
    labels = RUOTE
    rows = [labels[i:i+3] for i in range(0, len(labels), 3)]
    rows.append(["⬅️ Indietro"])
    return kb(rows, prefix=prefix)

async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False):
    text = (
        "📊 **FabioLottoBot – Menu (webhook)**\n\n"
        "• Numeri → ritardatari / frequenti\n"
        "• Combinazioni → frequenti / rare (ambo/terno/quaterna/cinquina)\n"
        "• 🎯 Giocate per probabilità (30/50/70%)\n"
        "• 💡 /consiglio <numeri...> [ruota]\n\n"
        "_Carica dati con /inserisci._"
    )
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔢 Numeri ritardatari", callback_data="action:numbers_ritardo")],
        [InlineKeyboardButton("📈 Numeri frequenti", callback_data="action:numbers_freq")],
        [InlineKeyboardButton("🧩 Combinazioni frequenti", callback_data="action:comb_freq")],
        [InlineKeyboardButton("🧩 Combinazioni rare", callback_data="action:comb_rare")],
        [InlineKeyboardButton("🎯 Giocate per probabilità", callback_data="action:prob")],
    ])
    if edit and update.callback_query:
        await update.callback_query.edit_message_text(text, parse_mode="Markdown", reply_markup=keyboard)
    else:
        await update.effective_chat.send_message(text, parse_mode="Markdown", reply_markup=keyboard)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_main_menu(update, context)

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await start(update, context)

async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_main_menu(update, context)

async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    await q.answer()
    data = q.data or ""
    u = context.user_data

    if data in ("⬅️ Indietro", "back:main"):
        u.clear()
        await show_main_menu(update, context, edit=True)
        return

    if data.startswith("action:"):
        action = data.split(":", 1)[1]
        u.clear()
        u["action"] = action
        await q.edit_message_text(
            "Seleziona la **ruota**:",
            parse_mode="Markdown",
            reply_markup=ruote_keyboard(prefix="ruota:")
        )
        return

    if data.startswith("ruota:"):
        ruota = data.split(":", 1)[1]
        if ruota == "⬅️ Indietro":
            await show_main_menu(update, context, edit=True)
            return
        u["ruota"] = ruota
        action = u.get("action")
        if action in ("numbers_ritardo", "numbers_freq"):
            await handle_numbers(update, context)
        elif action in ("comb_freq", "comb_rare"):
            await ask_comb_type(update, context)
        elif action == "prob":
            await ask_comb_type(update, context, for_probability=True)
        return

    if data.startswith("combtype:"):
        comb = data.split(":", 1)[1]
        u["comb"] = comb
        action = u.get("action")
        if action in ("comb_freq", "comb_rare"):
            await handle_combinations(update, context)
        elif action == "prob":
            await handle_probability(update, context)
        return

    if data.startswith("probset:"):
        try:
            target = float(data.split(":", 1)[1])
        except Exception:
            target = DEFAULT_PROB_TARGET
        u["prob_target"] = target
        await handle_probability(update, context)
        return

async def ask_comb_type(update: Update, context: ContextTypes.DEFAULT_TYPE, for_probability: bool=False):
    q = update.callback_query
    u = context.user_data
    ruota = u.get("ruota", "")
    title = "Scegli il tipo di **combinazione**:" if not for_probability else "Per la stima, scegli la **combinazione**:"
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Ambo", callback_data="combtype:ambo"),
            InlineKeyboardButton("Terno", callback_data="combtype:terno"),
        ],
        [
            InlineKeyboardButton("Quaterna", callback_data="combtype:quaterna"),
            InlineKeyboardButton("Cinquina", callback_data="combtype:cinquina"),
        ],
        [InlineKeyboardButton("⬅️ Indietro", callback_data="back:main")],
    ])
    await q.edit_message_text(
        f"Ruota: *{ruota}*\n{title}",
        parse_mode="Markdown",
        reply_markup=keyboard,
    )

async def handle_numbers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    u = context.user_data
    ruota = u.get("ruota", "")
    action = u.get("action")

    if action == "numbers_freq":
        freq = number_frequencies(ruota)[:TOP_N]
        lines = [f"📈 *Numeri più frequenti* – Ruota *{ruota}* (top {TOP_N})"]
        for n, c in freq:
            lines.append(f"• {n:>2} — {c} occorrenze")
        top3 = [n for n, _ in freq[:3]]
        if len(top3) >= 2:
            sug = [f"Prova ambo: {top3[0]}-{top3[1]}"]
            if len(top3) >= 3:
                sug.append(f"Prova terno: {top3[0]}-{top3[1]}-{top3[2]}")
            lines.append("\n💡 Suggerimento: " + " • ".join(sug))
    else:
        delays = number_delays(ruota)[:TOP_N]
        lines = [f"⏳ *Numeri ritardatari* – Ruota *{ruota}* (top {TOP_N})"]
        for n, d in delays:
            if d is None:
                lines.append(f"• {n:>2} — mai uscito nei tuoi dati")
            else:
                lines.append(f"• {n:>2} — ritardo: {d} estrazioni")
        try:
            top_delay = [n for n, _ in delays[:2]]
            mfreq = number_frequencies(ruota)[0][0]
            if len(top_delay) == 2:
                lines.append(f"\n💡 Suggerimento: ambo {top_delay[0]}-{top_delay[1]} "
                             f"e terno {top_delay[0]}-{top_delay[1]}-{mfreq} su *{ruota}*")
        except Exception:
            pass

    text = "\n".join(lines) + "\n\n_Nota: statistiche storiche non garantiscono risultati futuri._"
    await q.edit_message_text(
        text, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Indietro", callback_data="back:main")]])
    )

async def handle_combinations(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    u = context.user_data
    ruota = u.get("ruota", "")
    comb = u.get("comb", "ambo")
    want_freq = (u.get("action") == "comb_freq")

    combos = combinations_frequency(ruota, comb)
    if not combos:
        await q.edit_message_text(
            f"Per la ruota *{ruota}* non ho combinazioni {comb} nei tuoi dati.",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Indietro", callback_data="back:main")]])
        )
        return

    if want_freq:
        show = combos[:TOP_N]
        title = f"🧩 *{comb.capitalize()} più frequenti* – Ruota *{ruota}*"
        advice = "💡 Suggerimento: valuta le prime combinazioni elencate su questa ruota."
    else:
        minc = combos[-1][1]
        rares = [c for c in combos if c[1] == minc]
        show = rares[:TOP_N]
        title = f"🧩 *{comb.capitalize()} più rari* – Ruota *{ruota}*"
        advice = "💡 Suggerimento: combinazioni rare = rischio alto; gioca poco e responsabilmente."

    lines = [f"{title} (top {len(show)})"]
    for tup, c in show:
        lines.append(f"• {', '.join(map(str, tup))} — {c} occorrenze")
    lines.append("\n" + advice)
    text = "\n".join(lines) + "\n\n_Le frequenze si riferiscono solo al tuo storico._"

    await q.edit_message_text(
        text, parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Indietro", callback_data="back:main")]])
    )

async def handle_probability(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    u = context.user_data
    comb = u.get("comb", "ambo")
    ruota = u.get("ruota", "")
    target = float(u.get("prob_target", DEFAULT_PROB_TARGET))

    p = single_draw_success_prob(comb)
    n_target = plays_for_probability(p, target=target)

    text = (
        f"🎯 *Giocate per probabilità target*\n"
        f"Ruota: *{ruota}* — Combinazione: *{comb}*\n"
        f"Probabilità teorica per UNA giocata: *{p:.10f}*\n"
        f"Giocate stimate per ~{int(target*100)}% di almeno una presa: *{n_target}*\n\n"
        f"_Nessuna garanzia di vincita; le estrazioni sono indipendenti._"
    )

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Cambia soglia 30%", callback_data="probset:0.3"),
            InlineKeyboardButton("50%", callback_data="probset:0.5"),
            InlineKeyboardButton("70%", callback_data="probset:0.7"),
        ],
        [InlineKeyboardButton("⬅️ Indietro", callback_data="back:main")],
    ])

    await q.edit_message_text(text, parse_mode="Markdown", reply_markup=keyboard)

def format_combo(t: Tuple[int, ...]) -> str:
    return "-".join(map(str, t))

async def inserisci(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await update.message.reply_text(
            "Uso: /inserisci <ruota> <n1 n2 n3 n4 n5>\nEsempio: /inserisci Roma 1 2 3 4 5"
        )
        return
    ruota = context.args[0].capitalize()
    if ruota not in RUOTE:
        await update.message.reply_text(f"⚠️ Ruota non valida. Scegli tra: {', '.join(RUOTE)}")
        return
    numeri_input = " ".join(context.args[1:]).replace(",", " ")
    numeri: List[int] = []
    for token in numeri_input.split():
        try:
            n = int(token)
            if 1 <= n <= 90:
                numeri.append(n)
            else:
                raise ValueError
        except ValueError:
            await update.message.reply_text(f"⚠️ '{token}' non è un numero valido (1–90).")
            return
    numeri = sorted(set(numeri))
    if len(numeri) != 5:
        await update.message.reply_text("⚠️ Devi indicare esattamente 5 numeri distinti (1–90).")
        return
    salva_estrazione(ruota, numeri)
    await update.message.reply_text(
        f"✅ Estrazione salvata! Ruota: {ruota}, Numeri: {', '.join(map(str, numeri))}\n"
        "Usa /menu per statistiche e consigli."
    )

async def ritardi_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 1:
        await update.message.reply_text("Uso: /ritardi <ruota> [N=10]")
        return
    ruota = context.args[0].capitalize()
    topn = int(context.args[1]) if len(context.args) >= 2 else TOP_N
    items = number_delays(ruota)[:topn]
    if not items:
        await update.message.reply_text(f"Nessun dato per la ruota {ruota}.")
        return
    lines = [f"⏳ Ritardatari – Ruota {ruota} (top {topn})"]
    for n, d in items:
        if d is None:
            lines.append(f"• {n:>2} — mai uscito nei tuoi dati")
        else:
            lines.append(f"• {n:>2} — ritardo: {d} estrazioni")
    lines.append("\n💡 Suggerimento: prova ambo coi primi due; per terno aggiungi il più frequente della ruota.")
    await update.message.reply_text("\n".join(lines))

async def report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    genera_report()
    if os.path.exists(REPORT_FILE):
        try:
            with open(REPORT_FILE, "rb") as pdf_file:
                await update.message.reply_document(pdf_file)
        except Exception:
            await update.message.reply_text("❌ Errore durante l'invio del report.")
    else:
        await update.message.reply_text("⚠️ Nessun report disponibile.")

async def start_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await show_main_menu(update, context)

# ====== MAIN ======
def main():
    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_menu))
    application.add_handler(CommandHandler("help", help_cmd))
    application.add_handler(CommandHandler("menu", menu))
    application.add_handler(CommandHandler("inserisci", inserisci))
    application.add_handler(CommandHandler("ritardi", ritardi_cmd))
    application.add_handler(CommandHandler("report", report))

    application.add_handler(CallbackQueryHandler(on_button))

    # Run webhook server (TLS is handled by the platform, we just bind to 0.0.0.0:PORT)
    if not WEBHOOK_URL:
        raise RuntimeError("Set WEBHOOK_BASE to your public URL, e.g. https://nome.onrender.com")
    application.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=WEBHOOK_PATH,
        webhook_url=WEBHOOK_URL,
        drop_pending_updates=True,
    )

if __name__ == "__main__":
    main()
