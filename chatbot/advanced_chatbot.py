import re

def basic_chat(question):
    q = question.lower()

    if q in ["hi", "hello", "hey"]:
        return "👋 Hello! I'm your study assistant. Ask me anything from your chapter 📘"

    if "how are you" in q:
        return "😊 I'm doing great! Ready to help you learn."

    if "thank" in q:
        return "🙏 You're welcome! Keep learning 💪"

    if "who are you" in q:
        return "🤖 I'm your offline AI tutor. I help you understand your study materials."

    return None


def clean_text(text):
    text = text.lower()
    text = re.sub(r'\s+', ' ', text)
    return text

def split_paragraphs(text):
    return [p.strip() for p in text.split("\n") if len(p.strip()) > 60]

def generate_answer(text, question):

    # 🔥 STEP 1: Handle normal conversation
    basic = basic_chat(question)
    if basic:
        return basic

    # 🔥 STEP 2: Continue AI logic
    text = clean_text(text)
    paragraphs = split_paragraphs(text)

    if not paragraphs:
        return "❌ No study content found."

    keywords = question.lower().split()

    best_para = None
    best_score = 0

    for p in paragraphs:
        score = sum(1 for w in keywords if w in p)

        if score > best_score:
            best_score = score
            best_para = p

    if not best_para:
        best_para = paragraphs[0]

    sentences = re.split(r'[.]', best_para)
    short = ". ".join(sentences[:2])

    return f"""
📘 Answer:

{short.strip()}.

💡 Explanation:
This is based on your study material.
"""