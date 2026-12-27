from django.db import migrations


def ensure_initialization_timestamp(apps, schema_editor):
    """Some databases applied 0002 before the timestamp was added to it."""
    attempt = apps.get_model('payments', 'PaymentAttempt')
    field = attempt._meta.get_field('initialization_started_at')
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        columns = connection.introspection.get_table_description(cursor, attempt._meta.db_table)
    if not any(column.name == field.column for column in columns):
        schema_editor.add_field(attempt, field)


class Migration(migrations.Migration):
    dependencies = [
        ('payments', '0002_paymentattempt_payment_completed_at_and_more'),
    ]

    operations = [
        migrations.RunPython(ensure_initialization_timestamp, migrations.RunPython.noop),
    ]
