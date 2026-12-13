"""Stable bilingual genre IDs shared by storage and every metadata provider.
Unknown/custom values are deliberately retained rather than guessed or discarded.
"""
import unicodedata
import re

# Canonical English ID, Russian display name, aliases (English/Russian).
ROWS = [
('Action','Боевик','Экшен|Action Movie'),
('Adventure','Приключения','Приключенческий|Приключение'),
('Animation','Анимация','Мультфильм|Мультфильмы|Animated'),
('Comedy','Комедия','Комедийный'),
('Crime','Криминал','Криминальный'),
('Documentary','Документальный','Документальное|Документальный фильм|Документалистика'),
('Drama','Драма','Драматический'),
('Family','Семейный','Семейное'),
('Fantasy','Фэнтези','Фентези|Фэнтази'),
('History','Историческое','Historical|Исторический|История|Исторические'),
('Horror','Ужасы','Хоррор|Ужас'),
('Music','Музыка','Музыкальный'),
('Mystery','Детектив','Detective|Детективный|Мистика (детектив)'),
('Romance','Мелодрама','Романтика|Романтический|Romantic'),
('Science Fiction','Фантастика','Sci-Fi|Sci Fi|Science-Fiction|Sciencefiction|Научная фантастика|НФ'),
('Thriller','Триллер',''),
('TV Movie','Телефильм','Телевизионный фильм'),
('War','Военный','Военное|Военные'),
('Western','Вестерн',''),
('Kids','Детский','Детское|Children|Children’s'),
('Reality','Реалити','Reality TV|Реалити-шоу'),
('Sci-Fi & Fantasy','Фантастика и фэнтези','Science Fiction & Fantasy'),
('Action & Adventure','Боевик и приключения','Action and Adventure'),
('War & Politics','Война и политика','War and Politics'),
('Suspense','Саспенс','Suspenseful|Саспенс (напряжение)'),
('Sports','Спорт','Sport|Спортивный|Спортивное'),
('Supernatural','Сверхъестественное','Сверхестественное'),
('Slice of Life','Повседневность','Повседневная жизнь'),
('Award Winning','Награды','Award-Winning|Награждённое'),
('Avant Garde','Авангард','Avant-Garde'),
('Gourmet','Кулинария','Гурман|Гурмэ'),
('Erotica','Эротика','Эротический'),
('Hentai','Хентай','Хэнтай'),
('Ecchi','Этти','Эччи|Этти/Эччи'),
('Boys Love','Сёнэн-ай','Boys’ Love|Boys\' Love|BL|Shounen Ai|Shonen Ai|Shounen-ai|Shonen-ai|Сёнен-ай|Сёнэн ай|Сенен-ай'),
('Girls Love','Сёдзё-ай','Girls’ Love|Girls\' Love|GL|Shoujo Ai|Shojo Ai|Shoujo-ai|Shojo-ai|Сёдзе-ай|Сёдзё ай|Седзе-ай'),
('Shounen','Сёнэн','Shonen|Shōnen|Shônen|Сёнен|Сенэн|Шонэн|Шонен|Сёнен (сёнэн)'),
('Shoujo','Сёдзё','Shojo|Shōjo|Shôjo|Сёдзе|Шоджо|Шодзё'),
('Seinen','Сэйнэн','Сейнен|Сейнэн|Сэйнен|Сэйнэн'),
('Josei','Дзёсэй','Дзёсей|Дзесей|Дзесэй|Джосей'),
('Isekai','Исекай','Попаданцы|Другой мир'),
('Psychological','Психологическое','Психологический|Психология'),
('School','Школа','Школьное|Школьная жизнь'),
('Military','Армия','Военная тематика|Военное дело'),
('Mecha','Меха','Мека'),
('Martial Arts','Боевые искусства','Единоборства'),
('Music Video','Музыкальный клип','Клип'),
('Musical','Мюзикл',''),
('Biography','Биография','Биографический|Biographical'),
('Film Noir','Фильм-нуар','Film-Noir|Нуар|Фильм нуар'),
('Short','Короткометражный','Короткометражка|Короткометражное|Short Film'),
('News','Новости',''),
('Talk','Ток-шоу','Talk Show|Talk-Show'),
('Soap','Мыльная опера','Soap Opera'),
('Politics','Политика','Политический'),
('Adult Cast','Взрослые персонажи','Взрослые герои'),
('Anthropomorphic','Антропоморфизм','Антропоморфные персонажи'),
('CGDCT','Милые девочки','Cute Girls Doing Cute Things'),
('Childcare','Забота о детях','Уход за детьми'),
('Combat Sports','Боевые виды спорта',''),
('Crossdressing','Переодевание','Кроссдрессинг'),
('Delinquents','Хулиганы','Делинквенты'),
('Detective','Детективная тематика',''),
('Educational','Образовательное','Образовательный|Обучающее'),
('Gag Humor','Гэг-юмор','Гэги'),
('Harem','Гарем',''),
('High Stakes Game','Игра с высокими ставками','Игры с высокими ставками'),
('Idols (Female)','Айдолы (женщины)','Женские айдолы'),
('Idols (Male)','Айдолы (мужчины)','Мужские айдолы'),
('Iyashikei','Иясикэй','Иясикей'),
('Love Polygon','Любовный многоугольник','Любовный треугольник'),
('Magical Sex Shift','Магическая смена пола','Смена пола'),
('Mahou Shoujo','Махо-сёдзё','Magical Girls|Махо-сёдзе|Девочки-волшебницы'),
('Medical','Медицина','Медицинское'),
('Mythology','Мифология','Мифологический'),
('Organized Crime','Организованная преступность','Мафия'),
('Otaku Culture','Культура отаку','Отаку'),
('Parody','Пародия','Пародийный'),
('Performing Arts','Исполнительские искусства','Сценическое искусство'),
('Pets','Питомцы','Домашние животные'),
('Racing','Гонки','Автогонки'),
('Reincarnation','Реинкарнация','Перерождение'),
('Reverse Harem','Обратный гарем','Реверс-гарем'),
('Romantic Subtext','Романтический подтекст',''),
('Samurai','Самураи','Самурай'),
('Showbiz','Шоу-бизнес','Show Business'),
('Space','Космос','Космическое'),
('Strategy Game','Стратегическая игра','Стратегические игры'),
('Super Power','Суперсила','Superpower|Суперспособности|Сверхспособности'),
('Survival','Выживание',''),
('Team Sports','Командный спорт','Командные виды спорта'),
('Time Travel','Путешествия во времени','Путешествие во времени'),
('Vampire','Вампиры','Vampires|Вампир'),
('Video Game','Видеоигры','Video Games|Видеоигра|Компьютерные игры'),
('Visual Arts','Изобразительное искусство','Визуальное искусство'),
('Workplace','Работа','Рабочее место'),
('Urban Fantasy','Городское фэнтези',''),
('Villainess','Злодейка',''),
('Espionage','Шпионаж','Шпионский'),
('Dementia','Безумие',''),
('Game','Игры','Игра'),
('Magic','Магия',''),
('Police','Полиция','Полицейский'),
('Cars','Автомобили','Машины'),
('Personal Growth','Личностный рост',''),
('Stand-up','Стендап','Stand Up|Стенд-ап'),
('Concert','Концерт',''),
('Ceremony','Церемония',''),
('Game Show','Телевикторина','Телешоу'),
]
# Mystery/Detective are treated as the same filter in Cineus, as before.
ROWS = [r for r in ROWS if r[0] != 'Detective']
GENRES = {en:ru for en,ru,_ in ROWS}
DEFAULT_GENRES = ['Action', 'Adventure', 'Animation', 'Comedy', 'Crime', 'Documentary', 'Drama', 'Family', 'Fantasy', 'History', 'Horror', 'Music', 'Mystery', 'Romance', 'Science Fiction', 'Thriller', 'TV Movie', 'War', 'Western', 'Kids', 'Reality', 'Sci-Fi & Fantasy', 'Action & Adventure', 'War & Politics', 'Suspense', 'Sports', 'Supernatural', 'Slice of Life', 'Award Winning', 'Avant Garde', 'Gourmet', 'Erotica', 'Hentai', 'Ecchi', 'Boys Love', 'Girls Love', 'Shounen', 'Shoujo', 'Seinen', 'Josei']

def key(value):
    s=unicodedata.normalize('NFKD',str(value).casefold().replace('ё','е'))
    s=''.join(c for c in s if not unicodedata.combining(c))
    return re.sub(r'[^\w]+','',s,flags=re.UNICODE)

ALIASES={}
for en,ru,variants in ROWS:
    for value in (en,ru,*variants.split('|')):
        if value:
            k=key(value)
            if k in ALIASES and ALIASES[k]!=en:
                raise RuntimeError(f'Conflicting genre alias: {value}')
            ALIASES[k]=en

def canonical_genres(values):
    if isinstance(values,str): values=re.split(r'[,;\n]+',values)
    if not isinstance(values,(list,tuple)): return []
    out=[]; seen=set()
    for value in values:
        if not isinstance(value,str): continue
        value=' '.join(value.split())
        if not value: continue
        result=ALIASES.get(key(value),value)
        k=key(result) or result.casefold()
        if k not in seen: out.append(result); seen.add(k)
    return out

def provider_genres(rows):
    """Use either supplied language to identify a known genre; preserve unknown names."""
    vals=[]
    for row in rows or []:
        if isinstance(row,str): vals.append(row); continue
        if not isinstance(row,dict): continue
        choices=[v for v in (row.get('name'),row.get('russian'),row.get('genre')) if isinstance(v,str) and v.strip()]
        if choices: vals.append(next((ALIASES[key(v)] for v in choices if key(v) in ALIASES),choices[0]))
    return canonical_genres(vals)
