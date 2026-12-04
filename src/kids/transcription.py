"""Русская подсказка «как читать» к английским фразам программы (написана вручную, не ИИ).

Это только подпорка: русские буквы не передают звуки точно, главное это голос мисс Лили.
Показываем по кнопке и только тем, кто уже читает по-русски (7–9, 10–12, 13–16).
"""

import re

READ_AGES = {"7_9", "10_12", "13_16"}

RAW = {
    # 7–9
    "Hello! How are you?": "хэлоу! хау а ю?",
    "I'm fine, thank you.": "айм файн, сэнк ю.",
    "And you?": "энд ю?",
    "Goodbye!": "гудбай!",
    "My name is...": "май нэйм из...",
    "I'm eight years old.": "айм эйт йиэз оулд.",
    "Nice to meet you!": "найс ту мит ю!",
    "Please.": "плиз.",
    "Thank you very much!": "сэнк ю вэри мач!",
    "Sorry!": "сори!",
    "Excuse me.": "икскьюз ми.",
    "Can I have some water, please?": "кэн ай хэв сам вотэ, плиз?",
    "I don't understand.": "ай доунт андестэнд.",
    "Can you repeat, please?": "кэн ю рипит, плиз?",
    "How do you say it in English?": "хау ду ю сэй ит ин инглиш?",
    "I know!": "ай ноу!",
    "I'm happy.": "айм хэпи.",
    "I'm tired.": "айм тайэд.",
    "I'm hungry.": "айм хангри.",
    "My tummy hurts.": "май тами хётс.",
    "I like pizza.": "ай лайк питса.",
    "I don't like fish.": "ай доунт лайк фиш.",
    "I'd like an apple, please.": "айд лайк эн эпл, плиз.",
    "Delicious!": "дилишес!",
    "I have a dog.": "ай хэв э дог.",
    "It's small.": "итс смол.",
    "It's funny.": "итс фани.",
    "I love my pet.": "ай лав май пет.",
    "This is my toy.": "зис из май той.",
    "Let's play!": "летс плэй!",
    "My favourite game is...": "май фэйворит гэйм из...",
    "Your turn!": "ё тён!",
    "It's sunny.": "итс сани.",
    "It's rainy.": "итс рэйни.",
    "It's cold.": "итс коулд.",
    "It's hot.": "итс хот.",
    # 10–12
    "My name is... and I'm eleven.": "май нэйм из... энд айм илэвн.",
    "I'm from Belarus.": "айм фром беларусь.",
    "What about you?": "вот эбаут ю?",
    "What's your favourite subject?": "вотс ё фэйворит сабджикт?",
    "My favourite subject is art.": "май фэйворит сабджикт из арт.",
    "Do you like school?": "ду ю лайк скул?",
    "It's break time.": "итс брэйк тайм.",
    "Can you repeat that, please?": "кэн ю рипит зэт, плиз?",
    "What does it mean?": "вот даз ит мин?",
    "How do you spell it?": "хау ду ю спел ит?",
    "I don't know.": "ай доунт ноу.",
    "I'd like a sandwich, please.": "айд лайк э сэнвидж, плиз.",
    "Can I have some water?": "кэн ай хэв сам вотэ?",
    "The bill, please.": "зэ бил, плиз.",
    "It's delicious!": "итс дилишес!",
    "How much is it?": "хау мач из ит?",
    "It's too expensive.": "итс ту икспенсив.",
    "Do you have a bigger one?": "ду ю хэв э бигэ уан?",
    "I'll take it.": "айл тэйк ит.",
    "Excuse me, where is the toilet?": "икскьюз ми, уэр из зэ тойлет?",
    "Can you help me, please?": "кэн ю хэлп ми, плиз?",
    "I'm lost.": "айм лост.",
    "Turn left.": "тён лефт.",
    "I have a headache.": "ай хэв э хэдэйк.",
    "I have a sore throat.": "ай хэв э сор сроут.",
    "I feel sick.": "ай фил сик.",
    "It hurts here.": "ит хётс хиэ.",
    "I like drawing.": "ай лайк дроуин.",
    "I play football every weekend.": "ай плэй футбол эври уикэнд.",
    "I'm good at swimming.": "айм гуд эт свимин.",
    "Because it's fun.": "бикоз итс фан.",
    "I went to the park.": "ай уэнт ту зэ парк.",
    "I played with my friends.": "ай плэйд уиз май френдз.",
    "It was fun.": "ит воз фан.",
    "What did you do?": "вот дид ю ду?",
    # 13–16
    "What are you into?": "вот а ю инту?",
    "I'm really into music.": "айм рили инту мьюзик.",
    "Same here!": "сэйм хиэ!",
    "I think that...": "ай синк зэт...",
    "I agree with you.": "ай агри уиз ю.",
    "I see your point, but I disagree.": "ай си ё пойнт, бат ай дисагри.",
    "That's a good point.": "зэтс э гуд пойнт.",
    "Here is my passport.": "хиэ из май пасспорт.",
    "I have one suitcase.": "ай хэв уан сьюткэйс.",
    "Where is the gate?": "уэр из зэ гэйт?",
    "My flight is delayed.": "май флайт из дилэйд.",
    "I have a problem.": "ай хэв э проблем.",
    "I lost my bag.": "ай лост май бэг.",
    "Could you help me, please?": "куд ю хэлп ми, плиз?",
    "I'd like a refund.": "айд лайк э рифанд.",
    "I follow this channel.": "ай фолоу зис чэнл.",
    "It went viral.": "ит уэнт вайрэл.",
    "The content is interesting.": "зэ контент из интрестин.",
    "It's trending.": "итс трэндин.",
    "I recommend this game.": "ай рекомэнд зис гэйм.",
    "It's worth playing.": "итс вёс плэйин.",
    "It's addictive.": "итс эдиктив.",
    "Let's team up!": "летс тим ап!",
    "What's your favourite song?": "вотс ё фэйворит сонг?",
    "I love the lyrics.": "ай лав зэ лирикс.",
    "The film has a great plot.": "зэ филм хэз э грэйт плот.",
    "I'd recommend it.": "айд рекомэнд ит.",
    "In my opinion...": "ин май опиньен...",
    "For example...": "фор игзампл...",
    "On the other hand...": "он зи азэ хэнд...",
    "To sum up...": "ту сам ап...",
}


def _key(text: str) -> str:
    return " ".join(re.findall(r"[a-z']+", (text or "").lower().replace("’", "'")))


_INDEX = {_key(k): v for k, v in RAW.items()}


def read_hint(english: str, age_key: str | None) -> str | None:
    """Русская подсказка к фразе или None (нет подсказки или возраст её не требует)."""
    if age_key not in READ_AGES:
        return None
    return _INDEX.get(_key(english))
