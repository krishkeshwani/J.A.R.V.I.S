# --- JARVIS configuration template ---
# Copy this file to `config.py` and fill in your real values.
# `config.py` is git-ignored, so your secrets will NOT be committed.

# --- News (https://newsapi.org) ---
# Create a free account, copy your API key here.
NEWS_API_KEY = "yourapikey"
# Source/category settings for top headlines:
NEWS_SOURCE = "the-times-of-india"   # or set to "" and use NEWS_COUNTRY instead
NEWS_COUNTRY = "in"                  # used only if NEWS_SOURCE is empty
NEWS_MAX_HEADLINES = 5

# --- Email (Gmail) ---
# Use a Gmail *App Password* (NOT your normal password):
#   Google Account > Security > 2-Step Verification > App passwords
EMAIL_ADDRESS = "youraddress@gmail.com"
EMAIL_APP_PASSWORD = "your-16-char-app-password"
EMAIL_DEFAULT_TO = "recipient@example.com"   # who "email to gaurav" sends to

# --- Telegram (JARVIS Trading Bot) ---
# Create a bot with @BotFather (/newbot) and paste the token here.
# Tip: run  C:\Users\krish\TradingAgents\set_telegram.py  to fill this + the
# dashboard's .env in one go.
TELEGRAM_BOT_TOKEN = "yourbottoken"
# Your personal chat id (the bot's /start reply shows it; or ask @userinfobot).
TELEGRAM_CHAT_ID = ""

# --- TradingAgents dashboard (the AI stock desk the bot/voice talk to) ---
TRADINGAGENTS_API = "http://localhost:8080"
