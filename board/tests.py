import json
import tempfile
from datetime import date
from io import StringIO
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from board.models import Meet, Problem, Session, parse_difficulty
from board.views import group_into_pages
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


# Rendering pages must not depend on collectstatic having run
@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}, ALLOWED_HOSTS=['testserver'])
class MeetPaginationTests(TestCase):
    def pages(self, *problem_counts):
        meets = [Mock(sorted_problems=range(count)) for count in problem_counts]
        return [[len(m.sorted_problems) for m in page] for page in group_into_pages(meets)]

    def test_small_meets_share_a_page_and_large_ones_do_not(self):
        self.assertEqual(self.pages(10, 10, 13, 1, 1), [[10], [10], [13], [1, 1]])

    def test_oversized_meet_gets_its_own_page(self):
        self.assertEqual(self.pages(2, 40, 2), [[2], [40], [2]])

    def test_view_serves_each_page(self):
        first = Meet.objects.create(date=date(2026, 10, 9))
        second = Meet.objects.create(date=date(2026, 10, 2))
        for meet in (first, second):
            for number in range(10):
                Problem.objects.create(
                    link=f'https://example.com/problems/{meet.pk}-{number}',
                    platform='Other', difficulty='Easy',
                ).meets.add(meet)
        url = f'/meets?session={first.session_id}'
        self.assertEqual(list(self.client.get(url).context['meets']), [first])
        self.assertEqual(list(self.client.get(url + '&page=2').context['meets']), [second])
        # Side arrows only point to pages that exist
        self.assertContains(self.client.get(url), 'class="side-next"')
        self.assertNotContains(self.client.get(url), 'class="side-prev"')
        self.assertContains(self.client.get(url + '&page=2'), 'Page 2 / 2')

    def test_session_without_meets(self):
        session = Session.objects.create(season='winter', year=2020, time='18:00')
        response = self.client.get(f'/meets?session={session.pk}')
        self.assertContains(response, 'Aucune rencontre')


class DifficultyTests(TestCase):
    def test_every_stored_shape_reads_the_same_way(self):
        for text, expected in [
            ('7.7 Hard', ('hard', 'Hard · 7.7')),
            ('2.6 - 6.8 Hard', ('hard', 'Hard · 2.6–6.8')),
            ('1.9 – 3.8 Medium', ('medium', 'Medium · 1.9–3.8')),
            ('Easy', ('easy', 'Easy')),
            ('  medium ', ('medium', 'Medium')),
            ('7.7', ('hard', 'Hard · 7.7')),
            ('2,8', ('medium', 'Medium · 2.8')),
            ('2.7', ('easy', 'Easy · 2.7')),
            ('5.5', ('hard', 'Hard · 5.5')),
        ]:
            with self.subTest(text=text):
                self.assertEqual(parse_difficulty(text), expected)

    def test_unknown_values_get_no_level(self):
        self.assertEqual(parse_difficulty(''), (None, '-'))
        self.assertEqual(parse_difficulty('Unrated'), (None, 'Unrated'))
        self.assertEqual(parse_difficulty('', 3.0), ('medium', 'Medium · 3.0'))
