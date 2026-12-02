import json
import tempfile
from datetime import date
from io import StringIO
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase

from board.models import Meet, Problem, Session
from cheatsheet.models import Algorithm, AlgorithmCategory
from events.models import Event

SOURCE_LINK = 'https://open.kattis.com/problem-sources/Some%20Contest%20(ABC)%202011'
CONTEST_LINK = 'https://open.kattis.com/contests/abc123'


class KattisProblemFetchTests(TestCase):
    def fetch(self, contest_link, hrefs):
        html = ''.join(f'<a href="{href}">x</a>' for href in hrefs)
        with patch('requests.get', return_value=Mock(text=html)):
            meet = Meet.objects.create(contest_link=contest_link)
        return sorted(meet.problems.values_list('link', flat=True))

    def test_problem_source_lists_each_problem_once(self):
        links = self.fetch(SOURCE_LINK, [
            '/problems/alpha',
            '/problems/alpha/en',
            '/problems/alpha/statistics',
            '/problems/beta',
        ])
        self.assertEqual(links, [
            'https://open.kattis.com/problems/alpha',
            'https://open.kattis.com/problems/beta',
        ])

    def test_contest_links_are_made_canonical(self):
        links = self.fetch(CONTEST_LINK, ['/contests/abc123/problems/alpha'])
        self.assertEqual(links, ['https://open.kattis.com/problems/alpha'])

    def test_other_links_are_not_fetched(self):
        with patch('requests.get') as get:
            Meet.objects.create(contest_link='https://example.com/contests/abc')
        get.assert_not_called()


class ContentExportTests(TestCase):
    def export(self):
        out = StringIO()
        call_command('export_content', stdout=out)
        return out.getvalue()

    def test_private_data_is_left_out_and_export_restores(self):
        user = User.objects.create_user('secretuser', 'secret@example.com', 'pw')
        meet = Meet.objects.create(date=date(2026, 10, 2), description='Graphes é')
        meet.managers.add(user)
        category = AlgorithmCategory.objects.create(name='Graphs')
        Algorithm.objects.create(title='BFS', code='pass', category=category, author=user)
        problem = Problem.objects.create(link='https://open.kattis.com/problems/a', platform='Kattis')
        problem.meets.add(meet)
        problem.categories.add(category)
        Problem.objects.create(link='https://example.com/unlisted', platform='Kattis')
        Event.objects.create(title='Shown', summary='s', server_port=9999)
        Event.objects.create(title='Concealed', summary='s', hidden=True)

        exported = self.export()
        for private in ('secretuser', 'secret@example.com', 'pbkdf2', '9999',
                        'Concealed', 'unlisted', 'managers', 'author'):
            self.assertNotIn(private, exported)

        for model in (Problem, Meet, Session, Algorithm, AlgorithmCategory, Event, User):
            model.objects.all().delete()
        with tempfile.NamedTemporaryFile('w', suffix='.json', encoding='utf-8') as fixture:
            fixture.write(exported)
            fixture.flush()
            # Restoring must not go back to Kattis for contest problems
            with patch('requests.get') as get:
                call_command('loaddata', fixture.name, verbosity=0)
            get.assert_not_called()

        self.assertEqual(self.export(), exported)
        self.assertEqual(len(json.loads(exported)), 6)

    def test_empty_database_is_not_exported(self):
        with self.assertRaises(CommandError):
            self.export()
