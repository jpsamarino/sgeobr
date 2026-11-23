import re
from pathlib import Path

try:
    from .text import text_to_ascii
except ImportError:
    from utils.text import text_to_ascii


# Caminhos para os arquivos de palavras brasileiras (na mesma pasta do módulo)
_PALAVRAS_FILE = Path(__file__).parent / "palavras.txt"
_BR_UTF8_FILE = Path(__file__).parent / "br-utf8.txt"


def _load_br_words() -> list[str]:
    """Carrega palavras do português brasileiro dos arquivos de palavras."""
    all_br_words = []

    if _PALAVRAS_FILE.exists():
        with open(_PALAVRAS_FILE, "r", encoding="utf-8") as f:
            all_br_words = [line.replace("\n", "").lower() for line in f]

    if _BR_UTF8_FILE.exists():
        with open(_BR_UTF8_FILE, "r", encoding="utf-8") as f:
            all_br_words = all_br_words + [line.replace("\n", "").lower() for line in f]

    return all_br_words


def _build_special_words_dict():
    """Constrói o dicionário de palavras especiais brasileiras (ASCII -> Com acentos)."""
    all_br_words = _load_br_words()
    all_br_words = [*set(all_br_words)]

    dic_special_words_br = {}
    ban_words_tparte = {}

    for word in all_br_words:
        asc_word = text_to_ascii(word)
        if dic_special_words_br.get(asc_word):
            if dic_special_words_br[asc_word] != word:
                del dic_special_words_br[asc_word]
                ban_words_tparte[asc_word] = True
        elif len(asc_word) >= 3 and (not ban_words_tparte.get(asc_word)):
            dic_special_words_br[asc_word] = word

    return dic_special_words_br


# Dicionário de palavras especiais brasileiras (carregado na importação)
_DIC_SPECIAL_WORDS_BR = _build_special_words_dict()

# Regex para identificar conectores em português (artigos, preposições, etc)
_VALID_CONECTOR_REGEX = re.compile(r"\s((([aeiouAEIOU]\w)|(\w[aeiouAEIOU]))|[aeAE])\s")


def add_br_special_characters(word: str) -> str:
    """
    Adiciona caracteres especiais brasileiros a uma palavra.

    Recebe uma palavra sem acentos (ASCII) e retorna a versão com acentos,
    utilizando o dicionário de palavras brasileiras.

    Args:
        word: Palavra em ASCII (sem acentos)

    Returns:
        Palavra com acentos corretos em português, ou a palavra original
        em minúsculas se não encontrada no dicionário
    """
    return _DIC_SPECIAL_WORDS_BR.get(word.lower(), word.lower())


def title_case(text: str, conector_regex=_VALID_CONECTOR_REGEX) -> str:
    """
    Converte texto para Title Case correto em português.

    Aplica title case normal e depois corrige conectores e preposições
    que não devem ser capitalizados.

    Args:
        text: Texto a ser convertido
        conector_regex: Regex para identificar conectores que devem
                        permanecer em minúsculas

    Returns:
        Texto convertido para title case com regras português
    """
    normal_title = text.title()
    return re.sub(
        conector_regex,
        lambda mo: mo.group(0)[0].upper() + mo.group(0)[1:].lower(),
        normal_title,
    )


def add_br_special_address(text: str) -> str:
    """
    Adiciona acentuação brasileira correta a um endereço.

    Recebe um endereço (potencialmente sem acentos) e retorna o
    endereço com acentos corretos e formatação title case.

    Args:
        text: Endereço sem acentos ou com acentos incorretos

    Returns:
        Endereço com acentos corretos e title case aplicado

    Example:
        >>> add_br_special_address("RUA DA PAIXAO")
        'Rua da Paixão'
        >>> add_br_special_address("AVENIDA BRASIL")
        'Avenida Brasil'
    """
    words = text.split(" ")
    new_words = []
    for word in words:
        new_words.append(add_br_special_characters(word))
    phrase = " ".join(new_words)
    return title_case(phrase)
