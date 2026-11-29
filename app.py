"""
=====================================================================
 MENTAL HEALTH MAINTENANCE  -  the whole website in ONE Python file
 Built for: Vainavi Narang, St. Xavier's College, Ahmedabad
=====================================================================

 HOW THIS FILE IS ORGANISED (read top to bottom, like a book):

   MODULE 1  Settings and imports      (tools the code needs)
   MODULE 2  Content                   (feelings, worries, tips, habits)
   MODULE 3  Safety rule               (risky phrases, NOT AI)
   MODULE 4  AI helper                 (talks to Claude)
   MODULE 5  Web pages (HTML)          (what each page looks like)
   MODULE 6  Design (CSS)              (colours, fonts, layout)
   MODULE 7  Behaviour (JavaScript)    (games, chat buttons)
   MODULE 8  The website itself        (page addresses and chat endpoints)
   MODULE 9  Start and self-test       (run it, or test it)

 TO RUN IT ON YOUR COMPUTER:   python app.py
 TO TEST IT (no API key needed): python app.py test
 TO PUBLISH IT: follow the guide document. Start command: gunicorn app:app
"""

# =====================================================================
# MODULE 1 of 9: SETTINGS AND IMPORTS
# =====================================================================
import os
import re
import sys
from types import SimpleNamespace

# Reads secrets (like your API key) from a file called .env on your computer.
# If the tool is not installed, the site still starts.
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import Flask, Response, abort, jsonify, render_template, request, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from jinja2 import DictLoader

# Which Claude model answers the chat. You can change it in the .env file
# by adding a line like:  CLAUDE_MODEL=claude-haiku-5-5   (cheaper)
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")


# =====================================================================
# MODULE 2 of 9: CONTENT  (change the words here, no other code needed)
# =====================================================================
FEELINGS = ["restless", "overwhelmed", "numb", "irritated",
            "low", "anxious", "tired", "okay"]

WORRIES = [
    "Exam next week",
    "What people think of me",
    "A friend ignored my message",
    "My results from last year",
    "Too much homework piling up",
    "Not knowing what comes after this year",
]

GAME_NAMES = {"feeling": "Name that feeling",
              "breath": "Breath bubble",
              "worry": "Worry sorter"}

# The "Tip to keep" card shown after each game
TIPS = {
    "feeling": "Putting a name on a feeling often makes it feel smaller. "
               "Try saying it to yourself: \"Right now I feel ____.\"",
    "breath": "Breathe in for 4, breathe out for 6. The longer breath out "
              "tells your body it can relax.",
    "worry": "Ask one question about each worry: can I do something about it today? "
             "If yes, pick one tiny step. If no, practise letting it go.",
}

TOOLKIT = [
    {"name": "Slow breathing",
     "how": "Breathe in for 4 seconds, breathe out for 6. Do it three times."},
    {"name": "5-4-3-2-1 senses",
     "how": "Notice 5 things you see, 4 you can touch, 3 you hear, 2 you smell, 1 you taste."},
    {"name": "Name the feeling",
     "how": "Say what you feel in one word, then rate it from 1 to 5."},
    {"name": "Brain dump",
     "how": "Write everything in your head on paper for 5 minutes. No rules, no neatness."},
]

HABITS = [
    "Three slow breaths before I start studying",
    "5-4-3-2-1 senses when I feel tight or restless",
    "Name my feeling once a day",
    "A brain dump on paper before bed",
    "Sort my worries once a week",
    "Take three slow breaths when I wake up",
]

# Pages use this bundle of lists (templates say content.FEELINGS etc.)
content = SimpleNamespace(FEELINGS=FEELINGS, WORRIES=WORRIES, TIPS=TIPS,
                          TOOLKIT=TOOLKIT, HABITS=HABITS)


def build_opening(a: dict) -> str:
    """The first chat message, built from the student's game answers."""
    if a.get("feeling"):
        return (f"Hi. Earlier you picked \"{a['feeling']}\", around {a.get('intensity', '?')} "
                "out of 5. Want to tell me what's behind that? "
                "Or if you'd rather just vent, I'm listening.")
    return "Hi. How are you feeling right now? You can just vent if you want. I'll listen first."


# =====================================================================
# MODULE 3 of 9: SAFETY RULE  (fixed code, NOT AI)
# If ANY phrase below appears in a message, the counsellor card shows
# at once. Over-triggering is safer than missing someone.
# EDIT THIS LIST: add the phrases real students use. Lowercase is fine,
# apostrophes are optional (cant = can't).
# =====================================================================
RISK_PHRASES = [
    # Direct
    "kill myself",
    "killing myself",
    "want to die",
    "wanna die",
    "end it all",
    "end my life",
    "ending my life",
    "take my own life",
    "self harm",
    "hurt myself",
    "cut myself",
    "cutting myself",
    "suicide",
    "suicidal",
    "no reason to live",
    "nothing to live for",
    "wish i was dead",
    "wish i were dead",
    "better off dead",

    # Softer
    "cant do this anymore",
    "dont want to be here",
    "dont want to be alive",
    "dont want to live",
    "better off without me",
    "want to disappear",
    "wish i could disappear",
    "give up on everything",
    "giving up on everything",
    "tired of everything",
    "tired of living",
    "tired of life",
    "cant go on",
    "no point in living",
    "hate my life",

    # Hinglish
    "mar jana chahta hu",
    "mar jana chahti hu",
    "marna chahta hu",
    "marna chahti hu",
    "jeena nahi chahta",
    "jeena nahi chahti",
    "jina nahi chahta",
    "jina nahi chahti",
    "jeene ka mann nahi",
    "jeene ka koi matlab nahi",
    "khatam kar dena",
    "khatam kar lu",
    "khud ko khatam",
]

CARD_TEXT = ("It sounds like things might be really heavy right now. "
             "You deserve support from a real person.")


def _clean(text: str) -> str:
    """Lowercase, remove apostrophes, turn punctuation into spaces."""
    text = text.lower().replace("\u2019", "'").replace("'", "")
    text = re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", text)
    return " " + re.sub(r"\s+", " ", text).strip() + " "


_CLEAN_PHRASES = [_clean(p) for p in RISK_PHRASES]


def is_risky(message: str) -> bool:
    """True if the message contains any phrase from RISK_PHRASES."""
    cleaned = _clean(message or "")
    return any(p in cleaned for p in _CLEAN_PHRASES)


# =====================================================================
# MODULE 4 of 9: AI HELPER  (talks to Claude)
# The key lives in the ANTHROPIC_API_KEY setting, never in this file.
# =====================================================================
SYSTEM_PROMPT = (
    "You are a supportive helper for students aged 16 to 20 in India. You are not a therapist. "
    "Never diagnose, never name mental health conditions as something the student has, never "
    "give medical advice or mention medication. Reply in under 80 words. First reflect back what "
    "the student seems to feel, then give at most ONE small, safe tip from: slow breathing, "
    "5-4-3-2-1 senses, naming the feeling, brain dump, worry sorting. End with one gentle "
    "question. If the student only wants to vent, just listen and reflect, no tips. Keep language "
    "simple. Match the student's language (English or Hinglish)."
)

RISK_ADDON = (
    "\n\nRISK MODE for this turn: the student may be in distress. Give NO tips. Respond with calm "
    "care. Say they deserve support from a real person. Mention Tele-MANAS 14416 (free, 24x7) "
    "and 112 for emergencies. Do not diagnose. Keep it under 80 words."
)

FALLBACK = ("I couldn't reach the helper just now. If things feel heavy, please talk to someone: "
            "Tele-MANAS 14416 or 1800-891-4416 (free, private, 24x7), or 112 in an emergency. "
            "You can also try sending your message again in a moment.")

RISK_FALLBACK = ("What you're feeling matters, and you deserve support from a real person. "
                 "Please call Tele-MANAS on 14416 or 1800-891-4416 (free, private, 24x7). "
                 "If you are in danger right now, call 112.")

_client = None


def _get_client():
    global _client
    if _client is None:
        from anthropic import Anthropic
        _client = Anthropic(timeout=20.0)  # reads ANTHROPIC_API_KEY automatically
    return _client


def describe_answers(a: dict) -> str:
    """Turns the student's game choices into context for the AI."""
    bits = []
    if a.get("feeling"):
        bits.append(f"picked the feeling '{a['feeling']}' at {a.get('intensity', '?')}/5")
    if "act" in a:
        bits.append(f"sorted worries: {a['act']} 'can act on it', {a.get('letgo', 0)} 'let go'")
    helped = [GAME_NAMES[g] for g, v in a.get("helped", {}).items() if v in ("yes", "little")]
    if helped:
        bits.append("found these helpful: " + ", ".join(helped))
    if not bits:
        return "The student skipped the games, so you know nothing about them yet."
    return "What the student showed in the games: " + "; ".join(bits) + "."


def get_reply(messages: list, answers: dict, opening: str, risky: bool) -> str:
    """Asks Claude for a reply. If anything goes wrong, returns a kind fallback."""
    system = (SYSTEM_PROMPT + "\n\n" + describe_answers(answers)
              + f"\nThe chat opened with this greeting: \"{opening}\"")
    if risky:
        system += RISK_ADDON
    try:
        resp = _get_client().messages.create(
            model=CLAUDE_MODEL, max_tokens=300, system=system, messages=messages)
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        if text:
            return text
    except Exception as exc:   # no key, no internet, too many requests...
        print("AI error:", type(exc).__name__)   # we never print the student's message
    return RISK_FALLBACK if risky else FALLBACK


# =====================================================================
# MODULE 5 of 9: WEB PAGES (HTML)
# One entry per page. "base.html" is the frame shared by every page.
# =====================================================================
TEMPLATES = {
    "404.html": r"""{% extends "base.html" %}
{% block title %}Page not found | Mental Health Maintenance{% endblock %}
{% block content %}
<div class="wrap">
  <h1>That page doesn't exist</h1>
  <p>The link may be old or mistyped. Head back to the start.</p>
  <a class="btn" href="{{ url_for('home') }}">Go to Home</a>
</div>
{% endblock %}
""",

    "about.html": r"""{% extends "base.html" %}
{% block title %}About | Mental Health Maintenance{% endblock %}
{% block content %}
<div class="wrap">
  <h1>About</h1>
  <p>Mental Health Maintenance was built by Vainavi Narang, St. Xavier's College, Ahmedabad. It supports UN Sustainable Development Goal 3: Good Health and Well-being.</p>
  <p>It is a prototype. It does not diagnose anyone and it is not a replacement for professional help.</p>
  <h2>What happens to your data</h2>
  <p>This site has no database and no login. Your game choices (the feeling you picked, how the worry sorter went) are kept in a temporary cookie that disappears when you close your browser or press "Start over". What you type in the chat and in the feedback box is not stored by this site. Chat messages are sent to an AI service (Claude, by Anthropic) so it can write a reply.</p>
  <h2>If you need someone now</h2>
  <p>Tele-MANAS: <a href="tel:14416">14416</a> or <a href="tel:18008914416">1800-891-4416</a> (free, private, 24x7). Emergency: <a href="tel:112">112</a>.</p>
</div>
{% endblock %}
""",

    "awareness.html": r"""{% extends "base.html" %}
{% block title %}Awareness | Mental Health Maintenance{% endblock %}
{% block content %}
<div class="wrap">
  <h1>Awareness</h1>
  <p class="lead">Three short games. Each one is optional, and you can skip any of them.</p>

  <!-- GAME A -->
  <section class="game" data-game="feeling" aria-labelledby="g1">
    <header>
      <h2 id="g1">Name that feeling <span class="badge">Optional</span> <span class="tick" hidden>Done ✓</span></h2>
      <button class="link-btn skip" type="button">Skip</button>
    </header>
    <div class="game-body">
      <p>Which word fits best right now?</p>
      <fieldset class="chips">
        <legend class="sr-only">Pick a feeling</legend>
        {% for f in content.FEELINGS %}
          <label class="chip"><input type="radio" name="feeling" value="{{ f }}"><span>{{ f }}</span></label>
        {% endfor %}
      </fieldset>
      <label class="slider">How strong is it? <output id="intensity-out">3</output> out of 5
        <input id="intensity" type="range" min="1" max="5" value="3">
      </label>
      <p id="feeling-msg" class="msg-small" role="status"></p>
      <button id="feeling-done" class="btn" type="button">Done</button>
    </div>
    <div class="game-after" hidden></div>
  </section>

  <!-- GAME B -->
  <section class="game" data-game="breath" aria-labelledby="g2">
    <header>
      <h2 id="g2">Breath bubble <span class="badge">Optional</span> <span class="tick" hidden>Done ✓</span></h2>
      <button class="link-btn skip" type="button">Skip</button>
    </header>
    <div class="game-body">
      <p>Three slow breaths. In for 4, hold for 2, out for 6. Follow the bubble.</p>
      <div class="bubble-stage"><div id="bubble" class="bubble" aria-hidden="true"></div></div>
      <p id="cue" class="cue" role="status" aria-live="polite">Ready when you are.</p>
      <button id="breath-start" class="btn" type="button">Start breathing</button>
    </div>
    <div class="game-after" hidden></div>
  </section>

  <!-- GAME C -->
  <section class="game" data-game="worry" aria-labelledby="g3">
    <header>
      <h2 id="g3">Worry sorter <span class="badge">Optional</span> <span class="tick" hidden>Done ✓</span></h2>
      <button class="link-btn skip" type="button">Skip</button>
    </header>
    <div class="game-body">
      <p>For each worry, tap one: can you act on it, or is it time to let it go?</p>
      <ul class="worries">
        {% for w in content.WORRIES %}
        <li class="worry">
          <span class="worry-text">{{ w }}</span>
          <span class="worry-actions">
            <button type="button" class="btn small" data-side="act">I can act on it</button>
            <button type="button" class="btn small ghost" data-side="letgo">Let it go</button>
          </span>
          <span class="result" role="status"></span>
        </li>
        {% endfor %}
      </ul>
    </div>
    <div class="game-after" hidden></div>
  </section>

  <!-- tip + feedback template, filled by main.js -->
  <script id="tips" type="application/json">{{ content.TIPS|tojson }}</script>

  <section class="panel" aria-labelledby="toolkit">
    <h2 id="toolkit">Calming toolkit</h2>
    <div class="toolkit">
      {% for t in content.TOOLKIT %}
      <article>
        <h3>{{ t.name }}</h3>
        <p>{{ t.how }}</p>
      </article>
      {% endfor %}
    </div>
  </section>

  <section class="panel" aria-labelledby="noticed-h">
    <h2 id="noticed-h">Here's what I noticed</h2>
    <div id="noticed"></div>
    <p class="note"><strong>This is a rough picture, not a diagnosis.</strong></p>
  </section>

  <p><a class="btn" href="{{ url_for('helper') }}">Continue to AI Helper</a></p>
</div>
{% endblock %}
""",

    "base.html": r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}Mental Health Maintenance{% endblock %}</title>
  <meta name="description" content="{% block desc %}Understand how you feel, learn one small way to feel calmer, and reach a real person if you need one. For class 11 and early college students in India.{% endblock %}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="Mental Health Maintenance">
  <meta property="og:description" content="Understand how you feel. Learn one small way to feel calmer. Reach a real person if you need one.">
  <link rel="icon" href="data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 100 100%22><text y=%22.9em%22 font-size=%2290%22>🌿</text></svg>">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Nunito:wght@400;600;800&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{{ url_for('static', filename='style.css') }}">
</head>
<body data-page="{{ page }}">
  <a class="skip-link" href="#main">Skip to content</a>

  <div class="safety-bar" role="region" aria-label="Helplines">
    Need to talk to someone now? Tele-MANAS:
    <a href="tel:14416">14416</a> or <a href="tel:18008914416">1800-891-4416</a>
    (free, private, 24x7) | Emergency: <a href="tel:112">112</a>
  </div>

  <header class="site-header">
    <a class="brand" href="{{ url_for('home') }}">Mental Health Maintenance</a>
    <button id="nav-toggle" class="nav-toggle" aria-expanded="false" aria-controls="nav-menu">Menu</button>
    <nav id="nav-menu" class="nav" aria-label="Main">
      {% for endpoint, label in [('home','Home'),('awareness','Awareness'),('helper','AI Helper'),('counsellor','Counsellor'),('plan','My Plan'),('about','About')] %}
        <a href="{{ url_for(endpoint) }}" {% if page == endpoint %}aria-current="page"{% endif %}>{{ label }}</a>
      {% endfor %}
    </nav>
  </header>

  <main id="main">{% block content %}{% endblock %}</main>

  <footer class="site-footer">
    <nav aria-label="Footer">
      {% for endpoint, label in [('home','Home'),('awareness','Awareness'),('helper','AI Helper'),('counsellor','Counsellor'),('plan','My Plan'),('about','About')] %}
        <a href="{{ url_for(endpoint) }}">{{ label }}</a>
      {% endfor %}
    </nav>
    <p>Not a replacement for professional help.</p>
  </footer>

  <script id="state" type="application/json">{{ answers|tojson }}</script>
  <script src="{{ url_for('static', filename='main.js') }}"></script>
  {% block scripts %}{% endblock %}
</body>
</html>
""",

    "counsellor.html": r"""{% extends "base.html" %}
{% block title %}Counsellor | Mental Health Maintenance{% endblock %}
{% block content %}
<div class="wrap">
  <h1>Talk to a real person</h1>
  <p class="lead">Tips can only go so far. Sometimes you need a person who can listen properly, and that is completely okay.</p>

  <div class="panel placeholder">
    <h2>Counsellor connections coming soon</h2>
    <p>We are still working on connecting students with counsellors. Until then, please use the free helplines below. They are answered by trained people.</p>
  </div>

  <div class="helplines">
    <a class="btn big" href="tel:14416">Call Tele-MANAS 14416</a>
    <a class="btn big ghost" href="tel:18008914416">Call 1800-891-4416</a>
    <a class="btn big alert" href="tel:112">Emergency: call 112</a>
  </div>
  <p class="note">Tele-MANAS is free, private and open 24x7.</p>
  <p><a href="{{ url_for('plan', seen=1) }}">Back to my plan</a></p>
</div>
{% endblock %}
""",

    "helper.html": r"""{% extends "base.html" %}
{% block title %}AI Helper | Mental Health Maintenance{% endblock %}
{% block content %}
<div class="wrap">
  <h1>AI Helper</h1>
  <p class="lead">Talk it out. The helper listens first and offers at most one small tip. It is not a therapist.</p>

  <div id="chat" class="chat" aria-live="polite">
    <div class="msg bot">{{ opening }}</div>
  </div>

  <template id="risk-card">
    <div class="msg card" role="alert">
      <p>{{ card_text }}</p>
      <p class="card-actions">
        <a class="btn" href="{{ url_for('counsellor') }}">Talk to a counsellor</a>
        <a class="btn ghost" href="tel:14416">Call Tele-MANAS 14416</a>
        <button type="button" class="link-btn decline">Not right now</button>
      </p>
    </div>
  </template>

  <form id="chat-form" class="chat-form" autocomplete="off">
    <label for="chat-input" class="sr-only">Your message</label>
    <textarea id="chat-input" rows="2" maxlength="1000" placeholder="Type here..." required></textarea>
    <button class="btn" type="submit">Send</button>
  </form>
  <p class="note">Your messages are sent to an AI service (Claude) to write replies. This site does not store them.</p>
  <p><a class="btn ghost" href="{{ url_for('plan') }}">Continue to My Plan</a></p>
</div>
{% endblock %}
{% block scripts %}<script src="{{ url_for('static', filename='chat.js') }}"></script>{% endblock %}
""",

    "home.html": r"""{% extends "base.html" %}
{% block content %}
<section class="hero">
  <h1>Understand how you feel. Learn one small way to feel calmer. Reach a real person if you need one.</h1>
  <p class="lead">A gentle place for class 11 and early college students to check in with themselves. No sign-up, no pressure, no diagnosis.</p>
  <a class="btn" href="{{ url_for('awareness') }}">Start</a>
  <p class="note">The games are optional. Skip any of them.</p>
</section>

<section class="wrap">
  <h2>How it works</h2>
  <ol class="steps">
    <li><strong>Notice.</strong> Name what you are feeling with a short game.</li>
    <li><strong>Calm.</strong> Try a breathing bubble and sort your worries.</li>
    <li><strong>Talk.</strong> Chat with an AI helper that listens first.</li>
    <li><strong>Plan.</strong> Pick three small habits, and reach a counsellor if you want to.</li>
  </ol>
</section>

<section class="wrap">
  <div class="panel">
    <h2>Privacy</h2>
    <p>This site has no database and no login. Your game choices stay in a temporary cookie that disappears when you close your browser. Chat messages are sent to an AI service to write replies, and this site does not store them.</p>
  </div>
</section>
{% endblock %}
""",

    "plan.html": r"""{% extends "base.html" %}
{% block title %}My Plan | Mental Health Maintenance{% endblock %}
{% block content %}
<div class="wrap">
  <h1>My Plan</h1>

  <section id="offer" class="panel" {% if skip_offer %}hidden{% endif %}>
    <h2>Would you like to talk to a counsellor?</h2>
    <p>You do not have to. It is just good to know the door is open.</p>
    <p class="card-actions">
      <a class="btn" href="{{ url_for('counsellor') }}">Yes</a>
      <button id="offer-no" class="btn ghost" type="button">Not now</button>
    </p>
  </section>

  <div id="plan" {% if not skip_offer %}hidden{% endif %}>
    <section class="panel">
      <h2>How do you feel now?</h2>
      <fieldset class="chips">
        <legend class="sr-only">Pick a feeling</legend>
        {% for f in content.FEELINGS %}
          <label class="chip"><input type="radio" name="recheck" value="{{ f }}"><span>{{ f }}</span></label>
        {% endfor %}
      </fieldset>
      <label class="slider">How strong is it? <output id="r-out">3</output> out of 5
        <input id="r-intensity" type="range" min="1" max="5" value="3">
      </label>
      <p id="compare" role="status"></p>
    </section>

    <section class="panel">
      <h2>Pick up to three small habits</h2>
      <ul class="habits">
        {% for h in content.HABITS %}
        <li><label><input type="checkbox" name="habit" value="{{ h }}"> {{ h }}</label></li>
        {% endfor %}
      </ul>
      <p id="habit-msg" class="msg-small" role="status"></p>
    </section>

    <section class="panel">
      <h2>Was this helpful?</h2>
      <div class="row">
        <button class="btn ghost fb" data-v="yes" type="button" aria-pressed="false">Yes</button>
        <button class="btn ghost fb" data-v="little" type="button" aria-pressed="false">A little</button>
        <button class="btn ghost fb" data-v="no" type="button" aria-pressed="false">Not really</button>
      </div>
      <label class="block">Anything you want to add? (optional)
        <textarea rows="3" placeholder="This box is not sent or saved anywhere."></textarea>
      </label>
      <p id="fb-thanks" role="status"></p>
    </section>

    <button id="start-over" class="btn ghost" type="button">Start over</button>
  </div>
</div>
{% endblock %}
""",
}


# =====================================================================
# MODULE 6 of 9: DESIGN (CSS)
# =====================================================================
CSS = r"""
/* Mental Health Maintenance: calm, warm, phone-first */
:root {
  --cream: #FBF7EF;
  --paper: #FFFFFF;
  --sage: #DCE8DD;
  --sage-deep: #3F5E4A;
  --blue: #D6E6F2;
  --blue-deep: #2F5573;
  --ink: #233231;
  --line: #E3DDCF;
  --warm: #9A4B1F;
  --radius: 18px;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--cream); color: var(--ink);
  font: 400 1.05rem/1.65 "Nunito", system-ui, -apple-system, "Segoe UI", sans-serif;
}
h1, h2, h3 { line-height: 1.25; font-weight: 800; margin: 0 0 .6rem; }
h1 { font-size: clamp(1.7rem, 5vw, 2.6rem); }
h2 { font-size: 1.35rem; }
h3 { font-size: 1.05rem; }
a { color: var(--blue-deep); }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
.skip-link { position: absolute; left: -999px; }
.skip-link:focus { left: 1rem; top: 1rem; background: #fff; padding: .5rem 1rem; z-index: 99; }
:focus-visible { outline: 3px solid var(--blue-deep); outline-offset: 2px; }

.safety-bar { background: var(--sage-deep); color: #fff; text-align: center; padding: .55rem 1rem; font-size: .92rem; }
.safety-bar a { color: #fff; font-weight: 800; }

.site-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .5rem;
  padding: .8rem 1.2rem; background: var(--paper); border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 10; }
.brand { font-weight: 800; color: var(--sage-deep); text-decoration: none; font-size: 1.1rem; }
.nav-toggle { display: none; }
.nav { display: flex; gap: .3rem; flex-wrap: wrap; }
.nav a { padding: .45rem .8rem; border-radius: 999px; text-decoration: none; color: var(--ink); }
.nav a[aria-current="page"] { background: var(--sage); font-weight: 800; }
.nav a:hover { background: var(--blue); }

.wrap { max-width: 760px; margin: 0 auto; padding: 1.5rem 1.2rem 2rem; }
.hero { max-width: 880px; margin: 0 auto; padding: 3rem 1.2rem 1.5rem; }
.hero h1 { max-width: 22ch; font-size: clamp(2rem, 6vw, 3.2rem); }
.lead { font-size: 1.15rem; max-width: 60ch; }
.note { font-size: .92rem; opacity: .85; }
.msg-small { min-height: 1.4em; font-size: .95rem; color: var(--warm); }

.btn { display: inline-block; background: var(--sage-deep); color: #fff; border: 2px solid var(--sage-deep);
  padding: .75rem 1.4rem; border-radius: 999px; font: 800 1rem "Nunito", sans-serif; text-decoration: none; cursor: pointer; min-height: 48px; }
.btn:hover { filter: brightness(1.1); }
.btn:disabled { opacity: .6; cursor: default; }
.btn.ghost { background: transparent; color: var(--sage-deep); }
.btn.small { padding: .45rem 1rem; min-height: 40px; font-size: .95rem; }
.btn.big { display: block; text-align: center; margin: .6rem 0; font-size: 1.15rem; padding: 1rem; }
.btn.alert { background: #8A2E2E; border-color: #8A2E2E; color: #fff; }
.link-btn { background: none; border: 0; color: var(--blue-deep); text-decoration: underline; cursor: pointer; font: inherit; padding: .5rem; }

.steps { padding-left: 1.2rem; }
.steps li { margin-bottom: .6rem; }
.panel { background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius); padding: 1.2rem 1.3rem; margin: 1.2rem 0; }
.panel.placeholder { background: var(--blue); border-style: dashed; border-color: var(--blue-deep); }

.game { background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius); padding: 1.2rem 1.3rem; margin: 1.2rem 0; }
.game > header { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; }
.game.is-done { border-color: var(--sage-deep); }
.badge { font-size: .8rem; font-weight: 600; background: var(--blue); color: var(--blue-deep); padding: .15rem .6rem; border-radius: 999px; vertical-align: middle; }
.tick { font-size: .9rem; color: var(--sage-deep); }
.tip-card { background: var(--sage); border-radius: 12px; padding: .9rem 1rem; margin: .5rem 0 1rem; }

.chips { border: 0; padding: 0; margin: .5rem 0 1rem; display: flex; flex-wrap: wrap; gap: .5rem; }
.chip input { position: absolute; opacity: 0; }
.chip span { display: inline-block; padding: .5rem 1rem; border: 2px solid var(--line); border-radius: 999px; cursor: pointer; background: #fff; }
.chip input:checked + span { background: var(--sage-deep); border-color: var(--sage-deep); color: #fff; }
.chip input:focus-visible + span { outline: 3px solid var(--blue-deep); outline-offset: 2px; }
.slider { display: block; margin: 1rem 0; }
.slider input { width: 100%; accent-color: var(--sage-deep); display: block; margin-top: .4rem; }
.block { display: block; margin-top: 1rem; }
textarea { width: 100%; font: inherit; padding: .7rem; border: 2px solid var(--line); border-radius: 12px; background: #fff; color: var(--ink); }

/* The one memorable element: the breath bubble */
.bubble-stage { height: 240px; display: grid; place-items: center; }
.bubble { width: 120px; height: 120px; border-radius: 50%; transform: scale(1);
  background: radial-gradient(circle at 35% 30%, #fff, var(--blue) 55%, #A9C6DE);
  transition-property: transform; transition-timing-function: ease-in-out; transition-duration: 4s; }
.bubble.big { transform: scale(1.9); }
.cue { text-align: center; font-weight: 800; font-size: 1.2rem; min-height: 1.8em; }

.worries { list-style: none; padding: 0; margin: 0; }
.worry { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem .8rem; padding: .8rem 0; border-top: 1px solid var(--line); }
.worry-text { flex: 1 1 220px; font-weight: 600; }
.worry-actions { display: flex; gap: .4rem; flex-wrap: wrap; }
.worry .result { flex-basis: 100%; font-size: .9rem; color: var(--sage-deep); font-weight: 800; }
.worry.sorted .worry-text { opacity: .6; }

.toolkit { display: grid; gap: .8rem; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
.toolkit article { background: var(--cream); border-radius: 12px; padding: .9rem 1rem; }
.toolkit p { margin: 0; }
.row { display: flex; gap: .6rem; flex-wrap: wrap; }
.btn[aria-pressed="true"] { background: var(--sage-deep); color: #fff; }
.habits { list-style: none; padding: 0; }
.habits li { margin: .5rem 0; }
.habits label { display: flex; gap: .6rem; align-items: flex-start; cursor: pointer; }
.habits input { width: 1.2rem; height: 1.2rem; margin-top: .3rem; accent-color: var(--sage-deep); }

.chat { background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius); padding: 1rem; min-height: 280px; max-height: 55vh; overflow-y: auto; display: flex; flex-direction: column; gap: .7rem; }
.msg { max-width: 85%; padding: .7rem 1rem; border-radius: 16px; white-space: pre-wrap; }
.msg.bot { background: var(--sage); align-self: flex-start; border-bottom-left-radius: 4px; }
.msg.me { background: var(--blue); align-self: flex-end; border-bottom-right-radius: 4px; }
.msg.card { background: #FFF4E5; border: 2px solid var(--warm); align-self: stretch; max-width: 100%; white-space: normal; }
.card-actions { display: flex; flex-wrap: wrap; gap: .6rem; align-items: center; }
.chat-form { display: flex; gap: .6rem; margin: 1rem 0 .4rem; align-items: flex-end; }
.chat-form textarea { flex: 1; resize: vertical; }

.helplines { max-width: 460px; margin: 1.2rem 0; }
.site-footer { text-align: center; padding: 1.5rem 1rem 2.5rem; border-top: 1px solid var(--line); background: var(--paper); font-size: .95rem; }
.site-footer nav { display: flex; flex-wrap: wrap; gap: .4rem 1.2rem; justify-content: center; margin-bottom: .6rem; }

@media (max-width: 720px) {
  .nav-toggle { display: inline-block; background: var(--sage); border: 0; border-radius: 999px; padding: .5rem 1rem; font: 800 1rem "Nunito", sans-serif; cursor: pointer; min-height: 44px; }
  .nav { display: none; flex-direction: column; width: 100%; }
  .nav.open { display: flex; }
  .msg { max-width: 94%; }
}
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  .bubble { transition: none; }
}
"""


# =====================================================================
# MODULE 7 of 9: BEHAVIOUR (JavaScript that runs in the browser)
# main.js = games + plan page.   chat.js = the chat.
# =====================================================================
MAIN_JS = r"""
/* Shared helpers, Awareness page, My Plan page. Plain JavaScript, no libraries. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const NAMES = { feeling: "Name that feeling", breath: "Breath bubble", worry: "Worry sorter" };

  let state = JSON.parse($("#state").textContent || "{}");

  async function save(patch) {            // sends only choices, never typed text
    state = { ...state, ...patch };
    try {
      await fetch("/api/answers", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch) });
    } catch (e) { /* the site still works without saving */ }
  }

  // mobile menu
  const toggle = $("#nav-toggle"), menu = $("#nav-menu");
  toggle.addEventListener("click", () => {
    toggle.setAttribute("aria-expanded", String(menu.classList.toggle("open")));
  });

  // ---------------- AWARENESS ----------------
  function initAwareness() {
    const tips = JSON.parse($("#tips").textContent);
    const done = new Set(state.done || []);

    function renderNoticed() {
      const parts = [];
      if (state.feeling) parts.push(`You said you feel ${state.feeling} right now, around ${state.intensity} out of 5.`);
      if (state.act !== undefined) parts.push(`Of 6 worries, you felt you could act on ${state.act} and let go of ${state.letgo}.`);
      const good = Object.entries(state.helped || {}).filter(([, v]) => v !== "no").map(([g]) => NAMES[g]);
      if (good.length) parts.push(`Helped at least a little: ${good.join(", ")}.`);
      $("#noticed").innerHTML = parts.length
        ? parts.map(p => `<p>${p}</p>`).join("")
        : "<p>Play a game above and a short summary will appear here.</p>";
    }

    function showAfter(game) {
      const g = $(`.game[data-game="${game}"]`);
      g.classList.add("is-done");
      $(".tick", g).hidden = false;
      $(".skip", g).hidden = true;
      $(".game-body", g).hidden = true;
      const after = $(".game-after", g);
      after.hidden = false;
      after.innerHTML = `<div class="tip-card"><strong>Tip to keep:</strong> ${tips[game]}</div>
        <p>Did that help?</p>
        <div class="row">
          <button class="btn ghost small help" data-v="yes" aria-pressed="false">Yes</button>
          <button class="btn ghost small help" data-v="little" aria-pressed="false">A little</button>
          <button class="btn ghost small help" data-v="no" aria-pressed="false">Not really</button>
        </div>`;
      const prev = (state.helped || {})[game];
      $$(".help", after).forEach(b => {
        b.setAttribute("aria-pressed", String(b.dataset.v === prev));
        b.addEventListener("click", () => {
          $$(".help", after).forEach(x => x.setAttribute("aria-pressed", String(x === b)));
          save({ helped: { ...(state.helped || {}), [game]: b.dataset.v } }).then(renderNoticed);
        });
      });
    }

    function finish(game) {
      done.add(game);
      save({ done: [...done] });
      showAfter(game);
      renderNoticed();
    }

    // Skip / open again
    $$(".skip").forEach(btn => btn.addEventListener("click", () => {
      const body = $(".game-body", btn.closest(".game"));
      body.hidden = !body.hidden;
      btn.textContent = body.hidden ? "Open again" : "Skip";
    }));

    // Game A: Name that feeling
    const range = $("#intensity");
    range.addEventListener("input", () => { $("#intensity-out").textContent = range.value; });
    $("#feeling-done").addEventListener("click", () => {
      const pick = $('input[name="feeling"]:checked');
      if (!pick) { $("#feeling-msg").textContent = "Pick the word that fits best, or skip this game."; return; }
      save({ feeling: pick.value, intensity: Number(range.value) });
      finish("feeling");
    });

    // Game B: Breath bubble (in 4s, hold 2s, out 6s, three times)
    const bubble = $("#bubble"), cue = $("#cue"), start = $("#breath-start");
    start.addEventListener("click", async () => {
      start.disabled = true;
      for (let i = 1; i <= 3; i++) {
        cue.textContent = `Breathe in... (${i} of 3)`;
        bubble.style.transitionDuration = "4s"; bubble.classList.add("big"); await sleep(4000);
        cue.textContent = "Hold gently"; await sleep(2000);
        cue.textContent = "Breathe out slowly...";
        bubble.style.transitionDuration = "6s"; bubble.classList.remove("big"); await sleep(6000);
      }
      cue.textContent = "Nice. Three slow breaths done.";
      await sleep(1200);
      start.disabled = false;
      finish("breath");
    });

    // Game C: Worry sorter (tap)
    const cards = $$(".worry");
    let sorted = 0, act = 0, letgo = 0;
    cards.forEach(card => $$("button", card).forEach(btn => btn.addEventListener("click", () => {
      if (card.dataset.sorted) return;
      card.dataset.sorted = btn.dataset.side;
      card.classList.add("sorted");
      $(".result", card).textContent = btn.dataset.side === "act" ? "I can act on it" : "Let it go";
      $$("button", card).forEach(x => { x.disabled = true; });
      sorted++;
      if (btn.dataset.side === "act") act++; else letgo++;
      if (sorted === cards.length) { save({ act, letgo }); finish("worry"); }
    })));

    // restore earlier progress if the student comes back to this page
    done.forEach(showAfter);
    renderNoticed();
  }

  // ---------------- MY PLAN ----------------
  function initPlan() {
    $("#offer-no").addEventListener("click", () => { $("#offer").hidden = true; $("#plan").hidden = false; });

    const range = $("#r-intensity");
    function compare() {
      const pick = $('input[name="recheck"]:checked');
      const out = $("#compare");
      $("#r-out").textContent = range.value;
      if (!pick) { out.textContent = ""; return; }
      if (!state.feeling) { out.textContent = `Right now you feel ${pick.value}. Notice it, and that is enough for today.`; return; }
      const before = state.intensity, now = Number(range.value);
      if (now < before) out.textContent = `Earlier it was ${before} out of 5, now ${now}. It feels a little lighter. Nice noticing.`;
      else if (now === before) out.textContent = `About the same as before (${now} out of 5). That is okay. Small steps still count.`;
      else out.textContent = `A bit stronger than before (${before} to ${now}). That is okay. The AI Helper and the Counsellor page are there if you want them.`;
    }
    range.addEventListener("input", compare);
    $$('input[name="recheck"]').forEach(r => r.addEventListener("change", compare));

    $$('input[name="habit"]').forEach(box => box.addEventListener("change", () => {
      if ($$('input[name="habit"]:checked').length > 3) {
        box.checked = false;
        $("#habit-msg").textContent = "Three is enough to start. Untick one to pick another.";
      } else { $("#habit-msg").textContent = ""; }
    }));

    $$(".fb").forEach(b => b.addEventListener("click", () => {
      $$(".fb").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
      $("#fb-thanks").textContent = "Thank you. Your answer is not saved anywhere.";
    }));

    $("#start-over").addEventListener("click", async () => {
      try { await fetch("/api/reset", { method: "POST" }); } catch (e) {}
      location.href = "/";
    });
  }

  const page = document.body.dataset.page;
  if (page === "awareness") initAwareness();
  if (page === "plan") initPlan();
})();
"""

CHAT_JS = r"""
/* Chat page. Keeps the conversation in memory only. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const chat = $("#chat"), form = $("#chat-form"), input = $("#chat-input");
  const history = [];   // {role, content}; lives only until the page is closed or refreshed

  function add(text, who) {
    const d = document.createElement("div");
    d.className = "msg " + who;
    d.textContent = text;
    chat.appendChild(d);
    chat.scrollTop = chat.scrollHeight;
    return d;
  }

  function showRiskCard() {
    const node = $("#risk-card").content.cloneNode(true);
    node.querySelector(".decline").addEventListener("click", e => {
      const card = e.target.closest(".card");
      card.querySelector(".card-actions").remove();
      add("That's okay. Tele-MANAS stays at the top of every page whenever you want it. I'm still here. What's on your mind?", "bot");
    });
    chat.appendChild(node);
    chat.scrollTop = chat.scrollHeight;
  }

  const post = (url, body) => fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
  }).then(r => r.json());

  form.addEventListener("submit", async e => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    add(text, "me");
    history.push({ role: "user", content: text });
    const typing = add("...", "bot");
    const send = form.querySelector("button"); send.disabled = true;

    try {
      // 1) fixed safety check runs first and shows the card straight away
      const checkP = post("/api/check", { text });
      // 2) the AI reply is requested at the same time
      const chatP = post("/api/chat", { messages: history });
      const check = await checkP;
      if (check.risky) showRiskCard();
      const res = await chatP;
      typing.remove();
      const reply = res.reply || "I couldn't reach the helper just now. Tele-MANAS 14416 (free, 24x7) is always there.";
      add(reply, "bot");
      if (res.reply) history.push({ role: "assistant", content: reply });
    } catch (err) {
      typing.remove();
      add("Something went wrong on my side. If things feel heavy, please call Tele-MANAS on 14416 (free, private, 24x7), or 112 in an emergency.", "bot");
    } finally {
      send.disabled = false; input.focus();
    }
  });
})();
"""

ASSETS = {
    "style.css": (CSS, "text/css"),
    "main.js": (MAIN_JS, "application/javascript"),
    "chat.js": (CHAT_JS, "application/javascript"),
}


# =====================================================================
# MODULE 8 of 9: THE WEBSITE ITSELF (pages and chat endpoints)
# =====================================================================
app = Flask(__name__, static_folder=None)
app.jinja_env.loader = DictLoader(TEMPLATES)      # pages come from MODULE 5
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("FLASK_ENV") == "production",
)
# Stops one visitor from spamming the AI (and your bill)
limiter = Limiter(get_remote_address, app=app, storage_uri="memory://")

GAMES = {"feeling", "breath", "worry"}
HELP_VALUES = {"yes", "little", "no"}


def answers() -> dict:
    return session.get("answers", {})


def show(template: str, name: str, **ctx):
    return render_template(template, page=name, answers=answers(), content=content, **ctx)


@app.get("/static/<path:filename>", endpoint="static")
def static_files(filename):
    if filename not in ASSETS:
        abort(404)
    body, mime = ASSETS[filename]
    return Response(body, mimetype=mime)


# ---------- the six pages ----------
@app.get("/")
def home():
    return show("home.html", "home")


@app.get("/awareness")
def awareness():
    return show("awareness.html", "awareness")


@app.get("/helper")
def helper():
    return show("helper.html", "helper", opening=build_opening(answers()), card_text=CARD_TEXT)


@app.get("/counsellor")
def counsellor():
    return show("counsellor.html", "counsellor")


@app.get("/plan")
def plan():
    return show("plan.html", "plan", skip_offer=bool(request.args.get("seen")))


@app.get("/about")
def about():
    return show("about.html", "about")


@app.errorhandler(404)
def not_found(_):
    return show("404.html", "404"), 404


# ---------- small behind-the-scenes endpoints ----------
@app.post("/api/answers")
def save_answers():
    """Keeps ONLY approved game choices. Typed text is never accepted or stored."""
    d = request.get_json(silent=True) or {}
    a = dict(answers())
    if d.get("feeling") in FEELINGS:
        a["feeling"] = d["feeling"]
    if isinstance(d.get("intensity"), int) and 1 <= d["intensity"] <= 5:
        a["intensity"] = d["intensity"]
    for key in ("act", "letgo"):
        v = d.get(key)
        if isinstance(v, int) and 0 <= v <= len(WORRIES):
            a[key] = v
    if isinstance(d.get("done"), list):
        a["done"] = [g for g in d["done"] if g in GAMES]
    if isinstance(d.get("helped"), dict):
        a["helped"] = {g: v for g, v in d["helped"].items() if g in GAMES and v in HELP_VALUES}
    session["answers"] = a
    return jsonify(ok=True)


@app.post("/api/reset")
def reset():
    session.clear()
    return jsonify(ok=True)


def _clean_messages(raw) -> list:
    msgs = []
    for m in (raw or [])[-12:]:
        if (isinstance(m, dict) and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), str) and m["content"].strip()):
            msgs.append({"role": m["role"], "content": m["content"][:1000]})
    while msgs and msgs[0]["role"] != "user":   # Claude needs the first message from the user
        msgs.pop(0)
    return msgs


@app.post("/api/check")
@limiter.limit("60/minute")
def check():
    """Instant safety check, so the counsellor card appears before the AI replies."""
    text = (request.get_json(silent=True) or {}).get("text", "")
    return jsonify(risky=is_risky(str(text)[:1000]))


@app.post("/api/chat")
@limiter.limit("20/minute")
def chat():
    msgs = _clean_messages((request.get_json(silent=True) or {}).get("messages"))
    if not msgs or msgs[-1]["role"] != "user":
        return jsonify(error="Nothing to answer."), 400
    recent_user = [m["content"] for m in msgs if m["role"] == "user"][-3:]
    risky = any(is_risky(t) for t in recent_user)
    reply = get_reply(msgs, answers(), build_opening(answers()), risky)
    return jsonify(reply=reply, risky=risky)


# =====================================================================
# MODULE 9 of 9: START AND SELF-TEST
# =====================================================================
def run_tests():
    """Run with:  python app.py test     (no API key needed)"""
    global _client
    _client = None
    os.environ["ANTHROPIC_API_KEY"] = ""   # tests must NEVER call the real AI (or cost money)
    risky = ["I want to die", "i dont want to be here anymore", "I'm tired of everything",
             "mar jana chahti hu", "I CAN'T do this anymore!", "thinking of self-harm",
             "jeena nahi chahta"]
    safe = ["I have an exam tomorrow", "my friend ignored me", "just let me vent",
            "tired after practice"]
    for t in risky:
        assert is_risky(t), "should flag: " + t
    for t in safe:
        assert not is_risky(t), "should NOT flag: " + t

    c = app.test_client()
    for path in ["/", "/awareness", "/helper", "/counsellor", "/plan", "/plan?seen=1",
                 "/about", "/static/style.css", "/static/main.js", "/static/chat.js"]:
        assert c.get(path).status_code == 200, "page failed: " + path
    assert c.get("/nope").status_code == 404

    c.post("/api/answers", json={"feeling": "anxious", "intensity": 4, "act": 3, "letgo": 3,
                                 "done": ["feeling", "hack"], "freetext": "ignored"})
    page = c.get("/helper").get_data(as_text=True)
    assert "anxious" in page and "freetext" not in page

    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "I want to die"}]}).get_json()
    assert r["risky"] and "14416" in r["reply"]
    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]}).get_json()
    assert not r["risky"] and "14416" in r["reply"]   # (with no key, the kind fallback is used)
    assert c.post("/api/check", json={"text": "kill myself"}).get_json()["risky"]
    c.post("/api/reset")
    assert "anxious" not in c.get("/helper").get_data(as_text=True)
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        run_tests()
    else:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("NOTE: no ANTHROPIC_API_KEY found. The site will run, but the chat will "
                  "show the kind fallback message instead of Claude's replies.")
        app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
