"""Сборка итогового результата анализа: оценка, сводка, рекомендации."""


def build_analysis_result(rows, mode, model=None, quality=None):
    points = {"covered": 1.0, "partial": 0.5, "missing": 0.0}
    denominator = sum(row["weight"] for row in rows)
    score = round(sum(points[row["status"]] * row["weight"] for row in rows) / denominator * 100) if denominator else 0
    summary = {
        "covered": sum(row["status"] == "covered" for row in rows),
        "partial": sum(row["status"] == "partial" for row in rows),
        "missing": sum(row["status"] == "missing" for row in rows),
        "total": len(rows),
    }
    recommendations = []
    for row in rows:
        if row["status"] == "partial":
            recommendations.append({
                "title": f"Раскройте подтверждение: «{row['requirement']}»",
                "text": row.get("reason") or "Совпадение найдено, но контекста недостаточно. Уточните задачу, свою роль, способ применения и результат — только в пределах реального опыта.",
            })
        elif row["status"] == "missing":
            recommendations.append({
                "title": f"Проверьте требование: «{row['requirement']}»",
                "text": row.get("reason") or "В резюме не найдено подтверждения. Если такой опыт есть, добавьте конкретный проект или задачу; не указывайте навык без практического основания.",
            })

    ai_used = mode == "ai"
    return {
        "score": score,
        "requirements": rows,
        "summary": summary,
        "recommendations": recommendations[:10],
        "analysis_mode": mode,
        "analysis_model": model if ai_used else None,
        "quality": quality,
        "score_method": "Подтверждённое требование даёт 100% своего веса, частично подтверждённое — 50%, неподтверждённое — 0%. Вес зависит от формулировки требования в вакансии.",
        "notice": (
            "Требования и подтверждения сопоставлены языковой моделью. Цитаты проверены на точное наличие в исходном тексте. "
            "Оценка помогает подготовиться к отклику и не является решением о найме."
            if ai_used else
            "«Не подтверждено» означает отсутствие найденного упоминания, а не отсутствие навыка у кандидата."
        ),
    }
