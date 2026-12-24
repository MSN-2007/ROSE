"""
core/hinglish.py — Hindi and Hinglish, in Devanagari or English letters.

People write the same word many ways (mausam, mosam, मौसम). A small word list maps
them all to one spelling, to Devanagari for the voice, and to the English word that
ROSE's tool matching already knows. No model is involved, so it takes no time.
"""
from __future__ import annotations

import re
import unicodedata

# Devanagari | spellings in English letters, the usual one first | English meaning, used to find tools.
# A * marks spellings that are also English words. They never decide that a sentence is Hinglish.
_WORDS = """
है|hai he*|
हैं|hain|
हूँ|hoon hun hu|
हो|ho*|
था|tha|
थी|thi|
थे|the*|
क्या|kya kyaa|what
कैसा|kaisa kesa|
कैसे|kaise kese|how
कैसी|kaisi kesi|
कौन|kaun kon|who
कौनसा|kaunsa konsa|which
कहाँ|kahan kaha kidhar|where
कब|kab|when
क्यों|kyon kyu kyun kyo|why
कितना|kitna|
कितनी|kitni|
कितने|kitne|
मैं|main* mai|
मुझे|mujhe muje mujhko|
मेरा|mera|my
मेरी|meri|my
मेरे|mere*|my
हम|hum* ham*|
हमने|humne hamne|
तुम|tum|
आप|aap ap*|
आपका|aapka apka|
आपको|aapko apko|
इसे|ise isko|
इसका|iska|
उसे|use* usko|
यह|yeh ye* yah*|
वह|woh wo* voh|
इस|is*|
उस|us*|
का|ka|
की|ki|
के|ke|
को|ko|
में|mein me* mei|
से|se*|
पर|par* pe*|
पे|pe*|
और|aur or* aor|
या|ya*|
तो|to* toh|
ना|na*|
नहीं|nahi nahin nai nhi|
मत|mat*|
भी|bhi|
एक|ek|
कुछ|kuch kuchh|
सब|sab*|
सारे|saare sare|
सारी|saari sari*|
बहुत|bahut bohot bahot|
थोड़ा|thoda thodi thode thora|
मैंने|maine* mene|
किया|kiya|
गया|gaya gya|
गई|gayi gai|
गए|gaye|
लो|lo*|
लिया|liya|
दी|di*|
सकते|sakte sakta sakti|
होता|hota hoti hote|
अपना|apna apni apne|my
साथ|saath|
लिए|liye liey|
तक|tak|
बाद|baad|
कोई|koi|
लेकिन|lekin|
क्योंकि|kyunki kyonki|
जाओ|jao jaao jana|
जाऊँ|jaun jaaun|
दूंगा|dunga doonga dungi|
लगाओ|lagao laga lagana lagaao|play
रखो|rakho rakh rakhna|
निकालो|nikalo nikal|
पूछो|poocho puchho pucho|
छाता|chhata chata|umbrella
फ्लाइट|flight*|flight
गेट|gate*|gate
नमस्ते|namaste namaskar|
धन्यवाद|dhanyavad shukriya|
ज़रा|zara jara|
करो|karo kro kariye kijiye karna karde kardo kardijiye|
कर|kar kr|
करके|karke|
दो|do*|
देना|dena|
दे|de*|
दिया|diya|
दीजिए|dijiye dijie|
रहा|raha rha|
रही|rahi rhi|
रहे|rahe rhe|
हुआ|hua|
हुई|hui|
होगा|hoga|
होगी|hogi|
चाहिए|chahiye chaiye chahie|
वाला|wala|
वाली|wali|
वाले|wale*|
ठीक|theek thik|fix
अच्छा|accha acha achha|
हाँ|haan han*|
जी|ji|
यार|yaar yar|
भाई|bhai|
दोस्त|dost|
अभी|abhi|now
अब|ab|now
जल्दी|jaldi|
फिर|phir fir*|
कल|kal|tomorrow yesterday
आज|aaj aj|today
परसों|parso parson* parsoo|
रोज़|roz roj rojana|every daily
हर|har|every
सोमवार|somvar somvaar somwar|monday
मंगलवार|mangalvar mangalvaar mangalwar|tuesday
बुधवार|budhvar budhvaar budhwar|wednesday
गुरुवार|guruvar guruvaar guruwar|thursday
शुक्रवार|shukravar shukravaar shukrawar|friday
शनिवार|shanivar shanivaar shaniwar|saturday
रविवार|ravivar ravivaar raviwar itvaar itwar|sunday
सुबह|subah subha|morning
शाम|shaam sham*|evening
रात|raat rat*|evening
दोपहर|dopahar dophar|
दिन|din*|day
हफ़्ते|hafte hafta|week
महीने|mahine mahina|month
पिछले|pichle pichhle|last previous
पिछली|pichli pichhli|last previous
पहले|pehle pahle|before
बजे|baje bje|alarm
मिनट|minute* minat|
घंटे|ghante ghanta|
समय|samay|time
वक़्त|waqt vakt|time
तारीख़|tarikh tareekh|date
मौसम|mausam mosam mausum|weather
बारिश|baarish barish|rain
गर्मी|garmi|hot weather heating
गरम|garam|hot heating
ठंड|thand thandi thanda|cold weather
धूप|dhoop dhup|sunny
याद|yaad yad|remind remember
दिलाना|dilana dilao dila dilaana|remind reminder
दिलाओ|dilao|remind reminder
जगाना|jagana jaga jagao jagaana uthana|alarm reminder
भूल|bhool bhul|forget
भूलना|bhoolna bhulna|forget
संदेश|sandesh|message
भेजो|bhejo bhej bhejna bheja|send message
बोलो|bolo bol bolna|tell
बताओ|batao bata batana bataiye btao|tell
कहो|kaho keh|tell
सुनाओ|sunao suna sunaao sunana|play tell
चलाओ|chalao chala chalana chalaao|play run
चालू|chalu chaloo|on
बजाओ|bajao baja bajana|play
गाना|gaana gana|song music play
गाने|gaane gane|song music play
खोलो|kholo khol kholna|open
बंद|band* bandh|off
बत्ती|batti battiyan|light
पंखा|pankha|fan
कमरे|kamre kamra|room
दरवाज़ा|darwaza darvaza darwaja|door lock
ताला|taala tala|lock door
घर|ghar|home
बढ़ाओ|badhao badha badhaao|up
घटाओ|ghatao ghata|down
कम|kam*|down
ज़्यादा|zyada jyada zyaada|up
तेज़|tez tej|up fast
धीरे|dheere dhire|down slow
ऊपर|upar uper|up
नीचे|neeche niche*|down
आवाज़|awaaz awaz aawaz avaj|volume
बनाओ|banao bana banaao banado banaiye banana* banani banwa|build make create
लिखो|likho likh likhna likhao|write
पढ़ो|padho padhna parho|read
पढ़|padh parh|read
पढ़कर|padhkar padhke|read
देखो|dekho dekh dekhna|look see
दिखाओ|dikhao dikha dikhana dikhaao|show look
ढूंढो|dhoondo dhundo dhoond dhund dhundho dhoondh|find search
खोजो|khojo khoj|search find
हटाओ|hatao hata hataao|delete remove
मिटाओ|mitao mita|delete remove
साफ़|saaf saf|clean organize
सुधारो|sudharo sudhar|fix
चल|chal chalta chalti|run
समझाओ|samjhao samjha samjhaao samjhana|explain
सीखो|seekho sikho|learn
सीखना|seekhna sikhna|learn
सिखाओ|sikhao sikha|teach
सवाल|sawaal sawal|question quiz
जवाब|jawab jawaab|answer
तुलना|tulna|compare
सबसे|sabse|best
सस्ता|sasta|price compare
सस्ती|sasti|price compare
ख़रीदना|kharidna khareedna kharido kharid|buy
चीज़|cheez chij|
तस्वीर|tasveer tasvir|image picture
फ़ोटो|photo* foto|image picture
ख़बर|khabar khabrein khabren khabar|news
समाचार|samachar|news
काम|kaam|work
मदद|madad|help
नाम|naam|name
पता|pata*|find address
दाम|daam|price
पैसे|paise paisa|price
टिकट|ticket* tikat|ticket flight
उड़ान|udaan udan|flight
किताब|kitaab kitab|document
कहानी|kahani|story
दस्तावेज़|dastavez dastavej|document
मीटिंग|meeting*|meeting calendar
कैलेंडर|calendar*|calendar
मैसेज|message* msg|message send
ईमेल|email*|email
मेल|mail*|email
कैलकुलेटर|calculator*|calculate code app build
वेबसाइट|website*|website code build
प्रोग्राम|program*|program code
कोड|code*|code
ऐप|app*|app
एप|app*|app
फ़ाइल|file*|file
फोल्डर|folder*|folder
लाइट|light*|light
फैन|fan*|fan
एसी|ac* esi|thermostat
वॉल्यूम|volume*|volume
ब्राइटनेस|brightness*|brightness
स्क्रीन|screen*|screen
म्यूट|mute*|mute
म्यूज़िक|music*|music
वीडियो|video*|video
अलार्म|alarm*|alarm reminder
रिमाइंडर|reminder*|reminder
टाइमर|timer*|timer
टाइम|time*|time
डेट|date*|date
न्यूज़|news*|news
ओपन|open*|open
ऑन|on*|on
ऑफ|off*|off
सेट|set*|
परसेंट|percent* pratishat|
प्रतिशत|pratishat|
प्लीज़|please*|
डिलीट|delete*|delete
सर्च|search*|search
डाउनलोड|download*|file
डेस्कटॉप|desktop*|desktop
कंप्यूटर|computer*|computer
लैपटॉप|laptop*|computer
बैटरी|battery*|battery
फ़ोन|phone*|phone
रोज|rose*|
यूट्यूब|youtube*|youtube video
स्पॉटिफाई|spotify*|music
स्पॉटिफ़ाई|spotify*|music
क्रोम|chrome*|browser
व्हाट्सएप|whatsapp*|whatsapp message
व्हाट्सऐप|whatsapp*|whatsapp message
गूगल|google*|google
नोटपैड|notepad*|
अप्रूव|approve*|
रिजेक्ट|reject*|
कैंसल|cancel*|
"""

# Words that never turn up in English sentences or song titles by chance, so one is enough.
_CERTAIN = set("karo kar hai hain mujhe kya kholo batao banao nahi kaise kaisa kaisi chalao bajao bhejo likho dikhao sunao badhao ghatao "
               "hatao jao lagao chahiye dijiye hoon gaya raha rahi kiya kitne kitna kyon kahan dilana dhoondo samjhao namaste dhanyavad".split())

# Forms whose Devanagari differs from the first word in their row above.
_FORMS = {
    "karna": "करना", "kardo": "कर दो", "karde": "कर दे", "kariye": "करिए", "kijiye": "कीजिए", "bana": "बना", "banana": "बनाना",
    "banani": "बनानी", "bata": "बता", "batana": "बताना", "bol": "बोल", "bolna": "बोलना", "bhej": "भेज", "bhejna": "भेजना",
    "khol": "खोल", "kholna": "खोलना", "chala": "चला", "baja": "बजा", "dila": "दिला", "likh": "लिख", "likhna": "लिखना",
    "dekh": "देख", "dekhna": "देखना", "dikha": "दिखा", "hata": "हटा", "suna": "सुना", "thanda": "ठंडा", "thandi": "ठंडी",
    "badha": "बढ़ा", "ghata": "घटा", "samjha": "समझा", "chalta": "चलता", "chalti": "चलती", "hafta": "हफ़्ता", "mahina": "महीना",
    "thodi": "थोड़ी", "thode": "थोड़े", "sakta": "सकता", "sakti": "सकती", "hoti": "होती", "hote": "होते", "apni": "अपनी",
    "apne": "अपने", "shukriya": "शुक्रिया", "namaskar": "नमस्कार", "samjhana": "समझाना", "pratishat": "प्रतिशत", "tala": "ताला",
    "uthana": "उठाना", "rojana": "रोज़ाना", "banwa": "बनवा", "likhao": "लिखाओ", "mujhko": "मुझको", "kidhar": "किधर",
    "isko": "इसको", "usko": "उसको", "ghanta": "घंटा", "kharido": "ख़रीदो", "badhado": "बढ़ा दो", "bajana": "बजाना",
    "chalana": "चलाना", "dikhana": "दिखाना", "lagana": "लगाना", "laga": "लगा", "rakhna": "रखना", "rakh": "रख", "jana": "जाना",
    "khul": "खुल", "sunna": "सुनना", "dhundo": "ढूंढो", "dhund": "ढूंढ", "khoj": "खोज", "mita": "मिटा", "jaga": "जगा",
    "sikha": "सिखा", "bhool": "भूल", "padhkar": "पढ़कर",
}

_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_TOKEN = re.compile(r"[\u0900-\u097f]+|[a-z]+|\d+|%")
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def _plain(word: str) -> str:
    """Devanagari without the marks people and speech models leave out: nukta, and ँ written as ं."""
    word = unicodedata.normalize("NFD", word).replace("\u093c", "").replace("\u0901", "\u0902")
    return unicodedata.normalize("NFC", word)


def _sound(word: str) -> str:
    """One key for different English spellings of the same Hindi word."""
    for a, b in (("aa", "a"), ("ee", "i"), ("oo", "u"), ("w", "v"), ("ph", "f"), ("z", "j"), ("au", "o"), ("ai", "e"), ("ei", "e")):
        word = word.replace(a, b)
    return re.sub(r"(.)\1", r"\1", word)


_meaning: dict[str, set[str]] = {}      # usual spelling → English words
_native: dict[str, str] = {}            # usual spelling → Devanagari
_from_native: dict[str, str] = {}       # Devanagari → usual spelling
_from_exact: dict[str, str] = {}        # any listed spelling → usual spelling
_from_sound: dict[str, str] = {}        # its sound → usual spelling
_shared: set[str] = set()               # spellings that are also English words
_spelled: dict[str, str] = {}           # any listed spelling → Devanagari

for _line in _WORDS.strip().splitlines():
    _hindi, _spellings, _english = _line.split("|")
    _all = [s.rstrip("*") for s in _spellings.split()]
    _shared.update(s.rstrip("*") for s in _spellings.split() if s.endswith("*"))
    _meaning.setdefault(_all[0], set()).update(_english.split())
    _native.setdefault(_all[0], _hindi)
    _from_native.setdefault(_plain(_hindi), _all[0])
    for _s, _starred in zip(_all, _spellings.split()):
        _from_exact.setdefault(_s, _all[0])
        _spelled.setdefault(_s, _hindi)
        if len(_s) > 3 and not _starred.endswith("*"):
            _from_sound.setdefault(_sound(_s), _all[0])

for _s, _hindi in _FORMS.items():
    if _s in _from_exact:
        _from_native.setdefault(_plain(_hindi), _from_exact[_s])


def known(word: str) -> str | None:
    """The usual spelling of a Hindi word, or None."""
    if _DEVANAGARI.search(word):
        return _from_native.get(_plain(word))
    return _from_exact.get(word) or (_from_sound.get(_sound(word)) if len(word) > 3 else None)


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(unicodedata.normalize("NFC", text).translate(_DIGITS).lower())


def in_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI.search(text))


def is_hindi(text: str) -> bool:
    """Whether this is Hindi or Hinglish. One Hindi word in an English sentence, such as a song title, is not enough."""
    if in_devanagari(text):
        return True
    words = [w for w in _tokens(text) if w.isalpha()]
    sure = {w for w in words if w not in _shared and w in _from_exact}
    close = {w for w in words if w not in _shared and w not in _from_exact and known(w)}
    if not sure:
        return False
    if any(_from_exact[w] in _CERTAIN for w in sure):
        return True
    return len(sure) + len(close) >= max(2, len(words) / 5) or len(words) <= 2


def meaning(text: str) -> str:
    """English words for the Hindi ones, so tools and skills can be matched. Empty for plain English."""
    if not is_hindi(text):
        return ""
    found: set[str] = set()
    for word in _tokens(text):
        if usual := known(word):
            found |= _meaning[usual]
    return " ".join(sorted(found))


def usual(text: str) -> str:
    """The sentence in one spelling: known words in their usual English letters, the rest as it was."""
    return " ".join(known(w) or w for w in _tokens(text))


def for_voice(text: str) -> str:
    """Hindi words in Devanagari, which a Hindi voice needs. English words stay as they are."""
    if not is_hindi(text):
        return text

    def swap(m: re.Match[str]) -> str:
        word = m.group().lower()
        found = known(word)
        if found is None or (word in _shared and _meaning[found] and word == found):
            return m.group()           # an English word, such as "light" or "time"
        return _FORMS.get(word) or _spelled.get(word) or _native[found]

    return re.sub(r"[A-Za-z]+", swap, text)


def reply_rule(text: str) -> str:
    """What to tell the model about the language of its answer. Empty for other languages."""
    if not is_hindi(text):
        return ""
    how = ("Hindi in Devanagari script, keeping common English words as people say them" if in_devanagari(text)
           else "Hinglish: everyday Hindi in English letters, mixed with English the way the user does. No Devanagari")
    return (f"[LANGUAGE FOR THIS REPLY]\nThe user wrote in {'Hindi' if in_devanagari(text) else 'Hinglish'}. Answer in {how}. "
            "Keep it short and natural. Do not ask which language to use. "
            "Write tool arguments in English letters: search queries, city names, app names and file names.\n")
