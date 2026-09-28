import json

from csv import reader
from datetime import datetime
from pathlib import Path

from src.ppr.models import Job, Task, PPR, PPRType
from src.ppr.manager.ppr_manager import PPRManager
from src.prompts import SITE_CONTEXT_PROMPT, JOB_DECOMPOSITION_PROMPT, TASKS_JSON_SCHEMA
from src.vlm import VLMClient
from src.rag import Searcher
from src.ppr.generator.jobs_catalog_explorer import get_job_hierarchy
from src.ppr.generator.stages import collapse_tasks
from src.ppr.generator.recalc import recalc_job
from src.ppr.generator.geometry import ObjectProfile


class PPRGenerator:
    """
    Генерирует ППР на основе CSV с видами работ и кадров площадки.
    """

    def __init__(self, client: VLMClient):
        self.client = client

    def get_jobs_from_csv(self, csv_file: str|Path) -> list[Job]:
        """
        Парсит CSV-файл и возвращает список Job.

        Args:
            csv_file (dict | None): путь к CSV-файлу.
        
        Returns:
            list[Job]: список видов работ.

        """
        with open(csv_file, "r", encoding="utf-8") as f:
            header = next(reader(f))

            return [
                Job(
                    start_datetime=datetime.strptime(start, "%Y-%m-%d"), 
                    stop_datetime=datetime.strptime(stop, "%Y-%m-%d"), 
                    name=name,
                    matched_catalog_code=None
                ) for name, start, stop in reader(f)
            ]
 
    def analyze_site(self, images: list[str | Path]) -> dict:
        """Анализирует кадры стройки и возвращает контекст площадки."""
        return ObjectProfile.model_validate(self.client.ask_json(SITE_CONTEXT_PROMPT, images=images))

    def _format_site_context(self, site_context: dict | None) -> str:
        """Преобразует словарь, полученный от VLM в строку. В случае отсутствия контекста, заменяет его на заглушку.

        Args:
            site_context (dict | None): json, полученный от VLM.

        Returns:
            str: json, преобразованный в строку или заглушку.
        """
        if not site_context:
            return "информация отсутствует"
        return json.dumps(site_context, ensure_ascii=False, indent=2)

    def generate_tasks_for_job(
        self,
        job: Job,
        site_context: dict | None = None,
    ) -> list[Task]:
        """
        Раскладывает один Job на Task через VLM.

        Args:
            job (Job): один Job.
            site_context (dict | None): контекст площадки.

        Returns:
            list[Task]: список Task.
        """
        prompt = JOB_DECOMPOSITION_PROMPT.format(
            job_name=job.name,
            start=job.start_datetime.isoformat() if job.start_datetime else "?",
            stop=job.stop_datetime.isoformat() if job.stop_datetime else "?",
            site_context=self._format_site_context(site_context),
            json_schema=TASKS_JSON_SCHEMA
        )

        data = self.client.ask_json(prompt)
        return [PPRManager.dict_to_task(task) for task in data["tasks"]]

    def generate(
        self,
        csv_path: str | Path,
        site_context: dict | None = None
    ) -> PPR:
        """
        Генерирует ППР на основе CSV с видами работ и кадров площадки.
        Args:
            csv_path (str | Path): Путь к csv-файлу с видами работ и сроками их выполнения.
            site_photos (list[str  |  Path] | None, optional): Опциональный список путей до кадров стройплощадки, чтобы оценить примерные объёмы затрачиваемых ресурсов.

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
                if site_context:
                    job.tasks = recalc_job(job, site_context, True).tasks
                continue

            print("не получилось =(")
            job.tasks = self.generate_tasks_for_job(job, self._format_site_context(site_context))

        ppr = PPR(
            document_type=PPRType.PARTIAL,
            name = "Модель ППР на основе CSV" + (" и кадров стройплощадки." if site_context else "."),
            object_name=None,
            object_type=None,
            start_datetime=None,
            stop_datetime=None,
            jobs=jobs,
        )
        return ppr