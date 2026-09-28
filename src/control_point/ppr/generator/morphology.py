from pymorphy3 import MorphAnalyzer


morph = MorphAnalyzer()

def is_noun(word: str) -> bool:
    """Проверяет, является ли слово существительным."""
    return "NOUN" in morph.parse(word)[0].tag

def lemma(word: str) -> str:
    """Нормальная форма слова через pymorphy."""
    return morph.parse(word)[0].normal_form