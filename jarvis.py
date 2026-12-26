import pyttsx3
import wikipedia
import speech_recognition as sr
import webbrowser
import datetime
import os
import sys
import smtplib
from news import speak_news, getNewsUrl
try:
    from OCR import OCR  # optional: needs opencv + pytesseract
except Exception:
    OCR = None
from diction import translate
from helpers import *
from youtube import youtube
from sys import platform
import os
import getpass

engine = pyttsx3.init()
voices = engine.getProperty('voices')
engine.setProperty('voice', voices[0].id)

# print(voices[0].id)

class Jarvis:
    def __init__(self) -> None:
        if platform == "linux" or platform == "linux2":
            self.chrome_path = '/usr/bin/google-chrome'

        elif platform == "darwin":
            self.chrome_path = 'open -a /Applications/Google\ Chrome.app'

        elif platform == "win32":
            self.chrome_path = 'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe'
        else:
            print('Unsupported OS')
            exit(1)
        webbrowser.register(
            'chrome', None, webbrowser.BackgroundBrowser(self.chrome_path)
        )

    def wishMe(self) -> None:
        hour = int(datetime.datetime.now().hour)
        if hour >= 0 and hour < 12:
            speak("Good Morning SIR")
        elif hour >= 12 and hour < 18:
            speak("Good Afternoon SIR")

        else:
            speak('Good Evening SIR')

        try:
            weather()
        except Exception:
            pass  # weather API is optional / may be unavailable
        speak('I am JARVIS. Please tell me how can I help you SIR?')

    def sendEmail(self, to, content) -> None:
        from email.mime.text import MIMEText
        try:
            from config import EMAIL_ADDRESS, EMAIL_APP_PASSWORD
        except Exception:
            raise RuntimeError("Email not configured in config.py")

        if not EMAIL_ADDRESS or "@" not in EMAIL_ADDRESS or \
                not EMAIL_APP_PASSWORD or EMAIL_APP_PASSWORD.startswith("your-"):
            raise RuntimeError("Email credentials missing in config.py")

        msg = MIMEText(content)
        msg['Subject'] = 'Message from JARVIS'
        msg['From'] = EMAIL_ADDRESS
        msg['To'] = to

        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.ehlo()
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_APP_PASSWORD)
        server.sendmail(EMAIL_ADDRESS, to, msg.as_string())
        server.close()

    def analyze_stock(self, ticker) -> None:
        """Ask the TradingAgents desk (dashboard HTTP API) to analyze a ticker,
        then speak the BUY / HOLD / SELL verdict. Needs the dashboard running."""
        import time
        import requests
        try:
            from config import TRADINGAGENTS_API
        except Exception:
            TRADINGAGENTS_API = "http://localhost:8080"
        api = TRADINGAGENTS_API.rstrip("/")
        ticker = (ticker or "").strip().upper().replace(" ", "")
        if not ticker:
            speak("I did not catch the ticker, sir.")
            return
        try:
            r = requests.post(
                f"{api}/api/analyze",
                json={"ticker": ticker, "analysts": ["market", "fundamentals"], "depth": 1},
                timeout=30).json()
        except Exception:
            speak("Sorry sir, I could not reach the trading desk. Is the dashboard running?")
            return
        if r.get("error"):
            speak("Sorry sir. " + r["error"])
            return
        job = r["job_id"]
        speak(f"Running the analysis for {ticker}. This will take a few minutes, sir.")
        for _ in range(150):
            time.sleep(10)
            try:
                st = requests.get(f"{api}/api/job/{job}", timeout=30).json()
            except Exception:
                continue
            if st.get("status") == "done":
                decision = st["result"].get("decision", "no clear decision")
                speak(f"Analysis complete, sir. My recommendation for {ticker} is {decision}.")
                print(f"{ticker}: {decision}")
                return
            if st.get("status") == "error":
                speak("The analysis failed, sir.")
                return
        speak("The analysis is taking a while, sir. Please check the dashboard.")

    def execute_query(self, query):
        # TODO: make this more concise
        if 'wikipedia' in query:
            speak('Searching Wikipedia....')
            query = query.replace('wikipedia', '')
            results = wikipedia.summary(query, sentences=2)
            speak('According to Wikipedia')
            print(results)
            speak(results)
        elif 'youtube downloader' in query:
            exec(open('youtube_downloader.py').read())
            
        
            
        elif 'voice' in query:
            if 'female' in query:
                engine.setProperty('voice', voices[1].id)
            else:
                engine.setProperty('voice', voices[0].id)
            speak("Hello Sir, I have switched my voice. How is it?")

        if 'jarvis are you there' in query:
            speak("Yes Sir, at your service")
        if 'jarvis who made you' in query:
            speak("Yes Sir, my master build me in AI")
            
         

        elif 'open youtube' in query:

            webbrowser.get('chrome').open_new_tab('https://youtube.com')
            
        elif 'open amazon' in query:
            webbrowser.get('chrome').open_new_tab('https://amazon.com')

        elif 'cpu' in query:
            cpu()

        elif 'joke' in query:
            joke()

        elif 'screenshot' in query:
            speak("taking screenshot")
            screenshot()

        elif 'open google' in query:
            webbrowser.get('chrome').open_new_tab('https://google.com')

        elif 'open stackoverflow' in query:
            webbrowser.get('chrome').open_new_tab('https://stackoverflow.com')

        elif 'play music' in query:
            os.startfile("D:\\RoiNa.mp3")

        elif 'search youtube' in query:
            speak('What you want to search on Youtube?')
            youtube(takeCommand())
        elif 'the time' in query:
            strTime = datetime.datetime.now().strftime("%H:%M:%S")
            speak(f'Sir, the time is {strTime}')

        elif 'search' in query:
            speak('What do you want to search for?')
            search = takeCommand()
            url = 'https://google.com/search?q=' + search
            webbrowser.get('chrome').open_new_tab(
                url)
            speak('Here is What I found for' + search)

        elif 'location' in query:
            speak('What is the location?')
            location = takeCommand()
            url = 'https://google.nl/maps/place/' + location + '/&amp;'
            webbrowser.get('chrome').open_new_tab(url)
            speak('Here is the location ' + location)

        elif 'your master' in query:
            if platform == "win32" or "darwin":
                speak('Gaurav is my master. He created me couple of days ago')
            elif platform == "linux" or platform == "linux2":
                name = getpass.getuser()
                speak(name, 'is my master. He is running me right now')

        elif 'your name' in query:
            speak('My name is JARVIS')
        elif 'who made you' in query:
            speak('I was created by my AI master in 2021')
            
        elif 'stands for' in query:
            speak('J.A.R.V.I.S stands for JUST A RATHER VERY INTELLIGENT SYSTEM')
        elif 'open code' in query:
            if platform == "win32":
                os.startfile(
                    "C:\\Users\\gs935\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe")
            elif platform == "linux" or platform == "linux2" or "darwin":
                os.system('code .')

        elif 'shutdown' in query:
            if platform == "win32":
                os.system('shutdown /p /f')
            elif platform == "linux" or platform == "linux2" or "darwin":
                os.system('poweroff')

        elif 'cpu' in query:
            cpu()
        elif 'your friend' in query:
            speak('My friends are Google assisstant alexa and siri')

        elif 'joke' in query:
            joke()

        elif 'screenshot' in query:
            speak("taking screenshot")
            screenshot()

        elif 'github' in query:
            webbrowser.get('chrome').open_new_tab(
                'https://github.com/gauravsingh9356')

        elif 'remember that' in query:
            speak("what should i remember sir")
            rememberMessage = takeCommand()
            speak("you said me to remember"+rememberMessage)
            remember = open('data.txt', 'w')
            remember.write(rememberMessage)
            remember.close()

        elif 'do you remember anything' in query:
            remember = open('data.txt', 'r')
            speak("you said me to remember that" + remember.read())

        elif 'sleep' in query:
            sys.exit()

        elif 'dictionary' in query:
            speak('What you want to search in your intelligent dictionary?')
            translate(takeCommand())

        elif 'news' in query:
            speak('Ofcourse sir..')
            speak_news()
            speak('Do you want to read the full news...')
            test = takeCommand()
            if 'yes' in test:
                speak('Ok Sir, Opening browser...')
                webbrowser.open(getNewsUrl())
                speak('You can now read the full news from this website.')
            else:
                speak('No Problem Sir')

        elif 'voice' in query:
            if 'female' in query:
                engine.setProperty('voice', voices[0].id)
            else:
                engine.setProperty('voice', voices[1].id)
            speak("Hello Sir, I have switched my voice. How is it?")

        elif 'analyze' in query or 'analyse' in query or 'stock' in query:
            speak('Which stock ticker, sir?')
            self.analyze_stock(takeCommand())

        elif 'email' in query:
            try:
                from config import EMAIL_DEFAULT_TO
                speak('What should I say?')
                content = takeCommand()
                self.sendEmail(EMAIL_DEFAULT_TO, content)
                speak('Email has been sent!')

            except Exception as e:
                speak('Sorry sir, Not able to send email at the moment')


def wakeUpJARVIS():
    bot_ = Jarvis()
    bot_.wishMe()
    while True:
        query = takeCommand().lower()
        bot_.execute_query(query)
               

if __name__ == '__main__':
    # Face-recognition login gate has been bypassed; JARVIS starts directly
    # in voice-command mode. (Original webcam/face logic removed intentionally.)
    wakeUpJARVIS()


    
