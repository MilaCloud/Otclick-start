import unittest

import app


class RequirementAnalysisTests(unittest.TestCase):
    def test_tracker_fields_are_extracted_from_vacancy_text(self):
        title, company = app.tracker_fields_from_vacancy(
            "Вакансия: Product Analyst\nРаботодатель: Acme GmbH\nТребования: SQL, Python."
        )
        self.assertEqual(title, "Product Analyst")
        self.assertEqual(company, "Acme GmbH")

    def test_requirements_are_extracted_from_current_vacancy(self):
        vacancy = (
            "QA инженер. Требования:\n"
            "- Selenium\n"
            "- SQL\n"
            "- Опыт тестирования на Python\n"
            "Обязанности: участие в релизах."
        )
        extracted = app.extract_requirements(vacancy)
        self.assertEqual(
            [item["text"] for item in extracted],
            ["Selenium", "SQL", "Опыт тестирования на Python"],
        )

    def test_duties_are_not_treated_as_requirements(self):
        vacancy = (
            "Python Developer. Обязанности:\n"
            "- Разрабатывать сервисы на Python\n"
            "- Проводить code review\n"
        )
        self.assertEqual(app.extract_requirements(vacancy), [])
        self.assertIn("error", app.analyze("Резюме кандидата " * 10, vacancy))

    def test_each_requirement_gets_its_own_evidence(self):
        resume = (
            "Разработал сервис на Python. Использовал SQL для отчётов в PostgreSQL. "
            "Настроил Docker для запуска приложения."
        )
        vacancy = "Backend Developer. Требования: Python, SQL, Docker, Kubernetes."
        result = app.analyze(resume, vacancy)
        self.assertEqual(
            [row["requirement"] for row in result["requirements"]],
            ["Python", "SQL", "Docker", "Kubernetes"],
        )
        self.assertEqual(
            [row["status"] for row in result["requirements"]],
            ["covered", "covered", "covered", "missing"],
        )
        self.assertTrue(all(row["evidence"] for row in result["requirements"][:3]))
        self.assertEqual(result["requirements"][3]["evidence"], "")

    def test_score_changes_when_resume_matches_more_requirements(self):
        vacancy = "Требования: Python, SQL, Docker."
        weak_resume = "Работал с таблицами и готовил отчёты для менеджера. " * 2
        strong_resume = (
            "Разработал скрипт на Python. Писал SQL-запросы. "
            "Настроил Docker для запуска проекта. "
        )
        weak_score = app.analyze(weak_resume, vacancy)["score"]
        strong_score = app.analyze(strong_resume, vacancy)["score"]
        self.assertGreater(strong_score, weak_score)

    def test_no_requirements_returns_error_not_a_score(self):
        vacancy = "Описание компании и условий работы. Вакансия без списка требований."
        result = app.analyze("Опыт работы " * 20, vacancy)
        self.assertIn("error", result)
        self.assertNotIn("score", result)


if __name__ == "__main__":
    unittest.main()
