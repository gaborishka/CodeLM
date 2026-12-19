"""Create the demonstration using exact excerpts from the tested example."""
from pathlib import Path
import json
from hashlib import sha256

root = Path(__file__).parent
src = root.joinpath("bonus.py").read_bytes()
lines = src.decode().splitlines()
scenes = []


def step(target, say):
    return dict(target=target, say=say)


def code(title, a, b, *beats):
    scenes.append(dict(title=title, source=f"bonus.py  ·  {a}–{b}",
                       code="\n".join(lines[a-1:b]), beats=beats))


def tickets(title, end, *beats):
    scenes.append(dict(title=title, tickets=["B42", "+10", "балів"],
                       resolved=end, beats=beats))


tickets("Одна оплата. Два бонуси.", False,
        step("1", "Дивись, я оплатив одне бронювання й отримав десять балів."),
        step("2", "А ось ще десять. Бачиш? Номер події той самий."))
code("Звідки взялися зайві бали?", 31, 32,
     step("db.add", "Платіжний сервіс повторно надіслав підтвердження. А ми щоразу додавали бали."))
code("Чому саме ID події?", 35, 39,
     step("event.id", "Я додав перевірку за номером події. Ось тут ми записуємо його вперше."),
     step("return", "Прийшла та сама подія? Виходимо тут."),
     step("event.user", "У другої оплати буде інший номер. Отже, той самий клієнт зможе отримати ще один бонус."))
code("А якщо обидві копії прийдуть разом?", 22, 23,
     step("INSERT", "Я одразу пробую записати номер у базу. У цій таблиці він унікальний."),
     step("ON CONFLICT(id) DO NOTHING", "База відхилить дубль. Я запустив два обробники одночасно й отримав рівно десять балів."))
code("А якщо після запису стався збій?", 35, 39,
     step("db.add", "Якби ми зберегли номер окремо, повторну спробу було б заблоковано. Клієнт залишився б без балів."),
     step("db.transaction()", "Тому я об’єднав обидва записи в одну транзакцію. Якщо другий не вдасться, скасується й перший."))
tickets("Одна оплата. Один бонус.", True,
        step("2", "Перевірив це в тесті. Під час нарахування викликав помилку, а потім повторив доставку."),
        step("1", "І ось результат. На балансі рівно десять балів."))
data = dict(title="Бонус за бронювання", lang="uk-UA",
            revision="Демо  /  bonus.py  ·  "+sha256(src).hexdigest()[:8],
            evidence="python3 examples/test_bonus.py -v · 4/4 · SQLite",
            scenes=scenes)
root.joinpath("bonus.json").write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
