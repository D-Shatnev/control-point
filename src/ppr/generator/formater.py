from src.ppr.models import Job

def format_job_for_vlm(job: Job) -> dict:
    return {
        "name": job.name,
        "start": job.start_datetime.strftime("%Y-%m-%d"),
        "stop": job.stop_datetime.strftime("%Y-%m-%d"),
    }
