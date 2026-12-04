"""Сценарии для каждой возрастной группы.

Чтобы добавить сценарий — просто допиши словарь в нужный список.
  id       — уникальный код
  title    — текст кнопки
  goal     — что ребёнок должен сделать (видит бот, не ребёнок)
  opening  — первая реплика бота
  words    — ключевые слова сценария (попадут в словарик)
"""

SCENARIOS = {
    "4_6": [
        {"id": "animals", "title": "🐶 Животные",
         "goal": "Name 3 animals and the sound they make.",
         "opening": "Hello! 👋 Look! 🐱 What is it? A cat? Say: CAT!",
         "words": ["cat", "dog", "cow", "duck", "fish"]},
        {"id": "colors", "title": "🌈 Цвета",
         "goal": "Name 3 colors.",
         "opening": "Hi! 🍎 This apple is RED. Say: RED!",
         "words": ["red", "blue", "green", "yellow"]},
        {"id": "numbers", "title": "🔢 Считаем",
         "goal": "Count from 1 to 5.",
         "opening": "Let's count! ⭐ ONE! Say: ONE!",
         "words": ["one", "two", "three", "four", "five"]},
        {"id": "family", "title": "👨‍👩‍👧 Семья",
         "goal": "Say mom, dad and one more family word.",
         "opening": "Hello! 👩 Who is it? MOM! Say: MOM!",
         "words": ["mom", "dad", "sister", "brother", "grandma"]},
    ],
    "7_9": [
        {"id": "hello", "title": "👋 Знакомство",
         "goal": "Say hello, your first name and age, ask 'How are you?'.",
         "opening": "Hi! I'm Miss Lily 👋. How are you today?",
         "words": ["hello", "name", "years old", "friend"]},
        {"id": "pet", "title": "🐾 Мой питомец",
         "goal": "Describe a pet or favourite animal in 2–3 sentences.",
         "opening": "Do you have a pet? 🐶🐱🐹",
         "words": ["pet", "have", "small", "big", "funny"]},
        {"id": "food", "title": "🍕 Любимая еда",
         "goal": "Say what you like and don't like to eat.",
         "opening": "I love pizza! 🍕 What food do you like?",
         "words": ["like", "don't like", "pizza", "apple", "ice cream"]},
        {"id": "toys", "title": "🧸 Игрушки и игры",
         "goal": "Name a favourite toy or game and say why.",
         "opening": "What is your favourite toy? 🧸",
         "words": ["toy", "play", "ball", "game", "favourite"]},
    ],
    "10_12": [
        {"id": "school", "title": "🏫 Новый одноклассник",
         "goal": "Introduce yourself to a new classmate and ask 3 questions.",
         "opening": "Hi! I'm Sam, I'm new here 😊. Do you like your school?",
         "words": ["classmate", "subject", "break", "teacher"]},
        {"id": "shop", "title": "🛒 В магазине",
         "goal": "Buy a snack: ask the price and say thank you.",
         "opening": "Hello! Welcome to the shop 🛒. Can I help you?",
         "words": ["how much", "please", "change", "bag"]},
        {"id": "hobby", "title": "⚽ Хобби",
         "goal": "Talk about your hobby: what, when, why you like it.",
         "opening": "What do you like doing after school?",
         "words": ["hobby", "after school", "every weekend", "because"]},
        {"id": "weekend", "title": "🏞 Мои выходные",
         "goal": "Tell about last weekend using Past Simple.",
         "opening": "Hey! What did you do last weekend?",
         "words": ["went", "saw", "played", "was"]},
    ],
    "13_16": [
        {"id": "games", "title": "🎮 Игры и стримы",
         "goal": "Discuss a favourite game and recommend it.",
         "opening": "Yo! What are you playing these days? 🎮",
         "words": ["recommend", "level up", "multiplayer", "worth it"]},
        {"id": "music", "title": "🎧 Музыка и кино",
         "goal": "Talk about music or a film you like and explain why.",
         "opening": "What's on your playlist right now?",
         "words": ["playlist", "vibe", "lyrics", "plot"]},
        {"id": "travel", "title": "✈️ Путешествие",
         "goal": "Handle a situation at the airport or hotel.",
         "opening": "Good afternoon! Can I see your passport, please?",
         "words": ["check in", "boarding pass", "luggage", "delay"]},
        {"id": "exam", "title": "📝 Устный экзамен",
         "goal": "Answer an exam-style question with 4–5 sentences and an opinion.",
         "opening": "Let's practise for your speaking exam. "
                    "Topic: Is social media good for teenagers? What do you think?",
         "words": ["in my opinion", "on the other hand", "for example", "I agree"]},
    ],
}


def list_scenarios(age_key: str) -> list[dict]:
    return SCENARIOS.get(age_key, [])


def get_scenario(age_key: str, scenario_id: str) -> dict | None:
    for s in list_scenarios(age_key):
        if s["id"] == scenario_id:
            return s
    return None


# Перевод первой реплики (для подписи под голосовым и для родителей)
OPENING_RU = {
    "animals": "Привет! Смотри! Кто это? Кошка? Скажи: «cat»!",
    "colors": "Привет! Это яблоко КРАСНОЕ. Скажи: «red»!",
    "numbers": "Давай считать! ОДИН! Скажи: «one»!",
    "family": "Привет! Кто это? МАМА! Скажи: «mom»!",
    "hello": "Привет! Я мисс Лили. Как у тебя дела сегодня?",
    "pet": "У тебя есть питомец?",
    "food": "Я обожаю пиццу! А какая еда нравится тебе?",
    "toys": "Какая у тебя любимая игрушка?",
    "school": "Привет! Я Сэм, я здесь новенький. Тебе нравится твоя школа?",
    "shop": "Здравствуйте! Добро пожаловать в магазин. Чем могу помочь?",
    "hobby": "Чем ты любишь заниматься после школы?",
    "weekend": "Привет! Что ты делал(а) на прошлых выходных?",
    "games": "Йоу! Во что ты сейчас играешь?",
    "music": "Что сейчас в твоём плейлисте?",
    "travel": "Добрый день! Можно ваш паспорт, пожалуйста?",
    "exam": "Давай потренируемся к устному экзамену. Тема: полезны ли соцсети подросткам? Что ты думаешь?",
}
for _group in SCENARIOS.values():
    for _s in _group:
        _s["opening_ru"] = OPENING_RU.get(_s["id"], "")
