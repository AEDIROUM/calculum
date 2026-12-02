"""Repair the Problem many-to-many tables on SQLite.

0005 replaced the `link` primary key with `id` but left the two link tables
referencing `board_problem.link`. Databases whose tables already reference
`id` are left untouched.
"""
from django.db import migrations

M2M_FIELDS = {'meets': 'meet_id', 'categories': 'algorithmcategory_id'}


def repair(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != 'sqlite':
        return

    Problem = apps.get_model('board', 'Problem')
    quote = schema_editor.quote_name

    for field, other_column in M2M_FIELDS.items():
        through = Problem._meta.get_field(field).remote_field.through
        table = through._meta.db_table
        with connection.cursor() as cursor:
            relations = connection.introspection.get_relations(cursor, table)
            if relations['problem_id'][0] != 'link':
                continue
            cursor.execute(f'SELECT problem_id, {quote(other_column)} FROM {quote(table)}')
            rows = cursor.fetchall()

        ids = dict(Problem.objects.using(connection.alias).values_list('link', 'id'))
        # A KeyError here aborts the migration rather than dropping a row
        new_rows = [(ids[link], other) for link, other in rows]

        schema_editor.delete_model(through)
        schema_editor.create_model(through)
        with connection.cursor() as cursor:
            cursor.executemany(
                f'INSERT INTO {quote(table)} (problem_id, {quote(other_column)}) VALUES (%s, %s)',
                new_rows,
            )


class Migration(migrations.Migration):

    dependencies = [
        ('board', '0005_problem_id_alter_problem_link'),
    ]

    operations = [
        migrations.RunPython(repair, migrations.RunPython.noop),
    ]
