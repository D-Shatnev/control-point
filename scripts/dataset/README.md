# Подготовка датасета строительной техники

Скрипты воспроизводят очистку, сборку, аудит и leakage-safe split финального
YOLO-датасета. Исходные датасеты и генерируемые артефакты не хранятся в
репозитории: укажите их корень через `DATASET_WORKSPACE` в окружении или `.env`.

## Порядок выполнения

[Downsampling](downsample_excavator_dumptruck_groups.py) изменяет исходные
изображения и аннотации, поэтому выполняется до сборки. Последующие шаги
используют артефакты предыдущих команд.

```bash
export DATASET_WORKSPACE=/path/to/dataset-workspace

# Разрушительная операция: выполняется только при явном --apply.
uv run python scripts/dataset/downsample_excavator_dumptruck_groups.py --apply

# Создаёт merged_yolo, manifest.json и data.yaml.
uv run python scripts/dataset/build_merged_yolo.py

# Создаёт duplicate_audit с точными и близкими дубликатами.
uv run python scripts/dataset/audit_image_duplicates.py

# Последовательно обрабатывает дубликаты с идентичной разметкой и конфликты.
uv run python scripts/dataset/collapse_exact_duplicates.py
uv run python scripts/dataset/resolve_duplicate_annotation_conflicts.py

# Создаёт исходные группы и split визуальных компонентов.
uv run python scripts/dataset/build_split_groups.py
uv run python scripts/dataset/create_visual_component_split.py

# Альтернативный split только по исходным группам, без visual links.
uv run python scripts/dataset/create_group_aware_split.py
```

Параметр `--workspace` доступен в командах и имеет приоритет над
`DATASET_WORKSPACE`. [Downsampling](downsample_excavator_dumptruck_groups.py)
принимает `--fraction` и `--seed`; каждый удалённый файл фиксируется в
`downsample_excavator_dumptruck_manifest.json`.
[create_visual_component_split.py](create_visual_component_split.py) не
заменяет существующий output без явного параметра `--overwrite`.

## Артефакты и зависимости

- [build_merged_yolo.py](build_merged_yolo.py) создаёт `merged_yolo/manifest.json` и `data.yaml`.
- [audit_image_duplicates.py](audit_image_duplicates.py) создаёт
  `duplicate_audit/annotation_comparison.json` и
  `high_confidence_near_duplicates.json`.
- [collapse_exact_duplicates.py](collapse_exact_duplicates.py) и
  [resolve_duplicate_annotation_conflicts.py](resolve_duplicate_annotation_conflicts.py)
  последовательно обновляют merged manifest и аннотации.
- [build_split_groups.py](build_split_groups.py) создаёт `merged_yolo/group_manifest.json`.
- [create_visual_component_split.py](create_visual_component_split.py) объединяет группы по high-confidence
  visual links и записывает `visual_component_group_manifest.json` вместе с
  итоговым split.
