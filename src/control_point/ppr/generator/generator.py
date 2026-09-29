import csv
from datetime import datetime
from pathlib import Path

from control_point.ppr.generator.geometry import ObjectProfile
from control_point.ppr.generator.jobs_catalog import get_job_hierarchy
from control_point.ppr.generator.calculator import recalculate_job
from control_point.ppr.generator.stages import collapse_tasks
from control_point.ppr.manager.ppr_manager import PPRManager
from control_point.ppr.models import PPR, Job, PPRType, Task
from control_point.prompts import JOB_DECOMPOSITION_PROMPT, SITE_CONTEXT_PROMPT, TASKS_JSON_SCHEMA
from control_point.rag import Searcher
from control_point.vlm import VLMClient


class PPRGenerator:
    """
    Генерирует ППР на основе CSV с видами работ и кадров площадки.
    """

    def __init__(self, client: VLMClient):
        self.client = client

    def get_jobs_from_csv(self, csv_file: str | Path) -> list[Job]:
        """
        Парсит CSV-файл и возвращает список Job.

        Args:
            csv_file (dict | None): путь к CSV-файлу.

        Returns:
            list[Job]: список видов работ.

        """
        with open(csv_file, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader) # header

            return [
                Job(
                    start_datetime=datetime.strptime(start, "%Y-%m-%d"),
                    stop_datetime=datetime.strptime(stop, "%Y-%m-%d"),
                    name=name,
                    matched_catalog_code=None,
                )
                for name, start, stop in reader
            ]

    def analyze_site(self, images: list[str | Path]) -> ObjectProfile:
        """Анализирует кадры стройки и возвращает контекст площадки."""
        return ObjectProfile.model_validate(self.client.ask_json(SITE_CONTEXT_PROMPT, images=images))

    def _format_site_context(self, site_context: ObjectProfile | None) -> str:
        """Преобразует словарь, полученный от VLM в строку. В случае отсутствия контекста, заменяет его на заглушку.

        Args:
            site_context (ObjectProfile | None): Профиль стройплощадки с параметрами.

        Returns:
            str: json, преобразованный в строку или заглушку.
        """
        if not site_context:
            return "информация отсутствует"
        return site_context.model_dump_json(ensure_ascii=False)

    def _allocate_job_time(self, job: Job) -> None:
        """
        Распределяет временные рамки Job по его Task'ам равномерно.

        Логика:
            - у Job есть start_datetime и stop_datetime;
            - у Job есть N Task;
            - общий интервал [start, stop] делится на N равных частей;
            - конец одной Task = начало следующей;
            - каждая Allocation внутри Task получает те же даты, что и Task.

        Если у Job нет start или stop — ничего не делаем.
        Если у Job нет tasks — ничего не делаем.

        Args:
            job (Job) - экземпляр Job, которому нужно распределить время.
        """
        if job.start_datetime is None or job.stop_datetime is None:
            return

        tasks = job.tasks or []
        n = len(tasks)
        if n == 0:
            return

        total = job.stop_datetime - job.start_datetime
        if total.total_seconds() <= 0:
            return

        step = total / n

        for i, task in enumerate(tasks):
            task_start = job.start_datetime + step * i
            task_stop = job.start_datetime + step * (i + 1)

            task.start_datetime = task_start
            task.stop_datetime = task_stop

            for alloc in task.allocations:
                alloc.start_datetime = task_start
                alloc.stop_datetime = task_stop


    def generate_tasks_for_job(
        self,
        job: Job,
        site_context: ObjectProfile | None = None,
    ) -> list[Task]:
        """
        Раскладывает один Job на Task через VLM.

        Args:
            job (Job): один Job.
            site_context (ObjectProfile | None): Профиль стройплощадки с параметрами.

        Returns:
            list[Task]: список Task.
        """
        prompt = JOB_DECOMPOSITION_PROMPT.format(
            job_name=job.name,
            start=job.start_datetime.isoformat() if job.start_datetime else "?",
            stop=job.stop_datetime.isoformat() if job.stop_datetime else "?",
            site_context=self._format_site_context(site_context),
            json_schema=TASKS_JSON_SCHEMA,
        )

        data = self.client.ask_json(prompt)
        return [PPRManager.dict_to_task(task) for task in data["tasks"]]

    def generate(self, csv_path: str | Path, site_context: ObjectProfile | None = None) -> PPR:
        """
        Генерирует ППР на основе CSV с видами работ и кадров площадки.
        Args:
            csv_path (str | Path): Путь к csv-файлу с видами работ и сроками их выполнения.
            site_context (ObjectProfile | None): Объект с профилем площадки.

        Returns:
            PPR: Представление документа ППР, содержащее все виды работ по объекту, декомпозированые в задачи с оценкой ресурсов.
        """
        jobs = self.get_jobs_from_csv(csv_path)
        base_searcher = Searcher()
        for job in jobs:
            hierarchy = get_job_hierarchy(job.name)
            job.matched_catalog_code = hierarchy[-1][0]
            real_job = base_searcher.find_job(hierarchy)
            if real_job:
                unique_tasks = collapse_tasks(real_job.tasks)
                job.tasks = unique_tasks
                self._allocate_job_time(job)
                if not site_context:
                    job.tasks = recalculate_job(job, ObjectProfile()).tasks
                else:
                    job.tasks = recalculate_job(job, site_context).tasks

            else:
                job.tasks = self.generate_tasks_for_job(job, site_context)

        ppr = PPR(
            document_type=PPRType.PARTIAL,
            name="Модель ППР на основе CSV" + (" и кадров стройплощадки." if site_context else "."),
            object_name=None,
            object_type=None,
            start_datetime=None,
            stop_datetime=None,
            jobs=jobs,
        )
        return ppr
