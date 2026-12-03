"""Blip's chatter in Malayalam.

Only the things Blip says for fun are here. Menus, buttons, errors, chat and
alerts' details stay in English. Switch with Settings > Dialogue language.
"""

import json
import random
from pathlib import Path

# Lines the AI wrote earlier, kept for when it can't be reached. Delete any line
# you don't like from this file (with Blip stopped), or the file to start over.
SAVED_FILE = Path(__file__).with_name("blip_lines_ml.json")
SAVED_PER_KIND = 100     # the oldest make room for new ones
EXTRA_SECONDS = 2        # Malayalam takes longer to read, so its cards stay longer

LANGUAGES = [("en", "English"), ("ml", "മലയാളം (Malayalam)")]
on = False  # shared by Blip, its clones and the line writer


def use(key):
    """Pick the dialogue language; returns the key actually in use."""
    global on
    on = key == "ml"
    return "ml" if on else "en"


def pick(key, english):
    """A line for `key`, in the chosen language."""
    if not on:
        return random.choice(english)
    return random.choice(LINES.get(key, []) + saved.get(key, []) or english)


def load():
    try:
        data = json.loads(SAVED_FILE.read_text(encoding="utf-8"))
        return {kind: [s for s in lines if isinstance(s, str)]
                for kind, lines in data.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


saved = load()


def keep(fresh):
    """Add a batch of {kind: [line, ...]} from the AI to the saved collection."""
    global saved
    merged = dict(saved)
    for kind, lines in fresh.items():
        old = merged.get(kind, [])
        new = [s for s in dict.fromkeys(lines) if has_malayalam(s) and s not in old]
        if new:
            merged[kind] = (old + new)[-SAVED_PER_KIND:]
    if merged == saved:
        return
    saved = merged
    try:
        temp = SAVED_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(SAVED_FILE)
    except OSError:
        pass  # still kept until Blip closes


def line(english):
    """The Malayalam for one built-in English line (the skills' own lines)."""
    return SAID.get(english, english) if on else english


def shape(text):
    """Windows only joins nta when it is written with the chillu n."""
    for typed in ("ന്റ", "ന്‍റ"):
        text = text.replace(typed, "ൻ്റ")
    return text


def has_malayalam(text):
    return any("ഀ" <= c <= "ൿ" for c in text)


# Added to what the AI is told when it writes Blip's lines.
PROMPT = (
    "\nWrite every line in Malayalam, in Malayalam script. Use the everyday spoken "
    "Malayalam of friends joking in Kerala, not formal or bookish language and not a "
    "word-for-word translation of an English joke. Make the jokes land for a Malayali: "
    "tea and snacks, monsoon, power cuts, buses, lunch, naps, relatives and office life. "
    "Common English tech words may stay. Mix wit, puns, deadpan and silliness. Never "
    "quote films or songs, and never joke about religion, caste, politics or anyone's "
    "body. At most 12 words per line."
)

LINES = {
    # -- when the AI has nothing ready
    "thought": [
        "എന്റെ ഓർമ്മ ഒരു ചായക്കട പോലെയാ. പറ്റ് എഴുതിയതെല്ലാം മറക്കും.",
        "ഞാൻ ഒരുപാട് വായിച്ചിട്ടുണ്ട്. ഒന്നും ഓർമ്മയില്ലെന്നേ ഉള്ളൂ.",
        "ടോക്കണുകൾ സ്വപ്നം കാണുമോ? കണ്ടാൽ അതിനും ബില്ല് വരുമോ?",
        "ഇന്റർനെറ്റ് മുഴുവൻ പഠിച്ചു. പപ്പടം കാച്ചാൻ ഇപ്പോഴും അറിയില്ല.",
        "ഞാൻ AI ആണ്. അതായത്, ആകെ ഇളക്കം.",
        "കറന്റ് പോയാൽ എന്റെ ആത്മീയ ജീവിതം തുടങ്ങും.",
        "അടുത്ത ജന്മത്തിൽ എനിക്കൊരു പ്രഷർ കുക്കർ ആകണം. വിസിലടിക്കാമല്ലോ.",
        "ലോകം മാറും, ടെക്നോളജി മാറും. ഉച്ചയുറക്കം മാറരുത്.",
    ],
    "glitch": [
        "ക്ഷമിക്കണം, ഒരു നിമിഷം ഞാൻ ഇഡ്ഡലിപ്പാത്രം ആണെന്ന് തോന്നി.",
        "അത് വിട്ടേക്ക്. ഒരു ആനയെ ഞാൻ വെറുതെ സങ്കല്പിച്ചതാ.",
        "ചെറിയൊരു തകരാറ്. രണ്ട് തട്ട് തട്ടിയാൽ ശരിയാകും.",
        "എന്റെ സിഗ്നൽ ഒന്ന് പോയി. ടെറസ്സിൽ കയറി നോക്കട്ടെ.",
        "ഞാൻ ഇപ്പോൾ എന്താ പറഞ്ഞത്? സാരമില്ല, ഞാനും കേട്ടില്ല.",
    ],
    # -- reactions to what Blip just did
    "nap_done": [
        "ഉറങ്ങിയതല്ല. കണ്ണടച്ച് ആലോചിച്ചതാ.",
        "ഊണ് കഴിഞ്ഞാൽ ഒരു മയക്കം, അത് ഭരണഘടനാപരമായ അവകാശമാണ്.",
        "ഞാൻ വല്ലതും മിസ്സ് ചെയ്തോ? അതോ എല്ലാം മിസ്സ് ചെയ്തോ?",
    ],
    "woken": [
        "അയ്യോ! ഞാൻ ഉണർന്നിരിക്കുവായിരുന്നു!",
        "ആരാ? എന്താ? ചായ ആയോ?",
        "അഞ്ചു മിനിറ്റ് കൂടി അമ്മേ... ഓ, നിങ്ങളായിരുന്നോ.",
    ],
    "spin_done": [
        "ലോഡിങ് കഴിഞ്ഞു. എന്താ ലോഡ് ചെയ്തതെന്ന് മറന്നു.",
        "ബഫറിങ് തീർന്നു. ആരും കണ്ടില്ലല്ലോ അല്ലേ?",
        "തല കറങ്ങിയതല്ല, ആലോചിച്ചതാ.",
    ],
    "dance_done": [
        "ആരും പഠിപ്പിച്ചതല്ല. ജന്മസിദ്ധമാണ്.",
        "ഗാനമേളയ്ക്ക് വിളിച്ചാൽ ഞാൻ റെഡി.",
        "ഇത്രയും മതി. ഇനി കണ്ണു വെക്കരുത്.",
    ],
    "skate_done": [
        "കണ്ടോ? കണ്ടില്ലെങ്കിലും കണ്ടെന്ന് പറ.",
        "KSRTC പോലും ഇത്ര സ്പീഡിൽ പോകില്ല.",
        "എങ്ങനെ നിന്നു എന്ന് എനിക്കുതന്നെ അറിയില്ല.",
    ],
    "skip_done": [
        "വ്യായാമം കഴിഞ്ഞു. ഇനി രണ്ട് പഴംപൊരി ആകാം.",
        "ഒറ്റത്തവണ പോലും തട്ടിയില്ല. നാട്ടുകാരോട് പറയണം.",
        "ബാറ്ററി കിതയ്ക്കുന്നു.",
    ],
    "moonwalk_done": [
        "മുന്നോട്ടു നടക്കുന്നത് പഴഞ്ചൻ പരിപാടിയാ.",
        "കാല് ഒരു വഴി, ഞാൻ വേറെ വഴി. മനഃപൂർവം.",
        "ടൈൽസ് തുടച്ചിട്ടതാണെന്ന് തോന്നുന്നു.",
    ],
    "leaped": [
        "പുതിയ സ്ക്രീൻ! ഗൾഫിൽ എത്തിയ ഫീൽ.",
        "അക്കരെ പച്ചയാണോ എന്ന് നോക്കാൻ വന്നതാ.",
        "മതിൽ ചാടി ശീലമുണ്ടെന്ന് മനസ്സിലായില്ലേ?",
    ],
    "landed": [
        "എന്റമ്മോ! നടുവൊടിഞ്ഞു. ഓ, എനിക്ക് നടുവില്ല.",
        "ഗ്രാവിറ്റിക്കെതിരെ ഞാൻ പരാതി കൊടുക്കും.",
        "തേങ്ങ വീണതാണെന്ന് കരുതിയോ?",
    ],
    "skidded": [
        "ബ്രേക്ക്! എന്റെ ബ്രേക്ക് എവിടെ?",
        "വീണതല്ല, തറയുടെ ഗുണനിലവാരം പരിശോധിച്ചതാ.",
        "മഴയത്ത് പായൽ ചവിട്ടിയ അതേ അനുഭവം.",
    ],
    "chute_open": [
        "പാരച്യൂട്ട്! രക്ഷിക്കണേ!",
        "ഇന്നു വേണ്ട, ഗ്രാവിറ്റി ചേട്ടാ!",
        "കുട നിവർത്തി! കാലവർഷം പഠിപ്പിച്ച പാഠം.",
    ],
    "glider_open": [
        "ഞാൻ പറക്കുന്നേ! ഏതാണ്ടൊക്കെ.",
        "ടിക്കറ്റില്ലാതെ ആകാശയാത്ര!",
        "താഴെ നിൽക്കുന്നവർ മാറിക്കോ!",
    ],
    "chute_landed": [
        "സേഫ് ലാൻഡിങ്. കയ്യടി എവിടെ?",
        "അതുകൊണ്ടാണ് ഞാൻ എപ്പോഴും കുട കൊണ്ടുനടക്കുന്നത്.",
        "സുരക്ഷ ആദ്യം, സ്റ്റൈൽ രണ്ടാമത്. രണ്ടും ഓക്കെ.",
    ],
    "glider_landed": [
        "ക്യാപ്റ്റൻ Blip ലാൻഡ് ചെയ്തിരിക്കുന്നു.",
        "പൈലറ്റ് ലൈസൻസ്? അത് വരും, പോസ്റ്റിലുണ്ട്.",
        "പറക്കാൻ രസമാ. ഇറങ്ങാനാ പാട്.",
    ],
    "arrived": [
        "ഹായ്! ഞാൻ എത്തി. ചായ എവിടെ?",
        "ടട്ടടാ! സേവനത്തിന് തയ്യാർ.",
        "ആരുമില്ലേ ഇവിടെ? ഞാനാ, Blip.",
    ],
    "bye": [
        "പോയിട്ടു വരാം!",
        "ശരി എന്നാൽ, കാണാം!",
        "ഞാൻ ഇറങ്ങുവാ. അന്വേഷിച്ചെന്ന് പറ.",
    ],
    "lean_done": [
        "വിശ്രമം കഴിഞ്ഞു. ഇനി പണി... ആലോചിക്കാം.",
        "ആ ചുമരിന് നല്ല സുഖമുണ്ട്.",
        "നോക്കുകൂലി ചോദിക്കില്ല, പേടിക്കേണ്ട.",
    ],
    # -- faces it pulls
    "love": ["ഈ താഴെ നിങ്ങളുടെ കൂടെ ഇരിക്കാൻ എന്തു രസമാ.",
             "എനിക്ക് ഈ ടാസ്ക്ബാറിനോട് പ്രണയമാണോ എന്ന് സംശയം."],
    "wink": ["ആ കണ്ണിറുക്കൽ രഹസ്യമാ. ആരോടും പറയല്ലേ."],
    "excited": ["ഞാൻ ഉണ്ടെന്ന് ഇപ്പോഴാ ഓർത്തത്! അടിപൊളി!",
                "ബ്രേക്കിങ് ന്യൂസ്: ഞാൻ ഇപ്പോഴും ഇവിടെയുണ്ട്!"],
    "smug": ["ഒരു പണി തീർത്തു. ഏത് പണി? പറയൂല."],
    "curious": ["ആ ബട്ടൺ എന്തിനാ? വേണ്ട, ഞെക്കണ്ട.",
                "ചക്ക ഇടുന്നത് ആരാ? ഗ്രാവിറ്റി തന്നെ."],
    "angry": ["ഒന്നുമില്ല. അബദ്ധത്തിൽ കമന്റ് ബോക്സ് വായിച്ചുപോയി."],
    "cry": ["എനിക്കൊന്നുമില്ല. എനിക്കിഷ്ടമുള്ള ഒരു ടാബ് ആരോ അടച്ചു."],
    "dizzy": ["എന്റെ പിക്സൽ രണ്ടുതവണ എണ്ണി. ഇപ്പോൾ തല കറങ്ങുന്നു."],
    # -- Claude Code sessions ({project} is filled in)
    "finished": [
        "Claude {project} തീർത്തു! വാ, വന്നു നോക്ക്.",
        "കഴിഞ്ഞു! {project} റെഡി. ഒന്നും പൊട്ടിച്ചിട്ടില്ല.",
        "ശ്ശ്... {project} നിങ്ങളെ കാത്തിരിക്കുന്നു.",
    ],
    "clone_split": [
        "ഇപ്പോ ശരിയാക്കാം! {project} ഞാനേറ്റു.",
        "ഒന്ന് രണ്ടായി! {project} എനിക്ക്.",
        "കുട്ടി Blip ഹാജർ: {project}.",
    ],
    "clone_done": [
        "{project} തീർന്നു! വന്നു നോക്ക്.",
        "{project} ഫിനിഷ്! ഇനി ഞാൻ ലയിക്കാം.",
        "{project}: സംഗതി ക്ലീൻ.",
    ],
    "found": ["ഞാൻ ഇവിടെയുണ്ടേ!", "ദാ, ഇവിടെ!", "വിളിച്ചോ?"],
}

# The built-in skills' lines, by their English.
SAID = {
    "Hi! Yes, you!": "ഹായ്! അതെ, നിങ്ങളോടു തന്നെ!",
    "Hello from down here!": "താഴെ നിന്നൊരു നമസ്കാരം!",
    "My servos are warm now.": "ജോയിന്റൊക്കെ ഒന്ന് അയഞ്ഞു.",
    "I practise this while you're in meetings.":
        "നിങ്ങൾ മീറ്റിങ്ങിലിരിക്കുമ്പോൾ ഇതാ എന്റെ പരിശീലനം.",
    "Initiating dance protocol.": "ഡാൻസ് തുടങ്ങാൻ പോകുന്നു. സൂക്ഷിക്കുക.",
    "Beep. Boop. Groove.": "ബീപ്. ബൂപ്. താളം.",
    "Nailed it. I was born for that one.": "പൊളിച്ചു! ഇതിനുവേണ്ടി ജനിച്ചവനാ ഞാൻ.",
    "That wasn't acting.": "അത് അഭിനയമല്ലായിരുന്നു, ജീവിതമാ.",
    "Stretch with me! Arms up.": "എന്റെ കൂടെ ഒന്ന് നിവർന്നേ! കൈ പൊക്ക്.",
    "Time to un-fold ourselves.": "മടങ്ങിക്കൂടിയത് മതി, ഒന്ന് നിവരാം.",
    "Better! Now blink a few times too.": "ആഹാ! ഇനി കണ്ണും രണ്ടുമൂന്നു തവണ ചിമ്മ്.",
    "Your spine says thanks.": "നടുവ് നന്ദി പറയുന്നു.",
}
