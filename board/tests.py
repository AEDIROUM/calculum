from unittest.mock import Mock, patch

from django.test import TestCase

from board.models import Meet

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
