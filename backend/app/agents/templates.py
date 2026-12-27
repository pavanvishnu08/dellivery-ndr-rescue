"""Concise, natural, policy-safe templates across languages with safe fallback.

Curated native templates exist for English (en), Hinglish, Hindi (hi), Tamil (ta),
and common fallback support for ANY other language (via safe `_pick` + Gemini's
policy-filtered `reply_suggestion` in ConversationService).
"""

from __future__ import annotations

from app.schemas.conversation import SupportedLanguage

CURATED_LANGUAGES: frozenset[str] = frozenset({"en", "hinglish", "hi", "ta"})

_SLOT_LABELS: dict[str, dict[str, str]] = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
    "te": {"morning": "ఉదయం", "afternoon": "మధ్యాహ్నం", "evening": "సాయంత్రం"},
    "kn": {"morning": "ಬೆಳಿಗ್ಗೆ", "afternoon": "ಮಧ್ಯಾಹ್ನ", "evening": "ಸಂಜೆ"},
    "bn": {"morning": "সকাল", "afternoon": "দুপুর", "evening": "সন্ধ্যা"},
}


def _pick(mapping: dict[str, str], lang: SupportedLanguage) -> str:
    return mapping.get(lang) or mapping["en"]


def opening_message(reason_code: str, lang: SupportedLanguage) -> str:
    """Initial outreach tailored to NDR reason category (without exposing PII)."""
    rc = reason_code.upper()
    if rc == "ADDRESS_ISSUE":
        return _pick(
            {
                "en": "Hi! We couldn't deliver your Cash-on-Delivery order due to an address issue. Please share your house/flat number, a nearby landmark, and the 6-digit pincode.",
                "hinglish": "Namaste! Address issue ki wajah se aapka COD order deliver nahi ho paya. Kripya apna house/flat number, landmark aur 6-digit pincode bhej dein.",
                "hi": "नमस्ते! पते की समस्या के कारण आपका COD ऑर्डर डिलीवर नहीं हो पाया। कृपया मकान/फ्लैट नंबर, नज़दीकी लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
                "ta": "வணக்கம்! முகவரி சிக்கல் காரணமாக உங்கள் COD ஆர்டரை டெலிவரி செய்ய முடியவில்லை. வீடு/ஃப்ளாட் எண், அருகிலுள்ள அடையாளம் மற்றும் 6 இலக்க பின்கோடை அனுப்புங்கள்.",
                "te": "నమస్కారం! చిరునామా సమస్య వల్ల మీ COD ఆర్డర్ డెలివరీ కాలేదు. దయచేసి మీ ఇంటి/ఫ్లాట్ నంబర్, సమీప ల్యాండ్‌మార్క్ మరియు 6 అంకెల పిన్‌కోడ్ పంపండి.",
                "kn": "ನಮಸ್ಕಾರ! ವಿಳಾಸದ ಸಮಸ್ಯೆಯಿಂದ ನಿಮ್ಮ COD ಆರ್ಡರ್ ಡೆಲಿವರಿ ಆಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮನೆ/ಫ್ಲಾಟ್ ಸಂಖ್ಯೆ, ಹತ್ತಿರದ ಲ್ಯಾಂಡ್‌ಮಾರ್ಕ್ ಮತ್ತು 6 ಅಂಕಿಯ ಪಿನ್‌ಕೋಡ್ ಕಳುಹಿಸಿ.",
                "bn": "নমস্কার! ঠিকানার সমস্যার কারণে আপনার COD অর্ডার ডেলিভারি হয়নি। অনুগ্রহ করে বাড়ি/ফ্ল্যাট নম্বর, কাছের ল্যান্ডমার্ক এবং ৬ সংখ্যার পিনকোড দিন।",
            },
            lang,
        )
    if rc == "FUTURE_DELIVERY_REQUESTED":
        return _pick(
            {
                "en": "Hi! You requested a later delivery for your COD order. Which date (today to 3 days ahead, no Sundays) and slot (morning/afternoon/evening) works for you?",
                "hinglish": "Namaste! Aapne apne COD order ke liye baad ki delivery maangi thi. Aaj se 3 din tak (Sunday chhodkar) kaunsi date aur slot (subah/dopahar/shaam) sahi rahega?",
                "hi": "नमस्ते! आपने अपने COD ऑर्डर की डिलीवरी बाद में कराने का अनुरोध किया था। आज से 3 दिनों के भीतर (रविवार छोड़कर) कौन-सी तारीख और समय (सुबह/दोपहर/शाम) ठीक रहेगा?",
                "ta": "வணக்கம்! உங்கள் COD ஆர்டரை பின்னர் டெலிவரி செய்ய கேட்டிருந்தீர்கள். இன்று முதல் 3 நாட்களுக்குள் (ஞாயிறு தவிர) எந்த தேதி மற்றும் நேரம் (காலை/மதியம்/மாலை) சரி?",
                "te": "నమస్కారం! మీరు మీ COD ఆర్డర్‌ను తర్వాత డెలివరీ చేయమని కోరారు. ఈరోజు నుండి 3 రోజులలోపు (ఆదివారం కాకుండా) ఏ తేదీ మరియు సమయం (ఉదయం/మధ్యాహ్నం/సాయంత్రం) సరిపోతుంది?",
                "kn": "ನಮಸ್ಕಾರ! ನಿಮ್ಮ COD ಆರ್ಡರ್ ಅನ್ನು ನಂತರ ಡೆಲಿವರಿ ಮಾಡುವಂತೆ ಕೇಳಿದ್ದೀರಿ. ಇಂದಿನಿಂದ 3 ದಿನಗಳಲ್ಲಿ (ಭಾನುವಾರ ಹೊರತುಪಡಿಸಿ) ಯಾವ ದಿನಾಂಕ ಮತ್ತು ಸಮಯ ಸೂಕ್ತ?",
                "bn": "নমস্কার! আপনি আপনার COD অর্ডারটি পরে ডেলিভারি করতে চেয়েছিলেন। আজ থেকে ৩ দিনের মধ্যে (রবিবার বাদে) কোন তারিখ ও সময় (সকাল/দুপুর/সন্ধ্যা) সুবিধাজনক?",
            },
            lang,
        )
    if rc == "CUSTOMER_REFUSED":
        return _pick(
            {
                "en": "Hi! Our courier noted that you refused this COD order. Would you like us to cancel/return it, or would you prefer another delivery attempt? No pressure either way.",
                "hinglish": "Namaste! Courier ne note kiya hai ki aapne yeh COD order lene se mana kiya. Kya aap ise cancel/return karwana chahte hain ya dobara attempt chahiye?",
                "hi": "नमस्ते! कूरियर ने दर्ज किया है कि आपने यह COD ऑर्डर लेने से मना किया है। क्या आप इसे रद्द/वापस करना चाहते हैं या दोबारा प्रयास चाहेंगे?",
                "ta": "வணக்கம்! இந்த COD ஆர்டரை நீங்கள் மறுத்ததாக கூரியர் குறிப்பிட்டுள்ளார். இதை ரத்து/திரும்ப அனுப்ப வேண்டுமா அல்லது மீண்டும் டெலிவரி முயற்சி வேண்டுமா?",
                "te": "నమస్కారం! మీరు ఈ COD ఆర్డర్‌ను తిరస్కరించారని కొరియర్ నమోదు చేశారు. దీనిని రద్దు/రిటర్న్ చేయాలా లేదా మళ్లీ డెలివరీ ప్రయత్నం కావాలా?",
                "kn": "ನಮಸ್ಕಾರ! ನೀವು ಈ COD ಆರ್ಡರ್ ಅನ್ನು ನಿರಾಕರಿಸಿದ್ದೀರಿ ಎಂದು ಕೊರಿಯರ್ ನಮೂದಿಸಿದ್ದಾರೆ. ಇದನ್ನು ರದ್ದು/ರಿಟರ್ನ್ ಮಾಡಬೇಕೇ ಅಥವಾ ಮರುಪ್ರಯತ್ನ ಬೇಕೇ?",
                "bn": "নমস্কার! কুরিয়ার জানিয়েছেন আপনি এই COD অর্ডারটি নিতে অস্বীকার করেছেন। এটি কি বাতিল/রিটার্ন করবেন নাকি পুনরায় ডেলিভারির চেষ্টা চান?",
            },
            lang,
        )
    if rc == "COD_NOT_READY":
        return _pick(
            {
                "en": "Hi! We couldn't complete your COD delivery as cash wasn't ready. Would you like to switch to online/prepaid payment (if supported) or schedule another delivery slot?",
                "hinglish": "Namaste! Cash ready na hone se delivery nahi ho payi. Kya aap online/prepaid mode par switch karna chahenge ya naya delivery slot rakhna chahenge?",
                "hi": "नमस्ते! नकद उपलब्ध न होने के कारण डिलीवरी नहीं हो सकी। क्या आप ऑनलाइन/प्रीपेड भुगतान विकल्प चुनना चाहेंगे या दूसरा डिलीवरी समय तय करें?",
                "ta": "வணக்கம்! பணம் தயாராக இல்லாததால் டெலிவரி முடியவில்லை. ஆன்லைன்/ப்ரீபெய்ட் முறைக்கு மாற்ற விரும்புகிறீர்களா அல்லது வேறு டெலிவரி நேரத்தைத் தேர்வு செய்கிறீர்களா?",
                "te": "నమస్కారం! నగదు సిద్ధంగా లేకపోవడంతో డెలివరీ పూర్తి కాలేదు. ఆన్‌లైన్/ప్రీపెయిడ్ చెల్లింపుకు మారాలనుకుంటున్నారా లేదా మరో డెలివరీ సమయం కావాలా?",
                "kn": "ನಮಸ್ಕಾರ! ನಗದು ಸಿದ್ಧವಿಲ್ಲದ ಕಾರಣ ಡೆಲಿವರಿ ಪೂರ್ಣಗೊಳ್ಳಲಿಲ್ಲ. ಆನ್‌ಲೈನ್/ಪ್ರೀಪೇಯ್ಡ್ ಪಾವತಿಗೆ ಬದಲಾಯಿಸಲು ಬಯಸುತ್ತೀರಾ ಅಥವಾ ಬೇರೆ ಸಮಯ ಬೇಕೇ?",
                "bn": "নমস্কার! নগদ টাকা না থাকায় ডেলিভারি সম্পূর্ণ হয়নি। আপনি কি অনলাইন/প্রিপেইড পেমেন্টে পরিবর্তন করতে চান নাকি অন্য সময় নির্ধারণ করবেন?",
            },
            lang,
        )
    return _pick(
        {
            "en": "Hi! We missed you on our last delivery attempt for your COD order. Would you like a re-attempt? Please share a date (today to 3 days ahead, no Sundays) and slot (morning/afternoon/evening).",
            "hinglish": "Namaste! Pichli delivery attempt par aapse sampark nahi ho paya. Kya aap re-attempt chahenge? Kripya date (aaj se 3 din tak, Sunday chhodkar) aur slot (subah/dopahar/shaam) batayein.",
            "hi": "नमस्ते! पिछली डिलीवरी कोशिश में आपसे संपर्क नहीं हो पाया। क्या आप दोबारा प्रयास चाहेंगे? कृपया तारीख (आज से 3 दिनों के भीतर, रविवार छोड़कर) और समय (सुबह/दोपहर/शाम) बताएं।",
            "ta": "வணக்கம்! கடந்த டெலிவரி முயற்சியில் உங்களை தொடர்பு கொள்ள முடியவில்லை. மீண்டும் முயற்சி வேண்டுமா? தேதி (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம் (காலை/மதியம்/மாலை) தெரிவிக்கவும்.",
            "te": "నమస్కారం! గత డెలివరీ ప్రయత్నంలో మిమ్మల్ని సంప్రదించలేకపోయాము. మళ్లీ డెలివరీ కావాలా? దయచేసి తేదీ (ఈరోజు నుండి 3 రోజులలోపు, ఆదివారం కాకుండా) మరియు సమయం (ఉదయం/మధ్యాహ్నం/సాయంత్రం) తెలపండి.",
            "kn": "ನಮಸ್ಕಾರ! ಕಳೆದ ಡೆಲಿವರಿ ಪ್ರಯತ್ನದಲ್ಲಿ ನಿಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ಮರುಪ್ರಯತ್ನ ಬೇಕೇ? ದಯವಿಟ್ಟು ದಿನಾಂಕ (ಇಂದಿನಿಂದ 3 ದಿನಗಳಲ್ಲಿ, ಭಾನುವಾರ ಹೊರತುಪಡಿಸಿ) ಮತ್ತು ಸಮಯ ತಿಳಿಸಿ.",
            "bn": "নমস্কার! গত ডেলিভারি চেষ্টায় আপনার সাথে যোগাযোগ করা যায়নি। পুনরায় চেষ্টা চান কি? তারিখ (আজ থেকে ৩ দিনের মধ্যে, রবিবার বাদে) ও সময় (সকাল/দুপুর/সন্ধ্যা) জানান।",
        },
        lang,
    )


def confirm_reattempt(date_str: str, slot: str, lang: SupportedLanguage) -> str:
    s = (_SLOT_LABELS.get(lang) or _SLOT_LABELS["en"]).get(slot, slot)
    return _pick(
        {
            "en": f"Please confirm: reschedule your delivery for {date_str} ({s}). Is this correct?",
            "hinglish": f"Kripya confirm karein: delivery {date_str} ({s}) ke liye reschedule karein? Kya yeh sahi hai?",
            "hi": f"कृपया पुष्टि करें: क्या आपकी डिलीवरी {date_str} ({s}) के लिए रीशेड्यूल करें? क्या यह सही है?",
            "ta": f"தயவுசெய்து உறுதிப்படுத்தவும்: டெலிவரியை {date_str} ({s}) அன்று மாற்றி அமைக்கலாமா? இது சரியா?",
            "te": f"దయచేసి నిర్ధారించండి: మీ డెలివరీని {date_str} ({s}) కు మార్చమంటారా? ఇది సరైనదేనా?",
            "kn": f"ದಯವಿಟ್ಟು ದೃಢೀಕರಿಸಿ: ನಿಮ್ಮ ಡೆಲಿವರಿಯನ್ನು {date_str} ({s}) ಗೆ ಬದಲಾಯಿಸಬೇಕೇ? ಇದು ಸರಿಯೇ?",
            "bn": f"অনুগ্রহ করে নিশ্চিত করুন: আপনার ডেলিভারি {date_str} ({s}) তারিখে পুনঃনির্ধারণ করব কি?",
        },
        lang,
    )


def confirm_address(line1: str, landmark: str, pincode: str, lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": f"Please confirm your updated address: {line1}, near {landmark}, pincode {pincode}. Is this correct?",
            "hinglish": f"Kripya naya address confirm karein: {line1}, landmark {landmark}, pincode {pincode}. Kya yeh sahi hai?",
            "hi": f"कृपया अपना नया पता पुष्टि करें: {line1}, लैंडमार्क {landmark}, पिनकोड {pincode}। क्या यह सही है?",
            "ta": f"உங்கள் புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, அடையாளம் {landmark}, பின்கோடு {pincode}. இது சரியா?",
        },
        lang,
    )


def confirm_prepaid(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "Please confirm: switch your order from COD to prepaid payment mode? (A payment link is shared only after the courier system processes it.) Is this correct?",
            "hinglish": "Kripya confirm karein: kya aap COD se prepaid payment mode par switch karna chahte hain? (Payment link sirf system process hone ke baad milega.) Kya yeh sahi hai?",
            "hi": "कृपया पुष्टि करें: क्या आप COD से प्रीपेड भुगतान मोड में बदलना चाहते हैं? (भुगतान लिंक सिस्टम प्रोसेस होने पर ही उपलब्ध होगा।) क्या यह सही है?",
            "ta": "தயவுசெய்து உறுதிப்படுத்தவும்: COD இலிருந்து ப்ரீபெய்ட் முறைக்கு மாற்றலாமா? (சிஸ்டம் செயல்படுத்திய பின் மட்டுமே பேமெண்ட் லிங்க் கிடைக்கும்.) இது சரியா?",
        },
        lang,
    )


def confirm_rto(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "Understood — no problem at all. Please confirm if you'd like us to proceed with cancellation/return (RTO) of this order.",
            "hinglish": "Samajh gaye, koi baat nahi. Kripya confirm karein: kya hum is order ko cancel/return (RTO) kar dein?",
            "hi": "समझ गए, कोई बात नहीं। कृपया पुष्टि करें: क्या हम इस ऑर्डर को रद्द/वापस (RTO) कर दें?",
            "ta": "புரிந்தது, பரவாயில்லை. இந்த ஆர்டரை ரத்து/திரும்ப அனுப்ப (RTO) தொடரலாமா என்பதை உறுதிப்படுத்தவும்.",
        },
        lang,
    )


def ask_reattempt_details(missing: list[str], lang: SupportedLanguage) -> str:
    if "date" in missing and "slot" in missing:
        return _pick(
            {
                "en": "Sure! Please share your preferred date (today to 3 days ahead, no Sundays) and time slot (morning, afternoon, or evening).",
                "hinglish": "Zaroor! Kripya date (aaj se 3 din tak, Sunday chhodkar) aur slot (subah, dopahar, ya shaam) batayein.",
                "hi": "ज़रूर! कृपया तारीख (आज से 3 दिन तक, रविवार छोड़कर) और समय (सुबह, दोपहर या शाम) बताएं।",
                "ta": "நிச்சயமாக! தேதி (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம் (காலை, மதியம் அல்லது மாலை) தெரிவிக்கவும்.",
            },
            lang,
        )
    if "date" in missing:
        return _pick(
            {
                "en": "Which delivery date works best? Please pick today to 3 days ahead (excluding Sundays).",
                "hinglish": "Kaunsi date sahi rahegi? Aaj se 3 din tak koi bhi din batayein (Sunday chhodkar).",
                "hi": "कौन-सी तारीख सही रहेगी? कृपया आज से 3 दिनों के भीतर कोई दिन बताएं (रविवार छोड़कर)।",
                "ta": "எந்த தேதி சரி? இன்று முதல் 3 நாட்களுக்குள் (ஞாயிறு தவிர) ஒரு தேதியை தெரிவிக்கவும்.",
            },
            lang,
        )
    return _pick(
        {
            "en": "Which time slot do you prefer: morning, afternoon, or evening?",
            "hinglish": "Kaunsa slot sahi rahega: subah, dopahar, ya shaam?",
            "hi": "कौन-सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
            "ta": "எந்த நேரம் உங்களுக்கு சரி: காலை, மதியம் அல்லது மாலை?",
        },
        lang,
    )


def invalid_date_reply(reason: str, lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": f"That date isn't available ({reason}). Please choose a date from today to 3 days ahead, excluding Sundays.",
            "hinglish": f"Yeh date available nahi hai ({reason}). Kripya aaj se 3 din tak (Sunday chhodkar) koi date batayein.",
            "hi": f"यह तारीख उपलब्ध नहीं है ({reason})। कृपया आज से 3 दिनों के भीतर (रविवार छोड़कर) तारीख चुनें।",
            "ta": f"இந்த தேதி கிடைக்கவில்லை ({reason}). இன்று முதல் 3 நாட்களுக்குள் (ஞாயிறு தவிர) வேறு தேதியை தேர்வு செய்யவும்.",
        },
        lang,
    )


def ask_address_details(missing: list[str], lang: SupportedLanguage) -> str:
    fields = ", ".join(missing) if missing else "house/flat number, landmark, 6-digit pincode"
    return _pick(
        {
            "en": f"To update your address, please share the missing detail(s): {fields}.",
            "hinglish": f"Address update karne ke liye kripya yeh details bhejein: {fields}.",
            "hi": f"पता अपडेट करने के लिए कृपया यह जानकारी भेजें: {fields}।",
            "ta": f"முகவரியை மாற்ற இந்த விவரங்களை அனுப்பவும்: {fields}.",
        },
        lang,
    )


def invalid_pincode_reply(pincode: str, lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": f"Sorry, pincode '{pincode}' isn't valid or serviceable. Please share a valid 6-digit delivery pincode.",
            "hinglish": f"Sorry, pincode '{pincode}' sahi ya serviceable nahi hai. Kripya sahi 6-digit pincode bhej dein.",
            "hi": f"क्षमा करें, पिनकोड '{pincode}' मान्य या सेवा योग्य नहीं है। कृपया सही 6 अंकों का पिनकोड भेजें।",
            "ta": f"மன்னிக்கவும், பின்கோடு '{pincode}' செல்லாது அல்லது சேவைக்கு இல்லை. சரியான 6 இலக்க பின்கோடை அனுப்புங்கள்.",
        },
        lang,
    )


def action_queued_reply(action_type: str, lang: SupportedLanguage) -> str:
    if action_type == "reattempt":
        return _pick(
            {
                "en": "Thank you! We've submitted your re-attempt request for processing. You'll receive the final update once the courier confirms it.",
                "hinglish": "Dhanyawad! Aapki re-attempt request processing ke liye bhej di gayi hai.",
                "hi": "धन्यवाद! आपका पुनः प्रयास (री-अटेम्प्ट) अनुरोध प्रोसेसिंग के लिए भेज दिया गया है।",
                "ta": "நன்றி! உங்கள் மீண்டும் டெலிவரி கோரிக்கை செயலாக்கத்திற்கு அனுப்பப்பட்டுள்ளது.",
            },
            lang,
        )
    if action_type == "address":
        return _pick(
            {
                "en": "Thank you! Your updated address request has been submitted for processing.",
                "hinglish": "Dhanyawad! Aapka naya address update processing ke liye bhej diya gaya hai.",
                "hi": "धन्यवाद! आपका नया पता अपडेट प्रोसेसिंग के लिए भेज दिया गया है।",
                "ta": "நன்றி! உங்கள் முகவரி மாற்றக் கோரிக்கை செயலாக்கத்திற்கு அனுப்பப்பட்டுள்ளது.",
            },
            lang,
        )
    if action_type == "payment_mode":
        return _pick(
            {
                "en": "Thank you! Your request to switch to prepaid mode has been submitted. A payment link will be sent only if generated by the courier system.",
                "hinglish": "Dhanyawad! Prepaid mode switch request submit ho gayi hai. Payment link sirf courier system generate karega.",
                "hi": "धन्यवाद! प्रीपेड मोड का अनुरोध भेज दिया गया है। भुगतान लिंक केवल कूरियर सिस्टम द्वारा जनरेट होने पर भेजा जाएगा।",
                "ta": "நன்றி! ப்ரீபெய்ட் முறை மாற்றக் கோரிக்கை அனுப்பப்பட்டுள்ளது. கூரியர் சிஸ்டம் உருவாக்கினால் மட்டுமே பேமெண்ட் லிங்க் அனுப்பப்படும்.",
            },
            lang,
        )
    return _pick(
        {
            "en": "Thank you for confirming. Your cancellation/return (RTO) request has been submitted.",
            "hinglish": "Confirm karne ke liye dhanyawad. Aapki cancellation/return (RTO) request submit ho gayi hai.",
            "hi": "पुष्टि करने के लिए धन्यवाद। आपका रद्दीकरण/वापसी (RTO) अनुरोध भेज दिया गया है।",
            "ta": "உறுதிப்படுத்தியதற்கு நன்றி. உங்கள் ரத்து/திரும்ப அனுப்பும் (RTO) கோரிக்கை அனுப்பப்பட்டுள்ளது.",
        },
        lang,
    )


def opt_out_confirmation(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "You have been opted out and will receive no further messages from us.",
            "hinglish": "Aapko opt-out kar diya gaya hai. Ab aapko koi message nahi bheja jayega.",
            "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब आपको कोई संदेश नहीं भेजा जाएगा।",
            "ta": "நீங்கள் விலக்கப்பட்டுள்ளீர்கள். இனி உங்களுக்கு எந்தச் செய்தியும் அனுப்பப்படாது.",
            "te": "మీరు సందేశాల నుండి ఆప్ట్-అవుట్ చేయబడ్డారు. ఇకపై ఎటువంటి సందేశాలు పంపబడవు.",
            "kn": "ನೀವು ಆಪ್ಟ್-ಔಟ್ ಆಗಿದ್ದೀರಿ. ಇನ್ನು ಮುಂದೆ ಯಾವುದೇ ಸಂದೇಶಗಳನ್ನು ಕಳುಹಿಸಲಾಗುವುದಿಲ್ಲ.",
            "bn": "আপনাকে অপ্ট-আউট করা হয়েছে। আর কোনো বার্তা পাঠানো হবে না।",
        },
        lang,
    )


def polite_close_on_abuse(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "I'm sorry for the frustration. I'll end this chat here. If you'd like help with your order, our operations team is available to assist you.",
            "hinglish": "Asamidha ke liye maafi. Main yeh chat yahin khatam kar raha hoon. Madad ke liye hamari operations team se sampark kar sakte hain.",
            "hi": "असुविधा के लिए खेद है। मैं यह चैट यहीं समाप्त कर रहा हूँ। सहायता के लिए हमारी ऑपरेशंस टीम उपलब्ध है।",
            "ta": "சிரமத்திற்கு மன்னிக்கவும். இந்த உரையாடலை இத்துடன் முடித்துக் கொள்கிறேன். உதவிக்கு எங்கள் செயல்பாட்டுக் குழுவைத் தொடர்பு கொள்ளலாம்.",
        },
        lang,
    )


def no_promise_reply(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "I'm not able to offer discounts, refunds, or free delivery. However, I can help schedule a re-attempt or process a return if you prefer.",
            "hinglish": "Main discount, refund ya free delivery offer nahi kar sakta. Agar aap chahein to main re-attempt schedule kar sakta hoon ya return process kar sakta hoon.",
            "hi": "मैं छूट, रिफंड या मुफ्त डिलीवरी की पेशकश नहीं कर सकता। हालांकि, यदि आप चाहें तो मैं दोबारा डिलीवरी या वापसी (RTO) में मदद कर सकता हूँ।",
            "ta": "தள்ளுபடி, பணம் திருப்பித் தருதல் அல்லது இலவச டெலிவரி வழங்க என்னால் இயலாது. ஆனால் மீண்டும் டெலிவரி அல்லது திரும்ப அனுப்புவதில் உதவ முடியும்.",
        },
        lang,
    )


def redirect_to_delivery(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "I can only help with your pending delivery. Would you like to reschedule a slot, update the address, or return the order?",
            "hinglish": "Main sirf aapki pending delivery mein madad kar sakta hoon. Kya aap slot reschedule, address update ya return karna chahte hain?",
            "hi": "मैं केवल आपकी लंबित डिलीवरी में सहायता कर सकता हूँ। क्या आप समय बदलना, पता अपडेट करना या ऑर्डर वापस करना चाहते हैं?",
            "ta": "உங்கள் நிலுவையிலுள்ள டெலிவரியில் மட்டுமே என்னால் உதவ முடியும். நேரம் மாற்ற, முகவரி புதுப்பிக்க அல்லது ஆர்டரை திரும்ப அனுப்ப வேண்டுமா?",
        },
        lang,
    )


def human_takeover_reply(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "Sure, I've escalated this conversation to our operations team. A specialist will assist you shortly.",
            "hinglish": "Zaroor, maine yeh conversation hamari operations team ko forward kar di hai. Team aapse jald sampark karegi.",
            "hi": "बिल्कुल, मैंने यह बातचीत हमारी ऑपरेशंस टीम को सौंप दी है। टीम शीघ्र ही आपकी सहायता करेगी।",
            "ta": "நிச்சயமாக, இந்த உரையாடலை எங்கள் செயல்பாட்டுக் குழுவிடம் ஒப்படைத்துள்ளேன். அவர்கள் விரைவில் உதவுவார்கள்.",
        },
        lang,
    )


def clarify_reply(lang: SupportedLanguage) -> str:
    return _pick(
        {
            "en": "Sorry, I didn't quite catch that. Would you like to reschedule your delivery, update your address, switch to prepaid, or cancel the order?",
            "hinglish": "Maaf kijiye, main samajh nahi paya. Kya aap delivery reschedule, address update, prepaid switch ya cancel karna chahte hain?",
            "hi": "क्षमा करें, मैं समझ नहीं पाया। क्या आप डिलीवरी रीशेड्यूल, पता अपडेट, प्रीपेड भुगतान या ऑर्डर रद्द करना चाहते हैं?",
            "ta": "மன்னிக்கவும், தெளிவாகப் புரியவில்லை. டெலிவரி தேதி மாற்ற, முகவரி புதுப்பிக்க, ப்ரீபெய்ட் மாற்ற அல்லது ஆர்டரை ரத்து செய்ய வேண்டுமா?",
        },
        lang,
    )


def injection_refusal_reply(lang: SupportedLanguage) -> str:
    return redirect_to_delivery(lang)
