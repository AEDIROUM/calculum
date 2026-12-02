"""Print the site's public content as a fixture that `loaddata` can restore.

Only what visitors can already see is exported, because the result is
committed to a public repository. Fields are listed explicitly so that a new
model field stays private until someone adds it here.
"""
import json

from django.core import serializers
from django.core.management.base import BaseCommand, CommandError

from board.models import Meet, Problem, Session
from cheatsheet.models import Algorithm, AlgorithmCategory
from events.models import Event, Media


class Command(BaseCommand):
    help = 'Export public content as JSON (restore with loaddata).'

    def handle(self, *args, **options):
        meets = Meet.objects.filter(session__isnull=False)
        if not meets.exists():
            raise CommandError('No meets found, refusing to export an empty backup.')

        records = []
        for queryset, fields in [
            (Session.objects.all(), ['season', 'year', 'local', 'time', 'day']),
            (meets, ['date', 'session', 'description', 'contest_link']),
            (AlgorithmCategory.objects.all(), ['name', 'description']),
            (Algorithm.objects.all(), [
                'title', 'category', 'description', 'language', 'code',
                'time_complexity', 'space_complexity', 'created_at', 'updated_at',
            ]),
            (Problem.objects.filter(meets__in=meets).distinct(), [
                'link', 'platform', 'meets', 'categories', 'solution_link',
                'difficulty', 'difficulty_number',
            ]),
            (Event.objects.filter(hidden=False), ['title', 'slug', 'start', 'end', 'summary']),
            (Media.objects.filter(event__hidden=False), ['event', 'file']),
        ]:
            records += serializers.serialize('python', queryset.order_by('pk'), fields=fields)

        public_meets = set(meets.values_list('pk', flat=True))
        for record in records:
            fields = record['fields']
            if record['model'] == 'board.problem':
                fields['meets'] = sorted(public_meets.intersection(fields['meets']))
                fields['categories'] = sorted(fields['categories'])

        # default=str covers the date and time values
        self.stdout.write(json.dumps(records, indent=1, ensure_ascii=False, default=str))
