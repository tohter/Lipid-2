"""GraphMemory: граф памяти поверх StorageManager (SDR-индекс, синапсы)."""
import json
import os
import sys
from typing import Dict, List, Tuple, Optional

# Позволяет запускать модуль как скрипт (python3 core/graph.py), а не только как пакет.
if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.sdr import SDR1024, prewarm
from core.index import SdrIndex
from core.storage import StorageManager, NodeType, RelationType
from core.synapses import SynapseList


class NoSurfaceForms:
    """
    Заглушка сведения поверхностных форм («флюгера» -> «флюгер").

    ПОЧЕМУ ОНА ВООБЩЕ НУЖНА (граница языка, IR шаг A2.1). Ядро по закону не
    имеет права импортировать язык: сведения русских падежей — решение,
    принятое по-русски. Значит резолвер обязан ПРИХОДИТЬ ИЗВНЕ. Но ядро
    создаётся в 15 местах (мозг, демо, эксперименты, тесты), и в каждом из
    них язык могут не передать. Молча вернуть «форм не знаю» нельзя — это
    тот самый дефект, который уже чинили в этом файле: без индекса форм
    падежи перестают пониматься, а выглядит это как «в памяти ничего нет».
    Поэтому: печатаем В STDERR один раз на экземпляр и продолжаем работать
    грубо (ровно как core/records.py деградирует без pymorphy3 и как
    core/actions.py живёт без Morph).
    """

    warned = False

    def __init__(self, owner: str = "GraphMemory"):
        self.owner = owner

    def _warn(self):
        """
        ОДИН РАЗ, НО НЕ ПРИ КОНСТРУИРОВАНИИ. Ядро создают в 15 местах, и
        большинству из них сведения о формах не нужны (демо ядра,
        эксперименты над пластикостью, тесты распада). Орать на них —
        обесценить предупреждение, а вместе с ним и этот дефект. Кричим ровно
        там, где формы ЗАПРОСИЛИ и не нашли: attach / resolve / resolve_name.
        Тогда потерю нельзя списать на «я про формы и не думал».
        """
        if NoSurfaceForms.warned:
            return
        NoSurfaceForms.warned = True
        print(f"[{self.owner}] ⚠ сведения о ФОРМАХ СЛОВА НЕ ВНЕДРЕНЫ: "
              f"падежи ядро НЕ различает — «флюгера» не найдёт узел «флюгер». "
              f"Передать службу: GraphMemory(surface_forms=<резолвер>). "
              f"Мозг передаёт, тест на формы обязан передать сам.",
              file=sys.stderr, flush=True)

    def attach(self, names):
        self._warn()
        return 0

    def add(self, name):
        return None

    def resolve(self, word):
        self._warn()
        return (None, 0.0)

    def resolve_name(self, word):
        self._warn()
        return None

    def __len__(self):
        return 0


class Node:
    """Узел графа памяти с поддержкой типов узлов и синонимов."""
    def __init__(self, name: str, node_type: int = NodeType.ENTITY, canonical_id: int = 0):
        self.id = 0
        self.name = name.lower().strip()
        self.node_type = node_type
        self.canonical_id = canonical_id
        self.sdr = SDR1024(self.name)
        # Профиль действий для ACTION узлов: [kinetic, metabolic, semiotic] (0..255)
        self.action_profile = [0, 0, 0]
        # Синапсы: СПИСОК рёбер. Каждое ребро: {"target", "rel_type", "weight"[, "source"]}.
        # НЕ словарь по цели — см. SynapseList (дыра 4): два отношения к одной
        # и той же цели обязаны пережить запись.
        self.out_synapses_typed: SynapseList = SynapseList()
        # Откуда узел взялся: "teacher:llm", "teacher:wiki", "text:<tag>",
        # "user". Не косметика: знание, извлечённое из одного рассказа,
        # обязано быть ОТЛИЧНО от онтологии, проверенной двумя источниками,
        # иначе одна выдумка Gemma навсегда станет фактом ядра.
        self.source = ""
        # Цитата-основание (фрагмент текста или строка ответа). Пусто = «источник
        # не поименован», такие знания в ответах надо помечать явно.
        self.evidence = ""

    def connect_to(self, target_node: 'Node', rel_type: int, weight: int = 255,
                   source: str = ""):
        """Создает типированную направленную связь к target_node.

        Дыра 4: ребро ДОБАВЛЯЕТСЯ в список, а не пишется в словарь по цели —
        два РАЗНЫХ отношения к одной цели не затирают друг друга. Но ребро с
        тем же (target, rel_type) ОБНОВЛЯЕТ вес: иначе повторы одного факта
        плодили бы копии, и «сон понизил вес» не находил бы живой граф.
        """
        clamped_weight = max(0, min(255, weight))
        # тот же тип к той же цели -> обновить существующее ребро
        for edge in self.out_synapses_typed:
            if edge.get("target") == target_node.name and edge.get("rel_type") == rel_type:
                edge["weight"] = clamped_weight
                if source:
                    edge["source"] = source
                return
        edge = {
            "target": target_node.name,
            "rel_type": rel_type,
            "weight": clamped_weight
        }
        if source:
            edge["source"] = source
        self.out_synapses_typed.append(edge)

    def __repr__(self):
        return f"<Node '{self.name}' type={self.node_type} synapses={len(self.out_synapses_typed)}>"


class GraphMemory:
    """
    Целочисленное графовое ядро памяти (Липид-2) с поддержкой:
    - Синонимов (SYNONYM_OF)
    - Иерархического наследования (IS_A)
    - Профилей действий (Kinetic, Metabolic, Semiotic)
    - Сохранения и сжатия в бинарник
    """
    def __init__(self, surface_forms=None):
        self.nodes: Dict[str, Node] = {}
        self.storage = StorageManager()
        # SDR-индекс: аргмакс перекрытия матрицей, а не Python-циклом по узлам.
        self.index = SdrIndex()
        # Резолвер поверхностных форм («флюгера» -> «флюгер»). Работает по
        # float-эмбеддингу, а НЕ по перекрытию SDR: на 20 битах морфология не
        # различима (замеры — experiments/RESULTS.md, раздел 6).
        #
        # ПРИХОДИТ ИЗВНЕ (граница языка, шаг A2.1): это языковая зависимость,
        # и ядро не смеет её импортировать — см. NoSurfaceForms. Тот же
        # приём, что уже применён в core/records.py (деградация с громким
        # предупреждением) и core/actions.py (Morph с available=False).
        self.lemmas = surface_forms if surface_forms is not None \
            else NoSurfaceForms()
        self.surface_forms_available = surface_forms is not None
        self._lemmas_attached = False

    def get_or_create_node(self, name: str, node_type: int = NodeType.ENTITY,
                           source: str = "", evidence: str = "") -> Node:
        """Возвращает существующий узел или создает новый."""
        clean_name = name.lower().strip()
        if clean_name not in self.nodes:
            self.nodes[clean_name] = Node(clean_name, node_type=node_type)
            self.nodes[clean_name].id = len(self.nodes)
            self.index.add(clean_name, self.nodes[clean_name].sdr)
            if self._lemmas_attached:
                self.lemmas.add(clean_name)
        node = self.nodes[clean_name]
        # Происхождение дописываем, а НЕ перезаписываем: узел мог родиться из
        # Вики, а встретиться в рассказе. «Где впервые взято» важнее, чем
        # «где последний раз упомянуто».
        if source and not node.source:
            node.source = source
        if evidence and not node.evidence:
            node.evidence = evidence
        return node

    # ── узнавание формы слова ──────────────────────────────
    def sync_lemmas(self, surface_forms=None):
        """
        Индексирует все имена узлов для сведения форм. Вызывать пачкой —
        кодирование имён дорогое, по одному его гонять нельзя.

        РЕЗОЛВЕР МОЖНО ПЕРЕДАТЬ СЮДА (вместо конструктора) — это не второй
        механизм, а то же окно: ядро НЕ смеет импортировать язык (граница,
        шаг A2.1), а индекс форм нужен не всегда. Предупреждение тоже
        кричится здесь, а не при конструировании: ядро создают в 15 местах,
        большинству формы не нужны, и ор на них обесценил бы warning.
        """
        if surface_forms is not None:
            self.lemmas = surface_forms
            self.surface_forms_available = True
        if not self.nodes:
            return 0
        self.lemmas.attach(list(self.nodes.keys()))
        self._lemmas_attached = True
        return len(self.lemmas)

    def resolve(self, word: str) -> Optional[Node]:
        """
        Узел по слову ЛЮБОЙ формы: сначала точное имя, потом морфологическое
        сведения. НИКОГДА не создаёт узел.

        Почему это отдельная операция, а не побочный эффект get_or_create_node:
        сведения формы по косинусу 0.85 обратимо, пока это только ОТВЕТ ПОИСКА.
        Если бы узел схлопывался в момент создания, «выражать» и «выразить»
        слились бы в графе без следа и без возможности разобрать ошибку. Здесь
        же узел остаётся на месте — ошибку можно увидеть и откатить.
        """
        word = word.lower().strip()
        if not word:
            return None
        node = self.nodes.get(word)
        if node is not None:
            return node
        if not self._lemmas_attached:
            # Ленивая инициализация: молча возвращать None было бы ловушкой —
            # заблывает один вызов sync_lemmas(), и вся система «вдруг» перестаёт
            # понимать падежи, без ошибки и без объяснения.
            self.sync_lemmas()
        name = self.lemmas.resolve_name(word)
        return self.nodes.get(name) if name else None

    def resolve_name(self, word: str) -> Optional[str]:
        node = self.resolve(word)
        return node.name if node else None

    def prewarm_sdr(self):
        """
        Пачечное кодирование всех имён узлов. Без этого загрузка графа на 10^4
        узлов — это 10^4 отдельных вызовов эмбеддинг-модели вместо одного.
        """
        if not self.nodes:
            return 0
        n = prewarm(list(self.nodes.keys()))
        if n:
            print(f"[Graph]: SDR прогрев {n} имён пачкой.")
        return n

    # add_synonym УДАЛЁН 01.11.2026 (решение по A3, подтверждено боссом
    # 3.8-max после замера). Долгое время здесь жил ВТОРОЙ механизм
    # идентичности: canonical_id + связь SYNONYM_OF, заведомо работающий
    # только из самопроверки ниже (из рабочего кода — ни одного вызова, см.
    # замер в experiments/ARCHIVE_SESSIONS.md). Два механизма на один вопрос
    # «это та же сущность?» означали два ответа, и второй никогда не
    # проверялся первым. Единственный источник истины теперь: ключ entities +
    # поле aliases, а SYNONYM_OF как наблюдение записывает brain/learner.py
    # (_record_aliases) и только меряет tools/relcov.py.
    # Поле canonical_id остаётся в БИНАРНОМ формате (.lipid) как зарезерви-
    # рованное: правило append-only не даёт вынимать его из живых миров.

    def integrate_knowledge(self, knowledge: dict, weight: int = 255):
        """Интегрирует данные от Учителя с расстановкой типов связей.

        КАНАЛ УЧИТЕЛЯ ПИШЕТСЯ В РЕБРО. Источник приходит тем же словарём по
        ключу "source" — СИГНАТУРА МЕТОДА НЕ ИЗМЕНЕНА, единственный внешний
        вызывающий (brain/learner.py) не сломан. Поле для источника у ребра
        было давно (Node.connect_to), его просто не просили передать; узел,
        рождённый учителем, записывался с source="".

        Пустой source остаётся ПУСТЫМ. Никаких «неизвестно» и тем более «text»:
        приписать знание рассказу, которого не было, опаснее, чем оставить
        происхождение не поименованным (то же правило, что в core/records.py).
        """
        if not knowledge or "concept" not in knowledge:
            return

        main_concept = knowledge["concept"]
        src = str(knowledge.get("source") or "")
        evid = str(knowledge.get("evidence") or "")
        root_node = self.get_or_create_node(main_concept, NodeType.ENTITY,
                                            source=src, evidence=evid)

        # 1. Категория (IS_A)
        if "category" in knowledge and knowledge["category"]:
            cat_node = self.get_or_create_node(knowledge["category"], NodeType.ENTITY,
                                               source=src, evidence=evid)
            root_node.connect_to(cat_node, rel_type=RelationType.IS_A,
                                 weight=weight, source=src)

        # 2. Свойства (HAS_PROPERTY)
        for prop in knowledge.get("properties", []):
            prop_node = self.get_or_create_node(prop, NodeType.PROPERTY,
                                                source=src, evidence=evid)
            root_node.connect_to(prop_node, rel_type=RelationType.HAS_PROPERTY,
                                 weight=weight, source=src)

        # 3. Действия (CAN_DO)
        for act in knowledge.get("actions", []):
            act_node = self.get_or_create_node(act, NodeType.ACTION,
                                               source=src, evidence=evid)
            root_node.connect_to(act_node, rel_type=RelationType.CAN_DO,
                                 weight=weight, source=src)

        print(f"[Graph]: Интегрирован '{main_concept}' | Связей: {len(root_node.out_synapses_typed)}")

    def resolve_canonical_node(self, concept_name: str) -> Node:
        """Проваливается сквозь синонимы к каноническому узлу."""
        node = self.resolve(concept_name)
        if not node:
            return None

        # Проверяем связь SYNONYM_OF
        for target, syn_info in node.out_synapses_typed.items():
            if syn_info["rel_type"] == RelationType.SYNONYM_OF:
                print(f"[Graph]: ПЕРЕНАПРАВЛЕНИЕ СИНОНИМА: '{node.name}' -> '{target}'")
                return self.nodes[target]
        return node

    def recall_by_sdr(self, input_sdr: SDR1024, top_k: int = 3) -> List[Tuple[str, int, float]]:
        """Поиск по SDR перекрытию (через индекс)."""
        return [(name, ov, ov / float(SDR1024.TARGET_ON_BITS))
                for name, ov in self.index.topk(input_sdr, top_k) if ov > 0]

    def save_to_disk(self):
        """Сохраняет JSON и автоматически компилирует в .lipid бинарник."""
        self.storage.save_json(self.nodes)
        self.storage.compile_to_binary()

    def print_node_associations(self, concept_name: str):
        """Печать дерева связей с расшифровкой типов."""
        node = self.resolve_canonical_node(concept_name)
        if not node:
            print(f"[Graph]: Узел '{concept_name}' не найден.")
            return

        rel_names = {0: "IS_A", 1: "HAS_PROPERTY", 2: "CAN_DO", 3: "SYNONYM_OF", 4: "CAUSES"}

        print(f"\nАссоциации канонического узла [{node.name.upper()}]:")
        for target, syn_info in node.out_synapses_typed.items():
            r_name = rel_names.get(syn_info["rel_type"], "LINK")
            w = syn_info["weight"]
            print(f"   └── --({r_name}: {w})--> [{target}]")


if __name__ == "__main__":
    print("--- ТЕСТИРОВАНИЕ РАБОТЫ ГРАФА И СИНОНИМОВ (ЛИПИД-2) ---\n")

    # НИКАКОЙ ЗАПИСИ В ЖИВУЮ ПАМЯТЬ. Раньше эта самопроверка писала
    # lipid_db.{json,lipid} в data/memory по умолчанию. Файл лежит в
    # .gitignore, и один запуск `python core/graph.py` безвозвратно стёр
    # накопленный там граф (восстанавливать пришлось пересозданием).
    # Самопроверка ядра обязана жить во временном каталоге; в живую память
    # она пишет, только если каталог задан ЯВНО через LIPID2_MEMORY_DIR.
    import os as _os
    import tempfile as _tempfile
    if not _os.environ.get("LIPID2_MEMORY_DIR"):
        _tmp = _tempfile.mkdtemp(prefix="l2_graph_selfcheck_")
        _os.environ["LIPID2_MEMORY_DIR"] = _tmp
        print(f"(самопроверка пишет во временный каталог: {_tmp})")

    g = GraphMemory()

    # Имитируем добавление знаний
    g.integrate_knowledge({
        "concept": "бегемот",
        "category": "млекопитающее",
        "properties": ["огромный", "тяжелый"],
        "actions": ["плавать"]
    })

    # Проверяем резолв и печать ассоциаций. РАНЬШЕ здесь вызывался
    # add_synonym("гиппопотам", "бегемот"), но этот метод удалён как ВТОРОЙ
    # (никогда не работавший из боевого пути) механизм идентичности —
    # см. комментарий над этим блоком. Самопроверка осталась: она и
    # нужна здесь как smoke-тест ядра (интеграция знаний, печать ассоциаций,
    # сохранение и компиляция .lipid).
    g.print_node_associations("бегемот")

    # Сохраняем и компилируем
    g.save_to_disk()