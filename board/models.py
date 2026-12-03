from django.db import models
from django.contrib.auth.models import User
from datetime import datetime
import re

# Kattis pages that list problems: a contest or a problem source
KATTIS_LIST_URL = re.compile(r'kattis\.com/(?:contests|problem-sources)/[^/?#]+')
KATTIS_PROBLEM_HREF = re.compile(r'/problems/([^/?#]+)')

# Where Kattis itself switches labels, used when only a score is known
MEDIUM_FROM, HARD_FROM = 2.8, 5.5
DIFFICULTY_WORD = re.compile(r'\b(easy|medium|hard)\b', re.IGNORECASE)
DIFFICULTY_SCORE = re.compile(r'\d+(?:[.,]\d+)?')


def parse_difficulty(text, number=None):
    """Turn a stored difficulty into (level, label), whatever its shape.

    Handles "7.7 Hard", "1.9 - 3.8 Medium", "Hard" and "7.7". The level is
    'easy', 'medium', 'hard' or None, and the label reads "Hard · 7.7".
    A level named by the source wins over one derived from the score.
    """
    text = (text or '').strip()
    word = DIFFICULTY_WORD.search(text)
    scores = [float(s.replace(',', '.')) for s in DIFFICULTY_SCORE.findall(text)]
    if not text and number is not None:
        scores = [number]

    if word:
        level = word.group(1).lower()
    elif scores:
        average = sum(scores) / len(scores)
        level = 'easy' if average < MEDIUM_FROM else 'medium' if average < HARD_FROM else 'hard'
    else:
        return None, text or '-'

    label = level.title()
    if scores:
        label += ' · ' + '–'.join(f'{score:.1f}' for score in scores)
    return level, label


class Session(models.Model):
    season = models.CharField(
        max_length=10,
        choices=[
            ('autumn', 'Automne'),
            ('winter', 'Hiver'),
            ('summer', 'Été')
        ]
    )

    year = models.IntegerField()

    local = models.CharField(
        max_length=100,
        default='AA-3189'
    )

    time = models.TimeField()

    day = models.CharField(
        max_length=10,
        choices=[
            ('monday', 'Lundi'),
            ('tuesday', 'Mardi'),
            ('wednesday', 'Mercredi'),
            ('thursday', 'Jeudi'),
            ('friday', 'Vendredi'),
            ('saturday', 'Samedi'),
            ('sunday', 'Dimanche')
        ],
        default='wednesday'
    )

    class Meta:
        unique_together = ('season', 'year')
        ordering = ['-year', 'season']

    def __str__(self):
        return f"{self.get_season_display()} {self.year}"


class Meet(models.Model):
    date = models.DateField(
        null=True,
        blank=True,
    )

    session = models.ForeignKey(
        Session,
        related_name="meets",
        on_delete=models.PROTECT,
        null=True,
        blank=True
    )

    description = models.TextField(
        null=False,
        blank=True,
        default=''
    )

    contest_link = models.CharField(
        max_length=500,
        default="",
        blank=True,
        null=False
    )

    managers = models.ManyToManyField(
        User,
        blank=True,
        related_name="meets_managed"
    )

    def save(self, *args, **kwargs):
        # Auto-determine and get/create session from date
        if self.date and not self.session:
            month = self.date.month
            year = self.date.year
            if 9 <= month <= 12:
                season = 'autumn'
            elif 1 <= month <= 4:
                season = 'winter'
            else:
                season = 'summer'
            self.session, _ = Session.objects.get_or_create(
                season=season,
                year=year,
                defaults={
                    'local': 'AA-3189',
                    'time': datetime.strptime('18:00', '%H:%M').time()
                }
            )
        super().save(*args, **kwargs)

        # Auto-fetch problems if contest_link is a Kattis contest or problem source
        if self.contest_link and KATTIS_LIST_URL.search(self.contest_link):
            try:
                self._fetch_kattis_problems()
            except Exception as e:
                print(f"Warning: Failed to fetch Kattis problems for meet {self.id}: {str(e)}")

    def _fetch_kattis_problems(self):
        """Fetch problems from a Kattis listing page and create Problem objects"""
        import requests
        from bs4 import BeautifulSoup
        from urllib.parse import urljoin

        if not self.contest_link or not KATTIS_LIST_URL.search(self.contest_link):
            return

        try:
            response = requests.get(self.contest_link, timeout=10)
            response.raise_for_status()
        except requests.RequestException as e:
            print(f"Network error fetching contest: {str(e)}")
            return

        try:
            soup = BeautifulSoup(response.text, 'html.parser')
        except Exception as e:
            print(f"Error parsing HTML: {str(e)}")
            return

        # Rows can link to the same problem several times (name, language,
        # statistics), so keep only the slug and build one canonical URL.
        slugs = {}
        for link in soup.find_all('a', href=True):
            match = KATTIS_PROBLEM_HREF.search(link['href'])
            if match:
                slugs[match.group(1)] = None

        for slug in slugs:
            try:
                problem, _ = Problem.objects.get_or_create(
                    link=urljoin(self.contest_link, f'/problems/{slug}'),
                    defaults={'platform': 'Kattis'}
                )
                problem.meets.add(self)
            except Exception as e:
                print(f"Error creating problem: {str(e)}")
                continue

    def get_categories(self):
        """Get all unique categories from problems in this meet"""
        categories = set()
        for problem in self.problems.all():
            categories.update(problem.categories.all())
        return sorted(categories, key=lambda c: c.name)

    class Meta:
        ordering = ['-date']

    def __str__(self):
        if self.date:
            return f"Rencontre {self.date.strftime('%d/%m/%Y')}"
        return f"Rencontre #{self.pk}"


class Problem(models.Model):
    # Proper auto pk — link is unique but not the pk so admin M2M works correctly
    link = models.CharField(
        max_length=500,
        unique=True
    )

    platform = models.CharField(
        max_length=100
    )

    meets = models.ManyToManyField(
        Meet,
        related_name="problems",
        blank=True
    )

    categories = models.ManyToManyField(
        'cheatsheet.AlgorithmCategory',
        related_name='problems',
        blank=True,
        help_text="Algorithm categories/themes for this problem"
    )

    solution_link = models.CharField(
        max_length=500,
        blank=True,
        default=""
    )

    difficulty = models.CharField(
        max_length=100,
        blank=True,
        default=""
    )

    difficulty_number = models.FloatField(
        null=True,
        blank=True,
        default=None
    )

    def _fetch_kattis_difficulty(self, save_on_success=True):
        """Fetch difficulty from Kattis problem page"""
        import requests
        from bs4 import BeautifulSoup

        try:
            headers = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'}
            response = requests.get(self.link, headers=headers, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')
            diff_card = soup.find('div', class_='metadata-difficulty-card')
            if diff_card:
                spans = diff_card.find_all('span')
                if len(spans) >= 2:
                    diff_num_text = spans[0].get_text(strip=True)
                    diff_level_text = None
                    for span in spans:
                        if 'text-lg' in span.get('class', []):
                            diff_level_text = span.get_text(strip=True)
                            break
                    if diff_num_text and diff_level_text:
                        try:
                            # Kattis shows either a single value ("2.5") or,
                            # for less-rated problems, a range ("1.9 - 3.8").
                            bounds = [float(n) for n in diff_num_text.replace('–', '-').split('-')]
                            self.difficulty_number = sum(bounds) / len(bounds)
                            self.difficulty = f"{diff_num_text} {diff_level_text}"
                            if save_on_success:
                                self.save(update_fields=['difficulty', 'difficulty_number'])
                            return True
                        except (ValueError, TypeError):
                            pass
            return False
        except Exception as e:
            print(f"Error fetching Kattis difficulty for {self.link}: {str(e)}")
            return False

    def _fetch_leetcode_difficulty(self, save_on_success=True):
        """Fetch difficulty via LeetCode's GraphQL API.

        A plain page fetch gets served Cloudflare's JS challenge page
        instead of the problem, since leetcode.com/problems/... is
        behind bot protection that requests/BeautifulSoup can't pass.
        The GraphQL endpoint isn't gated the same way and returns the
        difficulty directly.
        """
        import re
        import requests

        match = re.search(r'/problems/([^/?]+)', self.link)
        if not match:
            return False
        slug = match.group(1)

        query = """
        query questionData($titleSlug: String!) {
          question(titleSlug: $titleSlug) {
            difficulty
          }
        }
        """
        try:
            headers = {
                'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36',
                'Content-Type': 'application/json',
                'Referer': self.link,
            }
            response = requests.post(
                'https://leetcode.com/graphql',
                json={'query': query, 'variables': {'titleSlug': slug}},
                headers=headers,
                timeout=10,
            )
            response.raise_for_status()
            question = response.json().get('data', {}).get('question')
            if question and question.get('difficulty'):
                self.difficulty = question['difficulty']
                if save_on_success:
                    self.save(update_fields=['difficulty'])
                return True
            return False
        except Exception as e:
            print(f"Error fetching LeetCode difficulty for {self.link}: {str(e)}")
            return False

    def get_difficulty(self):
        """Get difficulty, fetching if not cached"""
        if self.difficulty:
            return self.difficulty
        if 'kattis.com' in self.link:
            self._fetch_kattis_difficulty()
        elif 'leetcode.com' in self.link:
            self._fetch_leetcode_difficulty()
        return self.difficulty or "-"

    def get_difficulty_level(self):
        """Return easy/medium/hard for styling, or None if unknown"""
        return parse_difficulty(self.difficulty, self.difficulty_number)[0]

    def difficulty_badge(self):
        """(level, label) for display, fetching the difficulty if not cached"""
        self.get_difficulty()
        return parse_difficulty(self.difficulty, self.difficulty_number)

    def __str__(self):
        import re
        match = re.search(r'/problems?/([^/?]+)', self.link)
        if match:
            title = match.group(1).replace('-', ' ').replace('_', ' ').title()
            return f"{self.platform} - {title}"
        return f"{self.platform} - {self.link[:50]}"
