"""Сценарии для каждой возрастной группы.

Принцип отбора: только то, что ребёнок реально скажет в жизни (вежливые слова, просьбы,
«не понимаю», еда, здоровье, поездки), а не экзотика.

Чтобы добавить сценарий: допиши словарь в нужный список.
  id          уникальный код
  title       текст кнопки
  goal        что ребёнок должен сделать (видит ИИ, не ребёнок)
  opening     первая реплика Мисс Лили (по-английски)
  opening_ru  её перевод на русский (подпись под голосовым и для родителей)
  words       ключевые слова и фразы (попадают в словарик на повторение)
Фамилию, адрес, школу, телефон не спрашиваем никогда. Имя можно придумать.
"""

SCENARIOS = {
    "4_6": [
        {"id": "me", "title": "🙋 Меня зовут…",
         "goal": "Say 'My name is ...' (any name, a pretend one is fine) and 'I'm ... years old' with a number.",
         "opening": "Hello! I'm Miss Lily. 🌸 What's your name? Any name you like, even a pretend one! 🎭",
         "opening_ru": "Привет! Я мисс Лили. Как тебя зовут? Можно любое имя, даже придуманное!",
         "words": ["my name is", "I'm five", "years old", "nice to meet you"]},
        {"id": "greet", "title": "👋 Привет и пока",
         "goal": "Say hello, goodbye, please and thank you.",
         "opening": "Hello! 👋 Say: HELLO!",
         "opening_ru": "Привет! Скажи: «hello»!",
         "words": ["hello", "goodbye", "please", "thank you", "sorry"]},
        {"id": "animals", "title": "🐶 Животные",
         "goal": "Name 3 animals and the sound they make.",
         "opening": "Look! 🐱 What is it? A cat? Say: CAT!",
         "opening_ru": "Смотри! Кто это? Кошка? Скажи: «cat»!",
         "words": ["cat", "dog", "cow", "duck", "fish"]},
        {"id": "food_kid", "title": "🍎 Еда и питьё",
         "goal": "Ask for food or a drink with 'please' (e.g. 'Water, please').",
         "opening": "Are you hungry? 🍎 Say: APPLE, please!",
         "opening_ru": "Ты хочешь есть? Скажи: «apple, please» (яблоко, пожалуйста)!",
         "words": ["apple", "milk", "water", "bread", "I want"]},
        {"id": "body", "title": "🖐 Моё тело",
         "goal": "Touch and name 3 body parts.",
         "opening": "Touch your NOSE! 👃 Say: NOSE!",
         "opening_ru": "Потрогай свой нос! Скажи: «nose»!",
         "words": ["nose", "eyes", "hands", "head", "mouth"]},
        {"id": "colors", "title": "🌈 Цвета",
         "goal": "Name 3 colors.",
         "opening": "This apple is RED. 🍎 Say: RED!",
         "opening_ru": "Это яблоко КРАСНОЕ. Скажи: «red»!",
         "words": ["red", "blue", "green", "yellow"]},
        {"id": "numbers", "title": "🔢 Считаем",
         "goal": "Count from 1 to 5.",
         "opening": "Let's count! ⭐ ONE! Say: ONE!",
         "opening_ru": "Давай считать! ОДИН! Скажи: «one»!",
         "words": ["one", "two", "three", "four", "five"]},
        {"id": "family", "title": "👨‍👩‍👧 Семья",
         "goal": "Say mom, dad and one more family word.",
         "opening": "Who is it? 👩 MOM! Say: MOM!",
         "opening_ru": "Кто это? МАМА! Скажи: «mom»!",
         "words": ["mom", "dad", "sister", "brother", "grandma"]},
        {"id": "clothes", "title": "👟 Одежда",
         "goal": "Name 3 clothes and say 'I have a ...'.",
         "opening": "Look at my hat! 🧢 Say: HAT!",
         "opening_ru": "Смотри, моя шапка! Скажи: «hat»!",
         "words": ["hat", "shoes", "socks", "coat", "I have"]},
    ],
    "7_9": [
        {"id": "me", "title": "🙋 Меня зовут…",
         "goal": "Say 'My name is ...' (any name, a pretend one is fine), 'I'm ... years old', and ask 'And you?'.",
         "opening": "Hi! I'm Miss Lily. 🌸 What's your name? You can use a pretend name!",
         "opening_ru": "Привет! Я мисс Лили. Как тебя зовут? Можно назвать придуманное имя!",
         "words": ["my name is", "I'm ... years old", "nice to meet you", "and you?"]},
        {"id": "hello", "title": "👋 Привет, как дела?",
         "goal": "Say hello, say how you feel today and ask 'How are you?' back.",
         "opening": "Hi! I'm Miss Lily 👋. How are you today?",
         "opening_ru": "Привет! Я мисс Лили. Как у тебя дела сегодня?",
         "words": ["hello", "I'm fine", "how are you", "friend"]},
        {"id": "polite", "title": "🙏 Волшебные слова",
         "goal": "Use please, thank you, sorry and 'Can I have ... ?' in a mini-dialogue.",
         "opening": "Imagine you are at a party 🎉. You want some juice. What do you say?",
         "opening_ru": "Представь, что ты на празднике. Ты хочешь сок. Что скажешь?",
         "words": ["please", "thank you", "sorry", "excuse me", "Can I have...?"]},
        {"id": "classroom", "title": "🎒 Как сказать в классе",
         "goal": "Use 'I don't understand', 'Can you repeat, please?' and 'How do you say ... in English?'.",
         "opening": "Oh no, I spoke too fast! 😅 What can you say if you don't understand?",
         "opening_ru": "Ой, я говорю слишком быстро! Что можно сказать, если ты не понял(а)?",
         "words": ["I don't understand", "Can you repeat?", "How do you say...?", "I know", "pencil"]},
        {"id": "feel", "title": "😊 Как я себя чувствую",
         "goal": "Say how you feel (happy, tired, hungry...) and ask for help if something hurts.",
         "opening": "How do you feel right now? 😊 Happy? Tired? Hungry?",
         "opening_ru": "Как ты себя чувствуешь? Весело? Устал(а)? Голоден(а)?",
         "words": ["happy", "tired", "hungry", "thirsty", "my tummy hurts"]},
        {"id": "pet", "title": "🐾 Мой питомец",
         "goal": "Describe a pet or favourite animal in 2–3 sentences.",
         "opening": "Do you have a pet? 🐶🐱🐹",
         "opening_ru": "У тебя есть питомец?",
         "words": ["pet", "I have", "small", "big", "funny"]},
        {"id": "food", "title": "🍕 Любимая еда",
         "goal": "Say what you like and don't like to eat and order a snack politely.",
         "opening": "I love pizza! 🍕 What food do you like?",
         "opening_ru": "Я обожаю пиццу! А какая еда нравится тебе?",
         "words": ["I like", "I don't like", "pizza", "ice cream", "I'd like..."]},
        {"id": "weather", "title": "☀️ Погода и одежда",
         "goal": "Describe the weather and say what to wear.",
         "opening": "Look outside! ☀️ What's the weather like today?",
         "opening_ru": "Посмотри в окно! Какая сегодня погода?",
         "words": ["sunny", "rainy", "cold", "hot", "windy"]},
        {"id": "toys", "title": "🧸 Игрушки и игры",
         "goal": "Name a favourite toy or game and say why, invite a friend to play.",
         "opening": "What is your favourite toy or game? 🧸",
         "opening_ru": "Какая у тебя любимая игрушка или игра?",
         "words": ["toy", "play", "game", "favourite", "Let's play!"]},
    ],
    "10_12": [
        {"id": "me", "title": "🙋 Знакомство",
         "goal": "Introduce yourself: name (a pretend one is fine), age, country, one hobby; ask 2 questions back.",
         "opening": "Hi! I'm Miss Lily. 🌸 Let's introduce ourselves! What's your name? A pretend name is fine.",
         "opening_ru": "Привет! Я мисс Лили. Давай познакомимся! Как тебя зовут? Можно придуманное имя.",
         "words": ["my name is", "I'm from...", "I'm ... years old", "nice to meet you", "and you?"]},
        {"id": "school", "title": "🏫 Новый одноклассник",
         "goal": "Have a short chat: school subjects, what you like, ask 2 questions back.",
         "opening": "Hi! I'm Sam, I'm new here 😊. Do you like your school?",
         "opening_ru": "Привет! Я Сэм, я здесь новенький. Тебе нравится твоя школа?",
         "words": ["subject", "break", "teacher", "I like", "favourite"]},
        {"id": "classroom", "title": "🙋 Живой английский на уроке",
         "goal": "Use: 'Can you repeat that?', 'What does ... mean?', 'How do you spell it?', 'I don't know'.",
         "opening": "Let's play teacher! 🙋 I say a hard word. What do you ask me?",
         "opening_ru": "Давай играть в учителя! Я скажу трудное слово. Что ты у меня спросишь?",
         "words": ["What does it mean?", "How do you spell it?", "Can you repeat that?", "I don't know"]},
        {"id": "cafe", "title": "🍔 В кафе",
         "goal": "Order food and a drink politely and ask for the bill.",
         "opening": "Hello! Welcome to our café 🍔. What would you like?",
         "opening_ru": "Здравствуйте! Добро пожаловать в наше кафе. Что бы вы хотели?",
         "words": ["I'd like...", "menu", "Can I have...?", "the bill", "delicious"]},
        {"id": "shop", "title": "🛒 В магазине",
         "goal": "Ask the price, ask for another size or colour and pay politely.",
         "opening": "Hello! Welcome to the shop 🛒. Can I help you?",
         "opening_ru": "Здравствуйте! Добро пожаловать в магазин. Чем могу помочь?",
         "words": ["How much is it?", "too expensive", "bigger", "smaller", "I'll take it"]},
        {"id": "help", "title": "🆘 Попросить о помощи",
         "goal": "Politely ask a grown-up for help or directions: 'Excuse me, where is...?', 'I'm lost'.",
         "opening": "Excuse me? 🙋 You look lost. Can I help you?",
         "opening_ru": "Простите? Вы выглядите потерявшимся. Могу я вам помочь?",
         "words": ["Excuse me", "Where is...?", "I'm lost", "Can you help me?", "turn left"]},
        {"id": "doctor", "title": "🩺 Если мне плохо",
         "goal": "Tell a doctor or a grown-up what hurts and since when.",
         "opening": "Hello! I'm the school nurse 🩺. What's the matter?",
         "opening_ru": "Здравствуй! Я школьная медсестра. Что случилось?",
         "words": ["headache", "sore throat", "I feel sick", "it hurts", "I need a doctor"]},
        {"id": "hobby", "title": "⚽ Хобби",
         "goal": "Talk about a hobby: what, how often, why you like it.",
         "opening": "What do you like doing after school?",
         "opening_ru": "Чем ты любишь заниматься после школы?",
         "words": ["hobby", "after school", "every weekend", "because", "I'm good at..."]},
        {"id": "weekend", "title": "🏞 Мои выходные",
         "goal": "Tell what you did last weekend in 3 sentences (past simple).",
         "opening": "Hey! What did you do last weekend?",
         "opening_ru": "Привет! Что ты делал(а) на прошлых выходных?",
         "words": ["went", "saw", "played", "was", "with my family"]},
    ],
    "13_16": [
        {"id": "intro", "title": "🌍 Знакомство в онлайн-лагере",
         "goal": "Introduce yourself (any name you like, age, country) and your interests, ask 2 questions back.",
         "opening": "Hey! Welcome to the international teen camp 🌍. What's your name (any name works!) and what are you into?",
         "opening_ru": "Привет! Добро пожаловать в международный лагерь для подростков. Как тебя зовут (подойдёт любое имя) и чем ты увлекаешься?",
         "words": ["What are you into?", "I'm into...", "same here", "nice to meet you"]},
        {"id": "opinion", "title": "💬 Высказать мнение",
         "goal": "Give an opinion, agree or disagree politely and give one reason.",
         "opening": "Quick question: do you think homework is useful? 📚",
         "opening_ru": "Быстрый вопрос: как ты думаешь, домашние задания полезны?",
         "words": ["I think...", "I agree", "I disagree", "That's a good point", "because"]},
        {"id": "social", "title": "📱 Видео и соцсети",
         "goal": "Talk about videos, channels or apps you like and why, using modern vocabulary.",
         "opening": "What kind of videos do you watch most? 📱",
         "opening_ru": "Какие видео ты смотришь чаще всего?",
         "words": ["content", "follow", "trending", "go viral", "subscribe"]},
        {"id": "games", "title": "🎮 Игры и стримы",
         "goal": "Recommend a game: what it is, why it's fun, who to play with.",
         "opening": "Yo! What are you playing these days? 🎮",
         "opening_ru": "Йоу! Во что ты сейчас играешь?",
         "words": ["recommend", "level up", "multiplayer", "worth it", "addictive"]},
        {"id": "music", "title": "🎧 Музыка и кино",
         "goal": "Describe a song or film you like and recommend it.",
         "opening": "What's on your playlist right now? 🎧",
         "opening_ru": "Что сейчас в твоём плейлисте?",
         "words": ["playlist", "vibe", "lyrics", "plot", "recommend"]},
        {"id": "travel", "title": "✈️ В аэропорту",
         "goal": "Handle check-in: show passport, answer about luggage, ask where the gate is.",
         "opening": "Good afternoon! Can I see your passport, please?",
         "opening_ru": "Добрый день! Можно ваш паспорт, пожалуйста?",
         "words": ["check in", "boarding pass", "luggage", "gate", "delayed"]},
        {"id": "problem", "title": "🧳 Решить проблему в поездке",
         "goal": "Politely explain a problem (lost bag, missed train, wrong order) and ask for a solution.",
         "opening": "Hello, how can I help you? You look worried 😟",
         "opening_ru": "Здравствуйте, чем могу помочь? Вы выглядите обеспокоенным.",
         "words": ["I have a problem", "I lost my...", "Could you help me?", "missed", "refund"]},
        {"id": "exam", "title": "📝 Устный экзамен",
         "goal": "Answer an exam-style question with 4–5 sentences and an opinion.",
         "opening": "Let's practise for your speaking exam. "
                    "Topic: Is social media good for teenagers? What do you think?",
         "opening_ru": "Давай потренируемся к устному экзамену. "
                       "Тема: полезны ли соцсети подросткам? Что ты думаешь?",
         "words": ["in my opinion", "on the other hand", "for example", "I agree", "to sum up"]},
    ],
}


# Что ребёнок теперь умеет (по-русски, для раздела «Я умею» и отчёта родителю)
CAN_DO = {
    "4_6:me": "сказать, как меня зовут и сколько мне лет",
    "4_6:greet": "поздороваться, попрощаться и сказать «пожалуйста» и «спасибо»",
    "4_6:animals": "назвать животных",
    "4_6:food_kid": "попросить еду или питьё",
    "4_6:body": "назвать части тела",
    "4_6:colors": "назвать цвета",
    "4_6:numbers": "посчитать до пяти",
    "4_6:family": "назвать членов семьи",
    "4_6:clothes": "назвать одежду",
    "7_9:me": "представиться и сказать свой возраст",
    "7_9:hello": "поздороваться и сказать, как дела",
    "7_9:polite": "вежливо попросить и поблагодарить",
    "7_9:classroom": "сказать «Я не понимаю» и попросить повторить",
    "7_9:feel": "сказать, как я себя чувствую",
    "7_9:pet": "рассказать о питомце",
    "7_9:food": "сказать, что люблю есть, и заказать перекус",
    "7_9:weather": "описать погоду",
    "7_9:toys": "рассказать о любимой игрушке и позвать играть",
    "10_12:me": "представиться и рассказать о себе",
    "10_12:school": "поболтать с новым одноклассником",
    "10_12:classroom": "спросить «Что это значит?» и попросить повторить",
    "10_12:cafe": "сделать заказ в кафе",
    "10_12:shop": "спросить цену в магазине",
    "10_12:help": "попросить о помощи и спросить дорогу",
    "10_12:doctor": "объяснить, что болит",
    "10_12:hobby": "рассказать о хобби",
    "10_12:weekend": "рассказать, как провёл выходные",
    "13_16:intro": "познакомиться и поддержать беседу",
    "13_16:opinion": "высказать мнение и вежливо не согласиться",
    "13_16:social": "поговорить о видео и соцсетях",
    "13_16:games": "порекомендовать игру",
    "13_16:music": "рассказать о музыке и кино",
    "13_16:travel": "пройти регистрацию в аэропорту",
    "13_16:problem": "объяснить проблему в поездке и попросить помощи",
    "13_16:exam": "ответить на вопрос устного экзамена",
}
for _key, _group in SCENARIOS.items():
    for _s in _group:
        _s["can_do"] = CAN_DO.get(f"{_key}:{_s['id']}", "")


# Сколько слов из списка ребёнок должен реально произнести, чтобы задание можно было засчитать.
HEARD_MIN = {"4_6:numbers": 5, "4_6:greet": 4, "4_6:animals": 3, "4_6:colors": 3, "4_6:body": 3, "4_6:family": 3}

from .curriculum import LESSONS  # noqa: E402  (данные программы обучения лежат отдельно)

for _key, _group in SCENARIOS.items():
    for _s in _group:
        _lesson = LESSONS.get(f"{_key}:{_s['id']}", {})
        _s["learn"] = _lesson.get("learn", [])
        _s["mission"] = _lesson.get("mission", "")
        _s["heard_min"] = HEARD_MIN.get(f"{_key}:{_s['id']}", 0)


def list_scenarios(age_key: str) -> list[dict]:
    return SCENARIOS.get(age_key, [])


def get_scenario(age_key: str, scenario_id: str) -> dict | None:
    for s in list_scenarios(age_key):
        if s["id"] == scenario_id:
            return s
    return None
