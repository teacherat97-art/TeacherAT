import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import app

payload = {
    'lesson': {
        'grade_id': '3AP',
        'lesson_id': 'demo_3ap_lesson',
        'term_id': 'term1',
        'unit_id': 'u1',
        'title': 'Demo Lesson',
        'summary': 'عنوان: Demo Lesson\nأهداف: تطوير الفهم.\nمحتوى: شرح مختصر.\nمفردات: teacher, class, lesson',
        'objectives': ['تطوير الفهم.', 'تطبيق المفردات.'],
        'content': ['شرح مختصر عن الدرس.'],
        'vocabulary': ['teacher', 'class', 'lesson']
    },
    'tool': {'resource_type': 'tool', 'items': []},
    'games': {'resource_type': 'games', 'items': []}
}
result = app.persist_lesson_builder_payload(payload)
print(json.dumps({
    'ok': result.get('ok'),
    'grade_id': result.get('grade_id'),
    'lesson_id': result.get('lesson_id'),
    'lesson_file': result.get('lesson_file'),
}, ensure_ascii=False))
print((app.DATA_DIR / 'lesson_content' / 'english' / '3AP' / 'lessons' / 'demo_3ap_lesson.json').exists())
