def classify(assessment: str, safety_flag: bool) -> tuple[str, str | None]:
    if safety_flag:
        return "ESCALATED", "safety"
    if assessment == "uncertain":
        return "ESCALATED", "uncertainty"
    return "CLASSIFIED", None
