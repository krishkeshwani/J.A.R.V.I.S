from tts import speak as _tts_speak
import requests
import json
import xml.etree.ElementTree as ET
import pyttsx3

try:
    from config import NEWS_API_KEY, NEWS_SOURCE, NEWS_COUNTRY, NEWS_MAX_HEADLINES
except Exception:
    NEWS_API_KEY = "yourapikey"
    NEWS_SOURCE = "the-times-of-india"
    NEWS_COUNTRY = "in"
    NEWS_MAX_HEADLINES = 5

engine = pyttsx3.init()
voices = engine.getProperty('voices')
engine.setProperty('voice', voices[0].id)


def speak(audio) -> None:
    _tts_speak(audio)   # free neural voice (tts.py)


def _news_url():
    base = "https://newsapi.org/v2/top-headlines?"
    if NEWS_SOURCE:
        base += "sources=" + NEWS_SOURCE
    else:
        base += "country=" + NEWS_COUNTRY
    return base + "&apiKey=" + NEWS_API_KEY


# Free, no-key fallback: Google News RSS (US, English). Override in config.py.
try:
    from config import NEWS_RSS_URL
except Exception:
    NEWS_RSS_URL = "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"


def _has_key():
    return bool(NEWS_API_KEY) and NEWS_API_KEY != "yourapikey"


def get_headlines(n=None):
    """Return a list of headline strings (NewsAPI if a key is set, else RSS)."""
    n = n or NEWS_MAX_HEADLINES
    if _has_key():
        d = requests.get(_news_url(), timeout=10).json()
        return [a.get("title") or "" for a in d.get("articles", [])][:n]
    r = requests.get(NEWS_RSS_URL, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
    root = ET.fromstring(r.content)
    return [i.findtext("title") or "" for i in root.iter("item")][:n]


def speak_news():
    if not _has_key():
        try:
            titles = get_headlines()
        except Exception:
            speak("Sorry sir, I could not reach the news service right now.")
            return
        if not titles:
            speak("No headlines available at the moment, sir.")
            return
        speak('Here are the top headlines.')
        for t in titles:
            speak(t)
        speak('These were the top headlines, have a nice day sir.')
        return
    try:
        resp = requests.get(_news_url(), timeout=10)
        news_dict = resp.json()
    except Exception:
        speak("Sorry sir, I could not reach the news service right now.")
        return

    if news_dict.get('status') != 'ok':
        speak("Sorry sir, the news service returned an error.")
        return

    arts = news_dict.get('articles', [])
    if not arts:
        speak("No headlines available at the moment, sir.")
        return

    speak('Here are the top headlines.')
    for index, article in enumerate(arts[:NEWS_MAX_HEADLINES]):
        title = article.get('title') or ''
        speak(title)
        if index < min(NEWS_MAX_HEADLINES, len(arts)) - 1:
            speak('Moving on to the next headline.')
    speak('These were the top headlines, have a nice day sir.')


def getNewsUrl():
    return _news_url() if _has_key() else "https://news.google.com/"


if __name__ == '__main__':
    speak_news()
