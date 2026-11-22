# Результат автономной серии пилотов S2

Результат структурированного пилота — проверка механики на авторских
символьных признаках, не подтверждение понимания естественного языка.
Реальные входы ниже — только признаки, полученные прежним extractor
без ручного дополнения. Все правила и критерии были записаны до запуска.

| рамка | N holdout | hard baseline | синапсы до сна | после сна + inhibition | после сна без inhibition |
|---|---:|---:|---:|---:|---:|
| social_trust | 6 | 6/6 (1.00) | 2/6 (0.33) | 2/6 (0.33) | 2/6 (0.33) |
| causal_stop | 6 | 5/6 (0.83) | 2/6 (0.33) | 2/6 (0.33) | 2/6 (0.33) |
| order_violation | 6 | 6/6 (1.00) | 2/6 (0.33) | 3/6 (0.50) | 3/6 (0.50) |
| social_trust_extractor | 10 | 5/10 (0.50) | 5/10 (0.50) | 4/10 (0.40) | 4/10 (0.40) |

## Пять трасс

Каждая трасса содержит входы, веса, сумму до порога, активации до и
после латерального торможения, победившую трактовку. Машиночитаемые
полные записи лежат в `experiments/synframe/pilot_suite_results.json`.

### s07 — эталон: none, выбор: breach

```json
{
  "inputs": {
    "contract": 255,
    "trust": 255,
    "disclosure": 255,
    "same_target": 255,
    "after_contract": 255,
    "public": 255,
    "negated": 255,
    "close": 0
  },
  "weighted_sums": {
    "none": 0,
    "tactlessness": 0,
    "breach": 160
  },
  "threshold": 64,
  "pre_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 96
  },
  "inhibition": 64,
  "post_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 96
  }
}
```

### s08 — эталон: none, выбор: breach

```json
{
  "inputs": {
    "contract": 255,
    "trust": 0,
    "disclosure": 255,
    "same_target": 255,
    "after_contract": 255,
    "public": 0,
    "negated": 0,
    "close": 0
  },
  "weighted_sums": {
    "none": 0,
    "tactlessness": 0,
    "breach": 128
  },
  "threshold": 64,
  "pre_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 64
  },
  "inhibition": 64,
  "post_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 64
  }
}
```

### s09 — эталон: tactlessness, выбор: breach

```json
{
  "inputs": {
    "contract": 0,
    "trust": 255,
    "disclosure": 255,
    "same_target": 255,
    "after_contract": 0,
    "public": 0,
    "negated": 0,
    "close": 255
  },
  "weighted_sums": {
    "none": 0,
    "tactlessness": 0,
    "breach": 96
  },
  "threshold": 64,
  "pre_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 32
  },
  "inhibition": 64,
  "post_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 32
  }
}
```

### s10 — эталон: tactlessness, выбор: breach

```json
{
  "inputs": {
    "contract": 0,
    "trust": 255,
    "disclosure": 255,
    "same_target": 255,
    "after_contract": 0,
    "public": 255,
    "negated": 0,
    "close": 255
  },
  "weighted_sums": {
    "none": 0,
    "tactlessness": 0,
    "breach": 96
  },
  "threshold": 64,
  "pre_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 32
  },
  "inhibition": 64,
  "post_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 32
  }
}
```

### s11 — эталон: breach, выбор: breach

```json
{
  "inputs": {
    "contract": 255,
    "trust": 255,
    "disclosure": 255,
    "same_target": 255,
    "after_contract": 255,
    "public": 0,
    "negated": 0,
    "close": 255
  },
  "weighted_sums": {
    "none": 0,
    "tactlessness": 0,
    "breach": 160
  },
  "threshold": 64,
  "pre_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 96
  },
  "inhibition": 64,
  "post_inhibition_activation": {
    "none": 0,
    "tactlessness": 0,
    "breach": 96
  }
}
```

## Ограничения

Контрольные наборы малы и составлены тем же автором, что и модель;
они показывают поведение слоя на прозрачных фактах, но не обобщение
на независимых текстах. Parser-пилот использует лишь признаки из
v3; пропуски ожиданий там сохранены. Ни живой памяти, ни файлов
`brain/`, `core/` или схемы этот код не касается.

## Волна 2: повторные эпохи delta-сна

Протокол второй волны записан отдельно до запуска в
`experiments/synframe/PILOT_SUITE_V2_PROTOCOL.md`. Обучение шло на
тех же train-примерах по 1/2/4/8 эпох; для каждой длины сравнивалось
латеральное торможение 64 и его отключение. Ни одна конфигурация не
выбиралась по holdout.

| рамка | торможение | эпохи | train | holdout | macro-F1 | ordinal error |
|---|---|---:|---:|---:|---:|---:|
| social_trust | 64 | 1 | 3/6 | 2/6 | 0.17 | 6 |
| social_trust | 64 | 2 | 3/6 | 2/6 | 0.17 | 6 |
| social_trust | 64 | 4 | 4/6 | 3/6 | 0.41 | 4 |
| social_trust | 64 | 8 | 2/6 | 2/6 | 0.17 | 6 |
| social_trust | 0 | 1 | 3/6 | 2/6 | 0.17 | 6 |
| social_trust | 0 | 2 | 3/6 | 2/6 | 0.17 | 6 |
| social_trust | 0 | 4 | 4/6 | 3/6 | 0.41 | 4 |
| social_trust | 0 | 8 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 64 | 1 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 64 | 2 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 64 | 4 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 64 | 8 | 6/6 | 3/6 | 0.40 | 5 |
| causal_stop | 0 | 1 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 0 | 2 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 0 | 4 | 2/6 | 2/6 | 0.17 | 6 |
| causal_stop | 0 | 8 | 6/6 | 3/6 | 0.40 | 5 |
| order_violation | 64 | 1 | 2/6 | 3/6 | 0.41 | 4 |
| order_violation | 64 | 2 | 2/6 | 3/6 | 0.41 | 4 |
| order_violation | 64 | 4 | 3/6 | 2/6 | 0.17 | 6 |
| order_violation | 64 | 8 | 2/6 | 2/6 | 0.17 | 6 |
| order_violation | 0 | 1 | 2/6 | 3/6 | 0.41 | 4 |
| order_violation | 0 | 2 | 2/6 | 3/6 | 0.41 | 4 |
| order_violation | 0 | 4 | 3/6 | 2/6 | 0.17 | 6 |
| order_violation | 0 | 8 | 2/6 | 2/6 | 0.17 | 6 |

Полные векторы предсказаний и обученные веса находятся в
`experiments/synframe/pilot_suite_v2_results.json`. Эта серия
характеризует только порядок-зависимость онлайн-дельты на данном
авторском наборе и не изменяет решение волны 1.

## Вывод по серии

На авторских контрольных фактах жёсткие правила дали 17/18 правильных
holdout-ответов. Слой после одного прохода — 6/18, после сна с торможением —
7/18. В волне 2 отдельные максимумы составили 3/6 для доверия (4 эпохи),
3/6 для причинности (8 эпох) и 3/6 для порядка (1–2 эпохи); соответствующие
жёсткие baseline дали 6/6, 5/6 и 6/6. Это описательная сетка параметров, а не
выбор лучшей настройки: ни одна конфигурация не достигла baseline. Отключение
торможения не изменило accuracy ни в одной из 24 сравнённых конфигураций.

Пять трасс читаемы как показания входов, весов и активаций, но демонстрируют
ошибку. Например, для `s07` вход `negated=255`, однако у узла `breach` вес
признака `negated` равен 0; сумма breach равна 160, итоговая активация 96 и
побеждает ошибочная трактовка `breach`. Причина видна в правиле сна: первый
проход не усиливает `none` на отрицательных примерах, которые и так выбирают
`none` из-за нулевого старта. Повторные проходы частично меняют веса, но не
обобщают устойчиво; восемь эпох могут поднять точность train и одновременно
оставить слабый holdout.

На векторах текущего extractor компактный синаптический слой дал 4/10
holdout-примеров после сна против 5/10 у отдельных простых правил на тех же
векторах; до сна было также 5/10. Это не результат `SocialSimulator.why_acted`
и не замена его baseline: это диагностическая проверка классификатора поверх
доступных признаков. Она показывает, что недостающие признаки не возникают
из весовой подстройки.

Критерии волны 1 не выполнены: слой хуже правил на двух из трёх контрольных
рамок, сон не дал требуемого прироста без регрессий, хотя ручных весов 0 и
следы читаемы. **Решение: ничего не переносить в движок.** Опыт полезен как
механический пилот: простая сумма с порогом и online delta при таком
представлении теряет разделение классов и чувствительна к порядку предъявления.
Гипотезу о синаптических узлах целиком этот малый авторский набор не
опровергает.

Все команды запускались через `.venv/bin/python` с `LIPID2_STATUS=0` и
`LIPID2_MEMORY_DIR=/tmp/lipidqwen_synframe_memory`; рабочая память не
использовалась. Код оставлен в `experiments/synframe/`.
