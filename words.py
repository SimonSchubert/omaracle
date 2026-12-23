"""The words Omaracle itself understands and says, in every language it is translated to.

The dictation app doesn't always tell the language, so all of them count at once: no word may be a yes in one and a no in another.
"""

# What allows, and what refuses or stops: how people say it, and what the buttons are called.
ANSWERS = {
  "de": ("ja|jep|klar|na klar|genau|gern|gerne|passt|mach das|mach es|mach|mach mal|erlauben|in ordnung",
         "nein|nee|nicht|stopp|hör auf|abbrechen|abbruch|lass es|lass das|lieber nicht"),
  "fr": ("oui|ouais|d'accord|bien sûr|vas y|allez y|autoriser|autorise|j'autorise|c'est bon|fais le",
         "non|arrêter|arrête|arrêtez|annuler|annule|ne fais pas ça|surtout pas"),
  "es": ("sí|si|vale|claro|permitir|permítelo|adelante|por supuesto|de acuerdo|hazlo|dale",
         "no|detener|detente|para|cancelar|cancela|no lo hagas|mejor no|alto"),
  "it": ("sì|certo|va bene|d'accordo|consenti|procedi|volentieri|fallo",
         "no|ferma|fermati|annulla|basta|non farlo|meglio di no"),
  "pt": ("sim|pode|pode ser|claro|permitir|com certeza|está bem|tá bom|faça isso",
         "não|parar|pare|para|cancelar|cancele|não faça isso|melhor não"),
  "ro": ("da|sigur|bine|desigur|bineînțeles|permite|permit|în regulă|e în regulă|fă asta",
         "nu|oprește|opreşte|oprește te|stai|anulează|renunță|mai bine nu"),
  "nl": ("ja|graag|prima|natuurlijk|toestaan|sta toe|doe maar|doe het|is goed|oké",
         "nee|stoppen|annuleren|annuleer|niet doen|doe het niet|liever niet|laat maar"),
  "da": ("ja|jo|tak|selvfølgelig|naturligvis|tillad|det er fint|gør det|værsgo",
         "nej|annuller|stands|lad være|gør det ikke|hellere ikke"),
  "sv": ("ja|jo|javisst|visst|absolut|självklart|tillåt|gör det|okej",
         "nej|stoppa|stopp|avbryt|sluta|gör det inte|låt bli|helst inte"),
  "fi": ("kyllä|joo|juu|selvä|toki|salli|sallin|sopii|tee se|hyvä on|ole hyvä",
         "ei|älä|älä tee sitä|pysäytä|lopeta|peruuta|peru|seis"),
  "et": ("jah|jaa|muidugi|luba|luban|olgu|hästi|sobib|tee seda",
         "ei|ära|ära tee|peata|lõpeta|loobu|katkesta"),
  "hu": ("igen|persze|rendben|jó|oké|jöhet|mehet|csináld|engedélyezés|engedélyezem|engedélyezd",
         "nem|ne|állj|leállítás|állítsd le|mégse|mégsem|hagyd|inkább ne"),
  "cs": ("ano|jo|jasně|dobře|určitě|samozřejmě|povolit|povol|povoluji|udělej to|klidně",
         "ne|nedělej to|zastavit|zastav|přestaň|zrušit|zruš|raději ne"),
  "sk": ("áno|jasné|dobre|iste|samozrejme|povoliť|povoľ|povoľujem|urob to",
         "nie|nerob to|zastaviť|zastav|prestaň|zrušiť|zruš|radšej nie"),
  "sl": ("da|ja|seveda|v redu|dobro|dovoli|dovolim|naredi to",
         "ne|ustavi|nehaj|prekliči|ne naredi tega|raje ne"),
  "hr": ("da|naravno|u redu|dobro|može|svakako|dopusti|dopuštam|učini to",
         "ne|zaustavi|stani|prestani|odustani|prekini|nemoj|radije ne"),
  "pl": ("tak|jasne|pewnie|dobrze|dobra|zgoda|oczywiście|zezwól|zezwalam|zrób to|śmiało",
         "nie|nie rób tego|nie trzeba|przestań|zatrzymaj|zatrzymaj się|anuluj"),
  "lt": ("taip|gerai|žinoma|aišku|leisti|leidžiu|leisk|daryk",
         "ne|nereikia|sustabdyti|sustabdyk|sustok|atšaukti|atšauk|nedaryk"),
  "lv": ("jā|labi|protams|atļaut|atļauju|atļauj|drīksti|dari",
         "nē|nevajag|apturēt|apturi|beidz|atcelt|atcel|nedari"),
  "ru": ("да|ага|конечно|хорошо|ладно|давай|давайте|можно|разрешить|разрешаю|разреши|делай|сделай",
         "нет|не надо|не нужно|нельзя|стоп|остановить|остановись|остановите|отмена|отмени|отменить|хватит"),
  "uk": ("так|ага|звісно|звичайно|добре|гаразд|давай|можна|дозволити|дозволяю|дозволь|роби",
         "ні|не треба|не можна|стоп|зупинити|зупинись|скасувати|скасуй|досить"),
  "bg": ("да|добре|разбира се|може|разреши|разрешавам|давай|окей",
         "не|недей|не може|стоп|спри|отказ|откажи|стига"),
  "el": ("ναι|εντάξει|βέβαια|φυσικά|επίτρεψε|επιτρέπεται|επιτρέπω|κάνε το",
         "όχι|οχι|μη|μην|μην το κάνεις|σταμάτα|στοπ|διακοπή|άκυρο|ακύρωσε"),
  "tr": ("evet|tabii|tabi|tamam|olur|peki|elbette|izin ver|izin veriyorum|yap",
         "hayır|yok|dur|durdur|iptal|iptal et|yapma|olmaz|vazgeç"),
  "ar": ("نعم|أجل|أيوه|ايوه|أيوا|طبعا|طبعًا|حسنا|حسنًا|تمام|موافق|اسمح|أسمح|تفضل|بالتأكيد",
         "لا|كلا|توقف|قف|إيقاف|أوقف|إلغاء|الغاء|ألغ|لا تفعل"),
  "hi": ("हाँ|हां|जी|ठीक है|बिल्कुल|ज़रूर|जरूर|अनुमति दें|अनुमति है|कर दो|कर दीजिए",
         "नहीं|जी नहीं|ना|मत करो|मत कीजिए|रुको|रुकिए|रोकें|रोको|बंद करो|रद्द करें|रद्द करो"),
  "id": ("ya|iya|boleh|tentu|baik|oke|izinkan|silakan|lakukan|setuju",
         "tidak|tidak usah|jangan|enggak|nggak|gak|berhenti|hentikan|batal|batalkan"),
  "vi": ("có|vâng|dạ|được|được rồi|đồng ý|ừ|cho phép|làm đi",
         "không|dạ không|không được|đừng|dừng|dừng lại|thôi|hủy|huỷ"),
  "ja": ("はい|ええ|どうぞ|お願いします|お願い|はいお願いします|はいどうぞ|もちろん|いいですよ|いいよ|許可|許可します|許可する|やって|やってください|オーケー",
         "いいえ|いや|だめ|だめです|ダメ|ダメです|やめて|やめてください|止めて|止めてください|停止|中止|ストップ|キャンセル|結構です|いいえ結構です"),
  "ko": ("네|예|응|그래|그래요|좋아|좋아요|물론|물론이죠|허용|허용해|허용해줘|해줘|해주세요|해도 돼|해도 돼요|오케이",
         "아니요|아니오|아니|안돼|안 돼|안돼요|안 돼요|하지마|하지 마|하지 마세요|그만|멈춰|중지|정지|취소"),
}
# What may stand beside a yes or a no without changing it.
POLITE = (
  "please|thanks|thank you|bitte|danke|dank dir|por favor|gracias|merci|s'il te plaît|s'il vous plaît|grazie|per favore|obrigado|obrigada|"
  "te rog|vă rog|mulțumesc|alsjeblieft|alstublieft|dank je|dank je wel|bedankt|tack|kiitos|palun|aitäh|kérem|köszönöm|prosím|děkuji|ďakujem|"
  "prosim|hvala|molim|proszę|dziękuję|prašau|ačiū|lūdzu|paldies|пожалуйста|спасибо|будь ласка|дякую|моля|благодаря|παρακαλώ|ευχαριστώ|"
  "lütfen|teşekkürler|teşekkür ederim|من فضلك|شكرا|شكرًا|कृपया|धन्यवाद|शुक्रिया|tolong|terima kasih|làm ơn|cảm ơn|ありがとう|ありがとうございます|"
  "감사합니다|고마워|고마워요")


def known(which):
  """Every yes (0) or no (1), each once: a word twice in the pattern makes a long repetition of it take forever to match."""
  return "|".join(dict.fromkeys("|".join(words[which] for words in ANSWERS.values()).split("|")))


# The dot in a file's name.
DOT = {
  "ar": "نقطة", "bg": "точка", "cs": "tečka", "da": "punktum", "de": "Punkt", "el": "τελεία", "es": "punto", "et": "punkt", "fi": "piste",
  "fr": "point", "hi": "डॉट", "hr": "točka", "hu": "pont", "id": "titik", "it": "punto", "ja": "ドット", "ko": "점", "lt": "taškas",
  "lv": "punkts", "nl": "punt", "pl": "kropka", "pt": "ponto", "ro": "punct", "ru": "точка", "sk": "bodka", "sl": "pika", "sv": "punkt",
  "tr": "nokta", "uk": "крапка", "vi": "chấm"}
# Said instead of an address.
LINK = {
  "ar": "رابط", "bg": "връзка", "cs": "odkaz", "da": "et link", "de": "ein Link", "el": "ένας σύνδεσμος", "es": "un enlace", "et": "link",
  "fi": "linkki", "fr": "un lien", "hi": "एक लिंक", "hr": "poveznica", "hu": "egy link", "id": "sebuah tautan", "it": "un link", "ja": "リンク",
  "ko": "링크", "lt": "nuoroda", "lv": "saite", "nl": "een link", "pl": "link", "pt": "um link", "ro": "un link", "ru": "ссылка", "sk": "odkaz",
  "sl": "povezava", "sv": "en länk", "tr": "bir bağlantı", "uk": "посилання", "vi": "một liên kết"}
