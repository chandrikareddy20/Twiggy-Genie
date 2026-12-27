"""Normalize common ordering phrases without translating identifiers or consent loosely."""

import re
from datetime import datetime, timezone, timedelta


def meal(hour=None):
    if hour is None:
        hour = datetime.now(timezone(timedelta(hours=5, minutes=30))).hour
    return (
        "breakfast"
        if 5 <= hour < 11
        else "lunch"
        if 11 <= hour < 16
        else "snacks"
        if 16 <= hour < 19
        else "dinner"
    )


def language(s):
    if re.search("[ऀ-ॿ]", s):
        return "hi"
    if re.search(
        r"\b(mujhe|chahiye|dikhao|bina|teekha|teekhi|karo|kar do|mera|kahan|haan|khana|mangao|rupaye|se kam|laga do|mat dena)\b",
        s.lower(),
    ):
        return "hinglish"
    return "en"


def translate(s):
    s = s.lower().strip().translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    exact = {
        "कार्ट दिखाओ": "view cart",
        "cart dikhao": "view cart",
        "मेरा ऑर्डर कहाँ है": "where is my food",
        "mera order kaha hai": "where is my food",
        "मेरा पिछला ऑर्डर": "last order",
        "pichla order dikhao": "last order",
        "इसे जोड़ो": "add it",
        "ise jodo": "add it",
        "नहीं": "decline",
        "nahi": "decline",
        "हाँ ऑर्डर करो": "yes, place my order",
        "haan order karo": "yes, place my order",
        "फिर से पुष्टि करें": "confirm again",
        "dobara confirm karo": "confirm again",
        "दो कर दो": "make it two",
        "do kar do": "make it two",
        "ek hata do": "remove one",
        "एक हटा दो": "remove one",
        "मेरा खाना कहाँ है": "where is my food",
        "mera khana kahan hai": "where is my food",
        "मेरा कार्ट": "view cart",
        "कुल कितना है": "view cart",
    }
    if s.rstrip(".!?।") in exact:
        return exact[s.rstrip(".!?।")]
    s = re.sub(
        r"([₹]?\s*\d+)\s*(?:रुपये|रुपए|rupaye|rupees|rs)?\s*(?:से कम|से नीचे|se kam)",
        r" under \1 ",
        s,
    )
    s = re.sub(
        r"(?:बिना|bina)\s+(मूंगफली|मूँगफली|mungfali|moongfali|peanuts?|अंडे|दूध)",
        r" no \1 ",
        s,
    )
    s = re.sub(
        r"(मूंगफली|मूँगफली|mungfali|moongfali|peanuts?|अंडे|दूध)\s+(?:के बिना|ke bina|नहीं|nahi|mat dena)",
        r" no \1 ",
        s,
    )
    s = re.sub(r"(\d+)\s*(?:रुपये|रुपए|rupaye|rs)?\s*(?:के अंदर|तक|ke andar|tak)", r" within \1 ", s)
    s = re.sub(r"(दो|तीन|चार|do|teen|chaar|[2-9])\s+(?:लोगों? के लिए|logon? ke liye|ke liye)", r" for \1 ", s)
    for pattern, replacement in [
        ("मीठा|मिठाई|meetha|mithai", "dessert"),
        ("इडली", "idli"),
        ("पिज़्ज़ा|पिज्जा", "pizza"),
        ("बर्गर", "burger"),
        ("चावल", "rice"),
        ("दाल", "dal"),
        ("समोसा", "samosa"),
        ("नूडल्स", "noodles"),
        ("कम तीखा|कम तीखी|kam teekha", "less spicy"),
        ("चार|chaar", "four"),
        ("तीन|teen", "three"),
        ("दो|do(?=\s+(?:dosa|pizza|burger|biryani|chicken|idli|paneer|samosa))", "two"),
        ("शाकाहारी|शुद्ध शाकाहारी|shakahari|वेज", "vegetarian"),
        ("जैन", "jain"),
        ("एगेटेरियन", "eggetarian"),
        ("मूंगफली|मूँगफली|mungfali|moongfali", "peanuts"),
        ("अंडा|अंडे|anda", "egg"),
        ("दूध", "milk"),
        ("तीखा|तीखी|teekha|teekhi|tikha", "spicy"),
        ("खाना|khana", "food"),
        ("मिनट", "minutes"),
        ("दिखाओ|dikhao|सुझाओ|चाहिए|chahiye", "find"),
        ("मंगाओ|ऑर्डर|mangao", "order"),
        ("डोसा", "dosa"),
        ("बिरयानी", "biryani"),
        ("पनीर", "paneer"),
        ("चिकन", "chicken"),
        ("एक", "one"),
    ]:
        s = re.sub(r"(?<!\w)(?:" + pattern + r")(?!\w)", replacement, s)
    return re.sub(r"\bfor do\b", "for two", s).strip()


def render(text, lang):
    if lang == "en":
        return text
    hi = lang == "hi"
    if " is ₹" in text and "each." in text:
        dish, price = text.split(" is ₹", 1)
        price = price.split(" each.")[0]
        return (
            f"{dish} · ₹{price} प्रति डिश। कार्ट में जोड़ूँ?"
            if hi
            else f"{dish} · ₹{price} per dish. Cart mein add karun?"
        )
    if "Cart updated." in text or "Your cart total" in text:
        return ("कार्ट का कुल बिल ₹" if hi else "Cart ka total ₹") + text.split("₹")[-1]
    if text.startswith("Place this order?"):
        return (
            "ऑर्डर पक्का करें? ‘हाँ ऑर्डर करो’ लिखें।"
            if hi
            else "Order pakka karein? ‘haan order karo’ likhein."
        )
    if "exceeds ₹2,000" in text:
        return (
            ("कुल ₹" if hi else "Total ₹")
            + text.split("₹")[1].split(". This")[0]
            + ("। फिर से पुष्टि करें।" if hi else ". Dobara confirm karo.")
        )
    if "no match" in text:
        return (
            "इन शर्तों में कोई डिश नहीं मिली। दूसरी डिश खोजूँ?"
            if hi
            else "In sharton mein match nahi mila. Doosri dish dhoondhun?"
        )
    if "coordinates" in text:
        return (
            "समय जाँचने के लिए प्रोफ़ाइल में लोकेशन जोड़ेंगे?"
            if hi
            else "ETA ke liye profile mein location add karenge?"
        )
    if text.startswith("What would"):
        return "आप क्या खाना चाहेंगे?" if hi else "Aap kya khana chahenge?"
    if text.startswith("Order #"):
        return text.replace("Order #", "ऑर्डर #" if hi else "Aapka order #")
    return text
