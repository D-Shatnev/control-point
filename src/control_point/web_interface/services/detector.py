# control_point/web_interface/services/detector.py
from functools import lru_cache
from control_point.detector import YOLODetector

@lru_cache(maxsize=1)
def get_detector() -> YOLODetector:
    return YOLODetector()