import sys
import unittest

sys.path.insert(0, r"c:\TeacherAT_Vercel_Production_Fixed_2026-08-03\TeacherAT")

import app


class GeminiLessonPromptAndParsingTests(unittest.TestCase):
    def test_prompt_mentions_algerian_curriculum(self):
        prompt = app.build_gemini_lesson_generation_prompt({
            "stage": "middle",
            "grade": "2MS",
            "subject": "english",
            "unit_number": 3,
            "lesson_title": "My Family",
            "term": "term1",
            "stream": "general",
            "notes": "استخدم أسئلة قصيرة مناسبة للمستوى المتوسط.",
        })

        self.assertIn("الجيل الثاني", prompt)
        self.assertIn("2026", prompt)
        self.assertIn("ابتدائي", prompt)
        self.assertIn("متوسط", prompt)
        self.assertIn("المناهج الجزائرية", prompt)

    def test_extract_json_payload_removes_markdown_noise(self):
        raw_response = '''
تحليل أولي للمحتوى:
```json
{
  "lesson_title": "My Family",
  "objectives": ["تحديد أفراد الأسرة."],
  "vocabulary": ["mother", "father", "family"],
  "content": ["شرح مفردات الأسرة باستخدام أمثلة قصيرة."],
  "activities": [{
    "type": "quiz",
    "question": "ما اسم الوالد؟",
    "options": ["Mother", "Book", "School"],
    "answer": "Mother"
  }]
}
```
'''

        parsed = app.extract_json_payload_from_gemini(raw_response)

        self.assertEqual(parsed["lesson_title"], "My Family")
        self.assertIn("objectives", parsed)
        self.assertIn("vocabulary", parsed)
        self.assertIn("activities", parsed)


if __name__ == "__main__":
    unittest.main()
